from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field


class HK1347QuoteSnapshot(BaseModel):
    symbol: str = "01347.HK"
    hk_code: str = "01347"
    name: str = "华虹宏力 (华虹半导体)"
    english_name: str = "HUA HONG SEMICONDUCTOR / GRACE"
    exchange: str = "HKEX · 港交所主板"
    sector: str = "半导体与芯片 · 晶圆代工"
    currency: str = "HKD"
    lot_size: int = 1000
    t0_tradable: bool = True
    is_southbound: bool = True
    last: float
    prev_close: float
    open: float
    high: float
    low: float
    vwap: float
    bid1: float
    ask1: float
    change: float
    pct_chg: float
    amplitude_pct: float
    volume_shares: float
    turnover_hkd: float
    turnover_yi_hkd: float
    turnover_rate_pct: float
    lot_cost_hkd: float
    tick_size: float
    round_trip_cost_pct: float
    market_cap_yi_hkd: Optional[float] = None
    high_52w: Optional[float] = None
    low_52w: Optional[float] = None
    quote_time: str
    session_status: str
    session_status_cn: str
    data_mode: str


class HK1347IntradayPoint(BaseModel):
    time: str
    price: float
    vwap: float
    volume_shares: float


class HK1347DailyBarItem(BaseModel):
    date: str
    open: float
    high: float
    low: float
    close: float
    vwap: float
    volume_shares: float
    ema5: float
    ema20: float
    ema60: float


class HK1347PeerLinkage(BaseModel):
    a_symbol: str = "688347.SH"
    a_name: str = "华虹公司 (科创板)"
    a_price_cny: float
    a_pct_chg: float
    fx_hkd_cny: float
    h_price_cny_equiv: float
    ah_ratio_pct: float
    h_discount_to_a_pct: float
    ah_percentile_1y: float
    ah_z_score: float
    ah_series_20d: list[float] = Field(default_factory=list)
    ah_verdict_cn: str
    smic_h_price: Optional[float] = None
    smic_h_pct_chg: Optional[float] = None
    chip_etf_price: Optional[float] = None
    chip_etf_pct_chg: Optional[float] = None
    hsi_last: Optional[float] = None
    hsi_pct_chg: Optional[float] = None
    hstech_last: Optional[float] = None
    hstech_pct_chg: Optional[float] = None


class HK1347PriceLevel(BaseModel):
    code: str
    label: str
    direction: str                     # BUY / SELL / STOP
    badge_cn: str
    price_hkd: float
    diff_from_last_pct: float
    lot_amount_hkd: float
    net_edge_after_fee_pct: float
    edge_ref_label_cn: str = ""
    post_trade_avg_cost_hkd: Optional[float] = None
    trigger_condition: str
    execution_note: str


class HK1347PositionConfig(BaseModel):
    cost_price: Optional[float] = None
    shares: int = 1000
    updated_at: str = ""
    note: str = ""


class HK1347PositionAnalysis(BaseModel):
    has_position: bool = False
    cost_price: Optional[float] = None
    shares: int = 1000
    lots: float = 1.0
    cost_amount_hkd: float = 0.0
    market_value_hkd: float = 0.0
    gross_pnl_pct: float = 0.0
    net_pnl_pct: float = 0.0
    net_pnl_hkd: float = 0.0
    breakeven_price: Optional[float] = None
    dist_to_breakeven_pct: float = 0.0
    protect_stop_price: Optional[float] = None
    add_one_lot_ideal_avg_cost: Optional[float] = None
    t0_lot_net_profit_hkd: float = 0.0
    t0_cost_reduction_per_share: float = 0.0
    position_zone: str = "FLAT"        # FLAT / PROFIT_CUSHION / NEAR_BREAKEVEN / LIGHT_DRAWDOWN / DEEP_DRAWDOWN
    position_zone_cn: str = "空仓观望 · 未设置成本价"
    primary_action_cn: str = "当前未录入持仓成本，系统按空仓建仓视角生成低吸买点与波段止盈阶梯。"
    tactical_tips: list[str] = Field(default_factory=list)


