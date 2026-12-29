from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
import logging
from pathlib import Path
import time as _time
from typing import Optional

import httpx
import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from quant_ah.a_hype.watchlist import (
    AHypeWatchlistStore,
    CURATED_HYPE_POOL,
    resolve_ashare_board,
)
from quant_ah.core.config import DATA_DIR
from quant_ah.limit_up.provider import classify_macro_theme, normalize_sector_name

logger = logging.getLogger(__name__)


class AIndexQuote(BaseModel):
    symbol: str
    name: str
    last: float
    pct_chg: float


class AHypeCandidate(BaseModel):
    symbol: str                     # e.g. "300308.SZ"
    code: str                       # e.g. "300308"
    name: str
    board_label: str                # "沪市主板 10cm" / "创业板 20cm" / "科创板 20cm"
    limit_pct_rule: int             # 10 / 20 / 30
    lot_size: int                   # 100 or 200
    sector: str
    macro_theme: str
    is_custom: bool = False

    # Real-time quote & returns
    current_price: float
    pct_chg: float
    intraday_vwap: float
    ret_5d_pct: float
    ret_10d_pct: float
    float_mkt_cap_yi: float         # 流通市值 (亿元)

    # Volume & liquidity observation
    today_turnover_yi: float        # 今日成交额 (亿元)
    avg_turnover_5d_yi: float       # 近5日日均成交额 (亿元)
    peak_turnover_10d_yi: float     # 近10日最大单日成交额 (亿元)
    turnover_rate_pct: float        # 今日换手率 (%)
    vol_ratio_5_20: float           # 近5日均量 / 前20日均量 (倍)
    today_vol_vs_5d: float          # 今日成交量 / 近5日均量 (倍)
    volume_pattern_cn: str          # 量价形态诊断 (如 "爆量涨停后缩量回踩锁筹" / "倍量突破放量进攻")

    # Limit-up gene & hype factor metrics
    has_recent_zt: bool
    zt_count_10d: int               # 近10个交易日涨停次数
    zt_count_20d: int               # 近20个交易日涨停次数
    max_streak_10d: int             # 近10日最高连板数
    days_since_last_zt: int         # 距离最近一次涨停的交易日天数 (0=今日涨停, 1=昨日涨停...)
    last_zt_date: str               # 最近涨停日期 YYYY-MM-DD
    last_zt_close: float            # 最近涨停收盘价
    last_zt_low: float              # 最近涨停阳线最低价 (起爆防守底)
    last_zt_mid: float              # 最近涨停实体中位价 (强弱分水岭)
    pullback_from_high_pct: float   # 距近10日最高价回撤幅度 (%, 0表示创新高, 负数表示回踩)
    theme_zt_cluster_count: int     # 所属主线题材近期涨停家数共振度
    hype_summary_cn: str            # 炒作基因简述 (如 "10天2板 · AI算力主线14家共振")

    # Technical anchors
    ema_5: float
    ema_10: float
    ema_20: float
    atr_14_pct: float

    # 4 Sub-scores (0~100) & 3 Switchable Strategy Scores
    hype_factor_score: float        # 炒作因子分 (题材共振 + 连板身位 + 20cm弹性 + 游资盘口)
    volume_surge_score: float       # 放量承接分 (成交额体量 + 5/20倍量 + 换手健康度 + 缩量洗盘锁筹)
    limit_up_gene_score: float      # 涨停基因分 (涨停频次 + 连板高度 + 距今鲜活度 + 涨停底支撑)
    entry_timing_score: float       # 买点性价比分 (贴近买点 + 盈亏比 + 防追高安全度)
    score_balanced: float           # 综合游资优选分
    score_pullback: float           # 强势回调低吸分
    score_breakout: float           # 放量反包突破分

    # Customized Trading Strategy & Buy Price Guidance (CNY, 0.01 tick)
    strategy_code: str              # "FIRST_YIN_DIP" / "MA_PULLBACK_DIP" / "N_WAVE_BREAKOUT" / "STRONG_RELAY" / "WAIT_OBSERVE"
    strategy_name_cn: str           # e.g. "🎯 涨停首阴·5日线分歧低吸"
    strategy_note_cn: str = ""      # 一句话策略核心备注（直接展示在列表策略列）
    strategy_trigger_cn: str = ""   # 该策略触发条件说明
    strategy_formula_cn: str = ""   # 该策略定制买入价计算锚点说明
    strategy_taboo_cn: str = ""     # 该策略 T+1 操作禁忌说明
    buy_timing_status: str          # "IN_BUY_ZONE" / "WAIT_DIP" / "RIGHT_BREAKOUT" / "OVEREXTENDED"
    buy_timing_label_cn: str        # e.g. "🟢 已入买点区间 · 可考虑分批低吸"
    ideal_buy_price: float          # 首选建议考虑买入价
    dist_to_ideal_buy_pct: float    # 现价相对首选买入价偏离% (正数=现价高于买点需等回落)
    buy_zone_low: float             # 建议建仓区间下沿
    buy_zone_high: float            # 建议建仓区间上沿
    deep_buy_price: float           # 防守接针低吸价 (10日线/涨停实底)
    breakout_buy_price: float       # 右侧放量突破确认买点
    chase_warn_price: float         # 追高红线价 (高于此价勿追，防T+1吃面)
    stop_loss_price: float          # 次日 T+1 破位纪律止损价
    stop_loss_pct: float            # 相对首选买点止损幅度 (%)
    target_1_price: float           # 第一止盈目标价 (短线冲高兑现)
    target_1_pct: float
    target_2_price: float           # 第二止盈目标价 (二波主升目标)
    target_2_pct: float
    reward_risk_ratio: float        # 预期盈亏比 R/R
    one_lot_cost_cny: float         # 按首选买点买 1 手所需金额 (元)
    position_advice_cn: str         # 仓位与 T+1 执行纪律提示

    signal_tags: list[str] = Field(default_factory=list)
    strategy_bullets: list[str] = Field(default_factory=list)
    risk_warnings: list[str] = Field(default_factory=list)


class AHypeOverview(BaseModel):
    trade_date: str
    session_status: str
    session_status_cn: str
    sse_index: AIndexQuote
    szse_index: AIndexQuote
    chinext_index: AIndexQuote
    star50_index: AIndexQuote
    market_temperature: float
    hype_env_label: str
    scanned_count: int
    recent_zt_qualified_count: int
    in_buy_zone_count: int
    hot_themes: list[dict] = Field(default_factory=list)
    sectors: list[str] = Field(default_factory=list)


class AHypeScreenResult(BaseModel):
    data_mode: str
    generated_at: str
    min_turnover_yi: float
    recent_zt_only: bool
    lookback_zt_days: int
    custom_symbols: list[str] = Field(default_factory=list)
    overview: AHypeOverview
    candidates: list[AHypeCandidate] = Field(default_factory=list)
    mode_catalog: list[dict] = Field(default_factory=list)
    strategy_catalog: list[dict] = Field(default_factory=list)
    filter_catalog: list[dict] = Field(default_factory=list)


MODE_CATALOG: list[dict[str, str]] = [
    {
        "mode": "balanced",
        "title_cn": "⚖️ 综合游资优选策略",
        "weights_cn": "炒作因子 30% + 放量承接 28% + 涨停基因 22% + 买点性价比 20%",
        "scene_cn": "适合震荡轮动或常规盘面，兼顾主线辨识度、成交流动性与当日低吸安全性。",
        "note_cn": "优先把「处于主线风口、成交额充沛且现价贴近合理支撑位」的标的排在前列，避免单纯按涨幅追高。",
    },
    {
        "mode": "pullback",
        "title_cn": "🎯 涨停回调低吸策略（首阴 / 均线龙回头）",
        "weights_cn": "买点性价比 30% + 放量锁筹 26% + 炒作因子 24% + 涨停基因 20%（回调形态额外 +12 分）",
        "scene_cn": "适合情绪分歧日、指数回踩日或稳健型左侧挂单交易者。",
        "note_cn": "专门筛选刚经历放量涨停、随后缩量回踩 5日/10日均线或涨停阳线中枢的标的，追求高盈亏比水下低吸。",
    },
    {
        "mode": "breakout",
        "title_cn": "⚡ 放量反包突破策略（N字二波 / 弱转强）",
        "weights_cn": "炒作因子 34% + 放量进攻 32% + 涨停基因 22% + 买点性价比 12%（反包接力额外 +12 分）",
        "scene_cn": "适合短线游资温度较高（≥60）、主线抱团爆发的右侧进攻行情。",
        "note_cn": "聚焦最强抱团题材核心股，捕捉缩量洗盘结束后重新放量站上 5 日线或冲击前高颈线的二波起爆点。",
    },
]

