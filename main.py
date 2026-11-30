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
        print(f"✅ 扫描完成：共输出 {len(sigs)} 条高置信度信号。")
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
        us_res = orch.run_us_market_analysis(force_refresh=True)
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
        return

    if args.command == "serve":
        orch = QuantWorkflowOrchestrator(settings=settings, prefer_live_data=not args.offline)
        host = args.host or settings.web.host
        port = args.port or settings.web.port
        print(f"🌐 Quant-AH 动态展示与实时行情控制台已启动: http://{host}:{port}")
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

