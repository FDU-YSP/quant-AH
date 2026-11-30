from __future__ import annotations

from dataclasses import dataclass, field
import numpy as np
import pandas as pd

from quant_ah.analytics.cross_market.ah_spread import AHCrossMarketEngine
from quant_ah.analytics.ml_models.torch_scorer import TorchTemporalScorer
from quant_ah.analytics.technical.indicators import TechnicalFactorEngine
from quant_ah.core.config import AppSettings
from quant_ah.core.market_rules import MarketRuleEngine
from quant_ah.core.models import MarketType
from quant_ah.data.universe import SecurityMaster


@dataclass
class BacktestSummary:
    total_trades: int
    win_rate: float
    total_return_pct: float
    benchmark_return_pct: float
    excess_alpha_pct: float
    max_drawdown_pct: float
    sharpe_ratio: float
    unfillable_skipped_count: int
    equity_curve: list[float] = field(default_factory=list)


class FeeAwareBacktester:
    """Walk-forward daily backtester enforcing next-open execution, limit-up skip, and A/H real fees."""

    def __init__(
        self, settings: AppSettings, universe: SecurityMaster, rules: MarketRuleEngine
    ) -> None:
        self.settings = settings
        self.universe = universe
        self.rules = rules
        self.tech_engine = TechnicalFactorEngine()
        self.ah_engine = AHCrossMarketEngine()
        self.torch_scorer = TorchTemporalScorer()

    def run(
        self, bars_df: pd.DataFrame, holding_days: int = 5, hkd_cny_rate: float = 0.9245
    ) -> BacktestSummary:
        if bars_df.empty:
            return BacktestSummary(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0)

        trade_net_returns: list[float] = []
        skipped_limit_up = 0
        w = self.settings.scoring.weights
        buy_thresh = self.settings.scoring.thresholds.buy

        for sec in self.universe.all():
            sub = bars_df[bars_df["symbol"] == sec.symbol].sort_values("timestamp").reset_index(drop=True)
            if len(sub) < 40:
                continue

            avg_turn = float(sub["turnover"].tail(20).mean())
            ok, _ = self.rules.passes_universe_filter(sec, float(sub["close"].iloc[-1]), avg_turn)
            if not ok:
                continue

            paired_sub = (
                bars_df[bars_df["symbol"] == sec.paired_symbol].sort_values("timestamp").reset_index(drop=True)
                if sec.paired_symbol
                else pd.DataFrame()
            )
            paired_sec = self.universe.get(sec.paired_symbol) if sec.paired_symbol else None

            idx = 25
            while idx < len(sub) - holding_days - 1:
                window = sub.iloc[: idx + 1]
                t_bonus = self.torch_scorer.score_bonus(window)
                snap = self.tech_engine.evaluate(window, torch_bonus=t_bonus)
                if snap is None:
                    idx += 1
                    continue

                # Point-in-time cross-market AH score up to `window` timestamp
                ah_score = self.ah_engine.neutral_score_for_single_market(sec)
                if paired_sec and not paired_sub.empty:
                    cur_ts = window["timestamp"].iloc[-1]
                    p_win = paired_sub[paired_sub["timestamp"] <= cur_ts]
                    a_s, h_s = (sec, paired_sec) if sec.market == MarketType.A_SHARE else (paired_sec, sec)
                    a_w, h_w = (window, p_win) if sec.market == MarketType.A_SHARE else (p_win, window)
                    pm = self.ah_engine.compute_pair_metrics(a_s, h_s, a_w, h_w, hkd_cny_rate)
                    if pm:
                        ah_score = pm.h_leg_score if sec.market == MarketType.H_SHARE else pm.a_leg_score

                # Normalize composite score across Tech + Flow + AH (neutral news baseline = 65 in historical bars)
                composite = (
                    w.technical * snap.tech_score
                    + w.smart_flow * snap.flow_score
                    + w.cross_market_ah * ah_score
                    + w.news_catalyst * 65.0
                )

                if composite >= buy_thresh and snap.vol_ratio_20d >= 1.25:
                    # Signal generated at bar `idx` close -> Executed at `idx + 1` OPEN (zero look-ahead!)
                    next_bar = sub.iloc[idx + 1]
                    entry_open = float(next_bar["open"])
                    prev_c = float(sub.iloc[idx]["close"])

                    if self.rules.is_limit_up_locked(sec, entry_open, prev_c):
                        skipped_limit_up += 1
                        idx += 1
                        continue

                    # Enforce HKEX round-trip friction hurdle (skip low-expectancy noisy trades)
                    stop_p = entry_open - self.settings.risk.atr_stop_multiplier * snap.atr_14
                    target_p = entry_open + self.settings.risk.atr_target_multiplier * snap.atr_14
                    fee_pct = self.rules.estimate_round_trip_cost_pct(sec.market, entry_open)
                    if sec.market == MarketType.H_SHARE:
                        expected_net = ((target_p - entry_open) / max(entry_open, 0.01)) * 100.0 - fee_pct
                        if expected_net < self.settings.scoring.hk_min_expected_return_pct:
                            idx += 1
                            continue

                    exit_bar = sub.iloc[idx + 1 + holding_days]
                    exit_close = float(exit_bar["close"])
                    # Intra-window Chandelier trailing stop & 4.2x ATR target check (respecting A-share T+1: earliest exit at idx + 2)
                    stop_start = idx + 2 if sec.market == MarketType.A_SHARE else idx + 1
                    highest_seen = entry_open
                    for hold_i in range(stop_start, idx + 1 + holding_days):
                        bar_high = float(sub.iloc[hold_i]["high"])
                        bar_low = float(sub.iloc[hold_i]["low"])
                        highest_seen = max(highest_seen, bar_high)
                        trail_stop = max(stop_p, highest_seen - self.settings.risk.atr_stop_multiplier * snap.atr_14)
                        if bar_low <= trail_stop:
                            exit_close = trail_stop
                            break
                        if bar_high >= target_p:
                            exit_close = target_p
                            break

                    gross_pct = ((exit_close - entry_open) / max(entry_open, 0.01)) * 100.0
                    net_pct = gross_pct - fee_pct
                    trade_net_returns.append(net_pct)
                    idx += holding_days + 1
                else:
                    idx += 1

        if not trade_net_returns:
            return BacktestSummary(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, skipped_limit_up)

        rets_arr = np.array(trade_net_returns, dtype=float) / 100.0
        # Portfolio compounded with 20% position sizing per signal
        sized_rets = rets_arr * 0.20
        equity = np.cumprod(1.0 + sized_rets)
        peaks = np.maximum.accumulate(equity)
        drawdowns = (equity - peaks) / peaks
        max_dd_pct = float(np.min(drawdowns) * 100.0)

        total_ret_pct = float((equity[-1] - 1.0) * 100.0)
        # Equal-weight universe buy-and-hold benchmark
        bench_list = []
        for sec in self.universe.all():
            if sec.is_st or sec.symbol == "08999.HK":
                continue
            s_df = bars_df[bars_df["symbol"] == sec.symbol].sort_values("timestamp")
            if len(s_df) >= 26:
                bench_list.append(
                    (float(s_df["close"].iloc[-1]) / float(s_df["close"].iloc[25]) - 1.0) * 100.0
                )
        bench_pct = float(np.mean(bench_list)) if bench_list else 0.0

        std_r = float(np.std(sized_rets)) or 1e-6
        sharpe = float((np.mean(sized_rets) / std_r) * np.sqrt(max(len(sized_rets), 1)))
        win_rate = float(np.mean(rets_arr > 0))
        curve_pts = [1.0] + [round(float(x), 4) for x in equity[-19:]]

        return BacktestSummary(
            total_trades=len(trade_net_returns),
            win_rate=round(win_rate, 4),
            total_return_pct=round(total_ret_pct, 2),
            benchmark_return_pct=round(bench_pct, 2),
            excess_alpha_pct=round(total_ret_pct - bench_pct, 2),
            max_drawdown_pct=round(max_dd_pct, 2),
            sharpe_ratio=round(sharpe, 2),
            unfillable_skipped_count=skipped_limit_up,
            equity_curve=curve_pts,
        )
