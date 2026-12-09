from __future__ import annotations

from datetime import date, datetime, time, timedelta
import json
import logging
import re
import urllib.request

logger = logging.getLogger(__name__)


SECTOR_EXPAND_MAP: dict[str, str] = {
    "自动化设": "自动化设备",
    "计算机设": "计算机设备",
    "半导体及": "半导体",
    "光学光电": "光学光电子",
    "汽车零部": "汽车零部件",
    "通用设备": "通用设备",
    "专用设备": "专用设备",
    "通信设备": "通信设备",
    "电网设备": "电网设备",
    "光伏设备": "光伏设备",
    "风电设备": "风电设备",
    "航海装备": "航海装备",
    "航空装备": "航空装备",
    "军工电子": "军工电子",
    "消费电子": "消费电子",
    "白色家电": "白色家电",
    "黑色家电": "黑色家电",
    "医疗器械": "医疗器械",
    "医疗服务": "医疗服务",
    "化学制药": "化学制药",
    "生物制品": "生物制品",
    "软件开发": "软件开发",
    "工程机械": "工程机械",
    "文化传媒": "文化传媒",
    "影视院线": "影视院线",
    "化学制品": "化学制品",
    "化学原料": "化学原料",
    "有色金属": "有色金属",
    "工业金属": "工业金属",
    "小金属": "小金属",
    "贵金属": "贵金属",
    "房地产开": "房地产开发",
    "房地产服": "房地产服务",
    "基础建设": "基础建设",
    "房屋建设": "房屋建设",
    "专业工程": "专业工程",
    "农牧饲渔": "农牧饲渔",
    "食品加工": "食品加工",
    "饮料乳品": "饮料乳品",
    "休闲食品": "休闲食品",
    "商贸零售": "商贸零售",
    "一般零售": "一般零售",
    "旅游及酒": "旅游及酒店",
    "旅游及景": "旅游及景区",
    "计算机应": "计算机应用",
    "通信服务": "通信服务",
    "医疗美容": "医疗美容",
    "中药Ⅱ": "中药",
    "白酒Ⅱ": "白酒",
    "电池Ⅱ": "电池",
    "塑料": "塑料制品",
    "林业": "林业与生态",
    "酒店餐饮": "酒店餐饮",
    "纺织服装": "纺织服装",
    "服装家纺": "服装家纺",
    "包装印刷": "包装印刷",
    "造纸印刷": "造纸印刷",
    "电子化学": "电子化学品",
    "塑料制品": "塑料制品",
    "橡胶制品": "橡胶制品",
    "非金属材": "非金属材料",
    "建筑材料": "建筑材料",
    "建筑装饰": "建筑装饰",
    "装修建材": "装修建材",
    "环境治理": "环境治理",
    "电力行业": "电力",
    "燃气Ⅱ": "燃气",
}


def normalize_sector_name(raw_sector: str | None) -> str:
    if not raw_sector:
        return "综合与其他"
    cleaned = re.sub(r"[ⅠⅡⅢⅣⅤ]+$", "", raw_sector.strip())
    return SECTOR_EXPAND_MAP.get(cleaned, cleaned or "综合与其他")


def classify_macro_theme(sector: str) -> str:
    if any(k in sector for k in ("IT", "软件", "计算机", "互联网", "游戏", "传媒", "影视", "通信", "数字")):
        return "AI算力与数字经济"
    if any(k in sector for k in ("半导体", "元件", "光学", "消费电子", "电子", "芯片", "照明")):
        return "半导体与电子硬件"
    if any(k in sector for k in ("自动化", "电机", "通用设备", "专用设备", "机械", "仪器", "轨交", "机床")):
        return "高端装备与机器人"
    if any(k in sector for k in ("电网", "光伏", "风电", "电池", "电力", "能源", "储能", "电源")):
        return "电力设备与新能源"
    if any(k in sector for k in ("军工", "航空", "航天", "航海", "地面兵装")):
        return "国防军工与商业航天"
    if any(k in sector for k in ("汽车", "商用车", "乘用车", "摩托车")):
        return "汽车与智能驾驶"
    if any(k in sector for k in ("医药", "制药", "中药", "生物", "医疗", "药店")):
        return "医药生物与健康"
    if any(k in sector for k in ("食品", "饮料", "白酒", "零售", "餐饮", "酒店", "旅游", "服装", "纺织", "家电", "家居", "农业", "养殖", "种植")):
        return "大消费与商贸文旅"
    if any(k in sector for k in ("证券", "银行", "保险", "金融", "地产", "房地产", "建筑", "基建", "建材", "装修", "物流", "航运", "港口", "高速")):
        return "大金融与基建交运"
    if any(k in sector for k in ("有色", "金属", "黄金", "煤炭", "石油", "化工", "化学", "钢铁", "塑料", "橡胶", "造纸", "材料", "环保", "环境")):
        return "周期资源与新材料"
    return "综合产业与专精特新"


