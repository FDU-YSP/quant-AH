from __future__ import annotations

from datetime import date, datetime
import os
from pathlib import Path
import re
import sqlite3
import uuid
import pandas as pd
from pydantic import BaseModel, Field

from quant_ah.core.config import DATA_DIR, REPORTS_DIR


DATE_PREFIX_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")

ALL_CLEANUP_CATEGORIES = [
    "reports",
    "limit_up_files",
    "analytics_parquet",
    "sqlite_state",
    "market_parquet",
]


class CleanupFileItem(BaseModel):
    category: str
    rel_path: str
    item_date: str
    size_bytes: int


class CleanupTableItem(BaseModel):
    category: str
    target: str
    total_rows: int
    matched_rows: int
    remaining_rows: int


class StorageCategoryStat(BaseModel):
    category: str
    label: str
    description: str
    file_count: int
    total_bytes: int
    row_count: int | None = None
    min_date: str | None = None
    max_date: str | None = None
    default_selected: bool = True


class StorageOverviewResponse(BaseModel):
    data_dir: str
    reports_dir: str
    total_bytes: int
    total_files: int
    categories: list[StorageCategoryStat] = Field(default_factory=list)
    protected_files: list[str] = Field(default_factory=list)


class CleanupResultResponse(BaseModel):
    dry_run: bool
    cutoff_date: str
    categories: list[str]
    matched_file_count: int
    deleted_file_count: int
    matched_row_count: int
    deleted_row_count: int
    freed_bytes: int
    files: list[CleanupFileItem] = Field(default_factory=list)
    tables: list[CleanupTableItem] = Field(default_factory=list)


