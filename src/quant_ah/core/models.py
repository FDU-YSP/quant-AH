from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class MarketType(str, Enum):
    A_SHARE = "A_SHARE"
    H_SHARE = "H_SHARE"


class AssetType(str, Enum):
    STOCK = "STOCK"
    ETF = "ETF"


class BoardType(str, Enum):
    MAIN = "MAIN"
    STAR_CHINEXT = "STAR_CHINEXT"
    ST = "ST"
    HKEX_MAIN = "HKEX_MAIN"


class SignalAction(str, Enum):
    STRONG_BUY = "STRONG_BUY"
    BUY = "BUY"
    WATCH = "WATCH"
    SELL = "SELL"
    STRONG_SELL = "STRONG_SELL"
    STOP_LOSS = "STOP_LOSS"
    RISK_EXIT = "RISK_EXIT"


class PositionState(str, Enum):
    LOCKED_T0 = "LOCKED_T0"        # A股当日买入受T+1交割锁定，不可发出日内常规卖出
    TRADABLE_T1 = "TRADABLE_T1"    # A股已过夜解锁，次日及以后可正常止盈/止损卖出
    TRADABLE_T0 = "TRADABLE_T0"    # 港股H股T+0，当日即可回转或止损
    CLOSED = "CLOSED"


class SecurityInfo(BaseModel):
    symbol: str                    # e.g. "600036.SH", "03968.HK", or "512480.SH"
    name: str
    market: MarketType
    asset_type: AssetType = AssetType.STOCK
    board: BoardType = BoardType.MAIN
    currency: str = "CNY"
    lot_size: int = 100
    paired_symbol: Optional[str] = None
    sector: str = "综合金融"
    etf_category: Optional[str] = None     # e.g. "宽基核心ETF" / "硬科技主题ETF" / "跨境港股T+0 ETF"
    t0_tradable: bool = False              # True for HK stocks and cross-border/gold A-share ETFs
    is_st: bool = False
    is_southbound: bool = True


class OHLCVBar(BaseModel):
    symbol: str
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    prev_close: float
    volume: float
    turnover: float
    vwap: float
    southbound_net_inflow: float = 0.0


class NewsEvent(BaseModel):
    event_id: str
    published_at: datetime
    source: str                    # CNINFO / HKEXNEWS / CLS / GELONGHUI
    title: str
    content: str = ""
    symbols: list[str] = Field(default_factory=list)
    event_type: str = "GENERAL"
    sentiment_score: float = 0.0   # [-1.0, +1.0]
    is_veto_risk: bool = False     # 折价配股/供股/合股/立案调查/延迟业绩等一票否决雷区
    confidence: float = 0.75
    summary: str = ""


class TradeSignal(BaseModel):
    signal_id: str
    created_at: datetime
    symbol: str
    name: str
    paired_symbol: Optional[str] = None
    market: MarketType
    action: SignalAction
    source_strategy: str           # RESONANCE / TREND_MOMENTUM / AH_PREMIUM / NEWS_CATALYST / RISK_CONTROL
    composite_score: float
    trigger_price: float
    entry_low: float
    entry_high: float
    stop_loss_price: float
    target_price: float
    lot_size: int
    horizon: str = "短中线波段 (5~15交易日)"
    rationale: list[str] = Field(default_factory=list)
    risk_note: str = ""
    fillable: bool = True


class ShadowPosition(BaseModel):
    symbol: str
    name: str
    market: MarketType
    entry_signal_id: str
    entry_date: date
    entry_price: float
    current_price: float
    highest_price: float
    stop_loss_price: float
    target_price: float
    state: PositionState
    unrealized_pnl_pct: float = 0.0
    near_stop_warning: bool = False


class SignalAuditRecord(BaseModel):
    signal_id: str
    trade_date: date
    signal_time: str
    symbol: str
    name: str
    market: MarketType
    action: SignalAction
    source_strategy: str
    signal_price: float
    close_price: float
    intraday_net_return_pct: float
    mfe_pct: float
    mae_pct: float
    saved_loss_pct: float = 0.0
    fillable: bool = True
    verdict: str = ""


