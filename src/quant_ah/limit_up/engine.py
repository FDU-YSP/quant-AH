from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path
import time as time_mod

from quant_ah.limit_up.adaptive_strategy import AdaptiveLimitUpStrategyManager
from quant_ah.limit_up.models import (
    AdaptiveStrategyState,
    ContinuationTier,
    FactorScoreBreakdown,
    LimitUpDashboardResponse,
    LimitUpSectorGroup,
    LimitUpStockItem,
    StrategyRulePillar,
)
from quant_ah.limit_up.provider import AShareLimitUpProvider


STRATEGY_PILLARS: list[StrategyRulePillar] = [
    StrategyRulePillar(
        code="S_SEAL",
        title="一、封单硬度与盘口锁筹力 (Seal Hardness)",
        weight_label="权重 25%",
        core_metrics="封流比 (封板资金/流通市值) × 封成比 (封板资金/当日成交额)",
        bullish_logic=(
            "A股实行 T+1 交割，今日买入筹码全数成为明日潜在抛压。"
            "当「封流比 ≥ 2.0%」且「封成比 ≥ 45%」时，意味着排队未成交的主动买盘远超今日换手浮筹，次日集合竞价天然具备高开抢筹支撑。"
        ),
        trap_warning="封成比 < 8% 且封流比 < 0.25% 的虚封板，主力极易撤单诱多，次日竞价承接薄弱。",
    ),
    StrategyRulePillar(
        code="S_TIMING",
        title="二、封板时点与日内分时统治力 (Seal Timing & Stability)",
        weight_label="权重 20%",
        core_metrics="首次封板时间 (First Seal) + 最后封板时间 + 盘中炸板次数",
        bullish_logic=(
            "09:25~10:00 早盘黄金半小时一封到底（0炸板）代表主力做多态度最坚决，"
            "全天经受住大盘波动考验而锁死涨停，统计上次日溢价率显著高于午后跟风板。"
        ),
        trap_warning="14:15 之后尾盘偷袭上板、或盘中反复开板 ≥ 3 次勉强回封的烂板，资金多为博弈次日冲高就跑，极易一日游。",
    ),
    StrategyRulePillar(
        code="S_TURNOVER",
        title="三、量价筹码良性换手曲线 (Optimal Turnover Curve)",
        weight_label="权重 20%",
        core_metrics="日内换手率 (%) × 封板K线形态 (一字板 / T字换手板 / 实体合力板)",
        bullish_logic=(
            "最优连板接力并非换手越低越好，而是遵循「倒 U 型黄金换手律」："
            "6%~18% 充分换手实体板（或早盘分歧转一致 T 字板）让低位获利盘充分兑现、新主力完成高位成本垫高；"
            "首板/二板突发重磅利好且封流比极高的一字锁筹板同样具备强连板惯性。"
        ),
        trap_warning=(
            "两大极端陷阱：① 换手率 > 28% 的死亡天量对倒派发板；"
            "② 3连板及以上全程缩量一字加速（换手 < 2%），获利盘断层累积，一旦开板极易引发核按钮。"
        ),
    ),
    StrategyRulePillar(
        code="S_SECTOR",
        title="四、板块集群共振与身位卡位 (Sector Cluster & Dragon Role)",
        weight_label="权重 15%",
        core_metrics="所属板块涨停家数 + 板块封板成功率 + 板块内身位 (空间龙/首封先锋/容量中军)",
        bullish_logic=(
            "「孤板难成妖，板块成群出真龙」。当同一细分板块封板 ≥ 3 家且板块炸板率低时，"
            "资金形成主线共识；板块内最高连板「空间龙」与最早封板「日内先锋龙」享受最高龙头溢价。"
        ),
        trap_warning="独苗孤立涨停且同板块多股炸板回落，说明板块处于退潮分歧期，次日接力意愿低。",
    ),
    StrategyRulePillar(
        code="S_MOMENTUM",
        title="五、连板梯队身位与 20cm 弹性基因 (Streak & 20cm Elasticity)",
        weight_label="权重 10%",
        core_metrics="连板数 (1进2 / 2进3) + 近N天M板反包记忆 + 创业/科创 20% 涨停辨识度",
        bullish_logic=(
            "2连板及以上确立市场高度辨识度，N天M板（如5天4板）具备强游资记忆反包基因；"
            "科创板/创业板 20cm 涨停凝聚的资金合力更强，次日冲高弹性与赚钱效应显著占优。"
        ),
        trap_warning="脱离板块梯队断层的孤立高位板（无中位/首板小弟助攻）需谨防高位断板补跌。",
    ),
    StrategyRulePillar(
        code="S_CAP",
        title="六、流通盘容量与机构/游资合力适配 (Float Cap & Liquidity Fit)",
        weight_label="权重 10% + 四大排雷否决门控",
        core_metrics="流通市值 (亿元) + 成交额 (亿元) + ST/尾盘偷袭/爆量烂板硬性否决",
        bullish_logic=(
            "25亿~180亿流通市值配合成交额 3亿~25亿是游资与量化最易形成接力合力的黄金弹性盘；"
            "200亿以上大市值成交超20亿强封涨停则代表机构大资金建仓主升（容量中军），趋势溢价稳健。"
        ),
        trap_warning="硬性一票降级规则：ST/*ST 股、尾盘弱封偷袭板、天量反复炸板股一律压制评级，杜绝盲目追涨。",
    ),
]