class LocalDataCleaner:
    """Safe date-based preview & cleanup manager for local reports, snapshots, Parquet stores, and SQLite history."""

    def __init__(
        self,
        data_dir: Path | None = None,
        reports_dir: Path | None = None,
    ) -> None:
        self.data_dir = data_dir or DATA_DIR
        self.reports_dir = reports_dir or REPORTS_DIR

    @staticmethod
    def _extract_file_date(path: Path) -> date:
        m = DATE_PREFIX_RE.search(path.name)
        if m:
            try:
                return date.fromisoformat(m.group(1))
            except ValueError:
                pass
        return datetime.fromtimestamp(path.stat().st_mtime).date()

    def _rel_label(self, path: Path) -> str:
        for base, prefix in ((self.reports_dir, "reports/daily"), (self.data_dir, "data")):
            try:
                return f"{prefix}/{path.relative_to(base).as_posix()}"
            except ValueError:
                continue
        return path.name

    def _report_files(self) -> list[Path]:
        if not self.reports_dir.exists():
            return []
        return sorted(p for p in self.reports_dir.iterdir() if p.is_file() and not p.name.startswith("."))

    def _limit_up_dated_files(self) -> list[Path]:
        out: list[Path] = []
        lu_dir = self.data_dir / "limit_up"
        for sub in ("batches", "daily", "reviews"):
            d = lu_dir / sub
            if d.exists():
                out.extend(p for p in d.iterdir() if p.is_file() and not p.name.startswith("."))
        return sorted(out)

    def _analytics_parquet_files(self) -> list[tuple[Path, str]]:
        ana = self.data_dir / "analytics"
        specs = [
            (ana / "decision_snapshots.parquet", "trade_date"),
            (ana / "sector_snapshots.parquet", "trade_date"),
            (ana / "adr_parity_snapshots.parquet", "trade_date"),
        ]
        return [(p, col) for p, col in specs if p.exists()]

    def _market_parquet_files(self) -> list[tuple[Path, str]]:
        pq = self.data_dir / "parquet"
        specs = [
            (pq / "daily_bars.parquet", "timestamp"),
            (pq / "us_daily_bars.parquet", "timestamp"),
        ]
        return [(p, col) for p, col in specs if p.exists()]

    def _limit_up_parquet_file(self) -> Path | None:
        p = self.data_dir / "limit_up" / "limit_up_snapshots.parquet"
        return p if p.exists() else None

    def _sqlite_db_path(self) -> Path | None:
        p = self.data_dir / "state.db"
        return p if p.exists() else None

    @staticmethod
    def _parse_date_series(series: pd.Series) -> pd.Series:
        return pd.to_datetime(series, errors="coerce").dt.date

    @staticmethod
    def _atomic_write_parquet(df: pd.DataFrame, target: Path) -> None:
        tmp = target.with_name(f".{target.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp.parquet")
        try:
            df.to_parquet(tmp, index=False)
            tmp.replace(target)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise

    def get_storage_overview(self) -> StorageOverviewResponse:
        categories: list[StorageCategoryStat] = []

        # 1. Reports
        rep_files = self._report_files()
        rep_dates = [self._extract_file_date(p) for p in rep_files]
        categories.append(
            StorageCategoryStat(
                category="reports",
                label="每日复盘报告 (reports/daily)",
                description="盘后自动生成的 Markdown 复盘报告文件",
                file_count=len(rep_files),
                total_bytes=sum(p.stat().st_size for p in rep_files),
                min_date=min(rep_dates).isoformat() if rep_dates else None,
                max_date=max(rep_dates).isoformat() if rep_dates else None,
                default_selected=True,
            )
        )

        # 2. Limit-up snapshots & review artifacts
        lu_files = self._limit_up_dated_files()
        lu_pq = self._limit_up_parquet_file()
        lu_dates = [self._extract_file_date(p) for p in lu_files]
        lu_rows = 0
        lu_bytes = sum(p.stat().st_size for p in lu_files)
        if lu_pq is not None:
            lu_bytes += lu_pq.stat().st_size
            try:
                df_lu = pd.read_parquet(lu_pq)
                lu_rows = len(df_lu)
                if not df_lu.empty and "trade_date" in df_lu.columns:
                    ds = self._parse_date_series(df_lu["trade_date"]).dropna()
                    if not ds.empty:
                        lu_dates.extend([ds.min(), ds.max()])
            except Exception:
                pass
        categories.append(
            StorageCategoryStat(
                category="limit_up_files",
                label="涨停池快照与复盘文件 (data/limit_up)",
                description="历史涨停封板批次 JSON、CSV/MD 复盘及涨停 Parquet 记录（保留自适应策略配置）",
                file_count=len(lu_files) + (1 if lu_pq else 0),
                total_bytes=lu_bytes,
                row_count=lu_rows,
                min_date=min(lu_dates).isoformat() if lu_dates else None,
                max_date=max(lu_dates).isoformat() if lu_dates else None,
                default_selected=True,
            )
        )

        # 3. Analytics Parquet
        ana_specs = self._analytics_parquet_files()
        ana_bytes = sum(p.stat().st_size for p, _ in ana_specs)
        ana_rows = 0
        ana_dates: list[date] = []
        for p, col in ana_specs:
            try:
                df = pd.read_parquet(p, columns=[col])
                ana_rows += len(df)
                ds = self._parse_date_series(df[col]).dropna()
                if not ds.empty:
                    ana_dates.extend([ds.min(), ds.max()])
            except Exception:
                pass
        categories.append(
            StorageCategoryStat(
                category="analytics_parquet",
                label="决策数仓历史快照 (data/analytics)",
                description="按 trade_date 裁剪历史决策、板块与 ADR 比价 Parquet 记录",
                file_count=len(ana_specs),
                total_bytes=ana_bytes,
                row_count=ana_rows,
                min_date=min(ana_dates).isoformat() if ana_dates else None,
                max_date=max(ana_dates).isoformat() if ana_dates else None,
                default_selected=True,
            )
        )

        # 4. SQLite state history
        db_path = self._sqlite_db_path()
        db_bytes = db_path.stat().st_size if db_path else 0
        db_rows = 0
        db_dates: list[date] = []
        if db_path is not None:
            try:
                con = sqlite3.connect(db_path)
                try:
                    for tbl, col in (
                        ("signals", "trade_date"),
                        ("signal_audits", "trade_date"),
                        ("daily_reviews", "trade_date"),
                        ("watchlist", "trade_date"),
                    ):
                        row = con.execute(f"SELECT COUNT(*), MIN({col}), MAX({col}) FROM {tbl}").fetchone()
                        if row:
                            db_rows += int(row[0] or 0)
                            for d_str in (row[1], row[2]):
                                if d_str:
                                    try:
                                        db_dates.append(date.fromisoformat(str(d_str)[:10]))
                                    except ValueError:
                                        pass
                finally:
                    con.close()
            except Exception:
                pass
        categories.append(
            StorageCategoryStat(
                category="sqlite_state",
                label="SQLite 历史信号与复盘记录 (data/state.db)",
                description="按日期清理历史信号、复盘审计与观察池（保留当前持仓表）",
                file_count=1 if db_path else 0,
                total_bytes=db_bytes,
                row_count=db_rows,
                min_date=min(db_dates).isoformat() if db_dates else None,
                max_date=max(db_dates).isoformat() if db_dates else None,
                default_selected=True,
            )
        )

        # 5. Market K-line Parquet cache
        mk_specs = self._market_parquet_files()
        mk_bytes = sum(p.stat().st_size for p, _ in mk_specs)
        mk_rows = 0
        mk_dates: list[date] = []
        for p, col in mk_specs:
            try:
                df = pd.read_parquet(p, columns=[col])
                mk_rows += len(df)
                ds = self._parse_date_series(df[col]).dropna()
                if not ds.empty:
                    mk_dates.extend([ds.min(), ds.max()])
            except Exception:
                pass
        categories.append(
            StorageCategoryStat(
                category="market_parquet",
                label="日线行情缓存 (data/parquet)",
                description="按 timestamp 裁剪 A/H 与美股历史 K 线缓存（建议保留近90天）",
                file_count=len(mk_specs),
                total_bytes=mk_bytes,
                row_count=mk_rows,
                min_date=min(mk_dates).isoformat() if mk_dates else None,
                max_date=max(mk_dates).isoformat() if mk_dates else None,
                default_selected=False,
            )
        )

        protected = []
        for p_rel in (
            "us_short_universe.json",
            "hk1347_position.json",
            "a_hype_watchlist.json",
            "limit_up/adaptive_strategy_state.json",
        ):
            if (self.data_dir / p_rel).exists():
                protected.append(f"data/{p_rel}")

        return StorageOverviewResponse(
            data_dir=str(self.data_dir),
            reports_dir=str(self.reports_dir),
            total_bytes=sum(c.total_bytes for c in categories),
            total_files=sum(c.file_count for c in categories),
            categories=categories,
            protected_files=protected,
        )

    def run_cleanup(
        self,
        cutoff_date: date,
        categories: list[str] | None = None,
        dry_run: bool = True,
    ) -> CleanupResultResponse:
        selected = [c for c in (categories or ALL_CLEANUP_CATEGORIES) if c in ALL_CLEANUP_CATEGORIES]
        matched_files: list[CleanupFileItem] = []
        table_items: list[CleanupTableItem] = []
        deleted_file_count = 0
        deleted_row_count = 0
        freed_bytes = 0

        # 1. Reports
        if "reports" in selected:
            for p in self._report_files():
                fdate = self._extract_file_date(p)
                if fdate <= cutoff_date:
                    sz = p.stat().st_size
                    matched_files.append(
                        CleanupFileItem(
                            category="reports",
                            rel_path=self._rel_label(p),
                            item_date=fdate.isoformat(),
                            size_bytes=sz,
                        )
                    )
                    if not dry_run:
                        p.unlink(missing_ok=True)
                        deleted_file_count += 1
                        freed_bytes += sz

        # 2. Limit-up dated files + limit_up_snapshots.parquet
        if "limit_up_files" in selected:
            for p in self._limit_up_dated_files():
                fdate = self._extract_file_date(p)
                if fdate <= cutoff_date:
                    sz = p.stat().st_size
                    matched_files.append(
                        CleanupFileItem(
                            category="limit_up_files",
                            rel_path=self._rel_label(p),
                            item_date=fdate.isoformat(),
                            size_bytes=sz,
                        )
                    )
                    if not dry_run:
                        p.unlink(missing_ok=True)
                        deleted_file_count += 1
                        freed_bytes += sz

            lu_pq = self._limit_up_parquet_file()
            if lu_pq is not None:
                res_tbl, delta_b = self._prune_parquet(lu_pq, "trade_date", cutoff_date, "limit_up_files", dry_run)
                if res_tbl is not None:
                    table_items.append(res_tbl)
                    if not dry_run:
                        deleted_row_count += res_tbl.matched_rows
                        freed_bytes += max(0, delta_b)

        # 3. Analytics Parquet
        if "analytics_parquet" in selected:
            for p, col in self._analytics_parquet_files():
                res_tbl, delta_b = self._prune_parquet(p, col, cutoff_date, "analytics_parquet", dry_run)
                if res_tbl is not None:
                    table_items.append(res_tbl)
                    if not dry_run:
                        deleted_row_count += res_tbl.matched_rows
                        freed_bytes += max(0, delta_b)

        # 4. Market Parquet
        if "market_parquet" in selected:
            for p, col in self._market_parquet_files():
                res_tbl, delta_b = self._prune_parquet(p, col, cutoff_date, "market_parquet", dry_run)
                if res_tbl is not None:
                    table_items.append(res_tbl)
                    if not dry_run:
                        deleted_row_count += res_tbl.matched_rows
                        freed_bytes += max(0, delta_b)

        # 5. SQLite state history
        if "sqlite_state" in selected:
            db_path = self._sqlite_db_path()
            if db_path is not None:
                before_sz = db_path.stat().st_size
                cutoff_str = cutoff_date.isoformat()
                con = sqlite3.connect(db_path)
                any_db_deleted = False
                try:
                    table_specs = [
                        ("signals", "trade_date <= ?"),
                        ("signal_audits", "trade_date <= ?"),
                        ("daily_reviews", "trade_date <= ?"),
                        ("watchlist", "trade_date <= ?"),
                        ("news_fingerprints", "substr(published_at, 1, 10) <= ?"),
                    ]
                    for tbl, where_sql in table_specs:
                        try:
                            total = int(con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
                            matched = int(
                                con.execute(f"SELECT COUNT(*) FROM {tbl} WHERE {where_sql}", (cutoff_str,)).fetchone()[0]
                            )
                        except sqlite3.OperationalError:
                            continue
                        table_items.append(
                            CleanupTableItem(
                                category="sqlite_state",
                                target=f"state.db::{tbl}",
                                total_rows=total,
                                matched_rows=matched,
                                remaining_rows=total - matched,
                            )
                        )
                        if not dry_run and matched > 0:
                            con.execute(f"DELETE FROM {tbl} WHERE {where_sql}", (cutoff_str,))
                            deleted_row_count += matched
                            any_db_deleted = True
                    if not dry_run and any_db_deleted:
                        con.commit()
                        con.execute("VACUUM")
                finally:
                    con.close()
                if not dry_run and any_db_deleted and db_path.exists():
                    freed_bytes += max(0, before_sz - db_path.stat().st_size)

        return CleanupResultResponse(
            dry_run=dry_run,
            cutoff_date=cutoff_date.isoformat(),
            categories=selected,
            matched_file_count=len(matched_files),
            deleted_file_count=deleted_file_count,
            matched_row_count=sum(t.matched_rows for t in table_items),
            deleted_row_count=deleted_row_count,
            freed_bytes=freed_bytes if not dry_run else sum(f.size_bytes for f in matched_files),
            files=matched_files,
            tables=table_items,
        )

    def _prune_parquet(
        self,
        path: Path,
        date_col: str,
        cutoff_date: date,
        category: str,
        dry_run: bool,
    ) -> tuple[CleanupTableItem | None, int]:
        try:
            df = pd.read_parquet(path)
        except Exception:
            return None, 0
        if date_col not in df.columns:
            return None, 0
        total = len(df)
        parsed = self._parse_date_series(df[date_col])
        mask_drop = parsed.notna() & (parsed <= cutoff_date)
        matched = int(mask_drop.sum())
        item = CleanupTableItem(
            category=category,
            target=self._rel_label(path),
            total_rows=total,
            matched_rows=matched,
            remaining_rows=total - matched,
        )
        delta_bytes = 0
        if not dry_run and matched > 0:
            before_sz = path.stat().st_size
            kept = df.loc[~mask_drop].reset_index(drop=True)
            self._atomic_write_parquet(kept, path)
            delta_bytes = max(0, before_sz - path.stat().st_size)
        return item, delta_bytes
