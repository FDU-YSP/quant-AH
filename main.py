from __future__ import annotations

import argparse
from datetime import date, datetime, time
from pathlib import Path
import sys

# Ensure `src/` is importable when running `python main.py` directly in PyCharm or CLI
SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import uvicorn
from quant_ah.api.server import create_app
from quant_ah.core.config import WEB_DIR, load_settings
from quant_ah.workflows.scheduler import QuantWorkflowOrchestrator


def _parse_date(raw: str | None) -> date:
    return date.fromisoformat(raw) if raw else date.today()


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="Quant-AH",
        description="Quant-AH: A股+港股H股双轮驱动量化信号与收盘+30min自动复盘系统 (Non-Custodial)",
    )
    sub = parser.add_subparsers(dest="command")

    p_mb = sub.add_parser("morning-brief", help="生成并推送 08:45 盘前双市场策略早报")
    p_mb.add_argument("--date", type=str, default=None, help="目标日期 YYYY-MM-DD")
    p_mb.add_argument("--offline", action="store_true", help="使用离线模拟演练数据 (默认连接真实A+H实时行情)")

    p_scan = sub.add_parser("scan-once", help="执行一次盘中 A+H 量价与公告双轮信号扫描")
    p_scan.add_argument("--date", type=str, default=None, help="目标日期 YYYY-MM-DD")
    p_scan.add_argument("--offline", action="store_true", help="使用离线模拟演练数据 (默认连接真实A+H实时行情)")

    p_rev = sub.add_parser("daily-review", help="执行当日收盘+30min 大盘复盘与买卖信号验证流水线")
    p_rev.add_argument("--date", type=str, default=None, help="目标交易日 YYYY-MM-DD")
    p_rev.add_argument("--offline", action="store_true", help="使用离线模拟演练数据 (默认连接真实A+H实时行情)")
    p_rev.add_argument("--force", action="store_true", help="即便处于节假日/周末也强制演练复盘")

    p_bt = sub.add_parser("backtest", help="执行计入 A/H 差异化税费与涨跌停过滤的历史回测")
    p_bt.add_argument("--days", type=int, default=5, help="默认信号持仓观察周期(交易日)")
    p_bt.add_argument("--offline", action="store_true", help="使用离线模拟演练数据 (默认连接真实A+H实时行情)")

    p_us = sub.add_parser("us-scan", help="运行独立美股 (NASDAQ/NYSE + 美股ETF + 中概ADR) 量化扫描模块")
    p_us.add_argument("--offline", action="store_true", help="使用离线模拟演练数据 (默认连接真实美股实时行情)")

    p_hk = sub.add_parser("hk1347", help="运行港股华虹宏力 (01347.HK) 独立实时行情与动态买卖点位分析")
    p_hk.add_argument("--price", type=float, default=None, help="可选：输入模拟现价 (HKD) 推演对应动态买卖点位")
    p_hk.add_argument("--offline", action="store_true", help="使用离线模拟演练数据 (默认连接港交所实时行情)")

    p_zt = sub.add_parser("limit-up", help="扫描当日当前全市场 A 股封板涨停股（按板块分组）并评估次日续涨概率")
    p_zt.add_argument("--save", action="store_true", help="将当前全市场涨停股及板块明细保存到本地持久化文件 (供次日复盘对比)")
    p_zt.add_argument("--note", type=str, default="", help="保存快照时附带的人工复盘备注")
    p_zt.add_argument("--verify", action="store_true", help="读取本地最新涨停快照并拉取行情执行次日对比验证")
    p_zt.add_argument("--snapshot-id", type=str, default=None, help="指定验证的快照批次ID")
    p_zt.add_argument("--offline", action="store_true", help="使用离线模拟演练数据 (默认连接沪深实时涨停股池)")

    p_da = sub.add_parser("decision-analytics", help="查看本地持久化决策数仓 (Parquet+DuckDB)、后验胜率与五因子回归分析报告")
    p_da.add_argument("--scope", type=str, default="ALL", choices=["ALL", "AH", "US"], help="分析范围: ALL / AH / US")
    p_da.add_argument("--backfill-days", type=int, default=0, help="回溯生成近 N 个历史交易日 PIT 决策样本并回填 T+1/T+3/T+5 收益")
    p_da.add_argument("--live-only", action="store_true", help="仅统计真实刷新产生的决策快照 (剔除历史PIT回放样本)")
    p_da.add_argument("--export-csv", type=str, default=None, help="导出分析宽表 CSV 至指定路径")
    p_da.add_argument("--offline", action="store_true", help="使用离线模拟演练数据")

    p_srv = sub.add_parser("serve", help="启动本地交互式架构展示与实时信号 Web 控制台")
    p_srv.add_argument("--host", type=str, default=None)
    p_srv.add_argument("--port", type=int, default=None)
    p_srv.add_argument("--offline", action="store_true", help="使用离线模拟演练数据 (默认连接真实A+H实时行情)")

    p_mon = sub.add_parser("live-monitor", help="启动按 A/H 交易日历定时运行的盘中扫描与收盘+30m自动复盘守护进程")
    p_mon.add_argument("--offline", action="store_true", help="使用离线模拟演练数据 (默认连接真实A+H实时行情)")

    args = parser.parse_args()
    settings = load_settings()

    if args.command == "morning-brief":
        d = _parse_date(args.date)
        orch = QuantWorkflowOrchestrator(settings=settings, prefer_live_data=not args.offline)
        orch.run_pre_market_brief(target_date=d, notify=True)
        return

    if args.command == "scan-once":
        d = _parse_date(args.date)
        orch = QuantWorkflowOrchestrator(settings=settings, prefer_live_data=not args.offline)
        now_ts = datetime.now() if (not args.offline and d == date.today()) else datetime.combine(d, time(14, 35, 0))
        sigs = orch.run_intraday_scan(
            as_of=now_ts, notify=True, bypass_cooldown=True
        )
        orch.run_full_market_analysis(
            as_of=now_ts, trigger_source="cli", persist=True, force_persist=True
        )
        print(f"✅ 扫描完成：共输出 {len(sigs)} 条高置信度信号，全市场因子决策快照已持久化至 data/analytics/。")
        return

    if args.command == "daily-review":
        d = _parse_date(args.date)
        orch = QuantWorkflowOrchestrator(settings=settings, prefer_live_data=not args.offline)
        rep = orch.run_post_market_review(
            target_date=d, notify=True, force_on_holiday=args.force
        )
        if rep is None:
            print(f"ℹ️ {d.isoformat()} 为非交易日，已按日历规则跳过复盘（如需强制演练请加 --force）。")
        else:
            print(f"✅ 复盘归档已保存至: reports/daily/{d.isoformat()}_review.md")
        return

    if args.command == "backtest":
        orch = QuantWorkflowOrchestrator(settings=settings, prefer_live_data=not args.offline)
        summary = orch.run_backtest(holding_days=args.days)
        print("📊 【Quant-AH 跨市场扣费回测报告】")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print(f"• 总成交信号笔数：{summary.total_trades} 笔 (剔除涨停买不进: {summary.unfillable_skipped_count} 笔)")
        print(f"• 扣费后真实胜率：{summary.win_rate * 100:.2f}%")
        print(f"• 策略累计净收益：{summary.total_return_pct:+.2f}% (同期等权基准: {summary.benchmark_return_pct:+.2f}%)")
        print(f"• 超额收益 Alpha：{summary.excess_alpha_pct:+.2f}%")
        print(f"• 最大回撤幅度  ：{summary.max_drawdown_pct:.2f}% | 夏普比率: {summary.sharpe_ratio:.2f}")
        return

    if args.command == "us-scan":
        orch = QuantWorkflowOrchestrator(settings=settings, prefer_live_data=not args.offline)
        us_res = orch.run_us_market_analysis(force_refresh=True, trigger_source="cli")
        ov = us_res.overview
        print("🇺🇸 【Quant-AH · 美股独立量化模块实时扫描报告】")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print(f"• 时段与环境：{ov.session_status_cn} | {ov.dst_mode_cn} | {ov.regime_label}")
        print(
            f"• 美股三大指：标普500 {ov.sp500.last:.2f} ({ov.sp500.pct_chg:+.2f}%) | "
            f"纳指 {ov.nasdaq.last:.2f} ({ov.nasdaq.pct_chg:+.2f}%) | "
            f"道指 {ov.dow.last:.2f} ({ov.dow.pct_chg:+.2f}%)"
        )
        print(f"• 跨境汇率  ：USD/CNY = {ov.usd_cny:.4f} | USD/HKD = {ov.usd_hkd:.4f}")
        print(f"• 市场综述  ：{us_res.market_summary_text}")
        print("\n🔥 前 6 只美股核心买入推荐：")
        for r in us_res.stock_recommendations[:6]:
            print(
                f"  - {r.symbol:<6} {r.name:<8} [{r.exchange}] 现价 ${r.current_price:.2f} ({r.pct_chg:+.2f}%) | "
                f"{r.tier_cn} ({r.composite_score:.1f}分) | 建议买入 ${r.ideal_buy_price:.2f} | "
                f"止盈 ${r.sell_target_price:.2f} / 止损 ${r.stop_loss_price:.2f}"
            )
        print("💾 美股决策因子快照与中概ADR价差已落盘至: data/analytics/*.parquet")
        return

    if args.command == "hk1347":
        orch = QuantWorkflowOrchestrator(settings=settings, prefer_live_data=not args.offline)
        res = orch.run_hk1347_analysis(force_refresh=True, override_price=args.price)
        q = res.quote
        ap = res.action_plan
        pl = res.peer_linkage
        print("🇭🇰 【Quant-AH · 华虹宏力 01347.HK 专属实时行情与买卖点位看板】")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print(
            f"• 实时报价  ：{q.last:.2f} HKD ({q.change:+.2f} / {q.pct_chg:+.2f}%) | "
            f"日内 {q.low:.2f}~{q.high:.2f} (振幅 {q.amplitude_pct:.2f}%) | 均价 VWAP {q.vwap:.2f}"
        )
        print(
            f"• 行情状态  ：{q.session_status_cn} | 时间 {q.quote_time} | "
            f"成交额 {q.turnover_yi_hkd:.2f}亿 HKD | 1手({q.lot_size}股)={q.lot_cost_hkd:,.0f} HKD"
        )
        print(
            f"• 跨市锚定  ：科创板 688347.SH ¥{pl.a_price_cny:.2f} ({pl.a_pct_chg:+.2f}%) | "
            f"AH比价 {pl.ah_ratio_pct:.1f} (港股折价 {pl.h_discount_to_a_pct:.1f}%)"
        )
        print(f"• 量化研判  ：{ap.stance_cn} (综合评分 {ap.composite_score:.1f}/100 | 净盈亏比 {ap.reward_risk_ratio:.2f}:1)")
        print("\n🔴 建议买入点位阶梯 (已对齐港交所价位表)：")
        for lv in ap.buy_levels:
            print(
                f"  - {lv.badge_cn} {lv.label:<20}: {lv.price_hkd:>6.2f} HKD "
                f"(距现价 {lv.diff_from_last_pct:>+6.2f}% | 1手 {lv.lot_amount_hkd:>7,.0f} HKD) -> {lv.trigger_condition}"
            )
        print("\n🟢 建议卖出与风控点位阶梯 (已扣除双边印花税及规费 ~" + f"{q.round_trip_cost_pct:.2f}%)：")
        for lv in ap.sell_levels:
            print(
                f"  - {lv.badge_cn} {lv.label:<20}: {lv.price_hkd:>6.2f} HKD "
                f"(距现价 {lv.diff_from_last_pct:>+6.2f}% | 扣费净空间 {lv.net_edge_after_fee_pct:>+6.2f}%) -> {lv.trigger_condition}"
            )
        return

    if args.command == "limit-up":
        orch = QuantWorkflowOrchestrator(settings=settings, prefer_live_data=not args.offline)
        res = orch.run_limit_up_analysis(force_refresh=True)
        print("🔥 【Quant-AH · A股全市场实时封板涨停池与次日续涨概率精选】")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print(f"• 交易日与时段：{res.trade_date} | {res.market_session_label} | 情绪: {res.market_emotion_label}")
        print(
            f"• 全市场封板概览：共 {res.total_sealed_count} 只封死涨停 | 炸板 {res.total_broken_count} 只 | "
            f"封板率 {res.market_seal_rate_pct:.1f}% | 最高空间 {res.max_streak_count} 连板"
        )
        print(f"• 综述：{res.executive_summary}")
        print("\n🚀 次日极大可能继续上涨前排精选 (Top 8)：")
        for idx, c in enumerate(res.top_candidates[:8], start=1):
            print(
                f"  {idx:>2}. {c.symbol} {c.name:<6} [{c.sector}] {c.zt_stats_label} | "
                f"封单 {c.seal_funds_cny_mn:>6.1f}百万 (封成比 {c.seal_to_turnover_pct:>5.1f}%) | "
                f"首封 {c.first_seal_time[:5]} | 换手 {c.turnover_rate_pct:>5.1f}% | "
                f"{c.tier_cn} ({c.continuation_score:.1f}分 · 预估胜率 {c.next_day_up_prob_pct:.0f}%)"
            )
        print(f"\n🧭 按行业板块分布（共 {len(res.sectors)} 个板块）：")
        for g in res.sectors[:10]:
            names = "、".join(f"{s.name}({s.zt_stats_label})" for s in g.stocks[:5])
            print(f"  - 【{g.sector}】({g.sealed_count}家封板 / 均分 {g.avg_continuation_score:.1f}) -> {names}")
        if args.save:
            saved = orch.limit_up_store.save_snapshot(res, note=args.note)
            print(
                f"\n💾 已持久化保存涨停快照 [{saved['snapshot_id']}] ({saved['stock_count']}只涨停 / {saved['sector_count']}个板块)："
            )
            for k, p in saved["files"].items():
                print(f"  • {k}: {p}")
        if args.verify:
            v_rep = orch.verify_limit_up_snapshot(snapshot_id=args.snapshot_id)
            if v_rep.get("found"):
                meta = v_rep["snapshot_meta"]
                print(
                    f"\n🔍 【本地快照复盘对比验证】批次 {meta['snapshot_id']} | 状态: {meta['verify_status']} | 验证基准日: {meta.get('verify_trade_date')}"
                )
                for tc in v_rep["tier_scorecard"]:
                    if tc["count"] > 0:
                        print(
                            f"  - {tc['tier_label']}: 样本 {tc['count']} 只 | 均分 {tc['avg_score']} | "
                            f"平均开盘 {tc['avg_open_pct']} | 平均最高 {tc['avg_high_pct']} | 平均收盘 {tc['avg_close_pct']}"
                        )
        return

    if args.command == "decision-analytics":
        orch = QuantWorkflowOrchestrator(settings=settings, prefer_live_data=not args.offline)
        if args.backfill_days > 0:
            bf = orch.backfill_historical_decisions(sample_days=args.backfill_days)
            print(
                f"🔄 历史PIT回溯与收益对齐完成: 新增 A+H 批次 {bf['ah_replay_batches_added']} 个 | "
                f"美股批次 {bf['us_replay_batches_added']} 个 | 已回填收益 {bf['outcomes_reconciled_rows']} 行"
            )
        else:
            orch.decision_store.backfill_outcomes(
                ah_bars_df=orch.parquet_store.load_bars(),
                us_bars_df=orch.parquet_store.load_us_bars(),
            )
        rep = orch.decision_store.compute_regression_and_review_summary(
            scope=args.scope, include_replay=not args.live_only
        )
        st = rep["storage"]
        reg = rep["regression"]
        print("🗄️ 【Quant-AH · 本地决策持久化数仓与多因子回归分析报告】")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print(f"• 存储引擎  ：{st['engine']}")
        print(f"• 数仓目录  ：{st['analytics_dir']} ({st['disk_size_kb']} KB)")
        print(
            f"• 累计落盘  ：{st['total_rows']} 条决策记录 | 真实刷新 {st['live_rows']} 条 ({st['live_batches']} 批次) | "
            f"历史PIT样本 {st['replay_rows']} 条 | 覆盖 {st['covered_dates_count']} 个交易日"
        )
        if rep["tier_scorecard"]:
            print("\n📊 【各决策评级分层复盘表现】")
            for t in rep["tier_scorecard"]:
                r1 = f"{t['avg_ret_1d_pct']:+.2f}%" if t["avg_ret_1d_pct"] is not None else "--"
                r5 = f"{t['avg_ret_5d_pct']:+.2f}%" if t["avg_ret_5d_pct"] is not None else "--"
                wr = f"{t['directional_win_rate_pct']:.1f}%" if t["directional_win_rate_pct"] is not None else "--"
                print(
                    f"  - {t['tier']:<11} 样本 {t['count']:>4} 条 | 均分 {t['avg_score']:>5.1f} | "
                    f"方向胜率 {wr:>6} | T+1均值 {r1:>7} | T+5均值 {r5:>7}"
                )
        print(f"\n📐 【五因子截面 IC 与多元线性回归 ({reg['target_label']})】")
        print(f"• 结论摘要  ：{reg['model_insight']}")
        for f in reg.get("factors", []):
            print(
                f"  - {f['factor_name']:<32} | RankIC {f['rank_ic']:+.4f} | ICIR {f['ic_ir']:+.2f} | "
                f"OLS β {f['ols_beta_std']:+.4f} (t={f['t_stat']:+.2f}) | 建议权重 {f['suggested_weight_pct']:>4.1f}% | {f['verdict']}"
            )
        if args.export_csv:
            out_p = Path(args.export_csv)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(
                orch.decision_store.export_csv_text(
                    dataset="decisions", scope=args.scope, include_replay=not args.live_only
                ),
                encoding="utf-8",
            )
            print(f"\n📥 决策因子宽表 CSV 已导出至: {out_p.resolve().as_posix()}")
        return

    if args.command == "serve":
        orch = QuantWorkflowOrchestrator(settings=settings, prefer_live_data=not args.offline)
        host = args.host or settings.web.host
        port = args.port or settings.web.port
        print(f"🌐 Quant-AH 动态展示与实时行情控制台已启动: http://{host}:{port}")
        print(f"🇭🇰 华虹宏力 (01347.HK) 专属独立实时买卖点位页: http://{host}:{port}/hk1347")
        uvicorn.run(create_app(orch), host=host, port=port, log_level="info")
        return

    if args.command == "live-monitor":
        orch = QuantWorkflowOrchestrator(settings=settings, prefer_live_data=not args.offline)
        orch.start_live_scheduler()
        return

    # Default quick-run when executed directly without subcommands (uses REAL live market data!)
    orch = QuantWorkflowOrchestrator(settings=settings, prefer_live_data=True)
    today = date.today()
    print("🚀 Quant-AH 真实行情全链路扫描与复盘启动 (连接沪深+港股实时行情与快讯)\n")
    orch.run_intraday_scan(as_of=datetime.now(), notify=True, bypass_cooldown=True)
    orch.run_post_market_review(target_date=today, notify=True, force_on_holiday=True)
    print(f"💡 交互式 HTML 展示页面路径: {(WEB_DIR / 'index.html').as_posix()}")
    print("💡 运行 `conda run -n d2l python main.py serve` 可启动本地实时交互 Web 服务 (http://127.0.0.1:8688)")


if __name__ == "__main__":
    main()

