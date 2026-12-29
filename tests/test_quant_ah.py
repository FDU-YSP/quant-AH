from __future__ import annotations

from datetime import date, datetime, time
from pathlib import Path
from fastapi.testclient import TestClient

from quant_ah.analytics.nlp_news.funnel import NewsEventFunnel
from quant_ah.api.server import create_app
from quant_ah.core.calendar import TradingCalendar
from quant_ah.core.config import load_settings
from quant_ah.core.market_rules import MarketRuleEngine
from quant_ah.core.models import (
    AssetType,
    BoardType,
    MarketType,
    NewsEvent,
    PositionState,
    SecurityInfo,
    SignalAction,
)
from quant_ah.data.news_provider import NewsAnnouncementProvider
from quant_ah.data.universe import SecurityMaster
from quant_ah.workflows.scheduler import QuantWorkflowOrchestrator


def test_dual_market_close_plus_30m_calendar_rules() -> None:
    cal = TradingCalendar(post_market_delay_minutes=30)

    # 1. Normal Friday joint A+H trading day -> Stage1 15:30, Final 16:40
    joint_sched = cal.get_review_schedule(date(2026, 11, 27))
    assert joint_sched.should_run_review is True
    assert joint_sched.scenario == "JOINT_TRADING_DAY"
    assert joint_sched.stage1_a_snapshot_time == "15:30"
    assert joint_sched.final_review_trigger_time == "16:40"

    # 2. HK Christmas Day (2026-12-25 Friday): A-share open, HK closed -> Final review at 15:30!
    a_only_sched = cal.get_review_schedule(date(2026, 12, 25))
    assert a_only_sched.a_open is True
    assert a_only_sched.hk_open is False
    assert a_only_sched.scenario == "A_SHARE_ONLY"
    assert a_only_sched.final_review_trigger_time == "15:30"

    # 3. Mainland National Day Holiday (2026-10-02 Friday): A-share closed, HK open -> 16:40!
    hk_only_sched = cal.get_review_schedule(date(2026, 10, 2))
    assert hk_only_sched.a_open is False
    assert hk_only_sched.hk_open is True
    assert hk_only_sched.scenario == "HK_FULL_DAY_ONLY"
    assert hk_only_sched.final_review_trigger_time == "16:40"

    # 4. HK Christmas Eve half-day check (Dec 24)
    eve_sched = cal.get_review_schedule(date(2026, 12, 24))
    assert eve_sched.hk_half_day is True
    assert eve_sched.scenario == "JOINT_HK_HALF_DAY"
    assert eve_sched.final_review_trigger_time == "15:30"

    # 5. Weekend closed -> skip review
    wknd_sched = cal.get_review_schedule(date(2026, 11, 28))
    assert wknd_sched.should_run_review is False
    assert wknd_sched.final_review_trigger_time is None


def test_market_rules_spread_fees_and_traps() -> None:
    settings = load_settings()
    rules = MarketRuleEngine(settings)

    # HKEX spread table tick sizes
    assert rules.get_tick_size(MarketType.H_SHARE, 8.50) == 0.01
    assert rules.get_tick_size(MarketType.H_SHARE, 36.35) == 0.05
    assert rules.get_tick_size(MarketType.H_SHARE, 412.0) == 0.20

    # HK round-trip cost (bidirectional 0.1% stamp duty + spread) > A-share round-trip cost
    a_cost = rules.estimate_round_trip_cost_pct(MarketType.A_SHARE, 36.0)
    h_cost = rules.estimate_round_trip_cost_pct(MarketType.H_SHARE, 36.0)
    assert h_cost > a_cost
    assert h_cost >= 0.25

    # Penny stock & ST stock hard filter
    penny = SecurityInfo(symbol="08999.HK", name="仙股示例", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN)
    ok_penny, _ = rules.passes_universe_filter(penny, latest_price=0.45, avg_turnover_20d=8e7)
    assert ok_penny is False

    st_sec = SecurityInfo(symbol="600999.SH", name="*ST示例", market=MarketType.A_SHARE, is_st=True)
    ok_st, _ = rules.passes_universe_filter(st_sec, latest_price=5.0, avg_turnover_20d=2e8)
    assert ok_st is False

    # A-share 10% mainboard & 20% STAR/ChiNext limit-up detection
    main_sec = SecurityInfo(symbol="600036.SH", name="招商银行", market=MarketType.A_SHARE, board=BoardType.MAIN)
    star_sec = SecurityInfo(symbol="688981.SH", name="中芯国际", market=MarketType.A_SHARE, board=BoardType.STAR_CHINEXT)
    assert rules.is_limit_up_locked(main_sec, 11.00, 10.00) is True
    assert rules.is_limit_up_locked(star_sec, 11.00, 10.00) is False
    assert rules.is_limit_up_locked(star_sec, 12.00, 10.00) is True


def test_news_pit_cutoff_dedup_and_veto_minefield() -> None:
    settings = load_settings()
    univ = SecurityMaster(include_synthetic_traps=True)
    prov = NewsAnnouncementProvider(univ, prefer_live=False)
    funnel = NewsEventFunnel(settings)
    d = date(2026, 11, 27)

    # At 14:30 intraday, 17:30 post-market Shenhua dividend news MUST NOT leak!
    intraday_events = prov.fetch_events_as_of(datetime.combine(d, time(14, 30, 0)))
    assert all("01088.HK" not in ev.symbols for ev in intraday_events)

    # Duplicate media repost on CMB (10:05 vs 10:14) must be deduplicated into 1 event
    analyzed = funnel.analyze_events(intraday_events)
    cmb_events = [ev for ev in analyzed if "03968.HK" in ev.symbols]
    assert len(cmb_events) == 1
    assert cmb_events[0].sentiment_score > 0.3

    # HKEX discounted share placement triggers immediate Veto Risk!
    score_2269, veto_2269, _ = funnel.aggregate_symbol_news("02269.HK", analyzed)
    assert veto_2269 is True
    assert score_2269 == 0.0

    # At 18:00 post-market review, 17:30 announcement becomes visible for tomorrow's watchlist
    eod_events = prov.fetch_events_as_of(datetime.combine(d, time(18, 0, 0)))
    assert any("01088.HK" in ev.symbols for ev in eod_events)


