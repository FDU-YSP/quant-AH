from __future__ import annotations

from datetime import datetime, timedelta

from quant_ah.core.config import AppSettings
from quant_ah.core.market_rules import MarketRuleEngine
from quant_ah.core.models import (
    MarketType,
    PositionState,
    SecurityInfo,
    ShadowPosition,
    SignalAction,
    TradeSignal,
)
from quant_ah.data.storage import StateStore


class RiskGuard:
    """Enforces non-custodial signal safety rules: ST/penny ban, limit-up block, T+1 lock, HK fee hurdle, cooldown."""

    def __init__(
        self, settings: AppSettings, rule_engine: MarketRuleEngine, state_store: StateStore
    ) -> None:
        self.settings = settings
        self.rules = rule_engine
        self.store = state_store

    def validate_signal(
        self,
        sec: SecurityInfo,
        sig: TradeSignal,
        prev_close: float,
        avg_turnover_20d: float,
        open_pos: ShadowPosition | None = None,
        bypass_cooldown: bool = False,
    ) -> tuple[bool, TradeSignal, str]:
        # 1. Urgent risk exits & sell advisories pass except A-share T+1 intraday execution note
        if sig.action in (
            SignalAction.RISK_EXIT,
            SignalAction.STOP_LOSS,
            SignalAction.SELL,
            SignalAction.STRONG_SELL,
        ):
            if (
                sec.market == MarketType.A_SHARE
                and open_pos is not None
                and open_pos.state == PositionState.LOCKED_T0
            ):
                if sig.action in (SignalAction.RISK_EXIT, SignalAction.STRONG_SELL):
                    updated = sig.model_copy(
                        update={
                            "risk_note": "⚠️ A股T+1交割锁定中(今日新开仓)，请重点关注次日09:15集合竞价优先离场！"
                        }
                    )
                    return True, updated, "A股T+1次日竞价排雷预警放行"
                return False, sig, "A股T+1当日买入锁定期，拦截常规日内平仓信号"
            return True, sig, "卖出/风控信号放行"

        # 2. Universe compliance filter (ST, <1 HKD penny stock, illiquid trap)
        ok_univ, reason = self.rules.passes_universe_filter(sec, sig.trigger_price, avg_turnover_20d)
        if not ok_univ:
            return False, sig, reason

        # 3. A-share limit-up locked filter (cannot buy into sealed limit-up board)
        if self.rules.is_limit_up_locked(sec, sig.trigger_price, prev_close):
            marked = sig.model_copy(update={"fillable": False})
            return False, marked, "A股涨停封板无法成交，抑制追涨停信号"

        # 4. H-share round-trip friction hurdle
        if sec.market == MarketType.H_SHARE:
            gross_upside_pct = ((sig.target_price - sig.trigger_price) / max(sig.trigger_price, 0.01)) * 100.0
            rt_cost_pct = self.rules.estimate_round_trip_cost_pct(MarketType.H_SHARE, sig.trigger_price)
            net_upside_pct = gross_upside_pct - rt_cost_pct
            if net_upside_pct < self.settings.scoring.hk_min_expected_return_pct:
                return (
                    False,
                    sig,
                    f"港股扣费后净预期空间({net_upside_pct:.2f}%)低于摩擦保护门槛({self.settings.scoring.hk_min_expected_return_pct:.2f}%)",
                )

        # 5. Signal cooldown debounce
        if not bypass_cooldown:
            last_time = self.store.get_recent_signal_time(sec.symbol, "BUY")
            if last_time is not None:
                cooldown = timedelta(minutes=self.settings.risk.signal_cooldown_minutes)
                if (sig.created_at - last_time) < cooldown:
                    return False, sig, f"处于 {self.settings.risk.signal_cooldown_minutes} 分钟同向防抖冷却期内"

        return True, sig, "OK"
