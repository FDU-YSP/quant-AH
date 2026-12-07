from __future__ import annotations

from datetime import datetime
from pathlib import Path
import threading
from typing import TYPE_CHECKING, Any
import uuid

import duckdb
import numpy as np
import pandas as pd

from quant_ah.core.config import DATA_DIR
from quant_ah.core.models import AssetType, MarketType

if TYPE_CHECKING:
    from quant_ah.analytics.sector_etf import FullMarketScanResult
    from quant_ah.data.storage import MarketParquetStore
    from quant_ah.us_market.models import USMarketScanResult


TIER_DIRECTION_MAP: dict[str, int] = {
    "STRONG_BUY": 2,
    "BUY": 1,
    "WATCH": 0,
    "NEUTRAL": 0,
    "SELL": -1,
    "STRONG_SELL": -2,
}

FACTOR_DEFINITIONS: list[tuple[str, str, float]] = [
    ("factor_tech_score", "多周期技术趋势因子 (S_Tech)", 36.0),
    ("factor_flow_score", "主力/南向/美元资金流因子 (S_Flow)", 22.0),
    ("factor_cross_or_alpha_score", "AH折溢价 / 相对强弱超额因子 (S_Alpha)", 22.0),
    ("factor_catalyst_score", "公告快讯与跨市套利催化因子 (S_Catalyst)", 20.0),
    ("factor_sector_score", "行业赛道景气度共振因子 (S_Sector)", 0.0),
]

FORCED_TRIGGER_SOURCES = frozenset(
    {
        "manual_scan",
        "us_scan",
        "cli",
        "scheduler",
        "historical_pit_replay",
        "eod_review",
    }
)


def _clean_num(val: Any, ndigits: int = 4) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(f):
        return None
    return round(f, ndigits)


