from __future__ import annotations

from datetime import date, datetime, time
from pathlib import Path
from apscheduler.schedulers.blocking import BlockingScheduler

from quant_ah.analytics.sector_etf import FullMarketScanResult, FullMarketSectorAndETFScanner
from quant_ah.backtest.engine import BacktestSummary, FeeAwareBacktester
from quant_ah.core.calendar import TradingCalendar
from quant_ah.core.config import AppSettings, load_settings
from quant_ah.core.market_rules import MarketRuleEngine
from quant_ah.core.models import DailyReviewReport, TradeSignal
from quant_ah.data.market_provider import MarketDataProvider
from quant_ah.data.news_provider import NewsAnnouncementProvider
from quant_ah.data.storage import MarketParquetStore, StateStore
from quant_ah.data.universe import SecurityMaster
from quant_ah.notifier.dispatcher import SignalNotifier
from quant_ah.review.engine import PostMarketReviewEngine
from quant_ah.strategy.synthesizer import SignalSynthesizer
from quant_ah.us_market import (
    USMarketDataProvider,
    USMarketRuleEngine,
    USMarketScanResult,
    USQuantEngine,
    USSecurityMaster,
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
    ) -> None:
        self.settings = settings or load_settings()
        self.prefer_live_data = prefer_live_data
        self.universe = SecurityMaster(include_synthetic_traps=not prefer_live_data)
        self.rules = MarketRuleEngine(self.settings)
        self.calendar = TradingCalendar(self.settings.scheduler.post_market_delay_minutes)
        self.parquet_store = MarketParquetStore(parquet_dir)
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
        return self.market_scanner.analyze_full_market(
            bars_df=bars_df,
            raw_news=raw_news,
            hkd_cny_rate=fx,
            rt_quotes=quotes,
            regime_mult=regime_mult,
        )

    def run_us_market_analysis(
        self,
        as_of: datetime | None = None,
        force_refresh: bool = False,
    ) -> USMarketScanResult:
        """Runs the dedicated US Equity (NASDAQ/NYSE + US ETF + China ADR parity) quantitative module."""
        return self.us_engine.run_analysis(as_of=as_of, force_refresh=force_refresh)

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
        """15:30 Stage-1 job: Persists A-share closing bars & optionally pushes an early A-share brief."""
        d = target_date or date.today()
        self.refresh_market_data(d)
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
        if report and notify:
            self.notifier.push_text(report.markdown_text, print_console=True)
        return report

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
