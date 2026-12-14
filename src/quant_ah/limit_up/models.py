from __future__ import annotations

from enum import Enum
from pydantic import BaseModel, Field


class ContinuationTier(str, Enum):
    HIGH_PROB_SURGE = "HIGH_PROB_SURGE"
    GOOD_PREMIUM = "GOOD_PREMIUM"
    NEUTRAL_WATCH = "NEUTRAL_WATCH"
    TRAP_CAUTION = "TRAP_CAUTION"


class FactorScoreBreakdown(BaseModel):
    seal_strength: float = Field(..., description="封单硬度与锁筹力得分 (0-100, 权重25%)")
    seal_timing: float = Field(..., description="封板时点与分时统治力得分 (0-100, 权重20%)")
    chip_turnover: float = Field(..., description="量价筹码良性换手度得分 (0-100, 权重20%)")
    sector_synergy: float = Field(..., description="板块集群共振与身位卡位得分 (0-100, 权重15%)")
    streak_momentum: float = Field(..., description="连板梯队高度与反包弹性得分 (0-100, 权重10%)")
    cap_elasticity: float = Field(..., description="流通市值容量与资金适配得分 (0-100, 权重10%)")


class LimitUpStockItem(BaseModel):
    symbol: str = Field(..., description="标准化代码，如 000721.SZ / 603316.SH")
    code: str = Field(..., description="6位股票代码")
    name: str
    board_type: str = Field(..., description="沪深主板10% / 创业板20% / 科创板20% / 北证30% / ST5%")
    limit_pct_rule: int = Field(10, description="涨停制度幅度: 10 / 20 / 30 / 5")
    is_st: bool = False
    sector: str = Field(..., description="所属细分行业板块")
    macro_theme: str = Field(..., description="所属大类主线赛道")

    price: float
    prev_close: float
    open_price: float
    low_price: float
    pct_chg: float
    open_pct: float = Field(..., description="今日开盘涨跌幅 (%)")
    intraday_amplitude_pct: float = Field(0.0, description="日内振幅 (%)")

    turnover_rate_pct: float = Field(..., description="换手率 (%)")
    turnover_cny_mn: float = Field(..., description="成交额 (百万元 CNY)")
    float_mkt_cap_bn: float = Field(..., description="流通市值 (十亿元/亿元换算: 此处统一为亿元 CNY)")
    total_mkt_cap_bn: float = Field(..., description="总市值 (亿元 CNY)")

    seal_funds_cny_mn: float = Field(..., description="当前买一封板资金 (百万元 CNY)")
    bid1_lots: int = Field(0, description="买一封单手数 (手)")
    seal_to_float_pct: float = Field(..., description="封流比 = 封板资金 / 流通市值 (%)")
    seal_to_turnover_pct: float = Field(..., description="封成比 = 封板资金 / 当日成交额 (%)")

    first_seal_time: str = Field(..., description="首次封板时间 HH:MM:SS")
    last_seal_time: str = Field(..., description="最后封板时间 HH:MM:SS")
    broken_count: int = Field(0, description="盘中炸板打开次数")
    streak_count: int = Field(1, description="当前连续涨停板数")
    zt_days_window: int = Field(1, description="近N天涨停统计窗口天数")
    zt_count_in_window: int = Field(1, description="近N天内涨停次数")
    zt_stats_label: str = Field(..., description="如 首板 / 2连板 / 6天4板")

    board_shape: str = Field(..., description="一字锁筹板 / T字回封板 / 早盘秒板 / 良性换手板 / 分歧回封板 / 尾盘偷袭板")
    sector_role: str = Field(..., description="👑 板块空间龙 / ⚡ 板块首封先锋 / 🏛️ 容量中军 / 🔗 板块梯队助攻")
    sector_sealed_count: int = Field(1, description="所属板块当日封板总数")

    continuation_score: float = Field(..., description="次日继续上涨综合概率评分 (0-100)")
    next_day_up_prob_pct: float = Field(..., description="模型映射次日冲高/续涨胜率估计 (%)")
    factor_scores: FactorScoreBreakdown
    tier: ContinuationTier
    tier_cn: str
    expected_next_open_range: str = Field(..., description="预计次日开盘与溢价区间描述")
    next_day_plan: str = Field(..., description="次日集合竞价与盘中接力/兑现应对策略")
    rationale: list[str] = Field(default_factory=list)
    risk_flags: list[str] = Field(default_factory=list)


