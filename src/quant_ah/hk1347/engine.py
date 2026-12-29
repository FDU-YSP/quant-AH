from __future__ import annotations

from datetime import datetime
import numpy as np
import pandas as pd

from quant_ah.analytics.cross_market.ah_spread import AHCrossMarketEngine
from quant_ah.analytics.ml_models.torch_scorer import TorchTemporalScorer
from quant_ah.analytics.nlp_news.funnel import NewsEventFunnel
from quant_ah.analytics.technical.indicators import TechnicalFactorEngine
from quant_ah.core.calendar import TradingCalendar
from quant_ah.core.config import AppSettings
from quant_ah.core.market_rules import MarketRuleEngine
from quant_ah.core.models import AssetType, MarketType, SecurityInfo
from quant_ah.data.market_provider import MarketDataProvider
from quant_ah.data.news_provider import NewsAnnouncementProvider
from quant_ah.data.universe import SecurityMaster
from quant_ah.hk1347.models import (
    HK1347ActionPlan,
    HK1347AnalysisResult,
    HK1347DailyBarItem,
    HK1347NewsItem,
    HK1347NewsRadarReport,
    HK1347PeerLinkage,
    HK1347PositionAnalysis,
    HK1347PositionConfig,
    HK1347PriceLevel,
    HK1347QuoteSnapshot,
    HK1347TechnicalMetrics,
)
from quant_ah.hk1347.news_radar import HK1347NewsRadar
from quant_ah.hk1347.position_store import HK1347PositionStore
from quant_ah.hk1347.provider import HK1347RealtimeProvider