def _trading_minutes_since_open(hhmmss: str) -> float:
    parts = hhmmss.split(":")
    if len(parts) < 2:
        return 60.0
    h = int(parts[0])
    m = int(parts[1])
    s = int(parts[2]) if len(parts) > 2 else 0
    total_mins = h * 60 + m + s / 60.0
    if total_mins <= 9 * 60 + 25:
        return 0.0
    if total_mins <= 11 * 60 + 30:
        return total_mins - (9 * 60 + 25)
    if total_mins < 13 * 60:
        return 125.0
    return 125.0 + (total_mins - 13 * 60)


class AShareLimitUpEngine:
    """Groups A-share sealed limit-up stocks by sector and scores next-day continuation probability."""

    AUTO_REFRESH_SECONDS = 1800  # 30 minutes default auto-refresh interval

    def __init__(
        self,
        prefer_live: bool = True,
        cache_ttl_sec: float = 45.0,
        strategy_manager: AdaptiveLimitUpStrategyManager | None = None,
        storage_dir: Path | None = None,
    ) -> None:
        self.prefer_live = prefer_live
        self.provider = AShareLimitUpProvider(prefer_live=prefer_live)
        self.cache_ttl_sec = cache_ttl_sec
        self.strategy_manager = strategy_manager or AdaptiveLimitUpStrategyManager(storage_dir=storage_dir)
        self._cached_resp: LimitUpDashboardResponse | None = None
        self._cached_ts: float = 0.0
        self._cached_strategy_version: str = ""

    def invalidate_cache(self) -> None:
        self._cached_resp = None
        self._cached_ts = 0.0

    def analyze(
        self,
        as_of: datetime | None = None,
        force_refresh: bool = False,
    ) -> LimitUpDashboardResponse:
        now_mono = time_mod.monotonic()
        strat_state = self.strategy_manager.get_state()
        if (
            not force_refresh
            and self._cached_resp is not None
            and self._cached_strategy_version == strat_state.version
            and (now_mono - self._cached_ts) < self.cache_ttl_sec
        ):
            return self._cached_resp

        now = as_of or datetime.now()
        bundle = self.provider.fetch_sealed_limit_up_bundle(as_of=now)
        raw_items: list[dict] = bundle["sealed_items"]
        broken_by_sector: dict[str, int] = bundle.get("broken_by_sector") or {}
        total_broken = int(bundle.get("total_broken_count") or 0)

        # Pre-compute sector-level aggregates for sector synergy & dragon-role detection
        by_sector_raw: dict[str, list[dict]] = defaultdict(list)
        for r in raw_items:
            by_sector_raw[r["sector"]].append(r)

        sector_max_streak: dict[str, int] = {}
        sector_earliest_code: dict[str, str] = {}
        sector_largest_cap_code: dict[str, str] = {}
        for sec, rows in by_sector_raw.items():
            sector_max_streak[sec] = max(x["streak_count"] for x in rows)
            earliest = min(rows, key=lambda x: (x["first_seal_time"], -x["seal_funds_cny_mn"]))
            sector_earliest_code[sec] = earliest["code"]
            largest = max(rows, key=lambda x: x["turnover_cny_mn"])
            sector_largest_cap_code[sec] = largest["code"]

        scored_stocks: list[LimitUpStockItem] = []
        for r in raw_items:
            sec = r["sector"]
            sec_cnt = len(by_sector_raw[sec])
            sec_broken = broken_by_sector.get(sec, 0)
            item = self._score_single_stock(
                r=r,
                sector_sealed_count=sec_cnt,
                sector_broken_count=sec_broken,
                is_sector_max_streak=(r["streak_count"] == sector_max_streak[sec] and r["streak_count"] >= 2),
                is_sector_earliest=(r["code"] == sector_earliest_code[sec]),
                is_sector_cap_anchor=(
                    r["code"] == sector_largest_cap_code[sec]
                    and r["float_mkt_cap_bn"] >= 150.0
                    and r["turnover_cny_mn"] >= 1200.0
                ),
                strat_state=strat_state,
            )
            scored_stocks.append(item)

        # Group into sector cards
        sector_groups_map: dict[str, list[LimitUpStockItem]] = defaultdict(list)
        for st in scored_stocks:
            sector_groups_map[st.sector].append(st)

        sector_groups: list[LimitUpSectorGroup] = []
        for sec, st_list in sector_groups_map.items():
            st_sorted = sorted(
                st_list,
                key=lambda x: (-x.continuation_score, -x.streak_count, x.first_seal_time),
            )
            sec_broken = broken_by_sector.get(sec, 0)
            sec_total_attempts = len(st_sorted) + sec_broken
            sec_seal_rate = (len(st_sorted) / sec_total_attempts * 100.0) if sec_total_attempts > 0 else 100.0
            avg_score = sum(x.continuation_score for x in st_sorted) / len(st_sorted)
            high_cnt = sum(1 for x in st_sorted if x.tier == ContinuationTier.HIGH_PROB_SURGE)
            good_cnt = sum(1 for x in st_sorted if x.tier == ContinuationTier.GOOD_PREMIUM)
            max_strk = max(x.streak_count for x in st_sorted)
            tot_seal = round(sum(x.seal_funds_cny_mn for x in st_sorted), 2)
            tot_turn = round(sum(x.turnover_cny_mn for x in st_sorted), 2)
            heat = min(
                100.0,
                round(avg_score * 0.55 + min(30.0, len(st_sorted) * 7.5) + min(15.0, max_strk * 3.5), 1),
            )
            leader = st_sorted[0]
            sector_groups.append(
                LimitUpSectorGroup(
                    sector=sec,
                    macro_theme=leader.macro_theme,
                    sealed_count=len(st_sorted),
                    broken_count=sec_broken,
                    sector_seal_rate_pct=round(sec_seal_rate, 1),
                    max_streak=max_strk,
                    high_prob_count=high_cnt,
                    good_premium_count=good_cnt,
                    total_seal_funds_mn=tot_seal,
                    total_turnover_mn=tot_turn,
                    avg_continuation_score=round(avg_score, 1),
                    sector_heat_score=heat,
                    leader_symbol=leader.symbol,
                    leader_name=leader.name,
                    leader_streak_label=leader.zt_stats_label,
                    stocks=st_sorted,
                )
            )

        # Sort sectors: primary by sealed_count desc, secondary by sector_heat_score desc
        sector_groups.sort(
            key=lambda g: (-g.sealed_count, -g.high_prob_count, -g.sector_heat_score)
        )

        # Rank top candidates across the entire A-share market
        all_ranked = sorted(
            scored_stocks,
            key=lambda x: (-x.continuation_score, -x.streak_count, -x.seal_to_turnover_pct),
        )
        top_candidates = [
            x
            for x in all_ranked
            if x.tier in (ContinuationTier.HIGH_PROB_SURGE, ContinuationTier.GOOD_PREMIUM)
        ]
        if len(top_candidates) < min(6, len(all_ranked)):
            top_candidates = all_ranked[: min(10, len(all_ranked))]

        total_sealed = len(scored_stocks)
        denom = total_sealed + total_broken
        mkt_seal_rate = round((total_sealed / denom * 100.0), 1) if denom > 0 else 0.0
        max_streak = max((x.streak_count for x in scored_stocks), default=0)
        max_streak_names = [
            f"{x.name}({x.streak_count}板)"
            for x in all_ranked
            if x.streak_count == max_streak and max_streak > 0
        ][:4]
        first_board_cnt = sum(1 for x in scored_stocks if x.streak_count == 1)
        multi_board_cnt = sum(1 for x in scored_stocks if x.streak_count >= 2)
        cm20_cnt = sum(1 for x in scored_stocks if x.limit_pct_rule >= 20)
        high_prob_cnt = sum(1 for x in scored_stocks if x.tier == ContinuationTier.HIGH_PROB_SURGE)
        good_prob_cnt = sum(1 for x in scored_stocks if x.tier == ContinuationTier.GOOD_PREMIUM)

        emotion_score = min(
            100.0,
            max(
                15.0,
                round(
                    mkt_seal_rate * 0.45
                    + min(30.0, total_sealed * 0.42)
                    + min(25.0, max_streak * 4.5),
                    1,
                ),
            ),
        )
        if emotion_score >= 72:
            emotion_label = f"🔥 短线主升亢奋期 ({emotion_score:.0f}℃)"
        elif emotion_score >= 55:
            emotion_label = f"🌤️ 结构性轮动活跃 ({emotion_score:.0f}℃)"
        elif emotion_score >= 40:
            emotion_label = f"⚖️ 分化博弈震荡期 ({emotion_score:.0f}℃)"
        else:
            emotion_label = f"❄️ 退潮高炸板防守期 ({emotion_score:.0f}℃)"

        top_sec_str = "、".join(
            f"{g.sector}({g.sealed_count}家)" for g in sector_groups[:4]
        ) or "暂无明显集群"
        top_pick_str = "、".join(
            f"{c.name}[{c.continuation_score:.1f}分·{c.zt_stats_label}]"
            for c in top_candidates[:4]
        ) or "暂无"

        exec_summary = (
            f"当前全市场共 {total_sealed} 只 A 股封死涨停（炸板 {total_broken} 只，封板率 {mkt_seal_rate:.1f}%），"
            f"分布于 {len(sector_groups)} 个细分板块；梯队最高空间 {max_streak} 连板"
            f"{'（' + '、'.join(max_streak_names) + '）' if max_streak_names else ''}。"
            f"涨停最集中主线：{top_sec_str}。"
            f"经自适应打分策略（{strat_state.version}）筛选，共识别出 {high_prob_cnt} 只「🔥极大概率继续上涨」核心标的与 {good_prob_cnt} 只「🔴看好高开溢价」标的，前排重点关注：{top_pick_str}。"
        )

        dynamic_pillars = self.strategy_manager.build_dynamic_pillars()
        resp = LimitUpDashboardResponse(
            generated_at=now.strftime("%Y-%m-%d %H:%M:%S"),
            trade_date=bundle["trade_date"],
            is_intraday_live=bundle["is_intraday_live"],
            market_session_label=bundle["market_session_label"],
            auto_refresh_seconds=self.AUTO_REFRESH_SECONDS,
            data_source=bundle["data_source"],
            total_sealed_count=total_sealed,
            total_broken_count=total_broken,
            market_seal_rate_pct=mkt_seal_rate,
            max_streak_count=max_streak,
            max_streak_stocks=max_streak_names,
            first_board_count=first_board_cnt,
            multi_board_count=multi_board_cnt,
            board_20cm_count=cm20_cnt,
            high_prob_count=high_prob_cnt,
            good_premium_count=good_prob_cnt,
            market_emotion_score=emotion_score,
            market_emotion_label=emotion_label,
            executive_summary=exec_summary,
            top_candidates=top_candidates[:20],
            sectors=sector_groups,
            strategy_pillars=dynamic_pillars if len(dynamic_pillars) == 6 else STRATEGY_PILLARS,
            adaptive_strategy=strat_state,
        )
        self._cached_resp = resp
        self._cached_ts = now_mono
        self._cached_strategy_version = strat_state.version
        return resp

    def _score_single_stock(
        self,
        r: dict,
        sector_sealed_count: int,
        sector_broken_count: int,
        is_sector_max_streak: bool,
        is_sector_earliest: bool,
        is_sector_cap_anchor: bool,
        strat_state: AdaptiveStrategyState | None = None,
    ) -> LimitUpStockItem:
        price = float(r["price"])
        prev_c = max(float(r["prev_close"]), 0.01)
        open_px = float(r["open_price"])
        low_px = float(r["low_price"])
        open_pct = round((open_px - prev_c) / prev_c * 100.0, 2)
        amplitude_pct = round((price - low_px) / prev_c * 100.0, 2)

        float_cap_mn = max(float(r["float_mkt_cap_bn"]) * 100.0, 1.0)
        turnover_mn = max(float(r["turnover_cny_mn"]), 0.5)
        seal_mn = max(float(r["seal_funds_cny_mn"]), 0.0)

        seal_to_float_pct = round((seal_mn / float_cap_mn) * 100.0, 2)
        seal_to_turnover_pct = round((seal_mn / turnover_mn) * 100.0, 1)

        hs = float(r["turnover_rate_pct"])
        fbt = str(r["first_seal_time"])
        lbt = str(r["last_seal_time"])
        zbc = int(r["broken_count"])
        streak = int(r["streak_count"])
        zt_days = int(r["zt_days_window"])
        zt_ct = int(r["zt_count_in_window"])
        limit_rule = int(r["limit_pct_rule"])
        is_st = bool(r["is_st"])

        # Format zt_stats_label
        if streak >= 2 and zt_days > streak and zt_ct > streak:
            zt_label = f"{streak}连板 ({zt_days}天{zt_ct}板)"
        elif streak >= 2:
            zt_label = f"{streak}连板"
        elif zt_ct >= 2 and zt_days >= 2:
            zt_label = f"首板反包 ({zt_days}天{zt_ct}板)"
        else:
            zt_label = "首板涨停"

        # Classify board shape
        mins_open = _trading_minutes_since_open(fbt)
        last_mins_open = _trading_minutes_since_open(lbt)
        if abs(open_px - price) <= 0.01 and abs(low_px - price) <= 0.01:
            board_shape = "一字锁筹板"
        elif abs(open_px - price) <= 0.01 and low_px < price - 0.01:
            board_shape = "T字回封板"
        elif mins_open <= 15 and zbc == 0:
            board_shape = "早盘秒板"
        elif mins_open >= 170:
            board_shape = "尾盘偷袭板"
        elif zbc >= 1:
            board_shape = "分歧回封板"
        else:
            board_shape = "良性换手板"

        # Sector role
        if is_sector_max_streak and sector_sealed_count >= 2:
            sector_role = "👑 板块空间龙"
        elif is_sector_cap_anchor:
            sector_role = "🏛️ 容量中军龙"
        elif is_sector_earliest and sector_sealed_count >= 2:
            sector_role = "⚡ 板块首封先锋"
        elif sector_sealed_count >= 3:
            sector_role = "🔗 主线梯队助攻"
        else:
            sector_role = "🎯 独立个股突破"

        st_cfg = strat_state or self.strategy_manager.get_state()
        weights = st_cfg.effective_weights
        opt_hs_low = float(st_cfg.optimal_turnover_low_pct)
        opt_hs_high = float(st_cfg.optimal_turnover_high_pct)
        zbc_penalty = float(st_cfg.broken_board_penalty_pts)
        cm20_bonus = float(st_cfg.cm20_bonus_pts)
        role_mult = float(st_cfg.dragon_role_bonus_mult)
        late_cap = float(st_cfg.late_sneak_cap_score)
        rotten_cap = float(st_cfg.rotten_board_cap_score)
        hp_thresh = float(st_cfg.high_prob_threshold)
        gp_thresh = float(st_cfg.good_premium_threshold)
        nw_thresh = float(st_cfg.neutral_watch_threshold)

        rationale: list[str] = []
        risk_flags: list[str] = []

        # --- Pillar 1: Seal Strength (25%) ---
        if seal_to_float_pct >= 3.5:
            s_float_score = 96.0
        elif seal_to_float_pct >= 1.8:
            s_float_score = 80.0 + (seal_to_float_pct - 1.8) / 1.7 * 15.0
        elif seal_to_float_pct >= 0.8:
            s_float_score = 62.0 + (seal_to_float_pct - 0.8) / 1.0 * 18.0
        elif seal_to_float_pct >= 0.30:
            s_float_score = 44.0 + (seal_to_float_pct - 0.30) / 0.50 * 18.0
        else:
            s_float_score = max(18.0, seal_to_float_pct / 0.30 * 44.0)

        if seal_to_turnover_pct >= 90.0:
            s_turn_ratio_score = 96.0
        elif seal_to_turnover_pct >= 40.0:
            s_turn_ratio_score = 78.0 + (seal_to_turnover_pct - 40.0) / 50.0 * 17.0
        elif seal_to_turnover_pct >= 18.0:
            s_turn_ratio_score = 58.0 + (seal_to_turnover_pct - 18.0) / 22.0 * 20.0
        elif seal_to_turnover_pct >= 7.0:
            s_turn_ratio_score = 40.0 + (seal_to_turnover_pct - 7.0) / 11.0 * 18.0
        else:
            s_turn_ratio_score = max(18.0, seal_to_turnover_pct / 7.0 * 40.0)

        s_seal = round(0.52 * s_float_score + 0.48 * s_turn_ratio_score, 1)
        if seal_mn >= 120.0 or seal_to_turnover_pct >= 45.0:
            rationale.append(
                f"封单硬核：买一封单 {seal_mn:.0f} 百万（封成比 {seal_to_turnover_pct:.0f}% / 封流比 {seal_to_float_pct:.2f}%），未成交排队买盘充沛"
            )
        elif seal_to_turnover_pct < 12.0:
            risk_flags.append(f"封成比偏低 ({seal_to_turnover_pct:.1f}%)，排队护盘垫较薄")

        # --- Pillar 2: Seal Timing & Stability (20%) ---
        if mins_open <= 5:
            s_time = 95.0
        elif mins_open <= 20:
            s_time = 88.0
        elif mins_open <= 40:
            s_time = 79.0
        elif mins_open <= 75:
            s_time = 67.0
        elif mins_open <= 125:
            s_time = 57.0
        elif mins_open <= 170:
            s_time = 47.0
        else:
            s_time = 32.0

        if zbc == 0:
            s_time = min(99.0, s_time + 3.0)
        elif zbc == 1 and last_mins_open <= 80:
            s_time = max(38.0, s_time - max(6.0, zbc_penalty * 0.69))
        else:
            s_time = max(18.0, s_time - zbc * zbc_penalty - (8.0 if last_mins_open >= 160 else 0.0))

        s_time = round(s_time, 1)
        if mins_open <= 35 and zbc == 0:
            rationale.append(f"早盘铁板：{fbt[:5]} 快速封死且全天 0 炸板，主动进攻共识极强")
        elif mins_open >= 170:
            risk_flags.append(f"尾盘 {fbt[:5]} 上板，属于偷袭博弈性质，次日谨防低开兑现")
        if zbc >= 1:
            risk_flags.append(f"盘中曾炸板 {zbc} 次，存在一定抛压分歧")

        # --- Pillar 3: Optimal Turnover Curve (Adaptive) ---
        if board_shape == "一字锁筹板":
            if streak <= 2 and seal_to_float_pct >= 2.2:
                s_turnover = 88.0
                rationale.append(f"强一字惜售：{zt_label}仅换手 {hs:.2f}% 即锁死大额封单，场外资金抢筹")
            elif streak >= 3 and hs < 2.5:
                s_turnover = 48.0
                risk_flags.append(f"{streak}连板缩量一字加速（换手仅 {hs:.2f}%），累积获利盘断层，防开板核按钮")
            else:
                s_turnover = 66.0
        else:
            if opt_hs_low <= hs <= opt_hs_high:
                s_turnover = 91.0
                rationale.append(
                    f"黄金换手：日内换手率 {hs:.1f}% 处于自适应甜点带({opt_hs_low:.1f}%~{opt_hs_high:.1f}%)，获利筹码充分沉淀"
                )
            elif 3.5 <= hs < opt_hs_low:
                s_turnover = 77.0
            elif opt_hs_high < hs <= 23.0:
                s_turnover = 68.0
            elif hs < 3.5:
                s_turnover = 60.0
            elif 23.0 < hs <= 30.0:
                s_turnover = 46.0
                risk_flags.append(f"换手率偏高 ({hs:.1f}%)，日内筹码松动明显")
            else:
                s_turnover = 28.0
                risk_flags.append(f"死亡天量换手 ({hs:.1f}%)，主力借涨停对倒派发嫌疑大")

        # --- Pillar 4: Sector Cluster & Dragon Role (Adaptive) ---
        sec_tot = sector_sealed_count + sector_broken_count
        sec_rate = sector_sealed_count / sec_tot if sec_tot > 0 else 1.0
        base_sec = min(84.0, 40.0 + sector_sealed_count * 10.5) * (0.72 + 0.28 * sec_rate)
        role_bonus = 0.0
        if "空间龙" in sector_role:
            role_bonus = 15.0 * role_mult
        elif "容量中军" in sector_role:
            role_bonus = 13.0 * role_mult
        elif "首封先锋" in sector_role:
            role_bonus = 10.0 * role_mult
        elif "梯队助攻" in sector_role:
            role_bonus = 5.0 * role_mult
        s_sector = round(min(98.0, max(25.0, base_sec + role_bonus)), 1)

        if sector_sealed_count >= 2:
            rationale.append(
                f"板块共振：「{r['sector']}」板块共 {sector_sealed_count} 股封板，身位属{sector_role.split(' ')[1]}"
            )
        elif sector_sealed_count == 1 and sector_broken_count >= 1:
            risk_flags.append(f"板块独苗封板且同板块炸板 {sector_broken_count} 家，缺乏梯队保护")

        # --- Pillar 5: Streak & 20cm Elasticity (Adaptive) ---
        if streak == 2:
            s_mom = 87.0  # 1进2 成功确认龙头，2进3 性价比高
        elif streak == 3:
            s_mom = 90.0  # 3板成妖分水岭
        elif 4 <= streak <= 5:
            s_mom = 82.0
        elif streak >= 6:
            s_mom = 74.0
        else:
            s_mom = 64.0 if zt_ct == 1 else 84.0  # 普通首板基准64，N天M板反包84

        if limit_rule == 20:
            s_mom = min(98.0, s_mom + cm20_bonus)
            rationale.append(f"20cm 强弹性：{r['board_type']}封死 20% 涨停，资金进攻辨识度高")
        elif limit_rule == 30:
            s_mom = min(96.0, s_mom + max(6.0, cm20_bonus * 0.8))

        if zt_ct >= 2 and streak == 1:
            rationale.append(f"多板基因：近 {zt_days} 天 {zt_ct} 板强势反包形态，游资记忆度高")

        # --- Pillar 6: Float Cap & Liquidity Fit (Adaptive) ---
        fcap = float(r["float_mkt_cap_bn"])
        turn_bn = turnover_mn / 100.0
        if 25.0 <= fcap <= 180.0 and turn_bn >= 2.0:
            s_cap = 88.0
        elif fcap > 180.0 and turn_bn >= 15.0:
            s_cap = 87.0
            rationale.append(f"机构容量票：流通盘 {fcap:.0f} 亿、成交 {turn_bn:.1f} 亿巨量封死，机构趋势合力")
        elif 18.0 <= fcap <= 220.0:
            s_cap = 72.0
        else:
            s_cap = 52.0
            if fcap < 18.0:
                risk_flags.append(f"微盘流通市值 ({fcap:.1f}亿)，次日竞价易剧烈波动")

        raw_composite = (
            float(weights.get("seal_strength", 0.25)) * s_seal
            + float(weights.get("seal_timing", 0.20)) * s_time
            + float(weights.get("chip_turnover", 0.20)) * s_turnover
            + float(weights.get("sector_synergy", 0.15)) * s_sector
            + float(weights.get("streak_momentum", 0.10)) * s_mom
            + float(weights.get("cap_elasticity", 0.10)) * s_cap
        )

        # --- Hard Veto / Risk Ceiling Rules (Adaptive S_REGIME_VETO) ---
        if is_st:
            raw_composite = min(raw_composite, 44.0)
            risk_flags.insert(0, "ST 风险警示标的：流动性与制度受限，策略强制降级规避")
        if mins_open >= 170 and seal_to_turnover_pct < 20.0:
            raw_composite = min(raw_composite, late_cap)
        if zbc >= 2 and seal_to_turnover_pct < 15.0:
            raw_composite = min(raw_composite, 55.0)
        if zbc >= 3 and hs > 24.0 and seal_to_float_pct < 0.6:
            raw_composite = min(raw_composite, rotten_cap)
        if streak >= 3 and board_shape == "一字锁筹板" and hs < 2.2 and seal_to_turnover_pct < 50.0:
            raw_composite = min(raw_composite, 63.0)

        comp = round(min(98.5, max(18.0, raw_composite)), 1)
        prob_pct = round(min(91.0, max(20.0, 12.0 + comp * 0.82)), 1)

        if comp >= hp_thresh:
            tier = ContinuationTier.HIGH_PROB_SURGE
            tier_cn = "🔥 极高概率续涨/晋级"
            exp_open = (
                "预计次日高开 +5.0% ~ +12.0%（具冲击连板潜力）"
                if limit_rule >= 20
                else "预计次日高开 +3.5% ~ +7.5%（强连板晋级候选）"
            )
            plan = (
                "次日集合竞价观察高开幅度与量比：若高开 +2.5%~+6.5% 且开盘前10分钟换手承接不破分时均价线，"
                "继续冲高/晋级连板胜率极高；若超预期顶一字则持筹锁仓，若意外大幅低开 <-2% 则放弃接力。"
            )
        elif comp >= gp_thresh:
            tier = ContinuationTier.GOOD_PREMIUM
            tier_cn = "🔴 看好次日高开溢价"
            exp_open = (
                "预计次日高开 +2.5% ~ +7.0%"
                if limit_rule >= 20
                else "预计次日高开 +1.8% ~ +4.8%"
            )
            plan = (
                "具备稳健次日早盘溢价预期：持仓者可依托分时均价线格局博弈冲高止盈；"
                "场外关注同板块前排龙头竞价表态，仅在换手承接有力时轻仓分歧低吸，不追缩量秒板。"
            )
        elif comp >= nw_thresh:
            tier = ContinuationTier.NEUTRAL_WATCH
            tier_cn = "🟡 分化博弈·冲高兑现"
            exp_open = "预计次日平开至小幅高开 (-1.0% ~ +2.8%)"
            plan = (
                "封板强度或身位处于中后排，次日极易随板块分化：持仓者建议趁早盘脉冲冲高分批兑现利润，"
                "场外资金原则上只看不追，谨防冲高回落套人。"
            )
        else:
            tier = ContinuationTier.TRAP_CAUTION
            tier_cn = "⚠️ 谨防低开/一日游"
            exp_open = "次日低开或闷杀风险偏高 (-4.5% ~ +1.0%)"
            plan = (
                "触发尾盘偷袭、天量烂板、孤板虚封或 ST 排雷风控：次日接力性价比极低，"
                "严禁盘中追涨打板，持仓者宜在竞价或早盘第一时间优先控险离场。"
            )

        if not rationale:
            rationale.append(f"封板价格 {price:.2f} 元，换手率 {hs:.1f}%，处于「{r['sector']}」板块观察序列")

        return LimitUpStockItem(
            symbol=r["symbol"],
            code=r["code"],
            name=r["name"],
            board_type=r["board_type"],
            limit_pct_rule=limit_rule,
            is_st=is_st,
            sector=r["sector"],
            macro_theme=r["macro_theme"],
            price=price,
            prev_close=prev_c,
            open_price=open_px,
            low_price=low_px,
            pct_chg=float(r["pct_chg"]),
            open_pct=open_pct,
            intraday_amplitude_pct=amplitude_pct,
            turnover_rate_pct=hs,
            turnover_cny_mn=float(r["turnover_cny_mn"]),
            float_mkt_cap_bn=float(r["float_mkt_cap_bn"]),
            total_mkt_cap_bn=float(r["total_mkt_cap_bn"]),
            seal_funds_cny_mn=seal_mn,
            bid1_lots=int(r["bid1_lots"]),
            seal_to_float_pct=seal_to_float_pct,
            seal_to_turnover_pct=seal_to_turnover_pct,
            first_seal_time=fbt,
            last_seal_time=lbt,
            broken_count=zbc,
            streak_count=streak,
            zt_days_window=zt_days,
            zt_count_in_window=zt_ct,
            zt_stats_label=zt_label,
            board_shape=board_shape,
            sector_role=sector_role,
            sector_sealed_count=sector_sealed_count,
            continuation_score=comp,
            next_day_up_prob_pct=prob_pct,
            factor_scores=FactorScoreBreakdown(
                seal_strength=s_seal,
                seal_timing=s_time,
                chip_turnover=round(s_turnover, 1),
                sector_synergy=s_sector,
                streak_momentum=round(s_mom, 1),
                cap_elasticity=round(s_cap, 1),
            ),
            tier=tier,
            tier_cn=tier_cn,
            expected_next_open_range=exp_open,
            next_day_plan=plan,
            rationale=rationale[:4],
            risk_flags=risk_flags[:3],
        )
