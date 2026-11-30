from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field

from quant_ah.core.models import AssetType


class USSecurityInfo(BaseModel):
    symbol: str                              # e.g. "NVDA", "AAPL", "BABA", "SPY"
    tencent_kline_code: str                  # e.g. "NVDA.OQ", "BABA.N", "SPY.AM"
    name: str                                # Chinese display name
    english_name: str = ""
    exchange: str = "NASDAQ"                 # NASDAQ / NYSE / NYSE_ARCA
    asset_type: AssetType = AssetType.STOCK
    currency: str = "USD"
    lot_size: int = 1                        # US equities trade in 1-share increments
    sector: str = "AI算力与半导体"
    etf_category: Optional[str] = None
    is_china_adr: bool = False
    hk_paired_symbol: Optional[str] = None   # e.g. "09988.HK"
    adr_hk_ratio: Optional[float] = None     # How many HK ordinary shares equal 1 US ADR (e.g. 8.0 for BABA)


class USIndexItem(BaseModel):
    code: str
    name: str
    last: float
    pct_chg: float
    change: float = 0.0


class USMarketOverview(BaseModel):
    session_status: str                      # PRE_MARKET / REGULAR / AFTER_HOURS / CLOSED
    session_status_cn: str
    dst_mode_cn: str                         # 美东冬令时 EST (盘中 22:30-05:00) / 美东夏令时 EDT (盘中 21:30-04:00)
    usd_cny: float
    usd_hkd: float
    sp500: USIndexItem
    nasdaq: USIndexItem
    ndx100: USIndexItem
    dow: USIndexItem
    market_temperature: float
    regime_multiplier: float
    regime_label: str
    stock_count: int = 38
    etf_count: int = 6
    sector_count: int = 8


class USADRParityItem(BaseModel):
    us_symbol: str
    name: str
    exchange: str
    hk_symbol: str
    adr_ratio_desc: str                      # e.g. "1 ADR = 8 港股"
    us_price_usd: float
    us_pct_chg: float
    hk_price_hkd: float
    hk_pct_chg: float
    implied_hk_price_hkd: float              # (us_price_usd * usd_hkd) / adr_hk_ratio
    adr_premium_pct: float                   # ((implied_hk - hk_price) / hk_price) * 100
    arb_signal_cn: str


class USSectorOverviewItem(BaseModel):
    sector: str
    stock_count: int
    up_count: int
    down_count: int
    flat_count: int
    avg_pct_chg: float
    ret_5d_pct: float = 0.0
    above_ema20_ratio_pct: float = 0.0
    total_turnover_usd_bn: float = 0.0
    sector_heat_score: float
    stance: str                              # FOCUS_OVERWEIGHT / ROTATION_WATCH / NEUTRAL_HOLD / AVOID_UNDERWEIGHT
    stance_cn: str
    leader_symbol: str
    leader_name: str
    leader_pct_chg: float
    laggard_symbol: str = ""
    laggard_name: str = ""
    laggard_pct_chg: float = 0.0
    linked_etfs: list[str] = Field(default_factory=list)
    summary: str = ""


class USActionableRecommendation(BaseModel):
    symbol: str
    name: str
    english_name: str = ""
    exchange: str
    asset_type: AssetType = AssetType.STOCK
    currency: str = "USD"
    sector: str
    etf_category: Optional[str] = None
    is_china_adr: bool = False
    hk_paired_symbol: Optional[str] = None
    adr_premium_pct: Optional[float] = None
    lot_size: int = 1
    current_price: float
    pct_chg: float
    ret_5d_pct: float = 0.0
    ret_20d_pct: float = 0.0
    alpha_vs_spy_20d_pct: float = 0.0
    vol_ratio_20d: float = 1.0
    turnover_usd_bn: float = 0.0
    market_cap_usd_bn: Optional[float] = None
    composite_score: float
    tech_score: float
    rs_alpha_score: float
    inst_flow_score: float
    catalyst_score: float
    sector_score: float = 50.0
    tier: str                                # STRONG_BUY / BUY / WATCH / NEUTRAL / SELL / STRONG_SELL
    tier_cn: str
    ideal_buy_price: float
    buy_zone_low: float
    buy_zone_high: float
    sell_target_price: float
    stop_loss_price: float
    reward_risk_ratio: float = 1.8
    round_trip_cost_bps: float = 4.5
    trading_rule_tag: str = ""
    rationale: list[str] = Field(default_factory=list)


class USMarketScanResult(BaseModel):
    data_mode: str
    overview: USMarketOverview
    sectors: list[USSectorOverviewItem]
    focus_sectors: list[USSectorOverviewItem]
    avoid_sectors: list[USSectorOverviewItem]
    stock_recommendations: list[USActionableRecommendation]
    etf_recommendations: list[USActionableRecommendation]
    adr_parities: list[USADRParityItem]
    relative_curves: dict[str, list[float]] = Field(default_factory=dict)
    market_summary_text: str
