from __future__ import annotations

from dataclasses import dataclass
import numpy as np
import pandas as pd

from quant_ah.core.models import MarketType, SecurityInfo


@dataclass
class AHPremiumMetrics:
    a_symbol: str
    h_symbol: str
    latest_premium_pct: float      # e.g., 136.4 means A-share is 36.4% above FX-adjusted H-share (index=136.4)
    percentile_1y: float           # 0.0 ~ 100.0
    z_score: float
    h_leg_score: float             # 0 ~ 100
    a_leg_score: float             # 0 ~ 100
    series_tail_20: list[float]
    rationale_h: str
    rationale_a: str


class AHCrossMarketEngine:
    """Computes FX-adjusted A/H dual-listed share premium percentiles & mean-reversion alpha."""

    def compute_pair_metrics(
        self,
        a_sec: SecurityInfo,
        h_sec: SecurityInfo,
        a_df: pd.DataFrame,
        h_df: pd.DataFrame,
        hkd_cny_rate: float,
    ) -> AHPremiumMetrics | None:
        if a_df.empty or h_df.empty:
            return None

        merged = pd.merge(
            a_df[["timestamp", "close"]].rename(columns={"close": "a_close"}),
            h_df[["timestamp", "close"]].rename(columns={"close": "h_close"}),
            on="timestamp",
            how="inner",
        ).sort_values("timestamp")

        if len(merged) < 20:
            return None

        h_cny = merged["h_close"].astype(float) * hkd_cny_rate
        premium_idx = (merged["a_close"].astype(float) / h_cny.clip(lower=0.01)) * 100.0

        latest_prem = float(premium_idx.iloc[-1])
        mean_p = float(premium_idx.mean())
        std_p = float(premium_idx.std()) or 1.0
        z_score = (latest_prem - mean_p) / std_p
        pct_rank = float((premium_idx <= latest_prem).mean() * 100.0)

        # High AH premium => H-share has deep relative valuation safety cushion
        h_score = float(np.clip(50.0 + (pct_rank - 50.0) * 0.78, 15.0, 96.0))
        a_score = float(np.clip(50.0 + (50.0 - pct_rank) * 0.55, 25.0, 88.0))

        rationale_h = (
            f"AH比价指数 {latest_prem:.1f} (处于近周期 {pct_rank:.0f}% 分位, Z={z_score:+.2f})，H股具备高折价安全边际"
            if pct_rank >= 75.0
            else f"AH比价指数 {latest_prem:.1f} (分位 {pct_rank:.0f}%)"
        )
        rationale_a = (
            f"AH溢价回落至低分位 ({pct_rank:.0f}%)，A股相对估值具备弹性"
            if pct_rank <= 25.0
            else f"关联H股({h_sec.symbol})比价指数 {latest_prem:.1f} (分位 {pct_rank:.0f}%)"
        )

        return AHPremiumMetrics(
            a_symbol=a_sec.symbol,
            h_symbol=h_sec.symbol,
            latest_premium_pct=round(latest_prem, 2),
            percentile_1y=round(pct_rank, 1),
            z_score=round(z_score, 2),
            h_leg_score=round(h_score, 2),
            a_leg_score=round(a_score, 2),
            series_tail_20=[round(float(x), 2) for x in premium_idx.tail(20).tolist()],
            rationale_h=rationale_h,
            rationale_a=rationale_a,
        )

    @staticmethod
    def neutral_score_for_single_market(sec: SecurityInfo) -> float:
        return 62.0 if (sec.market == MarketType.H_SHARE and sec.is_southbound) else 58.0
