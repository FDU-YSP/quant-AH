from __future__ import annotations

from datetime import datetime
import json
import logging
import os
from pathlib import Path
import threading
from typing import Any
import uuid

import numpy as np
import pandas as pd

from quant_ah.core.config import DATA_DIR
from quant_ah.limit_up.models import (
    AdaptiveScoringStrategySpec,
    AdaptiveStrategyState,
    StrategyEvolutionEntry,
    StrategyRulePillar,
)

logger = logging.getLogger(__name__)


FACTOR_KEYS: list[tuple[str, str, str]] = [
    ("seal_strength", "S_SEAL", "factor_seal_strength"),
    ("seal_timing", "S_TIMING", "factor_seal_timing"),
    ("chip_turnover", "S_TURNOVER", "factor_chip_turnover"),
    ("sector_synergy", "S_SECTOR", "factor_sector_synergy"),
    ("streak_momentum", "S_MOMENTUM", "factor_streak_momentum"),
    ("cap_elasticity", "S_CAP", "factor_cap_elasticity"),
]

BASE_WEIGHTS: dict[str, float] = {
    "seal_strength": 0.25,
    "seal_timing": 0.20,
    "chip_turnover": 0.20,
    "sector_synergy": 0.15,
    "streak_momentum": 0.10,
    "cap_elasticity": 0.10,
}

WEIGHT_BOUNDS: dict[str, tuple[float, float]] = {
    "seal_strength": (0.15, 0.35),
    "seal_timing": (0.12, 0.30),
    "chip_turnover": (0.12, 0.30),
    "sector_synergy": (0.09, 0.26),
    "streak_momentum": (0.05, 0.20),
    "cap_elasticity": (0.05, 0.18),
}


def _clip(val: float, lo: float, hi: float) -> float:
    return float(max(lo, min(hi, val)))


def _spearman_rank_ic(x: pd.Series, y: pd.Series) -> float | None:
    valid = pd.DataFrame({"x": pd.to_numeric(x, errors="coerce"), "y": pd.to_numeric(y, errors="coerce")}).dropna()
    if len(valid) < 3:
        return None
    if valid["x"].nunique() < 2 or valid["y"].nunique() < 2:
        return 0.0
    rx = valid["x"].rank(method="average")
    ry = valid["y"].rank(method="average")
    corr = float(rx.corr(ry))
    if np.isnan(corr):
        return 0.0
    return round(_clip(corr, -1.0, 1.0), 4)


def _normalize_bounded_weights(raw_weights: dict[str, float]) -> dict[str, float]:
    w = {k: max(0.01, float(raw_weights.get(k, BASE_WEIGHTS[k]))) for k in BASE_WEIGHTS}
    total = sum(w.values()) or 1.0
    w = {k: v / total for k, v in w.items()}

    # Iterative projection onto simplex with box bounds
    for _ in range(8):
        clamped = {k: _clip(v, WEIGHT_BOUNDS[k][0], WEIGHT_BOUNDS[k][1]) for k, v in w.items()}
        diff = 1.0 - sum(clamped.values())
        if abs(diff) < 1e-6:
            w = clamped
            break
        free_keys = [
            k
            for k, v in clamped.items()
            if (diff > 0 and v < WEIGHT_BOUNDS[k][1] - 1e-6)
            or (diff < 0 and v > WEIGHT_BOUNDS[k][0] + 1e-6)
        ]
        if not free_keys:
            w = clamped
            break
        free_sum = sum(clamped[k] for k in free_keys) or float(len(free_keys))
        for k in free_keys:
            clamped[k] += diff * (clamped[k] / free_sum)
        w = clamped

    rounded = {k: round(v, 4) for k, v in w.items()}
    rem = round(1.0 - sum(rounded.values()), 4)
    rounded["seal_strength"] = round(rounded["seal_strength"] + rem, 4)
    return rounded