class HK1347QuantEngine:
    """Dedicated real-time analysis & buy/sell level engine exclusively for 01347.HK (Hua Hong Grace).

    Synthesizes:
      1) 0-delay HKEX real-time quote + intraday VWAP & range position
      2) Multi-horizon daily technicals (EMA5/20/60, ATR14, RSI14, 20D box high/low, PyTorch momentum)
      3) Live STAR-Market 688347.SH <-> 01347.HK AH parity & valuation discount cushion
      4) Semiconductor peer & HK tech index resonance (00981.HK, 588200.SH, HSTECH)
      5) HKEX microstructure spread table rounding (e.g. 0.05 HKD tick) & ~0.28% bidirectional stamp-duty friction
    """

    SYMBOL_H = "01347.HK"
    SYMBOL_A = "688347.SH"

    def __init__(
        self,
        settings: AppSettings,
        universe: SecurityMaster,
        rules: MarketRuleEngine,
        calendar: TradingCalendar,
        market_provider: MarketDataProvider,
        news_provider: NewsAnnouncementProvider,
        prefer_live: bool = True,
        position_store: HK1347PositionStore | None = None,
    ) -> None:
        self.settings = settings
        self.universe = universe
        self.rules = rules
        self.calendar = calendar
        self.news_provider = news_provider
        self.position_store = position_store
        self.provider = HK1347RealtimeProvider(
            universe=universe,
            market_provider=market_provider,
            calendar=calendar,
            prefer_live=prefer_live,
        )
        self.tech_engine = TechnicalFactorEngine()
        self.ah_engine = AHCrossMarketEngine()
        self.news_funnel = NewsEventFunnel(settings)
        self.news_radar = HK1347NewsRadar(prefer_live=prefer_live)
        self.torch_scorer = TorchTemporalScorer()

    def fetch_news_radar_only(
        self,
        as_of: datetime | None = None,
        force_refresh: bool = False,
    ) -> HK1347NewsRadarReport:
        """Lightweight continuous news radar refresh exclusively for the 01347.HK sidebar."""
        now = as_of or datetime.now()
        bundle = self.provider.fetch_live_bundle(now)
        return self.news_radar.fetch_radar_report(
            as_of=now,
            force_refresh=force_refresh,
            quote_snap=bundle.get("hk1347"),
            peer_bundle=bundle,
        )

    def analyze(
        self,
        as_of: datetime | None = None,
        force_refresh: bool = False,
        override_price: float | None = None,
        cost_price: float | None = None,
        shares: int | None = None,
    ) -> HK1347AnalysisResult:
        now = as_of or datetime.now()
        sec_h = self.universe.get(self.SYMBOL_H)
        sec_a = self.universe.get(self.SYMBOL_A)
        assert sec_h is not None and sec_a is not None

        stored_pos = self.position_store.get() if self.position_store is not None else HK1347PositionConfig()
        if cost_price is not None:
            eff_cost = round(float(cost_price), 3) if cost_price > 0 else None
        else:
            eff_cost = stored_pos.cost_price
        eff_shares = int(shares) if (shares is not None and shares > 0) else (stored_pos.shares or sec_h.lot_size)

        bundle = self.provider.fetch_live_bundle(now)
        hk_raw = dict(bundle["hk1347"])
        a_raw = bundle.get("a688347")
        fx = float(bundle["fx_hkd_cny"])

        if override_price is not None and override_price > 0:
            rounded_override = self.rules.round_security_price(sec_h, override_price)
            hk_raw["last"] = rounded_override
            hk_raw["high"] = max(float(hk_raw["high"]), rounded_override)
            hk_raw["low"] = min(float(hk_raw["low"]), rounded_override)
            hk_raw["change"] = round(rounded_override - float(hk_raw["prev_close"]), 3)
            hk_raw["pct_chg"] = round(
                ((rounded_override - float(hk_raw["prev_close"])) / max(float(hk_raw["prev_close"]), 0.01)) * 100.0,
                2,
            )
            hk_raw["data_mode"] = "SIMULATED_PRICE_OVERRIDE"

        intraday_pts = self.provider.fetch_intraday_minutes(hk_raw)
        df_h, df_a = self.provider.fetch_pair_daily_history(
            end_date=now.date(),
            hk_rt=hk_raw,
            a_rt=a_raw,
            lookback_days=120,
            force_refresh=force_refresh,
        )

        torch_bonus = self.torch_scorer.score_bonus(df_h)
        snap = self.tech_engine.evaluate(df_h, torch_bonus=torch_bonus)
        if snap is None:
            raise RuntimeError("Insufficient historical bars to evaluate 01347.HK technical indicators.")

        cur_px = self.rules.round_security_price(sec_h, float(hk_raw["last"]))
        prev_c = self.rules.round_security_price(sec_h, float(hk_raw["prev_close"]))
        open_p = self.rules.round_security_price(sec_h, float(hk_raw["open"]))
        high_p = self.rules.round_security_price(sec_h, float(hk_raw["high"]))
        low_p = self.rules.round_security_price(sec_h, float(hk_raw["low"]))
        vwap_p = round(float(hk_raw["vwap"]), 3)
        tick = self.rules.get_tick_size(MarketType.H_SHARE, cur_px, AssetType.STOCK)
        rt_fee_pct = round(
            self.rules.estimate_round_trip_cost_pct(MarketType.H_SHARE, cur_px, AssetType.STOCK),
            3,
        )
        sess_code, sess_cn = self.provider.get_hk_session_status(now)

        quote_model = HK1347QuoteSnapshot(
            symbol=self.SYMBOL_H,
            hk_code="01347",
            name="华虹宏力 (华虹半导体)",
            english_name=str(hk_raw.get("english_name", "HUA HONG GRACE")),
            lot_size=sec_h.lot_size,
            t0_tradable=sec_h.t0_tradable,
            is_southbound=sec_h.is_southbound,
            last=cur_px,
            prev_close=prev_c,
            open=open_p,
            high=high_p,
            low=low_p,
            vwap=vwap_p,
            bid1=self.rules.round_security_price(sec_h, float(hk_raw.get("bid1", cur_px))),
            ask1=self.rules.round_security_price(sec_h, float(hk_raw.get("ask1", cur_px))),
            change=round(cur_px - prev_c, 3),
            pct_chg=round(((cur_px - prev_c) / max(prev_c, 0.01)) * 100.0, 2),
            amplitude_pct=round(((high_p - low_p) / max(prev_c, 0.01)) * 100.0, 2),
            volume_shares=float(hk_raw.get("volume", 0.0)),
            turnover_hkd=float(hk_raw.get("turnover", 0.0)),
            turnover_yi_hkd=round(float(hk_raw.get("turnover", 0.0)) / 1e8, 2),
            turnover_rate_pct=float(hk_raw.get("turnover_rate_pct", 0.0)),
            lot_cost_hkd=round(cur_px * sec_h.lot_size, 2),
            tick_size=tick,
            round_trip_cost_pct=rt_fee_pct,
            market_cap_yi_hkd=hk_raw.get("market_cap_yi_hkd"),
            high_52w=hk_raw.get("high_52w"),
            low_52w=hk_raw.get("low_52w"),
            quote_time=str(hk_raw.get("quote_time", now.strftime("%Y/%m/%d %H:%M:%S"))),
            session_status=sess_code,
            session_status_cn=sess_cn,
            data_mode=str(hk_raw.get("data_mode", "LIVE_HKEX_LV1_REALTIME")),
        )

        # Cross-market AH linkage (688347.SH <-> 01347.HK)
        ah_metrics = self.ah_engine.compute_pair_metrics(sec_a, sec_h, df_a, df_h, fx)
        a_px = float(a_raw["last"]) if a_raw and a_raw.get("last") else float(df_a["close"].iloc[-1])
        a_pct = (
            float(a_raw["pct_chg"])
            if a_raw and "pct_chg" in a_raw
            else round(
                ((a_px - float(df_a["prev_close"].iloc[-1])) / max(float(df_a["prev_close"].iloc[-1]), 0.01)) * 100.0,
                2,
            )
        )
        h_cny_equiv = max(cur_px * fx, 0.01)
        live_ah_ratio = round((a_px / h_cny_equiv) * 100.0, 2)
        h_discount_pct = round((1.0 - (h_cny_equiv / max(a_px, 0.01))) * 100.0, 2)
        ah_pct_rank = ah_metrics.percentile_1y if ah_metrics else 60.0
        ah_z = ah_metrics.z_score if ah_metrics else 0.4
        ah_score = ah_metrics.h_leg_score if ah_metrics else 62.0

        if live_ah_ratio >= 240.0 or ah_pct_rank >= 75.0:
            ah_verdict = (
                f"科创板 688347.SH 相对港股溢价高达 {live_ah_ratio - 100.0:.1f}%（港股折价 {h_discount_pct:.1f}%，"
                f"近周期 {ah_pct_rank:.0f}% 高分位），01347.HK 具备极厚估值安全垫与南向资金比价吸引力。"
            )
        elif ah_pct_rank <= 25.0:
            ah_verdict = (
                f"当前 AH 比价指数 {live_ah_ratio:.1f}（处于近周期 {ah_pct_rank:.0f}% 偏低分位），"
                f"港股折价收敛已较充分，短线更多由港股自身量价与半导体景气度驱动。"
            )
        else:
            ah_verdict = (
                f"当前 AH 比价指数 {live_ah_ratio:.1f}（港股较科创板折价 {h_discount_pct:.1f}%，近周期 {ah_pct_rank:.0f}% 分位），"
                f"跨市场比价处于均衡偏有利港股区间。"
            )

        smic = bundle.get("smic_h")
        etf = bundle.get("chip_etf")
        hsi = bundle.get("hsi")
        hstech = bundle.get("hstech")
        peer_linkage = HK1347PeerLinkage(
            a_price_cny=round(a_px, 2),
            a_pct_chg=round(a_pct, 2),
            fx_hkd_cny=round(fx, 4),
            h_price_cny_equiv=round(h_cny_equiv, 2),
            ah_ratio_pct=live_ah_ratio,
            h_discount_to_a_pct=h_discount_pct,
            ah_percentile_1y=round(ah_pct_rank, 1),
            ah_z_score=round(ah_z, 2),
            ah_series_20d=ah_metrics.series_tail_20 if ah_metrics else [],
            ah_verdict_cn=ah_verdict,
            smic_h_price=smic["last"] if smic else None,
            smic_h_pct_chg=smic["pct_chg"] if smic else None,
            chip_etf_price=etf["last"] if etf else None,
            chip_etf_pct_chg=etf["pct_chg"] if etf else None,
            hsi_last=hsi["last"] if hsi else None,
            hsi_pct_chg=hsi["pct_chg"] if hsi else None,
            hstech_last=hstech["last"] if hstech else None,
            hstech_pct_chg=hstech["pct_chg"] if hstech else None,
        )

        # Real-time Bullish/Bearish classified news radar specifically for 01347.HK & 688347.SH
        news_radar_report = self.news_radar.fetch_radar_report(
            as_of=now,
            force_refresh=force_refresh,
            quote_snap=hk_raw,
            peer_bundle=bundle,
        )
        has_veto = news_radar_report.veto_count > 0
        news_score = (
            0.0
            if has_veto
            else round(float(np.clip(55.0 + news_radar_report.net_sentiment_index * 0.36, 15.0, 95.0)), 1)
        )
        related_news = news_radar_report.all_items
        news_reasons = [
            f"{it.polarity_cn} [{it.title[:28]}]"
            for it in (news_radar_report.bullish_items[:1] + news_radar_report.bearish_items[:1])
        ]

        intraday_span = max(high_p - low_p, tick * 4.0)
        raw_eff_atr = max(snap.atr_14, intraday_span * 0.55, cur_px * 0.018)
        # Tactical step unit capped to [1.8%, 4.2%] of price so high-beta semiconductor ATR spikes
        # don't push intraday/swing buy & stop levels into unrealistic ±20% bands.
        tactical_unit = float(np.clip(raw_eff_atr * 0.52, cur_px * 0.018, cur_px * 0.042))
        vwap_dev_pct = ((cur_px - vwap_p) / max(vwap_p, 0.01)) * 100.0
        range_pos_pct = ((cur_px - low_p) / max(high_p - low_p, 1e-4)) * 100.0

        tech_metrics = HK1347TechnicalMetrics(
            ema_5=round(snap.ema_5, 2),
            ema_20=round(snap.ema_20, 2),
            ema_60=round(snap.ema_60, 2),
            atr_14=round(snap.atr_14, 2),
            effective_atr=round(tactical_unit, 2),
            rsi_14=round(snap.rsi_14, 1),
            vol_ratio_20d=round(snap.vol_ratio_20d, 2),
            high_20d_prev=round(snap.high_20d_prev, 2),
            low_20d_prev=round(snap.low_20d_prev, 2),
            ret_5d_pct=round(snap.ret_5d_pct, 2),
            ret_20d_pct=round(snap.ret_20d_pct, 2),
            vwap_deviation_pct=round(vwap_dev_pct, 2),
            intraday_range_pos_pct=round(float(np.clip(range_pos_pct, 0.0, 100.0)), 1),
        )

        action_plan = self._build_action_plan(
            sec_h=sec_h,
            quote=quote_model,
            snap=snap,
            tech=tech_metrics,
            peer=peer_linkage,
            ah_score=ah_score,
            news_score=news_score,
            has_veto=has_veto,
            news_reasons=news_reasons,
            as_of=now,
            cost_price=eff_cost,
            shares=eff_shares,
        )
        position_analysis = self._build_position_analysis(
            sec_h=sec_h,
            quote=quote_model,
            tech=tech_metrics,
            action_plan=action_plan,
            cost_price=eff_cost,
            shares=eff_shares,
        )

        # Build last 40 daily bars with EMA5/20/60 for dedicated K-line trend chart
        df_s = df_h.sort_values("timestamp").reset_index(drop=True)
        c_ser = df_s["close"].astype(float)
        df_s["ema5"] = c_ser.ewm(span=5, adjust=False).mean()
        df_s["ema20"] = c_ser.ewm(span=20, adjust=False).mean()
        df_s["ema60"] = c_ser.ewm(span=60, adjust=False).mean()
        daily_items: list[HK1347DailyBarItem] = []
        for _, r in df_s.tail(40).iterrows():
            daily_items.append(
                HK1347DailyBarItem(
                    date=pd.Timestamp(r["timestamp"]).strftime("%Y-%m-%d"),
                    open=round(float(r["open"]), 2),
                    high=round(float(r["high"]), 2),
                    low=round(float(r["low"]), 2),
                    close=round(float(r["close"]), 2),
                    vwap=round(float(r["vwap"]), 2),
                    volume_shares=round(float(r["volume"]), 0),
                    ema5=round(float(r["ema5"]), 2),
                    ema20=round(float(r["ema20"]), 2),
                    ema60=round(float(r["ema60"]), 2),
                )
            )

        return HK1347AnalysisResult(
            quote=quote_model,
            technical=tech_metrics,
            action_plan=action_plan,
            position=position_analysis,
            peer_linkage=peer_linkage,
            intraday_series=intraday_pts,
            daily_bars=daily_items,
            recent_news=related_news[:12],
            news_radar=news_radar_report,
        )

    def _build_action_plan(
        self,
        sec_h: SecurityInfo,
        quote: HK1347QuoteSnapshot,
        snap,
        tech: HK1347TechnicalMetrics,
        peer: HK1347PeerLinkage,
        ah_score: float,
        news_score: float,
        has_veto: bool,
        news_reasons: list[str],
        as_of: datetime,
        cost_price: float | None = None,
        shares: int = 1000,
    ) -> HK1347ActionPlan:
        cur_px = quote.last
        vwap = quote.vwap
        tick = quote.tick_size
        lot = quote.lot_size
        fee_pct = quote.round_trip_cost_pct
        atr = tech.effective_atr
        has_pos = cost_price is not None and cost_price > 0

        # Intraday VWAP & semiconductor peer microstructure score
        intraday_score = 52.0
        if cur_px >= vwap and -0.2 <= tech.vwap_deviation_pct <= 2.8:
            intraday_score += 18.0
        elif tech.vwap_deviation_pct > 2.8:
            intraday_score += 7.0  # Strong momentum but short-term stretched above VWAP
        elif tech.vwap_deviation_pct < -1.8:
            intraday_score -= 14.0
        else:
            intraday_score -= 4.0

        if tech.intraday_range_pos_pct >= 62.0:
            intraday_score += 10.0
        elif tech.intraday_range_pos_pct <= 28.0 and quote.pct_chg < -0.5:
            intraday_score -= 10.0

        peer_boost = 0.0
        if peer.a_pct_chg >= 2.0:
            peer_boost += 6.0
        elif peer.a_pct_chg <= -2.0:
            peer_boost -= 6.0
        if peer.smic_h_pct_chg is not None:
            peer_boost += float(np.clip(peer.smic_h_pct_chg * 1.4, -5.0, 5.0))
        if peer.hstech_pct_chg is not None:
            peer_boost += float(np.clip(peer.hstech_pct_chg * 1.2, -4.0, 4.0))

        intraday_score = float(np.clip(intraday_score + peer_boost, 10.0, 96.0))

        raw_composite = (
            0.34 * snap.tech_score
            + 0.22 * intraday_score
            + 0.18 * snap.flow_score
            + 0.16 * ah_score
            + 0.10 * news_score
        )
        comp_score = 0.0 if has_veto else round(float(np.clip(raw_composite, 0.0, 100.0)), 1)

        # Classify stance
        th = self.settings.scoring.thresholds
        if (
            has_veto
            or comp_score < 38.5
            or (cur_px < snap.low_20d_prev * 0.996 and snap.vol_ratio_20d >= 1.25)
        ):
            stance, stance_cn = "STRONG_SELL", "🚨 强烈建议卖出 / 破位规避"
        elif (
            comp_score <= th.sell
            or (snap.rsi_14 > 82.0 and quote.pct_chg < -0.5)
            or (cur_px < snap.ema_20 < snap.ema_60 and quote.pct_chg <= -0.6)
        ):
            stance, stance_cn = "SELL", "🟢 建议逢高卖出 / 减仓锁定"
        elif comp_score >= th.strong_buy:
            stance, stance_cn = "STRONG_BUY", "🔥 强烈推荐分批买入"
        elif comp_score >= th.buy:
            stance, stance_cn = "BUY", "🔴 推荐回踩低吸买入"
        elif comp_score >= th.watch:
            stance, stance_cn = "WATCH", "👀 重点关注 · 等买点触发"
        else:
            stance, stance_cn = "NEUTRAL", "⚖️ 中性震荡 · 依托T+0高抛低吸"

        # Intraday micro-bias description
        if cur_px >= vwap and tech.vwap_deviation_pct > 2.2:
            bias_cn = f"现价高于日内均价线 +{tech.vwap_deviation_pct:.2f}%，短线偏强但忌高位追涨，宜等回靠均价线({vwap:.2f})承接"
        elif cur_px >= vwap:
            bias_cn = f"现价稳居日内均价线({vwap:.2f})上方，多头承接健康，可依托均价线与 EMA 支撑分批低吸"
        elif tech.vwap_deviation_pct >= -1.2:
            bias_cn = f"现价略低于日内均价线({vwap:.2f}) {tech.vwap_deviation_pct:.2f}%，关注重新放量站回均价线后的右侧信号"
        else:
            bias_cn = f"现价受制于日内均价线({vwap:.2f})下方 {tech.vwap_deviation_pct:.2f}%，日内空方占优，买点需下移至强支撑区"

        # Compute HKEX-tick-aligned Buy & Sell levels
        r_px = lambda x: self.rules.round_security_price(sec_h, max(x, tick))

        if stance in ("SELL", "STRONG_SELL"):
            # Defensive / exit regime: prioritize immediate / VWAP-bounce exit, shift re-entry deep to support
            t0_sell_raw = cur_px if stance == "STRONG_SELL" else max(cur_px, min(max(vwap, cur_px + 0.22 * atr), cur_px * 1.018))
            target1_raw = max(t0_sell_raw + 2 * tick, max(vwap, snap.ema_5, cur_px + 0.65 * atr))
            target2_raw = max(target1_raw + 2 * tick, max(snap.ema_20, cur_px + 1.35 * atr))

            ideal_buy_raw = min(cur_px - 0.85 * atr, snap.low_20d_prev * 0.995)
            agg_buy_raw = min(cur_px - 0.45 * atr, ideal_buy_raw + 0.25 * atr)
            deep_buy_raw = min(ideal_buy_raw - 0.65 * atr, cur_px - 1.65 * atr)
            stop_raw = min(deep_buy_raw - 0.70 * atr, cur_px - 2.35 * atr)
            breakout_raw = max(cur_px + 2 * tick, max(vwap, snap.ema_20) + 0.25 * atr)
        else:
            # Bullish / Watch / Neutral T+0 regime
            if quote.pct_chg > 3.2 or tech.vwap_deviation_pct > 2.0:
                # Avoid chasing intraday spike: anchor ideal entry near VWAP / pullback
                ideal_buy_raw = min(cur_px - 2 * tick, max(vwap, cur_px - 0.85 * atr))
                agg_buy_raw = min(cur_px - tick, (cur_px + ideal_buy_raw) * 0.5)
            elif cur_px >= vwap:
                ema_anchor = snap.ema_20 if (cur_px * 0.93 <= snap.ema_20 <= cur_px) else (cur_px - 0.65 * atr)
                ideal_buy_raw = min(cur_px - 2 * tick, (vwap * 0.45 + ema_anchor * 0.55))
                agg_buy_raw = min(cur_px, max(ideal_buy_raw + 2 * tick, min(vwap, snap.ema_5 if snap.ema_5 <= cur_px else vwap)))
            else:
                ema_anchor = snap.ema_20 if (cur_px * 0.93 <= snap.ema_20 <= cur_px * 0.992) else (cur_px - 0.68 * atr)
                ideal_buy_raw = min(cur_px - 2 * tick, ema_anchor)
                agg_buy_raw = min(cur_px, max(ideal_buy_raw + 2 * tick, cur_px - 0.22 * atr))

            intraday_floor = quote.low if quote.low >= cur_px * 0.91 else cur_px - 1.45 * atr
            deep_buy_raw = min(ideal_buy_raw - 0.75 * atr, intraday_floor)
            stop_raw = min(deep_buy_raw - 0.55 * atr, ideal_buy_raw - 1.55 * atr)

            min_profitable_t0 = ideal_buy_raw * (1.0 + (fee_pct + 1.25) / 100.0)
            t0_sell_raw = max(cur_px + max(2 * tick, 0.72 * atr), min(quote.high, cur_px + 1.15 * atr), min_profitable_t0)
            target1_raw = max(t0_sell_raw + max(2 * tick, 0.85 * atr), cur_px + 1.75 * atr)
            ema60_res = snap.ema_60 if (cur_px * 1.05 <= snap.ema_60 <= cur_px * 1.18) else (cur_px + 2.85 * atr)
            target2_raw = max(target1_raw + max(3 * tick, 0.95 * atr), min(snap.high_20d_prev, ema60_res))
            breakout_raw = max(cur_px + 2 * tick, min(quote.high, cur_px + 1.35 * atr) + tick)

        # Dynamically adapt stance & buy/sell/stop anchors when user has an active cost basis
        cost_rationale_line: str | None = None
        cost_warning_line: str | None = None
        profit_guard_raw: float | None = None

        if has_pos and cost_price is not None:
            gross_pnl_pct = ((cur_px - cost_price) / cost_price) * 100.0
            net_pnl_pct = gross_pnl_pct - fee_pct
            breakeven_px = r_px(cost_price * (1.0 + fee_pct / 100.0))

            if net_pnl_pct >= 3.5:
                # Profit cushion regime: lock in gains, raise trailing stop above breakeven
                profit_guard_raw = min(
                    cur_px - 2 * tick,
                    max(breakeven_px + 2 * tick, cost_price + 0.42 * (cur_px - cost_price)),
                )
                stop_raw = max(stop_raw, min(breakeven_px, deep_buy_raw - 2 * tick))
                if stance in ("SELL", "STRONG_SELL") or comp_score < 50.0:
                    stance_cn = f"🟢 浮盈 {net_pnl_pct:+.1f}% · 建议分批止盈锁利"
                elif net_pnl_pct >= 8.0 and tech.vwap_deviation_pct > 1.8:
                    stance_cn = f"🎯 厚利 {net_pnl_pct:+.1f}% · 冲高兑现/上移保本线"
                else:
                    stance_cn = f"{stance_cn} · 浮盈 {net_pnl_pct:+.1f}% 护航"
                cost_rationale_line = (
                    f"持仓成本锚定：当前成本 {cost_price:.2f} HKD，扣费净浮盈 {net_pnl_pct:+.2f}%，"
                    f"已将移动锁利保护线上移至 {r_px(profit_guard_raw):.2f} HKD，确保本笔交易不回吐为亏损"
                )
            elif net_pnl_pct >= -1.5:
                # Near breakeven friction zone: ensure T+0 sell clears fees above cost; avoid tiny-spread averaging
                if stance != "STRONG_SELL":
                    min_cost_profit_sell = cost_price * (1.0 + (fee_pct + 0.85) / 100.0)
                    if min_cost_profit_sell <= cur_px + 2.2 * atr:
                        t0_sell_raw = max(t0_sell_raw, min_cost_profit_sell)
                if cur_px <= cost_price * 1.01:
                    ideal_buy_raw = min(ideal_buy_raw, cost_price * 0.982)
                stance_cn = (
                    f"🚨 逼近保本线破位 · 严控回撤"
                    if stance == "STRONG_SELL"
                    else f"⚖️ 成本线博弈 ({net_pnl_pct:+.1f}%) · 依托T+0高抛降本"
                )
                cost_rationale_line = (
                    f"持仓成本锚定：成本 {cost_price:.2f} HKD（含税保本价 {breakeven_px:.2f} HKD），"
                    f"T+0 卖点已上调至覆盖双边摩擦成本上方，加仓买点拉开至少 ~1.8% 安全间距"
                )
            elif net_pnl_pct >= -7.0:
                # Light drawdown: widen add-on spacing below cost and align T1 with breakeven when reachable
                ideal_buy_raw = min(ideal_buy_raw, cost_price * 0.975)
                if cur_px < breakeven_px <= cur_px + 2.4 * atr:
                    target1_raw = max(target1_raw, breakeven_px)
                stance_cn = (
                    f"🚨 浮亏 {net_pnl_pct:.1f}% 且走弱 · 反抽优先减亏"
                    if stance in ("SELL", "STRONG_SELL")
                    else f"🛠️ 轻度浮亏 {net_pnl_pct:.1f}% · T+0差价摊薄成本"
                )
                cost_rationale_line = (
                    f"持仓成本锚定：成本 {cost_price:.2f} HKD（净浮亏 {net_pnl_pct:.2f}%，保本需反弹至 {breakeven_px:.2f} HKD），"
                    f"建议依托日内冲高做T降本，未到强支撑区切勿过密补仓"
                )
            else:
                # Deep drawdown: forbid shallow averaging down, prioritize rebound trim / reverse-T
                ideal_buy_raw = min(ideal_buy_raw, cur_px - 0.85 * atr)
                agg_buy_raw = min(agg_buy_raw, cur_px - 0.35 * atr)
                stance_cn = (
                    f"🚨 深套 {net_pnl_pct:.1f}% 破位预警 · 严禁补仓死扛"
                    if stance in ("SELL", "STRONG_SELL")
                    else f"⚠️ 深度浮亏 {net_pnl_pct:.1f}% · 仅限反抽倒T或黄金坑接回"
                )
                cost_rationale_line = (
                    f"持仓成本锚定：成本 {cost_price:.2f} HKD（净浮亏 {net_pnl_pct:.2f}%，距保本价 {breakeven_px:.2f} HKD 较远），"
                    f"优先采用「冲高先卖部分、回落接回」倒T法持续摊薄均价"
                )
                cost_warning_line = (
                    f"深套风控纪律：当前较持仓成本回撤较大，在未放量站稳 EMA20({snap.ema_20:.2f}) 前严禁盲目重仓摊平。"
                )

        ideal_buy = r_px(ideal_buy_raw)
        agg_buy = r_px(max(agg_buy_raw, ideal_buy + tick)) if agg_buy_raw >= ideal_buy else r_px(ideal_buy)
        if agg_buy > cur_px:
            agg_buy = cur_px
        if ideal_buy > agg_buy:
            ideal_buy = r_px(agg_buy - tick)
        deep_buy = r_px(min(deep_buy_raw, ideal_buy - 2 * tick))
        stop_loss = r_px(min(stop_raw, deep_buy - 2 * tick))
        breakout_buy = r_px(max(breakout_raw, cur_px + 2 * tick))

        t0_sell = r_px(max(t0_sell_raw, cur_px if stance == "STRONG_SELL" else cur_px + 2 * tick))
        sell_t1 = r_px(max(target1_raw, t0_sell + 2 * tick))
        sell_t2 = r_px(max(target2_raw, sell_t1 + 3 * tick))
        base_trailing = max(stop_loss + tick, min(vwap - 0.25 * atr, cur_px - 0.65 * atr))
        if profit_guard_raw is not None:
            base_trailing = max(base_trailing, profit_guard_raw)
        trailing_protect = r_px(min(max(cur_px - tick, stop_loss + tick), base_trailing))

        buy_low = ideal_buy if stance not in ("SELL", "STRONG_SELL") else deep_buy
        buy_high = agg_buy if stance not in ("SELL", "STRONG_SELL") else ideal_buy

        ref_entry = cost_price if (has_pos and cost_price is not None) else ideal_buy
        if has_pos and cost_price is not None:
            upside_net = ((sell_t1 - cur_px) / max(cur_px, 0.01)) * 100.0 - fee_pct * 0.5
            downside_net = ((cur_px - stop_loss) / max(cur_px, 0.01)) * 100.0 + fee_pct * 0.5
        else:
            upside_net = ((sell_t1 - ideal_buy) / max(ideal_buy, 0.01)) * 100.0 - fee_pct
            downside_net = ((ideal_buy - stop_loss) / max(ideal_buy, 0.01)) * 100.0 + fee_pct
        rr_ratio = round(float(np.clip(upside_net / max(downside_net, 0.25), 0.4, 6.0)), 2)

        def _diff_pct(p: float) -> float:
            return round(((p - cur_px) / max(cur_px, 0.01)) * 100.0, 2)

        def _post_buy_avg(px: float) -> float | None:
            if not has_pos or cost_price is None:
                return None
            eff_px = px * (1.0 + fee_pct * 0.5 / 100.0)
            return round((cost_price * shares + eff_px * lot) / (shares + lot), 3)

        def _buy_cost_note(px: float, base_note: str) -> str:
            new_avg = _post_buy_avg(px)
            if new_avg is None or cost_price is None:
                return base_note
            if px < cost_price * 0.995:
                return f"{base_note}；在此加仓1手({lot}股)可将成本从 {cost_price:.2f} 摊薄至 {new_avg:.2f} HKD"
            if px > cost_price * 1.005:
                return f"{base_note}；注意该价高于持仓成本({cost_price:.2f})，加仓1手会将均价抬升至 {new_avg:.2f} HKD"
            return f"{base_note}；贴近当前成本({cost_price:.2f})，仅宜做日内T+0滚动而不宜单纯扩仓"

        sell_edge_label = "相对持仓成本净盈亏" if has_pos else "相对首选买点扣费净收益"

        buy_levels = [
            HK1347PriceLevel(
                code="BUY_IDEAL",
                label="核心低吸买入位 (首选锚点)",
                direction="BUY",
                badge_cn="🎯 首选买点",
                price_hkd=ideal_buy,
                diff_from_last_pct=_diff_pct(ideal_buy),
                lot_amount_hkd=round(ideal_buy * lot, 2),
                net_edge_after_fee_pct=round(((sell_t1 - ideal_buy) / max(ideal_buy, 0.01)) * 100.0 - fee_pct, 2),
                edge_ref_label_cn="至第一止盈扣费净空间",
                post_trade_avg_cost_hkd=_post_buy_avg(ideal_buy),
                trigger_condition=f"盘中回踩至 {ideal_buy:.2f} HKD 附近（贴近日内VWAP {vwap:.2f} / ATR回撤支撑）且分时缩量止跌",
                execution_note=_buy_cost_note(
                    ideal_buy,
                    f"建议分批挂单低吸，每手({lot}股)约需 {ideal_buy * lot:,.0f} HKD，忌追高市价扫货",
                ),
            ),
            HK1347PriceLevel(
                code="BUY_AGGRESSIVE",
                label="日内承接买点上限 (建仓上沿)",
                direction="BUY",
                badge_cn="⚡ 积极承接",
                price_hkd=agg_buy,
                diff_from_last_pct=_diff_pct(agg_buy),
                lot_amount_hkd=round(agg_buy * lot, 2),
                net_edge_after_fee_pct=round(((sell_t1 - agg_buy) / max(agg_buy, 0.01)) * 100.0 - fee_pct, 2),
                edge_ref_label_cn="至第一止盈扣费净空间",
                post_trade_avg_cost_hkd=_post_buy_avg(agg_buy),
                trigger_condition=f"股价稳居均价线 {vwap:.2f} HKD 上方且科创板 688347.SH 同步走强时轻仓试错",
                execution_note=_buy_cost_note(
                    agg_buy,
                    "仅适合底仓建立或港股 T+0 先买后卖日内波段，仓位控制在计划仓位的 30% 以内",
                ),
            ),
            HK1347PriceLevel(
                code="BUY_DEEP",
                label="波段强支撑伏击位 (黄金坑买点)",
                direction="BUY",
                badge_cn="🛡️ 强支撑低吸",
                price_hkd=deep_buy,
                diff_from_last_pct=_diff_pct(deep_buy),
                lot_amount_hkd=round(deep_buy * lot, 2),
                net_edge_after_fee_pct=round(((sell_t1 - deep_buy) / max(deep_buy, 0.01)) * 100.0 - fee_pct, 2),
                edge_ref_label_cn="至第一止盈扣费净空间",
                post_trade_avg_cost_hkd=_post_buy_avg(deep_buy),
                trigger_condition=f"受大盘或情绪拖累急跌触及 {deep_buy:.2f} HKD（近20日支撑 {snap.low_20d_prev:.2f} / EMA20 {snap.ema_20:.2f} 共振带）",
                execution_note=_buy_cost_note(
                    deep_buy,
                    "安全边际极高，适合左侧预埋条件单接针，跌破止损位前具备极佳盈亏比",
                ),
            ),
            HK1347PriceLevel(
                code="BUY_BREAKOUT",
                label="放量突破右侧追击位 (突破确认)",
                direction="BUY",
                badge_cn="🚀 右侧突破",
                price_hkd=breakout_buy,
                diff_from_last_pct=_diff_pct(breakout_buy),
                lot_amount_hkd=round(breakout_buy * lot, 2),
                net_edge_after_fee_pct=round(((sell_t2 - breakout_buy) / max(breakout_buy, 0.01)) * 100.0 - fee_pct, 2),
                edge_ref_label_cn="至第二止盈扣费净空间",
                post_trade_avg_cost_hkd=_post_buy_avg(breakout_buy),
                trigger_condition=f"带量突破 {breakout_buy:.2f} HKD（日内高点 {quote.high:.2f} / 箱体颈线）且量比 ≥ 1.25x（当前 {snap.vol_ratio_20d:.2f}x）",
                execution_note=_buy_cost_note(
                    breakout_buy,
                    "无量假突破切勿追高；必须满足成交额显著放大并站稳 15 分钟以上方可右侧加仓",
                ),
            ),
        ]

        sell_levels = [
            HK1347PriceLevel(
                code="SELL_T0",
                label="港股 T+0 日内冲高卖出位",
                direction="SELL",
                badge_cn="🔄 T+0 高抛",
                price_hkd=t0_sell,
                diff_from_last_pct=_diff_pct(t0_sell),
                lot_amount_hkd=round(t0_sell * lot, 2),
                net_edge_after_fee_pct=round(((t0_sell - ref_entry) / max(ref_entry, 0.01)) * 100.0 - fee_pct, 2),
                edge_ref_label_cn=sell_edge_label,
                trigger_condition=f"日内脉冲拉升触及 {t0_sell:.2f} HKD 且分时偏离均价线 > 2.5% 或遇前高抛压",
                execution_note=(
                    f"相对持仓成本({cost_price:.2f})扣费净结果 {((t0_sell - cost_price) / cost_price * 100.0 - fee_pct):+.2f}%；高抛后回踩 {ideal_buy:.2f} 接回可降低持仓均价"
                    if (has_pos and cost_price is not None)
                    else f"利用港股 T+0 回转机制锁利，已计入双边印花税及规费约 {fee_pct:.2f}%，高抛后可等回踩均价线接回"
                ),
            ),
            HK1347PriceLevel(
                code="SELL_TARGET_1",
                label="第一波段建议卖出目标位 (减仓50%)",
                direction="SELL",
                badge_cn="🎯 第一止盈",
                price_hkd=sell_t1,
                diff_from_last_pct=_diff_pct(sell_t1),
                lot_amount_hkd=round(sell_t1 * lot, 2),
                net_edge_after_fee_pct=round(((sell_t1 - ref_entry) / max(ref_entry, 0.01)) * 100.0 - fee_pct, 2),
                edge_ref_label_cn=sell_edge_label,
                trigger_condition=f"波段上攻触及 {sell_t1:.2f} HKD（20日箱体上沿 {snap.high_20d_prev:.2f} / 1.4x ATR 目标区）",
                execution_note=(
                    f"触达后相对持仓成本({cost_price:.2f})扣费净收益 {((sell_t1 - cost_price) / cost_price * 100.0 - fee_pct):+.2f}%，建议兑现一半仓位并将保护止损上移"
                    if (has_pos and cost_price is not None)
                    else "建议兑现一半仓位锁定净收益，剩余底仓将止损线上移至成本价上方博弈主升浪"
                ),
            ),
            HK1347PriceLevel(
                code="SELL_TARGET_2",
                label="第二波段主升止盈位 (清仓/大幅止盈)",
                direction="SELL",
                badge_cn="🏆 主升目标",
                price_hkd=sell_t2,
                diff_from_last_pct=_diff_pct(sell_t2),
                lot_amount_hkd=round(sell_t2 * lot, 2),
                net_edge_after_fee_pct=round(((sell_t2 - ref_entry) / max(ref_entry, 0.01)) * 100.0 - fee_pct, 2),
                edge_ref_label_cn=sell_edge_label,
                trigger_condition=f"半导体主线爆发、突破箱体后延伸至 {sell_t2:.2f} HKD（~2.6x ATR 情绪加速区 / RSI > 78）",
                execution_note="短中线情绪高潮兑现区，逢高分批落袋为安，防范获利盘集中回吐",
            ),
            HK1347PriceLevel(
                code="STOP_LOSS",
                label="硬性破位止损离场位 (风控底线)",
                direction="STOP",
                badge_cn="🛑 纪律止损",
                price_hkd=stop_loss,
                diff_from_last_pct=_diff_pct(stop_loss),
                lot_amount_hkd=round(stop_loss * lot, 2),
                net_edge_after_fee_pct=round(((stop_loss - ref_entry) / max(ref_entry, 0.01)) * 100.0 - fee_pct, 2),
                edge_ref_label_cn=sell_edge_label,
                trigger_condition=f"有效跌破 {stop_loss:.2f} HKD 且 30 分钟内无法收回（日内移动保护参考 {trailing_protect:.2f} HKD）",
                execution_note="港股无跌停板限制，一旦放量跌破硬止损位须无条件执行离场，绝不逆势死扛摊平",
            ),
        ]

        reasons: list[str] = []
        if cost_rationale_line:
            reasons.append(cost_rationale_line)
        if has_veto:
            reasons.extend(news_reasons)
        reasons.append(bias_cn)
        reasons.extend(snap.rationale[:2])
        reasons.append(
            f"跨市场锚定：科创板 688347.SH 现价 ¥{peer.a_price_cny:.2f} ({peer.a_pct_chg:+.2f}%)，"
            f"实时 AH 比价 {peer.ah_ratio_pct:.1f}（港股折价 {peer.h_discount_to_a_pct:.1f}%）"
        )
        if news_reasons and not has_veto:
            reasons.extend(news_reasons[:1])

        warnings = [
            f"港交所价位规则：当前股价档位最小变动单位为 {tick:.2f} HKD，每手 {lot} 股（1手约 {quote.lot_cost_hkd:,.0f} HKD）。",
            f"摩擦成本提示：港股双边印花税(0.1%×2) + 交易征费 + 佣金点差合计约 {fee_pct:.2f}%，日内 T+0 价差建议至少 > 1.2% 再执行。",
        ]
        if cost_warning_line:
            warnings.insert(0, cost_warning_line)
        if quote.amplitude_pct >= 6.0:
            warnings.append(
                f"高波动预警：今日日内振幅达 {quote.amplitude_pct:.2f}%（{quote.low:.2f}~{quote.high:.2f} HKD），请严格分批挂限价单，切忌满仓追涨。"
            )

        return HK1347ActionPlan(
            refreshed_at=as_of.strftime("%Y-%m-%d %H:%M:%S"),
            stance=stance,
            stance_cn=stance_cn,
            intraday_bias_cn=bias_cn,
            composite_score=comp_score,
            tech_score=round(snap.tech_score, 1),
            intraday_vwap_score=round(intraday_score, 1),
            flow_score=round(snap.flow_score, 1),
            ah_valuation_score=round(ah_score, 1),
            news_score=round(news_score, 1),
            ideal_buy_price=ideal_buy,
            aggressive_buy_price=agg_buy,
            deep_value_buy_price=deep_buy,
            breakout_buy_price=breakout_buy,
            buy_zone_low=buy_low,
            buy_zone_high=buy_high,
            intraday_t0_sell_price=t0_sell,
            sell_target_1_price=sell_t1,
            sell_target_2_price=sell_t2,
            stop_loss_price=stop_loss,
            trailing_protect_price=trailing_protect,
            reward_risk_ratio=rr_ratio,
            buy_levels=buy_levels,
            sell_levels=sell_levels,
            rationale=reasons[:5],
            risk_warnings=warnings,
        )

    def _build_position_analysis(
        self,
        sec_h: SecurityInfo,
        quote: HK1347QuoteSnapshot,
        tech: HK1347TechnicalMetrics,
        action_plan: HK1347ActionPlan,
        cost_price: float | None,
        shares: int = 1000,
    ) -> HK1347PositionAnalysis:
        lot = quote.lot_size
        eff_shares = max(int(shares or lot), 1)
        if cost_price is None or cost_price <= 0:
            return HK1347PositionAnalysis(
                has_position=False,
                cost_price=None,
                shares=eff_shares,
                lots=round(eff_shares / lot, 2),
                position_zone="FLAT",
                position_zone_cn="空仓观望 · 未设置持仓成本",
                primary_action_cn=(
                    f"当前处于空仓视角：建议围绕首选低吸位 {action_plan.ideal_buy_price:.2f} HKD 分批建仓，"
                    f"突破 {action_plan.breakout_buy_price:.2f} HKD 放量右侧跟进。"
                ),
                tactical_tips=[
                    f"建仓后可在上方输入实际持仓成本价，系统将实时切换为「保本解套 / 移动锁利 / 做T摊薄」专属决策。",
                    f"1手({lot:,}股)按现价约需 {quote.lot_cost_hkd:,.0f} HKD，双边印花税及规费约 {quote.round_trip_cost_pct:.2f}%。",
                ],
            )

        r_px = lambda x: self.rules.round_security_price(sec_h, max(x, quote.tick_size))
        cur_px = quote.last
        fee_pct = quote.round_trip_cost_pct
        cost_amt = round(cost_price * eff_shares, 2)
        mkt_val = round(cur_px * eff_shares, 2)
        gross_pnl_pct = round(((cur_px - cost_price) / cost_price) * 100.0, 2)
        net_pnl_pct = round(gross_pnl_pct - fee_pct, 2)
        net_pnl_hkd = round((cur_px - cost_price) * eff_shares - mkt_val * (fee_pct / 100.0), 2)
        breakeven_px = r_px(cost_price * (1.0 + fee_pct / 100.0))
        dist_be_pct = round(((breakeven_px - cur_px) / max(cur_px, 0.01)) * 100.0, 2)

        t0_sell = action_plan.intraday_t0_sell_price
        ideal_buy = action_plan.ideal_buy_price
        deep_buy = action_plan.deep_value_buy_price
        t0_gross_lot = (t0_sell - ideal_buy) * lot
        t0_fee_lot = ((t0_sell + ideal_buy) * 0.5 * lot) * (fee_pct / 100.0)
        t0_net_lot = round(max(0.0, t0_gross_lot - t0_fee_lot), 2)
        t0_reduce_per_sh = round(t0_net_lot / max(eff_shares, lot), 3)
        add_1lot_avg = round(
            (cost_price * eff_shares + ideal_buy * (1.0 + fee_pct * 0.5 / 100.0) * lot) / (eff_shares + lot),
            3,
        )

        if net_pnl_pct >= 3.5:
            zone = "PROFIT_CUSHION"
            zone_cn = f"💰 浮盈安全垫 ({net_pnl_pct:+.2f}%)"
            protect_stop = r_px(
                min(
                    cur_px - quote.tick_size,
                    max(
                        breakeven_px + 2 * quote.tick_size,
                        cost_price + 0.42 * (cur_px - cost_price),
                        action_plan.trailing_protect_price,
                    ),
                )
            )
            if action_plan.stance in ("SELL", "STRONG_SELL"):
                primary = (
                    f"盘面转弱但持仓净赚 {net_pnl_pct:+.2f}%（{net_pnl_hkd:+,.0f} HKD）："
                    f"建议现价或反抽 {t0_sell:.2f} HKD 先兑现至少 50% 仓位锁定利润，余仓严守 {protect_stop:.2f} HKD 锁利线。"
                )
            elif tech.vwap_deviation_pct > 2.0:
                primary = (
                    f"当前浮盈丰厚且分时高于均价线 +{tech.vwap_deviation_pct:.2f}%："
                    f"可在 {t0_sell:.2f}~{action_plan.sell_target_1_price:.2f} HKD 分批高抛部分仓位，勿高位追涨摊高 {cost_price:.2f} 的低成本优势。"
                )
            else:
                primary = (
                    f"成本优势显著（净浮盈 {net_pnl_pct:+.2f}% / {net_pnl_hkd:+,.0f} HKD）："
                    f"底仓拿稳博弈第一目标 {action_plan.sell_target_1_price:.2f} HKD，移动锁利止损上移至 {protect_stop:.2f} HKD。"
                )
            tips = [
                f"保本锁利纪律：含税费保本价为 {breakeven_px:.2f} HKD，建议将盯盘止损弹窗设为 {protect_stop:.2f} HKD，绝不让盈利单变亏损。",
                f"加仓评估：现价高于成本价，若在 {ideal_buy:.2f} HKD 加仓1手会将均价抬升至 {add_1lot_avg:.2f} HKD，仅宜做日内T+0快进快出。",
                f"波段兑现：触及 {action_plan.sell_target_1_price:.2f} HKD 建议减半锁利，卖后可在上方录入成交自动下调剩余底仓成本。",
            ]
        elif net_pnl_pct >= -1.5:
            zone = "NEAR_BREAKEVEN"
            zone_cn = f"⚖️ 成本线博弈 ({net_pnl_pct:+.2f}%)"
            protect_stop = action_plan.stop_loss_price
            primary = (
                f"现价紧贴持仓成本 {cost_price:.2f} HKD（含税保本价 {breakeven_px:.2f} HKD）："
                f"冲高至 {t0_sell:.2f} HKD 可高抛做T锁利，回踩至 {ideal_buy:.2f} HKD 再接回拉开成本安全垫。"
            )
            tips = [
                f"摩擦损耗提醒：港股双边税费约 {fee_pct:.2f}%，需站上 {breakeven_px:.2f} HKD 才算真正净盈利，避免在成本线 ±0.5% 内无效频繁换手。",
                f"做T降本测算：若按 {t0_sell:.2f} 卖 → {ideal_buy:.2f} 接回完成 1手 T+0，扣费净赚约 {t0_net_lot:,.0f} HKD（持仓均价可降 ~{t0_reduce_per_sh:.2f} HKD/股）。",
                f"风控底线：一旦有效跌破 {protect_stop:.2f} HKD 须果断止损，避免小幅摩擦演变为深套。",
            ]
        elif net_pnl_pct >= -7.0:
            zone = "LIGHT_DRAWDOWN"
            zone_cn = f"🛠️ 轻度浮亏 · 做T降本 ({net_pnl_pct:+.2f}%)"
            protect_stop = action_plan.stop_loss_price
            primary = (
                f"当前净浮亏 {net_pnl_pct:.2f}%（{net_pnl_hkd:+,.0f} HKD），距含税保本价 {breakeven_px:.2f} HKD 需反弹 {dist_be_pct:+.2f}%："
                f"优先利用港股 T+0 在 {ideal_buy:.2f} 低吸、反抽 {t0_sell:.2f} 高抛滚动摊薄成本。"
            )
            tips = [
                f"补仓摊薄测算：切忌在成本价附近过早补仓；回踩 {ideal_buy:.2f} HKD 补1手可将均价从 {cost_price:.2f} 降至 {add_1lot_avg:.2f} HKD。",
                f"日内做T收益：按 1手完成 {ideal_buy:.2f} 买 → {t0_sell:.2f} 卖（或先卖后买倒T），单次可摊薄均价约 {t0_reduce_per_sh:.2f} HKD/股。",
                f"破位纪律：若放量跌破硬止损 {protect_stop:.2f} HKD，应先减仓规避主跌段而非逆势加仓。",
            ]
        else:
            zone = "DEEP_DRAWDOWN"
            zone_cn = f"🚨 深度浮亏风控 ({net_pnl_pct:+.2f}%)"
            protect_stop = action_plan.stop_loss_price
            add_deep_avg = round(
                (cost_price * eff_shares + deep_buy * (1.0 + fee_pct * 0.5 / 100.0) * lot) / (eff_shares + lot),
                3,
            )
            primary = (
                f"当前较成本 {cost_price:.2f} HKD 净浮亏 {net_pnl_pct:.2f}%（需上涨 {dist_be_pct:+.2f}% 才到保本价 {breakeven_px:.2f} HKD）："
                f"严禁在弱势阴跌中盲目重仓补平，优先趁反抽 {t0_sell:.2f} HKD 先卖部分、回落 {ideal_buy:.2f}/{deep_buy:.2f} 接回做「倒T」降本。"
            )
            tips = [
                f"倒T降本优先：总仓位不变前提下，反抽 {t0_sell:.2f} HKD 卖出1手、回踩 {ideal_buy:.2f} HKD 买回，每次可削减成本约 {t0_reduce_per_sh:.2f} HKD/股。",
                f"严苛补仓条件：仅当急跌触及强支撑黄金坑 {deep_buy:.2f} HKD 且分时放量止跌时才考虑补仓（补1手后新均价 {add_deep_avg:.2f} HKD）。",
                f"底线保护：若连破 {protect_stop:.2f} HKD 强支撑且基本面/公告出现利空，须优先控制总仓位敞口。",
            ]

        return HK1347PositionAnalysis(
            has_position=True,
            cost_price=round(cost_price, 3),
            shares=eff_shares,
            lots=round(eff_shares / lot, 2),
            cost_amount_hkd=cost_amt,
            market_value_hkd=mkt_val,
            gross_pnl_pct=gross_pnl_pct,
            net_pnl_pct=net_pnl_pct,
            net_pnl_hkd=net_pnl_hkd,
            breakeven_price=breakeven_px,
            dist_to_breakeven_pct=dist_be_pct,
            protect_stop_price=protect_stop,
            add_one_lot_ideal_avg_cost=add_1lot_avg,
            t0_lot_net_profit_hkd=t0_net_lot,
            t0_cost_reduction_per_share=t0_reduce_per_sh,
            position_zone=zone,
            position_zone_cn=zone_cn,
            primary_action_cn=primary,
            tactical_tips=tips,
        )
