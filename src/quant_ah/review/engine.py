from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
import time as time_mod
import pandas as pd

from quant_ah.analytics.cross_market.ah_spread import AHCrossMarketEngine
from quant_ah.analytics.nlp_news.funnel import NewsEventFunnel
from quant_ah.analytics.technical.indicators import TechnicalFactorEngine
from quant_ah.core.calendar import TradingCalendar
from quant_ah.core.config import REPORTS_DIR, AppSettings
from quant_ah.core.market_rules import MarketRuleEngine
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
from quant_ah.data.market_provider import MarketDataProvider
from quant_ah.data.news_provider import NewsAnnouncementProvider
from quant_ah.data.storage import StateStore
from quant_ah.data.universe import SecurityMaster


class PostMarketReviewEngine:
    """Executes the 6-step `Close + 30min` Post-Market Auto-Review & Signal Validation pipeline."""

    def __init__(
        self,
        settings: AppSettings,
        universe: SecurityMaster,
        rules: MarketRuleEngine,
        calendar: TradingCalendar,
        market_provider: MarketDataProvider,
        news_provider: NewsAnnouncementProvider,
        store: StateStore,
        reports_dir: Path | None = None,
    ) -> None:
        self.settings = settings
        self.universe = universe
        self.rules = rules
        self.calendar = calendar
        self.market_provider = market_provider
        self.news_provider = news_provider
        self.store = store
        self.tech_engine = TechnicalFactorEngine()
        self.ah_engine = AHCrossMarketEngine()
        self.news_funnel = NewsEventFunnel(settings)
        self.reports_dir = reports_dir or REPORTS_DIR
        self.reports_dir.mkdir(parents=True, exist_ok=True)

    def run_review(
        self,
        target_date: date,
        bars_df: pd.DataFrame,
        force_on_holiday: bool = False,
    ) -> DailyReviewReport | None:
        sched = self.calendar.get_review_schedule(target_date)
        if not sched.should_run_review and not force_on_holiday:
            return None

        # Step 1: Data Readiness Gate with retry support
        retries = max(1, self.settings.scheduler.data_readiness_retries)
        for attempt in range(retries):
            ready, _ = self.market_provider.check_data_readiness(bars_df, target_date)
            if ready or attempt == retries - 1:
                break
            time_mod.sleep(0.05)

        # Step 2: Market & Cross-Market Regime Diagnostics
        mkt = self.market_provider.get_market_snapshot_metrics(target_date)
        temp = float(mkt["market_temperature"])
        tail_hk = float(mkt["tail_hour_hk_ret_pct"])

        if temp >= 68.0 and tail_hk >= -0.3:
            next_mult, next_label = 1.05, "结构性进攻 (1.05x)"
        elif temp >= 45.0:
            next_mult, next_label = 1.00, "震荡均衡 (1.00x)"
        elif temp >= 30.0:
            next_mult, next_label = 0.90, "弱势防守收缩 (0.90x)"
        else:
            next_mult, next_label = 0.78, "高危风控严选 (0.78x)"

        # Step 3: Intraday BUY/SELL Signal Execution & Quality Audit
        todays_signals = self.store.get_signals_by_date(target_date)
        audits = self._audit_signals(target_date, todays_signals, bars_df)
        self.store.save_audits(audits)

        buy_audits = [a for a in audits if a.action in (SignalAction.STRONG_BUY, SignalAction.BUY) and a.fillable]
        sell_audits = [
            a
            for a in audits
            if a.action in (SignalAction.SELL, SignalAction.STRONG_SELL, SignalAction.STOP_LOSS, SignalAction.RISK_EXIT)
        ]
        intraday_win_rate = (
            sum(1 for a in buy_audits if a.intraday_net_return_pct > 0) / len(buy_audits)
            if buy_audits
            else 0.0
        )

        # Step 4: Shadow Portfolio EOD Mark-to-Market & A-Share T+1 Unlock
        settled_positions = self._settle_shadow_portfolio(bars_df)

        # Step 5: Rolling Multi-Strategy Scorecard & Decay Warning
        recent_audits = self.store.get_recent_audits(limit=80)
        scorecard, rolling_win_rate, decay_warnings = self._build_strategy_scorecard(recent_audits)

        # Step 6: Tomorrow Watchlist Refresh (incorporating post-market announcements up to 18:00!)
        eod_cutoff = datetime.combine(target_date, datetime.strptime("18:00", "%H:%M").time())
        eod_news = self.news_funnel.analyze_events(self.news_provider.fetch_events_as_of(eod_cutoff))
        self.store.save_news_fingerprints(eod_news)
        watchlist = self._build_tomorrow_watchlist(bars_df, eod_news)

        trigger_str = sched.final_review_trigger_time or "16:40"
        report = DailyReviewReport(
            trade_date=target_date,
            executed_at=datetime.now(),
            trigger_scenario=sched.scenario,
            scheduled_trigger_time=trigger_str,
            a_index_ret_pct=float(mkt["a_index_ret_pct"]),
            chy_index_ret_pct=float(mkt["chy_index_ret_pct"]),
            hk_index_ret_pct=float(mkt["hk_index_ret_pct"]),
            hstech_ret_pct=float(mkt["hstech_ret_pct"]),
            tail_hour_hk_ret_pct=tail_hk,
            a_turnover_trillion_cny=float(mkt["a_turnover_trillion_cny"]),
            hk_turnover_billion_hkd=float(mkt["hk_turnover_billion_hkd"]),
            southbound_net_hkd_bn=float(mkt["southbound_net_hkd_bn"]),
            ah_premium_index=float(mkt["ah_premium_index"]),
            market_temperature=temp,
            next_regime_multiplier=next_mult,
            next_regime_label=next_label,
            leading_sectors=list(mkt["leading_sectors"]),  # type: ignore[arg-type]
            buy_signals_count=len(buy_audits),
            sell_signals_count=len(sell_audits),
            intraday_buy_win_rate=round(intraday_win_rate, 4),
            rolling_20d_win_rate=round(rolling_win_rate, 4),
            strategy_scorecard=scorecard,
            decay_warnings=decay_warnings,
            audits=audits,
            shadow_positions=settled_positions,
            tomorrow_watchlist=watchlist,
        )
        markdown = self.format_review_markdown(report)
        report = report.model_copy(update={"markdown_text": markdown})

        # Persist to SQLite & Markdown Archive
        self.store.save_daily_review(report)
        archive_file = self.reports_dir / f"{target_date.isoformat()}_review.md"
        archive_file.write_text(markdown, encoding="utf-8")
        return report

    def _audit_signals(
        self, target_date: date, signals: list[TradeSignal], bars_df: pd.DataFrame
    ) -> list[SignalAuditRecord]:
        out: list[SignalAuditRecord] = []
        for sig in signals:
            sub = bars_df[bars_df["symbol"] == sig.symbol].sort_values("timestamp")
            if sub.empty:
                continue
            row = sub.iloc[-1]
            open_p = float(row["open"])
            high_p = float(row["high"])
            low_p = float(row["low"])
            close_p = float(row["close"])

            sec = self.universe.get(sig.symbol)
            asset_type = sec.asset_type if sec else None
            ref_entry = sig.trigger_price
            tick_tol = (
                self.rules.get_tick_size(sig.market, close_p, asset_type=asset_type) * 1.1
                if asset_type
                else self.rules.get_tick_size(sig.market, close_p) * 1.1
            )
            if abs(ref_entry - close_p) <= tick_tol:
                mid_p = (open_p + float(row["vwap"])) / 2.0
                ref_entry = (
                    self.rules.round_security_price(sec, mid_p)
                    if sec
                    else self.rules.round_to_tick(sig.market, mid_p)
                )

            one_way_cost = (
                self.rules.estimate_one_way_cost_pct(sig.market, ref_entry, is_sell=False, asset_type=sec.asset_type)
                if sec
                else self.rules.estimate_one_way_cost_pct(sig.market, ref_entry, is_sell=False)
            )
            mfe_pct = round(((high_p - ref_entry) / max(ref_entry, 0.001)) * 100.0, 2)
            mae_pct = round(((low_p - ref_entry) / max(ref_entry, 0.001)) * 100.0, 2)

            if sig.action in (
                SignalAction.SELL,
                SignalAction.STRONG_SELL,
                SignalAction.STOP_LOSS,
                SignalAction.RISK_EXIT,
            ):
                # For exits, reference intraday breakdown price above close when triggered mid-session
                mid_oc = (open_p + close_p) / 2.0
                exit_ref = max(
                    ref_entry,
                    self.rules.round_security_price(sec, mid_oc)
                    if sec
                    else self.rules.round_to_tick(sig.market, mid_oc),
                )
                saved = round(((exit_ref - close_p) / max(exit_ref, 0.01)) * 100.0, 2)
                verdict = (
                    f"🛡️ 排雷/止损有效，触发后至收盘规避续跌 {saved:+.2f}%"
                    if saved >= 0
                    else f"⚠️ 触发离场后反弹 {-saved:.2f}% (纳入止盈带宽复盘)"
                )
                out.append(
                    SignalAuditRecord(
                        signal_id=sig.signal_id,
                        trade_date=target_date,
                        signal_time=sig.created_at.strftime("%H:%M:%S"),
                        symbol=sig.symbol,
                        name=sig.name,
                        market=sig.market,
                        action=sig.action,
                        source_strategy=sig.source_strategy,
                        signal_price=exit_ref,
                        close_price=close_p,
                        intraday_net_return_pct=saved,
                        mfe_pct=mfe_pct,
                        mae_pct=mae_pct,
                        saved_loss_pct=saved,
                        fillable=sig.fillable,
                        verdict=verdict,
                    )
                )
            else:
                gross_ret = ((close_p - ref_entry) / max(ref_entry, 0.01)) * 100.0
                net_ret = round(gross_ret - one_way_cost, 2)
                if not sig.fillable:
                    verdict = "🚫 涨停封死无法成交 (已从真实胜率中剔除)"
                elif net_ret >= 0.5:
                    t1_note = "，盘后已解锁明日T+1" if sig.market == MarketType.A_SHARE else ""
                    verdict = f"✅ 有效突破承接强劲 (扣费净浮盈 {net_ret:+.2f}%{t1_note})"
                elif net_ret >= -0.5:
                    verdict = f"➖ 窄幅震荡消化 ({net_ret:+.2f}%)"
                else:
                    verdict = f"⚠️ 冲高回落上影线 ({net_ret:+.2f}%)，严守止损位 {sig.stop_loss_price:.2f}"

                out.append(
                    SignalAuditRecord(
                        signal_id=sig.signal_id,
                        trade_date=target_date,
                        signal_time=sig.created_at.strftime("%H:%M:%S"),
                        symbol=sig.symbol,
                        name=sig.name,
                        market=sig.market,
                        action=sig.action,
                        source_strategy=sig.source_strategy,
                        signal_price=ref_entry,
                        close_price=close_p,
                        intraday_net_return_pct=net_ret,
                        mfe_pct=mfe_pct,
                        mae_pct=mae_pct,
                        saved_loss_pct=0.0,
                        fillable=sig.fillable,
                        verdict=verdict,
                    )
                )
        return out

    def _settle_shadow_portfolio(self, bars_df: pd.DataFrame) -> list[ShadowPosition]:
        positions = self.store.get_open_shadow_positions()
        settled: list[ShadowPosition] = []
        for pos in positions:
            sub = bars_df[bars_df["symbol"] == pos.symbol].sort_values("timestamp")
            if sub.empty:
                settled.append(pos)
                continue
            snap = self.tech_engine.evaluate(sub)
            close_p = float(sub["close"].iloc[-1])
            highest = max(pos.highest_price, float(sub["high"].iloc[-1]))

            # Raise Chandelier trailing stop (never lower stop loss!)
            atr = snap.atr_14 if snap else close_p * 0.02
            chandelier_stop = self.rules.round_to_tick(
                pos.market, highest - self.settings.risk.atr_stop_multiplier * atr
            )
            new_stop = max(pos.stop_loss_price, chandelier_stop)

            # Unlock A-share T+1 after market close!
            new_state = (
                PositionState.TRADABLE_T1
                if pos.state == PositionState.LOCKED_T0
                else pos.state
            )
            pnl_pct = round(((close_p - pos.entry_price) / max(pos.entry_price, 0.01)) * 100.0, 2)
            dist_to_stop_pct = ((close_p - new_stop) / max(close_p, 0.01)) * 100.0
            near_stop = dist_to_stop_pct <= self.settings.risk.near_stop_warning_pct

            updated = pos.model_copy(
                update={
                    "current_price": close_p,
                    "highest_price": highest,
                    "stop_loss_price": new_stop,
                    "state": new_state,
                    "unrealized_pnl_pct": pnl_pct,
                    "near_stop_warning": near_stop,
                }
            )
            self.store.upsert_shadow_position(updated)
            settled.append(updated)
        return settled

    def _build_strategy_scorecard(
        self, audits: list[SignalAuditRecord]
    ) -> tuple[dict[str, dict[str, float]], float, list[str]]:
        fillable_audits = [a for a in audits if a.fillable]
        if not fillable_audits:
            return {}, 0.65, []

        grouped: dict[str, list[float]] = {}
        for a in fillable_audits:
            grouped.setdefault(a.source_strategy, []).append(a.intraday_net_return_pct)

        scorecard: dict[str, dict[str, float]] = {}
        warnings: list[str] = []
        floor = self.settings.risk.strategy_decay_winrate_floor

        for strat, rets in grouped.items():
            wins = sum(1 for r in rets if r > 0)
            wr = wins / len(rets)
            avg_r = sum(rets) / len(rets)
            scorecard[strat] = {
                "count": float(len(rets)),
                "win_rate": round(wr, 4),
                "avg_net_return_pct": round(avg_r, 2),
            }
            if len(rets) >= 3 and wr < floor:
                warnings.append(
                    f"⚠️ 子策略 [{strat}] 滚动胜率 {wr * 100:.1f}% 跌破警戒线 ({floor * 100:.0f}%)，建议下调权重！"
                )

        total_wins = sum(1 for a in fillable_audits if a.intraday_net_return_pct > 0)
        overall_wr = total_wins / len(fillable_audits)
        return scorecard, overall_wr, warnings

    def _build_tomorrow_watchlist(
        self, bars_df: pd.DataFrame, eod_news: list
    ) -> list[WatchlistCandidate]:
        fx = self.market_provider.get_hkd_cny_rate()
        ah_map = {}
        for a_sec, h_sec in self.universe.ah_pairs():
            m = self.ah_engine.compute_pair_metrics(
                a_sec,
                h_sec,
                bars_df[bars_df["symbol"] == a_sec.symbol],
                bars_df[bars_df["symbol"] == h_sec.symbol],
                fx,
            )
            if m:
                ah_map[a_sec.symbol] = m
                ah_map[h_sec.symbol] = m

        candidates: list[WatchlistCandidate] = []
        for sec in self.universe.all():
            sub = bars_df[bars_df["symbol"] == sec.symbol]
            snap = self.tech_engine.evaluate(sub)
            if snap is None:
                continue
            ok, _ = self.rules.passes_universe_filter(sec, snap.latest_price, snap.avg_turnover_20d)
            if not ok:
                continue
            news_score, has_veto, news_notes = self.news_funnel.aggregate_symbol_news(sec.symbol, eod_news)
            if has_veto:
                continue
            pm = ah_map.get(sec.symbol)
            ah_s = (
                (pm.h_leg_score if sec.market == MarketType.H_SHARE else pm.a_leg_score)
                if pm
                else 60.0
            )
            preview = round(0.40 * snap.tech_score + 0.25 * snap.flow_score + 0.20 * ah_s + 0.15 * news_score, 1)

            tag = news_notes[0] if news_notes else (
                pm.rationale_h if (pm and sec.market == MarketType.H_SHARE and pm.percentile_1y >= 75) else f"趋势分 {snap.tech_score:.0f} | 量比 {snap.vol_ratio_20d:.1f}x"
            )
            candidates.append(
                WatchlistCandidate(
                    symbol=sec.symbol,
                    name=sec.name,
                    market=sec.market,
                    paired_symbol=sec.paired_symbol,
                    close_price=snap.latest_price,
                    breakout_trigger_price=self.rules.round_security_price(sec, max(snap.high_20d_prev, snap.latest_price * 1.008)),
                    support_price=self.rules.round_security_price(sec, snap.latest_price - 1.8 * snap.atr_14),
                    composite_preview_score=preview,
                    catalyst_tag=(tag if len(tag) <= 96 else tag[:93] + "..."),
                )
            )

        candidates.sort(key=lambda c: c.composite_preview_score, reverse=True)
        return candidates[: min(16, self.settings.universe.watchlist_max_size)]

    @staticmethod
    def format_review_markdown(rep: DailyReviewReport) -> str:
        is_intraday_snapshot = (
            rep.trade_date == rep.executed_at.date() and rep.executed_at.hour < 15
        )
        if is_intraday_snapshot and rep.tail_hour_hk_ret_pct == 0.0:
            tail_line = "• 15:00-16:10 港股独交易时段：当前处于盘中实时交易时段 (未至15:00)，待A股收盘后自动跟踪港股独立尾盘\n"
        else:
            tail_dir = "继续独立走强" if rep.tail_hour_hk_ret_pct >= 0 else "尾盘回落承压"
            tail_line = f"• 15:00-16:10 港股独交易时段：港股尾盘 {rep.tail_hour_hk_ret_pct:+.2f}% ({tail_dir}，指引明日A股开盘情绪)\n"

        audit_lines = []
        for idx, a in enumerate(rep.audits, start=1):
            badge = "🔴[买]" if a.action in (SignalAction.BUY, SignalAction.STRONG_BUY) else "🟢[卖/排雷]"
            audit_lines.append(
                f"{idx}. {badge} {a.symbol} {a.name} ({a.signal_time} @ {a.signal_price:.2f} -> 收盘 {a.close_price:.2f})\n"
                f"   • 日内MFE/MAE: {a.mfe_pct:+.2f}% / {a.mae_pct:+.2f}% | 结论: {a.verdict}"
            )
        audit_block = "\n".join(audit_lines) if audit_lines else "• 今日无新触发信号"

        pos_lines = [
            f"• {p.symbol} {p.name} [{p.state.value}]: 成本 {p.entry_price:.2f} -> 现价 {p.current_price:.2f} "
            f"(浮盈 {p.unrealized_pnl_pct:+.2f}% | 移动止损位 {p.stop_loss_price:.2f})"
            + (" ⚠️逼近止损!" if p.near_stop_warning else "")
            for p in rep.shadow_positions
        ]
        pos_block = "\n".join(pos_lines) if pos_lines else "• 当前无存续虚拟持仓"

        wl_lines = [
            f"{i}. {w.symbol} {w.name} (现价 {w.close_price:.2f} | 突破观察位 {w.breakout_trigger_price:.2f} | 预评分 {w.composite_preview_score:.1f})\n"
            f"   └ 催化逻辑: {w.catalyst_tag}"
            for i, w in enumerate(rep.tomorrow_watchlist[:4], start=1)
        ]
        wl_block = "\n".join(wl_lines) if wl_lines else "• 暂无高分候选标的"
        decay_block = ("\n" + "\n".join(rep.decay_warnings)) if rep.decay_warnings else ""
        if rep.trigger_scenario == "A_SHARE_ONLY":
            calendar_note = "• 跨市场休市提示：今日港股公众假期休市，全市场复盘已自动提前至 15:30 (A股收盘+30min) 执行。\n"
        elif rep.trigger_scenario in ("HK_FULL_DAY_ONLY", "HK_HALF_DAY_ONLY"):
            calendar_note = (
                f"• 假期港股对节后A股开盘映射预判：内地休市期间恒科 {rep.hstech_ret_pct:+.2f}%，"
                f"预计对节后首个交易日A股同业板块形成{'正向高开催化' if rep.hstech_ret_pct >= 0 else '补跌消化压力'}。\n"
            )
        else:
            calendar_note = ""

        return (
            f"📊 【Quant-AH 每日盘后自动复盘与策略验证报告】 {rep.trade_date.isoformat()}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"⏱️ 调度情景：{rep.trigger_scenario} | 计划触发：{rep.scheduled_trigger_time} (收盘+30min)\n\n"
            f"🌍 一、当日 A/H 大盘走势与跨市场生态诊断\n"
            f"{calendar_note}"
            f"• A股表现：沪深300 {rep.a_index_ret_pct:+.2f}% | 创业板指 {rep.chy_index_ret_pct:+.2f}% | 两市成交 {rep.a_turnover_trillion_cny:.2f}万亿 CNY\n"
            f"• 港股表现：恒生指数 {rep.hk_index_ret_pct:+.2f}% | 恒生科技 {rep.hstech_ret_pct:+.2f}% | 主板成交 {rep.hk_turnover_billion_hkd:.1f}亿 HKD\n"
            f"• 跨市场联动：南向港股通净买入 {rep.southbound_net_hkd_bn:+.2f}亿 HKD | 核心AH比价均值 {rep.ah_premium_index:.2f}\n"
            f"{tail_line}"
            f"• 情绪温度计：{rep.market_temperature:.1f}℃ | 领涨主线：{', '.join(rep.leading_sectors)}\n"
            f"• 明日大盘环境定调：【{rep.next_regime_label}】\n\n"
            f"🎯 二、当日买卖信号策略真实性审计 (买 {rep.buy_signals_count} 笔 / 卖 {rep.sell_signals_count} 笔 | 当日买点胜率 {rep.intraday_buy_win_rate * 100:.1f}%)\n"
            f"{audit_block}\n\n"
            f"📈 三、虚拟持仓日终清算 (A股T+1解锁) & 滚动胜率记分牌\n"
            f"• 近期累计信号综合胜率：{rep.rolling_20d_win_rate * 100:.1f}%{decay_block}\n"
            f"{pos_block}\n\n"
            f"🔭 四、下一交易日重点观察池换血精选 (含盘后最新公告扫描)\n"
            f"{wl_block}"
        )
