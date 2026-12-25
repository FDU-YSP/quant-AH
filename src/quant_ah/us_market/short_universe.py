from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import uuid

from quant_ah.core.config import DATA_DIR
from quant_ah.us_market.models import USSecurityInfo


# 90 high-liquidity, high-beta US equities across 9 major sectors for short-term overbought/short screening.
SHORT_SCREEN_UNIVERSE: list[USSecurityInfo] = [
    # 1. AI算力与半导体 (15)
    USSecurityInfo(symbol="NVDA", tencent_kline_code="NVDA.OQ", name="英伟达", english_name="NVIDIA", exchange="NASDAQ", sector="AI算力与半导体"),
    USSecurityInfo(symbol="AVGO", tencent_kline_code="AVGO.OQ", name="博通", english_name="Broadcom", exchange="NASDAQ", sector="AI算力与半导体"),
    USSecurityInfo(symbol="AMD", tencent_kline_code="AMD.OQ", name="超威半导体", english_name="AMD", exchange="NASDAQ", sector="AI算力与半导体"),
    USSecurityInfo(symbol="TSM", tencent_kline_code="TSM.N", name="台积电", english_name="TSMC", exchange="NYSE", sector="AI算力与半导体"),
    USSecurityInfo(symbol="ASML", tencent_kline_code="ASML.OQ", name="阿斯麦", english_name="ASML", exchange="NASDAQ", sector="AI算力与半导体"),
    USSecurityInfo(symbol="MU", tencent_kline_code="MU.OQ", name="美光科技", english_name="Micron", exchange="NASDAQ", sector="AI算力与半导体"),
    USSecurityInfo(symbol="ARM", tencent_kline_code="ARM.OQ", name="Arm", english_name="Arm Holdings", exchange="NASDAQ", sector="AI算力与半导体"),
    USSecurityInfo(symbol="MRVL", tencent_kline_code="MRVL.OQ", name="迈威尔科技", english_name="Marvell", exchange="NASDAQ", sector="AI算力与半导体"),
    USSecurityInfo(symbol="SMCI", tencent_kline_code="SMCI.OQ", name="超微电脑", english_name="Super Micro", exchange="NASDAQ", sector="AI算力与半导体"),
    USSecurityInfo(symbol="LRCX", tencent_kline_code="LRCX.OQ", name="泛林集团", english_name="Lam Research", exchange="NASDAQ", sector="AI算力与半导体"),
    USSecurityInfo(symbol="AMAT", tencent_kline_code="AMAT.OQ", name="应用材料", english_name="Applied Materials", exchange="NASDAQ", sector="AI算力与半导体"),
    USSecurityInfo(symbol="KLAC", tencent_kline_code="KLAC.OQ", name="科磊", english_name="KLA Corp", exchange="NASDAQ", sector="AI算力与半导体"),
    USSecurityInfo(symbol="QCOM", tencent_kline_code="QCOM.OQ", name="高通", english_name="Qualcomm", exchange="NASDAQ", sector="AI算力与半导体"),
    USSecurityInfo(symbol="INTC", tencent_kline_code="INTC.OQ", name="英特尔", english_name="Intel", exchange="NASDAQ", sector="AI算力与半导体"),
    USSecurityInfo(symbol="ALAB", tencent_kline_code="ALAB.OQ", name="Astera Labs", english_name="Astera Labs", exchange="NASDAQ", sector="AI算力与半导体"),

    # 2. AI软件与云计算 (15)
    USSecurityInfo(symbol="PLTR", tencent_kline_code="PLTR.OQ", name="Palantir", english_name="Palantir", exchange="NASDAQ", sector="AI软件与云计算"),
    USSecurityInfo(symbol="APP", tencent_kline_code="APP.OQ", name="AppLovin", english_name="AppLovin", exchange="NASDAQ", sector="AI软件与云计算"),
    USSecurityInfo(symbol="CRWD", tencent_kline_code="CRWD.OQ", name="CrowdStrike", english_name="CrowdStrike", exchange="NASDAQ", sector="AI软件与云计算"),
    USSecurityInfo(symbol="NET", tencent_kline_code="NET.N", name="Cloudflare", english_name="Cloudflare", exchange="NYSE", sector="AI软件与云计算"),
    USSecurityInfo(symbol="SNOW", tencent_kline_code="SNOW.N", name="Snowflake", english_name="Snowflake", exchange="NYSE", sector="AI软件与云计算"),
    USSecurityInfo(symbol="DDOG", tencent_kline_code="DDOG.OQ", name="Datadog", english_name="Datadog", exchange="NASDAQ", sector="AI软件与云计算"),
    USSecurityInfo(symbol="MDB", tencent_kline_code="MDB.OQ", name="MongoDB", english_name="MongoDB", exchange="NASDAQ", sector="AI软件与云计算"),
    USSecurityInfo(symbol="PANW", tencent_kline_code="PANW.OQ", name="派拓网络", english_name="Palo Alto", exchange="NASDAQ", sector="AI软件与云计算"),
    USSecurityInfo(symbol="ZS", tencent_kline_code="ZS.OQ", name="Zscaler", english_name="Zscaler", exchange="NASDAQ", sector="AI软件与云计算"),
    USSecurityInfo(symbol="FTNT", tencent_kline_code="FTNT.OQ", name="飞塔", english_name="Fortinet", exchange="NASDAQ", sector="AI软件与云计算"),
    USSecurityInfo(symbol="NOW", tencent_kline_code="NOW.N", name="ServiceNow", english_name="ServiceNow", exchange="NYSE", sector="AI软件与云计算"),
    USSecurityInfo(symbol="CRM", tencent_kline_code="CRM.N", name="赛富时", english_name="Salesforce", exchange="NYSE", sector="AI软件与云计算"),
    USSecurityInfo(symbol="ORCL", tencent_kline_code="ORCL.N", name="甲骨文", english_name="Oracle", exchange="NYSE", sector="AI软件与云计算"),
    USSecurityInfo(symbol="ADBE", tencent_kline_code="ADBE.OQ", name="Adobe", english_name="Adobe", exchange="NASDAQ", sector="AI软件与云计算"),
    USSecurityInfo(symbol="TTD", tencent_kline_code="TTD.OQ", name="The Trade Desk", english_name="Trade Desk", exchange="NASDAQ", sector="AI软件与云计算"),

    # 3. 科技巨头与互联网 (10)
    USSecurityInfo(symbol="AAPL", tencent_kline_code="AAPL.OQ", name="苹果", english_name="Apple", exchange="NASDAQ", sector="科技巨头与互联网"),
    USSecurityInfo(symbol="MSFT", tencent_kline_code="MSFT.OQ", name="微软", english_name="Microsoft", exchange="NASDAQ", sector="科技巨头与互联网"),
    USSecurityInfo(symbol="GOOGL", tencent_kline_code="GOOGL.OQ", name="谷歌-A", english_name="Alphabet", exchange="NASDAQ", sector="科技巨头与互联网"),
    USSecurityInfo(symbol="AMZN", tencent_kline_code="AMZN.OQ", name="亚马逊", english_name="Amazon", exchange="NASDAQ", sector="科技巨头与互联网"),
    USSecurityInfo(symbol="META", tencent_kline_code="META.OQ", name="Meta", english_name="Meta Platforms", exchange="NASDAQ", sector="科技巨头与互联网"),
    USSecurityInfo(symbol="NFLX", tencent_kline_code="NFLX.OQ", name="奈飞", english_name="Netflix", exchange="NASDAQ", sector="科技巨头与互联网"),
    USSecurityInfo(symbol="SPOT", tencent_kline_code="SPOT.N", name="Spotify", english_name="Spotify", exchange="NYSE", sector="科技巨头与互联网"),
    USSecurityInfo(symbol="UBER", tencent_kline_code="UBER.N", name="优步", english_name="Uber", exchange="NYSE", sector="科技巨头与互联网"),
    USSecurityInfo(symbol="ABNB", tencent_kline_code="ABNB.OQ", name="爱彼迎", english_name="Airbnb", exchange="NASDAQ", sector="科技巨头与互联网"),
    USSecurityInfo(symbol="DASH", tencent_kline_code="DASH.OQ", name="DoorDash", english_name="DoorDash", exchange="NASDAQ", sector="科技巨头与互联网"),

    # 4. 加密资产与金融科技 (10)
    USSecurityInfo(symbol="MSTR", tencent_kline_code="MSTR.OQ", name="微策略", english_name="Strategy", exchange="NASDAQ", sector="加密与金融科技"),
    USSecurityInfo(symbol="COIN", tencent_kline_code="COIN.OQ", name="Coinbase", english_name="Coinbase", exchange="NASDAQ", sector="加密与金融科技"),
    USSecurityInfo(symbol="HOOD", tencent_kline_code="HOOD.OQ", name="Robinhood", english_name="Robinhood", exchange="NASDAQ", sector="加密与金融科技"),
    USSecurityInfo(symbol="MARA", tencent_kline_code="MARA.OQ", name="MARA Holdings", english_name="MARA", exchange="NASDAQ", sector="加密与金融科技"),
    USSecurityInfo(symbol="RIOT", tencent_kline_code="RIOT.OQ", name="Riot Platforms", english_name="Riot", exchange="NASDAQ", sector="加密与金融科技"),
    USSecurityInfo(symbol="CLSK", tencent_kline_code="CLSK.OQ", name="CleanSpark", english_name="CleanSpark", exchange="NASDAQ", sector="加密与金融科技"),
    USSecurityInfo(symbol="SOFI", tencent_kline_code="SOFI.OQ", name="SoFi", english_name="SoFi Tech", exchange="NASDAQ", sector="加密与金融科技"),
    USSecurityInfo(symbol="AFRM", tencent_kline_code="AFRM.OQ", name="Affirm", english_name="Affirm", exchange="NASDAQ", sector="加密与金融科技"),
    USSecurityInfo(symbol="UPST", tencent_kline_code="UPST.OQ", name="Upstart", english_name="Upstart", exchange="NASDAQ", sector="加密与金融科技"),
    USSecurityInfo(symbol="PYPL", tencent_kline_code="PYPL.OQ", name="PayPal", english_name="PayPal", exchange="NASDAQ", sector="加密与金融科技"),

    # 5. 电车、航天与军工 (9)
    USSecurityInfo(symbol="TSLA", tencent_kline_code="TSLA.OQ", name="特斯拉", english_name="Tesla", exchange="NASDAQ", sector="电车航天与高端制造"),
    USSecurityInfo(symbol="RIVN", tencent_kline_code="RIVN.OQ", name="Rivian", english_name="Rivian", exchange="NASDAQ", sector="电车航天与高端制造"),
    USSecurityInfo(symbol="LCID", tencent_kline_code="LCID.OQ", name="Lucid", english_name="Lucid Group", exchange="NASDAQ", sector="电车航天与高端制造"),
    USSecurityInfo(symbol="RKLB", tencent_kline_code="RKLB.OQ", name="Rocket Lab", english_name="Rocket Lab", exchange="NASDAQ", sector="电车航天与高端制造"),
    USSecurityInfo(symbol="ASTS", tencent_kline_code="ASTS.OQ", name="AST SpaceMobile", english_name="ASTS", exchange="NASDAQ", sector="电车航天与高端制造"),
    USSecurityInfo(symbol="JOBY", tencent_kline_code="JOBY.N", name="Joby Aviation", english_name="Joby", exchange="NYSE", sector="电车航天与高端制造"),
    USSecurityInfo(symbol="ACHR", tencent_kline_code="ACHR.N", name="Archer Aviation", english_name="Archer", exchange="NYSE", sector="电车航天与高端制造"),
    USSecurityInfo(symbol="BA", tencent_kline_code="BA.N", name="波音", english_name="Boeing", exchange="NYSE", sector="电车航天与高端制造"),
    USSecurityInfo(symbol="GE", tencent_kline_code="GE.N", name="GE航空", english_name="GE Aerospace", exchange="NYSE", sector="电车航天与高端制造"),

    # 6. 核电、电力与新能源 (7)
    USSecurityInfo(symbol="VST", tencent_kline_code="VST.N", name="Vistra能源", english_name="Vistra", exchange="NYSE", sector="核电与新能源"),
    USSecurityInfo(symbol="CEG", tencent_kline_code="CEG.OQ", name="星座能源", english_name="Constellation", exchange="NASDAQ", sector="核电与新能源"),
    USSecurityInfo(symbol="GEV", tencent_kline_code="GEV.N", name="GE Vernova", english_name="GE Vernova", exchange="NYSE", sector="核电与新能源"),
    USSecurityInfo(symbol="OKLO", tencent_kline_code="OKLO.N", name="Oklo核电", english_name="Oklo", exchange="NYSE", sector="核电与新能源"),
    USSecurityInfo(symbol="SMR", tencent_kline_code="SMR.N", name="NuScale核电", english_name="NuScale", exchange="NYSE", sector="核电与新能源"),
    USSecurityInfo(symbol="ENPH", tencent_kline_code="ENPH.OQ", name="Enphase", english_name="Enphase Energy", exchange="NASDAQ", sector="核电与新能源"),
    USSecurityInfo(symbol="FSLR", tencent_kline_code="FSLR.OQ", name="第一太阳能", english_name="First Solar", exchange="NASDAQ", sector="核电与新能源"),

    # 7. 消费零售与文娱 (9)
    USSecurityInfo(symbol="COST", tencent_kline_code="COST.OQ", name="好市多", english_name="Costco", exchange="NASDAQ", sector="消费零售与文娱"),
    USSecurityInfo(symbol="WMT", tencent_kline_code="WMT.N", name="沃尔玛", english_name="Walmart", exchange="NYSE", sector="消费零售与文娱"),
    USSecurityInfo(symbol="LULU", tencent_kline_code="LULU.OQ", name="Lululemon", english_name="Lululemon", exchange="NASDAQ", sector="消费零售与文娱"),
    USSecurityInfo(symbol="CMG", tencent_kline_code="CMG.N", name="Chipotle", english_name="Chipotle", exchange="NYSE", sector="消费零售与文娱"),
    USSecurityInfo(symbol="CAVA", tencent_kline_code="CAVA.N", name="CAVA", english_name="CAVA Group", exchange="NYSE", sector="消费零售与文娱"),
    USSecurityInfo(symbol="CELH", tencent_kline_code="CELH.OQ", name="Celsius", english_name="Celsius", exchange="NASDAQ", sector="消费零售与文娱"),
    USSecurityInfo(symbol="DKNG", tencent_kline_code="DKNG.OQ", name="DraftKings", english_name="DraftKings", exchange="NASDAQ", sector="消费零售与文娱"),
    USSecurityInfo(symbol="RBLX", tencent_kline_code="RBLX.N", name="Roblox", english_name="Roblox", exchange="NYSE", sector="消费零售与文娱"),
    USSecurityInfo(symbol="SHOP", tencent_kline_code="SHOP.N", name="Shopify", english_name="Shopify", exchange="NYSE", sector="消费零售与文娱"),

    # 8. 医药与GLP-1 (7)
    USSecurityInfo(symbol="LLY", tencent_kline_code="LLY.N", name="礼来", english_name="Eli Lilly", exchange="NYSE", sector="医药与医疗科技"),
    USSecurityInfo(symbol="NVO", tencent_kline_code="NVO.N", name="诺和诺德", english_name="Novo Nordisk", exchange="NYSE", sector="医药与医疗科技"),
    USSecurityInfo(symbol="ISRG", tencent_kline_code="ISRG.OQ", name="直觉外科", english_name="Intuitive Surgical", exchange="NASDAQ", sector="医药与医疗科技"),
    USSecurityInfo(symbol="UNH", tencent_kline_code="UNH.N", name="联合健康", english_name="UnitedHealth", exchange="NYSE", sector="医药与医疗科技"),
    USSecurityInfo(symbol="HIMS", tencent_kline_code="HIMS.N", name="Hims & Hers", english_name="Hims & Hers", exchange="NYSE", sector="医药与医疗科技"),
    USSecurityInfo(symbol="MRNA", tencent_kline_code="MRNA.OQ", name="莫德纳", english_name="Moderna", exchange="NASDAQ", sector="医药与医疗科技"),
    USSecurityInfo(symbol="VRTX", tencent_kline_code="VRTX.OQ", name="福泰制药", english_name="Vertex", exchange="NASDAQ", sector="医药与医疗科技"),

    # 9. 热门中概与高Beta概念 (8)
    USSecurityInfo(symbol="BABA", tencent_kline_code="BABA.N", name="阿里巴巴", english_name="Alibaba", exchange="NYSE", sector="热门中概与高Beta", is_china_adr=True),
    USSecurityInfo(symbol="PDD", tencent_kline_code="PDD.OQ", name="拼多多", english_name="PDD Holdings", exchange="NASDAQ", sector="热门中概与高Beta", is_china_adr=True),
    USSecurityInfo(symbol="JD", tencent_kline_code="JD.OQ", name="京东", english_name="JD.com", exchange="NASDAQ", sector="热门中概与高Beta", is_china_adr=True),
    USSecurityInfo(symbol="FUTU", tencent_kline_code="FUTU.OQ", name="富途控股", english_name="Futu", exchange="NASDAQ", sector="热门中概与高Beta", is_china_adr=True),
    USSecurityInfo(symbol="XPEV", tencent_kline_code="XPEV.N", name="小鹏汽车", english_name="XPeng", exchange="NYSE", sector="热门中概与高Beta", is_china_adr=True),
    USSecurityInfo(symbol="NIO", tencent_kline_code="NIO.N", name="蔚来", english_name="NIO", exchange="NYSE", sector="热门中概与高Beta", is_china_adr=True),
    USSecurityInfo(symbol="BILI", tencent_kline_code="BILI.OQ", name="哔哩哔哩", english_name="Bilibili", exchange="NASDAQ", sector="热门中概与高Beta", is_china_adr=True),
    USSecurityInfo(symbol="GME", tencent_kline_code="GME.N", name="游戏驿站", english_name="GameStop", exchange="NYSE", sector="热门中概与高Beta"),
]


