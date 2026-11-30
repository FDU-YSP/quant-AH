from __future__ import annotations

from quant_ah.core.models import AssetType, BoardType, MarketType, SecurityInfo


# 12 Major Standardized A+H Sectors (66 representative liquid A-Share & H-Share leaders)
DEFAULT_STOCKS: list[SecurityInfo] = [
    # 1. 半导体与芯片 (Semiconductors & Chips)
    SecurityInfo(
        symbol="688981.SH", name="中芯国际", market=MarketType.A_SHARE, board=BoardType.STAR_CHINEXT,
        currency="CNY", lot_size=200, paired_symbol="00981.HK", sector="半导体与芯片"
    ),
    SecurityInfo(
        symbol="00981.HK", name="中芯国际", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=500, paired_symbol="688981.SH", sector="半导体与芯片", t0_tradable=True
    ),
    SecurityInfo(
        symbol="688347.SH", name="华虹公司", market=MarketType.A_SHARE, board=BoardType.STAR_CHINEXT,
        currency="CNY", lot_size=200, paired_symbol="01347.HK", sector="半导体与芯片"
    ),
    SecurityInfo(
        symbol="01347.HK", name="华虹半导体", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=1000, paired_symbol="688347.SH", sector="半导体与芯片", t0_tradable=True
    ),
    SecurityInfo(
        symbol="603986.SH", name="兆易创新", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol=None, sector="半导体与芯片"
    ),
    SecurityInfo(
        symbol="688256.SH", name="寒武纪-U", market=MarketType.A_SHARE, board=BoardType.STAR_CHINEXT,
        currency="CNY", lot_size=200, paired_symbol=None, sector="半导体与芯片"
    ),

    # 2. AI算力与通信 (AI Compute & Telecom Equipment)
    SecurityInfo(
        symbol="601138.SH", name="工业富联", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol=None, sector="AI算力与通信"
    ),
    SecurityInfo(
        symbol="000063.SZ", name="中兴通讯", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="00763.HK", sector="AI算力与通信"
    ),
    SecurityInfo(
        symbol="00763.HK", name="中兴通讯", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=200, paired_symbol="000063.SZ", sector="AI算力与通信", t0_tradable=True
    ),
    SecurityInfo(
        symbol="300308.SZ", name="中际旭创", market=MarketType.A_SHARE, board=BoardType.STAR_CHINEXT,
        currency="CNY", lot_size=100, paired_symbol=None, sector="AI算力与通信"
    ),
    SecurityInfo(
        symbol="00992.HK", name="联想集团", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=2000, paired_symbol=None, sector="AI算力与通信", t0_tradable=True
    ),

    # 3. 互联网与平台经济 (Internet & Platform Tech)
    SecurityInfo(
        symbol="00700.HK", name="腾讯控股", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=100, paired_symbol=None, sector="互联网与平台经济", t0_tradable=True
    ),
    SecurityInfo(
        symbol="09988.HK", name="阿里巴巴-W", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=100, paired_symbol=None, sector="互联网与平台经济", t0_tradable=True
    ),
    SecurityInfo(
        symbol="03690.HK", name="美团-W", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=100, paired_symbol=None, sector="互联网与平台经济", t0_tradable=True
    ),
    SecurityInfo(
        symbol="09618.HK", name="京东集团-SW", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=50, paired_symbol=None, sector="互联网与平台经济", t0_tradable=True
    ),
    SecurityInfo(
        symbol="01024.HK", name="快手-W", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=100, paired_symbol=None, sector="互联网与平台经济", t0_tradable=True
    ),

    # 4. 智能电车与智驾 (Smart EV & Autonomous Driving)
    SecurityInfo(
        symbol="002594.SZ", name="比亚迪", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="01211.HK", sector="智能电车与智驾"
    ),
    SecurityInfo(
        symbol="01211.HK", name="比亚迪股份", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=500, paired_symbol="002594.SZ", sector="智能电车与智驾", t0_tradable=True
    ),
    SecurityInfo(
        symbol="01810.HK", name="小米集团-W", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=200, paired_symbol=None, sector="智能电车与智驾", t0_tradable=True
    ),
    SecurityInfo(
        symbol="601633.SH", name="长城汽车", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="02333.HK", sector="智能电车与智驾"
    ),
    SecurityInfo(
        symbol="02333.HK", name="长城汽车", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=500, paired_symbol="601633.SH", sector="智能电车与智驾", t0_tradable=True
    ),
    SecurityInfo(
        symbol="02015.HK", name="理想汽车-W", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=100, paired_symbol=None, sector="智能电车与智驾", t0_tradable=True
    ),

    # 5. 新能源与光伏储能 (Batteries, Solar & Energy Storage)
    SecurityInfo(
        symbol="300750.SZ", name="宁德时代", market=MarketType.A_SHARE, board=BoardType.STAR_CHINEXT,
        currency="CNY", lot_size=100, paired_symbol=None, sector="新能源与光伏储能"
    ),
    SecurityInfo(
        symbol="601012.SH", name="隆基绿能", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol=None, sector="新能源与光伏储能"
    ),
    SecurityInfo(
        symbol="300274.SZ", name="阳光电源", market=MarketType.A_SHARE, board=BoardType.STAR_CHINEXT,
        currency="CNY", lot_size=100, paired_symbol=None, sector="新能源与光伏储能"
    ),
    SecurityInfo(
        symbol="00968.HK", name="信义光能", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=2000, paired_symbol=None, sector="新能源与光伏储能", t0_tradable=True
    ),

    # 6. 高股息银行 (High-Dividend Banks)
    SecurityInfo(
        symbol="600036.SH", name="招商银行", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="03968.HK", sector="高股息银行"
    ),
    SecurityInfo(
        symbol="03968.HK", name="招商银行", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=500, paired_symbol="600036.SH", sector="高股息银行", t0_tradable=True
    ),
    SecurityInfo(
        symbol="601398.SH", name="工商银行", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="01398.HK", sector="高股息银行"
    ),
    SecurityInfo(
        symbol="01398.HK", name="工商银行", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=1000, paired_symbol="601398.SH", sector="高股息银行", t0_tradable=True
    ),
    SecurityInfo(
        symbol="601288.SH", name="农业银行", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="01288.HK", sector="高股息银行"
    ),
    SecurityInfo(
        symbol="01288.HK", name="农业银行", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=1000, paired_symbol="601288.SH", sector="高股息银行", t0_tradable=True
    ),

    # 7. 非银金融与券商 (Brokers, Insurance & Exchanges)
    SecurityInfo(
        symbol="601318.SH", name="中国平安", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="02318.HK", sector="非银金融与券商"
    ),
    SecurityInfo(
        symbol="02318.HK", name="中国平安", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=500, paired_symbol="601318.SH", sector="非银金融与券商", t0_tradable=True
    ),
    SecurityInfo(
        symbol="600030.SH", name="中信证券", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="06030.HK", sector="非银金融与券商"
    ),
    SecurityInfo(
        symbol="06030.HK", name="中信证券", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=500, paired_symbol="600030.SH", sector="非银金融与券商", t0_tradable=True
    ),
    SecurityInfo(
        symbol="300059.SZ", name="东方财富", market=MarketType.A_SHARE, board=BoardType.STAR_CHINEXT,
        currency="CNY", lot_size=100, paired_symbol=None, sector="非银金融与券商"
    ),
    SecurityInfo(
        symbol="00388.HK", name="香港交易所", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=100, paired_symbol=None, sector="非银金融与券商", t0_tradable=True
    ),

    # 8. 煤炭石油与红利能源 (Coal, Oil & Energy Dividend)
    SecurityInfo(
        symbol="601088.SH", name="中国神华", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="01088.HK", sector="煤炭石油与红利能源"
    ),
    SecurityInfo(
        symbol="01088.HK", name="中国神华", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=500, paired_symbol="601088.SH", sector="煤炭石油与红利能源", t0_tradable=True
    ),
    SecurityInfo(
        symbol="600938.SH", name="中国海油", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="00883.HK", sector="煤炭石油与红利能源"
    ),
    SecurityInfo(
        symbol="00883.HK", name="中国海洋石油", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=1000, paired_symbol="600938.SH", sector="煤炭石油与红利能源", t0_tradable=True
    ),
    SecurityInfo(
        symbol="601857.SH", name="中国石油", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="00857.HK", sector="煤炭石油与红利能源"
    ),
    SecurityInfo(
        symbol="00857.HK", name="中国石油股份", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=2000, paired_symbol="601857.SH", sector="煤炭石油与红利能源", t0_tradable=True
    ),

    # 9. 有色金属与黄金 (Non-Ferrous Metals & Gold)
    SecurityInfo(
        symbol="601899.SH", name="紫金矿业", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="02899.HK", sector="有色金属与黄金"
    ),
    SecurityInfo(
        symbol="02899.HK", name="紫金矿业", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=2000, paired_symbol="601899.SH", sector="有色金属与黄金", t0_tradable=True
    ),
    SecurityInfo(
        symbol="603993.SH", name="洛阳钼业", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="03993.HK", sector="有色金属与黄金"
    ),
    SecurityInfo(
        symbol="03993.HK", name="洛阳钼业", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=3000, paired_symbol="603993.SH", sector="有色金属与黄金", t0_tradable=True
    ),
    SecurityInfo(
        symbol="600547.SH", name="山东黄金", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="01787.HK", sector="有色金属与黄金"
    ),
    SecurityInfo(
        symbol="01787.HK", name="山东黄金", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=250, paired_symbol="600547.SH", sector="有色金属与黄金", t0_tradable=True
    ),

    # 10. 创新药与医疗健康 (Biotech, Pharma & MedTech)
    SecurityInfo(
        symbol="600276.SH", name="恒瑞医药", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol=None, sector="创新药与医疗健康"
    ),
    SecurityInfo(
        symbol="300760.SZ", name="迈瑞医疗", market=MarketType.A_SHARE, board=BoardType.STAR_CHINEXT,
        currency="CNY", lot_size=100, paired_symbol=None, sector="创新药与医疗健康"
    ),
    SecurityInfo(
        symbol="603259.SH", name="药明康德", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="02359.HK", sector="创新药与医疗健康"
    ),
    SecurityInfo(
        symbol="02359.HK", name="药明康德", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=100, paired_symbol="603259.SH", sector="创新药与医疗健康", t0_tradable=True
    ),
    SecurityInfo(
        symbol="02269.HK", name="药明生物", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=500, paired_symbol=None, sector="创新药与医疗健康", t0_tradable=True
    ),

    # 11. 消费与食品饮料 (Consumer & Liquor / Beverages)
    SecurityInfo(
        symbol="600519.SH", name="贵州茅台", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol=None, sector="消费与食品饮料"
    ),
    SecurityInfo(
        symbol="000858.SZ", name="五粮液", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol=None, sector="消费与食品饮料"
    ),
    SecurityInfo(
        symbol="600600.SH", name="青岛啤酒", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="00168.HK", sector="消费与食品饮料"
    ),
    SecurityInfo(
        symbol="00168.HK", name="青岛啤酒股份", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=2000, paired_symbol="600600.SH", sector="消费与食品饮料", t0_tradable=True
    ),
    SecurityInfo(
        symbol="09633.HK", name="农夫山泉", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=200, paired_symbol=None, sector="消费与食品饮料", t0_tradable=True
    ),

    # 12. 高端制造与数字央企 (Advanced Manufacturing & SOE Telecom)
    SecurityInfo(
        symbol="600941.SH", name="中国移动", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="00941.HK", sector="高端制造与数字央企"
    ),
    SecurityInfo(
        symbol="00941.HK", name="中国移动", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=500, paired_symbol="600941.SH", sector="高端制造与数字央企", t0_tradable=True
    ),
    SecurityInfo(
        symbol="601766.SH", name="中国中车", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="01766.HK", sector="高端制造与数字央企"
    ),
    SecurityInfo(
        symbol="01766.HK", name="中国中车", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=1000, paired_symbol="601766.SH", sector="高端制造与数字央企", t0_tradable=True
    ),
    SecurityInfo(
        symbol="000333.SZ", name="美的集团", market=MarketType.A_SHARE, board=BoardType.MAIN,
        currency="CNY", lot_size=100, paired_symbol="00300.HK", sector="高端制造与数字央企"
    ),
    SecurityInfo(
        symbol="00300.HK", name="美的集团", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=100, paired_symbol="000333.SZ", sector="高端制造与数字央企", t0_tradable=True
    ),
]

