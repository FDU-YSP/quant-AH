from __future__ import annotations

from datetime import timedelta
import httpx

from quant_ah.core.config import AppSettings
from quant_ah.core.models import NewsEvent


VETO_TRAP_KEYWORDS = (
    "先旧后新",
    "折价配售",
    "折让配售",
    "配售新股",
    "供股",
    "合股",
    "核数师辞任",
    "延迟刊发业绩",
    "清盘呈请",
    "立案调查",
    "退市风险",
    "财务造假",
)

STRONG_POSITIVE_KEYWORDS = {
    "注销": 0.35,
    "回购": 0.32,
    "预增": 0.38,
    "超市场一致预期": 0.25,
    "超预期": 0.25,
    "扭亏": 0.34,
    "增持": 0.30,
    "提高中期现金分红": 0.28,
    "利润分配": 0.26,
    "拟10派": 0.25,
    "派发现金": 0.24,
    "特别股息": 0.28,
    "分红": 0.20,
    "净买入": 0.18,
    "大手笔加仓": 0.22,
    "加仓": 0.16,
    "纳入港股通": 0.32,
    "中标": 0.24,
    "获批": 0.22,
    "创新高": 0.20,
}

NEGATIVE_KEYWORDS = {
    "减持": -0.35,
    "预亏": -0.45,
    "亏损": -0.30,
    "暴雷": -0.55,
    "停牌传闻": -0.40,
    "不良转让": -0.18,
    "行政处罚": -0.32,
    "抛压": -0.25,
    "下调": -0.28,
    "沽空": -0.42,
}


class NewsEventFunnel:
    """Two-stage News & Statutory Announcement NLP Funnel:
    Stage 1: 30-min shingle similarity deduplication + millisecond HKEX/A-share minefield & catalyst rules.
    Stage 2: Local financial scoring + optional OpenAI-compatible LLM JSON refinement.
    """

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings

    @staticmethod
    def _char_ngrams(text: str, n: int = 2) -> set[str]:
        cleaned = "".join(ch for ch in text if not ch.isspace() and ch not in "，。！？：；、“”（）()[]")
        if len(cleaned) < n:
            return {cleaned}
        return {cleaned[i : i + n] for i in range(len(cleaned) - n + 1)}

    def deduplicate(self, events: list[NewsEvent], window_minutes: int = 30) -> list[NewsEvent]:
        kept: list[NewsEvent] = []
        for ev in sorted(events, key=lambda x: x.published_at):
            ev_grams = self._char_ngrams(f"{ev.title}{ev.content[:80]}")
            is_dup = False
            for prev in reversed(kept):
                if (ev.published_at - prev.published_at) > timedelta(minutes=window_minutes):
                    break
                prev_grams = self._char_ngrams(f"{prev.title}{prev.content[:80]}")
                inter = len(ev_grams & prev_grams)
                union = max(len(ev_grams | prev_grams), 1)
                if (inter / union) >= 0.42:
                    is_dup = True
                    break
            if not is_dup:
                kept.append(ev)
        return kept

    def analyze_events(self, raw_events: list[NewsEvent]) -> list[NewsEvent]:
        unique_events = self.deduplicate(raw_events)
        analyzed: list[NewsEvent] = []
        for ev in unique_events:
            full_text = f"{ev.title} {ev.content}"
            score = 0.0
            is_veto = any(k in full_text for k in VETO_TRAP_KEYWORDS)

            if is_veto:
                score = -0.95
                ev_type = "VETO_RISK_MINEFIELD"
            else:
                for kw, weight in STRONG_POSITIVE_KEYWORDS.items():
                    if kw in full_text:
                        score += weight
                for kw, weight in NEGATIVE_KEYWORDS.items():
                    if kw in full_text:
                        score += weight
                score = max(-1.0, min(1.0, score))
                ev_type = "POSITIVE_CATALYST" if score >= 0.25 else ("NEGATIVE_ALERT" if score <= -0.25 else "NEUTRAL")

            # Statutory exchanges carry higher authority confidence
            authority_boost = 0.92 if ev.source in ("HKEXNEWS", "CNINFO") else 0.80

            updated = ev.model_copy(
                update={
                    "event_type": ev_type,
                    "sentiment_score": round(score, 3),
                    "is_veto_risk": is_veto,
                    "confidence": authority_boost,
                    "summary": ev.title,
                }
            )
            if self._llm_enabled() and abs(score) >= 0.35:
                updated = self._try_llm_refine(updated)
            analyzed.append(updated)
        return analyzed

    def aggregate_symbol_news(self, symbol: str, analyzed_events: list[NewsEvent]) -> tuple[float, bool, list[str]]:
        """Returns (news_score_0_to_100, has_veto_risk, event_summaries)."""
        matched = [ev for ev in analyzed_events if symbol in ev.symbols]
        if not matched:
            return 55.0, False, []

        has_veto = any(ev.is_veto_risk for ev in matched)
        if has_veto:
            veto_titles = [f"🚨 排雷否决 [{ev.source}] {ev.summary}" for ev in matched if ev.is_veto_risk]
            return 0.0, True, veto_titles

        weighted = sum(ev.sentiment_score * ev.confidence for ev in matched)
        news_score = max(0.0, min(100.0, 55.0 + weighted * 45.0))
        summaries = [
            f"[{ev.source} {ev.published_at.strftime('%H:%M')}] {ev.summary} (情绪 {ev.sentiment_score:+.2f})"
            for ev in matched
        ]
        return round(news_score, 2), False, summaries

    def _llm_enabled(self) -> bool:
        llm_cfg = self.settings.secrets.get("llm", {})
        return bool(llm_cfg.get("enabled") and llm_cfg.get("api_key"))

    def _try_llm_refine(self, ev: NewsEvent) -> NewsEvent:
        llm_cfg = self.settings.secrets.get("llm", {})
        try:
            resp = httpx.post(
                f"{llm_cfg['base_url'].rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {llm_cfg['api_key']}"},
                json={
                    "model": llm_cfg.get("model", "deepseek-chat"),
                    "messages": [
                        {
                            "role": "system",
                            "content": "你是A股与港股量化公告分析师，请用不超过40字提炼核心利好或利空逻辑。",
                        },
                        {"role": "user", "content": f"{ev.title}\n{ev.content}"},
                    ],
                    "temperature": 0.1,
                },
                timeout=6.0,
            )
            if resp.status_code == 200:
                summary = resp.json()["choices"][0]["message"]["content"].strip()
                return ev.model_copy(update={"summary": summary})
        except Exception:
            pass
        return ev
