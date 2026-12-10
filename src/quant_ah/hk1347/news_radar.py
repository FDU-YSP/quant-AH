from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
import hashlib
import json
import re
import time as _time
import urllib.parse
import httpx

from quant_ah.hk1347.models import (
    HK1347NewsItem,
    HK1347NewsRadarReport,
    HK1347NewsRuleSpec,
)


RULE_SPECS: list[HK1347NewsRuleSpec] = [
    HK1347NewsRuleSpec(
        rule_id="R1",
        name="晶圆代工景气与稼动率规则",
        bullish_criteria="晶圆提价/涨价、产能满载、稼动率提升、12英寸扩产投产、华力微资产协同、IGBT/功率器件订单饱满、台积电/代工同行营收高增",
        bearish_criteria="代工降价抢单、客户砍单、产能利用率下滑、芯片库存积压、折旧压力激增、成熟制程价格战、行业需求疲软",
        weight_range="-40 ~ +42 分",
    ),
    HK1347NewsRuleSpec(
        rule_id="R2",
        name="财报业绩指引与大行研报规则",
        bullish_criteria="营收/净利超预期或大增、毛利率回升、扭亏为盈、贡献利润增量、大行上调目标价、买入/增持/跑赢大市评级",
        bearish_criteria="业绩不及预期、盈警、净利下滑/亏损扩大、毛利率承压、计提大额减值、大行下调评级或目标价、跑输大市",
        weight_range="-45 ~ +45 分",
    ),
    HK1347NewsRuleSpec(
        rule_id="R3",
        name="港股外资持仓与南向/资本运作规则",
        bullish_criteria="大股东/外资增持、股份回购、南向港股通净买入、科创板融资净买入、大基金增资、战略锁仓、分红派息",
        bearish_criteria="外资/机构减持(含持股比例下调)、股东套现清仓、折价配股融资、限售股大额解禁、沽空比例激增、主力净流出",
        weight_range="-45 ~ +40 分",
    ),
    HK1347NewsRuleSpec(
        rule_id="R4",
        name="产业政策催化 vs 地缘管制一票否决规则",
        bullish_criteria="国产替代加速、国家大基金支持、芯片补贴/税收优惠、关税豁免、并购重组获监管批复",
        bearish_criteria="实体清单、出口管制升级、设备/EDA断供、加征半导体关税、立案调查、违规处罚、停牌核查（触发风控预警）",
        weight_range="-85 ~ +35 分",
    ),
    HK1347NewsRuleSpec(
        rule_id="R5",
        name="半导体赛道与港股盘口共振规则",
        bullish_criteria="半导体/芯片股集体拉升、涨停潮、恒生科技走强、放量突破、AH高折价安全垫显著",
        bearish_criteria="芯片股集体跳水、重挫领跌、恒生科技大幅走弱、跌破均线支撑、冲高回落抛压沉重",
        weight_range="-28 ~ +28 分",
    ),
    HK1347NewsRuleSpec(
        rule_id="R6",
        name="数值语义与持仓变动正则规则",
        bullish_criteria="自动识别『持股比例由X%升至Y%』、『同比/环比增长≥10%』、『板块拉升涨超X%』等定量扩张信号",
        bearish_criteria="自动识别『持股比例由X%降至Y%』(如外资减仓)、『同比/环比下滑≥10%』、『重挫跌超X%』等定量收缩信号",
        weight_range="-32 ~ +32 分",
    ),
]


