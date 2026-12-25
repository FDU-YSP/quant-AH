from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
import time as _time
from typing import Optional
import httpx
import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from quant_ah.core.config import load_settings
from quant_ah.us_market.models import USIndexItem, USSecurityInfo
from quant_ah.us_market.rules import USMarketRuleEngine
from quant_ah.us_market.short_universe import USShortUniverseStore, get_short_screen_universe


class USShortCandidate(BaseModel):
    symbol: str
    name: str
    english_name: str = ""
    exchange: str = "NASDAQ"
    sector: str
    is_custom: bool = False

    # Live price & performance
    current_price: float
    pct_chg: float
    ret_5d_pct: float
    ret_20d_pct: float
    turnover_usd_mn: float
    market_cap_usd_bn: Optional[float] = None

    # High-position & technical metrics
    pos_60d_pct: float              # Position in 60d High-Low range (0~100%)
    dist_from_60d_high_pct: float   # % below 60d high (0 means at 60d high)
    bias_20d_pct: float             # (close - EMA20) / EMA20 * 100
    bias_60d_pct: float             # (close - EMA60) / EMA60 * 100
    rsi_14: float
    bb_pos_pct: float               # Bollinger(20,2) position % (>100 means above upper band)
    vol_ratio_20d: float
    atr_14_pct: float
    upper_wick_ratio_pct: float
    up_streak: int
    below_ema5: bool
    below_vwap: bool
    rsi_bear_divergence: bool

    # Sub-scores (0~100)
    overbought_score: float
    exhaustion_score: float
    structure_score: float
    macro_score: float

    # Style scores for instant 1-click UI switching (0~100)
    score_balanced: float
    score_left: float
    score_right: float

    # Reference short plan
    entry_zone_low: float
    entry_zone_high: float
    stop_loss_price: float
    stop_loss_pct: float
    target_1_price: float
    target_1_pct: float
    target_2_price: float
    target_2_pct: float
    reward_risk_ratio: float
    ema_5: float
    ema_20: float
    ema_60: float

    # Signals & warnings
    signal_tags: list[str] = Field(default_factory=list)
    risk_warnings: list[str] = Field(default_factory=list)
    rationale: list[str] = Field(default_factory=list)


class USShortScreenOverview(BaseModel):
    session_status: str
    session_status_cn: str
    dst_mode_cn: str
    sp500: USIndexItem
    nasdaq: USIndexItem
    ndx100: USIndexItem
    dow: USIndexItem
    market_temperature: float
    short_env_label: str
    universe_count: int
    live_quote_count: int
    sectors: list[str] = Field(default_factory=list)


class USShortScreenResult(BaseModel):
    data_mode: str
    generated_at: str
    custom_symbols: list[str] = Field(default_factory=list)
    overview: USShortScreenOverview
    candidates: list[USShortCandidate] = Field(default_factory=list)


