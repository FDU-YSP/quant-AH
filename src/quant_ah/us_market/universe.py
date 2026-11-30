from __future__ import annotations

from quant_ah.core.models import AssetType
from quant_ah.us_market.models import USSecurityInfo


# 8 Major US Equity Sectors (38 high-liquidity NASDAQ & NYSE leaders, including 6 China ADRs)
DEFAULT_US_STOCKS: list[USSecurityInfo] = [
    # 1. AI算力与半导体 (AI Compute & Semiconductors)
    USSecurityInfo(
        symbol="NVDA", tencent_kline_code="NVDA.OQ", name="英伟达", english_name="NVIDIA Corp.",
        exchange="NASDAQ", sector="AI算力与半导体",
    ),
    USSecurityInfo(
        symbol="AVGO", tencent_kline_code="AVGO.OQ", name="博通", english_name="Broadcom Inc.",
        exchange="NASDAQ", sector="AI算力与半导体",
    ),
    USSecurityInfo(
        symbol="AMD", tencent_kline_code="AMD.OQ", name="超威半导体", english_name="Advanced Micro Devices",
        exchange="NASDAQ", sector="AI算力与半导体",
    ),
    USSecurityInfo(
        symbol="TSM", tencent_kline_code="TSM.N", name="台积电", english_name="Taiwan Semiconductor",
        exchange="NYSE", sector="AI算力与半导体",
    ),
    USSecurityInfo(
        symbol="ASML", tencent_kline_code="ASML.OQ", name="阿斯麦", english_name="ASML Holding",
        exchange="NASDAQ", sector="AI算力与半导体",
    ),
    USSecurityInfo(
        symbol="MU", tencent_kline_code="MU.OQ", name="美光科技", english_name="Micron Technology",
        exchange="NASDAQ", sector="AI算力与半导体",
    ),

    # 2. 科技七巨头与云软件 (Mag-7 & Cloud / Enterprise AI)
    USSecurityInfo(
        symbol="AAPL", tencent_kline_code="AAPL.OQ", name="苹果", english_name="Apple Inc.",
        exchange="NASDAQ", sector="科技七巨头与云软件",
    ),
    USSecurityInfo(
        symbol="MSFT", tencent_kline_code="MSFT.OQ", name="微软", english_name="Microsoft Corp.",
        exchange="NASDAQ", sector="科技七巨头与云软件",
    ),
    USSecurityInfo(
        symbol="GOOGL", tencent_kline_code="GOOGL.OQ", name="谷歌-A", english_name="Alphabet Inc.",
        exchange="NASDAQ", sector="科技七巨头与云软件",
    ),
    USSecurityInfo(
        symbol="AMZN", tencent_kline_code="AMZN.OQ", name="亚马逊", english_name="Amazon.com Inc.",
        exchange="NASDAQ", sector="科技七巨头与云软件",
    ),
    USSecurityInfo(
        symbol="META", tencent_kline_code="META.OQ", name="Meta", english_name="Meta Platforms",
        exchange="NASDAQ", sector="科技七巨头与云软件",
    ),
    USSecurityInfo(
        symbol="CRM", tencent_kline_code="CRM.N", name="赛富时", english_name="Salesforce Inc.",
        exchange="NYSE", sector="科技七巨头与云软件",
    ),
    USSecurityInfo(
        symbol="ORCL", tencent_kline_code="ORCL.N", name="甲骨文", english_name="Oracle Corp.",
        exchange="NYSE", sector="科技七巨头与云软件",
    ),
    USSecurityInfo(
        symbol="PLTR", tencent_kline_code="PLTR.OQ", name="Palantir", english_name="Palantir Technologies",
        exchange="NASDAQ", sector="科技七巨头与云软件",
    ),

    # 3. 智能电车与自动驾驶 (EV, Robotaxi & Mobility)
    USSecurityInfo(
        symbol="TSLA", tencent_kline_code="TSLA.OQ", name="特斯拉", english_name="Tesla Inc.",
        exchange="NASDAQ", sector="智能电车与自动驾驶",
    ),
    USSecurityInfo(
        symbol="UBER", tencent_kline_code="UBER.N", name="优步", english_name="Uber Technologies",
        exchange="NYSE", sector="智能电车与自动驾驶",
    ),

    # 4. 华尔街金融与加密资产 (Wall Street Financials & FinTech)
    USSecurityInfo(
        symbol="JPM", tencent_kline_code="JPM.N", name="摩根大通", english_name="JPMorgan Chase",
        exchange="NYSE", sector="华尔街金融与加密资产",
    ),
    USSecurityInfo(
        symbol="GS", tencent_kline_code="GS.N", name="高盛集团", english_name="Goldman Sachs",
        exchange="NYSE", sector="华尔街金融与加密资产",
    ),
    USSecurityInfo(
        symbol="V", tencent_kline_code="V.N", name="Visa", english_name="Visa Inc.",
        exchange="NYSE", sector="华尔街金融与加密资产",
    ),
    USSecurityInfo(
        symbol="COIN", tencent_kline_code="COIN.OQ", name="Coinbase", english_name="Coinbase Global",
        exchange="NASDAQ", sector="华尔街金融与加密资产",
    ),

    # 5. GLP-1创新药与医疗器械 (Biotech, GLP-1 & MedTech)
    USSecurityInfo(
        symbol="LLY", tencent_kline_code="LLY.N", name="礼来", english_name="Eli Lilly & Co.",
        exchange="NYSE", sector="GLP-1创新药与医疗器械",
    ),
    USSecurityInfo(
        symbol="UNH", tencent_kline_code="UNH.N", name="联合健康", english_name="UnitedHealth Group",
        exchange="NYSE", sector="GLP-1创新药与医疗器械",
    ),
    USSecurityInfo(
        symbol="ISRG", tencent_kline_code="ISRG.OQ", name="直觉外科", english_name="Intuitive Surgical",
        exchange="NASDAQ", sector="GLP-1创新药与医疗器械",
    ),
    USSecurityInfo(
        symbol="ABBV", tencent_kline_code="ABBV.N", name="艾伯维", english_name="AbbVie Inc.",
        exchange="NYSE", sector="GLP-1创新药与医疗器械",
    ),

    # 6. 全球消费与流媒体龙头 (Global Retail & Streaming)
    USSecurityInfo(
        symbol="COST", tencent_kline_code="COST.OQ", name="好市多", english_name="Costco Wholesale",
        exchange="NASDAQ", sector="全球消费与流媒体龙头",
    ),
    USSecurityInfo(
        symbol="WMT", tencent_kline_code="WMT.OQ", name="沃尔玛", english_name="Walmart Inc.",
        exchange="NASDAQ", sector="全球消费与流媒体龙头",
    ),
    USSecurityInfo(
        symbol="NFLX", tencent_kline_code="NFLX.OQ", name="奈飞", english_name="Netflix Inc.",
        exchange="NASDAQ", sector="全球消费与流媒体龙头",
    ),
    USSecurityInfo(
        symbol="DIS", tencent_kline_code="DIS.N", name="迪士尼", english_name="Walt Disney Co.",
        exchange="NYSE", sector="全球消费与流媒体龙头",
    ),

    # 7. 能源电力与高端工业 (Energy, Power & Aerospace)
    USSecurityInfo(
        symbol="XOM", tencent_kline_code="XOM.N", name="埃克森美孚", english_name="Exxon Mobil",
        exchange="NYSE", sector="能源电力与高端工业",
    ),
    USSecurityInfo(
        symbol="CVX", tencent_kline_code="CVX.N", name="雪佛龙", english_name="Chevron Corp.",
        exchange="NYSE", sector="能源电力与高端工业",
    ),
    USSecurityInfo(
        symbol="GE", tencent_kline_code="GE.N", name="GE航空航天", english_name="GE Aerospace",
        exchange="NYSE", sector="能源电力与高端工业",
    ),
    USSecurityInfo(
        symbol="CAT", tencent_kline_code="CAT.N", name="卡特彼勒", english_name="Caterpillar Inc.",
        exchange="NYSE", sector="能源电力与高端工业",
    ),

    # 8. 中概互联 ADR 专区 (China Tech ADRs with HKEX Dual-Listing Parity)
    USSecurityInfo(
        symbol="BABA", tencent_kline_code="BABA.N", name="阿里巴巴", english_name="Alibaba Group ADR",
        exchange="NYSE", sector="中概互联ADR专区", is_china_adr=True,
        hk_paired_symbol="09988.HK", adr_hk_ratio=8.0,
    ),
    USSecurityInfo(
        symbol="PDD", tencent_kline_code="PDD.OQ", name="拼多多", english_name="PDD Holdings",
        exchange="NASDAQ", sector="中概互联ADR专区", is_china_adr=True,
    ),
    USSecurityInfo(
        symbol="JD", tencent_kline_code="JD.OQ", name="京东", english_name="JD.com ADR",
        exchange="NASDAQ", sector="中概互联ADR专区", is_china_adr=True,
        hk_paired_symbol="09618.HK", adr_hk_ratio=2.0,
    ),
    USSecurityInfo(
        symbol="BIDU", tencent_kline_code="BIDU.OQ", name="百度", english_name="Baidu Inc. ADR",
        exchange="NASDAQ", sector="中概互联ADR专区", is_china_adr=True,
        hk_paired_symbol="09888.HK", adr_hk_ratio=8.0,
    ),
    USSecurityInfo(
        symbol="LI", tencent_kline_code="LI.OQ", name="理想汽车", english_name="Li Auto ADR",
        exchange="NASDAQ", sector="中概互联ADR专区", is_china_adr=True,
        hk_paired_symbol="02015.HK", adr_hk_ratio=2.0,
    ),
    USSecurityInfo(
        symbol="NIO", tencent_kline_code="NIO.N", name="蔚来", english_name="NIO Inc. ADR",
        exchange="NYSE", sector="中概互联ADR专区", is_china_adr=True,
        hk_paired_symbol="09866.HK", adr_hk_ratio=1.0,
    ),
]

