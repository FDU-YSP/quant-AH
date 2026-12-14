from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
import json
import logging
import os
from pathlib import Path
import threading
from typing import Any
import urllib.request
import uuid

import numpy as np
import pandas as pd

from quant_ah.core.config import DATA_DIR
from quant_ah.limit_up.models import LimitUpDashboardResponse, LimitUpPersistenceStatus
from quant_ah.limit_up.provider import AShareLimitUpProvider

logger = logging.getLogger(__name__)


TIER_ORDER = [
    ("HIGH_PROB_SURGE", "🔥 极高概率续涨/晋级 (≥77分)"),
    ("GOOD_PREMIUM", "🔴 看好次日高开溢价 (66~76.9分)"),
    ("NEUTRAL_WATCH", "🟡 分化博弈·冲高兑现 (53~65.9分)"),
    ("TRAP_CAUTION", "⚠️ 谨防低开/一日游 (<53分)"),
]


class LimitUpSnapshotStore:
    """Persistent local archive for A-share sealed limit-up snapshots and T+1 continuation verification."""

    def __init__(
        self,
        storage_dir: Path | None = None,
        prefer_live: bool = True,
        timeout_sec: float = 8.0,
    ) -> None:
        self.storage_dir = storage_dir or (DATA_DIR / "limit_up")
        self.daily_dir = self.storage_dir / "daily"
        self.batches_dir = self.storage_dir / "batches"
        self.parquet_file = self.storage_dir / "limit_up_snapshots.parquet"
        self.prefer_live = prefer_live
        self.timeout_sec = timeout_sec
        self._lock = threading.RLock()

        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.daily_dir.mkdir(parents=True, exist_ok=True)
        self.batches_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Atomic Parquet I/O
    # ------------------------------------------------------------------
    def _load_parquet_df(self) -> pd.DataFrame:
        with self._lock:
            if not self.parquet_file.exists():
                return pd.DataFrame()
            try:
                return pd.read_parquet(self.parquet_file)
            except Exception as exc:
                logger.warning(f"Corrupted limit_up_snapshots.parquet, resetting backup: {exc}")
                bak = self.parquet_file.with_suffix(".parquet.corrupt")
                try:
                    self.parquet_file.replace(bak)
                except OSError:
                    pass
                return pd.DataFrame()

    def _save_parquet_df(self, df: pd.DataFrame) -> None:
        with self._lock:
            self.storage_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.parquet_file.with_name(
                f".{self.parquet_file.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp.parquet"
            )
            try:
                df.to_parquet(tmp, index=False)
                tmp.replace(self.parquet_file)
            finally:
                if tmp.exists():
                    try:
                        tmp.unlink()
                    except OSError:
                        pass

    def get_parquet_df(self) -> pd.DataFrame:
        return self._load_parquet_df().copy()

    def _disk_usage_kb(self) -> float:
        total_bytes = 0
        for p in self.storage_dir.rglob("*"):
            if p.is_file() and ".tmp" not in p.name:
                try:
                    total_bytes += p.stat().st_size
                except OSError:
                    pass
        return round(total_bytes / 1024.0, 1)

    # ------------------------------------------------------------------
    # Save Snapshot (Parquet + CSV + JSON + Markdown)
    # ------------------------------------------------------------------
    def _build_snapshot_rows(
        self,
        dashboard: LimitUpDashboardResponse,
        snapshot_id: str,
        ts_str: str,
        clean_note: str,
        is_auto_persisted: bool = False,
    ) -> list[dict[str, Any]]:
        strat_ver = dashboard.adaptive_strategy.version if dashboard.adaptive_strategy else "v1.0"
        rows: list[dict[str, Any]] = []
        for sec_group in dashboard.sectors:
            for st in sec_group.stocks:
                fs = st.factor_scores
                rows.append(
                    {
                        "snapshot_id": snapshot_id,
                        "trade_date": dashboard.trade_date,
                        "saved_at": ts_str,
                        "market_session_label": dashboard.market_session_label,
                        "note": clean_note,
                        "is_auto_persisted": bool(is_auto_persisted),
                        "strategy_version": strat_ver,
                        "symbol": st.symbol,
                        "code": st.code,
                        "name": st.name,
                        "board_type": st.board_type,
                        "limit_pct_rule": int(st.limit_pct_rule),
                        "is_st": bool(st.is_st),
                        "sector": st.sector,
                        "macro_theme": st.macro_theme,
                        "sector_role": st.sector_role,
                        "sector_sealed_count": int(st.sector_sealed_count),
                        "streak_count": int(st.streak_count),
                        "zt_days_window": int(st.zt_days_window),
                        "zt_count_in_window": int(st.zt_count_in_window),
                        "zt_stats_label": st.zt_stats_label,
                        "board_shape": st.board_shape,
                        "saved_price": float(st.price),
                        "prev_close": float(st.prev_close),
                        "open_price": float(st.open_price),
                        "low_price": float(st.low_price),
                        "pct_chg": float(st.pct_chg),
                        "open_pct": float(st.open_pct),
                        "intraday_amplitude_pct": float(st.intraday_amplitude_pct),
                        "first_seal_time": st.first_seal_time,
                        "last_seal_time": st.last_seal_time,
                        "seal_funds_cny_mn": float(st.seal_funds_cny_mn),
                        "bid1_lots": int(st.bid1_lots),
                        "seal_to_float_pct": float(st.seal_to_float_pct),
                        "seal_to_turnover_pct": float(st.seal_to_turnover_pct),
                        "turnover_rate_pct": float(st.turnover_rate_pct),
                        "turnover_cny_mn": float(st.turnover_cny_mn),
                        "float_mkt_cap_bn": float(st.float_mkt_cap_bn),
                        "total_mkt_cap_bn": float(st.total_mkt_cap_bn),
                        "broken_count": int(st.broken_count),
                        "continuation_score": float(st.continuation_score),
                        "next_day_up_prob_pct": float(st.next_day_up_prob_pct),
                        "tier": st.tier.value,
                        "tier_cn": st.tier_cn,
                        "expected_next_open_range": st.expected_next_open_range,
                        "factor_seal_strength": float(fs.seal_strength),
                        "factor_seal_timing": float(fs.seal_timing),
                        "factor_chip_turnover": float(fs.chip_turnover),
                        "factor_sector_synergy": float(fs.sector_synergy),
                        "factor_streak_momentum": float(fs.streak_momentum),
                        "factor_cap_elasticity": float(fs.cap_elasticity),
                        "rationale_text": "；".join(st.rationale),
                        "risk_flags_text": "；".join(st.risk_flags),
                        "next_day_plan": st.next_day_plan,
                        # Verification fields populated on Day 2 (or same-day check)
                        "verify_status": "PENDING_NEXT_DAY",
                        "verified_at": None,
                        "verify_trade_date": None,
                        "next_open_price": np.nan,
                        "next_high_price": np.nan,
                        "next_low_price": np.nan,
                        "next_close_price": np.nan,
                        "next_open_pct": np.nan,
                        "next_high_pct": np.nan,
                        "next_low_pct": np.nan,
                        "next_close_pct": np.nan,
                        "hit_next_limit_up": None,
                        "verdict_label": "⏳ 待次日开盘验证",
                    }
                )
        return rows

    def save_snapshot(
        self,
        dashboard: LimitUpDashboardResponse,
        note: str = "",
        saved_at: datetime | None = None,
        snapshot_id_override: str | None = None,
        is_auto_persisted: bool = False,
    ) -> dict[str, Any]:
        now = saved_at or datetime.now()
        ts_str = now.strftime("%Y-%m-%d %H:%M:%S")
        snapshot_id = snapshot_id_override or f"{dashboard.trade_date}_{now.strftime('%H%M%S')}"
        clean_note = (note or "").strip()

        rows = self._build_snapshot_rows(
            dashboard=dashboard,
            snapshot_id=snapshot_id,
            ts_str=ts_str,
            clean_note=clean_note,
            is_auto_persisted=is_auto_persisted,
        )
        new_df = pd.DataFrame(rows)
        verify_cols = [
            "verify_status",
            "verified_at",
            "verify_trade_date",
            "next_open_price",
            "next_high_price",
            "next_low_price",
            "next_close_price",
            "next_open_pct",
            "next_high_pct",
            "next_low_pct",
            "next_close_pct",
            "hit_next_limit_up",
            "verdict_label",
        ]
        with self._lock:
            existing_df = self._load_parquet_df()
            if not existing_df.empty and "snapshot_id" in existing_df.columns:
                prev_same = existing_df[existing_df["snapshot_id"] == snapshot_id]
                if not prev_same.empty and not new_df.empty and "verify_status" in prev_same.columns:
                    verified_prev = prev_same[prev_same["verify_status"] != "PENDING_NEXT_DAY"]
                    if not verified_prev.empty:
                        v_map = verified_prev.drop_duplicates("symbol", keep="last").set_index("symbol")
                        for idx in new_df.index:
                            sym = str(new_df.at[idx, "symbol"])
                            if sym in v_map.index:
                                for vc in verify_cols:
                                    if vc in v_map.columns:
                                        new_df.at[idx, vc] = v_map.at[sym, vc]
                existing_df = existing_df[existing_df["snapshot_id"] != snapshot_id]
                merged_df = pd.concat([existing_df, new_df], ignore_index=True)
            else:
                merged_df = new_df
            if not merged_df.empty:
                self._save_parquet_df(merged_df)

            # 1) Save full structured JSON (both batch-level and canonical daily file)
            payload_dict = dashboard.model_dump(mode="json")
            payload_dict["saved_snapshot_meta"] = {
                "snapshot_id": snapshot_id,
                "saved_at": ts_str,
                "note": clean_note,
                "is_auto_persisted": is_auto_persisted,
            }
            batch_json_path = self.batches_dir / f"{snapshot_id}.json"
            daily_json_path = self.daily_dir / f"{dashboard.trade_date}_limit_up_snapshot.json"
            json_text = json.dumps(payload_dict, ensure_ascii=False, indent=2)
            batch_json_path.write_text(json_text, encoding="utf-8")
            daily_json_path.write_text(json_text, encoding="utf-8")

            # 2) Save Excel-ready UTF-8-SIG CSV
            daily_csv_path = self.daily_dir / f"{dashboard.trade_date}_limit_up_snapshot.csv"
            self._write_readable_csv(new_df, daily_csv_path)

            # 3) Save clean Markdown review archive
            daily_md_path = self.daily_dir / f"{dashboard.trade_date}_limit_up_review.md"
            daily_md_path.write_text(
                self._render_markdown_archive(dashboard, snapshot_id, ts_str, clean_note, new_df),
                encoding="utf-8",
            )
            total_snaps = int(merged_df["snapshot_id"].nunique()) if not merged_df.empty else 0
            total_rows = int(len(merged_df))

        return {
            "saved": True,
            "snapshot_id": snapshot_id,
            "trade_date": dashboard.trade_date,
            "saved_at": ts_str,
            "note": clean_note,
            "is_auto_persisted": is_auto_persisted,
            "stock_count": len(rows),
            "sector_count": len(dashboard.sectors),
            "high_prob_count": dashboard.high_prob_count,
            "good_premium_count": dashboard.good_premium_count,
            "total_snapshots": total_snaps,
            "total_saved_rows": total_rows,
            "files": {
                "parquet_path": str(self._rel_or_abs(self.parquet_file)),
                "csv_path": str(self._rel_or_abs(daily_csv_path)),
                "json_path": str(self._rel_or_abs(daily_json_path)),
                "markdown_path": str(self._rel_or_abs(daily_md_path)),
                "batch_json_path": str(self._rel_or_abs(batch_json_path)),
            },
            "disk_size_kb": self._disk_usage_kb(),
        }

    def auto_persist_daily_snapshot(
        self,
        dashboard: LimitUpDashboardResponse,
        saved_at: datetime | None = None,
    ) -> LimitUpPersistenceStatus:
        """Automatically persists today's complete limit-up pool & sector metrics locally."""
        auto_id = f"{dashboard.trade_date}_auto"
        res = self.save_snapshot(
            dashboard=dashboard,
            note="系统自动持久化涨停快照",
            saved_at=saved_at,
            snapshot_id_override=auto_id,
            is_auto_persisted=True,
        )
        return LimitUpPersistenceStatus(
            auto_persisted=True,
            snapshot_id=res["snapshot_id"],
            saved_at=res["saved_at"],
            latest_snapshot_id=res["snapshot_id"],
            last_saved_at=res["saved_at"],
            storage_dir=self._rel_or_abs(self.storage_dir),
            total_snapshots=res["total_snapshots"],
            total_saved_rows=res["total_saved_rows"],
            disk_size_kb=res["disk_size_kb"],
            daily_csv_path=res["files"]["csv_path"],
            daily_json_path=res["files"]["json_path"],
            daily_md_path=res["files"]["markdown_path"],
            parquet_path=res["files"]["parquet_path"],
            files=res["files"],
        )

    def get_persistence_status(self, trade_date: str | None = None) -> LimitUpPersistenceStatus:
        info = self.list_snapshots()
        snaps = info.get("snapshots") or []
        matched = next((s for s in snaps if trade_date and s["trade_date"] == trade_date), snaps[0] if snaps else None)
        return LimitUpPersistenceStatus(
            auto_persisted=bool(matched),
            snapshot_id=matched["snapshot_id"] if matched else None,
            saved_at=matched["saved_at"] if matched else None,
            latest_snapshot_id=matched["snapshot_id"] if matched else None,
            last_saved_at=matched["saved_at"] if matched else None,
            storage_dir=info["storage_dir"],
            total_snapshots=info["total_snapshots"],
            total_saved_rows=info["total_saved_rows"],
            disk_size_kb=info["disk_size_kb"],
            daily_csv_path=matched["csv_file"] if matched else None,
            daily_json_path=matched["json_file"] if matched else None,
            daily_md_path=matched["md_file"] if matched else None,
            parquet_path=info["parquet_path"],
            files={
                "parquet_path": info["parquet_path"],
                "csv_path": matched["csv_file"] if matched else "",
                "json_path": matched["json_file"] if matched else "",
                "markdown_path": matched["md_file"] if matched else "",
            } if matched else {"parquet_path": info["parquet_path"]},
        )

    def _rel_or_abs(self, path: Path) -> str:
        try:
            return str(path.relative_to(DATA_DIR.parent))
        except ValueError:
            return str(path)

    def _write_readable_csv(self, df: pd.DataFrame, target_path: Path) -> None:
        if df.empty:
            target_path.write_text("", encoding="utf-8-sig")
            return
        col_map = {
            "snapshot_id": "快照批次ID",
            "trade_date": "涨停交易日",
            "saved_at": "保存时间",
            "sector": "所属行业板块",
            "macro_theme": "十大主线赛道",
            "symbol": "股票代码",
            "name": "股票名称",
            "board_type": "市场板块",
            "zt_stats_label": "连板高度",
            "sector_role": "板块身位",
            "board_shape": "封板形态",
            "saved_price": "封板涨停价(元)",
            "prev_close": "昨收价(元)",
            "open_price": "开盘价(元)",
            "low_price": "盘中最低价(元)",
            "pct_chg": "当日涨幅(%)",
            "open_pct": "开盘涨幅(%)",
            "intraday_amplitude_pct": "日内振幅(%)",
            "first_seal_time": "首次封板时间",
            "last_seal_time": "最后封板时间",
            "seal_funds_cny_mn": "买一封单额(百万元)",
            "bid1_lots": "买一排队手数",
            "seal_to_turnover_pct": "封成比(%)",
            "seal_to_float_pct": "封流比(%)",
            "turnover_rate_pct": "换手率(%)",
            "turnover_cny_mn": "当日成交额(百万元)",
            "broken_count": "炸板次数",
            "float_mkt_cap_bn": "流通市值(亿元)",
            "total_mkt_cap_bn": "总市值(亿元)",
            "strategy_version": "打分策略版本",
            "continuation_score": "次日续涨综合分",
            "next_day_up_prob_pct": "预估续涨胜率(%)",
            "tier_cn": "次日续涨评级",
            "expected_next_open_range": "预计次日开盘区间",
            "verify_trade_date": "复盘验证交易日",
            "next_open_pct": "次日实际开盘涨幅(%)",
            "next_high_pct": "次日最高冲高幅度(%)",
            "next_low_pct": "次日最低回撤幅度(%)",
            "next_close_pct": "次日收盘/最新涨跌幅(%)",
            "verdict_label": "次日验证结论",
            "rationale_text": "核心看涨逻辑",
            "risk_flags_text": "风险排雷提示",
            "next_day_plan": "次日竞价与盘中预案",
        }
        ordered_cols = [c for c in col_map if c in df.columns]
        out_df = df[ordered_cols].rename(columns=col_map)
        out_df.to_csv(target_path, index=False, encoding="utf-8-sig")

    def _render_markdown_archive(
        self,
        dashboard: LimitUpDashboardResponse | None,
        snapshot_id: str,
        saved_at: str,
        note: str,
        df: pd.DataFrame,
        tier_scorecard: list[dict[str, Any]] | None = None,
    ) -> str:
        trade_date = str(df["trade_date"].iloc[0]) if not df.empty else (dashboard.trade_date if dashboard else "--")
        lines = [
            f"# 🔥 A股封板涨停池本地复盘档案（{trade_date}）",
            "",
            f"- **快照批次 ID**：`{snapshot_id}`",
            f"- **落盘保存时间**：`{saved_at}`",
        ]
        if dashboard is not None:
            emo_txt = (
                dashboard.market_emotion_label
                if "℃" in dashboard.market_emotion_label
                else f"{dashboard.market_emotion_label} ({dashboard.market_emotion_score:.0f}℃)"
            )
            lines.extend(
                [
                    f"- **行情时段与情绪**：{dashboard.market_session_label} ｜ {emo_txt}",
                    f"- **封板全貌**：封死涨停 **{dashboard.total_sealed_count}** 只 ｜ 炸板 **{dashboard.total_broken_count}** 只 ｜ 封板率 **{dashboard.market_seal_rate_pct:.1f}%** ｜ 最高空间 **{dashboard.max_streak_count} 连板**",
                    f"- **量化分层**：🔥极高概率续涨 **{dashboard.high_prob_count}** 只 ｜ 🔴看好高开溢价 **{dashboard.good_premium_count}** 只",
                ]
            )
        if note:
            lines.append(f"- **人工复盘备注**：{note}")
        lines.append("")

        if tier_scorecard:
            lines.extend(
                [
                    "## 一、次日实盘对比验证成绩单（预测评级 vs 真实表现）",
                    "",
                    "| 预测分层 | 样本数 | 预测均分 | 次日高开率 | 盘中冲高≥3%率 | 收盘上涨胜率 | 连板晋级率 | 平均开盘 | 平均最高 | 平均收盘 |",
                    "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
                ]
            )
            for t in tier_scorecard:
                if t["count"] == 0:
                    continue
                fmt_p = lambda v: f"{v:+.2f}%" if v is not None else "--"
                fmt_r = lambda v: f"{v:.1f}%" if v is not None else "--"
                lines.append(
                    f"| {t['tier_label']} | {t['count']} | {t['avg_score']:.1f} | "
                    f"{fmt_r(t['open_up_rate_pct'])} | {fmt_r(t['high_3pct_rate_pct'])} | "
                    f"{fmt_r(t['close_win_rate_pct'])} | {fmt_r(t['re_seal_rate_pct'])} | "
                    f"{fmt_p(t['avg_open_pct'])} | {fmt_p(t['avg_high_pct'])} | {fmt_p(t['avg_close_pct'])} |"
                )
            lines.append("")

        if not df.empty:
            lines.extend(
                [
                    "## 二、按所属股票板块分组明细",
                    "",
                ]
            )
            for sector_name, grp in df.groupby("sector", sort=False):
                grp_sorted = grp.sort_values("continuation_score", ascending=False)
                lines.append(f"### 【{sector_name}】（封板 {len(grp_sorted)} 只 · 均分 {grp_sorted['continuation_score'].mean():.1f}）")
                lines.append("")
                lines.append("| 代码 | 名称 | 连板身位 | 涨停价 | 首封时间 | 封单(百万) | 换手率 | 续涨评分 & 评级 | 预计次日开盘 | 次日实际开盘/最高/收盘 | 验证结论 |")
                lines.append("| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- | :--- | :---: | :--- |")
                for _, r in grp_sorted.iterrows():
                    if pd.notna(r.get("next_close_pct")):
                        act_str = f"{r['next_open_pct']:+.2f}% / {r['next_high_pct']:+.2f}% / {r['next_close_pct']:+.2f}%"
                    else:
                        act_str = "待次日开盘"
                    lines.append(
                        f"| `{r['symbol']}` | **{r['name']}** | {r['zt_stats_label']} ({r['sector_role']}) | "
                        f"¥{r['saved_price']:.2f} | {r['first_seal_time']} | {r['seal_funds_cny_mn']:.1f} | "
                        f"{r['turnover_rate_pct']:.1f}% | **{r['continuation_score']:.1f}** ({r['tier_cn']}) | "
                        f"{r['expected_next_open_range']} | {act_str} | {r.get('verdict_label', '')} |"
                    )
                lines.append("")

        return "\n".join(lines)

    # ------------------------------------------------------------------
    # List & Query Saved Snapshots
    # ------------------------------------------------------------------
    def list_snapshots(self) -> dict[str, Any]:
        df = self._load_parquet_df()
        if df.empty:
            return {
                "storage_dir": self._rel_or_abs(self.storage_dir),
                "parquet_path": self._rel_or_abs(self.parquet_file),
                "daily_dir": self._rel_or_abs(self.daily_dir),
                "disk_size_kb": self._disk_usage_kb(),
                "total_snapshots": 0,
                "total_saved_rows": 0,
                "snapshots": [],
            }

        snapshots: list[dict[str, Any]] = []
        for snap_id, grp in df.groupby("snapshot_id", sort=False):
            first = grp.iloc[0]
            trade_dt = str(first["trade_date"])
            v_status = str(first.get("verify_status") or "PENDING_NEXT_DAY")
            hp_grp = grp[grp["tier"] == "HIGH_PROB_SURGE"]
            hp_win_rate: float | None = None
            if v_status == "VERIFIED_NEXT_DAY" and not hp_grp.empty and hp_grp["next_close_pct"].notna().any():
                valid_hp = hp_grp.dropna(subset=["next_close_pct"])
                if not valid_hp.empty:
                    # Win defined as T+1 intraday surge >= +2.5% or positive close
                    wins = ((valid_hp["next_high_pct"] >= 2.5) | (valid_hp["next_close_pct"] > 0)).mean() * 100.0
                    hp_win_rate = round(float(wins), 1)

            snapshots.append(
                {
                    "snapshot_id": str(snap_id),
                    "trade_date": trade_dt,
                    "saved_at": str(first["saved_at"]),
                    "market_session_label": str(first.get("market_session_label") or ""),
                    "note": str(first.get("note") or ""),
                    "stock_count": int(len(grp)),
                    "sector_count": int(grp["sector"].nunique()),
                    "high_prob_count": int((grp["tier"] == "HIGH_PROB_SURGE").sum()),
                    "good_premium_count": int((grp["tier"] == "GOOD_PREMIUM").sum()),
                    "verify_status": v_status,
                    "verified_at": str(first["verified_at"]) if pd.notna(first.get("verified_at")) else None,
                    "verify_trade_date": str(first["verify_trade_date"]) if pd.notna(first.get("verify_trade_date")) else None,
                    "high_prob_win_rate_pct": hp_win_rate,
                    "csv_file": self._rel_or_abs(self.daily_dir / f"{trade_dt}_limit_up_snapshot.csv"),
                    "json_file": self._rel_or_abs(self.daily_dir / f"{trade_dt}_limit_up_snapshot.json"),
                    "md_file": self._rel_or_abs(self.daily_dir / f"{trade_dt}_limit_up_review.md"),
                }
            )

        snapshots.sort(key=lambda x: (x["saved_at"], x["snapshot_id"]), reverse=True)
        return {
            "storage_dir": self._rel_or_abs(self.storage_dir),
            "parquet_path": self._rel_or_abs(self.parquet_file),
            "daily_dir": self._rel_or_abs(self.daily_dir),
            "disk_size_kb": self._disk_usage_kb(),
            "total_snapshots": len(snapshots),
            "total_saved_rows": int(len(df)),
            "snapshots": snapshots,
        }

    def get_snapshot_detail(self, snapshot_id: str | None = None) -> dict[str, Any]:
        df = self._load_parquet_df()
        if df.empty:
            return {
                "found": False,
                "snapshot_meta": None,
                "tier_scorecard": [],
                "sector_scorecard": [],
                "rows": [],
            }

        target_id = snapshot_id
        if not target_id or target_id not in set(df["snapshot_id"].astype(str)):
            latest_row = df.sort_values(["saved_at", "snapshot_id"], ascending=False).iloc[0]
            target_id = str(latest_row["snapshot_id"])

        sub = df[df["snapshot_id"] == target_id].copy()
        sub = sub.sort_values(["continuation_score", "seal_to_float_pct"], ascending=[False, False])
        return self._format_snapshot_report(target_id, sub)

    def delete_snapshot(self, snapshot_id: str) -> dict[str, Any]:
        with self._lock:
            df = self._load_parquet_df()
            if df.empty or snapshot_id not in set(df["snapshot_id"].astype(str)):
                return {"deleted": False, "snapshot_id": snapshot_id}
            rem = df[df["snapshot_id"] != snapshot_id].copy()
            if rem.empty:
                if self.parquet_file.exists():
                    self.parquet_file.unlink()
            else:
                self._save_parquet_df(rem)
            batch_json = self.batches_dir / f"{snapshot_id}.json"
            if batch_json.exists():
                try:
                    batch_json.unlink()
                except OSError:
                    pass
        return {"deleted": True, "snapshot_id": snapshot_id, "remaining_snapshots": len(self.list_snapshots()["snapshots"])}

    def export_snapshot_csv(self, snapshot_id: str | None = None) -> tuple[str, str]:
        df = self._load_parquet_df()
        if df.empty:
            return ("limit_up_empty.csv", "")
        target_id = snapshot_id
        if not target_id or target_id not in set(df["snapshot_id"].astype(str)):
            target_id = str(df.sort_values(["saved_at", "snapshot_id"], ascending=False).iloc[0]["snapshot_id"])
        sub = df[df["snapshot_id"] == target_id].sort_values(
            ["sector", "continuation_score"], ascending=[True, False]
        )
        tmp_csv = self.storage_dir / f"._export_{target_id}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp.csv"
        try:
            self._write_readable_csv(sub, tmp_csv)
            content = tmp_csv.read_text(encoding="utf-8-sig")
        finally:
            if tmp_csv.exists():
                try:
                    tmp_csv.unlink()
                except OSError:
                    pass
        return (f"{target_id}_limit_up_verification.csv", content)

    # ------------------------------------------------------------------
    # Next-Day (T+1) & Intraday Verification Engine
    # ------------------------------------------------------------------
    def verify_snapshot(
        self,
        snapshot_id: str | None = None,
        simulated_next_bars: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Compares a saved limit-up snapshot against real T+1 (or latest intraday) market prices."""
        df = self._load_parquet_df()
        if df.empty:
            return {
                "found": False,
                "verified": False,
                "message": "本地暂无已保存的涨停快照，请先点击【💾 保存当前涨停池到本地】。",
                "snapshot_meta": None,
                "tier_scorecard": [],
                "sector_scorecard": [],
                "rows": [],
            }

        target_id = snapshot_id
        if not target_id or target_id not in set(df["snapshot_id"].astype(str)):
            target_id = str(df.sort_values(["saved_at", "snapshot_id"], ascending=False).iloc[0]["snapshot_id"])

        sub = df[df["snapshot_id"] == target_id].copy()
        saved_trade_date = date.fromisoformat(str(sub.iloc[0]["trade_date"]))
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if simulated_next_bars is not None:
            outcome_map = simulated_next_bars
        elif not self.prefer_live:
            outcome_map = self._build_offline_t1_outcomes(sub, saved_trade_date)
        else:
            outcome_map = self._fetch_live_or_historical_t1_outcomes(sub, saved_trade_date)

        for idx in sub.index:
            sym = str(sub.at[idx, "symbol"])
            code = str(sub.at[idx, "code"])
            saved_px = float(sub.at[idx, "saved_price"])
            tier = str(sub.at[idx, "tier"])
            limit_rule = int(sub.at[idx, "limit_pct_rule"])

            info = outcome_map.get(sym) or outcome_map.get(code)
            if not info or saved_px <= 0:
                continue

            mode = info.get("mode", "PENDING_NEXT_DAY")
            v_date = info.get("verify_date")
            base_px = float(info.get("base_close") or saved_px)
            if base_px <= 0:
                base_px = saved_px

            o_px = float(info.get("open") or base_px)
            h_px = float(info.get("high") or o_px)
            l_px = float(info.get("low") or o_px)
            c_px = float(info.get("close") or o_px)

            sub.at[idx, "verified_at"] = now_str
            sub.at[idx, "verify_trade_date"] = v_date

            if mode == "SAME_DAY_LIVE":
                # Still on the same trade_date T: check whether stock is still sealed or broke its seal!
                sub.at[idx, "verify_status"] = "SAME_DAY_TRACKING"
                drift_pct = (c_px / saved_px - 1.0) * 100.0
                ask1_lots = int(info.get("ask1_lots") or 0)
                if ask1_lots == 0 and drift_pct >= -0.15:
                    sub.at[idx, "verdict_label"] = "🔒 当日持续封死 (待明日竞价验证)"
                else:
                    sub.at[idx, "verdict_label"] = f"💥 当日盘中炸板回落 ({drift_pct:+.2f}%)"
                continue

            # True T+1 next trading day verification!
            open_pct = round((o_px / base_px - 1.0) * 100.0, 2)
            high_pct = round((h_px / base_px - 1.0) * 100.0, 2)
            low_pct = round((l_px / base_px - 1.0) * 100.0, 2)
            close_pct = round((c_px / base_px - 1.0) * 100.0, 2)

            limit_thresh = 19.4 if limit_rule == 20 else (29.2 if limit_rule == 30 else (4.8 if limit_rule == 5 else 9.65))
            hit_zt = bool(close_pct >= limit_thresh)

            sub.at[idx, "verify_status"] = "VERIFIED_NEXT_DAY"
            sub.at[idx, "next_open_price"] = round(o_px, 2)
            sub.at[idx, "next_high_price"] = round(h_px, 2)
            sub.at[idx, "next_low_price"] = round(l_px, 2)
            sub.at[idx, "next_close_price"] = round(c_px, 2)
            sub.at[idx, "next_open_pct"] = open_pct
            sub.at[idx, "next_high_pct"] = high_pct
            sub.at[idx, "next_low_pct"] = low_pct
            sub.at[idx, "next_close_pct"] = close_pct
            sub.at[idx, "hit_next_limit_up"] = hit_zt
            sub.at[idx, "verdict_label"] = self._classify_t1_verdict(
                tier=tier,
                open_pct=open_pct,
                high_pct=high_pct,
                close_pct=close_pct,
                hit_zt=hit_zt,
            )

        with self._lock:
            full_df = self._load_parquet_df()
            if not full_df.empty:
                other_df = full_df[full_df["snapshot_id"] != target_id]
                updated_all = pd.concat([other_df, sub], ignore_index=True)
                self._save_parquet_df(updated_all)

            # Refresh canonical CSV and Markdown archive with verification outcomes!
            t_str = saved_trade_date.isoformat()
            self._write_readable_csv(sub, self.daily_dir / f"{t_str}_limit_up_snapshot.csv")
            report_Preview = self._format_snapshot_report(target_id, sub)
            self._update_daily_markdown_after_verify(t_str, target_id, sub, report_Preview["tier_scorecard"])

        sub_sorted = sub.sort_values(["continuation_score", "seal_to_float_pct"], ascending=[False, False])
        return self._format_snapshot_report(target_id, sub_sorted)

    def _update_daily_markdown_after_verify(
        self,
        trade_date_str: str,
        snapshot_id: str,
        sub_df: pd.DataFrame,
        tier_scorecard: list[dict[str, Any]],
    ) -> None:
        md_path = self.daily_dir / f"{trade_date_str}_limit_up_review.md"
        batch_json = self.batches_dir / f"{snapshot_id}.json"
        dash_obj: LimitUpDashboardResponse | None = None
        if batch_json.exists():
            try:
                raw = json.loads(batch_json.read_text(encoding="utf-8"))
                raw.pop("saved_snapshot_meta", None)
                dash_obj = LimitUpDashboardResponse.model_validate(raw)
            except Exception:
                dash_obj = None
        first = sub_df.iloc[0]
        md_text = self._render_markdown_archive(
            dashboard=dash_obj,
            snapshot_id=snapshot_id,
            saved_at=str(first["saved_at"]),
            note=str(first.get("note") or ""),
            df=sub_df,
            tier_scorecard=tier_scorecard,
        )
        md_path.write_text(md_text, encoding="utf-8")

    @staticmethod
    def _classify_t1_verdict(
        tier: str,
        open_pct: float,
        high_pct: float,
        close_pct: float,
        hit_zt: bool,
    ) -> str:
        if hit_zt:
            return "🎯 连板晋级成功"
        if tier in ("HIGH_PROB_SURGE", "GOOD_PREMIUM"):
            if close_pct >= 3.5 or high_pct >= 5.5:
                return "✅ 续涨大肉兑现"
            if high_pct >= 2.0 or close_pct > 0.0:
                return "🟢 正溢价冲高"
            return "❌ 不及预期回落"
        if tier == "TRAP_CAUTION":
            if close_pct < 0.0 or (open_pct < 0.0 and high_pct < 2.0):
                return "🛡️ 排雷命中(低开/收跌)"
            return "⚡ 超预期弱转强"
        # NEUTRAL_WATCH
        if high_pct >= 2.5 or close_pct > 0.5:
            return "🟢 分化冲高给溢价"
        return "⚪ 分化回落兑现"

    def _fetch_live_or_historical_t1_outcomes(
        self, sub_df: pd.DataFrame, saved_trade_date: date
    ) -> dict[str, dict[str, Any]]:
        """Uses fast Tencent LV1 batch quotes first; falls back to QFQ daily K-lines for exact T+1 bars."""
        out: dict[str, dict[str, Any]] = {}
        tc_map: dict[str, str] = {}
        for _, r in sub_df.iterrows():
            code = str(r["code"])
            name = str(r["name"])
            sym = str(r["symbol"])
            _, tc_code, _, _, _ = AShareLimitUpProvider.resolve_board_meta(code, name)
            tc_map[sym] = tc_code

        # Step 1: Fast batch LV1 quote check (<120ms for 60 stocks)
        tc_codes = list(tc_map.values())
        lv1_quotes: dict[str, dict[str, Any]] = {}
        for idx in range(0, len(tc_codes), 55):
            chunk = tc_codes[idx : idx + 55]
            url = f"https://qt.gtimg.cn/q={','.join(chunk)}"
            try:
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"},
                )
                with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                    raw = resp.read().decode("gbk", errors="ignore")
                for line in raw.strip().splitlines():
                    if "~" not in line:
                        continue
                    f = line.split("~")
                    if len(f) < 35:
                        continue
                    c6 = f[2].strip()
                    ts_raw = f[30].strip()
                    q_date: date | None = None
                    if len(ts_raw) >= 8 and ts_raw[:8].isdigit():
                        q_date = date(int(ts_raw[:4]), int(ts_raw[4:6]), int(ts_raw[6:8]))
                    lv1_quotes[c6] = {
                        "quote_date": q_date,
                        "last": float(f[3] or 0.0),
                        "prev_close": float(f[4] or 0.0),
                        "open": float(f[5] or 0.0),
                        "high": float(f[33] or 0.0),
                        "low": float(f[34] or 0.0),
                        "ask1_lots": int(float(f[20] or 0)),
                    }
            except Exception as exc:
                logger.warning(f"LV1 verification quote fetch warning: {exc}")

        need_kline_syms: list[tuple[str, str]] = []
        for _, r in sub_df.iterrows():
            sym = str(r["symbol"])
            code = str(r["code"])
            saved_px = float(r["saved_price"])
            q = lv1_quotes.get(code)
            if not q or q["quote_date"] is None:
                need_kline_syms.append((sym, tc_map[sym]))
                continue

            q_date: date = q["quote_date"]
            if q_date <= saved_trade_date:
                # Same day intraday/post-close check!
                out[sym] = {
                    "mode": "SAME_DAY_LIVE",
                    "verify_date": q_date.isoformat(),
                    "base_close": saved_px,
                    "open": q["open"] or q["last"],
                    "high": q["high"] or q["last"],
                    "low": q["low"] or q["last"],
                    "close": q["last"],
                    "ask1_lots": q["ask1_lots"],
                }
            elif (q_date - saved_trade_date).days <= 4 and abs(q["prev_close"] - saved_px) <= max(0.05, saved_px * 0.015):
                # Direct T+1 live/closing session! prev_close matches Day-T limit-up close!
                out[sym] = {
                    "mode": "NEXT_DAY_EXACT",
                    "verify_date": q_date.isoformat(),
                    "base_close": q["prev_close"] or saved_px,
                    "open": q["open"] or q["last"],
                    "high": q["high"] or q["last"],
                    "low": q["low"] or q["last"],
                    "close": q["last"],
                }
            else:
                # More than 1 trading day has elapsed (e.g. verifying T+2 or later): pull daily K-line for exact T+1 bar
                need_kline_syms.append((sym, tc_map[sym]))

        if need_kline_syms:
            def _fetch_one_t1_bar(item: tuple[str, str]) -> tuple[str, dict[str, Any] | None]:
                sym_i, tc_i = item
                url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={tc_i},day,,,25,qfq"
                try:
                    req = urllib.request.Request(
                        url,
                        headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"},
                    )
                    with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                        payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
                    d_node = (payload.get("data") or {}).get(tc_i) or {}
                    bars = d_node.get("qfqday") or d_node.get("day") or []
                    parsed_bars: list[tuple[date, float, float, float, float]] = []
                    for b in bars:
                        if len(b) < 5:
                            continue
                        b_dt = date.fromisoformat(str(b[0])[:10])
                        parsed_bars.append((b_dt, float(b[1]), float(b[2]), float(b[3]), float(b[4])))
                    parsed_bars.sort(key=lambda x: x[0])
                    base_c: float | None = None
                    for b_dt, b_o, b_c, b_h, b_l in parsed_bars:
                        if b_dt == saved_trade_date:
                            base_c = b_c
                        elif b_dt > saved_trade_date:
                            return (
                                sym_i,
                                {
                                    "mode": "NEXT_DAY_EXACT",
                                    "verify_date": b_dt.isoformat(),
                                    "base_close": base_c,
                                    "open": b_o,
                                    "high": b_h,
                                    "low": b_l,
                                    "close": b_c,
                                },
                            )
                except Exception:
                    pass
                return (sym_i, None)

            with ThreadPoolExecutor(max_workers=min(8, len(need_kline_syms))) as pool:
                for sym_i, bar_info in pool.map(_fetch_one_t1_bar, need_kline_syms):
                    if bar_info is not None:
                        out[sym_i] = bar_info

        return out

    @staticmethod
    def _build_offline_t1_outcomes(
        sub_df: pd.DataFrame, saved_trade_date: date
    ) -> dict[str, dict[str, Any]]:
        """Deterministic offline T+1 outcome generator for --offline mode & unit tests."""
        next_dt = saved_trade_date.fromordinal(saved_trade_date.toordinal() + 1).isoformat()
        out: dict[str, dict[str, Any]] = {}
        for _, r in sub_df.iterrows():
            sym = str(r["symbol"])
            px = float(r["saved_price"])
            score = float(r["continuation_score"])
            if score >= 80.0:
                o_pct, h_pct, l_pct, c_pct = 0.055, 0.10, 0.038, 0.10
            elif score >= 70.0:
                o_pct, h_pct, l_pct, c_pct = 0.032, 0.068, 0.012, 0.046
            elif score >= 55.0:
                o_pct, h_pct, l_pct, c_pct = 0.008, 0.031, -0.022, -0.005
            else:
                o_pct, h_pct, l_pct, c_pct = -0.035, -0.006, -0.068, -0.052
            out[sym] = {
                "mode": "NEXT_DAY_EXACT",
                "verify_date": next_dt,
                "base_close": px,
                "open": round(px * (1.0 + o_pct), 2),
                "high": round(px * (1.0 + h_pct), 2),
                "low": round(px * (1.0 + l_pct), 2),
                "close": round(px * (1.0 + c_pct), 2),
            }
        return out

    # ------------------------------------------------------------------
    # Report & Scorecard Builder
    # ------------------------------------------------------------------
    def _format_snapshot_report(self, snapshot_id: str, sub_df: pd.DataFrame) -> dict[str, Any]:
        first = sub_df.iloc[0]
        trade_dt = str(first["trade_date"])
        v_status = str(first.get("verify_status") or "PENDING_NEXT_DAY")

        # 1) 4-Tier Verification Scorecard
        tier_scorecard: list[dict[str, Any]] = []
        for t_code, t_label in TIER_ORDER:
            g = sub_df[sub_df["tier"] == t_code]
            cnt = int(len(g))
            if cnt == 0:
                tier_scorecard.append(
                    {
                        "tier": t_code,
                        "tier_label": t_label,
                        "count": 0,
                        "verified_count": 0,
                        "avg_score": 0.0,
                        "open_up_rate_pct": None,
                        "high_3pct_rate_pct": None,
                        "close_win_rate_pct": None,
                        "re_seal_count": 0,
                        "re_seal_rate_pct": None,
                        "avg_open_pct": None,
                        "avg_high_pct": None,
                        "avg_close_pct": None,
                    }
                )
                continue

            vg = g.dropna(subset=["next_close_pct"])
            v_cnt = int(len(vg))
            re_seal_cnt = int((vg["hit_next_limit_up"] == True).sum()) if v_cnt else 0  # noqa: E712
            tier_scorecard.append(
                {
                    "tier": t_code,
                    "tier_label": t_label,
                    "count": cnt,
                    "verified_count": v_cnt,
                    "avg_score": round(float(g["continuation_score"].mean()), 1),
                    "open_up_rate_pct": round(float((vg["next_open_pct"] > 0).mean() * 100.0), 1) if v_cnt else None,
                    "high_3pct_rate_pct": round(float((vg["next_high_pct"] >= 3.0).mean() * 100.0), 1) if v_cnt else None,
                    "close_win_rate_pct": round(float((vg["next_close_pct"] > 0).mean() * 100.0), 1) if v_cnt else None,
                    "re_seal_count": re_seal_cnt,
                    "re_seal_rate_pct": round(float(re_seal_cnt / v_cnt * 100.0), 1) if v_cnt else None,
                    "avg_open_pct": round(float(vg["next_open_pct"].mean()), 2) if v_cnt else None,
                    "avg_high_pct": round(float(vg["next_high_pct"].mean()), 2) if v_cnt else None,
                    "avg_close_pct": round(float(vg["next_close_pct"].mean()), 2) if v_cnt else None,
                }
            )

        # 2) Sector-Level Verification Summary
        sector_scorecard: list[dict[str, Any]] = []
        for sec_name, sg in sub_df.groupby("sector", sort=False):
            vg = sg.dropna(subset=["next_close_pct"])
            v_cnt = int(len(vg))
            sector_scorecard.append(
                {
                    "sector": str(sec_name),
                    "macro_theme": str(sg.iloc[0]["macro_theme"]),
                    "stock_count": int(len(sg)),
                    "avg_score": round(float(sg["continuation_score"].mean()), 1),
                    "avg_open_pct": round(float(vg["next_open_pct"].mean()), 2) if v_cnt else None,
                    "avg_high_pct": round(float(vg["next_high_pct"].mean()), 2) if v_cnt else None,
                    "avg_close_pct": round(float(vg["next_close_pct"].mean()), 2) if v_cnt else None,
                    "re_seal_count": int((vg["hit_next_limit_up"] == True).sum()) if v_cnt else 0,  # noqa: E712
                }
            )
        sector_scorecard.sort(key=lambda x: (x["stock_count"], x["avg_score"]), reverse=True)

        # 3) Clean JSON-serializable rows
        clean_rows: list[dict[str, Any]] = []
        for _, r in sub_df.iterrows():
            item: dict[str, Any] = {}
            for k, v in r.items():
                if isinstance(v, (float, np.floating)) and np.isnan(v):
                    item[k] = None
                elif isinstance(v, np.generic):
                    item[k] = v.item()
                else:
                    item[k] = v
            clean_rows.append(item)

        return {
            "found": True,
            "verified": v_status == "VERIFIED_NEXT_DAY",
            "snapshot_meta": {
                "snapshot_id": snapshot_id,
                "trade_date": trade_dt,
                "saved_at": str(first["saved_at"]),
                "market_session_label": str(first.get("market_session_label") or ""),
                "note": str(first.get("note") or ""),
                "stock_count": int(len(sub_df)),
                "sector_count": int(sub_df["sector"].nunique()),
                "high_prob_count": int((sub_df["tier"] == "HIGH_PROB_SURGE").sum()),
                "good_premium_count": int((sub_df["tier"] == "GOOD_PREMIUM").sum()),
                "verify_status": v_status,
                "verified_at": str(first["verified_at"]) if pd.notna(first.get("verified_at")) else None,
                "verify_trade_date": str(first["verify_trade_date"]) if pd.notna(first.get("verify_trade_date")) else None,
                "files": {
                    "parquet_path": self._rel_or_abs(self.parquet_file),
                    "csv_path": self._rel_or_abs(self.daily_dir / f"{trade_dt}_limit_up_snapshot.csv"),
                    "json_path": self._rel_or_abs(self.daily_dir / f"{trade_dt}_limit_up_snapshot.json"),
                    "markdown_path": self._rel_or_abs(self.daily_dir / f"{trade_dt}_limit_up_review.md"),
                },
            },
            "tier_scorecard": tier_scorecard,
            "sector_scorecard": sector_scorecard,
            "rows": clean_rows,
        }