class USShortScreener:
    """Short-term overbought / high-position US equity short-selling screener.

    Pure price-volume & technical pattern engine powered by Tencent US real-time quotes
    and forward-adjusted daily K-lines, with deterministic offline synthetic fallback.
    """

    def __init__(
        self,
        rules: USMarketRuleEngine | None = None,
        prefer_live: bool = True,
        universe_store: USShortUniverseStore | None = None,
    ) -> None:
        self.rules = rules or USMarketRuleEngine(load_settings())
        self.prefer_live = prefer_live
        self.universe_store = universe_store or USShortUniverseStore()
        self._snap_cache: dict[tuple[str, ...], tuple[float, dict]] = {}
        self._kline_cache: dict[tuple[date, tuple[str, ...]], tuple[float, dict[str, pd.DataFrame]]] = {}

    def invalidate_cache(self) -> None:
        self._snap_cache.clear()
        self._kline_cache.clear()

    def scan(
        self,
        custom_symbols: list[str] | None = None,
        force_refresh: bool = False,
        as_of: datetime | None = None,
    ) -> USShortScreenResult:
        now = as_of or datetime.now()
        clean_custom = self._normalize_symbols(custom_symbols)
        base_stocks = self.universe_store.list_stocks()
        secs = get_short_screen_universe(extra_symbols=clean_custom, base_stocks=base_stocks)
        custom_set = set(clean_custom)

        snap = self._fetch_snapshot(secs, force=force_refresh)
        rt_quotes: dict[str, dict] = snap.get("us_quotes", {})
        indices: dict[str, USIndexItem] = self._ensure_indices(snap.get("indices", {}))
        data_mode: str = snap.get("data_mode", "OFFLINE_SYNTHETIC")

        bars_map = self._fetch_history_map(
            secs=secs,
            rt_quotes=rt_quotes,
            end_date=now.date(),
            lookback_days=120,
            force=force_refresh,
        )

        # Compute macro temperature & shorting environment配合度
        up_cnt = 0
        above_ema20_cnt = 0
        valid_cnt = 0
        for s in secs:
            df = bars_map.get(s.symbol)
            if df is None or len(df) < 25:
                continue
            valid_cnt += 1
            q = rt_quotes.get(s.symbol)
            close_s = df["close"].astype(float)
            last_c = float(close_s.iloc[-1])
            prev_c = float(close_s.iloc[-2])
            pct = float(q["pct_chg"]) if q else ((last_c - prev_c) / max(prev_c, 0.01) * 100.0)
            ema20_v = float(close_s.ewm(span=20, adjust=False).mean().iloc[-1])
            if pct > 0:
                up_cnt += 1
            if last_c >= ema20_v:
                above_ema20_cnt += 1

        breadth_pct = (up_cnt / max(valid_cnt, 1)) * 100.0
        ema20_breadth = (above_ema20_cnt / max(valid_cnt, 1)) * 100.0
        spx_pct = indices["SPX"].pct_chg
        ndx_pct = indices["NDX"].pct_chg
        market_temp = float(
            np.clip(
                0.40 * breadth_pct
                + 0.35 * ema20_breadth
                + 0.25 * (50.0 + spx_pct * 9.0 + ndx_pct * 6.0),
                10.0,
                96.0,
            )
        )

        if market_temp <= 42.0 or (ndx_pct <= -0.8 and spx_pct <= -0.5):
            macro_base = 82.0
            short_env_label = "大盘转弱 · 顺势做空窗口"
        elif market_temp <= 58.0:
            macro_base = 68.0
            short_env_label = "震荡分化 · 精选高位滞涨"
        elif market_temp <= 72.0:
            macro_base = 52.0
            short_env_label = "偏强轮动 · 仅做拐头确认"
        else:
            macro_base = 36.0
            short_env_label = "普涨逼空风险 · 严控轻仓"

        candidates: list[USShortCandidate] = []
        for s in secs:
            df = bars_map.get(s.symbol)
            if df is None or len(df) < 30:
                continue
            q = rt_quotes.get(s.symbol)
            cand = self._evaluate_candidate(
                sec=s,
                df=df,
                quote=q,
                ndx_pct=ndx_pct,
                macro_base=macro_base,
                market_temp=market_temp,
                is_custom=(s.symbol in custom_set),
            )
            if cand is not None:
                candidates.append(cand)

        candidates.sort(key=lambda c: c.score_balanced, reverse=True)

        sess_code, sess_cn, dst_cn = self.rules.get_session_status(now)
        sectors = sorted({s.sector for s in secs})
        overview = USShortScreenOverview(
            session_status=sess_code,
            session_status_cn=sess_cn,
            dst_mode_cn=dst_cn,
            sp500=indices["SPX"],
            nasdaq=indices["IXIC"],
            ndx100=indices["NDX"],
            dow=indices["DJI"],
            market_temperature=round(market_temp, 1),
            short_env_label=short_env_label,
            universe_count=len(secs),
            live_quote_count=len(rt_quotes),
            sectors=sectors,
        )

        return USShortScreenResult(
            data_mode=data_mode,
            generated_at=now.strftime("%Y-%m-%d %H:%M:%S"),
            custom_symbols=clean_custom,
            overview=overview,
            candidates=candidates,
        )

    def _evaluate_candidate(
        self,
        sec: USSecurityInfo,
        df: pd.DataFrame,
        quote: dict | None,
        ndx_pct: float,
        macro_base: float,
        market_temp: float,
        is_custom: bool,
    ) -> USShortCandidate | None:
        df_s = df.sort_values("timestamp").reset_index(drop=True)
        close = df_s["close"].astype(float)
        open_s = df_s["open"].astype(float)
        high = df_s["high"].astype(float)
        low = df_s["low"].astype(float)
        vol = df_s["volume"].astype(float)
        turnover = df_s["turnover"].astype(float)
        vwap_s = df_s["vwap"].astype(float)

        last_c = float(close.iloc[-1])
        if last_c <= 0:
            return None
        prev_c = float(close.iloc[-2])
        last_o = float(open_s.iloc[-1])
        last_h = float(high.iloc[-1])
        last_l = float(low.iloc[-1])
        last_vwap = float(quote["vwap"]) if (quote and quote.get("vwap", 0) > 0) else float(vwap_s.iloc[-1])
        pct_chg = float(quote["pct_chg"]) if quote else ((last_c - prev_c) / max(prev_c, 0.01) * 100.0)
        mkt_cap_bn = quote.get("market_cap_usd_bn") if quote else None
        avg_turn_20d_mn = float(turnover.tail(20).mean()) / 1e6

        # EMAs
        ema5 = float(close.ewm(span=5, adjust=False).mean().iloc[-1])
        ema10 = float(close.ewm(span=10, adjust=False).mean().iloc[-1])
        ema20 = float(close.ewm(span=20, adjust=False).mean().iloc[-1])
        ema60 = float(close.ewm(span=60, adjust=False).mean().iloc[-1])

        bias_20 = ((last_c - ema20) / max(ema20, 0.01)) * 100.0
        bias_60 = ((last_c - ema60) / max(ema60, 0.01)) * 100.0

        # 60d range position
        win_60 = min(len(df_s), 60)
        high_60 = float(high.tail(win_60).max())
        low_60 = float(low.tail(win_60).min())
        pos_60 = ((last_c - low_60) / max(high_60 - low_60, 0.01)) * 100.0
        dist_high_60 = ((high_60 - last_c) / max(high_60, 0.01)) * 100.0

        # Returns
        c_5 = float(close.iloc[-6]) if len(close) >= 6 else prev_c
        c_20 = float(close.iloc[-21]) if len(close) >= 21 else float(close.iloc[0])
        ret_5d = ((last_c - c_5) / max(c_5, 0.01)) * 100.0
        ret_20d = ((last_c - c_20) / max(c_20, 0.01)) * 100.0

        # ATR(14)
        prev_shift = close.shift(1).bfill()
        tr = pd.concat([(high - low), (high - prev_shift).abs(), (low - prev_shift).abs()], axis=1).max(axis=1)
        atr_14 = float(tr.rolling(14, min_periods=5).mean().iloc[-1])
        atr_14_pct = (atr_14 / max(last_c, 0.01)) * 100.0

        # RSI(14) series for divergence check
        delta = close.diff().fillna(0.0)
        gain = delta.clip(lower=0.0).rolling(14, min_periods=5).mean()
        loss = (-delta.clip(upper=0.0)).rolling(14, min_periods=5).mean()
        rs = gain / loss.replace(0.0, 1e-6)
        rsi_series = 100.0 - (100.0 / (1.0 + rs))
        rsi_14 = float(rsi_series.iloc[-1])

        # Bollinger(20, 2)
        ma20 = float(close.rolling(20, min_periods=10).mean().iloc[-1])
        std20 = float(close.rolling(20, min_periods=10).std().iloc[-1])
        bb_upper = ma20 + 2.0 * max(std20, 1e-4)
        bb_lower = ma20 - 2.0 * max(std20, 1e-4)
        bb_pos = ((last_c - bb_lower) / max(bb_upper - bb_lower, 0.01)) * 100.0

        # Volume ratio
        vol_ma20 = float(vol.iloc[-21:-1].mean()) if len(vol) > 21 else float(vol.mean())
        vol_ratio = float(vol.iloc[-1]) / max(vol_ma20, 1.0)

        # Candle geometry & streak
        day_range = max(last_h - last_l, 1e-4)
        upper_wick = last_h - max(last_o, last_c)
        upper_wick_ratio = (upper_wick / day_range) * 100.0
        body_ratio = (abs(last_c - last_o) / day_range) * 100.0

        up_streak = 0
        for i in range(len(close) - 1, 0, -1):
            if float(close.iloc[i]) > float(close.iloc[i - 1]):
                up_streak += 1
            else:
                break

        # RSI bearish divergence: recent 5d high > prior 15d high, but recent max RSI < prior max RSI - 4
        rsi_bear_div = False
        if len(df_s) >= 25:
            recent_hi = float(high.iloc[-5:].max())
            prior_hi = float(high.iloc[-20:-5].max())
            recent_rsi_max = float(rsi_series.iloc[-5:].max())
            prior_rsi_max = float(rsi_series.iloc[-20:-5].max())
            if recent_hi >= prior_hi * 0.998 and prior_rsi_max >= 64.0 and (prior_rsi_max - recent_rsi_max) >= 4.0:
                rsi_bear_div = True

        below_ema5 = last_c < ema5
        below_vwap = last_c < last_vwap * 0.998
        high_5d = float(high.tail(5).max())
        pullback_from_5d_hi = ((high_5d - last_c) / max(high_5d, 0.01)) * 100.0

        tags: list[str] = []
        warnings: list[str] = []
        rationale: list[str] = []

        # ------------------------------------------------------------------
        # 1. Overbought & High-Position Score (0~100)
        # ------------------------------------------------------------------
        ob = 15.0
        if pos_60 >= 90.0:
            ob += 24.0
            tags.append("60日极高位")
            rationale.append(f"处于近60日价格区间 {pos_60:.0f}% 分位，距高点仅 {dist_high_60:.1f}%")
        elif pos_60 >= 78.0:
            ob += 17.0
            tags.append("60日高位")
        elif pos_60 >= 65.0:
            ob += 8.0
        elif pos_60 < 50.0:
            ob -= 12.0

        if bias_20 >= 15.0:
            ob += 22.0
            tags.append("EMA20极度乖离")
            rationale.append(f"相对 EMA20 正乖离高达 +{bias_20:.1f}%，均值回归压力显著")
        elif bias_20 >= 8.0:
            ob += 15.0
            tags.append("EMA20高乖离")
        elif bias_20 >= 4.0:
            ob += 7.0
        elif bias_20 < 0.0:
            ob -= 10.0

        if rsi_14 >= 78.0:
            ob += 22.0
            tags.append("RSI极度超买")
            rationale.append(f"RSI(14) 达 {rsi_14:.1f}，进入极端超买区")
        elif rsi_14 >= 70.0:
            ob += 16.0
            tags.append("RSI超买")
            rationale.append(f"RSI(14)={rsi_14:.1f} 处于超买区间")
        elif rsi_14 >= 63.0:
            ob += 8.0
        elif rsi_14 < 48.0:
            ob -= 10.0

        if bb_pos >= 100.0:
            ob += 12.0
            tags.append("刺穿布林上轨")
        elif bb_pos >= 88.0:
            ob += 7.0
            tags.append("触及布林上轨")

        if ret_20d >= 25.0:
            ob += 10.0
            rationale.append(f"近20日暴涨 +{ret_20d:.1f}%，短线获利盘丰厚")
        elif ret_20d >= 14.0:
            ob += 5.0

        if up_streak >= 5:
            ob += 6.0
            tags.append(f"{up_streak}连阳")

        overbought_score = float(np.clip(ob, 5.0, 99.0))

        # ------------------------------------------------------------------
        # 2. Exhaustion / Topping Confirmation Score (0~100)
        # ------------------------------------------------------------------
        ex = 20.0
        # High-position gate prevents depressed/downtrending stocks from getting fake topping points
        is_high_zone = (pos_60 >= 68.0) or (bias_20 >= 4.0) or (ret_20d >= 10.0)

        # Shooting star / long upper wick
        if upper_wick_ratio >= 45.0 and is_high_zone:
            ex += 20.0
            tags.append("高位长上影")
            rationale.append(f"上影线占全日振幅 {upper_wick_ratio:.0f}%，高位抛压明显")
        elif upper_wick_ratio >= 32.0 and is_high_zone:
            ex += 10.0

        # Volume climax / churning without progress (放量滞涨)
        if vol_ratio >= 1.5 and is_high_zone and (pct_chg <= 0.8 or body_ratio <= 35.0):
            ex += 22.0
            tags.append("放量滞涨")
            rationale.append(f"量比 {vol_ratio:.2f}x 放量但涨幅仅 {pct_chg:+.2f}%，疑似高位派发")
        elif vol_ratio >= 1.3 and pct_chg < -1.0 and is_high_zone:
            ex += 18.0
            tags.append("放量转阴")
            rationale.append(f"高位放量收跌 {pct_chg:+.2f}%（量比 {vol_ratio:.2f}x）")

        # Bearish engulfing / strong red bar at highs
        prev_o = float(open_s.iloc[-2])
        if (
            is_high_zone
            and prev_c > prev_o
            and last_c < last_o
            and last_o >= prev_c * 0.998
            and last_c <= prev_o * 1.002
        ):
            ex += 18.0
            tags.append("看跌吞没")
            rationale.append("日线出现高位看跌吞没形态")

        # RSI bearish divergence
        if rsi_bear_div:
            ex += 16.0
            tags.append("RSI顶背离")
            rationale.append("价格创阶段新高但 RSI 走弱，形成动能顶背离")

        # Right-side breakdown triggers (破EMA5 / 破VWAP / 初现回落)
        if below_ema5 and is_high_zone:
            ex += 15.0
            tags.append("跌破EMA5")
            rationale.append(f"现价 {last_c:.2f} 已失守短期生命线 EMA5 ({ema5:.2f})")
        if below_vwap and is_high_zone:
            ex += 10.0
            tags.append("跌破VWAP")
        if 1.8 <= pullback_from_5d_hi <= 7.5 and is_high_zone:
            ex += 8.0
            rationale.append(f"已从近5日高点 {high_5d:.2f} 回撤 {pullback_from_5d_hi:.1f}%，右侧拐头初现")

        if not is_high_zone:
            ex = min(ex, 35.0)
            warnings.append("非高位区（60日分位偏低）")

        exhaustion_score = float(np.clip(ex, 8.0, 99.0))

        # ------------------------------------------------------------------
        # 3. Short Trade Structure & Risk/Reward Score (0~100)
        # ------------------------------------------------------------------
        entry_low = round(last_c * 0.995, 2)
        entry_high = round(min(max(last_c * 1.015, ema5), high_5d), 2)
        if entry_high < entry_low:
            entry_high = round(last_c * 1.012, 2)

        raw_stop = max(high_5d, last_c) + 0.55 * atr_14
        # Keep stop distance within practical short-term swing bounds (2.0% ~ 12.0%)
        stop_loss = float(np.clip(raw_stop, last_c * 1.022, last_c * 1.12))
        stop_loss_pct = ((stop_loss - last_c) / max(last_c, 0.01)) * 100.0

        # Target 1: mean reversion toward EMA10/EMA20; Target 2: deeper reversion toward EMA20-0.5ATR / EMA60
        t1_candidate = min(ema10, last_c - 1.1 * atr_14)
        if ema20 < last_c * 0.97:
            t1_candidate = max(ema20, last_c * 0.91)
        target_1 = min(t1_candidate, last_c * 0.965)
        target_2 = min(ema20 - 0.5 * atr_14, target_1 * 0.965, max(ema60, last_c * 0.80))
        if target_2 >= target_1:
            target_2 = target_1 * 0.95

        target_1_pct = ((last_c - target_1) / max(last_c, 0.01)) * 100.0
        target_2_pct = ((last_c - target_2) / max(last_c, 0.01)) * 100.0
        rr_ratio = target_1_pct / max(stop_loss_pct, 0.25)

        st = 42.0
        if rr_ratio >= 2.2:
            st += 28.0
            tags.append("高盈亏比")
        elif rr_ratio >= 1.5:
            st += 18.0
        elif rr_ratio >= 1.1:
            st += 8.0
        else:
            st -= 14.0
            warnings.append(f"盈亏比偏低 ({rr_ratio:.2f}x)")

        if avg_turn_20d_mn >= 200.0:
            st += 14.0
        elif avg_turn_20d_mn >= 50.0:
            st += 8.0
        else:
            st -= 12.0
            warnings.append("成交额偏低，防流动性滑点")

        if atr_14_pct >= 7.5:
            st -= 8.0
            warnings.append(f"高波动警示 (ATR {atr_14_pct:.1f}%)")
        if pct_chg >= 8.0:
            st -= 12.0
            warnings.append("单日大涨防逼空")
        if not below_ema5 and pct_chg > 2.5 and upper_wick_ratio < 20.0:
            warnings.append("强势多头逼空态，勿盲目硬顶")

        structure_score = float(np.clip(st, 10.0, 98.0))

        # ------------------------------------------------------------------
        # 4. Macro / Relative Weakness Score (0~100)
        # ------------------------------------------------------------------
        mc = macro_base
        rel_day = pct_chg - ndx_pct
        if rel_day <= -1.2 and is_high_zone:
            mc += 14.0
            rationale.append(f"今日跑输纳指100 ({rel_day:+.1f}%)，相对动能转弱")
        elif rel_day >= 2.5:
            mc -= 10.0
        if market_temp >= 72.0:
            warnings.append("大盘普涨偏强，严控仓位")
        macro_score = float(np.clip(mc, 15.0, 95.0))

        # ------------------------------------------------------------------
        # 3-Style Composite Scores (Instant UI Switching)
        # ------------------------------------------------------------------
        high_gate = 1.0 if is_high_zone else 0.62
        score_balanced = round(
            float(
                np.clip(
                    (0.30 * overbought_score + 0.35 * exhaustion_score + 0.20 * structure_score + 0.15 * macro_score)
                    * high_gate,
                    5.0,
                    99.0,
                )
            ),
            1,
        )
        score_left = round(
            float(
                np.clip(
                    (0.55 * overbought_score + 0.15 * exhaustion_score + 0.20 * structure_score + 0.10 * macro_score)
                    * (1.0 if pos_60 >= 62.0 else 0.65),
                    5.0,
                    99.0,
                )
            ),
            1,
        )
        score_right = round(
            float(
                np.clip(
                    (0.20 * overbought_score + 0.50 * exhaustion_score + 0.20 * structure_score + 0.10 * macro_score)
                    * high_gate,
                    5.0,
                    99.0,
                )
            ),
            1,
        )

        # Deduplicate preserving order
        tags = list(dict.fromkeys(tags))[:5]
        warnings = list(dict.fromkeys(warnings))[:3]
        if not rationale:
            rationale.append(
                f"60日分位 {pos_60:.0f}% · EMA20乖离 {bias_20:+.1f}% · RSI14={rsi_14:.1f} · 盈亏比 {rr_ratio:.2f}x"
            )

        return USShortCandidate(
            symbol=sec.symbol,
            name=sec.name,
            english_name=sec.english_name,
            exchange=sec.exchange,
            sector=sec.sector,
            is_custom=is_custom,
            current_price=round(last_c, 2),
            pct_chg=round(pct_chg, 2),
            ret_5d_pct=round(ret_5d, 2),
            ret_20d_pct=round(ret_20d, 2),
            turnover_usd_mn=round(avg_turn_20d_mn, 1),
            market_cap_usd_bn=mkt_cap_bn,
            pos_60d_pct=round(pos_60, 1),
            dist_from_60d_high_pct=round(dist_high_60, 2),
            bias_20d_pct=round(bias_20, 2),
            bias_60d_pct=round(bias_60, 2),
            rsi_14=round(rsi_14, 1),
            bb_pos_pct=round(bb_pos, 1),
            vol_ratio_20d=round(vol_ratio, 2),
            atr_14_pct=round(atr_14_pct, 2),
            upper_wick_ratio_pct=round(upper_wick_ratio, 1),
            up_streak=up_streak,
            below_ema5=below_ema5,
            below_vwap=below_vwap,
            rsi_bear_divergence=rsi_bear_div,
            overbought_score=round(overbought_score, 1),
            exhaustion_score=round(exhaustion_score, 1),
            structure_score=round(structure_score, 1),
            macro_score=round(macro_score, 1),
            score_balanced=score_balanced,
            score_left=score_left,
            score_right=score_right,
            entry_zone_low=entry_low,
            entry_zone_high=entry_high,
            stop_loss_price=round(stop_loss, 2),
            stop_loss_pct=round(stop_loss_pct, 2),
            target_1_price=round(target_1, 2),
            target_1_pct=round(target_1_pct, 2),
            target_2_price=round(target_2, 2),
            target_2_pct=round(target_2_pct, 2),
            reward_risk_ratio=round(rr_ratio, 2),
            ema_5=round(ema5, 2),
            ema_20=round(ema20, 2),
            ema_60=round(ema60, 2),
            signal_tags=tags,
            risk_warnings=warnings,
            rationale=rationale[:4],
        )

    # ------------------------------------------------------------------
    # Data Fetching (Tencent US Live Quotes & Daily QFQ K-Lines)
    # ------------------------------------------------------------------
    def _fetch_snapshot(self, secs: list[USSecurityInfo], force: bool = False) -> dict:
        if not self.prefer_live:
            return self._build_synthetic_snapshot(secs)

        cache_key = tuple(s.symbol for s in secs)
        now_m = _time.monotonic()
        cached = self._snap_cache.get(cache_key)
        if not force and cached and (now_m - cached[0]) < 20.0:
            return cached[1]

        sec_by_qcode = {f"us{s.symbol}": s for s in secs}
        idx_codes = ["usINX", "usIXIC", "usNDX", "usDJI"]
        all_codes = [f"us{s.symbol}" for s in secs] + idx_codes

        us_quotes: dict[str, dict] = {}
        indices: dict[str, USIndexItem] = {}

        # Batch requests (45 codes per HTTP call) to keep URL length safe and fast
        batch_size = 45
        batches = [all_codes[i : i + batch_size] for i in range(0, len(all_codes), batch_size)]

        try:
            with httpx.Client(timeout=7.0, trust_env=False) as client:
                for batch in batches:
                    resp = client.get(f"https://qt.gtimg.cn/q={','.join(batch)}")
                    if resp.status_code != 200:
                        continue
                    for line in resp.text.strip().splitlines():
                        if "=" not in line or "~" not in line:
                            continue
                        lhs, rhs = line.split("=", 1)
                        qcode = lhs.strip().removeprefix("v_")
                        p = rhs.strip('";').split("~")
                        if len(p) < 6 or not p[3]:
                            continue

                        if qcode in ("usINX", "usIXIC", "usNDX", "usDJI") and len(p) > 32:
                            idx_names = {
                                "usINX": ("SPX", "标普500"),
                                "usIXIC": ("IXIC", "纳斯达克"),
                                "usNDX": ("NDX", "纳指100"),
                                "usDJI": ("DJI", "道琼斯"),
                            }
                            short_c, cn_n = idx_names[qcode]
                            indices[short_c] = USIndexItem(
                                code=short_c,
                                name=cn_n,
                                last=round(float(p[3]), 2),
                                change=round(float(p[31]) if p[31] else 0.0, 2),
                                pct_chg=round(float(p[32]) if p[32] else 0.0, 2),
                            )
                            continue

                        sec = sec_by_qcode.get(qcode)
                        if sec is not None and len(p) >= 38:
                            last_p = float(p[3])
                            prev_c = float(p[4]) if p[4] else last_p
                            open_p = float(p[5]) if p[5] and float(p[5]) > 0 else last_p
                            vol_sh = float(p[6]) if p[6] else 0.0
                            high_p = float(p[33]) if p[33] and float(p[33]) > 0 else max(open_p, last_p)
                            low_p = float(p[34]) if p[34] and float(p[34]) > 0 else min(open_p, last_p)
                            turn_usd = float(p[37]) if p[37] else (vol_sh * last_p)
                            pct_chg = float(p[32]) if p[32] else ((last_p - prev_c) / max(prev_c, 0.01) * 100.0)
                            quote_ts = str(p[30]).strip()
                            kline_code = str(p[2]).strip() or sec.tencent_kline_code
                            mkt_cap_bn: float | None = None
                            if len(p) > 45 and p[45]:
                                try:
                                    mkt_cap_bn = round(float(p[45]) / 10.0, 2)
                                except ValueError:
                                    mkt_cap_bn = None

                            vwap_val = (
                                turn_usd / vol_sh
                                if (vol_sh > 0 and turn_usd > 0 and low_p * 0.9 <= (turn_usd / vol_sh) <= high_p * 1.1)
                                else (open_p + high_p + low_p + 2.0 * last_p) / 5.0
                            )
                            us_quotes[sec.symbol] = {
                                "symbol": sec.symbol,
                                "kline_code": kline_code,
                                "last": round(last_p, 2),
                                "prev_close": round(prev_c, 2),
                                "open": round(open_p, 2),
                                "high": round(high_p, 2),
                                "low": round(low_p, 2),
                                "volume": round(vol_sh, 0),
                                "turnover": round(turn_usd, 2),
                                "vwap": round(vwap_val, 2),
                                "pct_chg": round(pct_chg, 2),
                                "market_cap_usd_bn": mkt_cap_bn,
                                "quote_time": quote_ts,
                            }
        except Exception:
            return self._build_synthetic_snapshot(secs)

        if not us_quotes:
            return self._build_synthetic_snapshot(secs)

        snap = {
            "us_quotes": us_quotes,
            "indices": self._ensure_indices(indices),
            "data_mode": f"LIVE_REALTIME ({len(us_quotes)}/{len(secs)} 只美股实时连接)",
        }
        self._snap_cache[cache_key] = (now_m, snap)
        return snap

    def _fetch_history_map(
        self,
        secs: list[USSecurityInfo],
        rt_quotes: dict[str, dict],
        end_date: date,
        lookback_days: int = 120,
        force: bool = False,
    ) -> dict[str, pd.DataFrame]:
        dates = pd.bdate_range(end=end_date, periods=lookback_days)
        if not self.prefer_live:
            return {
                sec.symbol: self._generate_synthetic_series(sec, dates, seed=5100 + idx * 37)
                for idx, sec in enumerate(secs)
            }

        cache_key = (end_date, tuple(s.symbol for s in secs))
        now_m = _time.monotonic()
        cached = self._kline_cache.get(cache_key)
        if not force and cached and (now_m - cached[0]) < 180.0:
            return cached[1]

        out: dict[str, pd.DataFrame] = {}
        headers = {
            "Referer": "https://gu.qq.com/",
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
        }
        with httpx.Client(timeout=7.5, headers=headers, trust_env=False) as client:
            def _load_one(idx_sec: tuple[int, USSecurityInfo]) -> tuple[str, pd.DataFrame]:
                idx, sec = idx_sec
                q = rt_quotes.get(sec.symbol)
                kcode = q["kline_code"] if (q and q.get("kline_code")) else sec.tencent_kline_code
                df_live = self._try_fetch_kline(sec, kcode, end_date, lookback_days, q, client)
                if df_live is not None and len(df_live) >= 30:
                    return sec.symbol, df_live
                return sec.symbol, self._generate_synthetic_series(sec, dates, seed=5100 + idx * 37)

            with ThreadPoolExecutor(max_workers=12) as pool:
                for sym, df_one in pool.map(_load_one, enumerate(secs)):
                    out[sym] = df_one

        self._kline_cache[cache_key] = (now_m, out)
        return out

    def _try_fetch_kline(
        self,
        sec: USSecurityInfo,
        kline_code: str,
        end_date: date,
        lookback_days: int,
        rt_quote: dict | None,
        client: httpx.Client,
    ) -> pd.DataFrame | None:
        candidate_codes = [kline_code]
        if "." not in kline_code:
            candidate_codes = [f"{sec.symbol}.OQ", f"{sec.symbol}.N"]
        elif sec.sector == "自定义关注":
            alt = f"{sec.symbol}.N" if kline_code.endswith(".OQ") else f"{sec.symbol}.OQ"
            if alt not in candidate_codes:
                candidate_codes.append(alt)

        for code in candidate_codes:
            param_code = f"us{code}"
            urls = (
                f"https://web.ifzq.gtimg.cn/appstock/app/usfqkline/get?param={param_code},day,,,{lookback_days + 10},qfq",
                f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={param_code},day,,,{lookback_days + 10},qfq",
            )
            for url in urls:
                try:
                    resp = client.get(url)
                    if resp.status_code != 200:
                        continue
                    payload = resp.json().get("data", {}).get(param_code, {})
                    rows = payload.get("qfqday") or payload.get("day") or []
                    if not rows:
                        continue

                    parsed = []
                    for r in rows:
                        if len(r) < 6:
                            continue
                        bar_dt = pd.to_datetime(r[0])
                        if bar_dt.date() > end_date:
                            continue
                        op, cl, hi, lo, vol = float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])
                        vwap = (op + hi + lo + 2.0 * cl) / 5.0
                        turn = (
                            float(r[8])
                            if (len(r) > 8 and str(r[8]).replace(".", "", 1).isdigit() and float(r[8]) > 0)
                            else (vol * vwap)
                        )
                        parsed.append(
                            {
                                "symbol": sec.symbol,
                                "timestamp": bar_dt,
                                "open": op,
                                "high": hi,
                                "low": lo,
                                "close": cl,
                                "volume": vol,
                                "turnover": turn,
                                "vwap": vwap,
                            }
                        )
                    if not parsed:
                        continue

                    df = pd.DataFrame(parsed).sort_values("timestamp").reset_index(drop=True)
                    if rt_quote and rt_quote.get("last", 0) > 0:
                        qt_str = str(rt_quote.get("quote_time", ""))[:10]
                        try:
                            qt_date = date.fromisoformat(qt_str)
                        except ValueError:
                            qt_date = df["timestamp"].iloc[-1].date()

                        if qt_date <= end_date:
                            last_dt = df["timestamp"].iloc[-1].date()
                            if last_dt == qt_date:
                                idx_last = df.index[-1]
                                df.loc[idx_last, "open"] = rt_quote["open"]
                                df.loc[idx_last, "high"] = max(float(df.loc[idx_last, "high"]), rt_quote["high"])
                                df.loc[idx_last, "low"] = min(float(df.loc[idx_last, "low"]), rt_quote["low"])
                                df.loc[idx_last, "close"] = rt_quote["last"]
                                if rt_quote["volume"] > 0:
                                    df.loc[idx_last, "volume"] = rt_quote["volume"]
                                if rt_quote["turnover"] > 0:
                                    df.loc[idx_last, "turnover"] = rt_quote["turnover"]
                                df.loc[idx_last, "vwap"] = rt_quote["vwap"]
                            elif last_dt < qt_date:
                                df = pd.concat(
                                    [
                                        df,
                                        pd.DataFrame(
                                            [
                                                {
                                                    "symbol": sec.symbol,
                                                    "timestamp": pd.Timestamp(qt_date),
                                                    "open": rt_quote["open"],
                                                    "high": rt_quote["high"],
                                                    "low": rt_quote["low"],
                                                    "close": rt_quote["last"],
                                                    "volume": rt_quote["volume"],
                                                    "turnover": rt_quote["turnover"],
                                                    "vwap": rt_quote["vwap"],
                                                }
                                            ]
                                        ),
                                    ],
                                    ignore_index=True,
                                )

                    return df.tail(lookback_days).reset_index(drop=True)
                except Exception:
                    continue
        return None

    @staticmethod
    def _ensure_indices(indices: dict[str, USIndexItem]) -> dict[str, USIndexItem]:
        defaults = {
            "SPX": USIndexItem(code="SPX", name="标普500", last=5985.20, change=-18.40, pct_chg=-0.31),
            "IXIC": USIndexItem(code="IXIC", name="纳斯达克", last=19120.50, change=-95.30, pct_chg=-0.50),
            "NDX": USIndexItem(code="NDX", name="纳指100", last=20980.10, change=-112.40, pct_chg=-0.53),
            "DJI": USIndexItem(code="DJI", name="道琼斯", last=44410.80, change=-65.10, pct_chg=-0.15),
        }
        for k, v in defaults.items():
            indices.setdefault(k, v)
        return indices

    @staticmethod
    def _normalize_symbols(custom_symbols: list[str] | None) -> list[str]:
        if not custom_symbols:
            return []
        seen: set[str] = set()
        res: list[str] = []
        for raw in custom_symbols:
            for part in str(raw).replace("，", ",").replace(";", ",").replace(" ", ",").split(","):
                sym = "".join(ch for ch in part.strip().upper() if ch.isalnum() or ch in (".", "-"))
                if sym and sym not in seen and len(sym) <= 10:
                    seen.add(sym)
                    res.append(sym)
        return res[:20]

    def _build_synthetic_snapshot(self, secs: list[USSecurityInfo]) -> dict:
        dates = pd.bdate_range(end=date.today(), periods=120)
        us_quotes: dict[str, dict] = {}
        for idx, sec in enumerate(secs):
            df = self._generate_synthetic_series(sec, dates, seed=5100 + idx * 37)
            r = df.iloc[-1]
            prev_c = float(df.iloc[-2]["close"])
            lc = float(r["close"])
            us_quotes[sec.symbol] = {
                "symbol": sec.symbol,
                "kline_code": sec.tencent_kline_code,
                "last": round(lc, 2),
                "prev_close": round(prev_c, 2),
                "open": round(float(r["open"]), 2),
                "high": round(float(r["high"]), 2),
                "low": round(float(r["low"]), 2),
                "volume": round(float(r["volume"]), 0),
                "turnover": round(float(r["turnover"]), 2),
                "vwap": round(float(r["vwap"]), 2),
                "pct_chg": round(((lc - prev_c) / max(prev_c, 0.01)) * 100.0, 2),
                "market_cap_usd_bn": round(40.0 + (idx % 12) * 35.0, 1),
                "quote_time": str(r["timestamp"])[:10],
            }
        return {
            "us_quotes": us_quotes,
            "indices": self._ensure_indices({}),
            "data_mode": "OFFLINE_SYNTHETIC",
        }

    @staticmethod
    def _generate_synthetic_series(sec: USSecurityInfo, dates: pd.DatetimeIndex, seed: int) -> pd.DataFrame:
        rng = np.random.default_rng(seed)
        n = len(dates)
        base_price = 45.0 + (seed % 260)
        # Create diverse archetypes so offline mode showcases overbought, exhaustion, and neutral stocks
        archetype = seed % 5
        if archetype == 0:
            # Strong rally + last-day shooting star / churning at highs
            drift = np.linspace(0.001, 0.007, n)
        elif archetype == 1:
            # Parabolic left-side overbought run
            drift = np.linspace(0.0005, 0.009, n)
        elif archetype == 2:
            # High-level rally with recent 3-day right-side breakdown
            drift = np.linspace(0.002, 0.005, n)
            drift[-3:] = [-0.015, -0.022, -0.018]
        elif archetype == 3:
            # Sideways range
            drift = np.zeros(n)
        else:
            # Mild downtrend (should be filtered/penalized)
            drift = np.full(n, -0.0025)

        rets = drift + rng.normal(0.0, 0.018, size=n)
        closes = base_price * np.exp(np.cumsum(rets))
        opens = np.concatenate([[closes[0] * 0.995], closes[:-1] * (1.0 + rng.normal(0.0, 0.004, size=n - 1))])
        highs = np.maximum(opens, closes) * (1.0 + rng.uniform(0.004, 0.018, size=n))
        lows = np.minimum(opens, closes) * (1.0 - rng.uniform(0.004, 0.016, size=n))
        vols = rng.uniform(4e6, 1.8e7, size=n)

        if archetype == 0:
            # Force shooting star + volume spike on last bar
            opens[-1] = closes[-2] * 1.01
            closes[-1] = closes[-2] * 1.004
            highs[-1] = closes[-2] * 1.055
            lows[-1] = closes[-2] * 0.996
            vols[-1] = float(np.mean(vols[-21:-1])) * 1.95

        vwaps = (opens + highs + lows + 2.0 * closes) / 5.0
        turnovers = vols * vwaps

        return pd.DataFrame(
            {
                "symbol": sec.symbol,
                "timestamp": dates,
                "open": np.round(opens, 2),
                "high": np.round(highs, 2),
                "low": np.round(lows, 2),
                "close": np.round(closes, 2),
                "volume": np.round(vols, 0),
                "turnover": np.round(turnovers, 2),
                "vwap": np.round(vwaps, 2),
            }
        )