class LimitUpSectorGroup(BaseModel):
    sector: str
    macro_theme: str
    sealed_count: int
    broken_count: int
    sector_seal_rate_pct: float
    max_streak: int
    high_prob_count: int
    good_premium_count: int
    total_seal_funds_mn: float
    total_turnover_mn: float
    avg_continuation_score: float
    sector_heat_score: float
    leader_symbol: str
    leader_name: str
    leader_streak_label: str
    stocks: list[LimitUpStockItem]


class StrategyRulePillar(BaseModel):
    code: str
    title: str
    weight_label: str
    core_metrics: str
    bullish_logic: str
    trap_warning: str
    base_weight_pct: float | None = None
    current_weight_pct: float | None = None
    weight_delta_pct: float | None = None
    empirical_ic: float | None = None
    auto_update_mechanism: str = ""
    active_param_summary: str = ""


class AdaptiveScoringStrategySpec(BaseModel):
    code: str = Field(..., description="策略唯一编码，如 S_SEAL / S_REGIME_VETO")
    name: str = Field(..., description="可自动更新的涨停打分策略名称")
    category: str = Field(..., description="策略类别：因子权重自学习 / 区间参数自校准 / 情绪与风控门控自适应")
    auto_updatable: bool = True
    base_weight_pct: float | None = Field(None, description="先验基准权重 (%)")
    current_weight_pct: float | None = Field(None, description="当前自动校准生效权重 (%)")
    weight_delta_pct: float | None = Field(None, description="较基准权重偏移百分点")
    empirical_ic: float | None = Field(None, description="基于T+1核验样本的因子截面RankIC")
    empirical_spread_pct: float | None = Field(None, description="因子高分组vs低分组次日收益差 (%)")
    effectiveness_label: str = Field("⚖️ 先验基准运行", description="近期实测有效性评级")
    active_params_text: str = Field("", description="当前生效的核心动态参数描述")
    scoring_logic: str = Field(..., description="该策略如何对涨停股打分")
    auto_update_logic: str = Field(..., description="该策略如何根据复盘数据与市场情绪自动更新")
    last_update_note: str = Field("", description="最近一次自动更新调整说明")


class StrategyEvolutionEntry(BaseModel):
    version: str
    updated_at: str
    trigger: str
    verified_samples: int
    regime_label: str = ""
    summary: str
    weights_pct: dict[str, float] = Field(default_factory=dict)
    thresholds: dict[str, float] = Field(default_factory=dict)


class AdaptiveStrategyState(BaseModel):
    version: str = "v1.0"
    auto_update_enabled: bool = True
    updated_at: str = ""
    last_trigger: str = "baseline_init"
    verified_sample_count: int = 0
    verified_snapshot_count: int = 0
    active_regime_mode: str = "均衡标准模式"

    base_weights: dict[str, float] = Field(default_factory=dict)
    effective_weights: dict[str, float] = Field(default_factory=dict)
    empirical_ic_by_factor: dict[str, float] = Field(default_factory=dict)
    empirical_spread_by_factor: dict[str, float] = Field(default_factory=dict)
    regime_tilt_by_factor: dict[str, float] = Field(default_factory=dict)

    high_prob_threshold: float = 77.0
    good_premium_threshold: float = 66.0
    neutral_watch_threshold: float = 53.0
    optimal_turnover_low_pct: float = 6.0
    optimal_turnover_high_pct: float = 16.5
    broken_board_penalty_pts: float = 13.0
    cm20_bonus_pts: float = 10.0
    dragon_role_bonus_mult: float = 1.0
    late_sneak_cap_score: float = 52.0
    rotten_board_cap_score: float = 48.0

    update_summary: str = ""
    strategies: list[AdaptiveScoringStrategySpec] = Field(default_factory=list)
    evolution_history: list[StrategyEvolutionEntry] = Field(default_factory=list)