STRATEGY_CATALOG: dict[str, dict[str, str]] = {
    "FIRST_YIN_DIP": {
        "code": "FIRST_YIN_DIP",
        "name_cn": "🎯 涨停首阴分歧 · 5日线/涨停中枢低吸",
        "short_note_cn": "刚涨停1~3日温和回踩不破板底，锚定5日线与涨停实体中位博弈反包",
        "trigger_cn": "距最近涨停 1~3 个交易日，距高点回撤 1%~11.5%，且现价守住涨停阳线最低价。",
        "logic_cn": "强势股首波涨停后首次分歧洗盘，短线获利盘换手出清但主力底仓仍在（缩量至峰量 35%~78% 最佳），极易触发次日反包。",
        "formula_cn": "首选买入价 = min(现价, 0.55×EMA5 + 0.45×max(涨停实体中位价, EMA10))；防守接针位锚定涨停起爆底与 EMA10。",
        "taboo_cn": "严禁早盘急拉红盘追高；A股 T+1 次日若放量跌破涨停阳线最低价无条件止损。",
    },
    "MA_PULLBACK_DIP": {
        "code": "MA_PULLBACK_DIP",
        "name_cn": "🛡️ 龙回头缩量洗盘 · 10日线/起爆底潜伏",
        "short_note_cn": "涨停立桩后多日缩量回踩10/20日线或起爆底，低位潜伏等资金回流",
        "trigger_cn": "近期有涨停基因，经历多日震荡洗盘回落至 EMA10 / EMA20 或涨停起爆底上方企稳。",
        "logic_cn": "人气股第一波炒作充分换手降波后，围绕 10日线与起爆成本区构筑支撑平台，一旦板块回流常走出「龙回头」大阳反弹。",
        "formula_cn": "首选买入价锚定 max(EMA10, 涨停阳线最低价) 与 EMA20 共振支撑带；止损设在起爆底下方约 3%。",
        "taboo_cn": "未见缩量企稳信号前切勿一次性满仓，有效跌破起爆底与 20 日均线需果断离场。",
    },
    "N_WAVE_BREAKOUT": {
        "code": "N_WAVE_BREAKOUT",
        "name_cn": "⚡ 缩量洗盘企稳 · N字放量反包买点",
        "short_note_cn": "涨停洗盘2~10日后重新放量站上5日线，回踩日内均价或突破颈线跟进",
        "trigger_cn": "距前次涨停 2~10 日，今日重新站稳 EMA5、日内翻红且量比回升（≥0.95 倍 5日均量）。",
        "logic_cn": "洗盘调整结束信号出现，主力资金二次点火发动「N字二波」主升行情，属于右侧确认型进攻策略。",
        "formula_cn": "首选低吸价锚定日内分时均价线（VWAP）与 EMA5；若带量突破前高颈线（右侧突破价）可顺势确认跟进。",
        "taboo_cn": "无量虚拉突破前高极易冲高回落吃套，必须配合日内明显放量与主线板块共振。",
    },
    "STRONG_RELAY": {
        "code": "STRONG_RELAY",
        "name_cn": "🔥 今日涨停锁筹 · 次日分时均线低吸/弱转强",
        "short_note_cn": "今日已封死涨停锁筹，不宜盲目排板，重点制定次日分歧回踩承接预案",
        "trigger_cn": "今日封死涨停板（主板 +10% / 创业科创 +20%），筹码日内高度锁定。",
        "logic_cn": "当日封板后排单成交往往意味着炸板风险，实战更优解是将其纳入次日早盘观察池，做分歧回踩均线承接或小高开弱转强。",
        "formula_cn": "定制次日回踩分时均线（较涨停价小幅回撤 1.5%~2.8%）的首选承接价，并给出小幅高开弱转强确认位。",
        "taboo_cn": "切忌次日巨量高开 >5%~7% 后缩量秒追，谨防获利盘集中兑现形成「天地板/大阴面」。",
    },
    "WAIT_OBSERVE": {
        "code": "WAIT_OBSERVE",
        "name_cn": "👀 趋势回撤观察 · 等企稳站回5日线再介入",
        "short_note_cn": "已跌破涨停起爆底或近期尚无涨停，暂列观察，等站回5日线再右侧考虑",
        "trigger_cn": "股价跌破最近涨停起爆阳线最低价，或属于自选跟踪中近期尚未出现涨停的整理标的。",
        "logic_cn": "起爆多头结构暂时受损或短线缺乏游资进攻合力，上方套牢筹码待消化，优先防守看戏。",
        "formula_cn": "仅提供回撤至 EMA20 附近的极端防守观察价，以及重新放量站上 EMA5/EMA10 的企稳确认线。",
        "taboo_cn": "严禁在破位阴跌途中因「觉得跌多了便宜」而盲目重仓抄底补仓。",
    },
}

FILTER_CATALOG: list[dict[str, str]] = [
    {
        "key": "ALL",
        "label_cn": "全部入围",
        "note_cn": "展示当前成交额门槛与涨停时间窗口下全部入围标的，按所选顶层策略评分排序。",
    },
    {
        "key": "IN_ZONE",
        "label_cn": "🟢 已到考虑买入价",
        "note_cn": "筛选现价已回落进入「首选买点区间」或「深水支撑区」且多头结构未破位的标的，具备当日分批挂单低吸条件。",
    },
    {
        "key": "WAIT_DIP",
        "label_cn": "🟡 挂单等回踩买点",
        "note_cn": "筛选形态强势但现价略高于理想支撑位的标的，建议按系统给出的首选参考买入价预设低吸委托，不盘中追涨。",
    },
    {
        "key": "SHRINK_LOCK",
        "label_cn": "💎 爆量板后缩量洗盘",
        "note_cn": "经典游资锁筹模型：涨停后回调 1~7 日，成交量萎缩至涨停峰量的 28%~82% 且守住起爆底，抛压衰竭信号明确。",
    },
    {
        "key": "20CM",
        "label_cn": "🚀 20cm创业/科创",
        "note_cn": "仅看创业板（300/301）与科创板（688）±20% 涨跌幅标的，主线爆发期套利空间大，建议单票仓位比主板略轻。",
    },
    {
        "key": "STREAK",
        "label_cn": "🔥 连板/多板妖股基因",
        "note_cn": "筛选近 10 日内出现 ≥2 连板或 ≥2 次涨停的高辨识度人气龙头，市场记忆强，首次分歧回踩往往有资金反核承接。",
    },
]


def _round_cny(px: float) -> float:
    return round(max(float(px), 0.01), 2)


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return float(max(lo, min(hi, val)))


def _ema_last(arr: np.ndarray, span: int) -> float:
    if len(arr) == 0:
        return 0.0
    s = pd.Series(arr, dtype=float)
    return float(s.ewm(span=span, adjust=False).mean().iloc[-1])