class HK1347TechnicalMetrics(BaseModel):
    ema_5: float
    ema_20: float
    ema_60: float
    atr_14: float
    effective_atr: float
    rsi_14: float
    vol_ratio_20d: float
    high_20d_prev: float
    low_20d_prev: float
    ret_5d_pct: float
    ret_20d_pct: float
    vwap_deviation_pct: float
    intraday_range_pos_pct: float


class HK1347ActionPlan(BaseModel):
    refreshed_at: str
    stance: str                        # STRONG_BUY / BUY / WATCH / NEUTRAL / SELL / STRONG_SELL
    stance_cn: str
    intraday_bias_cn: str
    composite_score: float
    tech_score: float
    intraday_vwap_score: float
    flow_score: float
    ah_valuation_score: float
    news_score: float
    ideal_buy_price: float
    aggressive_buy_price: float
    deep_value_buy_price: float
    breakout_buy_price: float
    buy_zone_low: float
    buy_zone_high: float
    intraday_t0_sell_price: float
    sell_target_1_price: float
    sell_target_2_price: float
    stop_loss_price: float
    trailing_protect_price: float
    reward_risk_ratio: float
    buy_levels: list[HK1347PriceLevel] = Field(default_factory=list)
    sell_levels: list[HK1347PriceLevel] = Field(default_factory=list)
    rationale: list[str] = Field(default_factory=list)
    risk_warnings: list[str] = Field(default_factory=list)


class HK1347NewsItem(BaseModel):
    news_id: str = ""
    published_at: str
    source: str
    title: str
    summary: str = ""
    url: str = ""
    scope: str = "COMPANY"             # COMPANY / FILING / RESEARCH / INDUSTRY / HK_TECH_TAPE
    scope_cn: str = "华虹直属"
    polarity: str = "NEUTRAL"          # BULLISH / BEARISH / NEUTRAL
    polarity_level: str = "NEUTRAL"    # STRONG_BULLISH / BULLISH / NEUTRAL / BEARISH / STRONG_BEARISH
    polarity_cn: str = "⚖️ 中性观察"
    impact_score: float = 0.0          # [-100.0, +100.0]
    sentiment_score: float = 0.0       # [-1.0, +1.0]
    event_type: str = "GENERAL"
    matched_rules: list[str] = Field(default_factory=list)
    matched_keywords: list[str] = Field(default_factory=list)
    is_veto: bool = False


class HK1347NewsRuleSpec(BaseModel):
    rule_id: str
    name: str
    bullish_criteria: str
    bearish_criteria: str
    weight_range: str


class HK1347NewsRadarReport(BaseModel):
    refreshed_at: str
    data_mode: str = "LIVE_MULTI_SOURCE"
    auto_refresh_seconds: int = 30
    total_count: int = 0
    bullish_count: int = 0
    bearish_count: int = 0
    neutral_count: int = 0
    veto_count: int = 0
    net_sentiment_index: float = 0.0
    barometer_label_cn: str = "多空均衡观察"
    bull_ratio_pct: float = 50.0
    bear_ratio_pct: float = 50.0
    rules: list[HK1347NewsRuleSpec] = Field(default_factory=list)
    bullish_items: list[HK1347NewsItem] = Field(default_factory=list)
    bearish_items: list[HK1347NewsItem] = Field(default_factory=list)
    neutral_items: list[HK1347NewsItem] = Field(default_factory=list)
    all_items: list[HK1347NewsItem] = Field(default_factory=list)


class HK1347AnalysisResult(BaseModel):
    quote: HK1347QuoteSnapshot
    technical: HK1347TechnicalMetrics
    action_plan: HK1347ActionPlan
    position: HK1347PositionAnalysis = Field(default_factory=HK1347PositionAnalysis)
    peer_linkage: HK1347PeerLinkage
    intraday_series: list[HK1347IntradayPoint] = Field(default_factory=list)
    daily_bars: list[HK1347DailyBarItem] = Field(default_factory=list)
    recent_news: list[HK1347NewsItem] = Field(default_factory=list)
    news_radar: Optional[HK1347NewsRadarReport] = None