# 6 Core Liquid US Benchmark & Sector ETFs
DEFAULT_US_ETFS: list[USSecurityInfo] = [
    USSecurityInfo(
        symbol="SPY", tencent_kline_code="SPY.AM", name="标普500 ETF", english_name="SPDR S&P 500 ETF",
        exchange="NYSE_ARCA", asset_type=AssetType.ETF, sector="科技七巨头与云软件",
        etf_category="美股宽基核心ETF",
    ),
    USSecurityInfo(
        symbol="QQQ", tencent_kline_code="QQQ.OQ", name="纳指100 ETF", english_name="Invesco QQQ Trust",
        exchange="NASDAQ", asset_type=AssetType.ETF, sector="科技七巨头与云软件",
        etf_category="美股宽基核心ETF",
    ),
    USSecurityInfo(
        symbol="SOXX", tencent_kline_code="SOXX.OQ", name="费城半导体 ETF", english_name="iShares Semiconductor ETF",
        exchange="NASDAQ", asset_type=AssetType.ETF, sector="AI算力与半导体",
        etf_category="AI与硬科技行业ETF",
    ),
    USSecurityInfo(
        symbol="XLK", tencent_kline_code="XLK.AM", name="科技精选行业 ETF", english_name="Technology Select Sector SPDR",
        exchange="NYSE_ARCA", asset_type=AssetType.ETF, sector="科技七巨头与云软件",
        etf_category="AI与硬科技行业ETF",
    ),
    USSecurityInfo(
        symbol="XLF", tencent_kline_code="XLF.AM", name="金融精选行业 ETF", english_name="Financial Select Sector SPDR",
        exchange="NYSE_ARCA", asset_type=AssetType.ETF, sector="华尔街金融与加密资产",
        etf_category="美股金融周期ETF",
    ),
    USSecurityInfo(
        symbol="KWEB", tencent_kline_code="KWEB.AM", name="中概互联网 ETF", english_name="KraneShares CSI China Internet ETF",
        exchange="NYSE_ARCA", asset_type=AssetType.ETF, sector="中概互联ADR专区",
        etf_category="跨境中概主题ETF", is_china_adr=True,
    ),
]


