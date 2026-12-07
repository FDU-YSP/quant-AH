from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime
from pathlib import Path
import threading
import uuid
import duckdb
import pandas as pd

from quant_ah.core.config import DATA_DIR
from quant_ah.core.models import (
    DailyReviewReport,
    MarketType,
    PositionState,
    ShadowPosition,
    SignalAction,
    SignalAuditRecord,
    TradeSignal,
    WatchlistCandidate,
)


class MarketParquetStore:
    """Columnar time-series storage backed by DuckDB + Parquet."""

    def __init__(self, parquet_dir: Path | None = None) -> None:
        self.parquet_dir = parquet_dir or (DATA_DIR / "parquet")
        self.parquet_dir.mkdir(parents=True, exist_ok=True)
        self.bars_file = self.parquet_dir / "daily_bars.parquet"
        self.us_bars_file = self.parquet_dir / "us_daily_bars.parquet"
        self._lock = threading.RLock()

    def _atomic_save_bars(self, df: pd.DataFrame, target_file: Path) -> None:
        if df.empty:
            return
        df_out = df.copy()
        df_out["timestamp"] = pd.to_datetime(df_out["timestamp"])
        with self._lock:
            existing: pd.DataFrame | None = None
            if target_file.exists():
                try:
                    existing = pd.read_parquet(target_file)
                except Exception:
                    target_file.unlink(missing_ok=True)
            if existing is not None and not existing.empty:
                combined = pd.concat([existing, df_out], ignore_index=True)
                combined = combined.drop_duplicates(subset=["symbol", "timestamp"], keep="last")
                combined = combined.sort_values(["symbol", "timestamp"]).reset_index(drop=True)
            else:
                combined = df_out.sort_values(["symbol", "timestamp"]).reset_index(drop=True)
            tmp_file = target_file.with_name(f".{target_file.stem}.{uuid.uuid4().hex[:8]}.tmp.parquet")
            try:
                combined.to_parquet(tmp_file, index=False)
                tmp_file.replace(target_file)
            except Exception:
                tmp_file.unlink(missing_ok=True)
                raise

    def _load_bars_from_file(
        self, target_file: Path, symbol: str | None = None, end_date: date | None = None
    ) -> pd.DataFrame:
        with self._lock:
            if not target_file.exists():
                return pd.DataFrame()
            con = duckdb.connect(":memory:")
            try:
                clauses = []
                params: list[object] = [target_file.as_posix()]
                if symbol:
                    clauses.append("symbol = ?")
                    params.append(symbol)
                if end_date:
                    clauses.append("CAST(timestamp AS DATE) <= ?")
                    params.append(end_date.isoformat())
                where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
                query = f"SELECT * FROM read_parquet(?) {where_sql} ORDER BY symbol, timestamp"
                return con.execute(query, params).df()
            except Exception:
                target_file.unlink(missing_ok=True)
                return pd.DataFrame()
            finally:
                con.close()

    def save_bars(self, df: pd.DataFrame) -> None:
        self._atomic_save_bars(df, self.bars_file)

    def load_bars(self, symbol: str | None = None, end_date: date | None = None) -> pd.DataFrame:
        return self._load_bars_from_file(self.bars_file, symbol=symbol, end_date=end_date)

    def save_us_bars(self, df: pd.DataFrame) -> None:
        self._atomic_save_bars(df, self.us_bars_file)

    def load_us_bars(self, symbol: str | None = None, end_date: date | None = None) -> pd.DataFrame:
        return self._load_bars_from_file(self.us_bars_file, symbol=symbol, end_date=end_date)


