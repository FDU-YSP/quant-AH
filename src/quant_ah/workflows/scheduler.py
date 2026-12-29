from __future__ import annotations

from datetime import date, datetime, time
from pathlib import Path
from apscheduler.schedulers.blocking import BlockingScheduler
import pandas as pd

from quant_ah.a_hype import AHypeScreenResult, AHypeWatchlistStore, AShareHypeScreener
from quant_ah.analytics.sector_etf import FullMarketScanResult, FullMarketSectorAndETFScanner
from quant_ah.backtest.engine import BacktestSummary, FeeAwareBacktester
from quant_ah.core.calendar import TradingCalendar
from quant_ah.core.config import AppSettings, load_settings
from quant_ah.core.market_rules import MarketRuleEngine
from quant_ah.core.models import DailyReviewReport, TradeSignal
from quant_ah.data.cleanup import LocalDataCleaner
from quant_ah.data.decision_store import DecisionAnalyticsStore
from quant_ah.data.market_provider import MarketDataProvider
from quant_ah.data.news_provider import NewsAnnouncementProvider
from quant_ah.data.storage import MarketParquetStore, StateStore
from quant_ah.data.universe import SecurityMaster
from quant_ah.hk1347 import HK1347AnalysisResult, HK1347PositionStore, HK1347QuantEngine
from quant_ah.limit_up import (
    AdaptiveLimitUpStrategyManager,
    AdaptiveStrategyState,
    AShareLimitUpEngine,
    LimitUpDashboardResponse,
    LimitUpReviewAnalyzer,
    LimitUpReviewReport,
    LimitUpSnapshotStore,
)
from quant_ah.notifier.dispatcher import SignalNotifier
from quant_ah.review.engine import PostMarketReviewEngine
from quant_ah.strategy.synthesizer import SignalSynthesizer
from quant_ah.us_market import (
    USMarketDataProvider,
    USMarketRuleEngine,
    USMarketScanResult,
    USQuantEngine,
    USSecurityMaster,
    USShortScreenResult,
    USShortScreener,
    USShortUniverseStore,
)