class USSecurityMaster:
    """Dedicated registry for US Equities (NASDAQ / NYSE), China ADRs, and Core US ETFs."""

    def __init__(self, securities: list[USSecurityInfo] | None = None) -> None:
        items = securities if securities is not None else (list(DEFAULT_US_STOCKS) + list(DEFAULT_US_ETFS))
        self._by_symbol: dict[str, USSecurityInfo] = {s.symbol: s for s in items}

    def all(self) -> list[USSecurityInfo]:
        return list(self._by_symbol.values())

    def stocks(self) -> list[USSecurityInfo]:
        return [s for s in self._by_symbol.values() if s.asset_type == AssetType.STOCK]

    def etfs(self) -> list[USSecurityInfo]:
        return [s for s in self._by_symbol.values() if s.asset_type == AssetType.ETF]

    def get(self, symbol: str) -> USSecurityInfo | None:
        return self._by_symbol.get(symbol.upper())

    def sectors_map(self) -> dict[str, list[USSecurityInfo]]:
        grouped: dict[str, list[USSecurityInfo]] = {}
        for s in self.stocks():
            grouped.setdefault(s.sector, []).append(s)
        return grouped

    def sector_etfs_map(self) -> dict[str, list[USSecurityInfo]]:
        grouped: dict[str, list[USSecurityInfo]] = {}
        for e in self.etfs():
            grouped.setdefault(e.sector, []).append(e)
        return grouped

    def adr_hk_pairs(self) -> list[USSecurityInfo]:
        return [
            s for s in self.stocks()
            if s.is_china_adr and s.hk_paired_symbol and s.adr_hk_ratio and s.adr_hk_ratio > 0
        ]
