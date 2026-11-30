from __future__ import annotations

from datetime import date
import httpx

from quant_ah.core.calendar import DailyReviewSchedule
from quant_ah.core.config import AppSettings
from quant_ah.core.models import (
    MarketType,
    NewsEvent,
    ShadowPosition,
    SignalAction,
    TradeSignal,
    WatchlistCandidate,
)


class SignalNotifier:
    """Formats structured signal, morning-brief, and review cards and dispatches to console and optional Webhooks."""

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings

    @staticmethod
    def format_morning_brief_card(
        trade_date: date,
        schedule: DailyReviewSchedule,
        regime_mult: float,
        regime_label: str,
        watchlist: list[WatchlistCandidate],
        overnight_news: list[NewsEvent],
        open_positions: list[ShadowPosition],
    ) -> str:
        mkt_status = (
            f"A股({'开市' if schedule.a_open else '休市'}) | "
            f"港股({'半日市' if schedule.hk_half_day else ('开市' if schedule.hk_open else '休市')}) | "
            f"盘后复盘计划: {schedule.final_review_trigger_time or '今日休市跳过'}"
        )
        news_lines = [
            f"• [{'🚨排雷' if ev.is_veto_risk else ('🟢利好' if ev.sentiment_score >= 0.25 else '⚪中性')} | {ev.source}] {ev.title}"
            for ev in overnight_news[:4]
        ]
        news_block = "\n".join(news_lines) if news_lines else "• 隔夜暂无重大法定公告异动"

        wl_lines = [
            f"{idx}. {w.symbol} {w.name} (昨收 {w.close_price:.2f} | 突破确认位 {w.breakout_trigger_price:.2f} | 防守位 {w.support_price:.2f})"
            for idx, w in enumerate(watchlist[:4], start=1)
        ]
        wl_block = "\n".join(wl_lines) if wl_lines else "• 待今日盘中实时量价扫描动态生成"

        pos_lines = [
            f"• {p.symbol} {p.name} [{p.state.value}]: 现价 {p.current_price:.2f} | 移动止损 {p.stop_loss_price:.2f} | 目标 {p.target_price:.2f}"
            for p in open_positions[:4]
        ]
        pos_block = "\n".join(pos_lines) if pos_lines else "• 当前空仓观察，等待高置信共振买点"

        return (
            f"🌅 【Quant-AH 08:45 盘前双市场策略早报】 {trade_date.isoformat()}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🗓️ 交易日历：{mkt_status}\n"
            f"🧭 今日环境定调：【{regime_label}】 (全局仓位/打分调节系数 {regime_mult:.2f}x)\n\n"
            f"📰 一、隔夜及盘前核心公告扫描\n{news_block}\n\n"
            f"🔭 二、今日重点突破观察池 (Top 4)\n{wl_block}\n\n"
            f"💼 三、存续虚拟持仓风控巡检\n{pos_block}"
        )

    @staticmethod
    def format_signal_card(sig: TradeSignal) -> str:
        is_exit = sig.action in (
            SignalAction.SELL,
            SignalAction.STRONG_SELL,
            SignalAction.STOP_LOSS,
            SignalAction.RISK_EXIT,
        )
        icon = "🔴" if is_exit else "🟢"
        ccy = "CNY" if sig.market == MarketType.A_SHARE else "HKD"
        mkt_label = "沪深 A股 (T+1)" if sig.market == MarketType.A_SHARE else f"港股 H股 (T+0 | 每手 {sig.lot_size} 股)"
        pair_str = f" [关联代码: {sig.paired_symbol}]" if sig.paired_symbol else ""
        stop_pct = ((sig.stop_loss_price - sig.trigger_price) / max(sig.trigger_price, 0.01)) * 100.0
        tgt_pct = ((sig.target_price - sig.trigger_price) / max(sig.trigger_price, 0.01)) * 100.0

        bullets = "\n".join(f"{idx}. {r}" for idx, r in enumerate(sig.rationale, start=1))
        price_section = (
            f"⚡ 建议卖出参考价：{sig.trigger_price:.3f} {ccy} | 下方观望支撑：{sig.target_price:.3f} {ccy}"
            if is_exit
            else (
                f"💰 建议买入区间：{sig.entry_low:.3f} - {sig.entry_high:.3f} {ccy} (当前参考价: {sig.trigger_price:.3f} {ccy})\n"
                f"🛡️ 风控止损卖出价：{sig.stop_loss_price:.3f} {ccy} ({stop_pct:+.2f}%)\n"
                f"🎯 目标卖出止盈价：{sig.target_price:.3f} {ccy} ({tgt_pct:+.2f}%)"
            )
        )
        return (
            f"{icon} 【{sig.action.value} | {sig.source_strategy}】\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📌 标的：{sig.name} ({sig.symbol}){pair_str}\n"
            f"🏷️ 市场：{mkt_label}\n"
            f"⏱️ 时间：{sig.created_at.strftime('%Y-%m-%d %H:%M:%S')} | 综合评分：{sig.composite_score:.1f}/100\n\n"
            f"{price_section}\n"
            f"⏳ 建议周期：{sig.horizon}\n\n"
            f"📊 核心触发依据：\n{bullets}\n\n"
            f"⚠️ 交易提示：{sig.risk_note}"
        )

    def push_text(self, text: str, print_console: bool = True) -> dict[str, bool]:
        if print_console:
            print(text)
            print()

        results: dict[str, bool] = {"console": print_console}
        notif = self.settings.secrets.get("notifiers", {})

        # Feishu Webhook
        feishu_url = notif.get("feishu_webhook", "")
        if feishu_url:
            results["feishu"] = self._post_json(feishu_url, {"msg_type": "text", "content": {"text": text}})

        # Enterprise WeChat (WeCom) Webhook
        wecom_url = notif.get("wecom_webhook", "")
        if wecom_url:
            results["wecom"] = self._post_json(wecom_url, {"msgtype": "text", "text": {"content": text}})

        # DingTalk Webhook
        ding_url = notif.get("dingtalk_webhook", "")
        if ding_url:
            results["dingtalk"] = self._post_json(ding_url, {"msgtype": "text", "text": {"content": text}})

        # Bark iOS Push
        bark_url = notif.get("bark_url", "")
        if bark_url:
            results["bark"] = self._post_json(
                bark_url.rstrip("/"),
                {"title": "Quant-AH 量化信号通知", "body": text[:600], "group": "Quant-AH"},
            )

        # Telegram Bot
        tg = notif.get("telegram", {}) or {}
        if tg.get("bot_token") and tg.get("chat_id"):
            tg_api = f"https://api.telegram.org/bot{tg['bot_token']}/sendMessage"
            results["telegram"] = self._post_json(tg_api, {"chat_id": tg["chat_id"], "text": text})

        return results

    @staticmethod
    def _post_json(url: str, payload: dict) -> bool:
        try:
            r = httpx.post(url, json=payload, timeout=5.0)
            return 200 <= r.status_code < 300
        except Exception:
            return False