class LimitUpPersistenceStatus(BaseModel):
    auto_persisted: bool = False
    storage_dir: str = "data/limit_up"
    snapshot_id: str | None = None
    saved_at: str | None = None
    latest_snapshot_id: str | None = None
    last_saved_at: str | None = None
    total_snapshots: int = 0
    total_saved_rows: int = 0
    disk_size_kb: float = 0.0
    daily_csv_path: str | None = None
    daily_json_path: str | None = None
    daily_md_path: str | None = None
    parquet_path: str | None = None
    files: dict[str, str] = Field(default_factory=dict)


class StreakLadderRow(BaseModel):
    streak_level: str
    board_count_num: int
    stock_count: int
    share_pct: float
    avg_continuation_score: float
    avg_seal_funds_mn: float
    avg_turnover_pct: float
    high_prob_count: int
    representative_stocks: list[str] = Field(default_factory=list)
    diagnosis: str = ""


class SectorReviewItem(BaseModel):
    sector: str
    macro_theme: str
    sealed_count: int
    broken_count: int
    seal_rate_pct: float
    max_streak: int
    total_seal_funds_mn: float
    total_turnover_mn: float
    avg_score: float
    dragon_name: str
    vanguard_name: str
    anchor_name: str
    echelon_status: str
    review_comment: str


class LimitUpReviewReport(BaseModel):
    generated_at: str
    trade_date: str
    market_session_label: str
    snapshot_id: str | None = None
    strategy_version: str = "v1.0"
    strategy_auto_updated: bool = False

    headline_verdict: str
    emotion_score: float
    emotion_label: str
    emotion_cycle_stage: str
    emotion_diagnosis: str

    total_sealed_count: int
    total_broken_count: int
    market_seal_rate_pct: float
    max_streak_count: int
    max_streak_stocks: list[str] = Field(default_factory=list)
    total_seal_funds_bn: float = 0.0
    total_zt_turnover_bn: float = 0.0
    board_10cm_count: int = 0
    board_20cm_count: int = 0
    st_sealed_count: int = 0

    streak_ladder: list[StreakLadderRow] = Field(default_factory=list)
    sector_reviews: list[SectorReviewItem] = Field(default_factory=list)
    early_strong_boards: list[dict] = Field(default_factory=list)
    divergence_reseal_boards: list[dict] = Field(default_factory=list)
    trap_warning_boards: list[dict] = Field(default_factory=list)

    t1_verification_summary: dict = Field(default_factory=dict)
    adaptive_strategy: AdaptiveStrategyState
    tomorrow_playbook: list[str] = Field(default_factory=list)
    saved_files: dict[str, str] = Field(default_factory=dict)
    markdown_report: str = ""


class LimitUpDashboardResponse(BaseModel):
    generated_at: str
    trade_date: str
    is_intraday_live: bool
    market_session_label: str
    auto_refresh_seconds: int = 1800
    data_source: str

    total_sealed_count: int
    total_broken_count: int
    market_seal_rate_pct: float
    max_streak_count: int
    max_streak_stocks: list[str] = Field(default_factory=list)
    first_board_count: int
    multi_board_count: int
    board_20cm_count: int
    high_prob_count: int
    good_premium_count: int

    market_emotion_score: float
    market_emotion_label: str
    executive_summary: str

    top_candidates: list[LimitUpStockItem]
    sectors: list[LimitUpSectorGroup]
    strategy_pillars: list[StrategyRulePillar]
    adaptive_strategy: AdaptiveStrategyState | None = None
    persistence_status: LimitUpPersistenceStatus | None = None