class AShareHypeScreener:
    """Screens A-share stocks combining Hype Factors + Large Volume + Recent Limit-Up Boards,
    and generates tailored T+1 entry prices, pullback zones, breakout triggers, and stops.
    """

    EASTMONEY_ZT_URL = (
        "https://push2ex.eastmoney.com/getTopicZTPool"
        "?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt"
        "&Pageindex=0&pagesize=500&sort=amount:desc&date={date_yyyymmdd}"
    )

    def __init__(
        self,
        prefer_live: bool = True,
        watchlist_store: AHypeWatchlistStore | None = None,
        limit_up_dir: Path | None = None,
    ) -> None:
        self.prefer_live = prefer_live
        self.watchlist_store = watchlist_store or AHypeWatchlistStore()
        self.limit_up_dir = limit_up_dir or (DATA_DIR / "limit_up")
        self._zt_pool_cache: tuple[float, date, dict[str, dict]] | None = None
        self._kline_cache: dict[tuple[date, tuple[str, ...]], tuple[float, dict[str, pd.DataFrame]]] = {}

    @staticmethod
    def _to_tc_code(symbol: str) -> str:
        code = symbol.split(".")[0]
        if symbol.endswith(".SH"):
            return f"sh{code}"
        if symbol.endswith(".BJ"):
            return f"bj{code}"
        return f"sz{code}"

    def invalidate_cache(self) -> None:
        self._zt_pool_cache = None
        self._kline_cache.clear()

    def screen(
        self,
        as_of: datetime | None = None,
        force_refresh: bool = False,
        min_turnover_yi: float = 3.0,
        recent_zt_only: bool = True,
        lookback_zt_days: int = 12,
    ) -> AHypeScreenResult:
        now = as_of or datetime.now()
        lookback_zt_days = max(3, min(20, int(lookback_zt_days)))
        min_turnover_yi = max(0.0, float(min_turnover_yi))
        if force_refresh:
            self.invalidate_cache()

        watch_items = self.watchlist_store.list_items()
        custom_map = {it.symbol: it for it in watch_items}

        if self.prefer_live:
            mkt_date, sess_code, sess_cn, indices = self._fetch_market_clock_and_indices(now)
            zt_meta_map = self._discover_recent_zt_candidates(mkt_date, force_refresh=force_refresh)
            candidate_Registry = self._merge_candidate_universe(zt_meta_map, custom_map)
            rt_quotes = self._batch_fetch_live_quotes(list(candidate_Registry.keys()))
            if len(rt_quotes) >= 10:
                klines = self._batch_fetch_daily_klines(
                    list(rt_quotes.keys()),
                    mkt_date,
                    rt_quotes,
                    force_refresh=force_refresh,
                )
                if len(klines) >= 10:
                    return self._evaluate_all(
                        now=now,
                        mkt_date=mkt_date,
                        sess_code=sess_code,
                        sess_cn=sess_cn,
                        indices=indices,
                        registry=candidate_Registry,
                        rt_quotes=rt_quotes,
                        klines=klines,
                        custom_map=custom_map,
                        min_turnover_yi=min_turnover_yi,
                        recent_zt_only=recent_zt_only,
                        lookback_zt_days=lookback_zt_days,
                        data_mode=f"LIVE_ASHARE_HYPE ({len(klines)}只高频扫描)",
                    )

        # Deterministic offline fallback (tests or full network outage)
        mkt_date, sess_code, sess_cn, indices, reg, rt_q, kl_map = self._build_offline_bundle(
            now, custom_map
        )
        return self._evaluate_all(
            now=now,
            mkt_date=mkt_date,
            sess_code=sess_code,
            sess_cn=sess_cn,
            indices=indices,
            registry=reg,
            rt_quotes=rt_q,
            klines=kl_map,
            custom_map=custom_map,
            min_turnover_yi=min_turnover_yi,
            recent_zt_only=recent_zt_only,
            lookback_zt_days=lookback_zt_days,
            data_mode="OFFLINE_SYNTHETIC_ASHARE",
        )

    # ------------------------------------------------------------------
    # Step 1: Market Clock, Major A-Share Indices & Recent ZT Discovery
    # ------------------------------------------------------------------
    def _fetch_market_clock_and_indices(
        self, fallback_dt: datetime
    ) -> tuple[date, str, str, dict[str, AIndexQuote]]:
        default_idx = {
            "sse": AIndexQuote(symbol="000001.SH", name="上证指数", last=3380.0, pct_chg=0.45),
            "szse": AIndexQuote(symbol="399001.SZ", name="深证成指", last=10680.0, pct_chg=0.72),
            "chinext": AIndexQuote(symbol="399006.SZ", name="创业板指", last=2235.0, pct_chg=1.05),
            "star50": AIndexQuote(symbol="000688.SH", name="科创50", last=1025.0, pct_chg=1.28),
        }
        mkt_date = fallback_dt.date()
        sess_code = "POST_CLOSE"
        sess_cn = f"盘后复盘定格 ({mkt_date.isoformat()})"

        try:
            headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"}
            with httpx.Client(trust_env=False, timeout=5.0, headers=headers) as cli:
                resp = cli.get("https://qt.gtimg.cn/q=sh000001,sz399001,sz399006,sh000688")
            if resp.status_code == 200:
                key_map = {
                    "sh000001": ("sse", "000001.SH", "上证指数"),
                    "sz399001": ("szse", "399001.SZ", "深证成指"),
                    "sz399006": ("chinext", "399006.SZ", "创业板指"),
                    "sh000688": ("star50", "000688.SH", "科创50"),
                }
                for line in resp.text.strip().splitlines():
                    if "=" not in line or "~" not in line:
                        continue
                    lhs, rhs = line.split("=", 1)
                    tc = lhs.strip().removeprefix("v_")
                    if tc not in key_map:
                        continue
                    f = rhs.strip('";').split("~")
                    if len(f) < 35 or not f[3]:
                        continue
                    slot, sym, nm = key_map[tc]
                    last_v = float(f[3])
                    prev_v = float(f[4]) if f[4] else last_v
                    pct_v = float(f[32]) if f[32] else ((last_v - prev_v) / max(prev_v, 0.01) * 100.0)
                    default_idx[slot] = AIndexQuote(
                        symbol=sym, name=nm, last=round(last_v, 2), pct_chg=round(pct_v, 2)
                    )
                    if tc == "sh000001" and len(f[30]) >= 14:
                        dt_s = f[30][:14]
                        mkt_dt = datetime.strptime(dt_s, "%Y%m%d%H%M%S")
                        mkt_date = mkt_dt.date()
                        t = mkt_dt.time()
                        if time(9, 15) <= t < time(9, 30):
                            sess_code = "CALL_AUCTION"
                            sess_cn = f"集合竞价 ({mkt_dt.strftime('%H:%M:%S')})"
                        elif time(9, 30) <= t <= time(11, 31):
                            sess_code = "MORNING_LIVE"
                            sess_cn = f"早盘连续交易 ({mkt_dt.strftime('%H:%M:%S')})"
                        elif time(11, 31) < t < time(13, 0):
                            sess_code = "LUNCH_BREAK"
                            sess_cn = "午间休市 (11:30 定格)"
                        elif time(13, 0) <= t <= time(15, 2):
                            sess_code = "AFTERNOON_LIVE"
                            sess_cn = f"午盘连续交易 ({mkt_dt.strftime('%H:%M:%S')})"
                        else:
                            sess_code = "POST_CLOSE"
                            sess_cn = f"已收盘 · 次日T+1买点预案 ({mkt_date.isoformat()})"
        except Exception as exc:
            logger.debug(f"Index probe warning: {exc}")

        return mkt_date, sess_code, sess_cn, default_idx

    def _discover_recent_zt_candidates(
        self, mkt_date: date, force_refresh: bool = False
    ) -> dict[str, dict]:
        now_mono = _time.monotonic()
        if (
            not force_refresh
            and self._zt_pool_cache is not None
            and self._zt_pool_cache[1] == mkt_date
            and (now_mono - self._zt_pool_cache[0]) < 150.0
        ):
            return self._zt_pool_cache[2]

        agg: dict[str, dict] = {}

        # A) Query recent 10 calendar days (covers ~6-8 trading days) from Eastmoney ZT Pool in parallel
        probe_dates = [
            mkt_date - timedelta(days=d)
            for d in range(0, 12)
            if (mkt_date - timedelta(days=d)).weekday() < 5
        ][:8]

        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/124.0.0.0",
            "Referer": "https://quote.eastmoney.com/ztb/",
            "Accept": "application/json, text/plain, */*",
        }

        def _fetch_one_date(d_obj: date) -> tuple[date, list[dict]]:
            url = self.EASTMONEY_ZT_URL.format(date_yyyymmdd=d_obj.strftime("%Y%m%d"))
            try:
                with httpx.Client(trust_env=False, timeout=4.2, headers=headers) as cli:
                    r = cli.get(url)
                if r.status_code == 200:
                    pool = ((r.json() or {}).get("data") or {}).get("pool") or []
                    return d_obj, pool
            except Exception:
                pass
            return d_obj, []

        with ThreadPoolExecutor(max_workers=6) as pool_exec:
            for d_obj, rows in pool_exec.map(_fetch_one_date, probe_dates):
                d_iso = d_obj.isoformat()
                for row in rows:
                    code = str(row.get("c", "")).strip()
                    name = str(row.get("n", "")).strip()
                    if not code or not name or "ST" in name.upper() or code.startswith(("43", "83", "87", "92", "200", "900")):
                        continue
                    std_sym = f"{code}.SH" if code.startswith(("60", "68")) else f"{code}.SZ"
                    sector = normalize_sector_name(row.get("hybk"))
                    theme = classify_macro_theme(sector)
                    amt_yi = float(row.get("amount") or 0.0) / 1e8
                    ltsz_yi = float(row.get("ltsz") or 0.0) / 1e8
                    streak = max(1, int(row.get("lbc") or 1))
                    zttj = row.get("zttj") or {}
                    zt_ct = max(streak, int(zttj.get("ct") or streak))

                    cur = agg.get(std_sym)
                    if cur is None:
                        agg[std_sym] = {
                            "symbol": std_sym,
                            "code": code,
                            "name": name,
                            "sector": sector,
                            "theme": theme,
                            "em_zt_dates": {d_iso},
                            "max_streak": streak,
                            "zttj_ct": zt_ct,
                            "peak_amt_yi": amt_yi,
                            "float_cap_yi": ltsz_yi,
                        }
                    else:
                        cur["em_zt_dates"].add(d_iso)
                        cur["max_streak"] = max(cur["max_streak"], streak)
                        cur["zttj_ct"] = max(cur["zttj_ct"], zt_ct)
                        cur["peak_amt_yi"] = max(cur["peak_amt_yi"], amt_yi)
                        if ltsz_yi > 0:
                            cur["float_cap_yi"] = ltsz_yi

        # B) Also merge local persisted limit_up_snapshots.parquet if present
        pq_path = self.limit_up_dir / "limit_up_snapshots.parquet"
        if pq_path.exists():
            try:
                df_lu = pd.read_parquet(pq_path)
                if not df_lu.empty and "symbol" in df_lu.columns:
                    cutoff_s = (mkt_date - timedelta(days=15)).isoformat()
                    recent_df = df_lu[df_lu["trade_date"].astype(str) >= cutoff_s]
                    for _, r in recent_df.iterrows():
                        sym = str(r.get("symbol", "")).strip()
                        nm = str(r.get("name", "")).strip()
                        if not sym or "ST" in nm.upper() or sym.endswith(".BJ"):
                            continue
                        code = sym.split(".")[0]
                        sec_nm = normalize_sector_name(str(r.get("sector", "")))
                        amt_yi = float(r.get("turnover_cny_mn") or 0.0) / 100.0
                        streak = max(1, int(r.get("consecutive_boards") or 1))
                        t_date = str(r.get("trade_date", ""))[:10]
                        cur = agg.get(sym)
                        if cur is None:
                            agg[sym] = {
                                "symbol": sym,
                                "code": code,
                                "name": nm,
                                "sector": sec_nm,
                                "theme": classify_macro_theme(sec_nm),
                                "em_zt_dates": {t_date} if t_date else set(),
                                "max_streak": streak,
                                "zttj_ct": streak,
                                "peak_amt_yi": amt_yi,
                                "float_cap_yi": float(r.get("float_mkt_cap_bn") or 0.0),
                            }
                        else:
                            if t_date:
                                cur["em_zt_dates"].add(t_date)
                            cur["max_streak"] = max(cur["max_streak"], streak)
                            cur["peak_amt_yi"] = max(cur["peak_amt_yi"], amt_yi)
            except Exception as exc:
                logger.debug(f"Local limit-up parquet merge warning: {exc}")

        self._zt_pool_cache = (now_mono, mkt_date, agg)
        return agg

    def _merge_candidate_universe(
        self, zt_meta_map: dict[str, dict], custom_map: dict[str, object]
    ) -> dict[str, dict]:
        merged: dict[str, dict] = {}

        # 1. Always include user's custom watchlist symbols first
        for sym, item in custom_map.items():
            code = sym.split(".")[0]
            zt_info = zt_meta_map.get(sym, {})
            merged[sym] = {
                "symbol": sym,
                "code": code,
                "name": getattr(item, "name", "") or zt_info.get("name", sym),
                "sector": zt_info.get("sector") or getattr(item, "sector", "自选重点题材"),
                "theme": zt_info.get("theme") or classify_macro_theme(getattr(item, "sector", "")),
                "em_zt_dates": set(zt_info.get("em_zt_dates", set())),
                "max_streak": int(zt_info.get("max_streak", 0)),
                "peak_amt_yi": float(zt_info.get("peak_amt_yi", 0.0)),
                "float_cap_yi": float(zt_info.get("float_cap_yi", 0.0)),
            }

        # 2. Rank discovered recent limit-up stocks by liquidity & hype strength (take top 72 liquid names)
        ranked_zt = sorted(
            zt_meta_map.values(),
            key=lambda x: (
                1 if x.get("peak_amt_yi", 0.0) >= 3.5 else 0,
                len(x.get("em_zt_dates", ())) * 3.0 + min(x.get("peak_amt_yi", 0.0), 40.0) * 0.35 + x.get("max_streak", 1) * 2.0,
            ),
            reverse=True,
        )
        for info in ranked_zt[:72]:
            sym = info["symbol"]
            if sym not in merged:
                merged[sym] = dict(info)

        # 3. Supplement with curated high-beta A-share hot-theme pool up to ~96 total symbols
        for cur in CURATED_HYPE_POOL:
            sym = cur["symbol"]
            if sym in merged:
                if merged[sym]["sector"] in ("综合与其他", "自选重点题材"):
                    merged[sym]["sector"] = cur["sector"]
                    merged[sym]["theme"] = cur["theme"]
                continue
            if len(merged) >= 96:
                break
            merged[sym] = {
                "symbol": sym,
                "code": cur["code"],
                "name": cur["name"],
                "sector": cur["sector"],
                "theme": cur["theme"],
                "em_zt_dates": set(),
                "max_streak": 0,
                "peak_amt_yi": 0.0,
                "float_cap_yi": 0.0,
            }

        return merged

    # ------------------------------------------------------------------
    # Step 2: Live LV1 Quotes + 65-Day QFQ Daily K-Lines
    # ------------------------------------------------------------------
    def _batch_fetch_live_quotes(self, symbols: list[str]) -> dict[str, dict]:
        out: dict[str, dict] = {}
        if not symbols:
            return out
        tc_to_sym = {self._to_tc_code(s): s for s in symbols}
        tc_list = list(tc_to_sym.keys())
        headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"}

        with httpx.Client(trust_env=False, timeout=6.0, headers=headers) as cli:
            for idx in range(0, len(tc_list), 60):
                chunk = tc_list[idx : idx + 60]
                try:
                    resp = cli.get(f"https://qt.gtimg.cn/q={','.join(chunk)}")
                    if resp.status_code != 200:
                        continue
                    for line in resp.text.strip().splitlines():
                        if "=" not in line or "~" not in line:
                            continue
                        lhs, rhs = line.split("=", 1)
                        tc = lhs.strip().removeprefix("v_")
                        sym = tc_to_sym.get(tc)
                        if not sym:
                            continue
                        p = rhs.strip('";').split("~")
                        if len(p) < 46 or not p[3]:
                            continue
                        last_p = float(p[3] or 0.0)
                        if last_p <= 0:
                            continue
                        nm = str(p[1] or "").strip()
                        prev_c = float(p[4] or last_p)
                        open_p = float(p[5] or last_p)
                        vol_lots = float(p[6] or 0.0)
                        high_p = float(p[33] or max(open_p, last_p))
                        low_p = float(p[34] or min(open_p, last_p))
                        pct_chg = float(p[32]) if p[32] else ((last_p - prev_c) / max(prev_c, 0.01) * 100.0)
                        amt_wan = float(p[37] or 0.0)
                        turnover_yi = amt_wan / 10000.0
                        hs_pct = float(p[38] or 0.0)
                        float_cap_yi = float(p[44] or 0.0)
                        vol_shares = vol_lots * 100.0
                        vwap = (
                            (amt_wan * 10000.0) / vol_shares
                            if (vol_shares > 0 and amt_wan > 0 and low_p * 0.92 <= ((amt_wan * 10000.0) / vol_shares) <= high_p * 1.08)
                            else (open_p + high_p + low_p + 2.0 * last_p) / 5.0
                        )
                        out[sym] = {
                            "name": nm,
                            "last": round(last_p, 2),
                            "prev_close": round(prev_c, 2),
                            "open": round(open_p, 2),
                            "high": round(high_p, 2),
                            "low": round(low_p, 2),
                            "pct_chg": round(pct_chg, 2),
                            "volume_shares": vol_shares,
                            "turnover_yi": round(turnover_yi, 3),
                            "turnover_rate_pct": round(hs_pct, 2),
                            "float_cap_yi": round(float_cap_yi, 2),
                            "vwap": round(vwap, 2),
                            "quote_date": str(p[30])[:8] if len(p[30]) >= 8 else "",
                        }
                except Exception as exc:
                    logger.debug(f"Batch LV1 quote chunk warning: {exc}")
        return out

    def _batch_fetch_daily_klines(
        self,
        symbols: list[str],
        mkt_date: date,
        rt_quotes: dict[str, dict],
        force_refresh: bool = False,
    ) -> dict[str, pd.DataFrame]:
        cache_key = (mkt_date, tuple(sorted(symbols)))
        now_mono = _time.monotonic()
        base_map: dict[str, pd.DataFrame] = {}

        if not force_refresh and cache_key in self._kline_cache:
            ts, cached = self._kline_cache[cache_key]
            if (now_mono - ts) < 180.0:
                base_map = cached

        if not base_map:
            headers = {"Referer": "https://gu.qq.com/", "User-Agent": "Mozilla/5.0"}
            with httpx.Client(trust_env=False, timeout=7.5, headers=headers) as cli:
                def _fetch_one(sym: str) -> tuple[str, pd.DataFrame | None]:
                    tc = self._to_tc_code(sym)
                    urls = (
                        f"https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get?param={tc},day,,,68,qfq",
                        f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={tc},day,,,68,qfq",
                    )
                    for u in urls:
                        try:
                            r = cli.get(u)
                            if r.status_code != 200:
                                continue
                            data_obj = (r.json().get("data") or {}).get(tc) or {}
                            rows = data_obj.get("qfqday") or data_obj.get("day") or []
                            if not rows or len(rows) < 22:
                                continue
                            parsed = []
                            for row in rows:
                                if len(row) < 6:
                                    continue
                                dt_str = str(row[0])[:10]
                                o_p = float(row[1])
                                c_p = float(row[2])
                                h_p = float(row[3])
                                l_p = float(row[4])
                                vol_sh = float(row[5]) * 100.0
                                vwap_e = (o_p + h_p + l_p + 2.0 * c_p) / 5.0
                                amt_yi = (vol_sh * vwap_e) / 1e8
                                parsed.append(
                                    {
                                        "date": dt_str,
                                        "open": o_p,
                                        "high": h_p,
                                        "low": l_p,
                                        "close": c_p,
                                        "volume": vol_sh,
                                        "turnover_yi": amt_yi,
                                    }
                                )
                            if len(parsed) >= 22:
                                return sym, pd.DataFrame(parsed)
                        except Exception:
                            continue
                    return sym, None

                with ThreadPoolExecutor(max_workers=12) as pool_exec:
                    for s_key, df_res in pool_exec.map(_fetch_one, symbols):
                        if df_res is not None:
                            base_map[s_key] = df_res

            if base_map:
                self._kline_cache[cache_key] = (now_mono, base_map)

        # Overlay latest real-time quote bar onto today's date
        overlaid: dict[str, pd.DataFrame] = {}
        mkt_iso = mkt_date.isoformat()
        for sym, df_base in base_map.items():
            df = df_base.copy()
            rt = rt_quotes.get(sym)
            if rt and rt.get("last", 0) > 0:
                q_d = rt.get("quote_date", "")
                rt_iso = f"{q_d[:4]}-{q_d[4:6]}-{q_d[6:8]}" if len(q_d) == 8 else mkt_iso
                new_row = {
                    "date": rt_iso,
                    "open": rt["open"],
                    "high": rt["high"],
                    "low": rt["low"],
                    "close": rt["last"],
                    "volume": max(rt["volume_shares"], 100.0),
                    "turnover_yi": max(rt["turnover_yi"], 0.01),
                }
                if df.iloc[-1]["date"] == rt_iso:
                    for col, val in new_row.items():
                        df.at[df.index[-1], col] = val
                elif rt_iso > str(df.iloc[-1]["date"]):
                    df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
            overlaid[sym] = df.tail(65).reset_index(drop=True)

        return overlaid

    # ------------------------------------------------------------------
    # Step 3 & 4: Factor Scoring + Customized Buy Price & Strategy Plan
    # ------------------------------------------------------------------
    def _evaluate_all(
        self,
        *,
        now: datetime,
        mkt_date: date,
        sess_code: str,
        sess_cn: str,
        indices: dict[str, AIndexQuote],
        registry: dict[str, dict],
        rt_quotes: dict[str, dict],
        klines: dict[str, pd.DataFrame],
        custom_map: dict[str, object],
        min_turnover_yi: float,
        recent_zt_only: bool,
        lookback_zt_days: int,
        data_mode: str,
    ) -> AHypeScreenResult:
        # First pass: detect recent limit-ups across all K-lines to compute theme cluster resonance
        per_sym_zt: dict[str, dict] = {}
        theme_counter: Counter[str] = Counter()

        for sym, df in klines.items():
            if len(df) < 20:
                continue
            meta = registry.get(sym, {})
            rt = rt_quotes.get(sym, {})
            nm = rt.get("name") or meta.get("name") or sym
            if "ST" in nm.upper():
                continue
            code = sym.split(".")[0]
            board_cn, limit_rule, lot_size, is_20cm = resolve_ashare_board(code, nm)
            zt_thresh = 19.35 if limit_rule == 20 else (29.1 if limit_rule == 30 else 9.62)

            closes = df["close"].to_numpy(dtype=float)
            prev_closes = np.roll(closes, 1)
            prev_closes[0] = closes[0]
            daily_pct = (closes - prev_closes) / np.maximum(prev_closes, 0.01) * 100.0
            dates_arr = df["date"].astype(str).tolist()
            em_dates: set[str] = set(meta.get("em_zt_dates") or set())

            is_zt_arr = [
                (i > 0 and (daily_pct[i] >= zt_thresh or dates_arr[i] in em_dates))
                for i in range(len(df))
            ]

            recent_slice_n = min(lookback_zt_days, len(df) - 1)
            zt_indices_20d = [i for i in range(max(1, len(df) - 20), len(df)) if is_zt_arr[i]]
            zt_indices_recent = [
                i for i in range(max(1, len(df) - recent_slice_n), len(df)) if is_zt_arr[i]
            ]

            # Max consecutive streak in last 12 bars
            max_streak = int(meta.get("max_streak") or 0)
            cur_st = 0
            for i in range(max(1, len(df) - 12), len(df)):
                if is_zt_arr[i]:
                    cur_st += 1
                    max_streak = max(max_streak, cur_st)
                else:
                    cur_st = 0

            has_recent = len(zt_indices_recent) > 0
            theme = meta.get("theme") or classify_macro_theme(meta.get("sector", ""))
            if has_recent:
                theme_counter[theme] += 1

            per_sym_zt[sym] = {
                "name": nm,
                "code": code,
                "board_cn": board_cn,
                "limit_rule": limit_rule,
                "lot_size": lot_size,
                "is_20cm": is_20cm,
                "zt_thresh": zt_thresh,
                "daily_pct": daily_pct,
                "is_zt_arr": is_zt_arr,
                "zt_indices_recent": zt_indices_recent,
                "zt_indices_20d": zt_indices_20d,
                "max_streak": max_streak,
                "has_recent": has_recent,
                "sector": meta.get("sector") or "热门题材",
                "theme": theme,
            }

        # Market sentiment temperature (0~100)
        avg_idx_pct = float(
            np.mean([
                indices["sse"].pct_chg,
                indices["szse"].pct_chg,
                indices["chinext"].pct_chg * 1.2,
                indices["star50"].pct_chg * 1.2,
            ])
        )
        zt_active_total = sum(1 for v in per_sym_zt.values() if v["has_recent"])
        mkt_temp = round(_clamp(52.0 + avg_idx_pct * 11.5 + min(zt_active_total, 45) * 0.45, 12.0, 96.0), 1)
        if mkt_temp >= 68:
            env_label = "🔥 游资情绪高涨 · 适合主线分歧低吸与反包接力"
        elif mkt_temp >= 46:
            env_label = "⚖️ 结构性轮动 · 严守5日/10日线买点低吸，勿追高缩量板"
        else:
            env_label = "🛡️ 情绪退潮防守 · 仅轻仓博弈核心容量龙深水回踩"

        candidates: list[AHypeCandidate] = []
        total_recent_zt_qualified = 0

        for sym, zinfo in per_sym_zt.items():
            is_custom = sym in custom_map
            df = klines[sym]
            rt = rt_quotes[sym]

            closes = df["close"].to_numpy(dtype=float)
            highs = df["high"].to_numpy(dtype=float)
            lows = df["low"].to_numpy(dtype=float)
            opens = df["open"].to_numpy(dtype=float)
            vols = df["volume"].to_numpy(dtype=float)
            amts = df["turnover_yi"].to_numpy(dtype=float)

            cur_px = float(rt["last"])
            prev_c = float(rt["prev_close"])
            pct_chg = float(rt["pct_chg"])
            vwap = float(rt["vwap"])
            today_amt_yi = max(float(rt["turnover_yi"]), float(amts[-1]))
            avg_amt_5d_yi = float(np.mean(amts[-5:]))
            peak_amt_10d_yi = float(np.max(amts[-10:]))
            hs_pct = float(rt.get("turnover_rate_pct") or 0.0)
            float_cap_yi = float(
                rt.get("float_cap_yi") or registry.get(sym, {}).get("float_cap_yi") or 0.0
            )
            if hs_pct <= 0 and float_cap_yi > 0:
                hs_pct = round(today_amt_yi / float_cap_yi * 100.0, 2)

            # Volume & recent limit-up filter (always keep user's custom watchlist symbols visible)
            vol_liquid_ok = max(avg_amt_5d_yi, today_amt_yi, peak_amt_10d_yi * 0.75) >= min_turnover_yi
            if zinfo["has_recent"] and vol_liquid_ok:
                total_recent_zt_qualified += 1

            if not is_custom:
                if recent_zt_only and not zinfo["has_recent"]:
                    continue
                if not vol_liquid_ok:
                    continue

            vol_5 = float(np.mean(vols[-5:]))
            vol_prev_20 = float(np.mean(vols[-25:-5])) if len(vols) >= 25 else float(np.mean(vols[:-5] or vols))
            vol_ratio_5_20 = round(vol_5 / max(vol_prev_20, 1.0), 2)
            today_vol_vs_5d = round(float(vols[-1]) / max(vol_5, 1.0), 2)

            ema5 = _ema_last(closes, 5)
            ema10 = _ema_last(closes, 10)
            ema20 = _ema_last(closes, 20)
            tr = np.maximum(
                highs[1:] - lows[1:],
                np.maximum(np.abs(highs[1:] - closes[:-1]), np.abs(lows[1:] - closes[:-1])),
            )
            atr14 = float(pd.Series(tr).ewm(span=14, adjust=False).mean().iloc[-1]) if len(tr) else cur_px * 0.04
            atr_pct = round(atr14 / max(cur_px, 0.01) * 100.0, 2)

            ret_5d = round((cur_px - closes[-6]) / max(closes[-6], 0.01) * 100.0, 2) if len(closes) >= 6 else pct_chg
            ret_10d = round((cur_px - closes[-11]) / max(closes[-11], 0.01) * 100.0, 2) if len(closes) >= 11 else ret_5d

            # Anchor on most recent limit-up candle (or strongest surge candle for non-ZT custom stock)
            zt_idxs = zinfo["zt_indices_recent"] or zinfo["zt_indices_20d"]
            if zt_idxs:
                last_zt_idx = zt_idxs[-1]
                days_since_zt = (len(df) - 1) - last_zt_idx
                last_zt_date = str(df.iloc[last_zt_idx]["date"])
                last_zt_close = float(closes[last_zt_idx])
                last_zt_open = float(opens[last_zt_idx])
                last_zt_low = float(lows[last_zt_idx])
                last_zt_mid = (max(last_zt_open, closes[max(0, last_zt_idx - 1)]) + last_zt_close) / 2.0
                zt_peak_vol = float(np.max(vols[max(0, last_zt_idx - 1) : last_zt_idx + 1]))
            else:
                best_rel = int(np.argmax(zinfo["daily_pct"][-10:])) + max(0, len(df) - 10)
                days_since_zt = 99
                last_zt_date = "近期无涨停"
                last_zt_close = float(closes[best_rel])
                last_zt_low = float(lows[best_rel])
                last_zt_mid = (float(opens[best_rel]) + last_zt_close) / 2.0
                zt_peak_vol = float(np.max(vols[-10:]))

            high_10d = float(np.max(highs[-10:]))
            pullback_high_pct = round((cur_px - high_10d) / max(high_10d, 0.01) * 100.0, 2)

            # Volume-price pattern classification
            shrink_vs_zt_peak = float(vols[-1]) / max(zt_peak_vol, 1.0)
            is_pullback_shrinking = (
                1 <= days_since_zt <= 7
                and pullback_high_pct <= -2.0
                and 0.28 <= shrink_vs_zt_peak <= 0.82
                and cur_px >= last_zt_low * 0.985
            )
            if days_since_zt == 0:
                vol_pattern_cn = (
                    f"今日放量涨停突破 ({today_vol_vs_5d:.1f}倍量)"
                    if today_vol_vs_5d >= 1.25
                    else "今日缩量锁筹涨停"
                )
            elif is_pullback_shrinking:
                vol_pattern_cn = f"爆量板后缩量洗盘 ({int(shrink_vs_zt_peak * 100)}%峰量锁筹)"
            elif today_vol_vs_5d >= 1.35 and pct_chg > 2.0:
                vol_pattern_cn = f"分歧后再度放量进攻 ({today_vol_vs_5d:.2f}x均量)"
            elif hs_pct >= 35.0 and pct_chg < 0:
                vol_pattern_cn = f"⚠️ 高位巨量换手分歧 ({hs_pct:.1f}%换手)"
            else:
                vol_pattern_cn = f"5日均额 {avg_amt_5d_yi:.1f}亿 · 量比 {vol_ratio_5_20:.2f}x"

            theme_cluster = int(theme_counter.get(zinfo["theme"], 1))
            zt_ct_10 = len(zinfo["zt_indices_recent"])
            zt_ct_20 = len(zinfo["zt_indices_20d"])
            max_streak = max(zinfo["max_streak"], (1 if zt_ct_10 > 0 else 0))

            # ---- Score 1: Hype Factor Score (0~100) ----
            cluster_pts = min(32.0, theme_cluster * 4.5 + 8.0)
            streak_pts = min(30.0, zt_ct_10 * 9.5 + max(0, max_streak - 1) * 8.0)
            elastic_pts = 16.0 if zinfo["is_20cm"] else 9.0
            if 25.0 <= float_cap_yi <= 350.0:
                cap_pts = 20.0
            elif float_cap_yi > 350.0 and avg_amt_5d_yi >= 20.0:
                cap_pts = 18.0  # 大容量主线中军
            elif float_cap_yi > 0:
                cap_pts = 11.0
            else:
                cap_pts = 14.0
            hype_score = round(_clamp(cluster_pts + streak_pts + elastic_pts + cap_pts), 1)

            # ---- Score 2: Volume Surge & Structure Score (0~100) ----
            amt_pts = _clamp(np.log1p(max(avg_amt_5d_yi, today_amt_yi)) / np.log1p(35.0) * 38.0, 6.0, 38.0)
            surge_pts = _clamp((vol_ratio_5_20 - 0.85) * 24.0, 4.0, 28.0)
            if 6.5 <= hs_pct <= 26.0:
                hs_pts = 20.0
            elif 3.0 <= hs_pct < 6.5 or 26.0 < hs_pct <= 34.0:
                hs_pts = 13.0
            elif hs_pct > 38.0:
                hs_pts = 4.0
            else:
                hs_pts = 10.0
            lock_bonus = 14.0 if is_pullback_shrinking else (10.0 if (today_vol_vs_5d >= 1.25 and pct_chg > 0) else 5.0)
            vol_score = round(_clamp(amt_pts + surge_pts + hs_pts + lock_bonus), 1)

            # ---- Score 3: Limit-Up Gene Score (0~100) ----
            if not zinfo["has_recent"]:
                lu_score = round(_clamp(20.0 + zt_ct_20 * 15.0), 1)
            else:
                freshness_pts = max(8.0, 38.0 - days_since_zt * 3.6)
                hold_zt_support = 24.0 if cur_px >= last_zt_mid else (15.0 if cur_px >= last_zt_low else 4.0)
                freq_pts = min(38.0, zt_ct_10 * 14.0 + max(0, max_streak - 1) * 9.0)
                lu_score = round(_clamp(freshness_pts + hold_zt_support + freq_pts), 1)

            # ---- Step 4: Tailored Trading Strategy & Buy Prices ----
            limit_mult = zinfo["limit_rule"] / 100.0
            today_zt_cap = _round_cny(prev_c * (1.0 + limit_mult))
            is_sealed_today = days_since_zt == 0 and cur_px >= today_zt_cap * 0.994

            # Key technical support & breakout anchors
            support_fast = max(ema5, last_zt_mid) if cur_px >= last_zt_low else ema5
            support_mid = max(ema10, last_zt_low) if last_zt_low > 0 else ema10
            prev_bar_high = float(highs[-2]) if len(highs) >= 2 else high_10d
            neck_high = min(high_10d, max(prev_bar_high, last_zt_close))

            if is_sealed_today:
                # Case A: Sealed at limit-up today -> Next-day weak-to-strong / intraday VWAP dip buy plan
                strategy_code = "STRONG_RELAY"
                strategy_name_cn = "🔥 今日涨停锁筹 · 次日分时均线低吸/弱转强"
                ideal_buy = _round_cny(min(cur_px * 0.99, max(min(ema5, cur_px * 0.985), cur_px * (0.972 if zinfo["is_20cm"] else 0.982))))
                deep_buy = _round_cny(min(ideal_buy - 0.02, max(last_zt_mid, cur_px * 0.94)))
                breakout_buy = _round_cny(cur_px * (1.025 if zinfo["is_20cm"] else 1.018))
                chase_warn = _round_cny(cur_px * (1.065 if zinfo["is_20cm"] else 1.045))
                stop_loss = _round_cny(min(deep_buy * 0.965, max(last_zt_low, cur_px * 0.92)))
            elif 1 <= days_since_zt <= 3 and -11.5 <= pullback_high_pct <= -1.0 and cur_px >= last_zt_low * 0.98:
                # Case B: Classic First-Yin / 5-day MA Dragon Pullback (强势首阴/5日线低吸)
                strategy_code = "FIRST_YIN_DIP"
                strategy_name_cn = "🎯 涨停首阴分歧 · 5日线/涨停中枢低吸"
                raw_ideal = 0.55 * ema5 + 0.45 * max(last_zt_mid, ema10)
                ideal_buy = _round_cny(min(cur_px, max(last_zt_low * 1.008, raw_ideal)))
                deep_buy = _round_cny(min(ideal_buy - 0.02, max(last_zt_low, ema10 * 0.995)))
                breakout_buy = _round_cny(max(cur_px * 1.012, min(prev_bar_high + 0.02, high_10d)))
                chase_warn = _round_cny(ideal_buy * (1.055 if zinfo["is_20cm"] else 1.038))
                stop_loss = _round_cny(min(deep_buy * 0.972, last_zt_low * 0.982))
            elif 2 <= days_since_zt <= 10 and cur_px >= ema5 and pct_chg >= 0.8 and today_vol_vs_5d >= 0.95:
                # Case C: Washout finished, volume re-expanding -> N-wave Second Surge (N字反包二波)
                strategy_code = "N_WAVE_BREAKOUT"
                strategy_name_cn = "⚡ 缩量洗盘企稳 · N字放量反包买点"
                ideal_buy = _round_cny(min(cur_px, max(ema5, min(vwap, cur_px * 0.992))))
                deep_buy = _round_cny(min(ideal_buy - 0.02, max(ema10, last_zt_low * 1.005)))
                breakout_buy = _round_cny(max(cur_px * 1.006, neck_high + 0.02))
                chase_warn = _round_cny(breakout_buy * (1.045 if zinfo["is_20cm"] else 1.03))
                stop_loss = _round_cny(min(deep_buy * 0.97, max(ema20 * 0.985, last_zt_low * 0.98)))
            elif zinfo["has_recent"] and cur_px >= min(ema20, last_zt_low) * 0.975:
                # Case D: Deeper consolidation back to 10D/20D MA or limit-up base (龙回头潜伏低吸)
                strategy_code = "MA_PULLBACK_DIP"
                strategy_name_cn = "🛡️ 龙回头缩量洗盘 · 10日线/起爆底潜伏"
                anchor = max(support_mid, ema20 * 0.995)
                ideal_buy = _round_cny(min(cur_px, anchor * 1.008))
                deep_buy = _round_cny(min(ideal_buy - 0.02, max(last_zt_low * 0.995, ema20 * 0.985)))
                breakout_buy = _round_cny(max(ema5 * 1.01, cur_px * 1.02))
                chase_warn = _round_cny(ideal_buy * 1.04)
                stop_loss = _round_cny(min(deep_buy * 0.968, last_zt_low * 0.97))
            else:
                # Case E: Broken below limit-up origin or non-ZT custom stock -> strict defensive dip only
                strategy_code = "WAIT_OBSERVE"
                strategy_name_cn = "👀 趋势回撤观察 · 等企稳站回5日线再介入"
                ideal_buy = _round_cny(min(cur_px * 0.985, max(ema20, cur_px * 0.95)))
                deep_buy = _round_cny(ideal_buy * 0.965)
                breakout_buy = _round_cny(max(ema5, ema10) * 1.01)
                chase_warn = _round_cny(breakout_buy * 1.025)
                stop_loss = _round_cny(deep_buy * 0.97)

            strat_meta = STRATEGY_CATALOG.get(strategy_code, STRATEGY_CATALOG["WAIT_OBSERVE"])
            strategy_note_cn = strat_meta["short_note_cn"]
            strategy_trigger_cn = strat_meta["trigger_cn"]
            strategy_formula_cn = strat_meta["formula_cn"]
            strategy_taboo_cn = strat_meta["taboo_cn"]

            # Enforce strict monotonic safety on buy & stop levels
            if deep_buy >= ideal_buy:
                deep_buy = _round_cny(ideal_buy * 0.975)
            if stop_loss >= deep_buy:
                stop_loss = _round_cny(deep_buy * 0.968)

            zone_half = max(0.02, ideal_buy * (0.014 if zinfo["is_20cm"] else 0.010))
            buy_zone_low = _round_cny(max(deep_buy + 0.01, ideal_buy - zone_half))
            buy_zone_high = _round_cny(ideal_buy + zone_half)
            if buy_zone_low >= buy_zone_high:
                buy_zone_low = _round_cny(ideal_buy * 0.992)
                buy_zone_high = _round_cny(ideal_buy * 1.008)

            # Upside targets anchored to ideal_buy + recent high / ATR wave extension
            risk_per_share = max(ideal_buy - stop_loss, ideal_buy * 0.025)
            wave_span = max(atr14 * 2.2, ideal_buy * (0.11 if zinfo["is_20cm"] else 0.075))
            t1_raw = max(high_10d * 0.995, ideal_buy + max(wave_span, risk_per_share * 1.75))
            t1_px = _round_cny(min(ideal_buy * (1.26 if zinfo["is_20cm"] else 1.16), t1_raw))
            t2_px = _round_cny(max(t1_px + 0.05, ideal_buy + max(wave_span * 1.85, risk_per_share * 2.9)))

            stop_pct = round((stop_loss - ideal_buy) / ideal_buy * 100.0, 2)
            t1_pct = round((t1_px - ideal_buy) / ideal_buy * 100.0, 2)
            t2_pct = round((t2_px - ideal_buy) / ideal_buy * 100.0, 2)
            rr_ratio = round(max(t1_px - ideal_buy, 0.02) / max(ideal_buy - stop_loss, 0.02), 2)

            dist_to_ideal_pct = round((cur_px - ideal_buy) / max(ideal_buy, 0.01) * 100.0, 2)

            # Determine real-time buy timing status
            if is_sealed_today:
                buy_status = "OVEREXTENDED"
                buy_label = f"🔴 今日涨停封板 · 预埋次日 {ideal_buy:.2f} 元附近承接"
            elif buy_zone_low * 0.995 <= cur_px <= buy_zone_high * 1.006 and strategy_code != "WAIT_OBSERVE":
                buy_status = "IN_BUY_ZONE"
                buy_label = f"🟢 已入击球区 ({buy_zone_low:.2f}~{buy_zone_high:.2f}) · 可分批低吸"
            elif cur_px < buy_zone_low and cur_px > stop_loss * 1.008 and strategy_code != "WAIT_OBSERVE":
                buy_status = "IN_BUY_ZONE"
                buy_label = f"🟢 回踩深水支撑 ({deep_buy:.2f}~{buy_zone_low:.2f}) · 缩量企稳可吸"
            elif strategy_code == "N_WAVE_BREAKOUT" and abs(cur_px - breakout_buy) / breakout_buy <= 0.018:
                buy_status = "RIGHT_BREAKOUT"
                buy_label = f"🔵 临近反包颈线 · 放量站稳 {breakout_buy:.2f} 元右侧跟进"
            elif cur_px > chase_warn:
                buy_status = "OVEREXTENDED"
                buy_label = f"⚠️ 短线偏高 (+{dist_to_ideal_pct:.1f}%) · 勿追高，等回踩 {ideal_buy:.2f}"
            else:
                buy_status = "WAIT_DIP"
                buy_label = f"🟡 挂单等回踩 {ideal_buy:.2f} 元 (距现价 {-dist_to_ideal_pct:+.1f}%)"

            # ---- Score 4: Entry Timing & Risk/Reward Score (0~100) ----
            prox_penalty = min(42.0, abs(dist_to_ideal_pct) * 3.8)
            rr_pts = _clamp(rr_ratio * 14.5, 8.0, 36.0)
            status_bonus = (
                26.0
                if buy_status == "IN_BUY_ZONE"
                else (20.0 if buy_status == "RIGHT_BREAKOUT" else (12.0 if buy_status == "WAIT_DIP" else 4.0))
            )
            timing_score = round(_clamp(42.0 - prox_penalty + rr_pts + status_bonus), 1)

            # 3 Composite Strategy Mode Scores
            score_balanced = round(
                0.30 * hype_score + 0.28 * vol_score + 0.22 * lu_score + 0.20 * timing_score, 1
            )
            pullback_pref = (
                12.0 if strategy_code in ("FIRST_YIN_DIP", "MA_PULLBACK_DIP") else (-6.0 if is_sealed_today else 0.0)
            )
            score_pullback = round(
                _clamp(0.24 * hype_score + 0.26 * vol_score + 0.20 * lu_score + 0.30 * timing_score + pullback_pref),
                1,
            )
            breakout_pref = (
                12.0 if strategy_code in ("N_WAVE_BREAKOUT", "STRONG_RELAY") else 0.0
            )
            score_breakout = round(
                _clamp(0.34 * hype_score + 0.32 * vol_score + 0.22 * lu_score + 0.12 * timing_score + breakout_pref),
                1,
            )

            # Tags, bullets & warnings
            tags: list[str] = []
            if max_streak >= 2:
                tags.append(f"🔥 {max_streak}连板基因")
            elif zt_ct_10 >= 2:
                tags.append(f"⚡ 10天{zt_ct_10}板")
            elif zt_ct_10 == 1:
                tags.append("🎯 近期首板起爆")

            if zinfo["is_20cm"]:
                tags.append("🚀 20cm高弹性")
            if is_pullback_shrinking:
                tags.append("💎 涨停后缩量锁筹")
            elif vol_ratio_5_20 >= 1.6:
                tags.append(f"📊 {vol_ratio_5_20:.1f}倍放量")
            if theme_cluster >= 4:
                tags.append(f"🏛️ 主线共振({theme_cluster}家)")
            if buy_status == "IN_BUY_ZONE":
                tags.append("🟢 已到参考买点")

            lot_cost = round(ideal_buy * zinfo["lot_size"], 2)
            pos_pct_cap = "15%~20%" if (score_balanced >= 74 and mkt_temp >= 50) else "8%~12%"
            pos_advice = (
                f"单票建议仓位 ≤ {pos_pct_cap}（1手={zinfo['lot_size']}股≈{lot_cost:,.0f}元）；"
                f"可在 {buy_zone_low:.2f}~{buy_zone_high:.2f} 元分 2 笔低吸，A股 T+1 次日跌破 {stop_loss:.2f} 元无条件止损。"
            )

            hype_summary = (
                f"近{lookback_zt_days}日{zt_ct_10}次涨停(最高{max_streak}板) · {zinfo['theme']}({theme_cluster}家活跃)"
                if zinfo["has_recent"]
                else f"近{lookback_zt_days}日无封死涨停 · {zinfo['theme']}"
            )

            bullets = [
                f"【炒作主线】所属「{zinfo['sector']} / {zinfo['theme']}」，近 {lookback_zt_days} 个交易日共 {zt_ct_10} 次涨停（最近涨停日 {last_zt_date}，收盘 {last_zt_close:.2f} 元）。",
                f"【量能诊断】今日成交 {today_amt_yi:.2f} 亿元（5日均额 {avg_amt_5d_yi:.2f} 亿，10日峰值 {peak_amt_10d_yi:.2f} 亿），换手率 {hs_pct:.1f}%，{vol_pattern_cn}。",
                f"【定制买点】推荐战法「{strategy_name_cn}」：首选低吸参考价 {ideal_buy:.2f} 元（建仓带 {buy_zone_low:.2f}~{buy_zone_high:.2f} 元），深度接针位 {deep_buy:.2f} 元，右侧放量确认位 {breakout_buy:.2f} 元。",
                f"【止盈止损】次日 T+1 防守止损 {stop_loss:.2f} 元（{stop_pct:.2f}%），第一止盈 {t1_px:.2f} 元（+{t1_pct:.2f}%），第二止盈 {t2_px:.2f} 元（盈亏比 {rr_ratio:.2f}:1）。",
            ]

            warnings: list[str] = []
            if hs_pct >= 35.0:
                warnings.append(f"今日换手率高达 {hs_pct:.1f}%，高位筹码剧烈松动，严禁盘中追高，仅限回踩均线轻仓博弈。")
            if cur_px > chase_warn:
                warnings.append(f"当前价 {cur_px:.2f} 元高于安全追高上限 {chase_warn:.2f} 元，A股 T+1 追高极易次日低开被套。")
            if cur_px < last_zt_low:
                warnings.append(f"现价已跌破最近涨停起爆阳线最低价 {last_zt_low:.2f} 元，多头结构转弱，需等重新站回5日线。")
            if not warnings:
                warnings.append("A股实行 T+1 交割，当日买入无法当日止损，务必在预设支撑区间分批低吸、拒绝情绪化满仓打板。")

            candidates.append(
                AHypeCandidate(
                    symbol=sym,
                    code=zinfo["code"],
                    name=zinfo["name"],
                    board_label=zinfo["board_cn"],
                    limit_pct_rule=zinfo["limit_rule"],
                    lot_size=zinfo["lot_size"],
                    sector=zinfo["sector"],
                    macro_theme=zinfo["theme"],
                    is_custom=is_custom,
                    current_price=_round_cny(cur_px),
                    pct_chg=pct_chg,
                    intraday_vwap=_round_cny(vwap),
                    ret_5d_pct=ret_5d,
                    ret_10d_pct=ret_10d,
                    float_mkt_cap_yi=round(float_cap_yi, 1),
                    today_turnover_yi=round(today_amt_yi, 2),
                    avg_turnover_5d_yi=round(avg_amt_5d_yi, 2),
                    peak_turnover_10d_yi=round(peak_amt_10d_yi, 2),
                    turnover_rate_pct=round(hs_pct, 2),
                    vol_ratio_5_20=vol_ratio_5_20,
                    today_vol_vs_5d=today_vol_vs_5d,
                    volume_pattern_cn=vol_pattern_cn,
                    has_recent_zt=zinfo["has_recent"],
                    zt_count_10d=zt_ct_10,
                    zt_count_20d=zt_ct_20,
                    max_streak_10d=max_streak,
                    days_since_last_zt=days_since_zt,
                    last_zt_date=last_zt_date,
                    last_zt_close=_round_cny(last_zt_close),
                    last_zt_low=_round_cny(last_zt_low),
                    last_zt_mid=_round_cny(last_zt_mid),
                    pullback_from_high_pct=pullback_high_pct,
                    theme_zt_cluster_count=theme_cluster,
                    hype_summary_cn=hype_summary,
                    ema_5=_round_cny(ema5),
                    ema_10=_round_cny(ema10),
                    ema_20=_round_cny(ema20),
                    atr_14_pct=atr_pct,
                    hype_factor_score=hype_score,
                    volume_surge_score=vol_score,
                    limit_up_gene_score=lu_score,
                    entry_timing_score=timing_score,
                    score_balanced=score_balanced,
                    score_pullback=score_pullback,
                    score_breakout=score_breakout,
                    strategy_code=strategy_code,
                    strategy_name_cn=strategy_name_cn,
                    strategy_note_cn=strategy_note_cn,
                    strategy_trigger_cn=strategy_trigger_cn,
                    strategy_formula_cn=strategy_formula_cn,
                    strategy_taboo_cn=strategy_taboo_cn,
                    buy_timing_status=buy_status,
                    buy_timing_label_cn=buy_label,
                    ideal_buy_price=ideal_buy,
                    dist_to_ideal_buy_pct=dist_to_ideal_pct,
                    buy_zone_low=buy_zone_low,
                    buy_zone_high=buy_zone_high,
                    deep_buy_price=deep_buy,
                    breakout_buy_price=breakout_buy,
                    chase_warn_price=chase_warn,
                    stop_loss_price=stop_loss,
                    stop_loss_pct=stop_pct,
                    target_1_price=t1_px,
                    target_1_pct=t1_pct,
                    target_2_price=t2_px,
                    target_2_pct=t2_pct,
                    reward_risk_ratio=rr_ratio,
                    one_lot_cost_cny=lot_cost,
                    position_advice_cn=pos_advice,
                    signal_tags=tags[:5],
                    strategy_bullets=bullets,
                    risk_warnings=warnings,
                )
            )

        candidates.sort(key=lambda c: (1 if c.is_custom else 0, c.score_balanced), reverse=True)
        in_zone_ct = sum(1 for c in candidates if c.buy_timing_status == "IN_BUY_ZONE")
        hot_themes = [
            {"theme": th, "count": ct}
            for th, ct in theme_counter.most_common(6)
        ]
        sectors = sorted({c.macro_theme for c in candidates})

        return AHypeScreenResult(
            data_mode=data_mode,
            generated_at=now.strftime("%Y-%m-%d %H:%M:%S"),
            min_turnover_yi=min_turnover_yi,
            recent_zt_only=recent_zt_only,
            lookback_zt_days=lookback_zt_days,
            custom_symbols=list(custom_map.keys()),
            overview=AHypeOverview(
                trade_date=mkt_date.isoformat(),
                session_status=sess_code,
                session_status_cn=sess_cn,
                sse_index=indices["sse"],
                szse_index=indices["szse"],
                chinext_index=indices["chinext"],
                star50_index=indices["star50"],
                market_temperature=mkt_temp,
                hype_env_label=env_label,
                scanned_count=len(per_sym_zt),
                recent_zt_qualified_count=total_recent_zt_qualified,
                in_buy_zone_count=in_zone_ct,
                hot_themes=hot_themes,
                sectors=sectors,
            ),
            candidates=candidates,
            mode_catalog=MODE_CATALOG,
            strategy_catalog=list(STRATEGY_CATALOG.values()),
            filter_catalog=FILTER_CATALOG,
        )

    # ------------------------------------------------------------------
    # Offline Deterministic Fallback (Unit Tests & Air-Gapped Preview)
    # ------------------------------------------------------------------
    def _build_offline_bundle(
        self, now: datetime, custom_map: dict[str, object]
    ) -> tuple[date, str, str, dict[str, AIndexQuote], dict[str, dict], dict[str, dict], dict[str, pd.DataFrame]]:
        mkt_date = now.date()
        indices = {
            "sse": AIndexQuote(symbol="000001.SH", name="上证指数", last=3395.60, pct_chg=0.58),
            "szse": AIndexQuote(symbol="399001.SZ", name="深证成指", last=10790.25, pct_chg=0.94),
            "chinext": AIndexQuote(symbol="399006.SZ", name="创业板指", last=2268.40, pct_chg=1.42),
            "star50": AIndexQuote(symbol="000688.SH", name="科创50", last=1048.80, pct_chg=1.76),
        }
        b_dates = pd.bdate_range(end=mkt_date, periods=45)
        reg: dict[str, dict] = {}
        rt_q: dict[str, dict] = {}
        kl_map: dict[str, pd.DataFrame] = {}

        pool_items = list(CURATED_HYPE_POOL[:28])
        for sym, w_it in custom_map.items():
            if not any(p["symbol"] == sym for p in pool_items):
                pool_items.insert(
                    0,
                    {
                        "symbol": sym,
                        "code": sym.split(".")[0],
                        "name": getattr(w_it, "name", "") or f"自选股{sym[:6]}",
                        "sector": getattr(w_it, "sector", "自选重点题材"),
                        "theme": classify_macro_theme(getattr(w_it, "sector", "")),
                    },
                )

        for idx, item in enumerate(pool_items):
            sym = item["symbol"]
            code = item["code"]
            _, limit_rule, _, is_20cm = resolve_ashare_board(code, item["name"])
            rng = np.random.default_rng(202612 + idx * 97)
            base_px = 18.0 + (idx % 9) * 8.5

            closes = [base_px]
            vols = [18_000_000.0]
            zt_bar_offset = 42 - (idx % 5)  # Recent limit-up 2~6 bars ago for realistic pullback/breakout setups

            for b_i in range(1, len(b_dates)):
                prev = closes[-1]
                if b_i == zt_bar_offset and idx % 6 != 5:
                    # Inject a genuine high-volume limit-up surge bar
                    jump = 0.20 if is_20cm else 0.10
                    nxt = round(prev * (1.0 + jump), 2)
                    vol_now = 58_000_000.0 * (1.2 + (idx % 4) * 0.35)
                elif b_i == zt_bar_offset - 1 and idx % 4 == 0:
                    jump = 0.20 if is_20cm else 0.10
                    nxt = round(prev * (1.0 + jump), 2)
                    vol_now = 48_000_000.0
                elif b_i > zt_bar_offset:
                    # Healthy shrinking pullback toward 5D MA or N-wave rebound
                    drift = -0.022 if (idx % 3 != 2) else 0.018
                    nxt = round(max(prev * (1.0 + drift + float(rng.normal(0, 0.008))), 3.0), 2)
                    vol_now = 32_000_000.0 if drift < 0 else 52_000_000.0
                else:
                    nxt = round(max(prev * (1.0 + float(rng.normal(0.003, 0.018))), 3.0), 2)
                    vol_now = float(16_000_000.0 * rng.uniform(0.75, 1.35))
                closes.append(nxt)
                vols.append(vol_now)

            rows = []
            for b_i, dt_val in enumerate(b_dates):
                c_v = closes[b_i]
                p_v = closes[b_i - 1] if b_i > 0 else c_v
                o_v = round(p_v * (1.003 if c_v >= p_v else 0.996), 2)
                h_v = round(max(o_v, c_v) * (1.0 if b_i == zt_bar_offset else 1.014), 2)
                l_v = round(min(o_v, c_v) * 0.986, 2)
                v_sh = vols[b_i]
                amt_yi = (v_sh * c_v) / 1e8
                rows.append(
                    {
                        "date": dt_val.strftime("%Y-%m-%d"),
                        "open": o_v,
                        "high": h_v,
                        "low": l_v,
                        "close": c_v,
                        "volume": v_sh,
                        "turnover_yi": amt_yi,
                    }
                )
            df_k = pd.DataFrame(rows)
            kl_map[sym] = df_k
            last_r = rows[-1]
            prev_r = rows[-2]
            pct_now = round((last_r["close"] - prev_r["close"]) / max(prev_r["close"], 0.01) * 100.0, 2)
            reg[sym] = {
                "symbol": sym,
                "code": code,
                "name": item["name"],
                "sector": item["sector"],
                "theme": item["theme"],
                "em_zt_dates": {rows[zt_bar_offset]["date"]} if idx % 6 != 5 else set(),
                "max_streak": 2 if idx % 4 == 0 else (1 if idx % 6 != 5 else 0),
                "peak_amt_yi": float(df_k["turnover_yi"].max()),
                "float_cap_yi": 65.0 + idx * 9.5,
            }
            rt_q[sym] = {
                "name": item["name"],
                "last": last_r["close"],
                "prev_close": prev_r["close"],
                "open": last_r["open"],
                "high": last_r["high"],
                "low": last_r["low"],
                "pct_chg": pct_now,
                "volume_shares": last_r["volume"],
                "turnover_yi": round(last_r["turnover_yi"], 2),
                "turnover_rate_pct": round(min(28.0, last_r["turnover_yi"] / (65.0 + idx * 9.5) * 100.0 * 1.6), 2),
                "float_cap_yi": round(65.0 + idx * 9.5, 1),
                "vwap": round((last_r["open"] + last_r["high"] + last_r["low"] + 2 * last_r["close"]) / 5.0, 2),
                "quote_date": last_r["date"].replace("-", ""),
            }

        return (
            mkt_date,
            "OFFLINE_SIM",
            f"离线回放模式 ({mkt_date.isoformat()})",
            indices,
            reg,
            rt_q,
            kl_map,
        )