class StateStore:
    """SQLite transactional store for signals, cooldowns, shadow portfolio, audits, and reviews."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or (DATA_DIR / "state.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS signals (
                    signal_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    trade_date TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    name TEXT NOT NULL,
                    paired_symbol TEXT,
                    market TEXT NOT NULL,
                    action TEXT NOT NULL,
                    source_strategy TEXT NOT NULL,
                    composite_score REAL NOT NULL,
                    trigger_price REAL NOT NULL,
                    stop_loss_price REAL NOT NULL,
                    target_price REAL NOT NULL,
                    fillable INTEGER NOT NULL DEFAULT 1,
                    payload_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS shadow_positions (
                    symbol TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    market TEXT NOT NULL,
                    entry_signal_id TEXT NOT NULL,
                    entry_date TEXT NOT NULL,
                    entry_price REAL NOT NULL,
                    current_price REAL NOT NULL,
                    highest_price REAL NOT NULL,
                    stop_loss_price REAL NOT NULL,
                    target_price REAL NOT NULL,
                    state TEXT NOT NULL,
                    unrealized_pnl_pct REAL NOT NULL DEFAULT 0.0,
                    near_stop_warning INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS signal_audits (
                    signal_id TEXT PRIMARY KEY,
                    trade_date TEXT NOT NULL,
                    signal_time TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    name TEXT NOT NULL,
                    market TEXT NOT NULL,
                    action TEXT NOT NULL,
                    source_strategy TEXT NOT NULL,
                    signal_price REAL NOT NULL,
                    close_price REAL NOT NULL,
                    intraday_net_return_pct REAL NOT NULL,
                    mfe_pct REAL NOT NULL,
                    mae_pct REAL NOT NULL,
                    saved_loss_pct REAL NOT NULL,
                    fillable INTEGER NOT NULL,
                    verdict TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS daily_reviews (
                    trade_date TEXT PRIMARY KEY,
                    executed_at TEXT NOT NULL,
                    next_regime_multiplier REAL NOT NULL,
                    next_regime_label TEXT NOT NULL,
                    rolling_20d_win_rate REAL NOT NULL,
                    markdown_text TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS watchlist (
                    trade_date TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    PRIMARY KEY (trade_date, symbol)
                );

                CREATE TABLE IF NOT EXISTS news_fingerprints (
                    event_id TEXT PRIMARY KEY,
                    published_at TEXT NOT NULL,
                    source TEXT NOT NULL,
                    title TEXT NOT NULL,
                    symbols_json TEXT NOT NULL,
                    is_veto_risk INTEGER NOT NULL DEFAULT 0
                );
                """
            )

    def save_signal(self, sig: TradeSignal) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO signals (
                    signal_id, created_at, trade_date, symbol, name, paired_symbol,
                    market, action, source_strategy, composite_score,
                    trigger_price, stop_loss_price, target_price, fillable, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sig.signal_id,
                    sig.created_at.isoformat(),
                    sig.created_at.date().isoformat(),
                    sig.symbol,
                    sig.name,
                    sig.paired_symbol,
                    sig.market.value,
                    sig.action.value,
                    sig.source_strategy,
                    sig.composite_score,
                    sig.trigger_price,
                    sig.stop_loss_price,
                    sig.target_price,
                    1 if sig.fillable else 0,
                    sig.model_dump_json(),
                ),
            )

    def get_recent_signal_time(self, symbol: str, action_group: str) -> datetime | None:
        actions = (
            ("STRONG_BUY", "BUY")
            if action_group == "BUY"
            else ("SELL", "STOP_LOSS", "RISK_EXIT")
        )
        placeholders = ",".join("?" for _ in actions)
        with self._connect() as conn:
            row = conn.execute(
                f"""
                SELECT created_at FROM signals
                WHERE symbol = ? AND action IN ({placeholders})
                ORDER BY created_at DESC LIMIT 1
                """,
                (symbol, *actions),
            ).fetchone()
            return datetime.fromisoformat(row["created_at"]) if row else None

    def get_signals_by_date(self, d: date) -> list[TradeSignal]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM signals WHERE trade_date = ? ORDER BY created_at ASC",
                (d.isoformat(),),
            ).fetchall()
        return [TradeSignal.model_validate_json(r["payload_json"]) for r in rows]

    def get_recent_signals(self, limit: int = 100) -> list[TradeSignal]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM signals ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [TradeSignal.model_validate_json(r["payload_json"]) for r in rows]

    def upsert_shadow_position(self, pos: ShadowPosition) -> None:
        with self._connect() as conn:
            if pos.state == PositionState.CLOSED:
                conn.execute("DELETE FROM shadow_positions WHERE symbol = ?", (pos.symbol,))
                return
            conn.execute(
                """
                INSERT OR REPLACE INTO shadow_positions (
                    symbol, name, market, entry_signal_id, entry_date,
                    entry_price, current_price, highest_price, stop_loss_price,
                    target_price, state, unrealized_pnl_pct, near_stop_warning
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pos.symbol,
                    pos.name,
                    pos.market.value,
                    pos.entry_signal_id,
                    pos.entry_date.isoformat(),
                    pos.entry_price,
                    pos.current_price,
                    pos.highest_price,
                    pos.stop_loss_price,
                    pos.target_price,
                    pos.state.value,
                    pos.unrealized_pnl_pct,
                    1 if pos.near_stop_warning else 0,
                ),
            )

    def get_open_shadow_positions(self) -> list[ShadowPosition]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM shadow_positions ORDER BY entry_date ASC").fetchall()
        return [
            ShadowPosition(
                symbol=r["symbol"],
                name=r["name"],
                market=MarketType(r["market"]),
                entry_signal_id=r["entry_signal_id"],
                entry_date=date.fromisoformat(r["entry_date"]),
                entry_price=r["entry_price"],
                current_price=r["current_price"],
                highest_price=r["highest_price"],
                stop_loss_price=r["stop_loss_price"],
                target_price=r["target_price"],
                state=PositionState(r["state"]),
                unrealized_pnl_pct=r["unrealized_pnl_pct"],
                near_stop_warning=bool(r["near_stop_warning"]),
            )
            for r in rows
        ]

    def save_audits(self, audits: list[SignalAuditRecord]) -> None:
        if not audits:
            return
        with self._connect() as conn:
            for a in audits:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO signal_audits (
                        signal_id, trade_date, signal_time, symbol, name, market,
                        action, source_strategy, signal_price, close_price,
                        intraday_net_return_pct, mfe_pct, mae_pct, saved_loss_pct,
                        fillable, verdict
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        a.signal_id,
                        a.trade_date.isoformat(),
                        a.signal_time,
                        a.symbol,
                        a.name,
                        a.market.value,
                        a.action.value,
                        a.source_strategy,
                        a.signal_price,
                        a.close_price,
                        a.intraday_net_return_pct,
                        a.mfe_pct,
                        a.mae_pct,
                        a.saved_loss_pct,
                        1 if a.fillable else 0,
                        a.verdict,
                    ),
                )

    def get_recent_audits(self, limit: int = 60) -> list[SignalAuditRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM signal_audits ORDER BY trade_date DESC, signal_time DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            SignalAuditRecord(
                signal_id=r["signal_id"],
                trade_date=date.fromisoformat(r["trade_date"]),
                signal_time=r["signal_time"],
                symbol=r["symbol"],
                name=r["name"],
                market=MarketType(r["market"]),
                action=SignalAction(r["action"]),
                source_strategy=r["source_strategy"],
                signal_price=r["signal_price"],
                close_price=r["close_price"],
                intraday_net_return_pct=r["intraday_net_return_pct"],
                mfe_pct=r["mfe_pct"],
                mae_pct=r["mae_pct"],
                saved_loss_pct=r["saved_loss_pct"],
                fillable=bool(r["fillable"]),
                verdict=r["verdict"],
            )
            for r in rows
        ]

    def save_daily_review(self, report: DailyReviewReport) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO daily_reviews (
                    trade_date, executed_at, next_regime_multiplier, next_regime_label,
                    rolling_20d_win_rate, markdown_text, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report.trade_date.isoformat(),
                    report.executed_at.isoformat(),
                    report.next_regime_multiplier,
                    report.next_regime_label,
                    report.rolling_20d_win_rate,
                    report.markdown_text,
                    report.model_dump_json(),
                ),
            )
            conn.execute("DELETE FROM watchlist WHERE trade_date = ?", (report.trade_date.isoformat(),))
            for w in report.tomorrow_watchlist:
                conn.execute(
                    "INSERT INTO watchlist (trade_date, symbol, payload_json) VALUES (?, ?, ?)",
                    (report.trade_date.isoformat(), w.symbol, w.model_dump_json()),
                )

    def get_latest_review(self) -> DailyReviewReport | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM daily_reviews ORDER BY trade_date DESC LIMIT 1"
            ).fetchone()
        return DailyReviewReport.model_validate_json(row["payload_json"]) if row else None

    def get_latest_regime_multiplier(self) -> tuple[float, str]:
        rev = self.get_latest_review()
        if rev:
            return rev.next_regime_multiplier, rev.next_regime_label
        return 1.02, "结构性偏暖 (默认初始态)"

    def get_latest_watchlist(self) -> list[WatchlistCandidate]:
        with self._connect() as conn:
            row = conn.execute("SELECT MAX(trade_date) AS d FROM watchlist").fetchone()
            if not row or not row["d"]:
                return []
            rows = conn.execute(
                "SELECT payload_json FROM watchlist WHERE trade_date = ?",
                (row["d"],),
            ).fetchall()
        return [WatchlistCandidate.model_validate_json(r["payload_json"]) for r in rows]

    def save_news_fingerprints(self, events: list) -> None:
        if not events:
            return
        with self._connect() as conn:
            for ev in events:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO news_fingerprints (
                        event_id, published_at, source, title, symbols_json, is_veto_risk
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ev.event_id,
                        ev.published_at.isoformat(),
                        ev.source,
                        ev.title,
                        json.dumps(ev.symbols, ensure_ascii=False),
                        1 if ev.is_veto_risk else 0,
                    ),
                )

    def count_news_fingerprints(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM news_fingerprints").fetchone()
            return int(row["cnt"]) if row else 0