class WatchlistCandidate(BaseModel):
    symbol: str
    name: str
    market: MarketType
    paired_symbol: Optional[str] = None
    close_price: float
    breakout_trigger_price: float
    support_price: float
    composite_preview_score: float
    catalyst_tag: str


class DailyReviewReport(BaseModel):
    trade_date: date
    executed_at: datetime
    trigger_scenario: str
    scheduled_trigger_time: str
    a_index_ret_pct: float
    chy_index_ret_pct: float
    hk_index_ret_pct: float
    hstech_ret_pct: float
    tail_hour_hk_ret_pct: float
    a_turnover_trillion_cny: float
    hk_turnover_billion_hkd: float
    southbound_net_hkd_bn: float
    ah_premium_index: float
    market_temperature: float
    next_regime_multiplier: float
    next_regime_label: str
    leading_sectors: list[str] = Field(default_factory=list)
    buy_signals_count: int = 0
    sell_signals_count: int = 0
    intraday_buy_win_rate: float = 0.0
    rolling_20d_win_rate: float = 0.0
    strategy_scorecard: dict[str, dict[str, float]] = Field(default_factory=dict)
    decay_warnings: list[str] = Field(default_factory=list)
    audits: list[SignalAuditRecord] = Field(default_factory=list)
    shadow_positions: list[ShadowPosition] = Field(default_factory=list)
    tomorrow_watchlist: list[WatchlistCandidate] = Field(default_factory=list)
    markdown_text: str = ""


class SectorOverviewItem(BaseModel):
    sector: str
    stock_count: int
    up_count: int
    down_count: int
    flat_count: int
    avg_pct_chg: float
    ret_5d_pct: float = 0.0
    above_ema20_ratio_pct: float = 0.0
    total_turnover_yi: float = 0.0
    sector_heat_score: float
    stance: str                    # FOCUS_OVERWEIGHT / ROTATION_WATCH / NEUTRAL_HOLD / AVOID_UNDERWEIGHT
    stance_cn: str                 # 重点主线关注 / 轮动跟踪 / 均衡中性 / 弱势规避
    leader_symbol: str
    leader_name: str
    leader_pct_chg: float
    laggard_symbol: str = ""
    laggard_name: str = ""
    laggard_pct_chg: float = 0.0
    linked_etfs: list[str] = Field(default_factory=list)
    summary: str = ""


class ActionableRecommendation(BaseModel):
    symbol: str
    name: str
    asset_type: AssetType = AssetType.STOCK
    market: MarketType
    currency: str
    sector: str
    etf_category: Optional[str] = None
    paired_symbol: Optional[str] = None
    ah_ratio_pct: Optional[float] = None
    t0_tradable: bool = False
    lot_size: int = 100
    current_price: float
    pct_chg: float
    ret_5d_pct: float = 0.0
    alpha_20d_pct: float = 0.0
    vol_ratio_20d: float = 1.0
    turnover_yi: float = 0.0
    composite_score: float
    tech_score: float
    flow_score: float
    ah_or_etf_score: float
    news_score: float
    sector_score: float = 50.0
    tier: str                      # STRONG_BUY / BUY / WATCH / SELL / STRONG_SELL
    tier_cn: str                   # 强烈推荐买入 / 推荐逢低买入 / 重点关注跟踪 / 建议止盈减仓 / 强烈建议卖出
    ideal_buy_price: float         # 建议核心买入参考价 (卖出信号时为下方企稳接回支撑参考价)
    buy_zone_low: float            # 建议分批买入区间下沿
    buy_zone_high: float           # 建议分批买入区间上沿
    sell_target_price: float       # 目标卖出止盈价 (卖出信号时为建议逢高/现价卖出离场价)
    stop_loss_price: float         # 风控止损卖出价
    reward_risk_ratio: float = 1.8
    trading_rule_tag: str = ""
    rationale: list[str] = Field(default_factory=list)