def format_seal_time(val: int | str | None) -> str:
    if val is None:
        return "09:30:00"
    s = re.sub(r"\D", "", str(val))
    if not s:
        return "09:30:00"
    s = s.zfill(6)[:6]
    return f"{s[:2]}:{s[2:4]}:{s[4:6]}"


class AShareLimitUpProvider:
    """Fetches real-time sealed A-share limit-up stocks, broken limit-up stats, and LV1 orderbooks."""

    EASTMONEY_ZT_URL = (
        "https://push2ex.eastmoney.com/getTopicZTPool"
        "?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt"
        "&Pageindex=0&pagesize=500&sort=fbt:asc&date={date_yyyymmdd}"
    )
    EASTMONEY_ZB_URL = (
        "https://push2ex.eastmoney.com/getTopicZBPool"
        "?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt"
        "&Pageindex=0&pagesize=500&sort=fbt:asc&date={date_yyyymmdd}"
    )

    def __init__(self, prefer_live: bool = True, timeout_sec: float = 7.0) -> None:
        self.prefer_live = prefer_live
        self.timeout_sec = timeout_sec

    @staticmethod
    def resolve_board_meta(code: str, name: str) -> tuple[str, str, str, int, bool]:
        """Returns (std_symbol, tencent_prefix_code, board_type_cn, limit_pct_rule, is_st)."""
        is_st = "ST" in name.upper()
        if code.startswith("688"):
            return f"{code}.SH", f"sh{code}", "科创板 (20%)", 20, is_st
        if code.startswith(("300", "301")):
            return f"{code}.SZ", f"sz{code}", "创业板 (20%)", 20, is_st
        if code.startswith(("8", "43", "92")):
            return f"{code}.BJ", f"bj{code}", "北交所 (30%)", 30, is_st
        if code.startswith(("60", "68")):
            b_cn = "沪市ST (5%)" if is_st else "沪市主板 (10%)"
            return f"{code}.SH", f"sh{code}", b_cn, (5 if is_st else 10), is_st
        b_cn = "深市ST (5%)" if is_st else "深市主板 (10%)"
        return f"{code}.SZ", f"sz{code}", b_cn, (5 if is_st else 10), is_st

    def _probe_authoritative_market_clock(self, fallback_dt: datetime) -> tuple[date, str, bool]:
        """Reads SSE Composite index (sh000001) real-time clock from Tencent LV1."""
        try:
            req = urllib.request.Request(
                "https://qt.gtimg.cn/q=sh000001",
                headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"},
            )
            raw = urllib.request.urlopen(req, timeout=self.timeout_sec).read().decode("gbk", errors="ignore")
            parts = raw.split("~")
            if len(parts) > 30 and len(parts[30]) >= 14:
                ts_str = parts[30][:14]
                mkt_dt = datetime.strptime(ts_str, "%Y%m%d%H%M%S")
                t = mkt_dt.time()
                if time(9, 15) <= t < time(9, 30):
                    return mkt_dt.date(), f"集合竞价时段 ({mkt_dt.strftime('%H:%M:%S')})", True
                if time(9, 30) <= t <= time(11, 31):
                    return mkt_dt.date(), f"早盘连续交易中 ({mkt_dt.strftime('%H:%M:%S')})", True
                if time(11, 31) < t < time(13, 0):
                    return mkt_dt.date(), "午间休市锁定 (11:30 早盘封板快照)", True
                if time(13, 0) <= t <= time(15, 2):
                    return mkt_dt.date(), f"午盘连续交易中 ({mkt_dt.strftime('%H:%M:%S')})", True
                return mkt_dt.date(), f"当日已收盘 ({mkt_dt.strftime('%Y-%m-%d')} 全天封板定格)", False
        except Exception as exc:
            logger.debug(f"SSE clock probe fallback: {exc}")

        return fallback_dt.date(), "盘中/盘后快照", False

    def _fetch_json(self, url: str, referer: str) -> dict | list | None:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
                ),
                "Referer": referer,
                "Accept": "application/json, text/plain, */*",
            },
        )
        with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
            return json.loads(resp.read().decode("utf-8", errors="ignore"))

    def _batch_fetch_tencent_orderbooks(self, tc_codes: list[str]) -> dict[str, dict]:
        """Batch fetches real-time open/high/low/prev_close/bid1/ask1 in 60-symbol chunks."""
        out: dict[str, dict] = {}
        if not tc_codes:
            return out
        chunk_size = 60
        for idx in range(0, len(tc_codes), chunk_size):
            chunk = tc_codes[idx : idx + chunk_size]
            url = f"https://qt.gtimg.cn/q={','.join(chunk)}"
            try:
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"},
                )
                raw = urllib.request.urlopen(req, timeout=self.timeout_sec).read().decode("gbk", errors="ignore")
                for line in raw.strip().splitlines():
                    f = line.split("~")
                    if len(f) < 36:
                        continue
                    code6 = f[2].strip()
                    last = float(f[3] or 0.0)
                    prev_close = float(f[4] or 0.0)
                    open_px = float(f[5] or last)
                    bid1_px = float(f[9] or 0.0)
                    bid1_lots = int(float(f[10] or 0))
                    ask1_lots = int(float(f[20] or 0))
                    high_px = float(f[33] or last)
                    low_px = float(f[34] or open_px)
                    out[code6] = {
                        "last": last,
                        "prev_close": prev_close,
                        "open": open_px,
                        "high": high_px,
                        "low": low_px,
                        "bid1_px": bid1_px,
                        "bid1_lots": bid1_lots,
                        "ask1_lots": ask1_lots,
                    }
            except Exception as exc:
                logger.warning(f"Tencent LV1 batch enrich partial warning: {exc}")
        return out

    def fetch_sealed_limit_up_bundle(self, as_of: datetime | None = None) -> dict:
        now = as_of or datetime.now()
        if not self.prefer_live:
            return self._build_offline_bundle(now)

        mkt_date, session_label, is_live = self._probe_authoritative_market_clock(now)

        # Try authoritative market date first; if pre-open empty, walk back up to 6 days to latest session
        for back_days in range(0, 7):
            query_date = mkt_date - timedelta(days=back_days)
            d_str = query_date.strftime("%Y%m%d")
            try:
                zt_resp = self._fetch_json(
                    self.EASTMONEY_ZT_URL.format(date_yyyymmdd=d_str),
                    referer="https://quote.eastmoney.com/ztb/",
                )
                pool = ((zt_resp or {}).get("data") or {}).get("pool") or []
                if not pool:
                    continue

                zb_pool: list[dict] = []
                try:
                    zb_resp = self._fetch_json(
                        self.EASTMONEY_ZB_URL.format(date_yyyymmdd=d_str),
                        referer="https://quote.eastmoney.com/ztb/",
                    )
                    zb_pool = ((zb_resp or {}).get("data") or {}).get("pool") or []
                except Exception:
                    zb_pool = []

                tc_codes = []
                for row in pool:
                    code = str(row.get("c", "")).strip()
                    name = str(row.get("n", "")).strip()
                    if code:
                        _, tc_code, _, _, _ = self.resolve_board_meta(code, name)
                        tc_codes.append(tc_code)

                lv1_map = self._batch_fetch_tencent_orderbooks(tc_codes)

                sealed_items: list[dict] = []
                for row in pool:
                    code = str(row.get("c", "")).strip()
                    name = str(row.get("n", "")).strip()
                    if not code or not name:
                        continue
                    std_sym, _, board_type, limit_rule, is_st = self.resolve_board_meta(code, name)
                    lv1 = lv1_map.get(code, {})

                    em_px = float(row.get("p") or 0.0) / 1000.0
                    price = float(lv1.get("last") or em_px)
                    pct_chg = float(row.get("zdp") or 0.0)
                    prev_close = float(
                        lv1.get("prev_close")
                        or (price / (1.0 + pct_chg / 100.0) if pct_chg > -99 else price)
                    )
                    open_px = float(lv1.get("open") or price)
                    high_px = float(lv1.get("high") or price)
                    low_px = float(lv1.get("low") or min(open_px, price))

                    # Live seal verification: if currently intraday on same date and ask1_lots > 0 while price dropped off high, skip broken stock
                    ask1_lots = int(lv1.get("ask1_lots") or 0)
                    bid1_lots = int(lv1.get("bid1_lots") or 0)
                    if back_days == 0 and is_live and lv1 and ask1_lots > 0 and price < high_px * 0.996:
                        continue

                    seal_yuan = float(row.get("fund") or 0.0)
                    if bid1_lots > 0 and price > 0 and back_days == 0:
                        # Prefer live LV1 orderbook seal value when fresher
                        lv1_seal_yuan = bid1_lots * 100.0 * price
                        if lv1_seal_yuan > 0:
                            seal_yuan = lv1_seal_yuan
                    elif bid1_lots == 0 and seal_yuan > 0 and price > 0:
                        bid1_lots = int(round(seal_yuan / (price * 100.0)))

                    sector_clean = normalize_sector_name(row.get("hybk"))
                    zttj = row.get("zttj") or {}
                    streak = max(1, int(row.get("lbc") or 1))
                    zt_days = max(streak, int(zttj.get("days") or streak))
                    zt_ct = max(streak, int(zttj.get("ct") or streak))

                    sealed_items.append(
                        {
                            "symbol": std_sym,
                            "code": code,
                            "name": name,
                            "board_type": board_type,
                            "limit_pct_rule": limit_rule,
                            "is_st": is_st,
                            "sector": sector_clean,
                            "macro_theme": classify_macro_theme(sector_clean),
                            "price": round(price, 2),
                            "prev_close": round(prev_close, 2),
                            "open_price": round(open_px, 2),
                            "low_price": round(low_px, 2),
                            "pct_chg": round(pct_chg, 2),
                            "turnover_rate_pct": round(float(row.get("hs") or 0.0), 2),
                            "turnover_cny_mn": round(float(row.get("amount") or 0.0) / 1e6, 2),
                            "float_mkt_cap_bn": round(float(row.get("ltsz") or 0.0) / 1e8, 2),
                            "total_mkt_cap_bn": round(float(row.get("tshare") or row.get("ltsz") or 0.0) / 1e8, 2),
                            "seal_funds_cny_mn": round(seal_yuan / 1e6, 2),
                            "bid1_lots": bid1_lots,
                            "first_seal_time": format_seal_time(row.get("fbt")),
                            "last_seal_time": format_seal_time(row.get("lbt")),
                            "broken_count": int(row.get("zbc") or 0),
                            "streak_count": streak,
                            "zt_days_window": zt_days,
                            "zt_count_in_window": zt_ct,
                        }
                    )

                broken_by_sector: dict[str, int] = {}
                for zb in zb_pool:
                    sec = normalize_sector_name(zb.get("hybk"))
                    broken_by_sector[sec] = broken_by_sector.get(sec, 0) + 1

                eff_label = (
                    session_label
                    if back_days == 0
                    else f"当前盘前/休市 · 展示最近交易日 ({query_date.isoformat()}) 收盘封板池"
                )
                return {
                    "trade_date": query_date.isoformat(),
                    "is_intraday_live": bool(back_days == 0 and is_live),
                    "market_session_label": eff_label,
                    "data_source": "LIVE_EASTMONEY_ZTPOOL_PLUS_TENCENT_LV1",
                    "sealed_items": sealed_items,
                    "total_broken_count": len(zb_pool),
                    "broken_by_sector": broken_by_sector,
                }
            except Exception as exc:
                logger.warning(f"Primary ZTPool query failed on {d_str}: {exc}")
                break

        # Secondary live failover: Sina Market_Center hs_a top gainers + Tencent LV1 exact seal check
        sina_bundle = self._fetch_sina_backup_bundle(mkt_date, session_label, is_live)
        if sina_bundle is not None:
            return sina_bundle

        return self._build_offline_bundle(now)

    def _fetch_sina_backup_bundle(
        self, mkt_date: date, session_label: str, is_live: bool
    ) -> dict | None:
        try:
            candidates = []
            for page in (1, 2):
                url = (
                    "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
                    f"Market_Center.getHQNodeData?page={page}&num=80&sort=changepercent&asc=0&node=hs_a"
                )
                rows = self._fetch_json(url, referer="https://finance.sina.com.cn/")
                if not isinstance(rows, list) or not rows:
                    break
                for r in rows:
                    chg = float(r.get("changepercent") or 0.0)
                    if chg >= 4.8:
                        candidates.append(r)
                if float(rows[-1].get("changepercent") or 0.0) < 9.5:
                    break

            if not candidates:
                return None

            tc_codes = []
            for r in candidates:
                c = str(r.get("code", "")).strip()
                n = str(r.get("name", "")).strip()
                if c:
                    _, tc, _, _, _ = self.resolve_board_meta(c, n)
                    tc_codes.append(tc)
            lv1_map = self._batch_fetch_tencent_orderbooks(tc_codes)

            sealed_items: list[dict] = []
            broken_cnt = 0
            for r in candidates:
                code = str(r.get("code", "")).strip()
                name = str(r.get("name", "")).strip()
                std_sym, _, board_type, limit_rule, is_st = self.resolve_board_meta(code, name)
                lv1 = lv1_map.get(code, {})
                prev_c = float(lv1.get("prev_close") or r.get("settlement") or 0.0)
                if prev_c <= 0:
                    continue
                limit_px = round(prev_c * (1.0 + limit_rule / 100.0) + 1e-6, 2)
                last_px = float(lv1.get("last") or r.get("trade") or 0.0)
                high_px = float(lv1.get("high") or r.get("high") or 0.0)
                ask1_lots = int(lv1.get("ask1_lots") or 0)
                bid1_lots = int(lv1.get("bid1_lots") or 0)

                if abs(last_px - limit_px) <= 0.015 and ask1_lots == 0:
                    seal_mn = round((bid1_lots * 100.0 * last_px) / 1e6, 2)
                    sealed_items.append(
                        {
                            "symbol": std_sym,
                            "code": code,
                            "name": name,
                            "board_type": board_type,
                            "limit_pct_rule": limit_rule,
                            "is_st": is_st,
                            "sector": board_type.split(" ")[0],
                            "macro_theme": "综合产业与专精特新",
                            "price": round(last_px, 2),
                            "prev_close": round(prev_c, 2),
                            "open_price": round(float(lv1.get("open") or r.get("open") or last_px), 2),
                            "low_price": round(float(lv1.get("low") or r.get("low") or last_px), 2),
                            "pct_chg": round(float(r.get("changepercent") or limit_rule), 2),
                            "turnover_rate_pct": round(float(r.get("turnoverratio") or 5.0), 2),
                            "turnover_cny_mn": round(float(r.get("amount") or 0.0) / 1e6, 2),
                            "float_mkt_cap_bn": round(float(r.get("nmc") or 0.0) / 1e4, 2),
                            "total_mkt_cap_bn": round(float(r.get("mktcap") or 0.0) / 1e4, 2),
                            "seal_funds_cny_mn": seal_mn,
                            "bid1_lots": bid1_lots,
                            "first_seal_time": "10:00:00",
                            "last_seal_time": "10:00:00",
                            "broken_count": 0,
                            "streak_count": 1,
                            "zt_days_window": 1,
                            "zt_count_in_window": 1,
                        }
                    )
                elif abs(high_px - limit_px) <= 0.015 and last_px < limit_px:
                    broken_cnt += 1

            return {
                "trade_date": mkt_date.isoformat(),
                "is_intraday_live": is_live,
                "market_session_label": session_label,
                "data_source": "LIVE_SINA_TENCENT_LV1_BACKUP",
                "sealed_items": sealed_items,
                "total_broken_count": broken_cnt,
                "broken_by_sector": {},
            }
        except Exception as exc:
            logger.warning(f"Sina backup limit-up scan failed: {exc}")
            return None

    def _build_offline_bundle(self, now: datetime) -> dict:
        """Deterministic realistic fixture used ONLY in --offline mode and unit tests."""
        sample_rows = [
            {
                "symbol": "300474.SZ",
                "code": "300474",
                "name": "景嘉微",
                "board_type": "创业板 (20%)",
                "limit_pct_rule": 20,
                "is_st": False,
                "sector": "半导体",
                "macro_theme": "半导体与电子硬件",
                "price": 96.48,
                "prev_close": 80.40,
                "open_price": 83.20,
                "low_price": 82.90,
                "pct_chg": 20.00,
                "turnover_rate_pct": 11.45,
                "turnover_cny_mn": 1680.0,
                "float_mkt_cap_bn": 152.0,
                "total_mkt_cap_bn": 188.0,
                "seal_funds_cny_mn": 620.0,
                "bid1_lots": 64262,
                "first_seal_time": "09:38:15",
                "last_seal_time": "09:38:15",
                "broken_count": 0,
                "streak_count": 2,
                "zt_days_window": 2,
                "zt_count_in_window": 2,
            },
            {
                "symbol": "603019.SH",
                "code": "603019",
                "name": "中科曙光",
                "board_type": "沪市主板 (10%)",
                "limit_pct_rule": 10,
                "is_st": False,
                "sector": "计算机设备",
                "macro_theme": "AI算力与数字经济",
                "price": 74.80,
                "prev_close": 68.00,
                "open_price": 70.10,
                "low_price": 69.85,
                "pct_chg": 10.00,
                "turnover_rate_pct": 9.20,
                "turnover_cny_mn": 3250.0,
                "float_mkt_cap_bn": 360.0,
                "total_mkt_cap_bn": 365.0,
                "seal_funds_cny_mn": 980.0,
                "bid1_lots": 131016,
                "first_seal_time": "09:44:20",
                "last_seal_time": "09:44:20",
                "broken_count": 0,
                "streak_count": 2,
                "zt_days_window": 3,
                "zt_count_in_window": 2,
            },
            {
                "symbol": "002049.SZ",
                "code": "002049",
                "name": "紫光国微",
                "board_type": "深市主板 (10%)",
                "limit_pct_rule": 10,
                "is_st": False,
                "sector": "半导体",
                "macro_theme": "半导体与电子硬件",
                "price": 68.20,
                "prev_close": 62.00,
                "open_price": 63.50,
                "low_price": 63.10,
                "pct_chg": 10.00,
                "turnover_rate_pct": 8.60,
                "turnover_cny_mn": 1420.0,
                "float_mkt_cap_bn": 168.0,
                "total_mkt_cap_bn": 172.0,
                "seal_funds_cny_mn": 410.0,
                "bid1_lots": 60117,
                "first_seal_time": "10:02:10",
                "last_seal_time": "10:02:10",
                "broken_count": 0,
                "streak_count": 1,
                "zt_days_window": 1,
                "zt_count_in_window": 1,
            },
            {
                "symbol": "002472.SZ",
                "code": "002472",
                "name": "双环传动",
                "board_type": "深市主板 (10%)",
                "limit_pct_rule": 10,
                "is_st": False,
                "sector": "自动化设备",
                "macro_theme": "高端装备与机器人",
                "price": 33.11,
                "prev_close": 30.10,
                "open_price": 33.11,
                "low_price": 32.40,
                "pct_chg": 10.00,
                "turnover_rate_pct": 12.80,
                "turnover_cny_mn": 1150.0,
                "float_mkt_cap_bn": 92.0,
                "total_mkt_cap_bn": 98.0,
                "seal_funds_cny_mn": 310.0,
                "bid1_lots": 93627,
                "first_seal_time": "09:25:00",
                "last_seal_time": "09:51:30",
                "broken_count": 1,
                "streak_count": 3,
                "zt_days_window": 3,
                "zt_count_in_window": 3,
            },
            {
                "symbol": "600860.SH",
                "code": "600860",
                "name": "京城股份",
                "board_type": "沪市主板 (10%)",
                "limit_pct_rule": 10,
                "is_st": False,
                "sector": "自动化设备",
                "macro_theme": "高端装备与机器人",
                "price": 13.86,
                "prev_close": 12.60,
                "open_price": 12.75,
                "low_price": 12.55,
                "pct_chg": 10.00,
                "turnover_rate_pct": 31.80,
                "turnover_cny_mn": 980.0,
                "float_mkt_cap_bn": 32.0,
                "total_mkt_cap_bn": 41.0,
                "seal_funds_cny_mn": 38.0,
                "bid1_lots": 27417,
                "first_seal_time": "14:38:45",
                "last_seal_time": "14:51:10",
                "broken_count": 3,
                "streak_count": 1,
                "zt_days_window": 1,
                "zt_count_in_window": 1,
            },
        ]
        return {
            "trade_date": now.date().isoformat(),
            "is_intraday_live": False,
            "market_session_label": "离线确定性演练样本池",
            "data_source": "OFFLINE_SYNTHETIC_FIXTURE",
            "sealed_items": sample_rows,
            "total_broken_count": 2,
            "broken_by_sector": {"自动化设备": 1, "化学制品": 1},
        }
