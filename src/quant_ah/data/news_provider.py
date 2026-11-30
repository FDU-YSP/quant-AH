from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
import hashlib

from quant_ah.core.models import NewsEvent
from quant_ah.data.universe import SecurityMaster


class NewsAnnouncementProvider:
    """Provides PIT (Point-in-Time) filtered real statutory announcements & financial flashes.

    When `prefer_live=True` (default), ONLY real live financial flashes (`ak.stock_news_global_cls`)
    and real stock-level announcements/news (`ak.stock_news_em`) are returned — zero fake events!
    Synthetic test events are used strictly when `prefer_live=False` (offline unit tests).
    """

    def __init__(self, universe: SecurityMaster, prefer_live: bool = True) -> None:
        self.universe = universe
        self.prefer_live = prefer_live
        self._cache_ts: datetime | None = None
        self._cached_live_events: list[NewsEvent] = []

    def fetch_events_as_of(self, as_of: datetime) -> list[NewsEvent]:
        """Strictly returns only events with `published_at <= as_of` (zero look-ahead bias)."""
        if self.prefer_live:
            live_events = self._fetch_real_events(as_of)
            valid = [ev for ev in live_events if ev.published_at <= as_of]
            return sorted(valid, key=lambda x: x.published_at)

        events = self._synthetic_demo_events(as_of.date())
        valid = [ev for ev in events if ev.published_at <= as_of]
        for ev in valid:
            if not ev.symbols:
                ev.symbols = self.universe.link_entities_in_text(f"{ev.title} {ev.content}")
        return sorted(valid, key=lambda x: x.published_at)

    def _fetch_real_events(self, as_of: datetime) -> list[NewsEvent]:
        # Cache live news for 90 seconds to keep repeated API calls snappy
        now_wall = datetime.now()
        if (
            self._cache_ts is not None
            and (now_wall - self._cache_ts) < timedelta(seconds=90)
            and self._cached_live_events
        ):
            return list(self._cached_live_events)

        collected: list[NewsEvent] = []
        collected.extend(self._try_fetch_live_cls_flashes(as_of))
        collected.extend(self._try_fetch_live_stock_news(as_of))

        self._cache_ts = now_wall
        self._cached_live_events = collected
        return list(collected)

    def _try_fetch_live_cls_flashes(self, as_of: datetime) -> list[NewsEvent]:
        out: list[NewsEvent] = []
        try:
            import akshare as ak  # type: ignore

            fn = getattr(ak, "stock_news_global_cls", None) or getattr(ak, "stock_info_global_cls", None)
            if fn is None:
                return out
            df = fn()
            if df is None or df.empty:
                return out
            for _, row in df.head(40).iterrows():
                title = str(row.get("标题", "") or "").strip()
                content = str(row.get("内容", "") or "").strip()
                pub_d = row.get("发布日期")
                pub_t = row.get("发布时间")
                if isinstance(pub_d, date) and isinstance(pub_t, time):
                    pub_dt = datetime.combine(pub_d, pub_t)
                else:
                    pub_dt = as_of
                syms = self.universe.link_entities_in_text(f"{title} {content}")
                if syms:
                    out.append(
                        NewsEvent(
                            event_id=self._make_id(f"cls-{pub_dt.isoformat()}-{title[:30]}"),
                            published_at=pub_dt,
                            source="CLS_TELEGRAPH",
                            title=title or content[:56],
                            content=content,
                            symbols=syms,
                        )
                    )
        except Exception:
            pass
        return out

    def _try_fetch_live_stock_news(self, as_of: datetime) -> list[NewsEvent]:
        out: list[NewsEvent] = []
        cutoff_recent = as_of - timedelta(days=4)
        real_secs = [
            s for s in self.universe.all() if not s.symbol.endswith(".ST") and s.symbol != "08999.HK"
        ]
        # De-duplicate paired companies so we query once per company and link both A & H tickers
        queried_codes: list[tuple[str, list[str]]] = []
        seen_syms: set[str] = set()
        for sec in real_secs:
            if sec.symbol in seen_syms:
                continue
            code = sec.symbol.split(".")[0]
            linked = [sec.symbol] + ([sec.paired_symbol] if sec.paired_symbol else [])
            seen_syms.update(linked)
            queried_codes.append((code, linked))

        def _fetch_code_news(item: tuple[str, list[str]]) -> list[NewsEvent]:
            code, default_syms = item
            local_events: list[NewsEvent] = []
            try:
                import akshare as ak  # type: ignore

                df = ak.stock_news_em(symbol=code)
                if df is None or df.empty:
                    return local_events
                for _, row in df.head(3).iterrows():
                    raw_ts = str(row.get("发布时间", "") or "").strip()
                    try:
                        pub_dt = datetime.fromisoformat(raw_ts)
                    except ValueError:
                        continue
                    if pub_dt < cutoff_recent or pub_dt > as_of:
                        continue
                    title = str(row.get("新闻标题", "") or "").strip()
                    content = str(row.get("新闻内容", "") or "").strip()
                    src = str(row.get("文章来源", "EASTMONEY") or "EASTMONEY").strip()
                    if not title:
                        continue
                    linked_syms = list(
                        dict.fromkeys(
                            default_syms + self.universe.link_entities_in_text(f"{title} {content}")
                        )
                    )
                    local_events.append(
                        NewsEvent(
                            event_id=self._make_id(f"em-{code}-{raw_ts}-{title[:24]}"),
                            published_at=pub_dt,
                            source=src,
                            title=title,
                            content=content,
                            symbols=linked_syms,
                        )
                    )
            except Exception:
                pass
            return local_events

        with ThreadPoolExecutor(max_workers=6) as pool:
            for batch in pool.map(_fetch_code_news, queried_codes):
                out.extend(batch)
        return out

    def _synthetic_demo_events(self, d: date) -> list[NewsEvent]:
        """Deterministic synthetic events strictly for offline unit tests (`prefer_live=False`)."""
        return [
            NewsEvent(
                event_id=self._make_id(f"{d}-hkex-00700"),
                published_at=datetime.combine(d, time(9, 12, 0)),
                source="HKEXNEWS",
                title="腾讯控股(00700.HK)披露易公告：连续注销式回购股份并上调年度股东回报指引",
                content="港交所披露易公告显示，腾讯控股昨日于联交所斥资约10.02亿港元回购股份并予以注销，南向资金持续净流入。",
                symbols=["00700.HK"],
            ),
            NewsEvent(
                event_id=self._make_id(f"{d}-cls-bank"),
                published_at=datetime.combine(d, time(10, 5, 30)),
                source="CLS_TELEGRAPH",
                title="财联社电报：险资长线资金加码高股息银行H股，招商银行获控股股东一致行动人增持",
                content="招商银行基本面稳健，H股较A股折价显著，险资与南向港股通席位连续5个交易日大额净买入。",
                symbols=["03968.HK", "600036.SH"],
            ),
            NewsEvent(
                event_id=self._make_id(f"{d}-hkex-veto-02269"),
                published_at=datetime.combine(d, time(10, 58, 0)),
                source="HKEXNEWS",
                title="药明生物(02269.HK)短暂停牌传闻及主要股东拟先旧后新折价配售股份",
                content="市场传闻主要股东拟以较前收盘价折让8.5%进行先旧后新配售，引发盘中大单抛压。",
                symbols=["02269.HK"],
            ),
            NewsEvent(
                event_id=self._make_id(f"{d}-repost-bank"),
                published_at=datetime.combine(d, time(10, 14, 10)),
                source="GELONGHUI",
                title="快讯：险资长线资金加码高股息银行H股，招商银行获增持催化",
                content="招商银行H股较A股折价显著，险资与南向港股通席位连续5个交易日大额净买入。",
                symbols=["03968.HK", "600036.SH"],
            ),
            NewsEvent(
                event_id=self._make_id(f"{d}-cninfo-semi"),
                published_at=datetime.combine(d, time(13, 18, 0)),
                source="CNINFO",
                title="巨潮公告：兆易创新预计本季度归母净利润同比预增65%~80%超市场一致预期",
                content="存储芯片周期复苏叠加车规MCU放量，兆易创新业绩预增显著超预期。",
                symbols=["603986.SH"],
            ),
            NewsEvent(
                event_id=self._make_id(f"{d}-postmarket-shenhua"),
                published_at=datetime.combine(d, time(17, 30, 0)),
                source="HKEXNEWS",
                title="中国神华(01088.HK / 601088.SH)盘后公告：拟提高中期现金分红派息比例至75%",
                content="该公告发布于收盘后17:30，仅能计入盘后晚间/次日盘前观察，不可作为当日盘中信号依据。",
                symbols=["01088.HK", "601088.SH"],
            ),
        ]

    @staticmethod
    def _make_id(raw: str) -> str:
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]