def test_closed_loop_scan_t1_unlock_review_and_api(tmp_path: Path) -> None:
    orch = QuantWorkflowOrchestrator(
        prefer_live_data=False,
        db_path=tmp_path / "state.db",
        parquet_dir=tmp_path / "parquet",
        reports_dir=tmp_path / "reports",
    )
    target_day = date(2026, 11, 27)

    # 1. Intraday scan emits signals (both BUY and 02269.HK RISK_EXIT)
    sigs = orch.run_intraday_scan(
        as_of=datetime.combine(target_day, time(14, 30, 0)),
        notify=False,
        bypass_cooldown=True,
    )
    assert len(sigs) >= 3
    assert any(s.action in (SignalAction.BUY, SignalAction.STRONG_BUY) for s in sigs)
    assert any(s.symbol == "02269.HK" and s.action == SignalAction.RISK_EXIT for s in sigs)

    # Verify A-share positions start as LOCKED_T0 on entry day
    open_before = orch.state_store.get_open_shadow_positions()
    a_positions_before = [p for p in open_before if p.market == MarketType.A_SHARE]
    assert len(a_positions_before) >= 1
    assert all(p.state == PositionState.LOCKED_T0 for p in a_positions_before)

    # 2. Run Close+30m Post-Market Review
    rep = orch.run_post_market_review(target_date=target_day, notify=False)
    assert rep is not None
    assert rep.scheduled_trigger_time == "16:40"
    assert len(rep.audits) == len(sigs)
    assert len(rep.tomorrow_watchlist) >= 3
    assert (tmp_path / "reports" / "2026-11-27_review.md").exists()

    # Verify A-share LOCKED_T0 positions automatically unlocked to TRADABLE_T1 after EOD review!
    open_after = orch.state_store.get_open_shadow_positions()
    a_positions_after = [p for p in open_after if p.market == MarketType.A_SHARE]
    assert all(p.state == PositionState.TRADABLE_T1 for p in a_positions_after)
    assert orch.state_store.count_news_fingerprints() >= 3

    # Verify 08:45 Pre-Market Morning Brief uses persisted watchlist, regime, and open positions
    brief = orch.run_pre_market_brief(target_date=date(2026, 11, 30), notify=False)
    assert "08:45 盘前双市场策略早报" in brief
    assert "重点突破观察池" in brief

    # Verify Shadow Portfolio Take-Profit (SignalAction.SELL) closes TRADABLE_T1 position when target hit
    tradable_pos = open_after[0]
    lowered_target = tradable_pos.model_copy(update={"target_price": tradable_pos.current_price * 0.98})
    orch.state_store.upsert_shadow_position(lowered_target)
    next_sigs = orch.run_intraday_scan(
        as_of=datetime.combine(date(2026, 11, 30), time(10, 30, 0)),
        notify=False,
        bypass_cooldown=True,
    )
    assert any(
        s.symbol == tradable_pos.symbol and s.action == SignalAction.SELL and s.source_strategy == "TAKE_PROFIT"
        for s in next_sigs
    )

    # Verify HK-only holiday review includes post-holiday A-share mapping note
    hk_rep = orch.run_post_market_review(target_date=date(2026, 10, 2), notify=False)
    assert hk_rep is not None
    assert hk_rep.trigger_scenario == "HK_FULL_DAY_ONLY"
    assert "假期港股对节后A股开盘映射预判" in hk_rep.markdown_text

    # 3. Backtester runs cleanly with positive trade count & equity curve
    bt = orch.run_backtest(target_date=target_day, holding_days=5)
    assert bt.total_trades > 0
    assert len(bt.equity_curve) >= 2

    # 4. FastAPI showcase & live API endpoints respond properly
    client = TestClient(create_app(orch))
    r_index = client.get("/")
    assert r_index.status_code == 200
    assert "Quant-AH" in r_index.text

    r_dash = client.get("/api/dashboard")
    assert r_dash.status_code == 200
    dash = r_dash.json()
    assert dash["universe_count"] >= 80
    assert dash["stock_count"] == 66
    assert dash["etf_count"] == 18
    assert len(dash["sectors"]) == 12
    assert len(dash["focus_sectors"]) >= 1
    assert len(dash["stock_recommendations"]) >= 60
    assert len(dash["etf_recommendations"]) == 18
    assert len(dash["quotes"]) >= 10
    assert len(dash["audits"]) >= 1
    assert len(dash["ah_premium_series"]) == 20
    assert len(dash["equity_series"]) >= 2

    r_mb = client.post("/api/morning-brief")
    assert r_mb.status_code == 200
    assert "08:45" in r_mb.json()["markdown"]

    # 5. Live daemon APScheduler job registration check (08:45 brief + intraday + Close+30m dispatcher)
    sched = orch.build_scheduler()
    job_ids = {j.id for j in sched.get_jobs()}
    assert {"pre_market_morning_brief", "intraday_scan", "dynamic_close_plus_30m_dispatcher"} <= job_ids


def test_default_live_mode_and_realtime_quotes(tmp_path: Path) -> None:
    live_orch = QuantWorkflowOrchestrator(
        db_path=tmp_path / "live_state.db",
        parquet_dir=tmp_path / "live_parquet",
        reports_dir=tmp_path / "live_reports",
    )
    assert live_orch.prefer_live_data is True
    assert live_orch.universe.get("08999.HK") is None
    assert live_orch.universe.get("00981.HK") is not None
    assert live_orch.universe.get("688981.SH") is not None

    quotes = live_orch.market_provider.fetch_realtime_quotes(["00981.HK", "688981.SH", "600036.SH", "588200.SH"])
    if quotes:
        assert quotes["00981.HK"]["last"] > 35.0
        assert quotes["688981.SH"]["last"] > 80.0
        assert quotes["600036.SH"]["last"] > 25.0
        assert quotes["588200.SH"]["last"] > 0.5


def test_full_sector_rotation_stock_pricing_and_etf_analysis(tmp_path: Path) -> None:
    settings = load_settings()
    rules = MarketRuleEngine(settings)
    orch = QuantWorkflowOrchestrator(
        prefer_live_data=False,
        db_path=tmp_path / "sector_etf.db",
        parquet_dir=tmp_path / "sector_parquet",
        reports_dir=tmp_path / "sector_reports",
    )

    # 1. Verify ETF microstructure: 0.001 CNY tick, 0% stamp duty, 20% STAR ETF limit, T+0 flag
    star_etf = orch.universe.get("588200.SH")
    hk_tech_etf = orch.universe.get("513180.SH")
    a_stock = orch.universe.get("600036.SH")
    assert star_etf is not None and star_etf.asset_type == AssetType.ETF
    assert hk_tech_etf is not None and hk_tech_etf.t0_tradable is True
    assert a_stock is not None

    assert rules.get_tick_size(star_etf.market, 2.587, asset_type=star_etf.asset_type) == 0.001
    assert rules.round_security_price(star_etf, 2.5876) == 2.588
    assert rules.estimate_round_trip_cost_pct(
        star_etf.market, 2.588, asset_type=star_etf.asset_type
    ) < rules.estimate_round_trip_cost_pct(a_stock.market, 42.0, asset_type=a_stock.asset_type)
    assert rules.is_limit_up_locked(star_etf, 2.20, 2.00) is False
    assert rules.is_limit_up_locked(star_etf, 2.40, 2.00) is True

    # 2. Verify 12-sector overview + stock buy/sell prices + 18 ETF recommendations
    scan = orch.run_full_market_analysis(as_of=datetime(2026, 11, 27, 14, 30, 0))
    assert len(scan.sectors) == 12
    assert len(scan.focus_sectors) >= 1
    assert len(scan.stock_recommendations) >= 60
    assert len(scan.etf_recommendations) == 18

    for rec in scan.stock_recommendations + scan.etf_recommendations:
        assert rec.ideal_buy_price > 0
        assert rec.buy_zone_low <= rec.buy_zone_high
        assert rec.sell_target_price > 0
        assert rec.stop_loss_price > 0

    assert any(r.tier in ("STRONG_BUY", "BUY") for r in scan.stock_recommendations)
    assert any(r.tier in ("STRONG_BUY", "BUY") for r in scan.etf_recommendations)