def normalize_us_symbol(raw: str) -> str:
    return "".join(ch for ch in raw.strip().upper() if ch.isalnum() or ch in (".", "-"))[:10]


def infer_tencent_kline_code(symbol: str, exchange: str = "NASDAQ") -> str:
    ex = exchange.strip().upper()
    suffix = ".N" if ex == "NYSE" else ".OQ"
    return f"{symbol}{suffix}"


def get_short_screen_universe(
    extra_symbols: list[str] | None = None,
    base_stocks: list[USSecurityInfo] | None = None,
) -> list[USSecurityInfo]:
    """Return active US short-screening universe plus any ad-hoc user-specified tickers."""
    source = list(base_stocks) if base_stocks is not None else list(SHORT_SCREEN_UNIVERSE)
    by_sym: dict[str, USSecurityInfo] = {s.symbol: s for s in source}
    out = list(source)
    if extra_symbols:
        for raw in extra_symbols:
            sym = normalize_us_symbol(raw)
            if not sym or sym in by_sym:
                continue
            sec = USSecurityInfo(
                symbol=sym,
                tencent_kline_code=f"{sym}.OQ",
                name=sym,
                english_name=sym,
                exchange="US",
                sector="自定义关注",
            )
            by_sym[sym] = sec
            out.append(sec)
    return out


