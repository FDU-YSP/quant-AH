from __future__ import annotations

from datetime import date, datetime, time
import sys
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from quant_ah.analytics.cross_market.ah_spread import AHCrossMarketEngine
from quant_ah.core.config import WEB_DIR, load_settings
from quant_ah.core.models import AssetType, MarketType, SignalAction
from quant_ah.workflows.scheduler import QuantWorkflowOrchestrator


class USShortUniverseItemPayload(BaseModel):
    symbol: str = ""
    name: str = ""
    english_name: str = ""
    sector: str = "自定义关注"
    exchange: str = "NASDAQ"
    tencent_kline_code: str = ""


class StorageCleanupPayload(BaseModel):
    cutoff_date: date
    categories: list[str] = []


class HK1347PositionPayload(BaseModel):
    cost_price: float | None = None
    shares: int = 1000
    note: str = ""
    override_price: float | None = None


class HK1347TradePayload(BaseModel):
    side: str = "BUY"
    trade_price: float
    trade_shares: int = 1000
    override_price: float | None = None


class AHypeWatchPayload(BaseModel):
    symbol: str
    name: str = ""
    sector: str = "自选重点题材"
    hype_tag: str = "自选跟踪"


def create_app(orchestrator: QuantWorkflowOrchestrator | None = None) -> FastAPI:
    orch = orchestrator or QuantWorkflowOrchestrator(settings=load_settings(), prefer_live_data=True)
    app = FastAPI(
        title="Quant-AH Non-Custodial Quantitative Signal & Review API",
        version="0.1.0",
    )

    @app.get("/api/status")
    def get_status() -> dict:
        plan = orch.calendar.get_review_schedule(date.today())
        return {
            "status": "ok",
            "non_custodial": True,
            "data_mode": "LIVE_REALTIME" if orch.prefer_live_data else "OFFLINE_SYNTHETIC",
            "python_version": sys.version.split()[0],
            "calendar_scenario": plan.scenario,
            "scheduled_review_time": plan.final_review_trigger_time,
        }

    @app.get("/api/dashboard")
    def get_dashboard() -> dict:
        today = date.today()
        fx = orch.market_provider.get_hkd_cny_rate()
        rt_quotes = orch.market_provider.fetch_realtime_quotes() if orch.prefer_live_data else {}

        # Ensure initial review exists for today so dashboard starts populated with fresh market data
        latest_rev = orch.state_store.get_latest_review()
        if latest_rev is None or latest_rev.trade_date < today:
            latest_rev = orch.run_post_market_review(
                target_date=today, notify=False, force_on_holiday=True
            )

        bars_df = orch.parquet_store.load_bars(end_date=today)
        expected_syms = {
            s.symbol for s in orch.universe.all() if not s.is_st and s.symbol != "08999.HK"
        }
        present_syms = set(bars_df["symbol"].unique()) if not bars_df.empty else set()
        if bars_df.empty or len(expected_syms - present_syms) > 4:
            bars_df = orch.refresh_market_data(today)

        scan_res = orch.run_full_market_analysis(bars_df=bars_df, rt_quotes=rt_quotes)
        ah_series: list[float] = []
        ah_pair_label = "中芯国际 (688981.SH / 00981.HK) 真实 AH 比价指数走势"
        for a_sym, h_sym in [("688981.SH", "00981.HK"), ("601088.SH", "01088.HK"), ("600036.SH", "03968.HK")]:
            a_sec = orch.universe.get(a_sym)
            h_sec = orch.universe.get(h_sym)
            if a_sec and h_sec and not bars_df.empty:
                m = AHCrossMarketEngine().compute_pair_metrics(
                    a_sec,
                    h_sec,
                    bars_df[bars_df["symbol"] == a_sym],
                    bars_df[bars_df["symbol"] == h_sym],
                    fx,
                )
                if m and m.series_tail_20:
                    ah_series = m.series_tail_20
                    ah_pair_label = (
                        f"{a_sec.name} ({a_sym} / {h_sym}) 真实 AH 比价指数走势 "
                        f"(最新 {m.latest_premium_pct:.1f}% | 近1年分位 {m.percentile_1y:.0f}%)"
                    )
                    break

        plan = orch.calendar.get_review_schedule(today)
        next_trig = (
            f"{plan.scenario} · 计划 {plan.final_review_trigger_time} 自动复盘"
            if plan.should_run_review
            else "今日休市 · 下一交易日 Close+30m 自动执行"
        )

        audits_ui = []
        if latest_rev:
            for a in latest_rev.audits:
                sec_a = orch.universe.get(a.symbol)
                is_etf_a = sec_a is not None and sec_a.asset_type == AssetType.ETF
                is_exit = a.action in (
                    SignalAction.SELL,
                    SignalAction.STRONG_SELL,
                    SignalAction.STOP_LOSS,
                    SignalAction.RISK_EXIT,
                )
                ccy = "CNY" if a.market == MarketType.A_SHARE else "HKD"
                cls = "sell" if is_exit else ("buy" if a.intraday_net_return_pct >= 0 else "warn")
                live_q = rt_quotes.get(a.symbol)
                cur_px = float(live_q["last"]) if live_q else a.close_price
                fee_bps = 4.0 if is_etf_a else (15.0 if a.market == MarketType.A_SHARE else 28.0)
                if is_exit:
                    live_ret = ((a.signal_price - cur_px) / max(a.signal_price, 0.001)) * 100.0
                else:
                    live_ret = ((cur_px - a.signal_price) / max(a.signal_price, 0.001)) * 100.0 - fee_bps / 100.0
                fmt_p = ".3f" if is_etf_a else ".2f"
                mkt_str = (
                    f"A股 ETF ({'T+0' if (sec_a and sec_a.t0_tradable) else 'T+1'})"
                    if is_etf_a
                    else ("沪深 A股 (T+1)" if a.market == MarketType.A_SHARE else "港股 H股 (T+0)")
                )
                audits_ui.append(
                    {
                        "time": a.signal_time,
                        "symbol": f"{a.symbol} {a.name}",
                        "market": mkt_str,
                        "action": f"{a.action.value} · {a.source_strategy}",
                        "actionCls": cls,
                        "priceStr": f"{a.signal_price:{fmt_p}} → {cur_px:{fmt_p}} {ccy} ({live_ret:+.2f}%)",
                        "pnlPositive": live_ret >= 0,
                        "mfeMae": (
                            f"避险 {a.saved_loss_pct:+.2f}%"
                            if is_exit
                            else f"{a.mfe_pct:+.2f}% / {a.mae_pct:+.2f}%"
                        ),
                        "verdict": a.verdict,
                    }
                )

        watchlist_map = {
            w.symbol: w for w in (latest_rev.tomorrow_watchlist if latest_rev else [])
        }
        quotes_ui = []
        for sec in orch.universe.all():
            if sec.is_st or sec.symbol == "08999.HK":
                continue
            q = rt_quotes.get(sec.symbol)
            if q is None and not bars_df.empty:
                sub = bars_df[bars_df["symbol"] == sec.symbol]
                if not sub.empty:
                    last_r = sub.iloc[-1]
                    lc = float(last_r["close"])
                    pc = float(last_r["prev_close"])
                    q = {
                        "symbol": sec.symbol,
                        "name": sec.name,
                        "market": sec.market.value,
                        "currency": sec.currency,
                        "paired_symbol": sec.paired_symbol,
                        "sector": sec.sector,
                        "last": round(lc, 2),
                        "prev_close": round(pc, 2),
                        "open": float(last_r["open"]),
                        "high": float(last_r["high"]),
                        "low": float(last_r["low"]),
                        "pct_chg": round(((lc - pc) / max(pc, 0.01)) * 100.0, 2),
                        "turnover": float(last_r["turnover"]),
                        "quote_time": str(last_r["timestamp"])[:10],
                    }
            if q:
                ah_ratio = None
                if sec.paired_symbol and sec.paired_symbol in rt_quotes:
                    other = rt_quotes[sec.paired_symbol]
                    a_px = q["last"] if sec.market == MarketType.A_SHARE else other["last"]
                    h_px = other["last"] if sec.market == MarketType.A_SHARE else q["last"]
                    if h_px > 0:
                        ah_ratio = round((a_px / (h_px * fx)) * 100.0, 1)
                wl_item = watchlist_map.get(sec.symbol)
                quotes_ui.append(
                    {
                        **q,
                        "ah_ratio_pct": ah_ratio,
                        "in_watchlist": wl_item is not None,
                        "preview_score": wl_item.composite_preview_score if wl_item else None,
                        "breakout_price": wl_item.breakout_trigger_price if wl_item else None,
                        "support_price": wl_item.support_price if wl_item else None,
                        "catalyst_tag": wl_item.catalyst_tag if wl_item else sec.sector,
                    }
                )

        compliant_count = sum(
            1 for s in orch.universe.all() if not s.is_st and s.symbol != "08999.HK"
        )
        bt_summary = (
            orch.backtester.run(bars_df, holding_days=5, hkd_cny_rate=fx)
            if not bars_df.empty
            else None
        )
        return {
            "data_mode": (
                orch.market_provider.last_data_source
                if orch.prefer_live_data
                else "OFFLINE_SYNTHETIC"
            ),
            "fx_hkd_cny": round(fx, 4),
            "python_env": f"d2l (Py {sys.version.split()[0]})",
            "universe_count": compliant_count,
            "stock_count": len([s for s in orch.universe.stocks() if not s.is_st and s.symbol != "08999.HK"]),
            "etf_count": len(orch.universe.etfs()),
            "sector_count": len(scan_res.sectors),
            "us_stock_count": len(orch.us_universe.stocks()),
            "us_etf_count": len(orch.us_universe.etfs()),
            "us_sector_count": len(orch.us_universe.sectors_map()),
            "market_summary_text": scan_res.market_summary_text,
            "sectors": [s.model_dump(mode="json") for s in scan_res.sectors],
            "focus_sectors": [s.model_dump(mode="json") for s in scan_res.focus_sectors],
            "avoid_sectors": [s.model_dump(mode="json") for s in scan_res.avoid_sectors],
            "stock_recommendations": [r.model_dump(mode="json") for r in scan_res.stock_recommendations],
            "etf_recommendations": [r.model_dump(mode="json") for r in scan_res.etf_recommendations],
            "next_review_trigger": next_trig,
            "rolling_win_rate": latest_rev.rolling_20d_win_rate if latest_rev else 0.667,
            "regime_label": latest_rev.next_regime_label if latest_rev else "结构性偏暖 (1.02x)",
            "quotes": quotes_ui,
            "watchlist": [
                w.model_dump(mode="json") for w in (latest_rev.tomorrow_watchlist if latest_rev else [])
            ],
            "signals": [
                s.model_dump(mode="json") for s in orch.state_store.get_signals_by_date(today)
            ],
            "audits": audits_ui,
            "latest_review_markdown": latest_rev.markdown_text if latest_rev else "",
            "ah_pair_label": ah_pair_label,
            "ah_premium_series": ah_series,
            "equity_series": bt_summary.equity_curve if bt_summary else [],
            "backtest_total_return_pct": bt_summary.total_return_pct if bt_summary else None,
            "backtest_benchmark_pct": bt_summary.benchmark_return_pct if bt_summary else None,
            "shadow_positions": [
                p.model_dump(mode="json") for p in orch.state_store.get_open_shadow_positions()
            ],
        }

    @app.post("/api/morning-brief")
    def trigger_morning_brief() -> dict:
        brief = orch.run_pre_market_brief(target_date=date.today(), notify=False)
        return {"trade_date": date.today().isoformat(), "markdown": brief}

    @app.post("/api/scan")
    def trigger_scan() -> dict:
        now = (
            datetime.now()
            if orch.prefer_live_data
            else datetime.combine(date.today(), time(14, 45, 0))
        )
        sigs = orch.run_intraday_scan(as_of=now, notify=False, bypass_cooldown=True)
        orch.run_full_market_analysis(
            as_of=now,
            trigger_source="manual_scan",
            persist=True,
            force_persist=True,
        )
        orch.run_post_market_review(target_date=date.today(), notify=False, force_on_holiday=True)
        return {
            "signals_generated": len(sigs),
            "signals": [s.model_dump(mode="json") for s in sigs],
        }

    @app.post("/api/review")
    def trigger_review() -> dict:
        rep = orch.run_post_market_review(
            target_date=date.today(), notify=False, force_on_holiday=True
        )
        return {
            "executed": rep is not None,
            "trade_date": rep.trade_date.isoformat() if rep else None,
            "buy_count": rep.buy_signals_count if rep else 0,
            "sell_count": rep.sell_signals_count if rep else 0,
        }

    @app.get("/api/us-market")
    def get_us_market() -> dict:
        us_res = orch.run_us_market_analysis(force_refresh=False, trigger_source="us_refresh")
        return us_res.model_dump(mode="json")

    @app.post("/api/us-scan")
    def trigger_us_scan() -> dict:
        us_res = orch.run_us_market_analysis(force_refresh=True, trigger_source="us_scan")
        return us_res.model_dump(mode="json")

    @app.get("/api/us-short")
    def get_us_short(custom_symbols: str | None = None) -> dict:
        extras = [s for s in (custom_symbols or "").split(",") if s.strip()]
        res = orch.run_us_short_screen(custom_symbols=extras, force_refresh=False)
        return res.model_dump(mode="json")

    @app.get("/api/us-short/universe")
    def get_us_short_universe() -> dict:
        stocks = orch.us_short_universe_store.list_stocks()
        sectors = sorted({s.sector for s in stocks})
        return {
            "count": len(stocks),
            "customized": orch.us_short_universe_store.is_customized(),
            "sectors": sectors,
            "stocks": [s.model_dump(mode="json") for s in stocks],
        }

    @app.post("/api/us-short/universe")
    def add_us_short_universe_stock(payload: USShortUniverseItemPayload) -> dict:
        try:
            item = orch.us_short_universe_store.add_stock(
                symbol=payload.symbol,
                name=payload.name,
                sector=payload.sector,
                exchange=payload.exchange,
                english_name=payload.english_name,
                tencent_kline_code=payload.tencent_kline_code,
            )
            orch.us_short_screener.invalidate_cache()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        stocks = orch.us_short_universe_store.list_stocks()
        return {
            "item": item.model_dump(mode="json"),
            "count": len(stocks),
            "customized": True,
        }

    @app.put("/api/us-short/universe/{symbol}")
    def update_us_short_universe_stock(symbol: str, payload: USShortUniverseItemPayload) -> dict:
        try:
            item = orch.us_short_universe_store.update_stock(
                symbol=symbol,
                name=payload.name or None,
                sector=payload.sector or None,
                exchange=payload.exchange or None,
                english_name=payload.english_name or None,
                tencent_kline_code=payload.tencent_kline_code or None,
            )
            orch.us_short_screener.invalidate_cache()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {
            "item": item.model_dump(mode="json"),
            "customized": True,
        }

    @app.delete("/api/us-short/universe/{symbol}")
    def delete_us_short_universe_stock(symbol: str) -> dict:
        deleted = orch.us_short_universe_store.delete_stock(symbol)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"未找到股票 {symbol}")
        orch.us_short_screener.invalidate_cache()
        stocks = orch.us_short_universe_store.list_stocks()
        return {
            "deleted": True,
            "symbol": symbol.upper(),
            "count": len(stocks),
            "customized": True,
        }

    @app.post("/api/us-short/universe/reset")
    def reset_us_short_universe() -> dict:
        stocks = orch.us_short_universe_store.reset_defaults()
        orch.us_short_screener.invalidate_cache()
        return {
            "reset": True,
            "count": len(stocks),
            "customized": False,
        }

    @app.post("/api/us-short/scan")
    def trigger_us_short_scan(custom_symbols: str | None = None) -> dict:
        extras = [s for s in (custom_symbols or "").split(",") if s.strip()]
        res = orch.run_us_short_screen(custom_symbols=extras, force_refresh=True)
        return res.model_dump(mode="json")

    @app.get("/api/hk1347")
    def get_hk1347(
        override_price: float | None = None,
        cost_price: float | None = None,
        shares: int | None = None,
    ) -> dict:
        res = orch.run_hk1347_analysis(
            force_refresh=False,
            override_price=override_price,
            cost_price=cost_price,
            shares=shares,
        )
        return res.model_dump(mode="json")

    @app.post("/api/hk1347/refresh")
    def refresh_hk1347(
        override_price: float | None = None,
        cost_price: float | None = None,
        shares: int | None = None,
    ) -> dict:
        res = orch.run_hk1347_analysis(
            force_refresh=True,
            override_price=override_price,
            cost_price=cost_price,
            shares=shares,
        )
        return res.model_dump(mode="json")

    @app.get("/api/hk1347/position")
    def get_hk1347_position() -> dict:
        return orch.hk1347_position_store.get().model_dump(mode="json")

    @app.post("/api/hk1347/position")
    def update_hk1347_position(payload: HK1347PositionPayload) -> dict:
        cfg = orch.hk1347_position_store.update(
            cost_price=payload.cost_price,
            shares=payload.shares,
            note=payload.note,
        )
        res = orch.run_hk1347_analysis(
            force_refresh=False,
            override_price=payload.override_price,
        )
        return {
            "config": cfg.model_dump(mode="json"),
            "analysis": res.model_dump(mode="json"),
        }

    @app.post("/api/hk1347/position/trade")
    def apply_hk1347_trade(payload: HK1347TradePayload) -> dict:
        try:
            cfg = orch.hk1347_position_store.apply_trade(
                side=payload.side,
                trade_price=payload.trade_price,
                trade_shares=payload.trade_shares,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        res = orch.run_hk1347_analysis(
            force_refresh=False,
            override_price=payload.override_price,
        )
        return {
            "config": cfg.model_dump(mode="json"),
            "analysis": res.model_dump(mode="json"),
        }

    @app.delete("/api/hk1347/position")
    def clear_hk1347_position(override_price: float | None = None) -> dict:
        cfg = orch.hk1347_position_store.clear()
        res = orch.run_hk1347_analysis(
            force_refresh=False,
            override_price=override_price,
        )
        return {
            "config": cfg.model_dump(mode="json"),
            "analysis": res.model_dump(mode="json"),
        }

    @app.get("/api/hk1347/news")
    def get_hk1347_news() -> dict:
        rep = orch.run_hk1347_news_radar(force_refresh=False)
        return rep.model_dump(mode="json")

    @app.post("/api/hk1347/news/refresh")
    def refresh_hk1347_news() -> dict:
        rep = orch.run_hk1347_news_radar(force_refresh=True)
        return rep.model_dump(mode="json")

    @app.get("/api/limit-up")
    def get_limit_up(auto_persist: bool = True) -> dict:
        res = orch.run_limit_up_analysis(force_refresh=False, auto_persist=auto_persist)
        return res.model_dump(mode="json")

    @app.post("/api/limit-up/refresh")
    def refresh_limit_up(auto_persist: bool = True) -> dict:
        res = orch.run_limit_up_analysis(force_refresh=True, auto_persist=auto_persist)
        return res.model_dump(mode="json")

    @app.get("/api/limit-up/review")
    def get_limit_up_review() -> dict:
        cached = orch.limit_up_review_analyzer.load_latest_review_report()
        if cached is not None:
            return cached
        rep = orch.run_limit_up_review(auto_calibrate=False, force_refresh=False)
        return rep.model_dump(mode="json")

    @app.post("/api/limit-up/review")
    def trigger_limit_up_review(
        snapshot_id: str | None = None,
        auto_calibrate: bool = True,
        force_refresh: bool = False,
    ) -> dict:
        rep = orch.run_limit_up_review(
            snapshot_id=snapshot_id,
            auto_calibrate=auto_calibrate,
            force_refresh=force_refresh,
        )
        return rep.model_dump(mode="json")

    @app.get("/api/limit-up/strategy")
    def get_limit_up_strategy() -> dict:
        return orch.limit_up_strategy_manager.get_state().model_dump(mode="json")

    @app.post("/api/limit-up/strategy/update")
    def update_limit_up_strategy() -> dict:
        state = orch.calibrate_limit_up_strategy(force=True, trigger="手动点击策略自校准")
        dash = orch.run_limit_up_analysis(force_refresh=False, auto_persist=True)
        return {
            "strategy": state.model_dump(mode="json"),
            "dashboard": dash.model_dump(mode="json"),
        }

    @app.post("/api/limit-up/strategy/reset")
    def reset_limit_up_strategy() -> dict:
        state = orch.reset_limit_up_strategy()
        dash = orch.run_limit_up_analysis(force_refresh=False, auto_persist=True)
        return {
            "strategy": state.model_dump(mode="json"),
            "dashboard": dash.model_dump(mode="json"),
        }

    @app.post("/api/limit-up/strategy/toggle")
    def toggle_limit_up_strategy_auto_update(enabled: bool = True) -> dict:
        state = orch.set_limit_up_strategy_auto_update(enabled=enabled)
        return state.model_dump(mode="json")

    @app.get("/api/limit-up/snapshots")
    def list_limit_up_snapshots() -> dict:
        return orch.limit_up_store.list_snapshots()

    @app.get("/api/limit-up/snapshots/detail")
    def get_limit_up_snapshot_detail(snapshot_id: str | None = None) -> dict:
        return orch.limit_up_store.get_snapshot_detail(snapshot_id=snapshot_id)

    @app.post("/api/limit-up/snapshots/save")
    def save_limit_up_snapshot_api(
        note: str = "",
        force_refresh: bool = False,
    ) -> dict:
        return orch.save_limit_up_snapshot(note=note, force_refresh=force_refresh)

    @app.post("/api/limit-up/snapshots/verify")
    def verify_limit_up_snapshot_api(snapshot_id: str | None = None) -> dict:
        return orch.verify_limit_up_snapshot(snapshot_id=snapshot_id)

    @app.delete("/api/limit-up/snapshots/{snapshot_id}")
    def delete_limit_up_snapshot_api(snapshot_id: str) -> dict:
        res = orch.limit_up_store.delete_snapshot(snapshot_id)
        res["snapshots_overview"] = orch.limit_up_store.list_snapshots()
        return res

    @app.get("/api/limit-up/snapshots/export.csv")
    def export_limit_up_snapshot_csv(snapshot_id: str | None = None) -> Response:
        fname, csv_text = orch.limit_up_store.export_snapshot_csv(snapshot_id=snapshot_id)
        return Response(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )

    @app.get("/api/analytics/summary")
    def get_analytics_summary(scope: str = "ALL", include_replay: bool = True) -> dict:
        return orch.decision_store.compute_regression_and_review_summary(
            scope=scope.upper(),
            include_replay=include_replay,
        )

    @app.get("/api/analytics/decisions")
    def get_analytics_decisions(
        scope: str = "ALL",
        tier: str = "ALL",
        symbol: str | None = None,
        include_replay: bool = True,
        limit: int = 120,
    ) -> list[dict]:
        return orch.decision_store.query_decisions(
            scope=scope.upper(),
            tier=tier.upper(),
            symbol=symbol,
            include_replay=include_replay,
            limit=limit,
        )

    @app.post("/api/analytics/backfill")
    def trigger_analytics_backfill(days: int = 10, scope: str = "ALL") -> dict:
        reconcile_info = orch.backfill_historical_decisions(
            sample_days=max(0, min(days, 30)),
            target_date=date.today(),
        )
        summary = orch.decision_store.compute_regression_and_review_summary(
            scope=scope.upper(),
            include_replay=True,
        )
        return {
            "backfill": reconcile_info,
            "summary": summary,
        }

    @app.get("/api/analytics/export.csv")
    def export_analytics_csv(
        dataset: str = "decisions",
        scope: str = "ALL",
        include_replay: bool = True,
    ) -> Response:
        csv_text = orch.decision_store.export_csv_text(
            dataset=dataset,
            scope=scope.upper(),
            include_replay=include_replay,
        )
        fname = f"quant_ah_{dataset}_{scope.lower()}_{date.today().isoformat()}.csv"
        return Response(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )

    @app.get("/api/storage/overview")
    def get_storage_overview() -> dict:
        return orch.data_cleaner.get_storage_overview().model_dump(mode="json")

    @app.post("/api/storage/cleanup/preview")
    def preview_storage_cleanup(payload: StorageCleanupPayload) -> dict:
        return orch.data_cleaner.run_cleanup(
            cutoff_date=payload.cutoff_date,
            categories=payload.categories or None,
            dry_run=True,
        ).model_dump(mode="json")

    @app.post("/api/storage/cleanup/execute")
    def execute_storage_cleanup(payload: StorageCleanupPayload) -> dict:
        res = orch.data_cleaner.run_cleanup(
            cutoff_date=payload.cutoff_date,
            categories=payload.categories or None,
            dry_run=False,
        )
        return res.model_dump(mode="json")

    @app.get("/api/signals")
    def list_signals() -> list[dict]:
        return [s.model_dump(mode="json") for s in orch.state_store.get_recent_signals(limit=30)]

    @app.get("/api/positions")
    def list_positions() -> list[dict]:
        return [p.model_dump(mode="json") for p in orch.state_store.get_open_shadow_positions()]

    @app.get("/api/a-hype")
    def get_a_hype_screen(
        min_turnover_yi: float = 3.0,
        recent_zt_only: bool = True,
        lookback_zt_days: int = 12,
    ) -> dict:
        res = orch.run_a_hype_screen(
            force_refresh=False,
            min_turnover_yi=min_turnover_yi,
            recent_zt_only=recent_zt_only,
            lookback_zt_days=lookback_zt_days,
        )
        return res.model_dump(mode="json")

    @app.post("/api/a-hype/refresh")
    def refresh_a_hype_screen(
        min_turnover_yi: float = 3.0,
        recent_zt_only: bool = True,
        lookback_zt_days: int = 12,
    ) -> dict:
        res = orch.run_a_hype_screen(
            force_refresh=True,
            min_turnover_yi=min_turnover_yi,
            recent_zt_only=recent_zt_only,
            lookback_zt_days=lookback_zt_days,
        )
        return res.model_dump(mode="json")

    @app.get("/api/a-hype/watchlist")
    def get_a_hype_watchlist() -> dict:
        items = orch.a_hype_watchlist_store.list_items()
        return {
            "count": len(items),
            "items": [it.model_dump(mode="json") for it in items],
        }

    @app.post("/api/a-hype/watchlist")
    def add_a_hype_watchlist(payload: AHypeWatchPayload) -> dict:
        try:
            item = orch.a_hype_watchlist_store.add_symbol(
                raw_symbol=payload.symbol,
                name=payload.name,
                sector=payload.sector,
                hype_tag=payload.hype_tag,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        orch.a_hype_screener.invalidate_cache()
        return {
            "saved": item.model_dump(mode="json"),
            "items": [it.model_dump(mode="json") for it in orch.a_hype_watchlist_store.list_items()],
        }

    @app.delete("/api/a-hype/watchlist/{symbol}")
    def delete_a_hype_watchlist(symbol: str) -> dict:
        removed = orch.a_hype_watchlist_store.remove_symbol(symbol)
        if not removed:
            raise HTTPException(status_code=404, detail=f"未找到自选代码: {symbol}")
        orch.a_hype_screener.invalidate_cache()
        return {
            "deleted": symbol,
            "items": [it.model_dump(mode="json") for it in orch.a_hype_watchlist_store.list_items()],
        }

    @app.get("/")
    def index_page():
        return FileResponse(WEB_DIR / "index.html")

    @app.get("/a-hype")
    def a_hype_page():
        return FileResponse(WEB_DIR / "a_hype.html")

    @app.get("/hk1347")
    def hk1347_page():
        return FileResponse(WEB_DIR / "hk1347.html")

    @app.get("/us-short")
    def us_short_page():
        return FileResponse(WEB_DIR / "us_short.html")

    @app.get("/us-short/universe")
    def us_short_universe_page():
        return FileResponse(WEB_DIR / "us_short_universe.html")

    @app.get("/storage")
    def storage_cleanup_page():
        return FileResponse(WEB_DIR / "storage.html")

    if WEB_DIR.exists():
        app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")

    return app