def test_dedicated_us_market_module_and_api(tmp_path: Path) -> None:
    settings = load_settings()
    orch = QuantWorkflowOrchestrator(
        settings=settings,
        prefer_live_data=False,
        db_path=tmp_path / "us_state.db",
        parquet_dir=tmp_path / "us_parquet",
        reports_dir=tmp_path / "us_reports",
    )

    # 1. Independent US Universe & Microstructure Rules
    assert len(orch.us_universe.stocks()) == 38
    assert len(orch.us_universe.etfs()) == 6
    assert len(orch.us_universe.sectors_map()) == 8
    assert len(orch.us_universe.adr_hk_pairs()) == 5

    assert orch.us_rules.get_tick_size(150.49) == 0.01
    assert orch.us_rules.get_tick_size(0.65) == 0.0001
    assert orch.us_rules.round_price(150.494) == 150.49
    assert 1.5 <= orch.us_rules.estimate_round_trip_cost_bps(150.0) <= 15.0
    assert orch.us_rules.estimate_one_way_cost_pct(150.0, is_sell=True) > orch.us_rules.estimate_one_way_cost_pct(
        150.0, is_sell=False
    )

    # Verify EDT (Summer) vs EST (Winter) session status from Beijing time
    edt_reg, _, edt_mode = orch.us_rules.get_session_status(datetime(2026, 7, 15, 22, 0, 0))
    assert edt_reg == "REGULAR"
    assert "EDT" in edt_mode

    est_pre, _, est_mode = orch.us_rules.get_session_status(datetime(2026, 11, 27, 22, 0, 0))
    assert est_pre == "PRE_MARKET"
    assert "EST" in est_mode

    est_reg, _, _ = orch.us_rules.get_session_status(datetime(2026, 11, 27, 23, 0, 0))
    assert est_reg == "REGULAR"

    # 2. Independent US Quant Engine Calculation
    us_res = orch.run_us_market_analysis(as_of=datetime(2026, 11, 27, 23, 15, 0), force_refresh=True)
    assert us_res.overview.stock_count == 38
    assert us_res.overview.etf_count == 6
    assert us_res.overview.sector_count == 8
    assert len(us_res.sectors) == 8
    assert len(us_res.stock_recommendations) == 38
    assert len(us_res.etf_recommendations) == 6
    assert len(us_res.adr_parities) == 5
    assert len(us_res.relative_curves["strategy_nav"]) == 20

    for rec in us_res.stock_recommendations + us_res.etf_recommendations:
        assert rec.currency == "USD"
        assert rec.ideal_buy_price > 0
        assert rec.buy_zone_low <= rec.buy_zone_high
        assert rec.sell_target_price > 0
        assert rec.stop_loss_price > 0

    # 3. FastAPI US Endpoints & Frontend Module Presence
    client = TestClient(create_app(orch))
    r_html = client.get("/")
    assert r_html.status_code == 200
    assert "view-us-trading" in r_html.text
    assert "美股独立量化模块" in r_html.text

    r_dash = client.get("/api/dashboard")
    assert r_dash.status_code == 200
    assert r_dash.json()["us_stock_count"] == 38
    assert r_dash.json()["us_etf_count"] == 6
    assert r_dash.json()["us_sector_count"] == 8

    r_us = client.get("/api/us-market")
    assert r_us.status_code == 200
    us_json = r_us.json()
    assert len(us_json["stock_recommendations"]) == 38
    assert len(us_json["etf_recommendations"]) == 6
    assert len(us_json["sectors"]) == 8
    assert len(us_json["adr_parities"]) == 5

    r_us_scan = client.post("/api/us-scan")
    assert r_us_scan.status_code == 200
    assert r_us_scan.json()["overview"]["stock_count"] == 38


def test_decision_persistence_duckdb_backfill_and_regression(tmp_path: Path) -> None:
    orch = QuantWorkflowOrchestrator(
        prefer_live_data=False,
        db_path=tmp_path / "ana_state.db",
        parquet_dir=tmp_path / "ana_parquet",
        reports_dir=tmp_path / "ana_reports",
        analytics_dir=tmp_path / "ana_warehouse",
    )
    t0 = datetime(2026, 11, 27, 10, 15, 0)

    # 1. Initial A+H and US scans automatically persist columnar Parquet snapshots
    orch.run_full_market_analysis(as_of=t0, trigger_source="dashboard_refresh", persist=True)
    orch.run_us_market_analysis(as_of=datetime(2026, 11, 27, 23, 0, 0), force_refresh=True)

    assert orch.decision_store.decisions_file.exists()
    assert orch.decision_store.sectors_file.exists()
    assert orch.decision_store.adr_file.exists()
    assert orch.parquet_store.us_bars_file.exists()

    sum_initial = orch.decision_store.compute_regression_and_review_summary()
    assert sum_initial["storage"]["live_batches"] == 2
    assert sum_initial["storage"]["live_rows"] >= 120  # ~84 AH + 44 US

    # 2. Smart refresh deduplication: identical passive refresh 15s later is skipped; manual_scan forces new batch
    orch.run_full_market_analysis(
        as_of=datetime(2026, 11, 27, 10, 15, 15),
        trigger_source="dashboard_refresh",
        persist=True,
    )
    assert orch.decision_store.compute_regression_and_review_summary()["storage"]["live_batches"] == 2

    orch.run_full_market_analysis(
        as_of=datetime(2026, 11, 27, 14, 45, 0),
        rt_quotes={"688981.SH": {"last": 108.50, "pct_chg": 4.2}},
        trigger_source="manual_scan",
        persist=True,
        force_persist=True,
    )
    sum_after_manual = orch.decision_store.compute_regression_and_review_summary()
    assert sum_after_manual["storage"]["live_batches"] == 3
    assert len(sum_after_manual["intraday_drifts"]) >= 1

    # 3. DuckDB SQL view integration over local Parquet files
    con = orch.decision_store.connect_duckdb(orch.parquet_store)
    try:
        cnt = con.execute("SELECT COUNT(*) FROM decision_snapshots").fetchone()[0]
        assert cnt == sum_after_manual["storage"]["total_rows"]
    finally:
        con.close()

    # 4. Point-in-Time historical decision replay & T+1/T+3/T+5 forward-return + OLS/RankIC regression
    bf_res = orch.backfill_historical_decisions(sample_days=6, target_date=date(2026, 11, 27))
    assert bf_res["ah_replay_batches_added"] >= 4
    assert bf_res["us_replay_batches_added"] >= 4
    assert bf_res["outcomes_reconciled_rows"] >= 400

    sum_reg = orch.decision_store.compute_regression_and_review_summary(scope="ALL", include_replay=True)
    assert sum_reg["regression"]["ready"] is True
    assert sum_reg["regression"]["target_col"] == "fwd_ret_5d_pct"
    assert sum_reg["regression"]["sample_count"] >= 400
    assert len(sum_reg["regression"]["factors"]) == 5
    assert len(sum_reg["tier_scorecard"]) >= 3

    # 5. FastAPI Analytics Endpoints & UTF-8 CSV Export
    client = TestClient(create_app(orch))
    r_sum = client.get("/api/analytics/summary?scope=ALL&include_replay=true")
    assert r_sum.status_code == 200
    assert r_sum.json()["regression"]["ready"] is True

    r_rows = client.get("/api/analytics/decisions?scope=US&tier=ACTIONABLE_BUY&limit=20")
    assert r_rows.status_code == 200
    rows_json = r_rows.json()
    assert len(rows_json) >= 1
    assert all(r["market_scope"] == "US" for r in rows_json)

    r_csv = client.get("/api/analytics/export.csv?dataset=decisions&scope=ALL")
    assert r_csv.status_code == 200
    assert "snapshot_id,batch_id,snapshot_ts" in r_csv.text
    assert "fwd_ret_5d_pct" in r_csv.text