class QuantWorkflowOrchestrator:
    """Top-level coordinator for intraday signal scanning, Close+30m auto-review, US Equity module, and live scheduling."""

    def __init__(
        self,
        settings: AppSettings | None = None,
        prefer_live_data: bool = True,
        db_path: Path | None = None,
        parquet_dir: Path | None = None,
        reports_dir: Path | None = None,
        analytics_dir: Path | None = None,
        limit_up_dir: Path | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.prefer_live_data = prefer_live_data
        self.universe = SecurityMaster(include_synthetic_traps=not prefer_live_data)
        self.rules = MarketRuleEngine(self.settings)
        self.calendar = TradingCalendar(self.settings.scheduler.post_market_delay_minutes)
        self.parquet_store = MarketParquetStore(parquet_dir)
        resolved_analytics_dir = analytics_dir or (
            (parquet_dir.parent / "analytics") if parquet_dir is not None else None
        )
        self.decision_store = DecisionAnalyticsStore(resolved_analytics_dir)
        self.state_store = StateStore(db_path)
        self.market_provider = MarketDataProvider(self.universe, prefer_live=prefer_live_data)
        self.news_provider = NewsAnnouncementProvider(self.universe, prefer_live=prefer_live_data)
        self.synthesizer = SignalSynthesizer(
            self.settings, self.universe, self.rules, self.state_store
        )
        self.market_scanner = FullMarketSectorAndETFScanner(
            self.settings, self.universe, self.rules
        )
        self.us_universe = USSecurityMaster()
        self.us_rules = USMarketRuleEngine(self.settings)
        self.us_provider = USMarketDataProvider(self.us_universe, prefer_live=prefer_live_data)
        self.us_engine = USQuantEngine(
            self.settings, self.us_universe, self.us_rules, self.us_provider
        )
        short_universe_path = (
            (parquet_dir.parent / "us_short_universe.json") if parquet_dir is not None else None
        )
        self.us_short_universe_store = USShortUniverseStore(storage_path=short_universe_path)
        self.us_short_screener = USShortScreener(
            rules=self.us_rules,
            prefer_live=prefer_live_data,
            universe_store=self.us_short_universe_store,
        )
        hk1347_pos_path = (
            (parquet_dir.parent / "hk1347_position.json")
            if parquet_dir is not None
            else ((db_path.parent / "hk1347_position.json") if db_path is not None else None)
        )
        self.hk1347_position_store = HK1347PositionStore(storage_path=hk1347_pos_path)
        self.hk1347_engine = HK1347QuantEngine(
            self.settings,
            self.universe,
            self.rules,
            self.calendar,
            self.market_provider,
            self.news_provider,
            prefer_live=prefer_live_data,
            position_store=self.hk1347_position_store,
        )
        resolved_limit_up_dir = limit_up_dir or (
            (parquet_dir.parent / "limit_up") if parquet_dir is not None else None
        )
        self.limit_up_strategy_manager = AdaptiveLimitUpStrategyManager(
            storage_dir=resolved_limit_up_dir,
        )
        self.limit_up_engine = AShareLimitUpEngine(
            prefer_live=prefer_live_data,
            strategy_manager=self.limit_up_strategy_manager,
            storage_dir=resolved_limit_up_dir,
        )
        self.limit_up_store = LimitUpSnapshotStore(
            storage_dir=resolved_limit_up_dir,
            prefer_live=prefer_live_data,
        )
        self.limit_up_review_analyzer = LimitUpReviewAnalyzer(
            storage_dir=resolved_limit_up_dir,
        )
        a_hype_watch_path = (
            (parquet_dir.parent / "a_hype_watchlist.json")
            if parquet_dir is not None
            else ((db_path.parent / "a_hype_watchlist.json") if db_path is not None else None)
        )
        self.a_hype_watchlist_store = AHypeWatchlistStore(storage_path=a_hype_watch_path)
        self.a_hype_screener = AShareHypeScreener(
            prefer_live=prefer_live_data,
            watchlist_store=self.a_hype_watchlist_store,
            limit_up_dir=resolved_limit_up_dir,
        )
        self.review_engine = PostMarketReviewEngine(
            self.settings,
            self.universe,
            self.rules,
            self.calendar,
            self.market_provider,
            self.news_provider,
            self.state_store,
            reports_dir=reports_dir,
        )
        cleaner_data_dir = (
            parquet_dir.parent if parquet_dir is not None else (db_path.parent if db_path is not None else None)
        )
        self.data_cleaner = LocalDataCleaner(
            data_dir=cleaner_data_dir,
            reports_dir=reports_dir,
        )
        self.backtester = FeeAwareBacktester(self.settings, self.universe, self.rules)
        self.notifier = SignalNotifier(self.settings)

    def refresh_market_data(self, target_date: date | None = None):
        d = target_date or date.today()
        bars_df = self.market_provider.fetch_daily_history(end_date=d, lookback_days=140)
        self.parquet_store.save_bars(bars_df)
        return self.parquet_store.load_bars(end_date=d)

    def run_full_market_analysis(
        self,
        bars_df=None,
        rt_quotes: dict[str, dict] | None = None,
        as_of: datetime | None = None,
        trigger_source: str = "dashboard_refresh",
        persist: bool = True,
        force_persist: bool = False,
    ) -> FullMarketScanResult:
        now = as_of or datetime.now()
        if bars_df is None or bars_df.empty:
            bars_df = self.refresh_market_data(now.date())
        fx = self.market_provider.get_hkd_cny_rate()
        raw_news = self.news_provider.fetch_events_as_of(now)
        regime_mult, _ = self.state_store.get_latest_regime_multiplier()
        quotes = (
            rt_quotes
            if rt_quotes is not None
            else (self.market_provider.fetch_realtime_quotes() if self.prefer_live_data else {})
        )
        scan_res = self.market_scanner.analyze_full_market(
            bars_df=bars_df,
            raw_news=raw_news,
            hkd_cny_rate=fx,
            rt_quotes=quotes,
            regime_mult=regime_mult,
        )
        if persist:
            data_mode = (
                self.market_provider.last_data_source
                if self.prefer_live_data
                else "OFFLINE_SYNTHETIC"
            )
            batch_id = self.decision_store.record_ah_scan(
                scan_res=scan_res,
                as_of=now,
                trigger_source=trigger_source,
                data_mode=data_mode,
                fx_hkd_cny=fx,
                regime_mult=regime_mult,
                force=force_persist,
            )
            if batch_id is not None:
                live_px_map = {
                    k: float(v["last"])
                    for k, v in quotes.items()
                    if isinstance(v, dict) and v.get("last")
                }
                self.decision_store.backfill_outcomes(
                    ah_bars_df=bars_df,
                    us_bars_df=self.parquet_store.load_us_bars(),
                    latest_quotes=live_px_map,
                )
        return scan_res

    def run_us_market_analysis(
        self,
        as_of: datetime | None = None,
        force_refresh: bool = False,
        trigger_source: str = "us_refresh",
        persist: bool = True,
    ) -> USMarketScanResult:
        """Runs the dedicated US Equity (NASDAQ/NYSE + US ETF + China ADR parity) quantitative module."""
        now = as_of or datetime.now()
        us_res = self.us_engine.run_analysis(as_of=now, force_refresh=force_refresh)
        if not self.us_engine.last_bars_df.empty:
            self.parquet_store.save_us_bars(self.us_engine.last_bars_df)
        if persist:
            src = "us_scan" if (force_refresh and trigger_source == "us_refresh") else trigger_source
            batch_id = self.decision_store.record_us_scan(
                us_res=us_res,
                as_of=now,
                trigger_source=src,
                force=force_refresh,
            )
            if batch_id is not None:
                us_px_map = {
                    k: float(v["last"])
                    for k, v in self.us_engine.last_quotes.items()
                    if isinstance(v, dict) and v.get("last")
                }
                self.decision_store.backfill_outcomes(
                    ah_bars_df=self.parquet_store.load_bars(),
                    us_bars_df=self.parquet_store.load_us_bars(),
                    latest_quotes=us_px_map,
                )
        return us_res

    def run_us_short_screen(
        self,
        custom_symbols: list[str] | None = None,
        force_refresh: bool = False,
        as_of: datetime | None = None,
    ) -> USShortScreenResult:
        """Runs dedicated US high-position short-selling screening across 90 high-beta stocks + custom tickers."""
        return self.us_short_screener.scan(
            custom_symbols=custom_symbols,
            force_refresh=force_refresh,
            as_of=as_of or datetime.now(),
        )

    def run_a_hype_screen(
        self,
        force_refresh: bool = False,
        min_turnover_yi: float = 3.0,
        recent_zt_only: bool = True,
        lookback_zt_days: int = 12,
        as_of: datetime | None = None,
    ) -> AHypeScreenResult:
        """Screens A-share stocks with hype factors + large volume + recent limit-ups and generates buy plans."""
        return self.a_hype_screener.screen(
            as_of=as_of or datetime.now(),
            force_refresh=force_refresh,
            min_turnover_yi=min_turnover_yi,
            recent_zt_only=recent_zt_only,
            lookback_zt_days=lookback_zt_days,
        )

    def run_hk1347_analysis(
        self,
        as_of: datetime | None = None,
        force_refresh: bool = False,
        override_price: float | None = None,
        cost_price: float | None = None,
        shares: int | None = None,
    ) -> HK1347AnalysisResult:
        """Runs dedicated real-time price & dynamic buy/sell level analysis exclusively for 01347.HK."""
        return self.hk1347_engine.analyze(
            as_of=as_of or datetime.now(),
            force_refresh=force_refresh,
            override_price=override_price,
            cost_price=cost_price,
            shares=shares,
        )

    def run_hk1347_news_radar(
        self,
        as_of: datetime | None = None,
        force_refresh: bool = False,
    ):
        """Runs dedicated 01347.HK bullish/bearish real-time news radar refresh for the live sidebar."""
        return self.hk1347_engine.fetch_news_radar_only(
            as_of=as_of or datetime.now(),
            force_refresh=force_refresh,
        )

    def run_limit_up_analysis(
        self,
        as_of: datetime | None = None,
        force_refresh: bool = False,
        auto_persist: bool = False,
    ) -> LimitUpDashboardResponse:
        """Scans all currently sealed A-share limit-up stocks by sector and scores next-day continuation probability."""
        now = as_of or datetime.now()
        dash = self.limit_up_engine.analyze(
            as_of=now,
            force_refresh=force_refresh,
        )
        if auto_persist:
            pers = self.limit_up_store.auto_persist_daily_snapshot(dash, saved_at=now)
        else:
            pers = self.limit_up_store.get_persistence_status(dash.trade_date)
        return dash.model_copy(update={"persistence_status": pers})

    def save_limit_up_snapshot(
        self,
        note: str = "",
        force_refresh: bool = False,
        as_of: datetime | None = None,
    ) -> dict:
        """Persists the current sealed limit-up pool + sector grouping to local Parquet/CSV/JSON/Markdown files."""
        now = as_of or datetime.now()
        dash = self.run_limit_up_analysis(as_of=now, force_refresh=force_refresh, auto_persist=False)
        saved_info = self.limit_up_store.save_snapshot(dash, note=note, saved_at=now)
        saved_info["snapshots_overview"] = self.limit_up_store.list_snapshots()
        return saved_info

    def verify_limit_up_snapshot(
        self,
        snapshot_id: str | None = None,
        simulated_next_bars: dict | None = None,
    ) -> dict:
        """Compares a persisted limit-up snapshot against T+1 (or latest intraday) quotes and updates local files."""
        rep = self.limit_up_store.verify_snapshot(
            snapshot_id=snapshot_id,
            simulated_next_bars=simulated_next_bars,
        )
        if rep.get("verified") and self.limit_up_strategy_manager.get_state().auto_update_enabled:
            dash = self.limit_up_engine.analyze(force_refresh=False)
            strat_state, did_change = self.limit_up_strategy_manager.calibrate(
                parquet_df=self.limit_up_store.get_parquet_df(),
                emotion_score=dash.market_emotion_score,
                market_seal_rate_pct=dash.market_seal_rate_pct,
                max_streak_count=dash.max_streak_count,
                trigger="T+1验证后自动进化校准",
            )
            self.limit_up_engine.invalidate_cache()
            rep["adaptive_strategy"] = strat_state.model_dump(mode="json")
            rep["strategy_updated"] = did_change
            rep["strategy_auto_updated"] = did_change
            rep["strategy_version"] = strat_state.version
        rep["snapshots_overview"] = self.limit_up_store.list_snapshots()
        return rep

    def calibrate_limit_up_strategy(
        self,
        force: bool = True,
        trigger: str = "手动触发策略自校准",
    ) -> AdaptiveStrategyState:
        dash = self.limit_up_engine.analyze(force_refresh=False)
        state, _ = self.limit_up_strategy_manager.calibrate(
            parquet_df=self.limit_up_store.get_parquet_df(),
            emotion_score=dash.market_emotion_score,
            market_seal_rate_pct=dash.market_seal_rate_pct,
            max_streak_count=dash.max_streak_count,
            trigger=trigger,
            force=force,
        )
        self.limit_up_engine.invalidate_cache()
        return state

    def reset_limit_up_strategy(self) -> AdaptiveStrategyState:
        state = self.limit_up_strategy_manager.reset_to_baseline()
        self.limit_up_engine.invalidate_cache()
        return state

    def set_limit_up_strategy_auto_update(self, enabled: bool) -> AdaptiveStrategyState:
        return self.limit_up_strategy_manager.set_auto_update_enabled(enabled)

    def run_limit_up_review(
        self,
        snapshot_id: str | None = None,
        auto_calibrate: bool = True,
        force_refresh: bool = False,
        as_of: datetime | None = None,
    ) -> LimitUpReviewReport:
        """Generates a comprehensive limit-up review report, auto-persists today's limit-up pool, and self-updates scoring strategy."""
        now = as_of or datetime.now()
        dash = self.run_limit_up_analysis(
            as_of=now,
            force_refresh=force_refresh,
            auto_persist=True,
        )
        # Auto-reconcile any unverified prior-day snapshots so T+1 attribution is up-to-date
        snaps_info = self.limit_up_store.list_snapshots()
        for snap in (snaps_info.get("snapshots") or [])[:4]:
            if snap["trade_date"] < dash.trade_date and snap["verify_status"] != "VERIFIED_NEXT_DAY":
                try:
                    self.limit_up_store.verify_snapshot(snapshot_id=snap["snapshot_id"])
                except Exception:
                    pass

        parquet_df = self.limit_up_store.get_parquet_df()
        cur_state = self.limit_up_strategy_manager.get_state()
        strategy_auto_updated = False
        if auto_calibrate and cur_state.auto_update_enabled:
            cur_state, did_change = self.limit_up_strategy_manager.calibrate(
                parquet_df=parquet_df,
                emotion_score=dash.market_emotion_score,
                market_seal_rate_pct=dash.market_seal_rate_pct,
                max_streak_count=dash.max_streak_count,
                trigger="复盘分析一键校准",
            )
            self.limit_up_engine.invalidate_cache()
            dash = self.run_limit_up_analysis(
                as_of=now,
                force_refresh=False,
                auto_persist=True,
            )
            parquet_df = self.limit_up_store.get_parquet_df()
            strategy_auto_updated = bool(did_change)

        target_snap = snapshot_id or (
            dash.persistence_status.snapshot_id if dash.persistence_status else None
        )
        return self.limit_up_review_analyzer.generate_review_report(
            dashboard=dash,
            strategy_state=cur_state,
            parquet_df=parquet_df,
            target_snapshot_id=target_snap,
            strategy_auto_updated=strategy_auto_updated,
        )

    def run_pre_market_brief(
        self, target_date: date | None = None, notify: bool = True
    ) -> str:
        """08:45 Pre-Market Morning Brief: summarizes market calendar, regime, overnight filings, watchlist & open positions."""
        d = target_date or date.today()
        sched = self.calendar.get_review_schedule(d)
        regime_mult, regime_label = self.state_store.get_latest_regime_multiplier()
        cutoff = datetime.combine(d, time(8, 45, 0))
        overnight_news = self.synthesizer.news_funnel.analyze_events(
            self.news_provider.fetch_events_as_of(cutoff)
        )
        watchlist = self.state_store.get_latest_watchlist()
        positions = self.state_store.get_open_shadow_positions()
        brief = self.notifier.format_morning_brief_card(
            trade_date=d,
            schedule=sched,
            regime_mult=regime_mult,
            regime_label=regime_label,
            watchlist=watchlist,
            overnight_news=overnight_news,
            open_positions=positions,
        )
        if notify:
            self.notifier.push_text(brief, print_console=True)
        return brief

    def run_intraday_scan(
        self,
        as_of: datetime | None = None,
        notify: bool = True,
        bypass_cooldown: bool = False,
    ) -> list[TradeSignal]:
        now = as_of or datetime.now()
        # During intraday scan, enforce PIT cutoff at `now` (e.g., if run during session 14:30, 17:30 news is invisible)
        bars_df = self.refresh_market_data(now.date())
        raw_news = self.news_provider.fetch_events_as_of(now)
        fx = self.market_provider.get_hkd_cny_rate()

        signals, _ = self.synthesizer.scan(
            bars_df=bars_df,
            raw_news=raw_news,
            hkd_cny_rate=fx,
            as_of=now,
            bypass_cooldown=bypass_cooldown,
        )
        if notify:
            for sig in signals:
                card = self.notifier.format_signal_card(sig)
                self.notifier.push_text(card, print_console=True)
        return signals

    def run_stage1_a_snapshot(self, target_date: date | None = None) -> None:
        """15:30 Stage-1 job: Persists A-share closing bars, limit-up snapshot & optionally pushes an early A-share brief."""
        d = target_date or date.today()
        self.refresh_market_data(d)
        try:
            self.run_limit_up_analysis(force_refresh=True, auto_persist=True)
        except Exception:
            pass
        if self.settings.scheduler.push_separate_a_stage1_report:
            self.notifier.push_text(f"📌 [15:30 A股收盘数据已落盘] {d.isoformat()} 完整A+H联合复盘将于 16:40 推送。")

    def run_post_market_review(
        self,
        target_date: date | None = None,
        notify: bool = True,
        force_on_holiday: bool = False,
    ) -> DailyReviewReport | None:
        d = target_date or date.today()
        bars_df = self.refresh_market_data(d)

        # If no signals exist yet for `d` (e.g. user invokes daily-review directly), run a scan as of current/session time
        if not self.state_store.get_signals_by_date(d) and (
            self.calendar.get_review_schedule(d).should_run_review or force_on_holiday
        ):
            now_wall = datetime.now()
            scan_ts = (
                now_wall
                if (d == now_wall.date() and self.prefer_live_data)
                else datetime.combine(d, time(14, 30, 0))
            )
            self.run_intraday_scan(as_of=scan_ts, notify=False, bypass_cooldown=True)

        report = self.review_engine.run_review(
            target_date=d, bars_df=bars_df, force_on_holiday=force_on_holiday
        )
        # Reconcile all persisted A+H and US decision snapshots with latest EOD/forward bars
        self.decision_store.backfill_outcomes(
            ah_bars_df=bars_df,
            us_bars_df=self.parquet_store.load_us_bars(),
        )
        if report and notify:
            self.notifier.push_text(report.markdown_text, print_console=True)
        return report

    def backfill_historical_decisions(
        self,
        sample_days: int = 10,
        target_date: date | None = None,
    ) -> dict:
        """Replays strict Point-in-Time historical decision snapshots across A+H and US daily bars
        (with zero lookahead bias) and backfills realized T+1/T+3/T+5 outcomes for regression analysis.
        """
        end_d = target_date or date.today()
        ah_bars = self.parquet_store.load_bars(end_date=end_d)
        if ah_bars.empty:
            ah_bars = self.refresh_market_data(end_d)

        us_bars = self.parquet_store.load_us_bars(end_date=end_d)
        if us_bars.empty:
            us_bars = self.us_provider.fetch_daily_history(end_date=end_d, lookback_days=90)
            self.parquet_store.save_us_bars(us_bars)

        ah_batches_added = 0
        us_batches_added = 0

        if sample_days > 0 and not ah_bars.empty:
            ah_bars_ts = ah_bars.copy()
            ah_bars_ts["_d"] = pd.to_datetime(ah_bars_ts["timestamp"]).dt.date
            ah_dates = sorted(ah_bars_ts["_d"].unique())
            # Ensure >= 30 prior bars for indicators and >= 5 forward bars for T+5 return realization
            if len(ah_dates) >= 38:
                eligible_ah = ah_dates[30:-5]
                chosen_ah = eligible_ah[-sample_days:]
                existing_ah = self.decision_store.get_existing_replay_dates("AH")
                fx = self.market_provider.get_hkd_cny_rate()
                for hd in chosen_ah:
                    if hd.isoformat() in existing_ah:
                        continue
                    pit_ts = datetime.combine(hd, time(15, 0, 0))
                    pit_bars = ah_bars_ts[ah_bars_ts["_d"] <= hd].drop(columns=["_d"])
                    pit_news = self.news_provider.fetch_events_as_of(pit_ts)
                    scan_pit = self.market_scanner.analyze_full_market(
                        bars_df=pit_bars,
                        raw_news=pit_news,
                        hkd_cny_rate=fx,
                        rt_quotes={},
                        regime_mult=1.0,
                    )
                    bid = self.decision_store.record_ah_scan(
                        scan_res=scan_pit,
                        as_of=pit_ts,
                        trigger_source="historical_pit_replay",
                        data_mode="HISTORICAL_PIT_BARS",
                        fx_hkd_cny=fx,
                        regime_mult=1.0,
                        force=True,
                    )
                    if bid:
                        ah_batches_added += 1

        if sample_days > 0 and not us_bars.empty:
            us_bars_ts = us_bars.copy()
            us_bars_ts["_d"] = pd.to_datetime(us_bars_ts["timestamp"]).dt.date
            us_dates = sorted(us_bars_ts["_d"].unique())
            if len(us_dates) >= 36:
                eligible_us = us_dates[28:-5]
                chosen_us = eligible_us[-sample_days:]
                existing_us = self.decision_store.get_existing_replay_dates("US")
                ah_hk_bars = pd.DataFrame()
                if not ah_bars.empty:
                    ah_hk_bars = ah_bars[ah_bars["symbol"].str.endswith(".HK")].copy()
                    ah_hk_bars["_d"] = pd.to_datetime(ah_hk_bars["timestamp"]).dt.date

                for hd in chosen_us:
                    if hd.isoformat() in existing_us:
                        continue
                    pit_ts = datetime.combine(hd, time(23, 30, 0))
                    pit_us_bars = us_bars_ts[us_bars_ts["_d"] <= hd].drop(columns=["_d"])
                    hk_q_pit: dict[str, dict] = {}
                    if not ah_hk_bars.empty:
                        hk_slice = ah_hk_bars[ah_hk_bars["_d"] <= hd]
                        for h_sym, h_grp in hk_slice.groupby("symbol", sort=False):
                            last_r = h_grp.iloc[-1]
                            lc = float(last_r["close"])
                            pc = float(last_r["prev_close"])
                            hk_q_pit[str(h_sym)] = {
                                "last": lc,
                                "pct_chg": round(((lc - pc) / max(pc, 0.01)) * 100.0, 2),
                            }
                    pit_snap = {
                        "us_quotes": {},
                        "hk_quotes": hk_q_pit,
                        "indices": {},
                        "usd_cny": 7.18,
                        "usd_hkd": 7.80,
                    }
                    us_pit_res = self.us_engine.run_analysis(
                        as_of=pit_ts,
                        force_refresh=False,
                        bars_df=pit_us_bars,
                        snap_data=pit_snap,
                    )
                    us_pit_res.data_mode = "HISTORICAL_PIT_BARS"
                    bid = self.decision_store.record_us_scan(
                        us_res=us_pit_res,
                        as_of=pit_ts,
                        trigger_source="historical_pit_replay",
                        force=True,
                    )
                    if bid:
                        us_batches_added += 1

        updated_rows = self.decision_store.backfill_outcomes(
            ah_bars_df=ah_bars,
            us_bars_df=us_bars,
        )
        return {
            "ah_replay_batches_added": ah_batches_added,
            "us_replay_batches_added": us_batches_added,
            "outcomes_reconciled_rows": updated_rows,
        }

    def run_backtest(self, target_date: date | None = None, holding_days: int = 5) -> BacktestSummary:
        d = target_date or date.today()
        bars_df = self.refresh_market_data(d)
        return self.backtester.run(bars_df, holding_days=holding_days)

    def start_live_scheduler(self) -> None:
        """Starts APScheduler daemon dynamically scheduling intraday scans & Close+30m reviews."""
        sched = self.build_scheduler()
        sched.start()

    def build_scheduler(self) -> BlockingScheduler:
        """Constructs and returns the configured APScheduler instance (testable without blocking)."""
        sched = BlockingScheduler(timezone="Asia/Shanghai")
        today_plan = self.calendar.get_review_schedule(date.today())

        print(
            f"🚀 Quant-AH 守护调度器已启动 | 今日({today_plan.trade_date}) 日历模式: {today_plan.scenario} | "
            f"早报计划: {self.settings.scheduler.pre_market_time} | "
            f"自动复盘计划时间: {today_plan.final_review_trigger_time or '今日休市跳过'}"
        )

        mb_hh, mb_mm = map(int, self.settings.scheduler.pre_market_time.split(":"))
        sched.add_job(
            self.run_pre_market_brief,
            "cron",
            day_of_week="mon-fri",
            hour=mb_hh,
            minute=mb_mm,
            id="pre_market_morning_brief",
        )

        # Intraday scan during trading hours (Mon-Fri 09:30-16:05)
        sched.add_job(
            self.run_intraday_scan,
            "cron",
            day_of_week="mon-fri",
            hour="9-16",
            minute="*/5",
            id="intraday_scan",
        )

        # Daily dynamic re-planner at 08:30 + today's exact Close+30m triggers
        def _dispatch_close_plus_30m_check() -> None:
            now = datetime.now()
            hhmm = now.strftime("%H:%M")
            plan = self.calendar.get_review_schedule(now.date())
            if not plan.should_run_review:
                return
            if plan.stage1_a_snapshot_time and hhmm == plan.stage1_a_snapshot_time and plan.stage1_a_snapshot_time != plan.final_review_trigger_time:
                self.run_stage1_a_snapshot(now.date())
            if plan.final_review_trigger_time and hhmm == plan.final_review_trigger_time:
                self.run_post_market_review(now.date(), notify=True)

        sched.add_job(
            _dispatch_close_plus_30m_check,
            "cron",
            day_of_week="mon-fri",
            hour="12,15,16",
            minute="*",
            id="dynamic_close_plus_30m_dispatcher",
        )
        return sched