class DecisionAnalyticsStore:
    """Local columnar analytical warehouse (Parquet + DuckDB) for persistent decision logging,
    ex-post forward return backfilling, intraday rating-drift review, and multi-factor OLS/IC regression.
    """

    def __init__(
        self,
        analytics_dir: Path | None = None,
        min_refresh_interval_sec: float = 60.0,
    ) -> None:
        self.analytics_dir = analytics_dir or (DATA_DIR / "analytics")
        self.analytics_dir.mkdir(parents=True, exist_ok=True)
        self.decisions_file = self.analytics_dir / "decision_snapshots.parquet"
        self.sectors_file = self.analytics_dir / "sector_snapshots.parquet"
        self.adr_file = self.analytics_dir / "adr_parity_snapshots.parquet"
        self.min_refresh_interval_sec = min_refresh_interval_sec
        self._write_lock = threading.Lock()

    @staticmethod
    def _atomic_write_parquet(df: pd.DataFrame, target_file: Path) -> None:
        tmp_file = target_file.with_name(f".{target_file.stem}.{uuid.uuid4().hex[:8]}.tmp.parquet")
        try:
            df.to_parquet(tmp_file, index=False)
            tmp_file.replace(target_file)
        except Exception:
            tmp_file.unlink(missing_ok=True)
            raise

    def _append_parquet(
        self,
        new_df: pd.DataFrame,
        target_file: Path,
        dedup_subset: list[str],
        sort_cols: list[str],
    ) -> None:
        if new_df.empty:
            return
        with self._write_lock:
            existing: pd.DataFrame | None = None
            if target_file.exists():
                try:
                    existing = pd.read_parquet(target_file)
                except Exception:
                    target_file.unlink(missing_ok=True)
            if existing is not None and not existing.empty:
                combined = pd.concat([existing, new_df], ignore_index=True)
                combined = combined.drop_duplicates(subset=dedup_subset, keep="last")
            else:
                combined = new_df.copy()
            combined = combined.sort_values(sort_cols).reset_index(drop=True)
            self._atomic_write_parquet(combined, target_file)

    def _should_persist_live_batch(
        self,
        market_scope: str,
        now_ts: datetime,
        new_rows_df: pd.DataFrame,
        trigger_source: str,
        force: bool,
    ) -> bool:
        if force or trigger_source in FORCED_TRIGGER_SOURCES:
            return True
        if not self.decisions_file.exists():
            return True
        try:
            existing = pd.read_parquet(
                self.decisions_file,
                columns=["batch_id", "snapshot_ts", "market_scope", "trigger_source", "symbol", "tier", "current_price"],
            )
        except Exception:
            return True
        if existing.empty:
            return True

        live_sub = existing[
            (existing["market_scope"] == market_scope)
            & (existing["trigger_source"] != "historical_pit_replay")
        ]
        if live_sub.empty:
            return True

        last_ts = pd.to_datetime(live_sub["snapshot_ts"]).max()
        elapsed_sec = (pd.Timestamp(now_ts) - last_ts).total_seconds()
        if elapsed_sec >= self.min_refresh_interval_sec or elapsed_sec < -1.0:
            return True

        last_batch_id = live_sub.sort_values("snapshot_ts").iloc[-1]["batch_id"]
        prev_batch = live_sub[live_sub["batch_id"] == last_batch_id].set_index("symbol")
        cur_batch = new_rows_df.set_index("symbol")
        common_syms = prev_batch.index.intersection(cur_batch.index)
        if len(common_syms) != len(cur_batch):
            return True

        # Persist immediately even within cooldown if any rating flipped or price moved >= 0.05%
        if not (prev_batch.loc[common_syms, "tier"] == cur_batch.loc[common_syms, "tier"]).all():
            return True
        prev_px = prev_batch.loc[common_syms, "current_price"].astype(float)
        cur_px = cur_batch.loc[common_syms, "current_price"].astype(float)
        rel_diff = np.abs(cur_px - prev_px) / np.maximum(prev_px, 1e-4)
        return bool(rel_diff.max() >= 0.0005)

    def record_ah_scan(
        self,
        scan_res: FullMarketScanResult,
        as_of: datetime | None = None,
        trigger_source: str = "dashboard_refresh",
        data_mode: str = "LIVE_REALTIME",
        fx_hkd_cny: float = 0.92,
        regime_mult: float = 1.0,
        market_temperature: float | None = None,
        force: bool = False,
    ) -> str | None:
        """Persists a full A+H stock, ETF, and 12-sector rotation snapshot to Parquet."""
        now = (as_of or datetime.now()).replace(microsecond=0)
        trade_date_str = now.date().isoformat()
        batch_id = f"AH_{now.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"

        all_recs = list(scan_res.stock_recommendations) + list(scan_res.etf_recommendations)
        if not all_recs:
            return None

        dec_rows: list[dict[str, Any]] = []
        for r in all_recs:
            is_etf = r.asset_type == AssetType.ETF
            cost_bps = 4.0 if is_etf else (15.0 if r.market == MarketType.A_SHARE else 28.0)
            cur_px = max(float(r.current_price), 1e-4)
            upside_pct = ((float(r.sell_target_price) - cur_px) / cur_px) * 100.0
            stop_dist_pct = ((cur_px - float(r.stop_loss_price)) / cur_px) * 100.0
            dec_rows.append(
                {
                    "snapshot_id": f"{batch_id}:{r.symbol}",
                    "batch_id": batch_id,
                    "snapshot_ts": pd.Timestamp(now),
                    "trade_date": trade_date_str,
                    "market_scope": "AH",
                    "trigger_source": trigger_source,
                    "data_mode": data_mode,
                    "symbol": r.symbol,
                    "name": r.name,
                    "market": r.market.value,
                    "asset_type": r.asset_type.value,
                    "currency": r.currency,
                    "sector": r.sector,
                    "paired_symbol": r.paired_symbol,
                    "t0_tradable": bool(r.t0_tradable),
                    "tier": r.tier,
                    "tier_cn": r.tier_cn,
                    "direction_num": TIER_DIRECTION_MAP.get(r.tier, 0),
                    "current_price": float(r.current_price),
                    "ideal_buy_price": float(r.ideal_buy_price),
                    "buy_zone_low": float(r.buy_zone_low),
                    "buy_zone_high": float(r.buy_zone_high),
                    "sell_target_price": float(r.sell_target_price),
                    "stop_loss_price": float(r.stop_loss_price),
                    "expected_upside_pct": round(upside_pct, 3),
                    "stop_distance_pct": round(stop_dist_pct, 3),
                    "reward_risk_ratio": float(r.reward_risk_ratio),
                    "round_trip_cost_bps": cost_bps,
                    "composite_score": float(r.composite_score),
                    "factor_tech_score": float(r.tech_score),
                    "factor_flow_score": float(r.flow_score),
                    "factor_cross_or_alpha_score": float(r.ah_or_etf_score),
                    "factor_catalyst_score": float(r.news_score),
                    "factor_sector_score": float(r.sector_score),
                    "regime_multiplier": float(regime_mult),
                    "market_temperature": float(market_temperature) if market_temperature is not None else np.nan,
                    "pct_chg": float(r.pct_chg),
                    "ret_5d_pct": float(r.ret_5d_pct),
                    "alpha_20d_pct": float(r.alpha_20d_pct),
                    "vol_ratio_20d": float(r.vol_ratio_20d),
                    "turnover_norm": float(r.turnover_yi),
                    "cross_spread_pct": float(r.ah_ratio_pct) if r.ah_ratio_pct is not None else np.nan,
                    "fx_rate": float(fx_hkd_cny),
                    "rationale_text": " | ".join(r.rationale),
                    "latest_eval_price": np.nan,
                    "intraday_drift_pct": np.nan,
                    "fwd_ret_1d_pct": np.nan,
                    "fwd_ret_3d_pct": np.nan,
                    "fwd_ret_5d_pct": np.nan,
                    "fwd_mfe_5d_pct": np.nan,
                    "fwd_mae_5d_pct": np.nan,
                    "hit_ideal_buy_5d": pd.NA,
                    "hit_target_5d": pd.NA,
                    "hit_stop_5d": pd.NA,
                    "outcome_updated_at": None,
                }
            )

        dec_df = pd.DataFrame(dec_rows)
        if not self._should_persist_live_batch("AH", now, dec_df, trigger_source, force):
            return None

        self._append_parquet(
            dec_df,
            self.decisions_file,
            dedup_subset=["snapshot_id"],
            sort_cols=["snapshot_ts", "market_scope", "symbol"],
        )

        if scan_res.sectors:
            sec_rows = [
                {
                    "snapshot_id": f"{batch_id}:SEC:{s.sector}",
                    "batch_id": batch_id,
                    "snapshot_ts": pd.Timestamp(now),
                    "trade_date": trade_date_str,
                    "market_scope": "AH",
                    "trigger_source": trigger_source,
                    "sector": s.sector,
                    "stock_count": int(s.stock_count),
                    "up_count": int(s.up_count),
                    "down_count": int(s.down_count),
                    "avg_pct_chg": float(s.avg_pct_chg),
                    "ret_5d_pct": float(s.ret_5d_pct),
                    "above_ema20_ratio_pct": float(s.above_ema20_ratio_pct),
                    "total_turnover": float(s.total_turnover_yi),
                    "turnover_unit": "CNY_HKD_YI",
                    "sector_heat_score": float(s.sector_heat_score),
                    "stance": s.stance,
                    "stance_cn": s.stance_cn,
                    "leader_symbol": s.leader_symbol,
                    "leader_name": s.leader_name,
                    "leader_pct_chg": float(s.leader_pct_chg),
                    "laggard_symbol": s.laggard_symbol,
                    "laggard_pct_chg": float(s.laggard_pct_chg),
                }
                for s in scan_res.sectors
            ]
            self._append_parquet(
                pd.DataFrame(sec_rows),
                self.sectors_file,
                dedup_subset=["snapshot_id"],
                sort_cols=["snapshot_ts", "market_scope", "sector_heat_score"],
            )

        return batch_id

    def record_us_scan(
        self,
        us_res: USMarketScanResult,
        as_of: datetime | None = None,
        trigger_source: str = "us_refresh",
        force: bool = False,
    ) -> str | None:
        """Persists a full US stock, US ETF, 8-sector rotation, and China ADR parity snapshot to Parquet."""
        now = (as_of or datetime.now()).replace(microsecond=0)
        trade_date_str = now.date().isoformat()
        batch_id = f"US_{now.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"

        all_recs = list(us_res.stock_recommendations) + list(us_res.etf_recommendations)
        if not all_recs:
            return None

        ov = us_res.overview
        dec_rows: list[dict[str, Any]] = []
        for r in all_recs:
            cur_px = max(float(r.current_price), 1e-4)
            upside_pct = ((float(r.sell_target_price) - cur_px) / cur_px) * 100.0
            stop_dist_pct = ((cur_px - float(r.stop_loss_price)) / cur_px) * 100.0
            dec_rows.append(
                {
                    "snapshot_id": f"{batch_id}:{r.symbol}",
                    "batch_id": batch_id,
                    "snapshot_ts": pd.Timestamp(now),
                    "trade_date": trade_date_str,
                    "market_scope": "US",
                    "trigger_source": trigger_source,
                    "data_mode": us_res.data_mode,
                    "symbol": r.symbol,
                    "name": r.name,
                    "market": f"US_{r.exchange}",
                    "asset_type": r.asset_type.value,
                    "currency": r.currency,
                    "sector": r.sector,
                    "paired_symbol": r.hk_paired_symbol,
                    "t0_tradable": True,
                    "tier": r.tier,
                    "tier_cn": r.tier_cn,
                    "direction_num": TIER_DIRECTION_MAP.get(r.tier, 0),
                    "current_price": float(r.current_price),
                    "ideal_buy_price": float(r.ideal_buy_price),
                    "buy_zone_low": float(r.buy_zone_low),
                    "buy_zone_high": float(r.buy_zone_high),
                    "sell_target_price": float(r.sell_target_price),
                    "stop_loss_price": float(r.stop_loss_price),
                    "expected_upside_pct": round(upside_pct, 3),
                    "stop_distance_pct": round(stop_dist_pct, 3),
                    "reward_risk_ratio": float(r.reward_risk_ratio),
                    "round_trip_cost_bps": float(r.round_trip_cost_bps),
                    "composite_score": float(r.composite_score),
                    "factor_tech_score": float(r.tech_score),
                    "factor_flow_score": float(r.inst_flow_score),
                    "factor_cross_or_alpha_score": float(r.rs_alpha_score),
                    "factor_catalyst_score": float(r.catalyst_score),
                    "factor_sector_score": float(r.sector_score),
                    "regime_multiplier": float(ov.regime_multiplier),
                    "market_temperature": float(ov.market_temperature),
                    "pct_chg": float(r.pct_chg),
                    "ret_5d_pct": float(r.ret_5d_pct),
                    "alpha_20d_pct": float(r.alpha_vs_spy_20d_pct),
                    "vol_ratio_20d": float(r.vol_ratio_20d),
                    "turnover_norm": float(r.turnover_usd_bn),
                    "cross_spread_pct": float(r.adr_premium_pct) if r.adr_premium_pct is not None else np.nan,
                    "fx_rate": float(ov.usd_cny),
                    "rationale_text": " | ".join(r.rationale),
                    "latest_eval_price": np.nan,
                    "intraday_drift_pct": np.nan,
                    "fwd_ret_1d_pct": np.nan,
                    "fwd_ret_3d_pct": np.nan,
                    "fwd_ret_5d_pct": np.nan,
                    "fwd_mfe_5d_pct": np.nan,
                    "fwd_mae_5d_pct": np.nan,
                    "hit_ideal_buy_5d": pd.NA,
                    "hit_target_5d": pd.NA,
                    "hit_stop_5d": pd.NA,
                    "outcome_updated_at": None,
                }
            )

        dec_df = pd.DataFrame(dec_rows)
        if not self._should_persist_live_batch("US", now, dec_df, trigger_source, force):
            return None

        self._append_parquet(
            dec_df,
            self.decisions_file,
            dedup_subset=["snapshot_id"],
            sort_cols=["snapshot_ts", "market_scope", "symbol"],
        )

        if us_res.sectors:
            sec_rows = [
                {
                    "snapshot_id": f"{batch_id}:SEC:{s.sector}",
                    "batch_id": batch_id,
                    "snapshot_ts": pd.Timestamp(now),
                    "trade_date": trade_date_str,
                    "market_scope": "US",
                    "trigger_source": trigger_source,
                    "sector": s.sector,
                    "stock_count": int(s.stock_count),
                    "up_count": int(s.up_count),
                    "down_count": int(s.down_count),
                    "avg_pct_chg": float(s.avg_pct_chg),
                    "ret_5d_pct": float(s.ret_5d_pct),
                    "above_ema20_ratio_pct": float(s.above_ema20_ratio_pct),
                    "total_turnover": float(s.total_turnover_usd_bn),
                    "turnover_unit": "USD_BN",
                    "sector_heat_score": float(s.sector_heat_score),
                    "stance": s.stance,
                    "stance_cn": s.stance_cn,
                    "leader_symbol": s.leader_symbol,
                    "leader_name": s.leader_name,
                    "leader_pct_chg": float(s.leader_pct_chg),
                    "laggard_symbol": s.laggard_symbol,
                    "laggard_pct_chg": float(s.laggard_pct_chg),
                }
                for s in us_res.sectors
            ]
            self._append_parquet(
                pd.DataFrame(sec_rows),
                self.sectors_file,
                dedup_subset=["snapshot_id"],
                sort_cols=["snapshot_ts", "market_scope", "sector_heat_score"],
            )

        if us_res.adr_parities:
            adr_rows = [
                {
                    "snapshot_id": f"{batch_id}:ADR:{p.us_symbol}",
                    "batch_id": batch_id,
                    "snapshot_ts": pd.Timestamp(now),
                    "trade_date": trade_date_str,
                    "trigger_source": trigger_source,
                    "us_symbol": p.us_symbol,
                    "hk_symbol": p.hk_symbol,
                    "name": p.name,
                    "exchange": p.exchange,
                    "adr_ratio_desc": p.adr_ratio_desc,
                    "us_price_usd": float(p.us_price_usd),
                    "us_pct_chg": float(p.us_pct_chg),
                    "hk_price_hkd": float(p.hk_price_hkd),
                    "hk_pct_chg": float(p.hk_pct_chg),
                    "implied_hk_price_hkd": float(p.implied_hk_price_hkd),
                    "adr_premium_pct": float(p.adr_premium_pct),
                    "usd_hkd": float(ov.usd_hkd),
                    "arb_signal_cn": p.arb_signal_cn,
                }
                for p in us_res.adr_parities
            ]
            self._append_parquet(
                pd.DataFrame(adr_rows),
                self.adr_file,
                dedup_subset=["snapshot_id"],
                sort_cols=["snapshot_ts", "us_symbol"],
            )

        return batch_id

    def backfill_outcomes(
        self,
        ah_bars_df: pd.DataFrame | None = None,
        us_bars_df: pd.DataFrame | None = None,
        latest_quotes: dict[str, float] | None = None,
    ) -> int:
        """Aligns persisted decisions with subsequent daily OHLCV bars and live prices to backfill
        intraday drift, T+1/T+3/T+5 forward returns, 5-day MFE/MAE, and buy/target/stop hit flags.
        """
        if not self.decisions_file.exists():
            return 0

        with self._write_lock:
            dec_df = pd.read_parquet(self.decisions_file)
            if dec_df.empty:
                return 0

            bar_frames: list[pd.DataFrame] = []
            for bdf in (ah_bars_df, us_bars_df):
                if bdf is not None and not bdf.empty:
                    sub = bdf[["symbol", "timestamp", "open", "high", "low", "close"]].copy()
                    sub["bar_date"] = pd.to_datetime(sub["timestamp"]).dt.strftime("%Y-%m-%d")
                    sub = sub.drop_duplicates(subset=["symbol", "bar_date"], keep="last")
                    bar_frames.append(sub)

            bars_by_sym: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
            if bar_frames:
                all_bars = pd.concat(bar_frames, ignore_index=True).sort_values(["symbol", "bar_date"])
                for sym, grp in all_bars.groupby("symbol", sort=False):
                    bars_by_sym[str(sym)] = (
                        grp["bar_date"].to_numpy(dtype=str),
                        grp["close"].to_numpy(dtype=float),
                        grp["high"].to_numpy(dtype=float),
                        grp["low"].to_numpy(dtype=float),
                    )

            # Build latest observed price map from latest snapshots + optional live quotes
            latest_snap_px = (
                dec_df.sort_values("snapshot_ts")
                .groupby("symbol", sort=False)["current_price"]
                .last()
                .to_dict()
            )
            if latest_quotes:
                for k, v in latest_quotes.items():
                    if v and float(v) > 0:
                        latest_snap_px[k] = float(v)

            n = len(dec_df)
            eval_px_arr = dec_df["latest_eval_price"].to_numpy(dtype=float, na_value=np.nan).copy()
            drift_arr = dec_df["intraday_drift_pct"].to_numpy(dtype=float, na_value=np.nan).copy()
            r1_arr = dec_df["fwd_ret_1d_pct"].to_numpy(dtype=float, na_value=np.nan).copy()
            r3_arr = dec_df["fwd_ret_3d_pct"].to_numpy(dtype=float, na_value=np.nan).copy()
            r5_arr = dec_df["fwd_ret_5d_pct"].to_numpy(dtype=float, na_value=np.nan).copy()
            mfe_arr = dec_df["fwd_mfe_5d_pct"].to_numpy(dtype=float, na_value=np.nan).copy()
            mae_arr = dec_df["fwd_mae_5d_pct"].to_numpy(dtype=float, na_value=np.nan).copy()
            hit_buy_list: list[bool | None] = [
                None if pd.isna(x) else bool(x) for x in dec_df["hit_ideal_buy_5d"].tolist()
            ]
            hit_tgt_list: list[bool | None] = [
                None if pd.isna(x) else bool(x) for x in dec_df["hit_target_5d"].tolist()
            ]
            hit_stp_list: list[bool | None] = [
                None if pd.isna(x) else bool(x) for x in dec_df["hit_stop_5d"].tolist()
            ]

            syms = dec_df["symbol"].astype(str).tolist()
            tdates = dec_df["trade_date"].astype(str).tolist()
            cur_pxs = dec_df["current_price"].to_numpy(dtype=float)
            ideal_buys = dec_df["ideal_buy_price"].to_numpy(dtype=float)
            targets = dec_df["sell_target_price"].to_numpy(dtype=float)
            stops = dec_df["stop_loss_price"].to_numpy(dtype=float)

            updated_count = 0
            now_iso = datetime.now().replace(microsecond=0).isoformat()

            for i in range(n):
                sym = syms[i]
                px0 = max(cur_pxs[i], 1e-4)
                tdate = tdates[i]

                latest_p = latest_snap_px.get(sym)
                if sym in bars_by_sym:
                    b_dates, b_closes, b_highs, b_lows = bars_by_sym[sym]
                    # Same-day bar close fallback for intraday drift if bar exists on tdate
                    same_idx = int(np.searchsorted(b_dates, tdate, side="left"))
                    if same_idx < len(b_dates) and b_dates[same_idx] == tdate:
                        bar_same_close = float(b_closes[same_idx])
                        if latest_p is None or tdate < datetime.now().date().isoformat():
                            latest_p = bar_same_close

                    # Strictly forward trading bars (bar_date > tdate)
                    fwd_start = int(np.searchsorted(b_dates, tdate, side="right"))
                    fwd_len = len(b_dates) - fwd_start
                    if fwd_len >= 1:
                        c1 = float(b_closes[fwd_start])
                        r1_arr[i] = round(((c1 - px0) / px0) * 100.0, 4)
                        latest_p = float(b_closes[min(len(b_closes) - 1, fwd_start + 4)])
                        if fwd_len >= 3:
                            c3 = float(b_closes[fwd_start + 2])
                            r3_arr[i] = round(((c3 - px0) / px0) * 100.0, 4)
                        if fwd_len >= 5:
                            c5 = float(b_closes[fwd_start + 4])
                            r5_arr[i] = round(((c5 - px0) / px0) * 100.0, 4)

                        win_end = min(len(b_dates), fwd_start + 5)
                        max_h = float(np.max(b_highs[fwd_start:win_end]))
                        min_l = float(np.min(b_lows[fwd_start:win_end]))
                        mfe_arr[i] = round(((max_h - px0) / px0) * 100.0, 4)
                        mae_arr[i] = round(((min_l - px0) / px0) * 100.0, 4)
                        hit_buy_list[i] = bool(min_l <= ideal_buys[i] * 1.001)
                        hit_tgt_list[i] = bool(max_h >= targets[i] * 0.999)
                        hit_stp_list[i] = bool(min_l <= stops[i] * 1.001)
                        updated_count += 1

                if latest_p is not None and latest_p > 0:
                    eval_px_arr[i] = round(float(latest_p), 4)
                    drift_arr[i] = round(((float(latest_p) - px0) / px0) * 100.0, 4)

            dec_df["latest_eval_price"] = eval_px_arr
            dec_df["intraday_drift_pct"] = drift_arr
            dec_df["fwd_ret_1d_pct"] = r1_arr
            dec_df["fwd_ret_3d_pct"] = r3_arr
            dec_df["fwd_ret_5d_pct"] = r5_arr
            dec_df["fwd_mfe_5d_pct"] = mfe_arr
            dec_df["fwd_mae_5d_pct"] = mae_arr
            dec_df["hit_ideal_buy_5d"] = pd.array(hit_buy_list, dtype="boolean")
            dec_df["hit_target_5d"] = pd.array(hit_tgt_list, dtype="boolean")
            dec_df["hit_stop_5d"] = pd.array(hit_stp_list, dtype="boolean")
            dec_df["outcome_updated_at"] = now_iso

            self._atomic_write_parquet(dec_df, self.decisions_file)
            return updated_count

    def connect_duckdb(self, parquet_store: MarketParquetStore | None = None) -> duckdb.DuckDBPyConnection:
        """Creates an in-memory DuckDB connection with SQL views mounted over all local Parquet tables."""
        con = duckdb.connect(":memory:")
        file_views = [
            ("decision_snapshots", self.decisions_file),
            ("sector_snapshots", self.sectors_file),
            ("adr_parity_snapshots", self.adr_file),
        ]
        if parquet_store is not None:
            file_views.append(("ah_daily_bars", parquet_store.bars_file))
            file_views.append(("us_daily_bars", parquet_store.us_bars_file))

        for view_name, fpath in file_views:
            if fpath.exists():
                escaped = fpath.as_posix().replace("'", "''")
                con.execute(
                    f"CREATE OR REPLACE VIEW {view_name} AS SELECT * FROM read_parquet('{escaped}')"
                )
        return con

    def get_existing_replay_dates(self, market_scope: str) -> set[str]:
        if not self.decisions_file.exists():
            return set()
        con = duckdb.connect(":memory:")
        try:
            rows = con.execute(
                "SELECT DISTINCT trade_date FROM read_parquet(?) WHERE market_scope = ? AND trigger_source = 'historical_pit_replay'",
                [self.decisions_file.as_posix(), market_scope],
            ).fetchall()
            return {str(r[0]) for r in rows}
        finally:
            con.close()

    def query_decisions(
        self,
        scope: str = "ALL",
        tier: str = "ALL",
        symbol: str | None = None,
        include_replay: bool = True,
        limit: int = 120,
    ) -> list[dict[str, Any]]:
        if not self.decisions_file.exists():
            return []

        con = duckdb.connect(":memory:")
        try:
            clauses: list[str] = []
            params: list[Any] = [self.decisions_file.as_posix()]
            if scope in ("AH", "US"):
                clauses.append("market_scope = ?")
                params.append(scope)
            if not include_replay:
                clauses.append("trigger_source != 'historical_pit_replay'")
            if tier == "ACTIONABLE_BUY":
                clauses.append("tier IN ('STRONG_BUY', 'BUY')")
            elif tier == "ACTIONABLE_SELL":
                clauses.append("tier IN ('STRONG_SELL', 'SELL')")
            elif tier not in ("ALL", "", None):
                clauses.append("tier = ?")
                params.append(tier)
            if symbol:
                clauses.append("(UPPER(symbol) LIKE ? OR name LIKE ?)")
                q = f"%{symbol.strip().upper()}%"
                params.extend([q, f"%{symbol.strip()}%"])

            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            params.append(int(max(1, min(limit, 1000))))
            sql = f"""
                SELECT *
                FROM read_parquet(?)
                {where_sql}
                ORDER BY snapshot_ts DESC, composite_score DESC
                LIMIT ?
            """
            df = con.execute(sql, params).df()
        finally:
            con.close()

        if df.empty:
            return []

        out: list[dict[str, Any]] = []
        for rec in df.to_dict(orient="records"):
            out.append(
                {
                    "snapshot_id": rec["snapshot_id"],
                    "batch_id": rec["batch_id"],
                    "snapshot_ts": str(rec["snapshot_ts"])[:19],
                    "trade_date": rec["trade_date"],
                    "market_scope": rec["market_scope"],
                    "trigger_source": rec["trigger_source"],
                    "symbol": rec["symbol"],
                    "name": rec["name"],
                    "market": rec["market"],
                    "asset_type": rec["asset_type"],
                    "currency": rec["currency"],
                    "sector": rec["sector"],
                    "tier": rec["tier"],
                    "tier_cn": rec["tier_cn"],
                    "current_price": _clean_num(rec["current_price"], 3),
                    "ideal_buy_price": _clean_num(rec["ideal_buy_price"], 3),
                    "sell_target_price": _clean_num(rec["sell_target_price"], 3),
                    "stop_loss_price": _clean_num(rec["stop_loss_price"], 3),
                    "reward_risk_ratio": _clean_num(rec["reward_risk_ratio"], 2),
                    "composite_score": _clean_num(rec["composite_score"], 2),
                    "factor_tech_score": _clean_num(rec["factor_tech_score"], 1),
                    "factor_flow_score": _clean_num(rec["factor_flow_score"], 1),
                    "factor_cross_or_alpha_score": _clean_num(rec["factor_cross_or_alpha_score"], 1),
                    "factor_catalyst_score": _clean_num(rec["factor_catalyst_score"], 1),
                    "factor_sector_score": _clean_num(rec["factor_sector_score"], 1),
                    "intraday_drift_pct": _clean_num(rec["intraday_drift_pct"], 2),
                    "fwd_ret_1d_pct": _clean_num(rec["fwd_ret_1d_pct"], 2),
                    "fwd_ret_3d_pct": _clean_num(rec["fwd_ret_3d_pct"], 2),
                    "fwd_ret_5d_pct": _clean_num(rec["fwd_ret_5d_pct"], 2),
                    "fwd_mfe_5d_pct": _clean_num(rec["fwd_mfe_5d_pct"], 2),
                    "fwd_mae_5d_pct": _clean_num(rec["fwd_mae_5d_pct"], 2),
                    "hit_ideal_buy_5d": None if pd.isna(rec["hit_ideal_buy_5d"]) else bool(rec["hit_ideal_buy_5d"]),
                    "hit_target_5d": None if pd.isna(rec["hit_target_5d"]) else bool(rec["hit_target_5d"]),
                    "hit_stop_5d": None if pd.isna(rec["hit_stop_5d"]) else bool(rec["hit_stop_5d"]),
                    "rationale_text": rec["rationale_text"] or "",
                }
            )
        return out

    def export_csv_text(
        self,
        dataset: str = "decisions",
        scope: str = "ALL",
        include_replay: bool = True,
    ) -> str:
        target = (
            self.sectors_file
            if dataset == "sectors"
            else (self.adr_file if dataset == "adr_parity" else self.decisions_file)
        )
        if not target.exists():
            return ""
        df = pd.read_parquet(target)
        if df.empty:
            return ""
        if "market_scope" in df.columns and scope in ("AH", "US"):
            df = df[df["market_scope"] == scope]
        if not include_replay and "trigger_source" in df.columns:
            df = df[df["trigger_source"] != "historical_pit_replay"]
        df = df.sort_values("snapshot_ts", ascending=False)
        return "\ufeff" + df.to_csv(index=False)

    def compute_regression_and_review_summary(
        self,
        scope: str = "ALL",
        include_replay: bool = True,
    ) -> dict[str, Any]:
        """Computes storage diagnostics, intraday decision drift, tier monotonicity hit-rates,
        and 5-factor Cross-Sectional IC / RankIC + Standardized OLS Regression.
        """
        files_info = {}
        total_disk_bytes = 0
        for label, fpath in [
            ("decisions", self.decisions_file),
            ("sectors", self.sectors_file),
            ("adr_parity", self.adr_file),
        ]:
            exists = fpath.exists()
            sz = fpath.stat().st_size if exists else 0
            total_disk_bytes += sz
            files_info[label] = {
                "path": fpath.as_posix(),
                "exists": exists,
                "size_kb": round(sz / 1024.0, 2),
            }

        empty_resp = {
            "scope": scope,
            "include_replay": include_replay,
            "storage": {
                "analytics_dir": self.analytics_dir.as_posix(),
                "engine": "Apache Parquet (Columnar) + DuckDB Vectorized SQL",
                "total_rows": 0,
                "live_rows": 0,
                "replay_rows": 0,
                "filtered_rows": 0,
                "total_batches": 0,
                "live_batches": 0,
                "covered_dates_count": 0,
                "min_trade_date": None,
                "max_trade_date": None,
                "latest_ah_ts": None,
                "latest_us_ts": None,
                "disk_size_kb": round(total_disk_bytes / 1024.0, 2),
                "files": files_info,
                "duckdb_sample_sql": (
                    f"SELECT symbol, tier, composite_score, fwd_ret_5d_pct "
                    f"FROM read_parquet('{self.decisions_file.as_posix()}') "
                    f"WHERE fwd_ret_5d_pct IS NOT NULL ORDER BY snapshot_ts DESC LIMIT 20;"
                ),
            },
            "regression": {
                "ready": False,
                "target_col": None,
                "target_label": "等待回填多日K线后验收益 (可点击上方一键回溯校准)",
                "sample_count": 0,
                "batch_count_used": 0,
                "r_squared": 0.0,
                "intercept": 0.0,
                "factors": [],
                "model_insight": "当前已开启实时决策自动落盘；点击「一键生成历史PIT决策并回填收益」即可立即运行 T+5 多因子回归校准。",
            },
            "tier_scorecard": [],
            "intraday_drifts": [],
            "recent_batches": [],
        }

        if not self.decisions_file.exists():
            return empty_resp

        full_df = pd.read_parquet(self.decisions_file)
        if full_df.empty:
            return empty_resp

        live_mask_all = full_df["trigger_source"] != "historical_pit_replay"
        ah_sub = full_df[full_df["market_scope"] == "AH"]
        us_sub = full_df[full_df["market_scope"] == "US"]
        latest_ah_ts = str(ah_sub["snapshot_ts"].max())[:19] if not ah_sub.empty else None
        latest_us_ts = str(us_sub["snapshot_ts"].max())[:19] if not us_sub.empty else None

        df = full_df.copy()
        if scope in ("AH", "US"):
            df = df[df["market_scope"] == scope]
        if not include_replay:
            df = df[df["trigger_source"] != "historical_pit_replay"]

        empty_resp["storage"].update(
            {
                "total_rows": int(len(full_df)),
                "live_rows": int(live_mask_all.sum()),
                "replay_rows": int((~live_mask_all).sum()),
                "filtered_rows": int(len(df)),
                "total_batches": int(full_df["batch_id"].nunique()),
                "live_batches": int(full_df.loc[live_mask_all, "batch_id"].nunique()),
                "covered_dates_count": int(full_df["trade_date"].nunique()),
                "min_trade_date": str(full_df["trade_date"].min()),
                "max_trade_date": str(full_df["trade_date"].max()),
                "latest_ah_ts": latest_ah_ts,
                "latest_us_ts": latest_us_ts,
            }
        )

        if df.empty:
            return empty_resp

        # 1. Recent Batches Summary
        batch_grp = (
            df.groupby(["batch_id", "trade_date", "market_scope", "trigger_source"], as_index=False)
            .agg(
                snapshot_ts=("snapshot_ts", "max"),
                row_count=("symbol", "count"),
                buy_count=("tier", lambda s: int(s.isin(["STRONG_BUY", "BUY"]).sum())),
                sell_count=("tier", lambda s: int(s.isin(["STRONG_SELL", "SELL"]).sum())),
                avg_score=("composite_score", "mean"),
                eval_5d_count=("fwd_ret_5d_pct", lambda s: int(s.notna().sum())),
            )
            .sort_values("snapshot_ts", ascending=False)
            .head(15)
        )
        recent_batches = [
            {
                "batch_id": r["batch_id"],
                "snapshot_ts": str(r["snapshot_ts"])[:19],
                "trade_date": r["trade_date"],
                "market_scope": r["market_scope"],
                "trigger_source": r["trigger_source"],
                "row_count": int(r["row_count"]),
                "buy_count": int(r["buy_count"]),
                "sell_count": int(r["sell_count"]),
                "avg_score": round(float(r["avg_score"]), 2),
                "eval_5d_count": int(r["eval_5d_count"]),
            }
            for r in batch_grp.to_dict(orient="records")
        ]

        # 2. Intraday / Cross-Batch Rating Drift & Score Delta on Latest Trade Date
        intraday_drifts: list[dict[str, Any]] = []
        live_df = df[df["trigger_source"] != "historical_pit_replay"]
        drift_src = live_df if not live_df.empty else df
        latest_date = str(drift_src["trade_date"].max())
        day_df = drift_src[drift_src["trade_date"] == latest_date].sort_values("snapshot_ts")
        if day_df["batch_id"].nunique() >= 2:
            first_per_sym = day_df.groupby("symbol", as_index=False).first()
            last_per_sym = day_df.groupby("symbol", as_index=False).last()
            merged_day = first_per_sym.merge(last_per_sym, on="symbol", suffixes=("_first", "_last"))
            for r in merged_day.to_dict(orient="records"):
                if r["batch_id_first"] == r["batch_id_last"]:
                    continue
                score_delta = float(r["composite_score_last"]) - float(r["composite_score_first"])
                px_first = max(float(r["current_price_first"]), 1e-4)
                px_delta_pct = ((float(r["current_price_last"]) - px_first) / px_first) * 100.0
                tier_changed = r["tier_first"] != r["tier_last"]
                if tier_changed or abs(score_delta) >= 0.4 or abs(px_delta_pct) >= 0.2:
                    intraday_drifts.append(
                        {
                            "symbol": r["symbol"],
                            "name": r["name_last"],
                            "market_scope": r["market_scope_last"],
                            "first_ts": str(r["snapshot_ts_first"])[11:19],
                            "last_ts": str(r["snapshot_ts_last"])[11:19],
                            "tier_first": r["tier_first"],
                            "tier_last": r["tier_last"],
                            "tier_changed": tier_changed,
                            "score_first": round(float(r["composite_score_first"]), 1),
                            "score_last": round(float(r["composite_score_last"]), 1),
                            "score_delta": round(score_delta, 2),
                            "price_first": _clean_num(r["current_price_first"], 3),
                            "price_last": _clean_num(r["current_price_last"], 3),
                            "price_delta_pct": round(px_delta_pct, 2),
                        }
                    )
            intraday_drifts.sort(
                key=lambda x: (1 if x["tier_changed"] else 0, abs(x["score_delta"]), abs(x["price_delta_pct"])),
                reverse=True,
            )
            intraday_drifts = intraday_drifts[:20]

        # 3. Tier Monotonicity & Execution Hit-Rate Scorecard
        tier_order = ["STRONG_BUY", "BUY", "WATCH", "NEUTRAL", "SELL", "STRONG_SELL"]
        tier_labels = {
            "STRONG_BUY": "🔥 强烈推荐买入 (STRONG_BUY)",
            "BUY": "🔴 推荐逢低买入 (BUY)",
            "WATCH": "👀 重点关注跟踪 (WATCH)",
            "NEUTRAL": "⚖️ 中性持有观望 (NEUTRAL)",
            "SELL": "🟢 建议逢高卖出 (SELL)",
            "STRONG_SELL": "🟢 强烈建议卖出 (STRONG_SELL)",
        }
        tier_scorecard: list[dict[str, Any]] = []
        for t_code in tier_order:
            sub = df[df["tier"] == t_code]
            if sub.empty:
                continue
            # Prefer 5d return for win-rate, fallback to 1d, fallback to intraday drift
            ret_series = sub["fwd_ret_5d_pct"].dropna()
            if ret_series.empty:
                ret_series = sub["fwd_ret_1d_pct"].dropna()
            if ret_series.empty:
                ret_series = sub["intraday_drift_pct"].dropna()
                ret_series = ret_series[ret_series != 0.0]

            win_rate = None
            if not ret_series.empty:
                if t_code in ("SELL", "STRONG_SELL"):
                    # For SELL signals, stock dropping or underperforming (<= 0%) validates risk-exit!
                    win_rate = round(float((ret_series <= 0.0).mean() * 100.0), 1)
                else:
                    win_rate = round(float((ret_series > 0.0).mean() * 100.0), 1)

            b_hit = sub["hit_ideal_buy_5d"].dropna()
            t_hit = sub["hit_target_5d"].dropna()
            s_hit = sub["hit_stop_5d"].dropna()
            tier_scorecard.append(
                {
                    "tier": t_code,
                    "tier_label": tier_labels.get(t_code, t_code),
                    "count": int(len(sub)),
                    "evaluated_count": int(sub["fwd_ret_1d_pct"].notna().sum()),
                    "avg_score": round(float(sub["composite_score"].mean()), 1),
                    "directional_win_rate_pct": win_rate,
                    "avg_intraday_pct": _clean_num(sub["intraday_drift_pct"].mean(), 2),
                    "avg_ret_1d_pct": _clean_num(sub["fwd_ret_1d_pct"].mean(), 2),
                    "avg_ret_3d_pct": _clean_num(sub["fwd_ret_3d_pct"].mean(), 2),
                    "avg_ret_5d_pct": _clean_num(sub["fwd_ret_5d_pct"].mean(), 2),
                    "buy_fill_rate_5d_pct": _clean_num(b_hit.astype(float).mean() * 100.0, 1) if len(b_hit) else None,
                    "target_hit_rate_5d_pct": _clean_num(t_hit.astype(float).mean() * 100.0, 1) if len(t_hit) else None,
                    "stop_hit_rate_5d_pct": _clean_num(s_hit.astype(float).mean() * 100.0, 1) if len(s_hit) else None,
                }
            )

        # 4. Five-Factor IC / RankIC & Standardized Ridge-Stabilized OLS Regression
        target_candidates = [
            ("fwd_ret_5d_pct", "T+5 真实前瞻收益率 (%)"),
            ("fwd_ret_3d_pct", "T+3 真实前瞻收益率 (%)"),
            ("fwd_ret_1d_pct", "T+1 真实前瞻收益率 (%)"),
            ("intraday_drift_pct", "盘中/当日刷新后价格漂移率 (%)"),
        ]
        chosen_col: str | None = None
        chosen_label = "等待多日后验行情回填"
        reg_df = pd.DataFrame()

        factor_cols = [f[0] for f in FACTOR_DEFINITIONS]
        for col_name, col_lbl in target_candidates:
            cand = df.dropna(subset=[col_name, *factor_cols])
            if len(cand) >= 18 and float(cand[col_name].std()) > 1e-6:
                chosen_col = col_name
                chosen_label = col_lbl
                reg_df = cand
                break

        regression_out = empty_resp["regression"]
        if chosen_col is not None and not reg_df.empty:
            y = reg_df[chosen_col].to_numpy(dtype=float)
            X_raw = reg_df[factor_cols].to_numpy(dtype=float)
            n_obs, k_fac = X_raw.shape

            x_mean = X_raw.mean(axis=0)
            x_std = np.where(X_raw.std(axis=0) > 1e-6, X_raw.std(axis=0), 1.0)
            X_z = (X_raw - x_mean) / x_std

            # Design matrix with intercept; mild Tikhonov regularization (1e-3) prevents collinearity blowup
            X_design = np.column_stack([np.ones(n_obs), X_z])
            reg_eye = np.eye(k_fac + 1) * 1e-3
            reg_eye[0, 0] = 0.0
            xtx_inv = np.linalg.pinv(X_design.T @ X_design + reg_eye)
            params = xtx_inv @ (X_design.T @ y)
            intercept = float(params[0])
            betas = params[1:]

            y_hat = X_design @ params
            resid = y - y_hat
            sse = float(np.sum(resid**2))
            sst = float(np.sum((y - y.mean()) ** 2))
            r_sq = max(0.0, 1.0 - sse / max(sst, 1e-9))
            dof = max(n_obs - k_fac - 1, 1)
            sigma2 = sse / dof
            se_params = np.sqrt(np.maximum(np.diag(xtx_inv) * sigma2, 1e-12))
            t_stats = betas / se_params[1:]

            # Cross-batch RankIC & ICIR calculation
            batch_rank_ics: dict[str, list[float]] = {fc: [] for fc in factor_cols}
            for _, bgrp in reg_df.groupby("batch_id"):
                if len(bgrp) < 8 or float(bgrp[chosen_col].std()) <= 1e-6:
                    continue
                y_rk = bgrp[chosen_col].rank(method="average")
                for fc in factor_cols:
                    if float(bgrp[fc].std()) <= 1e-6:
                        continue
                    x_rk = bgrp[fc].rank(method="average")
                    ic_val = float(x_rk.corr(y_rk))
                    if np.isfinite(ic_val):
                        batch_rank_ics[fc].append(ic_val)

            # Positive predictive strength for empirical weight calibration
            pos_strength = np.maximum(betas, 0.02)
            emp_weights = (pos_strength / np.sum(pos_strength)) * 100.0

            y_rank_all = pd.Series(y).rank(method="average")
            factors_payload: list[dict[str, Any]] = []
            best_factor_name = ""
            best_rank_ic = -999.0

            for idx, (f_col, f_name, base_w) in enumerate(FACTOR_DEFINITIONS):
                x_ser = pd.Series(X_raw[:, idx])
                p_ic = float(x_ser.corr(pd.Series(y))) if float(x_ser.std()) > 1e-6 else 0.0
                r_ic_pooled = float(x_ser.rank(method="average").corr(y_rank_all)) if float(x_ser.std()) > 1e-6 else 0.0

                b_ics = batch_rank_ics[f_col]
                mean_rank_ic = float(np.mean(b_ics)) if b_ics else r_ic_pooled
                ic_std = float(np.std(b_ics)) if len(b_ics) >= 2 else 0.0
                ic_ir = (mean_rank_ic / ic_std) if ic_std > 1e-4 else (mean_rank_ic * 3.0)

                if mean_rank_ic > best_rank_ic:
                    best_rank_ic = mean_rank_ic
                    best_factor_name = f_name

                beta_val = float(betas[idx])
                t_val = float(t_stats[idx])
                if mean_rank_ic >= 0.05 and beta_val > 0:
                    verdict = "🔴 显著正Alpha驱动 (建议维持/超配权重)"
                elif mean_rank_ic >= 0.015 or beta_val > 0:
                    verdict = "⚖️ 温和正向贡献 (因子方向有效)"
                elif mean_rank_ic <= -0.04 and beta_val < 0:
                    verdict = "🟢 近期因子反向衰减 (建议下调权重或均值回归切换)"
                else:
                    verdict = "👀 截面区分度中性 (建议结合赛道过滤)"

                factors_payload.append(
                    {
                        "factor_key": f_col,
                        "factor_name": f_name,
                        "pearson_ic": _clean_num(p_ic, 4) or 0.0,
                        "rank_ic": _clean_num(mean_rank_ic, 4) or 0.0,
                        "ic_ir": _clean_num(ic_ir, 2) or 0.0,
                        "ols_beta_std": _clean_num(beta_val, 4) or 0.0,
                        "t_stat": _clean_num(t_val, 2) or 0.0,
                        "baseline_weight_pct": round(base_w, 1),
                        "suggested_weight_pct": round(float(emp_weights[idx]), 1),
                        "verdict": verdict,
                    }
                )

            # Composite score overall RankIC
            comp_ser = reg_df["composite_score"]
            comp_rank_ic = (
                float(comp_ser.rank(method="average").corr(reg_df[chosen_col].rank(method="average")))
                if float(comp_ser.std()) > 1e-6
                else 0.0
            )
            regression_out = {
                "ready": True,
                "target_col": chosen_col,
                "target_label": chosen_label,
                "sample_count": int(n_obs),
                "batch_count_used": int(reg_df["batch_id"].nunique()),
                "r_squared": round(r_sq, 4),
                "intercept": round(intercept, 4),
                "composite_rank_ic": _clean_num(comp_rank_ic, 4) or 0.0,
                "factors": factors_payload,
                "model_insight": (
                    f"基于 {n_obs} 条持久化决策样本对「{chosen_label}」进行多元标准化回归："
                    f"综合评分截面 RankIC = {comp_rank_ic:+.3f}，模型拟合度 R² = {r_sq * 100:.2f}%；"
                    f"当前最强正向解释因子为「{best_factor_name}」(RankIC {best_rank_ic:+.3f})。"
                ),
            }

        empty_resp["regression"] = regression_out
        empty_resp["tier_scorecard"] = tier_scorecard
        empty_resp["intraday_drifts"] = intraday_drifts
        empty_resp["recent_batches"] = recent_batches
        return empty_resp