def test_parquet_store_concurrent_write_and_corruption_recovery(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor
    import pandas as pd
    from quant_ah.data.storage import MarketParquetStore

    store = MarketParquetStore(parquet_dir=tmp_path / "parquet_guard")

    # 1. Self-heal from corrupted Parquet file on both load and save
    store.bars_file.write_bytes(b"corrupted-not-a-parquet-file")
    assert store.load_bars().empty
    assert not store.bars_file.exists()

    store.bars_file.write_bytes(b"corrupted-again")
    sample_df = pd.DataFrame(
        [
            {
                "symbol": "600036.SH",
                "timestamp": "2026-11-27",
                "open": 42.0,
                "high": 42.8,
                "low": 41.8,
                "close": 42.5,
                "prev_close": 42.0,
                "volume": 1000000.0,
                "turnover": 42500000.0,
            }
        ]
    )
    store.save_bars(sample_df)
    loaded = store.load_bars()
    assert len(loaded) == 1
    assert loaded.iloc[0]["symbol"] == "600036.SH"

    # 2. Thread-safe concurrent writes and reads without Thrift corruption
    def _worker(idx: int) -> int:
        df_i = sample_df.copy()
        df_i["symbol"] = f"6000{idx:02d}.SH"
        store.save_bars(df_i)
        return len(store.load_bars())

    with ThreadPoolExecutor(max_workers=8) as pool:
        counts = list(pool.map(_worker, range(16)))
    assert all(c >= 1 for c in counts)
    assert len(store.load_bars()) == 17


def test_hk1347_standalone_engine_tick_alignment_and_api(tmp_path: Path) -> None:
    orch = QuantWorkflowOrchestrator(
        prefer_live_data=False,
        db_path=tmp_path / "hk1347_state.db",
        parquet_dir=tmp_path / "hk1347_parquet",
        reports_dir=tmp_path / "hk1347_reports",
        analytics_dir=tmp_path / "hk1347_warehouse",
    )
    rules = MarketRuleEngine(load_settings())
    as_of = datetime(2026, 11, 27, 14, 15, 0)

    res = orch.run_hk1347_analysis(as_of=as_of, force_refresh=True).model_dump(mode="json")
    assert res["quote"]["symbol"] == "01347.HK"
    assert res["quote"]["lot_size"] == 1000
    assert res["quote"]["last"] > 0
    assert res["quote"]["lot_cost_hkd"] == round(res["quote"]["last"] * 1000, 2)
    assert res["peer_linkage"]["a_symbol"] == "688347.SH"
    assert len(res["daily_bars"]) >= 25
    assert len(res["intraday_series"]) >= 20

    plan = res["action_plan"]
    assert len(plan["buy_levels"]) == 4
    assert len(plan["sell_levels"]) == 4

    # Every recommended HKD price level must adhere strictly to HKEX Spread Table
    all_prices = [
        plan["ideal_buy_price"],
        plan["aggressive_buy_price"],
        plan["deep_value_buy_price"],
        plan["breakout_buy_price"],
        plan["intraday_t0_sell_price"],
        plan["sell_target_1_price"],
        plan["sell_target_2_price"],
        plan["stop_loss_price"],
    ]
    sec_h = orch.universe.get("01347.HK")
    assert sec_h is not None
    for px in all_prices:
        assert px > 0
        tick = rules.get_tick_size(MarketType.H_SHARE, px)
        assert tick > 0
        assert abs(rules.round_security_price(sec_h, px) - px) < 1e-6

    # Monotonic ordering of buy & sell ladders
    assert plan["stop_loss_price"] < plan["deep_value_buy_price"] < plan["ideal_buy_price"] <= plan["aggressive_buy_price"]
    assert plan["intraday_t0_sell_price"] < plan["sell_target_1_price"] < plan["sell_target_2_price"]

    # Simulated / override price dynamically shifts buy and sell levels
    override_res = orch.run_hk1347_analysis(as_of=as_of, force_refresh=True, override_price=72.50).model_dump(mode="json")
    assert override_res["quote"]["last"] == 72.50
    assert override_res["quote"]["data_mode"] == "SIMULATED_PRICE_OVERRIDE"
    assert override_res["action_plan"]["ideal_buy_price"] < 72.50
    assert override_res["action_plan"]["sell_target_1_price"] > 72.50
    assert override_res["action_plan"]["ideal_buy_price"] != plan["ideal_buy_price"]

    # Standalone Web page & FastAPI routes
    client = TestClient(create_app(orch))
    r_api = client.get("/api/hk1347")
    assert r_api.status_code == 200
    assert r_api.json()["quote"]["symbol"] == "01347.HK"

    r_refresh = client.post("/api/hk1347/refresh?override_price=88.25")
    assert r_refresh.status_code == 200
    assert r_refresh.json()["quote"]["last"] == 88.25
    assert r_refresh.json()["action_plan"]["sell_target_1_price"] > 88.25

    r_page = client.get("/hk1347")
    assert r_page.status_code == 200
    assert "01347.HK" in r_page.text
    assert "hk1347.js" in r_page.text
    assert "hkAlertModalOverlay" in r_page.text
    assert "watchBuyInput" in r_page.text
    assert "watchSellInput" in r_page.text

    r_index = client.get("/")
    assert r_index.status_code == 200
    assert "hk1347.html" in r_index.text


def test_a_share_limit_up_sector_grouping_and_continuation_strategy(tmp_path: Path) -> None:
    orch = QuantWorkflowOrchestrator(
        prefer_live_data=False,
        db_path=tmp_path / "zt_state.db",
        parquet_dir=tmp_path / "zt_parquet",
        reports_dir=tmp_path / "zt_reports",
    )

    res = orch.run_limit_up_analysis(force_refresh=True)
    payload = res.model_dump(mode="json")

    # 1. Verify 30-minute default auto-refresh & sector grouping completeness
    assert payload["auto_refresh_seconds"] == 1800
    assert payload["total_sealed_count"] == 5
    assert len(payload["sectors"]) == 3
    assert len(payload["strategy_pillars"]) == 6

    grouped_total = sum(g["sealed_count"] for g in payload["sectors"])
    assert grouped_total == payload["total_sealed_count"]

    # Semiconductor sector has 2 sealed stocks in offline fixture
    semi_groups = [g for g in payload["sectors"] if g["sector"] == "半导体"]
    assert len(semi_groups) == 1
    assert semi_groups[0]["sealed_count"] == 2

    # 2. Verify 6-factor continuation strategy separates true leaders from late/high-turnover traps
    by_sym = {
        s["symbol"]: s
        for g in payload["sectors"]
        for s in g["stocks"]
    }
    assert "300474.SZ" in by_sym
    assert "600860.SH" in by_sym

    leader = by_sym["300474.SZ"]
    trap = by_sym["600860.SH"]
    assert leader["tier"] == "HIGH_PROB_SURGE"
    assert leader["continuation_score"] >= 77.0
    assert leader["next_day_up_prob_pct"] > trap["next_day_up_prob_pct"]
    assert leader["limit_pct_rule"] == 20

    # Late sneak seal (14:38) + >31% turnover + 3 breaks must be vetoed into TRAP_CAUTION
    assert trap["tier"] == "TRAP_CAUTION"
    assert trap["continuation_score"] < 53.0
    assert len(trap["risk_flags"]) >= 2

    # 3. Verify FastAPI endpoints and Frontend Workspace markup
    client = TestClient(create_app(orch))
    r_zt = client.get("/api/limit-up")
    assert r_zt.status_code == 200
    assert r_zt.json()["total_sealed_count"] == payload["total_sealed_count"]

    r_zt_refresh = client.post("/api/limit-up/refresh")
    assert r_zt_refresh.status_code == 200
    assert len(r_zt_refresh.json()["top_candidates"]) >= 1

    r_home = client.get("/")
    assert r_home.status_code == 200
    assert 'id="view-limit-up"' in r_home.text
    assert 'id="ztRefreshIntervalSelect"' in r_home.text
    assert 'id="btnManualRefreshLimitUp"' in r_home.text
    assert 'id="btnSaveLimitUpSnapshot"' in r_home.text
    assert 'id="btnVerifyLimitUpSnapshot"' in r_home.text


def test_limit_up_local_snapshot_persistence_and_t1_verification(tmp_path: Path) -> None:
    orch = QuantWorkflowOrchestrator(
        prefer_live_data=False,
        db_path=tmp_path / "zt_save_state.db",
        parquet_dir=tmp_path / "zt_save_parquet",
        reports_dir=tmp_path / "zt_save_reports",
    )
    client = TestClient(create_app(orch))

    # 1. Manual click save endpoint writes Parquet + CSV + JSON + Markdown to local disk
    r_save = client.post("/api/limit-up/snapshots/save?note=收盘封板测试")
    assert r_save.status_code == 200
    saved = r_save.json()
    snap_id = saved["snapshot_id"]
    assert saved["stock_count"] == 5
    assert saved["sector_count"] == 3
    assert saved["note"] == "收盘封板测试"

    for key in ("parquet_path", "csv_path", "json_path", "markdown_path", "batch_json_path"):
        fpath = Path(saved["files"][key])
        assert fpath.exists()
        assert fpath.stat().st_size > 0

    # 2. List & Detail endpoints return the persisted snapshot cleanly
    r_list = client.get("/api/limit-up/snapshots")
    assert r_list.status_code == 200
    assert r_list.json()["total_snapshots"] == 1
    assert r_list.json()["snapshots"][0]["snapshot_id"] == snap_id

    r_detail = client.get(f"/api/limit-up/snapshots/detail?snapshot_id={snap_id}")
    assert r_detail.status_code == 200
    det = r_detail.json()
    assert det["found"] is True
    assert det["snapshot_meta"]["verify_status"] == "PENDING_NEXT_DAY"
    assert len(det["rows"]) == 5

    # 3. Next-day T+1 verification compares predicted tiers against outcomes & updates local files
    r_verify = client.post(f"/api/limit-up/snapshots/verify?snapshot_id={snap_id}")
    assert r_verify.status_code == 200
    v_rep = r_verify.json()
    assert v_rep["found"] is True
    assert v_rep["verified"] is True
    assert v_rep["snapshot_meta"]["verify_status"] == "VERIFIED_NEXT_DAY"

    tier_map = {t["tier"]: t for t in v_rep["tier_scorecard"]}
    high_tier = tier_map["HIGH_PROB_SURGE"]
    trap_tier = tier_map["TRAP_CAUTION"]
    assert high_tier["verified_count"] >= 1
    assert trap_tier["verified_count"] >= 1
    assert high_tier["avg_close_pct"] > trap_tier["avg_close_pct"]

    # 4. CSV export contains verified T+1 columns, and delete cleans up batch
    r_csv = client.get(f"/api/limit-up/snapshots/export.csv?snapshot_id={snap_id}")
    assert r_csv.status_code == 200
    assert "次日实际开盘涨幅(%)" in r_csv.text
    assert "300474.SZ" in r_csv.text

    r_del = client.delete(f"/api/limit-up/snapshots/{snap_id}")
    assert r_del.status_code == 200
    assert r_del.json()["deleted"] is True
    assert r_del.json()["snapshots_overview"]["total_snapshots"] == 0


def test_hk1347_transient_network_timeout_never_leaks_25_95_false_stoploss(
    tmp_path: Path, monkeypatch
) -> None:
    """Regression test: 10s polling transient network failure must NEVER emit synthetic 25.95."""
    import httpx
    from datetime import datetime
    from quant_ah.core.calendar import TradingCalendar
    from quant_ah.hk1347.provider import HK1347RealtimeProvider
    from quant_ah.data.universe import SecurityMaster
    from quant_ah.data.market_provider import MarketDataProvider

    universe = SecurityMaster()
    calendar = TradingCalendar()
    mp = MarketDataProvider(universe=universe, prefer_live=False)
    provider = HK1347RealtimeProvider(
        universe=universe,
        market_provider=mp,
        calendar=calendar,
        prefer_live=True,
    )

    # Simulate a successful live tick at 78.95 HKD first
    fake_parts = ["100"] * 75
    fake_parts[1] = "华虹半导体"
    fake_parts[2] = "01347"
    fake_parts[3] = "78.950"
    fake_parts[4] = "78.400"
    fake_parts[5] = "78.500"
    fake_parts[6] = "32000000"
    fake_parts[9] = "78.900"
    fake_parts[19] = "78.950"
    fake_parts[30] = "2026/04/20 15:59:58"
    fake_parts[31] = "0.550"
    fake_parts[32] = "0.70"
    fake_parts[33] = "79.800"
    fake_parts[34] = "77.600"
    fake_parts[37] = "2518000000"
    fake_parts[43] = "2.81"
    fake_parts[73] = "78.680"
    fake_line = f'v_r_hk01347="{"~".join(fake_parts)}";'

    class _FakeResp:
        status_code = 200
        text = fake_line

    monkeypatch.setattr(httpx, "get", lambda *a, **kw: _FakeResp())
    first_bundle = provider.fetch_live_bundle(datetime(2026, 4, 20, 16, 0, 0))
    assert first_bundle["hk1347"]["last"] == 78.95
    assert first_bundle["hk1347"]["data_mode"] == "LIVE_HKEX_LV1_REALTIME"

    # Now simulate a transient network timeout on BOTH primary & backup endpoints
    def _raise_timeout(*args, **kwargs):
        raise httpx.ConnectTimeout("simulated 10s poll transient timeout")

    monkeypatch.setattr(httpx, "get", _raise_timeout)
    second_bundle = provider.fetch_live_bundle(datetime(2026, 4, 20, 16, 0, 10))
    # Must preserve cached real live 78.95 HKD instead of dropping to synthetic 25.95 HKD!
    assert second_bundle["hk1347"]["last"] == 78.95
    assert second_bundle["hk1347"]["last"] != 25.95
    assert second_bundle["hk1347"]["data_mode"] == "LIVE_HKEX_CACHED_LAST"


def test_hk1347_news_radar_classification_rules_and_api(tmp_path: Path) -> None:
    """Verify 6-rule semiconductor Bullish/Bearish classifier, stake regex, veto & sidebar API."""
    from quant_ah.hk1347.news_radar import HK1347NewsRadar

    # 1. R1 + R2 Strong Bullish direct Hua Hong news
    bull_item = HK1347NewsRadar.classify_item(
        title="华虹半导体12英寸晶圆代工产线满载涨价，高盛上调目标价并维持买入评级",
        summary="受益于功率器件与MCU订单饱满，公司季度毛利率超预期回升。",
        published_at="2026-04-20 10:15",
        source="机构研报",
        scope="RESEARCH",
    )
    assert bull_item.polarity == "BULLISH"
    assert bull_item.polarity_level == "STRONG_BULLISH"
    assert bull_item.impact_score >= 42.0
    assert any(r.startswith("R1") for r in bull_item.matched_rules)
    assert any(r.startswith("R2") for r in bull_item.matched_rules)

    # 2. R6 Institutional stake-reduction regex ("从5.20%降至4.82%") -> Bearish
    stake_cut = HK1347NewsRadar.classify_item(
        title="贝莱德在华虹半导体H股的持股比例于11月19日从5.20%降至4.82%",
        summary="港交所披露易最新大股东权益变动数据。",
        published_at="2026-04-20 11:05",
        source="港交所披露易",
        scope="COMPANY",
    )
    assert stake_cut.polarity == "BEARISH"
    assert stake_cut.impact_score <= -30.0
    assert any("R6" in r for r in stake_cut.matched_rules)

    # 3. R4 Geopolitical / regulatory sanction -> VETO Strong Bearish
    veto_item = HK1347NewsRadar.classify_item(
        title="某晶圆代工设备遭遇出口管制升级，华虹关联产线面临停牌核查风险",
        published_at="2026-04-20 11:30",
        source="紧急快讯",
    )
    assert veto_item.polarity == "BEARISH"
    assert veto_item.is_veto is True
    assert veto_item.polarity_level == "STRONG_BEARISH"
    assert veto_item.impact_score <= -50.0

    # 4. Verify FastAPI /api/hk1347/news, /api/hk1347/news/refresh & sidebar HTML
    orch = QuantWorkflowOrchestrator(
        prefer_live_data=False,
        db_path=tmp_path / "hk_news_state.db",
        parquet_dir=tmp_path / "hk_news_parquet",
        reports_dir=tmp_path / "hk_news_reports",
    )
    client = TestClient(create_app(orch))

    r_news = client.get("/api/hk1347/news")
    assert r_news.status_code == 200
    radar_json = r_news.json()
    assert len(radar_json["rules"]) == 6
    assert radar_json["total_count"] == (
        radar_json["bullish_count"] + radar_json["bearish_count"] + radar_json["neutral_count"]
    )
    assert radar_json["bullish_count"] >= 1
    assert radar_json["bearish_count"] >= 1

    r_news_ref = client.post("/api/hk1347/news/refresh")
    assert r_news_ref.status_code == 200
    assert r_news_ref.json()["total_count"] >= 2

    r_main = client.get("/api/hk1347")
    assert r_main.status_code == 200
    assert "news_radar" in r_main.json()
    assert len(r_main.json()["news_radar"]["rules"]) == 6

    r_html = client.get("/hk1347")
    assert r_html.status_code == 200
    assert 'id="hkNewsSidebar"' in r_html.text
    assert 'id="newsRefreshSelect"' in r_html.text
    assert 'id="btnRefreshNewsOnly"' in r_html.text


def test_limit_up_auto_persistence_review_button_and_adaptive_strategies(tmp_path: Path) -> None:
    """Verify automatic local persistence, review analysis report & files, and 7 auto-updating scoring strategies."""
    orch = QuantWorkflowOrchestrator(
        prefer_live_data=False,
        db_path=tmp_path / "zt_evolve_state.db",
        parquet_dir=tmp_path / "zt_evolve_parquet",
        reports_dir=tmp_path / "zt_evolve_reports",
        limit_up_dir=tmp_path / "zt_limit_up_store",
    )
    client = TestClient(create_app(orch))

    # 1. Fetching /api/limit-up automatically persists daily limit-up stock & sector snapshot locally
    r_zt = client.get("/api/limit-up")
    assert r_zt.status_code == 200
    dash = r_zt.json()
    assert dash["persistence_status"]["auto_persisted"] is True
    auto_snap_id = dash["persistence_status"]["snapshot_id"]
    assert auto_snap_id.endswith("_auto")

    # Repeated /api/limit-up/refresh upserts the deterministic daily auto snapshot without spamming duplicates
    r_ref = client.post("/api/limit-up/refresh")
    assert r_ref.status_code == 200
    snaps = client.get("/api/limit-up/snapshots").json()
    assert snaps["total_snapshots"] == 1
    assert snaps["snapshots"][0]["snapshot_id"] == auto_snap_id

    # Verify all 7 auto-updating scoring strategies are returned with complete definitions
    strat_state = dash["adaptive_strategy"]
    assert len(strat_state["strategies"]) == 7
    expected_codes = {
        "S_SEAL",
        "S_TIMING",
        "S_TURNOVER",
        "S_SECTOR",
        "S_MOMENTUM",
        "S_CAP",
        "S_REGIME_VETO",
    }
    assert {s["code"] for s in strat_state["strategies"]} == expected_codes

    # 2. T+1 verification automatically updates/evolves strategy weights & thresholds based on empirical outcomes
    r_verify = client.post(f"/api/limit-up/snapshots/verify?snapshot_id={auto_snap_id}")
    assert r_verify.status_code == 200
    v_out = r_verify.json()
    assert v_out["verified"] is True
    assert v_out["strategy_auto_updated"] is True

    evolved_state = client.get("/api/limit-up/strategy").json()
    assert evolved_state["verified_sample_count"] >= 5
    assert evolved_state["version"] != "v1.0"
    weight_sum = sum(evolved_state["effective_weights"].values())
    assert abs(weight_sum - 1.0) < 0.01
    pct_sum = sum(
        s["current_weight_pct"]
        for s in evolved_state["strategies"]
        if s["current_weight_pct"] is not None
    )
    assert abs(pct_sum - 100.0) < 0.2

    # 3. Clicking the Review Analysis button (POST /api/limit-up/review) outputs structured + Markdown review & persists files
    r_rev = client.post("/api/limit-up/review")
    assert r_rev.status_code == 200
    rev = r_rev.json()
    assert rev["total_sealed_count"] == 5
    assert len(rev["streak_ladder"]) >= 2
    assert len(rev["sector_reviews"]) >= 2
    assert len(rev["tomorrow_playbook"]) >= 3
    assert rev["t1_verification_summary"]["has_verified_data"] is True
    assert len(rev["adaptive_strategy"]["strategies"]) == 7
    assert "涨停复盘" in rev["markdown_report"] or "复盘" in rev["markdown_report"]

    md_path = Path(rev["saved_files"]["review_markdown_path"])
    if not md_path.is_absolute():
        md_path = Path.cwd() / md_path
    assert md_path.exists()
    assert md_path.stat().st_size > 200

    # GET /api/limit-up/review returns cached review report cleanly
    r_rev_get = client.get("/api/limit-up/review")
    assert r_rev_get.status_code == 200
    assert r_rev_get.json()["trade_date"] == rev["trade_date"]

    # 4. Toggle auto-update, manual calibrate, and reset to baseline v1.0 endpoints
    r_tog = client.post("/api/limit-up/strategy/toggle?enabled=false")
    assert r_tog.status_code == 200
    assert r_tog.json()["auto_update_enabled"] is False

    r_upd = client.post("/api/limit-up/strategy/update")
    assert r_upd.status_code == 200
    assert "strategy" in r_upd.json() and "dashboard" in r_upd.json()

    r_rst = client.post("/api/limit-up/strategy/reset")
    assert r_rst.status_code == 200
    assert r_rst.json()["strategy"]["version"] == "v1.0"

    # 5. Verify Frontend HTML contains Review Analysis button, Review panel, and 7 Adaptive Strategies UI
    r_index = client.get("/")
    assert r_index.status_code == 200
    assert 'id="btnRunLimitUpReview"' in r_index.text
    assert 'id="zt-subpanel-review"' in r_index.text
    assert 'id="ztAdaptiveStrategiesGrid"' in r_index.text
    assert 'id="btnCalibrateZtStrategy"' in r_index.text

    # 6. Regression test: concurrent multi-worker startup (web_server + live_monitor) never collides on .tmp files
    from concurrent.futures import ThreadPoolExecutor
    from quant_ah.limit_up.adaptive_strategy import AdaptiveLimitUpStrategyManager

    shared_dir = tmp_path / "concurrent_init_dir"
    with ThreadPoolExecutor(max_workers=8) as pool:
        managers = list(pool.map(lambda _: AdaptiveLimitUpStrategyManager(storage_dir=shared_dir), range(8)))
    assert len(managers) == 8
    assert (shared_dir / "adaptive_strategy_state.json").exists()


def test_us_short_screener_engine_and_api(tmp_path: Path) -> None:
    """Verify 90-stock US high-position short screener, 3-style scoring, custom tickers & /us-short page."""
    from quant_ah.us_market.short_universe import SHORT_SCREEN_UNIVERSE

    assert len(SHORT_SCREEN_UNIVERSE) == 90

    orch = QuantWorkflowOrchestrator(
        prefer_live_data=False,
        db_path=tmp_path / "us_short_state.db",
        parquet_dir=tmp_path / "us_short_parquet",
        reports_dir=tmp_path / "us_short_reports",
    )
    res = orch.run_us_short_screen(custom_symbols=["CVNA", "QQQ"], force_refresh=True)
    assert res.overview.universe_count == 92
    assert len(res.candidates) == 92
    assert set(res.custom_symbols) == {"CVNA", "QQQ"}

    # Verify stop-loss > current > target_1 > target_2 invariant and style score bounds
    for c in res.candidates:
        assert 5.0 <= c.score_balanced <= 99.0
        assert 5.0 <= c.score_left <= 99.0
        assert 5.0 <= c.score_right <= 99.0
        assert c.stop_loss_price > c.current_price > c.target_1_price > c.target_2_price
        assert c.reward_risk_ratio > 0

    # Verify API endpoints and standalone HTML page
    client = TestClient(create_app(orch))
    r_api = client.get("/api/us-short")
    assert r_api.status_code == 200
    assert len(r_api.json()["candidates"]) == 90

    r_scan = client.post("/api/us-short/scan?custom_symbols=CVNA,QQQ")
    assert r_scan.status_code == 200
    assert r_scan.json()["overview"]["universe_count"] == 92

    r_page = client.get("/us-short")
    assert r_page.status_code == 200
    assert "美股高位短期做空筛选器" in r_page.text
    assert 'data-style="left"' in r_page.text
    assert 'data-style="right"' in r_page.text

    r_index = client.get("/")
    assert r_index.status_code == 200
    assert "us_short.html" in r_index.text

    # Verify Universe Management CRUD API & Page (/us-short/universe)
    r_uni = client.get("/api/us-short/universe")
    assert r_uni.status_code == 200
    assert r_uni.json()["count"] == 90
    assert r_uni.json()["customized"] is False

    r_add = client.post(
        "/api/us-short/universe",
        json={"symbol": "CVNA", "name": "Carvana二手车", "sector": "消费零售与文娱", "exchange": "NYSE"},
    )
    assert r_add.status_code == 200
    assert r_add.json()["count"] == 91
    assert r_add.json()["item"]["tencent_kline_code"] == "CVNA.N"

    r_upd = client.put(
        "/api/us-short/universe/CVNA",
        json={"name": "Carvana", "sector": "自定义关注"},
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["item"]["name"] == "Carvana"
    assert r_upd.json()["item"]["sector"] == "自定义关注"

    r_del = client.delete("/api/us-short/universe/CVNA")
    assert r_del.status_code == 200
    assert r_del.json()["count"] == 90

    r_rst = client.post("/api/us-short/universe/reset")
    assert r_rst.status_code == 200
    assert r_rst.json()["count"] == 90
    assert r_rst.json()["customized"] is False

    r_uni_page = client.get("/us-short/universe")
    assert r_uni_page.status_code == 200
    assert "股票池清单管理" in r_uni_page.text


def test_local_data_cleanup_preview_and_execute_by_date(tmp_path: Path) -> None:
    """Verify date-based dry-run preview, atomic Parquet/SQLite/report cleanup, and protected files."""
    import pandas as pd

    data_root = tmp_path / "data"
    rep_dir = tmp_path / "reports" / "daily"
    (data_root / "limit_up" / "batches").mkdir(parents=True)
    (data_root / "analytics").mkdir(parents=True)
    (data_root / "parquet").mkdir(parents=True)
    rep_dir.mkdir(parents=True)

    # Seed old (2026-12-01) and newer (2026-12-20) files + protected config
    old_rep = rep_dir / "2026-12-01_review.md"
    new_rep = rep_dir / "2026-12-20_review.md"
    old_rep.write_text("# old report", encoding="utf-8")
    new_rep.write_text("# new report", encoding="utf-8")

    old_lu = data_root / "limit_up" / "batches" / "2026-12-01_auto.json"
    new_lu = data_root / "limit_up" / "batches" / "2026-12-20_auto.json"
    old_lu.write_text("{}", encoding="utf-8")
    new_lu.write_text("{}", encoding="utf-8")

    protected_uni = data_root / "us_short_universe.json"
    protected_uni.write_text('{"stocks":[]}', encoding="utf-8")

    pq_file = data_root / "analytics" / "decision_snapshots.parquet"
    pd.DataFrame(
        [
            {"trade_date": "2026-12-01", "symbol": "NVDA"},
            {"trade_date": "2026-12-20", "symbol": "NVDA"},
        ]
    ).to_parquet(pq_file, index=False)

    orch = QuantWorkflowOrchestrator(
        prefer_live_data=False,
        db_path=data_root / "state.db",
        parquet_dir=data_root / "parquet",
        reports_dir=rep_dir,
    )
    client = TestClient(create_app(orch))

    r_ov = client.get("/api/storage/overview")
    assert r_ov.status_code == 200
    assert "data/us_short_universe.json" in r_ov.json()["protected_files"]

    # 1. Dry-run preview matches old files/rows without deleting anything
    r_prev = client.post(
        "/api/storage/cleanup/preview",
        json={"cutoff_date": "2026-12-10", "categories": ["reports", "limit_up_files", "analytics_parquet"]},
    )
    assert r_prev.status_code == 200
    prev = r_prev.json()
    assert prev["dry_run"] is True
    assert prev["matched_file_count"] == 2
    assert prev["matched_row_count"] == 1
    assert old_rep.exists() and old_lu.exists()

    # 2. Execute cleanup removes <= 2026-12-10 while preserving newer data and protected files
    r_exec = client.post(
        "/api/storage/cleanup/execute",
        json={"cutoff_date": "2026-12-10", "categories": ["reports", "limit_up_files", "analytics_parquet"]},
    )
    assert r_exec.status_code == 200
    ex = r_exec.json()
    assert ex["deleted_file_count"] == 2
    assert ex["deleted_row_count"] == 1
    assert not old_rep.exists() and new_rep.exists()
    assert not old_lu.exists() and new_lu.exists()
    assert protected_uni.exists()
    assert len(pd.read_parquet(pq_file)) == 1

    r_page = client.get("/storage")
    assert r_page.status_code == 200
    assert "本地数据与历史报告清理中心" in r_page.text


def test_hk1347_cost_basis_decision_and_position_api(tmp_path: Path) -> None:
    orch = QuantWorkflowOrchestrator(
        prefer_live_data=False,
        db_path=tmp_path / "hk1347_pos_state.db",
        parquet_dir=tmp_path / "hk1347_pos_parquet",
        reports_dir=tmp_path / "hk1347_pos_reports",
        analytics_dir=tmp_path / "hk1347_pos_warehouse",
    )
    rules = MarketRuleEngine(load_settings())
    sec_h = orch.universe.get("01347.HK")
    assert sec_h is not None

    client = TestClient(create_app(orch))

    # 1. Default starts in FLAT (empty position) mode
    r_flat = client.get("/api/hk1347?override_price=80.0")
    assert r_flat.status_code == 200
    flat_data = r_flat.json()
    assert flat_data["position"]["has_position"] is False
    assert flat_data["position"]["position_zone"] == "FLAT"

    # 2. Save profitable holding (cost 72.0 HKD, 2000 shares vs live 80.0 HKD) -> PROFIT_CUSHION
    r_set_profit = client.post(
        "/api/hk1347/position",
        json={"cost_price": 72.0, "shares": 2000, "override_price": 80.0},
    )
    assert r_set_profit.status_code == 200
    prof_analysis = r_set_profit.json()["analysis"]
    prof_pos = prof_analysis["position"]
    prof_plan = prof_analysis["action_plan"]
    assert prof_pos["has_position"] is True
    assert prof_pos["position_zone"] == "PROFIT_CUSHION"
    assert prof_pos["net_pnl_pct"] > 10.0
    assert prof_pos["protect_stop_price"] >= prof_pos["breakeven_price"]
    # Profit-cushion stop loss is raised above flat-mode stop loss to lock in profit
    assert prof_plan["stop_loss_price"] > flat_data["action_plan"]["stop_loss_price"]
    assert prof_plan["sell_levels"][0]["edge_ref_label_cn"] == "相对持仓成本净盈亏"
    assert prof_plan["buy_levels"][0]["post_trade_avg_cost_hkd"] > 72.0

    # HKEX tick & monotonic ladder invariants still hold under cost-aware adjustments
    for px in [
        prof_plan["ideal_buy_price"],
        prof_plan["aggressive_buy_price"],
        prof_plan["deep_value_buy_price"],
        prof_plan["breakout_buy_price"],
        prof_plan["intraday_t0_sell_price"],
        prof_plan["sell_target_1_price"],
        prof_plan["sell_target_2_price"],
        prof_plan["stop_loss_price"],
    ]:
        assert abs(rules.round_security_price(sec_h, px) - px) < 1e-6
    assert (
        prof_plan["stop_loss_price"]
        < prof_plan["deep_value_buy_price"]
        < prof_plan["ideal_buy_price"]
        <= prof_plan["aggressive_buy_price"]
    )
    assert (
        prof_plan["intraday_t0_sell_price"]
        < prof_plan["sell_target_1_price"]
        < prof_plan["sell_target_2_price"]
    )

    # 3. Execute BUY add-on & SELL T+0 trades via /api/hk1347/position/trade -> cost updates dynamically
    r_buy_more = client.post(
        "/api/hk1347/position/trade",
        json={"side": "BUY", "trade_price": 78.0, "trade_shares": 1000, "override_price": 80.0},
    )
    assert r_buy_more.status_code == 200
    cfg_after_buy = r_buy_more.json()["config"]
    assert cfg_after_buy["shares"] == 3000
    assert 74.0 <= cfg_after_buy["cost_price"] <= 74.15

    r_sell_t0 = client.post(
        "/api/hk1347/position/trade",
        json={"side": "SELL", "trade_price": 82.0, "trade_shares": 1000, "override_price": 80.0},
    )
    assert r_sell_t0.status_code == 200
    cfg_after_sell = r_sell_t0.json()["config"]
    assert cfg_after_sell["shares"] == 2000
    # T+0 high sell reduces remaining per-share average cost below 74.0
    assert cfg_after_sell["cost_price"] < cfg_after_buy["cost_price"]

    # 4. High cost basis (cost 90.0 HKD vs live 80.0 HKD) -> DEEP_DRAWDOWN regime
    r_deep = client.post(
        "/api/hk1347/position",
        json={"cost_price": 90.0, "shares": 2000, "override_price": 80.0},
    )
    assert r_deep.status_code == 200
    deep_data = r_deep.json()["analysis"]
    assert deep_data["position"]["position_zone"] == "DEEP_DRAWDOWN"
    assert deep_data["position"]["net_pnl_pct"] < -10.0
    assert deep_data["position"]["dist_to_breakeven_pct"] > 12.0
    assert deep_data["action_plan"]["sell_levels"][0]["net_edge_after_fee_pct"] < 0

    # 5. Clear position back to FLAT
    r_del = client.delete("/api/hk1347/position")
    assert r_del.status_code == 200
    assert r_del.json()["analysis"]["position"]["has_position"] is False


def test_a_hype_screener_volume_limitup_and_buy_price_api(tmp_path: Path) -> None:
    orch = QuantWorkflowOrchestrator(
        prefer_live_data=False,
        db_path=tmp_path / "a_hype_state.db",
        parquet_dir=tmp_path / "a_hype_parquet",
        reports_dir=tmp_path / "a_hype_reports",
        analytics_dir=tmp_path / "a_hype_warehouse",
    )
    client = TestClient(create_app(orch))

    # 1. Screen recent limit-up + high-volume A-share hype candidates
    r_screen = client.get("/api/a-hype?min_turnover_yi=3.0&recent_zt_only=true&lookback_zt_days=12")
    assert r_screen.status_code == 200
    body = r_screen.json()
    assert body["overview"]["recent_zt_qualified_count"] >= 5
    assert len(body["candidates"]) >= 5
    assert len(body["mode_catalog"]) == 3
    assert len(body["strategy_catalog"]) == 5
    assert len(body["filter_catalog"]) >= 6

    for cand in body["candidates"]:
        assert cand["has_recent_zt"] is True
        assert cand["zt_count_10d"] >= 1
        assert max(cand["avg_turnover_5d_yi"], cand["today_turnover_yi"], cand["peak_turnover_10d_yi"] * 0.75) >= 3.0
        # Monotonic CNY buy/stop/target price ladder invariants
        assert 0 < cand["stop_loss_price"] < cand["deep_buy_price"] < cand["ideal_buy_price"] <= cand["current_price"]
        assert cand["buy_zone_low"] <= cand["ideal_buy_price"] <= cand["buy_zone_high"]
        assert cand["ideal_buy_price"] < cand["target_1_price"] < cand["target_2_price"]
        assert cand["reward_risk_ratio"] > 0
        assert cand["one_lot_cost_cny"] == round(cand["ideal_buy_price"] * cand["lot_size"], 2)
        # Strategy remarks present on every candidate
        assert cand["strategy_note_cn"]
        assert cand["strategy_trigger_cn"]
        assert cand["strategy_formula_cn"]
        assert cand["strategy_taboo_cn"]

    # 2. Custom watchlist add / verify pinned first / delete
    r_add = client.post("/api/a-hype/watchlist", json={"symbol": "603986", "sector": "存储芯片"})
    assert r_add.status_code == 200
    assert r_add.json()["saved"]["symbol"] == "603986.SH"

    r_after_add = client.get("/api/a-hype?min_turnover_yi=3.0&recent_zt_only=true")
    assert r_after_add.status_code == 200
    after_cands = r_after_add.json()["candidates"]
    assert after_cands[0]["symbol"] == "603986.SH"
    assert after_cands[0]["is_custom"] is True

    # Storage overview protects data/a_hype_watchlist.json
    r_ov = client.get("/api/storage/overview")
    assert "data/a_hype_watchlist.json" in r_ov.json()["protected_files"]

    r_del = client.delete("/api/a-hype/watchlist/603986.SH")
    assert r_del.status_code == 200
    assert r_del.json()["items"] == []

    # 3. Standalone page route
    r_page = client.get("/a-hype")
    assert r_page.status_code == 200
    assert "A股游资炒作因子" in r_page.text
    assert "建议考虑买入价" in r_page.text



















