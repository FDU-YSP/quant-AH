from __future__ import annotations

from dataclasses import dataclass
import numpy as np
import pandas as pd


@dataclass
class TechnicalSnapshot:
    symbol: str
    latest_price: float
    prev_close: float
    vwap: float
    atr_14: float
    rsi_14: float
    vol_ratio_20d: float
    avg_turnover_20d: float
    high_20d_prev: float
    low_20d_prev: float
    ema_5: float
    ema_20: float
    ema_60: float
    ret_5d_pct: float
    ret_20d_pct: float
    tech_score: float       # 0 ~ 100
    flow_score: float       # 0 ~ 100
    rationale: list[str]


class TechnicalFactorEngine:
    """Computes multi-horizon trend, VCP/box breakout, pullback support, VWAP, ATR, and Smart Flow scores."""

    def evaluate(self, df: pd.DataFrame, torch_bonus: float = 0.0) -> TechnicalSnapshot | None:
        if df.empty or len(df) < 25:
            return None

        df_s = df.sort_values("timestamp").reset_index(drop=True)
        close = df_s["close"].astype(float)
        high = df_s["high"].astype(float)
        low = df_s["low"].astype(float)
        vol = df_s["volume"].astype(float)
        turnover = df_s["turnover"].astype(float)
        vwap_s = df_s["vwap"].astype(float)
        sb_flow = df_s["southbound_net_inflow"].astype(float)

        ema5 = float(close.ewm(span=5, adjust=False).mean().iloc[-1])
        ema20 = float(close.ewm(span=20, adjust=False).mean().iloc[-1])
        ema60 = float(close.ewm(span=60, adjust=False).mean().iloc[-1])

        # True Range & ATR(14)
        prev_c = close.shift(1).bfill()
        tr = pd.concat(
            [(high - low), (high - prev_c).abs(), (low - prev_c).abs()],
            axis=1,
        ).max(axis=1)
        atr_14 = float(tr.rolling(14, min_periods=5).mean().iloc[-1])

        # RSI(14)
        delta = close.diff().fillna(0.0)
        gain = delta.clip(lower=0.0).rolling(14, min_periods=5).mean()
        loss = (-delta.clip(upper=0.0)).rolling(14, min_periods=5).mean()
        rs = gain / loss.replace(0.0, 1e-6)
        rsi_14 = float((100.0 - (100.0 / (1.0 + rs))).iloc[-1])

        latest_c = float(close.iloc[-1])
        prev_close = float(close.iloc[-2])
        latest_vwap = float(vwap_s.iloc[-1])
        high_20d_prev = float(high.iloc[-21:-1].max())
        low_20d_prev = float(low.iloc[-21:-1].min())
        vol_ma20 = float(vol.iloc[-21:-1].mean()) if len(vol) > 21 else float(vol.mean())
        vol_ratio = float(vol.iloc[-1]) / max(vol_ma20, 1.0)
        avg_turnover_20d = float(turnover.tail(20).mean())

        c_5d_ago = float(close.iloc[-6]) if len(close) >= 6 else prev_close
        c_20d_ago = float(close.iloc[-21]) if len(close) >= 21 else float(close.iloc[0])
        ret_5d_pct = ((latest_c - c_5d_ago) / max(c_5d_ago, 0.001)) * 100.0
        ret_20d_pct = ((latest_c - c_20d_ago) / max(c_20d_ago, 0.001)) * 100.0
        day_pct = ((latest_c - prev_close) / max(prev_close, 0.001)) * 100.0

        tech_score = 52.0
        reasons: list[str] = []

        # 1. Multi-EMA trend alignment & constructive pullback
        if latest_c > ema5 > ema20 > ema60:
            tech_score += 18.0
            reasons.append(f"短中长均线共振多头 (现价 {latest_c:.2f} > EMA5/20/60)")
        elif latest_c > ema20 > ema60:
            tech_score += 14.0
            reasons.append(f"中期上升趋势稳健 (站稳 EMA20 {ema20:.2f} > EMA60 {ema60:.2f})")
        elif ema20 > ema60 and abs(latest_c - ema20) / max(ema20, 0.001) <= 0.018:
            tech_score += 10.0
            reasons.append(f"上升趋势缩量回踩 EMA20({ema20:.2f}) 支撑区")
        elif latest_c > ema20 and day_pct >= 1.5:
            tech_score += 9.0
            reasons.append(f"短线放量站回20日均线({ema20:.2f})上方")
        elif latest_c < ema5 < ema20 < ema60:
            tech_score -= 22.0
            reasons.append(f"均线全面空头向下压制 (现价 {latest_c:.2f} < EMA5/20/60)")
        elif latest_c < ema20 < ema60:
            tech_score -= 16.0
            reasons.append("跌破中长期均线，趋势偏弱建议防守")

        # 2. 20-day box breakout / breakdown + volume confirmation
        if latest_c >= high_20d_prev * 0.996 and vol_ratio >= 1.25:
            tech_score += 17.0
            reasons.append(f"放量突破近20日箱体上沿({high_20d_prev:.2f})，量比 {vol_ratio:.2f}x")
        elif latest_c >= high_20d_prev * 0.975 and ret_5d_pct > 1.5:
            tech_score += 9.0
            reasons.append(f"逼近20日箱体突破颈线({high_20d_prev:.2f})，5日动量 {ret_5d_pct:+.1f}%")
        elif latest_c <= low_20d_prev * 1.002:
            tech_score -= 20.0
            reasons.append(f"跌破近20日箱体支撑下沿({low_20d_prev:.2f})，注意破位下行风险")

        # 3. 5d/20d momentum + Intraday VWAP & RSI health
        if ret_5d_pct >= 3.0 and rsi_14 <= 78.0:
            tech_score += 6.0
        elif ret_5d_pct <= -4.5:
            tech_score -= 8.0

        if latest_c >= latest_vwap:
            tech_score += 6.0
        else:
            tech_score -= 4.0

        if 52.0 <= rsi_14 <= 75.0:
            tech_score += 6.0
        elif rsi_14 > 82.0:
            tech_score -= 12.0
            reasons.append(f"RSI({rsi_14:.1f})短线严重超买，警惕冲高回落止盈压力")
        elif rsi_14 < 34.0 and latest_c < ema20:
            tech_score -= 6.0
            reasons.append(f"RSI({rsi_14:.1f})弱势钝化，尚未出现右侧止跌企稳信号")

        tech_score = float(np.clip(tech_score + torch_bonus, 0.0, 100.0))

        # Smart Money & Volume-Price Flow Score
        flow_score = 52.0
        recent_5d_sb = sb_flow.tail(5)
        pos_sb_days = int((recent_5d_sb > 0).sum())
        if pos_sb_days >= 4:
            flow_score += 24.0
            net_5d_mn = float(recent_5d_sb.sum()) / 1e8
            reasons.append(f"南向港股通近5日有{pos_sb_days}日净流入 (+{net_5d_mn:.2f}亿 HKD)")
        elif pos_sb_days == 0 and float(recent_5d_sb.sum()) < 0:
            flow_score -= 14.0
            reasons.append("南向资金近期持续净流出")

        if day_pct >= 1.2 and vol_ratio >= 1.25 and latest_c >= latest_vwap:
            flow_score += 18.0
            if vol_ratio >= 1.5:
                reasons.append(f"量价齐升，日内站稳均价线，量比放大至 {vol_ratio:.2f}x")
        elif day_pct > 0.3 and latest_c >= latest_vwap:
            flow_score += 8.0
        elif day_pct <= -1.5 and vol_ratio >= 1.35:
            flow_score -= 22.0
            reasons.append(f"放量下跌({day_pct:+.2f}% / 量比{vol_ratio:.2f}x)，主力资金流出明显")
        elif day_pct <= -1.0 and latest_c < latest_vwap:
            flow_score -= 10.0

        flow_score = float(np.clip(flow_score, 0.0, 100.0))

        return TechnicalSnapshot(
            symbol=str(df_s["symbol"].iloc[-1]),
            latest_price=latest_c,
            prev_close=prev_close,
            vwap=latest_vwap,
            atr_14=max(atr_14, latest_c * 0.008),
            rsi_14=rsi_14,
            vol_ratio_20d=round(vol_ratio, 2),
            avg_turnover_20d=avg_turnover_20d,
            high_20d_prev=high_20d_prev,
            low_20d_prev=low_20d_prev,
            ema_5=ema5,
            ema_20=ema20,
            ema_60=ema60,
            ret_5d_pct=round(ret_5d_pct, 2),
            ret_20d_pct=round(ret_20d_pct, 2),
            tech_score=round(tech_score, 2),
            flow_score=round(flow_score, 2),
            rationale=reasons,
        )