class USShortUniverseStore:
    """Persistent, editable store for the US short-screening stock list (atomic JSON persistence)."""

    def __init__(self, storage_path: Path | None = None) -> None:
        self.storage_path = storage_path or (DATA_DIR / "us_short_universe.json")
        self._lock = threading.RLock()

    def is_customized(self) -> bool:
        return self.storage_path.exists()

    def list_stocks(self) -> list[USSecurityInfo]:
        with self._lock:
            if not self.storage_path.exists():
                return [s.model_copy(deep=True) for s in SHORT_SCREEN_UNIVERSE]
            try:
                raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
                items = raw.get("stocks", raw) if isinstance(raw, dict) else raw
                parsed = [USSecurityInfo.model_validate(item) for item in items]
                if parsed:
                    return parsed
            except Exception:
                pass
            return [s.model_copy(deep=True) for s in SHORT_SCREEN_UNIVERSE]

    def _save_atomic(self, stocks: list[USSecurityInfo]) -> None:
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "count": len(stocks),
            "stocks": [s.model_dump(mode="json") for s in stocks],
        }
        tmp_path = self.storage_path.with_name(
            f".{self.storage_path.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp.json"
        )
        try:
            tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp_path.replace(self.storage_path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    def add_stock(
        self,
        symbol: str,
        name: str = "",
        sector: str = "自定义关注",
        exchange: str = "NASDAQ",
        english_name: str = "",
        tencent_kline_code: str = "",
    ) -> USSecurityInfo:
        sym = normalize_us_symbol(symbol)
        if not sym:
            raise ValueError("股票代码不能为空")
        with self._lock:
            stocks = self.list_stocks()
            if any(s.symbol == sym for s in stocks):
                raise ValueError(f"股票 {sym} 已在清单中")
            ex = exchange.strip().upper() or "NASDAQ"
            kcode = tencent_kline_code.strip().upper() or infer_tencent_kline_code(sym, ex)
            sec = USSecurityInfo(
                symbol=sym,
                tencent_kline_code=kcode,
                name=name.strip() or sym,
                english_name=english_name.strip() or name.strip() or sym,
                exchange=ex,
                sector=sector.strip() or "自定义关注",
            )
            stocks.insert(0, sec)
            self._save_atomic(stocks)
            return sec

    def update_stock(
        self,
        symbol: str,
        name: str | None = None,
        sector: str | None = None,
        exchange: str | None = None,
        english_name: str | None = None,
        tencent_kline_code: str | None = None,
    ) -> USSecurityInfo:
        sym = normalize_us_symbol(symbol)
        with self._lock:
            stocks = self.list_stocks()
            for idx, item in enumerate(stocks):
                if item.symbol == sym:
                    new_ex = (exchange.strip().upper() if exchange is not None and exchange.strip() else item.exchange)
                    new_kcode = (
                        tencent_kline_code.strip().upper()
                        if tencent_kline_code is not None and tencent_kline_code.strip()
                        else (
                            infer_tencent_kline_code(sym, new_ex)
                            if exchange is not None and new_ex != item.exchange
                            else item.tencent_kline_code
                        )
                    )
                    updated = item.model_copy(
                        update={
                            "name": name.strip() if (name is not None and name.strip()) else item.name,
                            "sector": sector.strip() if (sector is not None and sector.strip()) else item.sector,
                            "exchange": new_ex,
                            "english_name": (
                                english_name.strip()
                                if (english_name is not None and english_name.strip())
                                else item.english_name
                            ),
                            "tencent_kline_code": new_kcode,
                        }
                    )
                    stocks[idx] = updated
                    self._save_atomic(stocks)
                    return updated
            raise KeyError(f"未找到股票 {sym}")

    def delete_stock(self, symbol: str) -> bool:
        sym = normalize_us_symbol(symbol)
        with self._lock:
            stocks = self.list_stocks()
            new_stocks = [s for s in stocks if s.symbol != sym]
            if len(new_stocks) == len(stocks):
                return False
            self._save_atomic(new_stocks)
            return True

    def reset_defaults(self) -> list[USSecurityInfo]:
        with self._lock:
            defaults = [s.model_copy(deep=True) for s in SHORT_SCREEN_UNIVERSE]
            if self.storage_path.exists():
                self.storage_path.unlink(missing_ok=True)
            return defaults