# 18 Core Liquid A-Share ETFs (Broad Index, Sector Themes, Cross-Border HK T+0, Commodity Gold)
DEFAULT_ETFS: list[SecurityInfo] = [
    # Broad-Index Core ETFs
    SecurityInfo(
        symbol="510300.SH", name="沪深300ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.MAIN, currency="CNY", lot_size=100, sector="高端制造与数字央企",
        etf_category="宽基核心ETF", t0_tradable=False
    ),
    SecurityInfo(
        symbol="510500.SH", name="中证500ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.MAIN, currency="CNY", lot_size=100, sector="高端制造与数字央企",
        etf_category="宽基核心ETF", t0_tradable=False
    ),
    SecurityInfo(
        symbol="588000.SH", name="科创50ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.STAR_CHINEXT, currency="CNY", lot_size=100, sector="半导体与芯片",
        etf_category="宽基核心ETF", t0_tradable=False
    ),
    SecurityInfo(
        symbol="159915.SZ", name="创业板ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.STAR_CHINEXT, currency="CNY", lot_size=100, sector="新能源与光伏储能",
        etf_category="宽基核心ETF", t0_tradable=False
    ),

    # Tech & Growth Sector ETFs
    SecurityInfo(
        symbol="512480.SH", name="半导体ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.MAIN, currency="CNY", lot_size=100, sector="半导体与芯片",
        etf_category="硬科技主题ETF", t0_tradable=False
    ),
    SecurityInfo(
        symbol="588200.SH", name="科创芯片ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.STAR_CHINEXT, currency="CNY", lot_size=100, sector="半导体与芯片",
        etf_category="硬科技主题ETF", t0_tradable=False
    ),
    SecurityInfo(
        symbol="159819.SZ", name="人工智能ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.MAIN, currency="CNY", lot_size=100, sector="AI算力与通信",
        etf_category="硬科技主题ETF", t0_tradable=False
    ),
    SecurityInfo(
        symbol="515880.SH", name="通信设备ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.MAIN, currency="CNY", lot_size=100, sector="AI算力与通信",
        etf_category="硬科技主题ETF", t0_tradable=False
    ),

    # EV, Solar, Pharma & Consumer ETFs
    SecurityInfo(
        symbol="515030.SH", name="新能源车ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.MAIN, currency="CNY", lot_size=100, sector="智能电车与智驾",
        etf_category="行业景气ETF", t0_tradable=False
    ),
    SecurityInfo(
        symbol="515790.SH", name="光伏ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.MAIN, currency="CNY", lot_size=100, sector="新能源与光伏储能",
        etf_category="行业景气ETF", t0_tradable=False
    ),
    SecurityInfo(
        symbol="512010.SH", name="医药ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.MAIN, currency="CNY", lot_size=100, sector="创新药与医疗健康",
        etf_category="行业景气ETF", t0_tradable=False
    ),
    SecurityInfo(
        symbol="512690.SH", name="酒ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.MAIN, currency="CNY", lot_size=100, sector="消费与食品饮料",
        etf_category="行业景气ETF", t0_tradable=False
    ),

    # Financials & Dividend Value ETFs
    SecurityInfo(
        symbol="512880.SH", name="证券ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.MAIN, currency="CNY", lot_size=100, sector="非银金融与券商",
        etf_category="金融与红利ETF", t0_tradable=False
    ),
    SecurityInfo(
        symbol="512800.SH", name="银行ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.MAIN, currency="CNY", lot_size=100, sector="高股息银行",
        etf_category="金融与红利ETF", t0_tradable=False
    ),
    SecurityInfo(
        symbol="510880.SH", name="红利ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.MAIN, currency="CNY", lot_size=100, sector="煤炭石油与红利能源",
        etf_category="金融与红利ETF", t0_tradable=False
    ),

    # Cross-Border HK & Commodity T+0 ETFs (Intraday T+0 + 0% Stamp Duty!)
    SecurityInfo(
        symbol="513180.SH", name="恒生科技ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.MAIN, currency="CNY", lot_size=100, sector="互联网与平台经济",
        etf_category="跨境港股与商品T+0 ETF", t0_tradable=True
    ),
    SecurityInfo(
        symbol="159792.SZ", name="港股通互联网ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.MAIN, currency="CNY", lot_size=100, sector="互联网与平台经济",
        etf_category="跨境港股与商品T+0 ETF", t0_tradable=True
    ),
    SecurityInfo(
        symbol="518880.SH", name="黄金ETF", market=MarketType.A_SHARE, asset_type=AssetType.ETF,
        board=BoardType.MAIN, currency="CNY", lot_size=100, sector="有色金属与黄金",
        etf_category="跨境港股与商品T+0 ETF", t0_tradable=True
    ),
]