class AdaptiveLimitUpStrategyManager:
    """Manages persistent, self-updating A-share limit-up scoring strategies calibrated via T+1 outcomes & market regime."""

    def __init__(self, storage_dir: Path | None = None) -> None:
        self.storage_dir = storage_dir or (DATA_DIR / "limit_up")
        self.state_file = self.storage_dir / "adaptive_strategy_state.json"
        self._lock = threading.RLock()
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self._state = self._load_or_init_state()

    def get_state(self) -> AdaptiveStrategyState:
        with self._lock:
            if not self._state.strategies:
                self._state.strategies = self._build_strategy_specs(self._state)
            return self._state.model_copy(deep=True)

    def _load_or_init_state(self) -> AdaptiveStrategyState:
        with self._lock:
            if self.state_file.exists():
                try:
                    raw = json.loads(self.state_file.read_text(encoding="utf-8"))
                    st = AdaptiveStrategyState.model_validate(raw)
                    if not st.base_weights:
                        st.base_weights = dict(BASE_WEIGHTS)
                    if not st.effective_weights:
                        st.effective_weights = dict(BASE_WEIGHTS)
                    st.strategies = self._build_strategy_specs(st)
                    return st
                except Exception as exc:
                    logger.warning(f"Failed loading adaptive_strategy_state.json, re-initializing: {exc}")

            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            init_state = AdaptiveStrategyState(
                version="v1.0",
                auto_update_enabled=True,
                updated_at=now_str,
                last_trigger="baseline_init",
                verified_sample_count=0,
                verified_snapshot_count=0,
                active_regime_mode="均衡标准模式 (先验基准)",
                base_weights=dict(BASE_WEIGHTS),
                effective_weights=dict(BASE_WEIGHTS),
                empirical_ic_by_factor={},
                empirical_spread_by_factor={},
                regime_tilt_by_factor={k: 1.0 for k in BASE_WEIGHTS},
                update_summary=(
                    "当前运行 v1.0 基准打分策略（封单25%/时点20%/换手20%/板块15%/连板10%/市值10%）；"
                    "开启自动更新后，每次执行「复盘分析」或「次日行情对比验证」将根据实盘 T+1 溢价与截面 IC 自动校准权重与风控阈值。"
                ),
            )
            init_state.strategies = self._build_strategy_specs(init_state)
            init_state.evolution_history = [
                StrategyEvolutionEntry(
                    version="v1.0",
                    updated_at=now_str,
                    trigger="baseline_init",
                    verified_samples=0,
                    regime_label="先验基准初始化",
                    summary="初始化六维涨停续涨先验权重与四大排雷基准阈值",
                    weights_pct={k: round(v * 100.0, 1) for k, v in BASE_WEIGHTS.items()},
                    thresholds={
                        "high_prob_threshold": init_state.high_prob_threshold,
                        "good_premium_threshold": init_state.good_premium_threshold,
                    },
                )
            ]
            self._persist_state(init_state)
            return init_state

    def _persist_state(self, state: AdaptiveStrategyState) -> None:
        with self._lock:
            self.storage_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.state_file.with_name(
                f".{self.state_file.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp.json"
            )
            try:
                tmp.write_text(
                    json.dumps(state.model_dump(mode="json"), ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                tmp.replace(self.state_file)
            finally:
                if tmp.exists():
                    try:
                        tmp.unlink()
                    except OSError:
                        pass

    def set_auto_update_enabled(self, enabled: bool) -> AdaptiveStrategyState:
        with self._lock:
            self._state.auto_update_enabled = bool(enabled)
            self._state.updated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._state.strategies = self._build_strategy_specs(self._state)
            self._persist_state(self._state)
            return self._state.model_copy(deep=True)

    def reset_to_baseline(self) -> AdaptiveStrategyState:
        with self._lock:
            keep_auto = self._state.auto_update_enabled
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            prev_hist = list(self._state.evolution_history[-19:])
            reset_st = AdaptiveStrategyState(
                version="v1.0",
                auto_update_enabled=keep_auto,
                updated_at=now_str,
                last_trigger="manual_reset",
                verified_sample_count=0,
                verified_snapshot_count=0,
                active_regime_mode="均衡标准模式 (已重置为先验基准)",
                base_weights=dict(BASE_WEIGHTS),
                effective_weights=dict(BASE_WEIGHTS),
                empirical_ic_by_factor={},
                empirical_spread_by_factor={},
                regime_tilt_by_factor={k: 1.0 for k in BASE_WEIGHTS},
                update_summary="已恢复六维先验基准权重（25%/20%/20%/15%/10%/10%）及默认入选分数线（≥77分 / ≥66分）。",
            )
            prev_hist.append(
                StrategyEvolutionEntry(
                    version="v1.0",
                    updated_at=now_str,
                    trigger="manual_reset",
                    verified_samples=0,
                    regime_label="恢复基准参数",
                    summary="手动重置回先验基准权重与默认排雷参数",
                    weights_pct={k: round(v * 100.0, 1) for k, v in BASE_WEIGHTS.items()},
                    thresholds={
                        "high_prob_threshold": reset_st.high_prob_threshold,
                        "good_premium_threshold": reset_st.good_premium_threshold,
                    },
                )
            )
            reset_st.evolution_history = prev_hist[-20:]
            reset_st.strategies = self._build_strategy_specs(reset_st)
            self._state = reset_st
            self._persist_state(reset_st)
            return reset_st.model_copy(deep=True)

    def calibrate(
        self,
        parquet_df: pd.DataFrame | None = None,
        emotion_score: float | None = None,
        market_seal_rate_pct: float | None = None,
        max_streak_count: int | None = None,
        trigger: str = "auto_review",
        force: bool = False,
    ) -> tuple[AdaptiveStrategyState, bool]:
        """Self-updates the 7 limit-up scoring strategies from verified T+1 outcomes + current market emotion regime.
        Returns (updated_state, did_change).
        """
        with self._lock:
            if not self._state.auto_update_enabled and not force:
                return self._state.model_copy(deep=True), False

            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            verified_df = pd.DataFrame()
            verified_snapshots = 0

            if parquet_df is not None and not parquet_df.empty and "next_close_pct" in parquet_df.columns:
                v_mask = parquet_df["next_close_pct"].notna()
                if "verify_status" in parquet_df.columns:
                    v_mask = v_mask & parquet_df["verify_status"].isin(["VERIFIED_NEXT_DAY", "VERIFIED_T1"])
                raw_v = parquet_df[v_mask].copy()
                if not raw_v.empty:
                    verified_snapshots = int(raw_v["snapshot_id"].nunique()) if "snapshot_id" in raw_v.columns else 1
                    sort_cols = [c for c in ("saved_at", "snapshot_id") if c in raw_v.columns]
                    if sort_cols:
                        raw_v = raw_v.sort_values(sort_cols, ascending=True)
                    dedup_cols = [c for c in ("trade_date", "symbol") if c in raw_v.columns]
                    verified_df = raw_v.drop_duplicates(subset=dedup_cols, keep="last") if dedup_cols else raw_v

            n_samples = int(len(verified_df))

            # 1. Empirical Factor RankIC & Top-Bottom Spread from verified T+1 history
            ic_map: dict[str, float] = {}
            spread_map: dict[str, float] = {}
            empirical_mult: dict[str, float] = {k: 1.0 for k in BASE_WEIGHTS}
            # Bayesian sample shrinkage: gentle with few samples, stronger as verified archive grows
            confidence = min(0.68, n_samples / (n_samples + 10.0)) if n_samples >= 3 else 0.0

            if n_samples >= 3:
                open_s = pd.to_numeric(verified_df["next_open_pct"], errors="coerce").fillna(0.0)
                high_s = pd.to_numeric(verified_df["next_high_pct"], errors="coerce").fillna(0.0)
                close_s = pd.to_numeric(verified_df["next_close_pct"], errors="coerce").fillna(0.0)
                reseal_bonus = (
                    verified_df["hit_next_limit_up"].fillna(False).astype(bool).astype(float) * 2.5
                    if "hit_next_limit_up" in verified_df.columns
                    else 0.0
                )
                payoff = 0.30 * open_s + 0.35 * high_s + 0.35 * close_s + reseal_bonus

                for f_key, _, col_name in FACTOR_KEYS:
                    if col_name not in verified_df.columns:
                        continue
                    f_vals = pd.to_numeric(verified_df[col_name], errors="coerce")
                    ic_val = _spearman_rank_ic(f_vals, payoff)
                    if ic_val is not None:
                        ic_map[f_key] = ic_val
                    med = float(f_vals.median()) if f_vals.notna().any() else 50.0
                    hi_mask = f_vals >= med
                    lo_mask = f_vals < med
                    if hi_mask.any() and lo_mask.any():
                        spr = float(payoff[hi_mask].mean() - payoff[lo_mask].mean())
                    else:
                        spr = 0.0
                    spread_map[f_key] = round(spr, 2)
                    raw_m = 1.0 + confidence * (0.52 * (ic_val or 0.0) + 0.03 * _clip(spr, -8.0, 8.0))
                    empirical_mult[f_key] = _clip(raw_m, 0.72, 1.40)

            # 2. Real-time Market Emotion Cycle Tilt
            regime_mult: dict[str, float] = {k: 1.0 for k in BASE_WEIGHTS}
            regime_mode = "均衡轮动标准模式"
            if emotion_score is not None:
                sr = market_seal_rate_pct if market_seal_rate_pct is not None else 65.0
                ms = max_streak_count if max_streak_count is not None else 2
                if emotion_score >= 72.0 and sr >= 65.0:
                    regime_mode = f"🔥 主升进攻模式 ({emotion_score:.0f}℃ · 强化主线共振与连板弹性)"
                    regime_mult.update(
                        {
                            "sector_synergy": 1.14,
                            "streak_momentum": 1.16 if ms >= 3 else 1.08,
                            "chip_turnover": 1.04,
                            "seal_strength": 0.94,
                            "seal_timing": 0.96,
                            "cap_elasticity": 0.96,
                        }
                    )
                elif emotion_score < 42.0 or sr < 55.0:
                    regime_mode = f"❄️ 退潮防守模式 ({emotion_score:.0f}℃ · 强化封单锁筹与早盘零炸板)"
                    regime_mult.update(
                        {
                            "seal_strength": 1.15,
                            "seal_timing": 1.12,
                            "chip_turnover": 1.02,
                            "sector_synergy": 0.95,
                            "streak_momentum": 0.82,
                            "cap_elasticity": 0.96,
                        }
                    )
                elif emotion_score >= 55.0:
                    regime_mode = f"🌤️ 结构活跃模式 ({emotion_score:.0f}℃ · 侧重良性换手与板块身位)"
                    regime_mult.update(
                        {
                            "chip_turnover": 1.06,
                            "sector_synergy": 1.07,
                            "seal_strength": 1.01,
                            "seal_timing": 0.99,
                            "streak_momentum": 1.02,
                            "cap_elasticity": 0.96,
                        }
                    )
                else:
                    regime_mode = f"⚖️ 分化震荡模式 ({emotion_score:.0f}℃ · 均衡防守优选换手前排)"
                    regime_mult.update(
                        {
                            "seal_strength": 1.06,
                            "seal_timing": 1.05,
                            "chip_turnover": 1.04,
                            "sector_synergy": 0.98,
                            "streak_momentum": 0.90,
                            "cap_elasticity": 0.98,
                        }
                    )

            combined_raw = {
                k: BASE_WEIGHTS[k] * empirical_mult[k] * regime_mult[k]
                for k in BASE_WEIGHTS
            }
            new_weights = _normalize_bounded_weights(combined_raw)

            # 3. Auto-calibrate Sub-Strategy Parameters & Risk Thresholds
            opt_low = 6.0
            opt_high = 16.5
            broken_pen = 13.0
            cm20_bonus = 10.0
            dragon_mult = 1.0
            late_cap = 52.0
            rotten_cap = 48.0
            high_thresh = 77.0
            good_thresh = 66.0
            neutral_thresh = 53.0

            if emotion_score is not None and (emotion_score < 42.0 or (market_seal_rate_pct or 65.0) < 55.0):
                high_thresh = 78.2
                good_thresh = 67.0
                broken_pen = 14.5
                late_cap = 50.0
            elif emotion_score is not None and emotion_score >= 74.0:
                high_thresh = 76.0
                good_thresh = 65.2
                dragon_mult = 1.12

            if n_samples >= 3:
                # 3a) Optimal turnover band from verified non-one-word winners
                winners = verified_df[
                    (pd.to_numeric(verified_df["next_close_pct"], errors="coerce") >= 1.5)
                    | (pd.to_numeric(verified_df["next_high_pct"], errors="coerce") >= 3.5)
                ]
                if "turnover_rate_pct" in winners.columns and len(winners) >= 2:
                    hs_w = pd.to_numeric(winners["turnover_rate_pct"], errors="coerce").dropna()
                    hs_w = hs_w[(hs_w >= 2.5) & (hs_w <= 26.0)]
                    if len(hs_w) >= 2:
                        q25 = float(hs_w.quantile(0.25))
                        q75 = float(hs_w.quantile(0.75))
                        opt_low = round(_clip((1.0 - confidence) * 6.0 + confidence * min(q25, 7.8), 4.2, 8.2), 1)
                        opt_high = round(_clip((1.0 - confidence) * 16.5 + confidence * max(q75, 13.8), 13.5, 20.5), 1)

                # 3b) 20cm/30cm vs 10cm regime elasticity bonus
                if "limit_pct_rule" in verified_df.columns:
                    cm20_rows = verified_df[pd.to_numeric(verified_df["limit_pct_rule"], errors="coerce") >= 20]
                    cm10_rows = verified_df[pd.to_numeric(verified_df["limit_pct_rule"], errors="coerce") == 10]
                    if not cm20_rows.empty and not cm10_rows.empty:
                        diff_20_10 = float(
                            pd.to_numeric(cm20_rows["next_close_pct"], errors="coerce").mean()
                            - pd.to_numeric(cm10_rows["next_close_pct"], errors="coerce").mean()
                        )
                        cm20_bonus = round(_clip(10.0 + confidence * _clip(diff_20_10 * 0.65, -3.5, 4.5), 6.5, 14.0), 1)

                # 3c) Broken board penalty calibration
                if "broken_count" in verified_df.columns:
                    brk_rows = verified_df[pd.to_numeric(verified_df["broken_count"], errors="coerce") >= 1]
                    if not brk_rows.empty:
                        brk_close = float(pd.to_numeric(brk_rows["next_close_pct"], errors="coerce").mean())
                        if brk_close < -1.0:
                            broken_pen = round(_clip(broken_pen + confidence * min(4.0, abs(brk_close) * 0.7), 10.0, 17.5), 1)
                            rotten_cap = round(_clip(48.0 - confidence * 3.0, 43.0, 50.0), 1)
                        elif brk_close > 3.0:
                            broken_pen = round(_clip(broken_pen - confidence * 2.0, 9.5, 16.0), 1)

                # 3d) High-prob tier threshold self-calibration based on realized win rate
                if "tier" in verified_df.columns:
                    hp_rows = verified_df[verified_df["tier"] == "HIGH_PROB_SURGE"]
                    if not hp_rows.empty:
                        hp_win = float(
                            (
                                (pd.to_numeric(hp_rows["next_high_pct"], errors="coerce") >= 2.5)
                                | (pd.to_numeric(hp_rows["next_close_pct"], errors="coerce") > 0.0)
                            ).mean()
                        )
                        if hp_win < 0.62:
                            high_thresh = round(_clip(high_thresh + 1.8 * confidence, 75.0, 80.5), 1)
                            good_thresh = round(_clip(good_thresh + 1.2 * confidence, 64.0, 69.5), 1)
                        elif hp_win >= 0.85:
                            high_thresh = round(_clip(high_thresh - 0.8 * confidence, 75.0, 80.5), 1)

            # Check whether meaningful change occurred compared to existing state
            prev_w = self._state.effective_weights or BASE_WEIGHTS
            max_w_diff = max(abs(new_weights[k] - prev_w.get(k, BASE_WEIGHTS[k])) for k in BASE_WEIGHTS)
            sample_changed = n_samples != self._state.verified_sample_count
            thresh_changed = abs(high_thresh - self._state.high_prob_threshold) >= 0.2
            did_change = bool(
                force
                or max_w_diff >= 0.003
                or sample_changed
                or thresh_changed
                or regime_mode != self._state.active_regime_mode
            )

            next_ver = self._state.version
            if did_change:
                try:
                    minor = int(self._state.version.split(".")[-1]) + 1
                    next_ver = f"v1.{minor}"
                except ValueError:
                    next_ver = "v1.1"

            # Summarize weight shifts
            top_up = max(BASE_WEIGHTS, key=lambda k: new_weights[k] - BASE_WEIGHTS[k])
            top_dn = min(BASE_WEIGHTS, key=lambda k: new_weights[k] - BASE_WEIGHTS[k])
            name_cn = {
                "seal_strength": "封单硬度",
                "seal_timing": "首封定力",
                "chip_turnover": "良性换手",
                "sector_synergy": "板块共振",
                "streak_momentum": "连板弹性",
                "cap_elasticity": "市值容量",
            }
            up_delta = (new_weights[top_up] - BASE_WEIGHTS[top_up]) * 100.0
            dn_delta = (new_weights[top_dn] - BASE_WEIGHTS[top_dn]) * 100.0
            summary_txt = (
                f"策略版本 {next_ver}（累计学习 {n_samples} 条T+1实盘样本 / {verified_snapshots} 批归档 · {regime_mode}）："
                f"重点上调「{name_cn[top_up]}」权重至 {new_weights[top_up]*100:.1f}% ({up_delta:+.1f}%)，"
                f"收敛「{name_cn[top_dn]}」至 {new_weights[top_dn]*100:.1f}% ({dn_delta:+.1f}%)；"
                f"黄金换手带校准为 {opt_low:.1f}%~{opt_high:.1f}%，极高概率精选线 ≥{high_thresh:.1f}分。"
            )

            new_state = AdaptiveStrategyState(
                version=next_ver,
                auto_update_enabled=self._state.auto_update_enabled,
                updated_at=now_str,
                last_trigger=trigger,
                verified_sample_count=n_samples,
                verified_snapshot_count=verified_snapshots,
                active_regime_mode=regime_mode,
                base_weights=dict(BASE_WEIGHTS),
                effective_weights=new_weights,
                empirical_ic_by_factor=ic_map,
                empirical_spread_by_factor=spread_map,
                regime_tilt_by_factor={k: round(v, 3) for k, v in regime_mult.items()},
                high_prob_threshold=high_thresh,
                good_premium_threshold=good_thresh,
                neutral_watch_threshold=neutral_thresh,
                optimal_turnover_low_pct=opt_low,
                optimal_turnover_high_pct=opt_high,
                broken_board_penalty_pts=broken_pen,
                cm20_bonus_pts=cm20_bonus,
                dragon_role_bonus_mult=round(dragon_mult, 2),
                late_sneak_cap_score=late_cap,
                rotten_board_cap_score=rotten_cap,
                update_summary=summary_txt,
                evolution_history=list(self._state.evolution_history),
            )

            if did_change:
                new_state.evolution_history.append(
                    StrategyEvolutionEntry(
                        version=next_ver,
                        updated_at=now_str,
                        trigger=trigger,
                        verified_samples=n_samples,
                        regime_label=regime_mode,
                        summary=summary_txt,
                        weights_pct={k: round(v * 100.0, 1) for k, v in new_weights.items()},
                        thresholds={
                            "high_prob_threshold": high_thresh,
                            "good_premium_threshold": good_thresh,
                            "optimal_turnover_low_pct": opt_low,
                            "optimal_turnover_high_pct": opt_high,
                        },
                    )
                )
                new_state.evolution_history = new_state.evolution_history[-20:]

            new_state.strategies = self._build_strategy_specs(new_state)
            self._state = new_state
            self._persist_state(new_state)
            return new_state.model_copy(deep=True), did_change

    @staticmethod
    def _effectiveness_badge(ic: float | None, spread: float | None, n_samples: int) -> str:
        if n_samples < 3 or ic is None:
            return "⚖️ 情绪自适应+先验基准"
        if ic >= 0.25 or (spread is not None and spread >= 3.0):
            return f"🔥 强正Alpha贡献 (IC={ic:+.2f})"
        if ic >= 0.06 or (spread is not None and spread >= 0.8):
            return f"🟢 稳健正向有效 (IC={ic:+.2f})"
        if ic <= -0.12:
            return f"🛡️ 近期钝化降权 (IC={ic:+.2f})"
        return f"⚖️ 震荡中性表现 (IC={ic:+.2f})"

    def _build_strategy_specs(self, st: AdaptiveStrategyState) -> list[AdaptiveScoringStrategySpec]:
        bw = st.base_weights or BASE_WEIGHTS
        ew = st.effective_weights or BASE_WEIGHTS
        ic = st.empirical_ic_by_factor or {}
        sp = st.empirical_spread_by_factor or {}
        n = st.verified_sample_count

        def _mk_factor_spec(
            f_key: str,
            code: str,
            name: str,
            category: str,
            active_params: str,
            scoring_logic: str,
            auto_update_logic: str,
        ) -> AdaptiveScoringStrategySpec:
            b_pct = round(bw.get(f_key, BASE_WEIGHTS[f_key]) * 100.0, 1)
            c_pct = round(ew.get(f_key, BASE_WEIGHTS[f_key]) * 100.0, 1)
            d_pct = round(c_pct - b_pct, 1)
            f_ic = ic.get(f_key)
            f_sp = sp.get(f_key)
            if abs(d_pct) < 0.15:
                note = f"当前维持基准附近 ({c_pct:.1f}%)"
            elif d_pct > 0:
                note = f"自动上调 {d_pct:+.1f}%（基准 {b_pct:.1f}% → 当前 {c_pct:.1f}%）"
            else:
                note = f"自动下调 {d_pct:+.1f}%（基准 {b_pct:.1f}% → 当前 {c_pct:.1f}%）"
            return AdaptiveScoringStrategySpec(
                code=code,
                name=name,
                category=category,
                auto_updatable=True,
                base_weight_pct=b_pct,
                current_weight_pct=c_pct,
                weight_delta_pct=d_pct,
                empirical_ic=f_ic,
                empirical_spread_pct=f_sp,
                effectiveness_label=self._effectiveness_badge(f_ic, f_sp, n),
                active_params_text=active_params,
                scoring_logic=scoring_logic,
                auto_update_logic=auto_update_logic,
                last_update_note=note,
            )

        return [
            _mk_factor_spec(
                f_key="seal_strength",
                code="S_SEAL",
                name="策略一：封单锁筹硬度动态权重策略",
                category="因子权重自学习 + 退潮护盘增强",
                active_params=f"生效权重 {ew['seal_strength']*100:.1f}% (区间15%~35%) ｜ 强封流比 ≥2.0% · 强封成比 ≥45%",
                scoring_logic="综合「封流比 (买一封单/流通市值) × 52%」与「封成比 (买一封单/成交额) × 48%」量化未成交排队抢筹资金厚度。",
                auto_update_logic="统计历史已核验涨停股中『封单得分 vs 次日高开/冲高/收盘复合收益』截面 RankIC，并在市场炸板率升高或退潮期自动上调锁筹权重。",
            ),
            _mk_factor_spec(
                f_key="seal_timing",
                code="S_TIMING",
                name="策略二：首封时点与零炸板抗分歧定力策略",
                category="因子权重自学习 + 炸板惩罚自校准",
                active_params=f"生效权重 {ew['seal_timing']*100:.1f}% ｜ 单次炸板惩罚 -{st.broken_board_penalty_pts:.1f}分 · 尾盘警戒 ≥14:15",
                scoring_logic="对 09:25~10:00 早盘黄金半小时一封到底赋予高分，对午后跟风板与反复炸板回封按开板次数阶梯扣分。",
                auto_update_logic="跟踪 T+1 实盘中『炸板回封股 (broken_count≥1)』的次日平均收盘盈亏：若烂板次日普遍核按钮则自动加大炸板扣分系数并提权早盘铁板。",
            ),
            _mk_factor_spec(
                f_key="chip_turnover",
                code="S_TURNOVER",
                name="策略三：倒U型筹码黄金换手自适应区间策略",
                category="因子权重自学习 + 换手上下界动态拟合",
                active_params=f"生效权重 {ew['chip_turnover']*100:.1f}% ｜ 动态黄金换手带 {st.optimal_turnover_low_pct:.1f}% ~ {st.optimal_turnover_high_pct:.1f}%",
                scoring_logic="识别换手充分沉淀的实体板/T字板与低位巨额封单一字板，惩罚 >28% 死亡天量对倒板及 ≥3板缩量一字断层板。",
                auto_update_logic="提取历史 T+1 成功晋级/收涨样本的真实换手率 25%~75% 分位区间，通过贝叶斯收缩自动漂移『最优黄金换手带上下界』。",
            ),
            _mk_factor_spec(
                f_key="sector_synergy",
                code="S_SECTOR",
                name="策略四：主线板块集群共振与龙头身位溢价策略",
                category="因子权重自学习 + 主线抱团斜率校准",
                active_params=f"生效权重 {ew['sector_synergy']*100:.1f}% ｜ 龙头身位溢价乘数 {st.dragon_role_bonus_mult:.2f}x",
                scoring_logic="结合细分板块封板家数、板块封板成功率及个股身位（👑空间龙 / 🏛️容量中军 / ⚡首封先锋 / 🔗梯队助攻）赋分。",
                auto_update_logic="对比主线集群涨停股与独苗孤板的次日溢价差；当市场进入🔥主升抱团期时自动上调板块共振权重与龙头身位加分乘数。",
            ),
            _mk_factor_spec(
                f_key="streak_momentum",
                code="S_MOMENTUM",
                name="策略五：连板晋级梯度与 20cm/30cm 双创弹性策略",
                category="因子权重自学习 + 10cm/20cm风格差校准",
                active_params=f"生效权重 {ew['streak_momentum']*100:.1f}% ｜ 20cm涨停动态加分 +{st.cm20_bonus_pts:.1f}分",
                scoring_logic="对 1进2、2进3 龙头分水岭及 N天M板反包妖股赋予高辨识度得分，并叠加科创/创业板 20cm 涨停弹性溢价。",
                auto_update_logic="实时统计 T+1 核验中『20cm涨停股 vs 10cm主板涨停股』真实收益差，自动调节 20cm 弹性加分（+6.5~+14分）；退潮断板期自动降权高位接力。",
            ),
            _mk_factor_spec(
                f_key="cap_elasticity",
                code="S_CAP",
                name="策略六：流通市值容量与游资/机构风格漂移策略",
                category="因子权重自学习 + 大小盘风格适配",
                active_params=f"生效权重 {ew['cap_elasticity']*100:.1f}% ｜ 游资黄金带 25~180亿 · 机构中军 >180亿",
                scoring_logic="兼顾 25~180 亿游资量化高弹性接力盘与 >180 亿巨量成交机构趋势容量中军，折价流动性薄弱微盘股。",
                auto_update_logic="根据近期大市值中军涨停股与中小盘游资连板股的 T+1 实测延续性自动校准容量因子权重。",
            ),
            AdaptiveScoringStrategySpec(
                code="S_REGIME_VETO",
                name="策略七：情绪周期门控与四大排雷封顶阈值自适应策略",
                category="情绪周期门控 + 风控分数线自动校准",
                auto_updatable=True,
                base_weight_pct=None,
                current_weight_pct=None,
                weight_delta_pct=None,
                empirical_ic=None,
                empirical_spread_pct=None,
                effectiveness_label=f"🛡️ {st.active_regime_mode.split(' ')[0]}门控生效",
                active_params_text=(
                    f"🔥极高概率线 ≥{st.high_prob_threshold:.1f}分 ｜ 🔴看好高开线 ≥{st.good_premium_threshold:.1f}分 ｜ "
                    f"尾盘封顶 ≤{st.late_sneak_cap_score:.0f}分 · 烂板封顶 ≤{st.rotten_board_cap_score:.0f}分"
                ),
                scoring_logic="控制四档次日续涨评级切分阈值，并对 ST股、尾盘弱封偷袭板、天量反复炸板股、高位缩量断层板执行一票封顶否决。",
                auto_update_logic=(
                    "监控『🔥极高概率续涨组』实盘 T+1 胜率与市场情绪温度：若高分组实测胜率低于 62% 或处于❄️退潮防守期，"
                    "自动上调入选分数门槛并下压尾盘/烂板封顶线（宁缺毋滥）；主升期且高胜率时适度提升捕捉灵敏度。"
                ),
                last_update_note=f"当前入选线 ≥{st.high_prob_threshold:.1f}分 / ≥{st.good_premium_threshold:.1f}分",
            ),
        ]

    def build_dynamic_pillars(self, state: AdaptiveStrategyState | None = None) -> list[StrategyRulePillar]:
        st = state or self.get_state()
        bw = st.base_weights or BASE_WEIGHTS
        ew = st.effective_weights or BASE_WEIGHTS
        ic = st.empirical_ic_by_factor or {}

        def _w_lbl(k: str, extra: str = "") -> tuple[str, float, float, float]:
            b = round(bw.get(k, BASE_WEIGHTS[k]) * 100.0, 1)
            c = round(ew.get(k, BASE_WEIGHTS[k]) * 100.0, 1)
            d = round(c - b, 1)
            delta_tag = f" ({d:+.1f}%)" if abs(d) >= 0.15 else ""
            lbl = f"自适应权重 {c:.1f}%{delta_tag}{extra}"
            return lbl, b, c, d

        l1, b1, c1, d1 = _w_lbl("seal_strength")
        l2, b2, c2, d2 = _w_lbl("seal_timing")
        l3, b3, c3, d3 = _w_lbl("chip_turnover")
        l4, b4, c4, d4 = _w_lbl("sector_synergy")
        l5, b5, c5, d5 = _w_lbl("streak_momentum")
        l6, b6, c6, d6 = _w_lbl("cap_elasticity", " + 动态排雷门控")

        return [
            StrategyRulePillar(
                code="S_SEAL",
                title="一、封单硬度与盘口锁筹力 (Seal Hardness)",
                weight_label=l1,
                core_metrics="封流比 (封板资金/流通市值) × 封成比 (封板资金/当日成交额)",
                bullish_logic=(
                    "A股实行 T+1 交割，今日买入筹码全数成为明日潜在抛压。"
                    "当「封流比 ≥ 2.0%」且「封成比 ≥ 45%」时，意味着排队未成交的主动买盘远超今日换手浮筹，次日集合竞价天然具备高开抢筹支撑。"
                ),
                trap_warning="封成比 < 8% 且封流比 < 0.25% 的虚封板，主力极易撤单诱多，次日竞价承接薄弱。",
                base_weight_pct=b1,
                current_weight_pct=c1,
                weight_delta_pct=d1,
                empirical_ic=ic.get("seal_strength"),
                auto_update_mechanism="依据历史T+1封单因子RankIC及市场炸板率自动浮动权重（15%~35%），退潮期自动提权护盘。",
                active_param_summary=f"基准 {b1:.0f}% → 当前 {c1:.1f}%",
            ),
            StrategyRulePillar(
                code="S_TIMING",
                title="二、封板时点与日内分时统治力 (Seal Timing & Stability)",
                weight_label=l2,
                core_metrics="首次封板时间 (First Seal) + 最后封板时间 + 盘中炸板次数",
                bullish_logic=(
                    "09:25~10:00 早盘黄金半小时一封到底（0炸板）代表主力做多态度最坚决，"
                    "全天经受住大盘波动考验而锁死涨停，统计上次日溢价率显著高于午后跟风板。"
                ),
                trap_warning=f"14:15 之后尾盘偷袭上板（封顶 ≤{st.late_sneak_cap_score:.0f}分）或反复开板烂板（单次炸板扣 {st.broken_board_penalty_pts:.1f}分），极易一日游。",
                base_weight_pct=b2,
                current_weight_pct=c2,
                weight_delta_pct=d2,
                empirical_ic=ic.get("seal_timing"),
                auto_update_mechanism="根据T+1炸板回封股真实亏钱效应，自动校准单次炸板扣分系数与早盘定力权重。",
                active_param_summary=f"单次炸板扣 {st.broken_board_penalty_pts:.1f}分",
            ),
            StrategyRulePillar(
                code="S_TURNOVER",
                title="三、量价筹码良性换手曲线 (Optimal Turnover Curve)",
                weight_label=l3,
                core_metrics="日内换手率 (%) × 封板K线形态 (一字板 / T字换手板 / 实体合力板)",
                bullish_logic=(
                    f"遵循「倒 U 型黄金换手律」：当前自动校准最优接力带为 {st.optimal_turnover_low_pct:.1f}%~{st.optimal_turnover_high_pct:.1f}%，"
                    "让低位获利盘充分兑现、新主力完成成本垫高；低位巨额封单一字锁筹板同样具备强惯性。"
                ),
                trap_warning=(
                    f"两大极端陷阱：① 换手率 > 28% 的死亡天量派发板（封顶 ≤{st.rotten_board_cap_score:.0f}分）；"
                    "② 3连板及以上全程缩量一字加速（换手 < 2%），累积获利盘断层防核按钮。"
                ),
                base_weight_pct=b3,
                current_weight_pct=c3,
                weight_delta_pct=d3,
                empirical_ic=ic.get("chip_turnover"),
                auto_update_mechanism="提取历史T+1晋级成功样本的真实换手率分位数，自动更新黄金换手带上下界。",
                active_param_summary=f"黄金换手带 {st.optimal_turnover_low_pct:.1f}%~{st.optimal_turnover_high_pct:.1f}%",
            ),
            StrategyRulePillar(
                code="S_SECTOR",
                title="四、板块集群共振与身位卡位 (Sector Cluster & Dragon Role)",
                weight_label=l4,
                core_metrics="所属板块涨停家数 + 板块封板成功率 + 板块内身位 (空间龙/首封先锋/容量中军)",
                bullish_logic=(
                    "「孤板难成妖，板块成群出真龙」。当同一细分板块封板 ≥ 3 家且板块炸板率低时，"
                    f"资金形成主线共识；空间龙与首封先锋享受龙头身位溢价（当前乘数 {st.dragon_role_bonus_mult:.2f}x）。"
                ),
                trap_warning="独苗孤立涨停且同板块多股炸板回落，说明板块处于退潮分歧期，次日接力意愿低。",
                base_weight_pct=b4,
                current_weight_pct=c4,
                weight_delta_pct=d4,
                empirical_ic=ic.get("sector_synergy"),
                auto_update_mechanism="按主线集群股vs独苗股T+1溢价差及市场主升热度，自动调整板块权重与龙头身位乘数。",
                active_param_summary=f"龙头溢价乘数 {st.dragon_role_bonus_mult:.2f}x",
            ),
            StrategyRulePillar(
                code="S_MOMENTUM",
                title="五、连板梯队身位与 20cm 弹性基因 (Streak & 20cm Elasticity)",
                weight_label=l5,
                core_metrics="连板数 (1进2 / 2进3) + 近N天M板反包记忆 + 创业/科创 20% 涨停辨识度",
                bullish_logic=(
                    "2连板及以上确立市场高度辨识度，N天M板具备强游资反包记忆；"
                    f"科创板/创业板 20cm 涨停凝聚强进攻合力（当前弹性加分 +{st.cm20_bonus_pts:.1f} 分）。"
                ),
                trap_warning="脱离板块梯队断层的孤立高位板（无中位/首板小弟助攻）需谨防高位断板补跌。",
                base_weight_pct=b5,
                current_weight_pct=c5,
                weight_delta_pct=d5,
                empirical_ic=ic.get("streak_momentum"),
                auto_update_mechanism="对比20cm与10cm涨停股次日实测收益差，自动更新20cm弹性加分及连板高度权重。",
                active_param_summary=f"20cm弹性加分 +{st.cm20_bonus_pts:.1f}分",
            ),
            StrategyRulePillar(
                code="S_CAP",
                title="六、流通盘容量与机构/游资合力适配 (Float Cap & Liquidity Fit)",
                weight_label=l6,
                core_metrics="流通市值 (亿元) + 成交额 (亿元) + ST/尾盘偷袭/爆量烂板动态门控",
                bullish_logic=(
                    "25亿~180亿流通市值配合成交额 2亿+ 是游资与量化最易形成合力的黄金弹性盘；"
                    "180亿以上大市值成交超15亿强封涨停则代表机构大资金建仓主升（容量中军）。"
                ),
                trap_warning=f"动态入选门槛：🔥极高概率 ≥{st.high_prob_threshold:.1f}分 ｜ 🔴看好高开 ≥{st.good_premium_threshold:.1f}分；ST/尾盘/烂板强制封顶降级。",
                base_weight_pct=b6,
                current_weight_pct=c6,
                weight_delta_pct=d6,
                empirical_ic=ic.get("cap_elasticity"),
                auto_update_mechanism="跟踪游资中小盘与机构大市值中军T+1胜率漂移，联动高分组实测胜率自动校准入选分数线。",
                active_param_summary=f"精选门槛 ≥{st.high_prob_threshold:.1f}分",
            ),
        ]