class HK1347NewsRadar:
    """Real-time multi-source news collector & 6-rule Bullish/Bearish classifier for 01347.HK."""

    _DIRECT_COMPANY_TERMS = ("华虹", "01347", "688347", "华力微", "华力集成", "HUA HONG")
    _SEMI_RELEVANCE_TERMS = (
        "华虹",
        "01347",
        "688347",
        "半导体",
        "芯片",
        "晶圆",
        "代工",
        "中芯",
        "00981",
        "台积电",
        "光刻",
        "存储",
        "功率器件",
        "IGBT",
        "模拟芯片",
        "科创芯片",
        "大基金",
        "恒生科技",
        "港股科技",
        "算力芯片",
        "集成电路",
    )

    _BULL_RULES: list[tuple[str, str, int, tuple[str, ...]]] = [
        (
            "R1",
            "晶圆景气扩张",
            28,
            (
                "晶圆涨价",
                "代工涨价",
                "提价",
                "满载",
                "满产",
                "订单爆满",
                "订单饱满",
                "产能利用率提升",
                "产能利用率保持高位",
                "稼动率回升",
                "稼动率提升",
                "扩产",
                "顺利投产",
                "华力微并入",
                "景气趋势有望延续",
                "景气延续",
                "景气回升",
                "需求旺盛",
                "供不应求",
            ),
        ),
        (
            "R2",
            "业绩与研报看多",
            28,
            (
                "业绩超预期",
                "净利大增",
                "净利润增长",
                "营收增长",
                "销售额增长",
                "扭亏为盈",
                "毛利率提升",
                "毛利率回升",
                "贡献营收与利润增量",
                "利润增量",
                "上调目标价",
                "维持买入",
                "买入评级",
                "增持评级",
                "跑赢大市",
                "强烈推荐",
                "超配",
            ),
        ),
        (
            "R3",
            "资金与股东增配",
            26,
            (
                "增持",
                "加仓",
                "回购",
                "南向资金净买入",
                "港股通净买入",
                "净买入",
                "港股通加仓",
                "大手笔净买入",
                "融资净买入",
                "净流入",
                "大基金增资",
                "战略配售",
                "派息",
                "分红",
                "购买资产",
            ),
        ),
        (
            "R4",
            "政策与国产替代催化",
            24,
            (
                "国产替代",
                "自主可控",
                "芯片补贴",
                "税收优惠",
                "关税豁免",
                "政策扶持",
                "获批",
                "审核通过",
            ),
        ),
        (
            "R5",
            "赛道与盘面走强",
            20,
            (
                "突然爆发",
                "集体拉升",
                "批量拉升",
                "涨停",
                "走强",
                "领涨",
                "大涨",
                "放量突破",
                "历史新高",
                "阶段新高",
                "止跌回升",
                "安全垫显著",
                "高折价安全垫",
            ),
        ),
    ]

    _BEAR_RULES: list[tuple[str, str, int, tuple[str, ...], bool]] = [
        (
            "R4",
            "管制/合规重大利空",
            -58,
            (
                "实体清单",
                "出口管制",
                "制裁",
                "禁令",
                "设备断供",
                "加征关税",
                "立案调查",
                "财务造假",
                "违规处罚",
                "停牌核查",
                "退市风险",
            ),
            True,
        ),
        (
            "R1",
            "晶圆周期承压",
            -28,
            (
                "砍单",
                "降价抢单",
                "价格战",
                "产能过剩",
                "产能利用率下滑",
                "产能利用率下降",
                "稼动率下滑",
                "库存积压",
                "需求疲软",
                "折旧压力",
                "景气下行",
                "行业寒冬",
            ),
            False,
        ),
        (
            "R2",
            "业绩承压/评级下调",
            -30,
            (
                "业绩不及预期",
                "盈利预警",
                "盈警",
                "净利润下滑",
                "净利下滑",
                "净利大跌",
                "亏损扩大",
                "由盈转亏",
                "毛利率下滑",
                "毛利率承压",
                "计提减值",
                "下调目标价",
                "下调评级",
                "卖出评级",
                "跑输大市",
            ),
            False,
        ),
        (
            "R3",
            "股东减持/抽血压力",
            -28,
            (
                "减持",
                "清仓",
                "套现",
                "折价配股",
                "先旧后新",
                "限售股解禁",
                "大额解禁",
                "沽空激增",
                "做空比例",
                "净流出",
                "净卖出",
            ),
            False,
        ),
        (
            "R5",
            "板块走弱/盘口抛压",
            -20,
            (
                "集体跳水",
                "闪崩",
                "跌停",
                "重挫",
                "领跌",
                "大跌",
                "走弱",
                "破位",
                "冲高回落",
                "抛压沉重",
                "回调承压",
            ),
            False,
        ),
    ]

    _STAKE_DROP_RE = re.compile(
        r"持股比例.*?(?:从|由)\s*(\d+(?:\.\d+)?)%\s*(?:降至|减少至|下调至|跌至)\s*(\d+(?:\.\d+)?)%"
    )
    _STAKE_RISE_RE = re.compile(
        r"持股比例.*?(?:从|由)\s*(\d+(?:\.\d+)?)%\s*(?:升至|增至|提高至|上调至)\s*(\d+(?:\.\d+)?)%"
    )
    _YOY_RISE_RE = re.compile(r"(?:同比|环比)(?:增长|大增|暴增|上升|飙升|预增)\s*(\d+(?:\.\d+)?)%")
    _YOY_DROP_RE = re.compile(r"(?:同比|环比)(?:下降|下滑|大跌|减少|锐减|预减)\s*(\d+(?:\.\d+)?)%")
    _PCT_GAIN_RE = re.compile(r"(?:上涨|涨超|拉升涨超|大涨|走高涨)\s*(\d+(?:\.\d+)?)%")
    _PCT_LOSS_RE = re.compile(r"(?:下跌|跌超|重挫|大跌|跳水跌)\s*(\d+(?:\.\d+)?)%")
    _HTML_TAG_RE = re.compile(r"<[^>]+>")

    def __init__(self, prefer_live: bool = True, cache_ttl_seconds: float = 25.0) -> None:
        self.prefer_live = prefer_live
        self.cache_ttl_seconds = cache_ttl_seconds
        self._cache: tuple[float, list[dict]] | None = None
        self._last_good_raw: list[dict] | None = None

    @staticmethod
    def get_rule_specs() -> list[HK1347NewsRuleSpec]:
        return list(RULE_SPECS)

    @classmethod
    def _clean_text(cls, raw: str | None) -> str:
        if not raw:
            return ""
        txt = cls._HTML_TAG_RE.sub("", str(raw))
        return re.sub(r"\s+", " ", txt).strip()

    @classmethod
    def classify_item(
        cls,
        title: str,
        summary: str = "",
        source: str = "实时资讯",
        published_at: str = "",
        url: str = "",
        scope: str | None = None,
    ) -> HK1347NewsItem:
        clean_title = cls._clean_text(title)
        clean_summary = cls._clean_text(summary)
        full_text = f"{clean_title} {clean_summary}"
        upper_text = full_text.upper()

        is_direct = any(k in upper_text for k in cls._DIRECT_COMPANY_TERMS)
        if scope in ("FILING", "RESEARCH", "HK_TECH_TAPE"):
            resolved_scope = scope
        else:
            resolved_scope = "COMPANY" if is_direct else "INDUSTRY"
        scope_cn_map = {
            "COMPANY": "🎯 华虹直属",
            "FILING": "📑 交易所公告",
            "RESEARCH": "📊 机构研报",
            "INDUSTRY": "🔬 芯片/港股链",
            "HK_TECH_TAPE": "⚡ 实时盘口异动",
        }
        scope_cn = scope_cn_map.get(resolved_scope, "🔬 行业关联")

        raw_score = 0.0
        is_veto = False
        matched_rules: list[str] = []
        matched_keywords: list[str] = []

        # 1) Positive keyword rules R1-R5 (headline weighted 1.0x, summary weighted 0.45x to avoid body noise)
        for rule_id, rule_tag, weight, kw_tuple in cls._BULL_RULES:
            t_hits = [kw for kw in kw_tuple if kw in clean_title]
            s_hits = [kw for kw in kw_tuple if kw not in t_hits and kw in clean_summary]
            if t_hits or s_hits:
                mult = 1.0 if t_hits else 0.45
                hits = t_hits + s_hits
                raw_score += (weight + min(8, (len(hits) - 1) * 4)) * mult
                matched_rules.append(f"{rule_id} {rule_tag}")
                matched_keywords.extend(hits[:2])

        # 2) Negative keyword rules R1-R5
        for rule_id, rule_tag, weight, kw_tuple, veto_flag in cls._BEAR_RULES:
            t_hits = [kw for kw in kw_tuple if kw in clean_title]
            s_hits = [kw for kw in kw_tuple if kw not in t_hits and kw in clean_summary]
            if t_hits or s_hits:
                mult = 1.0 if t_hits else 0.45
                hits = t_hits + s_hits
                raw_score += (weight - min(8, (len(hits) - 1) * 4)) * mult
                matched_rules.append(f"{rule_id} {rule_tag}")
                matched_keywords.extend(hits[:2])
                if veto_flag and t_hits:
                    is_veto = True

        # 3) Rule R6: Quantitative regex patterns (institutional stake % & YoY/MoM %)
        m_drop = cls._STAKE_DROP_RE.search(full_text)
        if m_drop:
            raw_score -= 30.0
            matched_rules.append("R6 机构持股比例下调")
            matched_keywords.append(f"持股 {m_drop.group(1)}%→{m_drop.group(2)}%")

        m_rise = cls._STAKE_RISE_RE.search(full_text)
        if m_rise:
            raw_score += 30.0
            matched_rules.append("R6 机构持股比例上调")
            matched_keywords.append(f"持股 {m_rise.group(1)}%→{m_rise.group(2)}%")

        m_yoy_up = cls._YOY_RISE_RE.search(full_text)
        if m_yoy_up:
            pct_val = float(m_yoy_up.group(1))
            raw_score += 24.0 if pct_val >= 20.0 else 15.0
            matched_rules.append("R6 经营指标高增")
            matched_keywords.append(f"增长{pct_val:.1f}%")

        m_yoy_dn = cls._YOY_DROP_RE.search(full_text)
        if m_yoy_dn:
            pct_val = float(m_yoy_dn.group(1))
            raw_score -= 24.0 if pct_val >= 20.0 else 15.0
            matched_rules.append("R6 经营指标下滑")
            matched_keywords.append(f"下滑{pct_val:.1f}%")

        if raw_score == 0.0:
            m_g = cls._PCT_GAIN_RE.search(full_text)
            if m_g and float(m_g.group(1)) >= 1.5:
                raw_score += 18.0
                matched_rules.append("R6 盘面涨幅催化")
                matched_keywords.append(f"+{m_g.group(1)}%")
            m_l = cls._PCT_LOSS_RE.search(full_text)
            if m_l and float(m_l.group(1)) >= 1.5:
                raw_score -= 18.0
                matched_rules.append("R6 盘面跌幅承压")
                matched_keywords.append(f"-{m_l.group(1)}%")

        # Direct 01347.HK / 688347.SH relevance multiplier
        if is_direct and abs(raw_score) > 0:
            raw_score *= 1.22

        impact_score = round(max(-98.0, min(98.0, raw_score)), 1)
        sentiment_unit = round(impact_score / 100.0, 2)

        if is_veto or impact_score <= -35.0:
            polarity = "BEARISH"
            polarity_level = "STRONG_BEARISH"
            polarity_cn = "🚨 重大利空"
        elif impact_score <= -12.0:
            polarity = "BEARISH"
            polarity_level = "BEARISH"
            polarity_cn = "🟢 偏空利空"
        elif impact_score >= 35.0:
            polarity = "BULLISH"
            polarity_level = "STRONG_BULLISH"
            polarity_cn = "🔥 重大利好"
        elif impact_score >= 12.0:
            polarity = "BULLISH"
            polarity_level = "BULLISH"
            polarity_cn = "🔴 偏多利好"
        else:
            polarity = "NEUTRAL"
            polarity_level = "NEUTRAL"
            polarity_cn = "⚖️ 中性资讯"
            if not matched_rules:
                matched_rules.append("常规治理/中性披露")

        dedup_rules = list(dict.fromkeys(matched_rules))
        dedup_kws = list(dict.fromkeys(matched_keywords))[:4]
        event_type = resolved_scope
        news_id = hashlib.md5(f"{published_at[:16]}|{clean_title[:36]}".encode("utf-8")).hexdigest()[:14]

        return HK1347NewsItem(
            news_id=news_id,
            published_at=published_at,
            source=source,
            title=clean_title,
            summary=clean_summary[:140],
            url=url,
            scope=resolved_scope,
            scope_cn=scope_cn,
            polarity=polarity,
            polarity_level=polarity_level,
            polarity_cn=polarity_cn,
            impact_score=impact_score,
            sentiment_score=sentiment_unit,
            event_type=event_type,
            matched_rules=dedup_rules,
            matched_keywords=dedup_kws,
            is_veto=is_veto,
        )

    def _fetch_em_stock_list(self, mtype_code: str, list_type: int, default_scope: str) -> list[dict]:
        url = (
            f"https://np-listapi.eastmoney.com/comm/wap/getListInfo"
            f"?cb=&client=wap&type={list_type}&mTypeAndCode={mtype_code}&pageSize=10&pageIndex=1"
        )
        out: list[dict] = []
        try:
            with httpx.Client(trust_env=False, timeout=3.2, headers={"User-Agent": "Mozilla/5.0"}) as cli:
                resp = cli.get(url)
                if resp.status_code != 200:
                    return out
                items = (resp.json().get("data") or {}).get("list") or []
                for it in items:
                    title = self._clean_text(it.get("Art_Title"))
                    ts = str(it.get("Art_ShowTime") or "").strip()[:16]
                    if not title or not ts:
                        continue
                    media = self._clean_text(it.get("Art_MediaName")) or (
                        "券商研报" if list_type == 2 else "东方财富资讯"
                    )
                    art_url = str(it.get("Art_Url") or it.get("Art_OriginUrl") or "").strip()
                    out.append(
                        {
                            "published_at": ts,
                            "source": media,
                            "title": title,
                            "summary": "",
                            "url": art_url,
                            "scope": default_scope,
                        }
                    )
        except Exception:
            pass
        return out

    def _fetch_em_company_search(self) -> list[dict]:
        out: list[dict] = []
        param = json.dumps(
            {
                "uid": "",
                "keyword": "华虹半导体",
                "type": ["cmsArticleWebOld"],
                "client": "web",
                "clientType": "web",
                "clientVersion": "curr",
                "param": {
                    "cmsArticleWebOld": {
                        "searchScope": "default",
                        "sort": "default",
                        "pageIndex": 1,
                        "pageSize": 8,
                        "preTag": "",
                        "postTag": "",
                    }
                },
            },
            ensure_ascii=False,
        )
        url = "https://search-api-web.eastmoney.com/search/jsonp?cb=jQuery&param=" + urllib.parse.quote(param)
        try:
            with httpx.Client(
                trust_env=False,
                timeout=3.2,
                headers={"User-Agent": "Mozilla/5.0", "Referer": "https://so.eastmoney.com/"},
            ) as cli:
                resp = cli.get(url)
                txt = resp.text
                if "(" in txt and ")" in txt:
                    payload = json.loads(txt[txt.index("(") + 1 : txt.rindex(")")])
                    rows = (payload.get("result") or {}).get("cmsArticleWebOld") or []
                    for r in rows:
                        title = self._clean_text(r.get("title"))
                        content = self._clean_text(r.get("content"))
                        ts = str(r.get("date") or "").strip()[:16]
                        media = self._clean_text(r.get("mediaName")) or "港股资讯"
                        if title and ts:
                            out.append(
                                {
                                    "published_at": ts,
                                    "source": media,
                                    "title": title,
                                    "summary": content[:120],
                                    "url": str(r.get("url") or "").strip(),
                                    "scope": "COMPANY",
                                }
                            )
        except Exception:
            pass
        return out

    def _fetch_sse_hk_notices(self) -> list[dict]:
        url = (
            "https://np-anotice-stock.eastmoney.com/api/security/ann"
            "?sr=-1&page_size=6&page_index=1&ann_type=A,HK&client_source=web&stock_list=688347"
        )
        out: list[dict] = []
        try:
            with httpx.Client(
                trust_env=False,
                timeout=3.2,
                headers={"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"},
            ) as cli:
                resp = cli.get(url)
                rows = ((resp.json().get("data") or {}).get("list")) or []
                for r in rows[:5]:
                    title = self._clean_text(r.get("title"))
                    ndate = str(r.get("notice_date") or "").strip()[:10]
                    art_code = str(r.get("art_code") or "").strip()
                    n_url = (
                        f"https://data.eastmoney.com/notices/detail/688347/{art_code}.html"
                        if art_code
                        else ""
                    )
                    if title and ndate:
                        out.append(
                            {
                                "published_at": f"{ndate} 08:00",
                                "source": "上交所/港交所公告",
                                "title": title,
                                "summary": "华虹公司(688347.SH) / 华虹半导体(01347.HK) 监管披露文件",
                                "url": n_url,
                                "scope": "FILING",
                            }
                        )
        except Exception:
            pass
        return out

    def _fetch_sina_7x24_semi_wire(self) -> list[dict]:
        out: list[dict] = []
        try:
            with httpx.Client(trust_env=False, timeout=3.2, headers={"User-Agent": "Mozilla/5.0"}) as cli:
                for tag_id in (0, 3, 6):
                    u = (
                        f"https://zhibo.sina.com.cn/api/zhibo/feed"
                        f"?page=1&page_size=30&zhibo_id=152&tag_id={tag_id}&dire=f&dpc=1"
                    )
                    resp = cli.get(u)
                    if resp.status_code != 200:
                        continue
                    lst = (((resp.json().get("result") or {}).get("data") or {}).get("feed") or {}).get("list") or []
                    for it in lst:
                        rich = self._clean_text(it.get("rich_text"))
                        if not rich:
                            continue
                        if not any(term in rich for term in self._SEMI_RELEVANCE_TERMS):
                            continue
                        # Split 【Title】Body if bracketed
                        title = rich
                        summary = ""
                        if rich.startswith("【") and "】" in rich:
                            idx = rich.index("】")
                            title = rich[1:idx].strip()
                            summary = rich[idx + 1 :].strip()
                        elif len(rich) > 54:
                            title = rich[:52] + "…"
                            summary = rich
                        ts = str(it.get("create_time") or "").strip()[:16]
                        doc_url = str(it.get("docurl") or "").strip()
                        is_direct = any(k in rich.upper() for k in self._DIRECT_COMPANY_TERMS)
                        out.append(
                            {
                                "published_at": ts,
                                "source": "新浪7×24实时电报",
                                "title": title,
                                "summary": summary[:120],
                                "url": doc_url,
                                "scope": "COMPANY" if is_direct else "INDUSTRY",
                            }
                        )
        except Exception:
            pass
        return out

    def _build_live_tape_signals(
        self,
        as_of: datetime,
        quote_snap: dict | None,
        peer_bundle: dict | None,
    ) -> list[dict]:
        """Generates real-time cross-market & intraday microstructure signals refreshed on every tick."""
        if not quote_snap:
            return []
        ts_str = as_of.strftime("%Y-%m-%d %H:%M")
        signals: list[dict] = []

        last_px = float(quote_snap.get("last", 0.0) or 0.0)
        vwap_px = float(quote_snap.get("vwap", 0.0) or 0.0)
        pct_chg = float(quote_snap.get("pct_chg", 0.0) or 0.0)

        if last_px > 0 and vwap_px > 0:
            vwap_gap = ((last_px - vwap_px) / vwap_px) * 100.0
            if pct_chg >= 1.5 or vwap_gap >= 0.8:
                signals.append(
                    {
                        "published_at": ts_str,
                        "source": "港交所LV1盘口雷达",
                        "title": f"01347.HK 盘中走强涨 {pct_chg:+.2f}%，现价稳站均价线 VWAP ({vwap_px:.2f}) 上方",
                        "summary": f"实时现价 {last_px:.2f} HKD 高于日内均价 {vwap_gap:+.2f}%，港股买盘承接动能偏强。",
                        "url": "",
                        "scope": "HK_TECH_TAPE",
                    }
                )
            elif pct_chg <= -1.5 or vwap_gap <= -0.8:
                signals.append(
                    {
                        "published_at": ts_str,
                        "source": "港交所LV1盘口雷达",
                        "title": f"01347.HK 日内回调走弱 ({pct_chg:+.2f}%)，现价承压于均价线 VWAP ({vwap_px:.2f}) 下方",
                        "summary": f"实时现价 {last_px:.2f} HKD 偏离均价 {vwap_gap:+.2f}%，短线冲高回落抛压需等企稳。",
                        "url": "",
                        "scope": "HK_TECH_TAPE",
                    }
                )

        if peer_bundle and last_px > 0:
            a_q = peer_bundle.get("a688347")
            fx = float(peer_bundle.get("fx_hkd_cny", 0.91) or 0.91)
            if a_q and float(a_q.get("last", 0.0) or 0.0) > 0:
                a_px = float(a_q["last"])
                h_disc = (1.0 - (last_px * fx) / a_px) * 100.0
                if h_disc >= 50.0:
                    signals.append(
                        {
                            "published_at": ts_str,
                            "source": "AH跨市场比价监控",
                            "title": f"华虹港股较科创板 688347.SH 深度折价 {h_disc:.1f}%，具备高折价安全垫",
                            "summary": f"科创板现价 ¥{a_px:.2f}，港股折合人民币约 ¥{last_px * fx:.2f}，南向港股通比价吸引力突出。",
                            "url": "",
                            "scope": "HK_TECH_TAPE",
                        }
                    )
            hstech = peer_bundle.get("hstech")
            if hstech and hstech.get("pct_chg") is not None:
                hs_pct = float(hstech["pct_chg"])
                if hs_pct >= 1.5:
                    signals.append(
                        {
                            "published_at": ts_str,
                            "source": "港股科技风向标",
                            "title": f"恒生科技指数走强上涨 {hs_pct:.2f}%，港股半导体板块情绪升温",
                            "summary": "外资与南向风险偏好同步回暖，利于高弹性晶圆代工龙头估值修复。",
                            "url": "",
                            "scope": "HK_TECH_TAPE",
                        }
                    )
                elif hs_pct <= -1.5:
                    signals.append(
                        {
                            "published_at": ts_str,
                            "source": "港股科技风向标",
                            "title": f"恒生科技指数走弱下跌 {abs(hs_pct):.2f}%，港股科技成长板块短线承压",
                            "summary": "港股科技指数回调对高 Beta 半导体标的形成日内估值压制，谨防追高。",
                            "url": "",
                            "scope": "HK_TECH_TAPE",
                        }
                    )
        return signals

    @staticmethod
    def _build_offline_raw_items(as_of: datetime) -> list[dict]:
        d_str = as_of.strftime("%Y-%m-%d")
        prev_str = (as_of - timedelta(days=1)).strftime("%Y-%m-%d")
        return [
            {
                "published_at": f"{d_str} 11:25",
                "source": "港交所/科创板资讯",
                "title": "华虹半导体(01347.HK)：无锡12英寸特色工艺晶圆厂产能利用率保持高位，功率器件订单饱满",
                "summary": "车规级IGBT及模拟电源管理芯片代工需求持续回暖，稼动率稳居行业前列。",
                "url": "",
                "scope": "COMPANY",
            },
            {
                "published_at": f"{d_str} 10:40",
                "source": "新浪7×24实时电报",
                "title": "晶圆代工龙头月度销售额同比增长63.5%，半导体板块集体拉升走强",
                "summary": "AI算力及边缘侧电源管理芯片拉货动能超预期，带动港股芯片股放量走高。",
                "url": "",
                "scope": "INDUSTRY",
            },
            {
                "published_at": f"{d_str} 09:50",
                "source": "券商研报",
                "title": "华虹宏力(01347.HK)：华力微并入有望贡献营收与利润增量，维持买入评级",
                "summary": "机构看好公司双12英寸产线释放及高AH折价安全垫下的估值修复弹性。",
                "url": "",
                "scope": "RESEARCH",
            },
            {
                "published_at": f"{prev_str} 18:15",
                "source": "港交所权益披露",
                "title": "外资机构在华虹半导体(01347.HK)的H股持股比例从5.20%降至4.82%",
                "summary": "海外被动型基金阶段性调仓减持，短线对港股外资盘口形成一定抛压。",
                "url": "",
                "scope": "COMPANY",
            },
            {
                "published_at": f"{prev_str} 16:30",
                "source": "行业风险观察",
                "title": "部分成熟制程代工环节仍面临折旧压力与海外关税不确定性扰动",
                "summary": "新产线爬坡期折旧计提增加，短线毛利率修复斜率需跟踪晶圆ASP提价进度。",
                "url": "",
                "scope": "INDUSTRY",
            },
            {
                "published_at": f"{prev_str} 08:30",
                "source": "上交所/港交所公告",
                "title": "华虹宏力：关于日常关联交易框架协议及董事会例行治理事项的公告",
                "summary": "常规公司治理与经营框架续签披露。",
                "url": "",
                "scope": "FILING",
            },
        ]

    def fetch_radar_report(
        self,
        as_of: datetime | None = None,
        force_refresh: bool = False,
        quote_snap: dict | None = None,
        peer_bundle: dict | None = None,
    ) -> HK1347NewsRadarReport:
        now = as_of or datetime.now()
        data_mode = "OFFLINE_DEMO"

        if not self.prefer_live:
            raw_items = self._build_offline_raw_items(now)
        else:
            now_mono = _time.monotonic()
            if (
                not force_refresh
                and self._cache is not None
                and (now_mono - self._cache[0]) < self.cache_ttl_seconds
            ):
                raw_items = list(self._cache[1])
                data_mode = "LIVE_CACHED_25S"
            else:
                fetched: list[dict] = []
                with ThreadPoolExecutor(max_workers=5) as pool:
                    f_hk_news = pool.submit(self._fetch_em_stock_list, "116.01347", 1, "COMPANY")
                    f_sh_news = pool.submit(self._fetch_em_stock_list, "1.688347", 1, "COMPANY")
                    f_research = pool.submit(self._fetch_em_stock_list, "116.01347", 2, "RESEARCH")
                    f_search = pool.submit(self._fetch_em_company_search)
                    f_notices = pool.submit(self._fetch_sse_hk_notices)
                    f_wire = pool.submit(self._fetch_sina_7x24_semi_wire)

                    for fut in (f_hk_news, f_sh_news, f_research, f_search, f_notices, f_wire):
                        try:
                            fetched.extend(fut.result(timeout=4.0))
                        except Exception:
                            pass

                if fetched:
                    self._cache = (now_mono, fetched)
                    self._last_good_raw = list(fetched)
                    raw_items = fetched
                    data_mode = "LIVE_MULTI_SOURCE"
                elif self._last_good_raw:
                    raw_items = list(self._last_good_raw)
                    data_mode = "LIVE_CACHED_FALLBACK"
                else:
                    raw_items = self._build_offline_raw_items(now)
                    data_mode = "OFFLINE_FALLBACK"

        combined_raw = self._build_live_tape_signals(now, quote_snap, peer_bundle) + raw_items

        # Deduplicate normalized headlines and classify every item through R1-R6 rules
        seen_keys: set[str] = set()
        classified: list[HK1347NewsItem] = []
        for raw in combined_raw:
            t_clean = self._clean_text(raw.get("title", ""))
            if len(t_clean) < 6:
                continue
            norm_key = re.sub(r"[\W_]+", "", t_clean)[:26]
            if norm_key in seen_keys:
                continue
            seen_keys.add(norm_key)
            classified.append(
                self.classify_item(
                    title=t_clean,
                    summary=str(raw.get("summary") or ""),
                    source=str(raw.get("source") or "财经快讯"),
                    published_at=str(raw.get("published_at") or now.strftime("%Y-%m-%d %H:%M")),
                    url=str(raw.get("url") or ""),
                    scope=raw.get("scope"),
                )
            )

        # Sort newest first while preserving direct 01347.HK/688347.SH company/filing/research items
        classified.sort(key=lambda x: x.published_at, reverse=True)
        direct_pool = [x for x in classified if x.scope in ("COMPANY", "FILING", "RESEARCH")][:12]
        direct_ids = {x.news_id for x in direct_pool}
        other_pool = [x for x in classified if x.news_id not in direct_ids][:16]
        classified = sorted(direct_pool + other_pool, key=lambda x: x.published_at, reverse=True)[:26]

        bullish_items = [x for x in classified if x.polarity == "BULLISH"]
        bearish_items = [x for x in classified if x.polarity == "BEARISH"]
        neutral_items = [x for x in classified if x.polarity == "NEUTRAL"]
        veto_count = sum(1 for x in classified if x.is_veto)

        bull_power = sum(abs(x.impact_score) for x in bullish_items)
        bear_power = sum(abs(x.impact_score) for x in bearish_items)
        total_power = bull_power + bear_power

        if total_power > 0:
            bull_ratio = round((bull_power / total_power) * 100.0, 1)
            bear_ratio = round(100.0 - bull_ratio, 1)
            net_idx = round(((bull_power - bear_power) / max(total_power, 60.0)) * 100.0, 1)
            net_idx = max(-100.0, min(100.0, net_idx))
        else:
            bull_ratio = 50.0
            bear_ratio = 50.0
            net_idx = 0.0

        if veto_count > 0:
            barometer_cn = "🚨 检测到重大利空/管制预警 · 严控仓位"
        elif net_idx >= 35.0:
            barometer_cn = "🔥 利好催化占优 · 景气与资金共振偏多"
        elif net_idx >= 12.0:
            barometer_cn = "🔴 消息面温和偏多 · 支撑低吸操作"
        elif net_idx <= -35.0:
            barometer_cn = "⚡ 利空消息压制明显 · 谨慎防守不盲目抄底"
        elif net_idx <= -12.0:
            barometer_cn = "🟢 消息面偏空分歧 · 严守止损与买点纪律"
        else:
            barometer_cn = "⚖️ 多空消息相对均衡 · 聚焦日内 VWAP 量价"

        return HK1347NewsRadarReport(
            refreshed_at=now.strftime("%Y-%m-%d %H:%M:%S"),
            data_mode=data_mode,
            auto_refresh_seconds=30,
            total_count=len(classified),
            bullish_count=len(bullish_items),
            bearish_count=len(bearish_items),
            neutral_count=len(neutral_items),
            veto_count=veto_count,
            net_sentiment_index=net_idx,
            barometer_label_cn=barometer_cn,
            bull_ratio_pct=bull_ratio,
            bear_ratio_pct=bear_ratio,
            rules=self.get_rule_specs(),
            bullish_items=bullish_items,
            bearish_items=bearish_items,
            neutral_items=neutral_items,
            all_items=classified,
        )