DEFAULT_SECURITIES: list[SecurityInfo] = DEFAULT_STOCKS + DEFAULT_ETFS

SYNTHETIC_TRAP_SECURITIES: list[SecurityInfo] = [
    SecurityInfo(
        symbol="600999.ST", name="*ST示例股", market=MarketType.A_SHARE, board=BoardType.ST,
        currency="CNY", lot_size=100, paired_symbol=None, sector="风险警示", is_st=True
    ),
    SecurityInfo(
        symbol="08999.HK", name="仙股示例控股", market=MarketType.H_SHARE, board=BoardType.HKEX_MAIN,
        currency="HKD", lot_size=10000, paired_symbol=None, sector="壳资源", is_southbound=False
    ),
]


class SecurityMaster:
    """Central registry of A-Share stocks, H-Share stocks, A-Share ETFs, and Entity Linking lookup."""

    def __init__(
        self,
        securities: list[SecurityInfo] | None = None,
        include_synthetic_traps: bool = False,
    ) -> None:
        if securities is not None:
            items = securities
        else:
            items = list(DEFAULT_SECURITIES) + (
                list(SYNTHETIC_TRAP_SECURITIES) if include_synthetic_traps else []
            )
        self._by_symbol: dict[str, SecurityInfo] = {s.symbol: s for s in items}

    def all(self) -> list[SecurityInfo]:
        return list(self._by_symbol.values())

    def stocks(self) -> list[SecurityInfo]:
        return [s for s in self._by_symbol.values() if s.asset_type == AssetType.STOCK]

    def etfs(self) -> list[SecurityInfo]:
        return [s for s in self._by_symbol.values() if s.asset_type == AssetType.ETF]

    def sectors_map(self) -> dict[str, list[SecurityInfo]]:
        grouped: dict[str, list[SecurityInfo]] = {}
        for s in self.stocks():
            if s.is_st or s.symbol == "08999.HK":
                continue
            grouped.setdefault(s.sector, []).append(s)
        return grouped

    def sector_etfs_map(self) -> dict[str, list[SecurityInfo]]:
        grouped: dict[str, list[SecurityInfo]] = {}
        for e in self.etfs():
            grouped.setdefault(e.sector, []).append(e)
        return grouped

    def get(self, symbol: str) -> SecurityInfo | None:
        return self._by_symbol.get(symbol)

    def ah_pairs(self) -> list[tuple[SecurityInfo, SecurityInfo]]:
        pairs: list[tuple[SecurityInfo, SecurityInfo]] = []
        seen: set[str] = set()
        for sec in self.stocks():
            if sec.market == MarketType.A_SHARE and sec.paired_symbol and sec.symbol not in seen:
                h_sec = self._by_symbol.get(sec.paired_symbol)
                if h_sec:
                    pairs.append((sec, h_sec))
                    seen.add(sec.symbol)
                    seen.add(h_sec.symbol)
        return pairs

    def link_entities_in_text(self, text: str) -> list[str]:
        """Links company names or stock/ETF codes in news text to corresponding tickers."""
        matched: list[str] = []
        for sym, sec in self._by_symbol.items():
            short_code = sym.split(".")[0]
            clean_name = (
                sec.name.replace("-W", "")
                .replace("-SW", "")
                .replace("-U", "")
                .replace("股份", "")
            )
            if sym in text or short_code in text or (len(clean_name) >= 2 and clean_name in text):
                if sym not in matched:
                    matched.append(sym)
                if sec.paired_symbol and sec.paired_symbol not in matched:
                    matched.append(sec.paired_symbol)
        return matched
