from __future__ import annotations

from datetime import datetime
import hashlib
import pandas as pd

from quant_ah.analytics.cross_market.ah_spread import AHCrossMarketEngine, AHPremiumMetrics
from quant_ah.analytics.ml_models.torch_scorer import TorchTemporalScorer
from quant_ah.analytics.nlp_news.funnel import NewsEventFunnel
from quant_ah.analytics.technical.indicators import TechnicalFactorEngine
from quant_ah.core.config import AppSettings
from quant_ah.core.market_rules import MarketRuleEngine
from quant_ah.core.models import (
    AssetType,
    MarketType,
    NewsEvent,
    PositionState,
    SecurityInfo,
    ShadowPosition,
    SignalAction,
    TradeSignal,
)
from quant_ah.data.storage import StateStore
from quant_ah.data.universe import SecurityMaster
from quant_ah.risk.guard import RiskGuard


class SignalSynthesizer:
    """Combines Technical, Smart Flow, AH Cross-Market, and News Catalyst scores into closed-loop signals."""

    def __init__(
        self,
        settings: AppSettings,
        universe: SecurityMaster,
        rule_engine: MarketRuleEngine,
        state_store: StateStore,
    ) -> None:
        self.settings = settings
        self.universe = universe
        self.rules = rule_engine
        self.store = state_store
        self.tech_engine = TechnicalFactorEngine()
        self.ah_engine = AHCrossMarketEngine()
        self.news_funnel = NewsEventFunnel(settings)
        self.torch_scorer = TorchTemporalScorer()
        self.risk_guard = RiskGuard(settings, rule_engine, state_store)

    def scan(
        self,
        bars_df: pd.DataFrame,
        raw_news: list[NewsEvent],
        hkd_cny_rate: float,
        as_of: datetime,
        bypass_cooldown: bool = False,
    ) -> tuple[list[TradeSignal], dict[str, AHPremiumMetrics]]:
        analyzed_news = self.news_funnel.analyze_events(raw_news)
        self.store.save_news_fingerprints(analyzed_news)
        regime_mult, _ = self.store.get_latest_regime_multiplier()

        # Precompute AH pair metrics
        ah_map: dict[str, AHPremiumMetrics] = {}
        for a_sec, h_sec in self.universe.ah_pairs():
            a_sub = bars_df[bars_df["symbol"] == a_sec.symbol]
            h_sub = bars_df[bars_df["symbol"] == h_sec.symbol]
            m = self.ah_engine.compute_pair_metrics(a_sec, h_sec, a_sub, h_sub, hkd_cny_rate)
            if m:
                ah_map[a_sec.symbol] = m
                ah_map[h_sec.symbol] = m

        open_positions = {p.symbol: p for p in self.store.get_open_shadow_positions()}
        emitted_signals: list[TradeSignal] = []

        # Pre-evaluate technical snapshots & sector average strength for sector resonance
        tech_cache: dict[str, object] = {}
        sector_scores: dict[str, list[float]] = {}
        for sec in self.universe.all():
            sub_df = bars_df[bars_df["symbol"] == sec.symbol]
            if sub_df.empty:
                continue
            torch_bonus = self.torch_scorer.score_bonus(sub_df)
            snap = self.tech_engine.evaluate(sub_df, torch_bonus=torch_bonus)
            if snap is not None:
                tech_cache[sec.symbol] = snap
                if sec.asset_type == AssetType.STOCK and not sec.is_st and sec.symbol != "08999.HK":
                    sector_scores.setdefault(sec.sector, []).append(
                        0.6 * snap.tech_score + 0.4 * snap.flow_score
                    )

        sector_heat_map = {
            k: sum(vals) / len(vals) for k, vals in sector_scores.items() if vals
        }
        csi300_snap = tech_cache.get("510300.SH")
        bench_20d = csi300_snap.ret_20d_pct if csi300_snap is not None else 0.0  # type: ignore[attr-defined]

        for sec in self.universe.all():
            tech_snap = tech_cache.get(sec.symbol)  # type: ignore[assignment]
            if tech_snap is None:
                continue

            news_score, has_veto, news_reasons = self.news_funnel.aggregate_symbol_news(
                sec.symbol, analyzed_news
            )
            sec_heat = sector_heat_map.get(sec.sector, 52.0)

            # Cross-market AH score (for stocks) or CSI300 relative-strength Alpha score (for ETFs)
            pair_m = ah_map.get(sec.symbol)
            if sec.asset_type == AssetType.ETF:
                alpha_20d = tech_snap.ret_20d_pct - bench_20d
                ah_score = max(15.0, min(96.0, 55.0 + alpha_20d * 3.8))
                ah_reason = (
                    f"场内ETF相对沪深300近20日超额 Alpha {alpha_20d:+.2f}% ({'T+0可回转·' if sec.t0_tradable else ''}免印花税)"
                )
            elif pair_m:
                ah_score = pair_m.h_leg_score if sec.market == MarketType.H_SHARE else pair_m.a_leg_score
                ah_reason = pair_m.rationale_h if sec.market == MarketType.H_SHARE else pair_m.rationale_a
            else:
                ah_score = self.ah_engine.neutral_score_for_single_market(sec)
                ah_reason = "港股通核心流动性标的" if sec.market == MarketType.H_SHARE else "沪深核心流动性标的"

            w = self.settings.scoring.weights
            sector_adj = (sec_heat - 52.0) * 0.22
            if sec.asset_type == AssetType.ETF:
                raw_composite = (
                    0.38 * tech_snap.tech_score
                    + 0.24 * tech_snap.flow_score
                    + 0.22 * sec_heat
                    + 0.16 * ah_score
                )
            else:
                raw_composite = (
                    w.technical * tech_snap.tech_score
                    + w.smart_flow * tech_snap.flow_score
                    + w.cross_market_ah * ah_score
                    + w.news_catalyst * news_score
                    + sector_adj
                )
            final_score = 0.0 if has_veto else round(min(100.0, max(0.0, raw_composite * regime_mult)), 2)

            existing_pos = open_positions.get(sec.symbol)

            # On live today scans, latest_price IS the exact real-time exchange quote;
            # on historical EOD bar replays (< today), approximate intraday fill via VWAP blend
            is_historical_intraday = (as_of.date() < datetime.now().date()) and (
                as_of.hour < 15 or (sec.market == MarketType.H_SHARE and as_of.hour < 16)
            )
            intraday_price = (
                (tech_snap.vwap * 0.6 + tech_snap.latest_price * 0.4)
                if is_historical_intraday
                else tech_snap.latest_price
            )

            # A) Check SELL / STRONG_SELL / STOP_LOSS / RISK_EXIT first
            hit_stop = existing_pos is not None and tech_snap.latest_price <= existing_pos.stop_loss_price
            hit_target = existing_pos is not None and max(intraday_price, tech_snap.latest_price) >= existing_pos.target_price
            thresh = self.settings.scoring.thresholds
            ok_univ_for_sell, _ = self.rules.passes_universe_filter(
                sec, intraday_price, tech_snap.avg_turnover_20d
            )
            proactive_breakdown = (
                ok_univ_for_sell
                and existing_pos is None
                and (
                    final_score <= thresh.sell
                    or (
                        tech_snap.latest_price <= tech_snap.low_20d_prev * 0.998
                        and tech_snap.vol_ratio_20d >= 1.35
                    )
                )
            )

            if has_veto or hit_stop or hit_target or proactive_breakdown:
                if has_veto:
                    exit_action, exit_source = SignalAction.RISK_EXIT, "RISK_CONTROL"
                    exit_reasons = news_reasons + tech_snap.rationale[:2]
                elif hit_stop:
                    exit_action, exit_source = SignalAction.STOP_LOSS, "RISK_CONTROL"
                    exit_reasons = [f"跌破移动止损保护线 {existing_pos.stop_loss_price:.3f}，严格执行纪律离场"] + tech_snap.rationale[:1]
                elif hit_target:
                    exit_action, exit_source = SignalAction.SELL, "TAKE_PROFIT"
                    exit_reasons = [f"触及阶段止盈目标位 {existing_pos.target_price:.3f}，建议分批落袋为安"] + tech_snap.rationale[:1]
                else:
                    exit_action = (
                        SignalAction.STRONG_SELL if final_score < 35.0 else SignalAction.SELL
                    )
                    exit_source = "TREND_BREAKDOWN_SELL"
                    exit_reasons = [
                        f"量价走弱或破位(综合分 {final_score:.1f})，建议现价/反抽逢高卖出规避"
                    ] + tech_snap.rationale[:2]

                exit_sig = self._build_signal(
                    sec=sec,
                    as_of=as_of,
                    action=exit_action,
                    source_strategy=exit_source,
                    score=final_score,
                    price=intraday_price,
                    atr=tech_snap.atr_14,
                    rationale=exit_reasons,
                )
                ok, checked_sig, _ = self.risk_guard.validate_signal(
                    sec,
                    exit_sig,
                    tech_snap.prev_close,
                    tech_snap.avg_turnover_20d,
                    open_pos=existing_pos,
                    bypass_cooldown=bypass_cooldown,
                )
                if ok:
                    self.store.save_signal(checked_sig)
                    if existing_pos is not None and existing_pos.state != PositionState.LOCKED_T0:
                        self.store.upsert_shadow_position(
                            existing_pos.model_copy(update={"state": PositionState.CLOSED})
                        )
                    emitted_signals.append(checked_sig)
                continue

            # B) Check BUY / STRONG_BUY entry candidates (both Stocks and ETFs)
            buy_th = thresh.buy - (1.5 if sec.asset_type == AssetType.ETF else 0.0)
            strong_buy_th = thresh.strong_buy - (1.5 if sec.asset_type == AssetType.ETF else 0.0)
            if final_score >= buy_th and existing_pos is None:
                action = SignalAction.STRONG_BUY if final_score >= strong_buy_th else SignalAction.BUY
                source = (
                    "ETF_SECTOR_MOMENTUM"
                    if sec.asset_type == AssetType.ETF
                    else self._classify_source_strategy(tech_snap.tech_score, ah_score, news_score)
                )
                reasons = (
                    ([f"所属【{sec.sector}】板块景气度领先(热度 {sec_heat:.0f})"] if sec_heat >= 58.0 else [])
                    + tech_snap.rationale[:2]
                    + ([ah_reason] if (sec.asset_type == AssetType.ETF or ah_score >= 65.0) else [])
                    + news_reasons[:1]
                )
                buy_sig = self._build_signal(
                    sec=sec,
                    as_of=as_of,
                    action=action,
                    source_strategy=source,
                    score=final_score,
                    price=intraday_price,
                    atr=tech_snap.atr_14,
                    rationale=reasons,
                )
                ok, checked_sig, _ = self.risk_guard.validate_signal(
                    sec,
                    buy_sig,
                    tech_snap.prev_close,
                    tech_snap.avg_turnover_20d,
                    open_pos=None,
                    bypass_cooldown=bypass_cooldown,
                )
                if ok:
                    self.store.save_signal(checked_sig)
                    init_state = (
                        PositionState.LOCKED_T0
                        if sec.market == MarketType.A_SHARE
                        else PositionState.TRADABLE_T0
                    )
                    self.store.upsert_shadow_position(
                        ShadowPosition(
                            symbol=sec.symbol,
                            name=sec.name,
                            market=sec.market,
                            entry_signal_id=checked_sig.signal_id,
                            entry_date=as_of.date(),
                            entry_price=checked_sig.trigger_price,
                            current_price=checked_sig.trigger_price,
                            highest_price=checked_sig.trigger_price,
                            stop_loss_price=checked_sig.stop_loss_price,
                            target_price=checked_sig.target_price,
                            state=init_state,
                            unrealized_pnl_pct=0.0,
                        )
                    )
                    emitted_signals.append(checked_sig)

        emitted_signals.sort(
            key=lambda s: (s.action in (SignalAction.RISK_EXIT, SignalAction.STRONG_SELL), s.composite_score),
            reverse=True,
        )
        return emitted_signals, ah_map

    @staticmethod
    def _classify_source_strategy(tech_s: float, ah_s: float, news_s: float) -> str:
        if tech_s >= 72.0 and news_s >= 68.0:
            return "RESONANCE_QUANT_NEWS"
        if ah_s >= 80.0 and tech_s >= 65.0:
            return "AH_PREMIUM_REVERSION"
        if news_s >= 74.0:
            return "NEWS_CATALYST"
        return "TREND_MOMENTUM"

    def _build_signal(
        self,
        sec: SecurityInfo,
        as_of: datetime,
        action: SignalAction,
        source_strategy: str,
        score: float,
        price: float,
        atr: float,
        rationale: list[str],
    ) -> TradeSignal:
        trig = self.rules.round_security_price(sec, price)
        entry_low = self.rules.round_security_price(sec, price * 0.995)
        entry_high = self.rules.round_security_price(sec, price * 1.005)
        is_exit = action in (
            SignalAction.SELL,
            SignalAction.STRONG_SELL,
            SignalAction.STOP_LOSS,
            SignalAction.RISK_EXIT,
        )
        if is_exit:
            stop_p = self.rules.round_security_price(sec, price + 1.4 * atr)
            target_p = self.rules.round_security_price(sec, max(0.01, price - 2.2 * atr))
        else:
            stop_mult = 1.75 if sec.asset_type == AssetType.ETF else self.settings.risk.atr_stop_multiplier
            target_mult = 3.3 if sec.asset_type == AssetType.ETF else self.settings.risk.atr_target_multiplier
            stop_p = self.rules.round_security_price(sec, max(0.005, price - stop_mult * atr))
            target_p = self.rules.round_security_price(sec, price + target_mult * atr)

        rt_cost = self.rules.estimate_round_trip_cost_pct(sec.market, trig, asset_type=sec.asset_type)
        ccy = sec.currency
        if sec.asset_type == AssetType.ETF:
            t_str = "支持 T+0 日内回转" if sec.t0_tradable else "T+1 交割"
            rule_tag = f"A股场内ETF ({t_str}，免征印花税，0.001元报价精度，双边预估成本 {rt_cost:.2f}%)。"
        elif sec.market == MarketType.A_SHARE:
            rule_tag = f"A股 T+1 交割 (来回预估成本 {rt_cost:.2f}%)，当日买入次一交易日方可卖出。"
        else:
            rule_tag = f"港股 T+0 交割 (每手 {sec.lot_size} 股，双边印花税+点差成本约 {rt_cost:.2f}%)，勿盲目追高。"

        raw_id = f"{sec.symbol}-{action.value}-{as_of.strftime('%Y%m%d%H%M')}"
        sig_id = hashlib.sha1(raw_id.encode("utf-8")).hexdigest()[:12]

        return TradeSignal(
            signal_id=sig_id,
            created_at=as_of,
            symbol=sec.symbol,
            name=sec.name,
            paired_symbol=sec.paired_symbol,
            market=sec.market,
            action=action,
            source_strategy=source_strategy,
            composite_score=score,
            trigger_price=trig,
            entry_low=entry_low,
            entry_high=entry_high,
            stop_loss_price=stop_p,
            target_price=target_p,
            lot_size=sec.lot_size,
            horizon=(
                "即时/逢高卖出规避"
                if is_exit
                else f"{'ETF波段配置' if sec.asset_type == AssetType.ETF else '短中线波段'} ({ccy})"
            ),
            rationale=rationale or ["多因子综合评分达标"],
            risk_note=rule_tag,
            fillable=True,
        )
