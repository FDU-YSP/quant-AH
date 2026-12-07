from __future__ import annotations

from dataclasses import dataclass
import numpy as np
import pandas as pd

from quant_ah.analytics.cross_market.ah_spread import AHCrossMarketEngine, AHPremiumMetrics
from quant_ah.analytics.ml_models.torch_scorer import TorchTemporalScorer
from quant_ah.analytics.nlp_news.funnel import NewsEventFunnel
from quant_ah.analytics.technical.indicators import TechnicalFactorEngine, TechnicalSnapshot
from quant_ah.core.config import AppSettings
from quant_ah.core.market_rules import MarketRuleEngine
from quant_ah.core.models import (
    ActionableRecommendation,
    AssetType,
    BoardType,
    MarketType,
    NewsEvent,
    SectorOverviewItem,
    SecurityInfo,
)
from quant_ah.data.universe import SecurityMaster


@dataclass
class FullMarketScanResult:
    sectors: list[SectorOverviewItem]
    focus_sectors: list[SectorOverviewItem]
    avoid_sectors: list[SectorOverviewItem]
    stock_recommendations: list[ActionableRecommendation]
    etf_recommendations: list[ActionableRecommendation]
    market_summary_text: str


class FullMarketSectorAndETFScanner:
    """Scans all 12 A+H sectors, 66 A+H stocks, and 18 A-share ETFs to generate sector rotation,
    focus stocks, strong buy/sell targets, and exact tick-rounded buy/sell prices.
    """

    def __init__(
        self,
        settings: AppSettings,
        universe: SecurityMaster,
        rules: MarketRuleEngine,
    ) -> None:
        self.settings = settings
        self.universe = universe
        self.rules = rules
        self.tech_engine = TechnicalFactorEngine()
        self.ah_engine = AHCrossMarketEngine()
        self.news_funnel = NewsEventFunnel(settings)
        self.torch_scorer = TorchTemporalScorer()

    def analyze_full_market(
        self,
        bars_df: pd.DataFrame,
        raw_news: list[NewsEvent],
        hkd_cny_rate: float,
        rt_quotes: dict[str, dict] | None = None,
        regime_mult: float = 1.0,
    ) -> FullMarketScanResult:
        rt_quotes = rt_quotes or {}
        analyzed_news = self.news_funnel.analyze_events(raw_news)

        # 1. Precompute technical snapshots for all stocks & ETFs
        tech_map: dict[str, TechnicalSnapshot] = {}
        for sec in self.universe.all():
            if sec.is_st or sec.symbol == "08999.HK":
                continue
            sub = bars_df[bars_df["symbol"] == sec.symbol] if not bars_df.empty else pd.DataFrame()
            if sub.empty:
                continue
            tb = self.torch_scorer.score_bonus(sub)
            snap = self.tech_engine.evaluate(sub, torch_bonus=tb)
            if snap is not None:
                tech_map[sec.symbol] = snap

        # 2. Precompute AH pair metrics
        ah_map: dict[str, AHPremiumMetrics] = {}
        for a_sec, h_sec in self.universe.ah_pairs():
            if bars_df.empty:
                continue
            m = self.ah_engine.compute_pair_metrics(
                a_sec,
                h_sec,
                bars_df[bars_df["symbol"] == a_sec.symbol],
                bars_df[bars_df["symbol"] == h_sec.symbol],
                hkd_cny_rate,
            )
            if m is not None:
                ah_map[a_sec.symbol] = m
                ah_map[h_sec.symbol] = m

        # 3. Scan all 12 A+H Sectors
        sector_etfs_lookup = self.universe.sector_etfs_map()
        sectors_out: list[SectorOverviewItem] = []

        for sector_name, sec_list in self.universe.sectors_map().items():
            pct_list: list[float] = []
            ret5_list: list[float] = []
            tech_scores: list[float] = []
            flow_scores: list[float] = []
            above_ema20_cnt = 0
            up_cnt = 0
            dn_cnt = 0
            flat_cnt = 0
            total_turn_yi_cny = 0.0
            member_perfs: list[tuple[SecurityInfo, float]] = []

            for s in sec_list:
                snap = tech_map.get(s.symbol)
                q = rt_quotes.get(s.symbol)
                if q:
                    pct = float(q.get("pct_chg", 0.0))
                    turn_raw = float(q.get("turnover", 0.0))
                elif snap:
                    pct = ((snap.latest_price - snap.prev_close) / max(snap.prev_close, 0.01)) * 100.0
                    turn_raw = snap.avg_turnover_20d
                else:
                    continue

                turn_cny = turn_raw * (hkd_cny_rate if s.market == MarketType.H_SHARE else 1.0)
                total_turn_yi_cny += turn_cny / 1e8

                pct_list.append(pct)
                member_perfs.append((s, pct))
                if pct > 0.05:
                    up_cnt += 1
                elif pct < -0.05:
                    dn_cnt += 1
                else:
                    flat_cnt += 1

                if snap:
                    ret5_list.append(snap.ret_5d_pct)
                    tech_scores.append(snap.tech_score)
                    flow_scores.append(snap.flow_score)
                    if snap.latest_price >= snap.ema_20:
                        above_ema20_cnt += 1

            if not member_perfs:
                continue

            n_valid = len(member_perfs)
            avg_pct = float(np.mean(pct_list))
            avg_ret5 = float(np.mean(ret5_list)) if ret5_list else 0.0
            avg_tech = float(np.mean(tech_scores)) if tech_scores else 50.0
            avg_flow = float(np.mean(flow_scores)) if flow_scores else 50.0
            ema20_ratio = (above_ema20_cnt / max(len(tech_scores), 1)) * 100.0
            breadth_score = (up_cnt / n_valid) * 100.0
            intraday_mom_score = float(np.clip(50.0 + avg_pct * 9.5 + avg_ret5 * 2.2, 10.0, 98.0))

            heat = float(
                np.clip(
                    0.32 * avg_tech
                    + 0.23 * avg_flow
                    + 0.25 * intraday_mom_score
                    + 0.12 * breadth_score
                    + 0.08 * ema20_ratio,
                    5.0,
                    98.0,
                )
            )

            member_perfs.sort(key=lambda x: x[1], reverse=True)
            leader_sec, leader_pct = member_perfs[0]
            laggard_sec, laggard_pct = member_perfs[-1]

            linked_etf_strs: list[str] = []
            for etf_sec in sector_etfs_lookup.get(sector_name, []):
                eq = rt_quotes.get(etf_sec.symbol)
                esnap = tech_map.get(etf_sec.symbol)
                epct = (
                    float(eq["pct_chg"])
                    if eq
                    else (
                        ((esnap.latest_price - esnap.prev_close) / max(esnap.prev_close, 0.001)) * 100.0
                        if esnap
                        else 0.0
                    )
                )
                linked_etf_strs.append(f"{etf_sec.symbol} {etf_sec.name} ({epct:+.2f}%)")

            sectors_out.append(
                SectorOverviewItem(
                    sector=sector_name,
                    stock_count=n_valid,
                    up_count=up_cnt,
                    down_count=dn_cnt,
                    flat_count=flat_cnt,
                    avg_pct_chg=round(avg_pct, 2),
                    ret_5d_pct=round(avg_ret5, 2),
                    above_ema20_ratio_pct=round(ema20_ratio, 1),
                    total_turnover_yi=round(total_turn_yi_cny, 2),
                    sector_heat_score=round(heat, 1),
                    stance="NEUTRAL_HOLD",
                    stance_cn="⚖️ 均衡标配",
                    leader_symbol=leader_sec.symbol,
                    leader_name=leader_sec.name,
                    leader_pct_chg=round(leader_pct, 2),
                    laggard_symbol=laggard_sec.symbol,
                    laggard_name=laggard_sec.name,
                    laggard_pct_chg=round(laggard_pct, 2),
                    linked_etfs=linked_etf_strs,
                )
            )

        # Rank sectors & assign clear stances + rich quantitative summaries
        sectors_out.sort(key=lambda s: s.sector_heat_score, reverse=True)
        updated_sectors: list[SectorOverviewItem] = []
        for idx, s in enumerate(sectors_out):
            if s.sector_heat_score >= 63.0 or (idx < 3 and s.sector_heat_score >= 52.0):
                stance, stance_cn = "FOCUS_OVERWEIGHT", "🔥 重点主线关注"
                action_hint = "资金与趋势形成合力，建议作为当前核心主线优先择强布局"
            elif s.sector_heat_score >= 53.0 or (idx < 5 and s.sector_heat_score >= 49.0):
                stance, stance_cn = "ROTATION_WATCH", "👀 轮动跟踪关注"
                action_hint = "板块结构健康，适合趁盘中分歧回调低吸龙头或对应ETF"
            elif s.sector_heat_score < 42.5 or (idx >= len(sectors_out) - 2 and s.avg_pct_chg < -0.35):
                stance, stance_cn = "AVOID_UNDERWEIGHT", "⚠️ 弱势规避减配"
                action_hint = "短期均线受压且资金流出，建议控制仓位、反弹减仓观望"
            else:
                stance, stance_cn = "NEUTRAL_HOLD", "⚖️ 均衡标配观望"
                action_hint = "板块内部呈结构性分化，宜精选个股或高抛低吸"

            etf_hint = f"；可联动关注 {s.linked_etfs[0].split(' (')[0]}" if s.linked_etfs else ""
            summary = (
                f"成分股 {s.up_count}涨/{s.down_count}跌，日内均值 {s.avg_pct_chg:+.2f}%（5日 {s.ret_5d_pct:+.1f}%），"
                f"总成交 {s.total_turnover_yi:.1f}亿，{s.above_ema20_ratio_pct:.0f}% 站上20日线；"
                f"领涨龙头 {s.leader_name}({s.leader_pct_chg:+.2f}%)。{action_hint}{etf_hint}。"
            )
            updated_sectors.append(
                s.model_copy(update={"stance": stance, "stance_cn": stance_cn, "summary": summary})
            )

        sector_heat_lookup = {s.sector: s.sector_heat_score for s in updated_sectors}
        focus_sectors = [s for s in updated_sectors if s.stance in ("FOCUS_OVERWEIGHT", "ROTATION_WATCH")][:5]
        avoid_sectors = [s for s in updated_sectors if s.stance == "AVOID_UNDERWEIGHT"]

        # 4. Evaluate all 66 A+H Stocks with exact Buy/Sell prices
        stock_recs: list[ActionableRecommendation] = []
        w = self.settings.scoring.weights

        for sec in self.universe.stocks():
            if sec.is_st or sec.symbol == "08999.HK":
                continue
            snap = tech_map.get(sec.symbol)
            if snap is None:
                continue

            q = rt_quotes.get(sec.symbol)
            cur_px = float(q.get("last", snap.latest_price)) if q else snap.latest_price
            prev_c = float(q.get("prev_close", snap.prev_close)) if q else snap.prev_close
            pct_chg = (
                float(q["pct_chg"])
                if (q and "pct_chg" in q)
                else round(((cur_px - prev_c) / max(prev_c, 0.01)) * 100.0, 2)
            )
            turn_yi = (float(q.get("turnover", snap.avg_turnover_20d)) if q else snap.avg_turnover_20d) / 1e8

            news_score, has_veto, news_reasons = self.news_funnel.aggregate_symbol_news(
                sec.symbol, analyzed_news
            )
            pair_m = ah_map.get(sec.symbol)
            ah_ratio_pct: float | None = None
            if pair_m:
                ah_score = pair_m.h_leg_score if sec.market == MarketType.H_SHARE else pair_m.a_leg_score
                ah_reason = pair_m.rationale_h if sec.market == MarketType.H_SHARE else pair_m.rationale_a
                ah_ratio_pct = round(pair_m.latest_premium_pct, 1)
            else:
                ah_score = self.ah_engine.neutral_score_for_single_market(sec)
                ah_reason = ""

            sec_heat = sector_heat_lookup.get(sec.sector, 50.0)
            sector_adj = (sec_heat - 52.0) * 0.22  # [-6, +10] sector resonance tailwind/headwind

            raw_score = (
                w.technical * snap.tech_score
                + w.smart_flow * snap.flow_score
                + w.cross_market_ah * ah_score
                + w.news_catalyst * news_score
                + sector_adj
            )
            comp_score = 0.0 if has_veto else round(float(np.clip(raw_score * regime_mult, 0.0, 100.0)), 1)

            is_lim_up = self.rules.is_limit_up_locked(sec, cur_px, prev_c)
            tier, tier_cn = self._classify_tier(
                comp_score=comp_score,
                has_veto=has_veto,
                snap=snap,
                pct_chg=pct_chg,
                is_limit_up=is_lim_up,
            )
            prices = self._compute_buy_sell_prices(sec, cur_px, snap, pct_chg, tier)

            reasons: list[str] = []
            if is_lim_up:
                reasons.append("⚡ 今日已触及涨停板封单，日内不宜盲目排板，建议等次日分歧回踩买入区间低吸")
            if has_veto:
                reasons.extend(news_reasons[:2])
            if sec_heat >= 62.0 and tier in ("STRONG_BUY", "BUY"):
                reasons.append(f"所属【{sec.sector}】处主线高景气区(热度 {sec_heat:.0f})")
            elif sec_heat < 42.5 and tier in ("SELL", "STRONG_SELL"):
                reasons.append(f"所属【{sec.sector}】整体偏弱(热度 {sec_heat:.0f})，板块拖累明显")
            reasons.extend(snap.rationale[:2])
            if ah_reason and (ah_score >= 66.0 or ah_score <= 38.0):
                reasons.append(ah_reason)
            if not has_veto and news_reasons:
                reasons.extend(news_reasons[:1])
            if not reasons:
                reasons.append(f"多因子量化评分 {comp_score:.1f}，按区间纪律执行")

            rt_cost = self.rules.estimate_round_trip_cost_pct(sec.market, cur_px, asset_type=AssetType.STOCK)
            rule_tag = (
                f"港股 H股 · T+0可回转 · 每手{sec.lot_size}股 · 双边成本~{rt_cost:.2f}%"
                if sec.market == MarketType.H_SHARE
                else f"沪深 A股 · T+1交割 · {'±20%涨跌幅' if sec.board == BoardType.STAR_CHINEXT else '±10%涨跌幅'} · 成本~{rt_cost:.2f}%"
            )

            stock_recs.append(
                ActionableRecommendation(
                    symbol=sec.symbol,
                    name=sec.name,
                    asset_type=AssetType.STOCK,
                    market=sec.market,
                    currency=sec.currency,
                    sector=sec.sector,
                    paired_symbol=sec.paired_symbol,
                    ah_ratio_pct=ah_ratio_pct,
                    t0_tradable=sec.t0_tradable,
                    lot_size=sec.lot_size,
                    current_price=self.rules.round_security_price(sec, cur_px),
                    pct_chg=pct_chg,
                    ret_5d_pct=snap.ret_5d_pct,
                    alpha_20d_pct=snap.ret_20d_pct,
                    vol_ratio_20d=snap.vol_ratio_20d,
                    turnover_yi=round(turn_yi, 2),
                    composite_score=comp_score,
                    tech_score=snap.tech_score,
                    flow_score=snap.flow_score,
                    ah_or_etf_score=round(ah_score, 1),
                    news_score=round(news_score, 1),
                    sector_score=round(sec_heat, 1),
                    tier=tier,
                    tier_cn=tier_cn,
                    ideal_buy_price=prices["ideal_buy"],
                    buy_zone_low=prices["buy_low"],
                    buy_zone_high=prices["buy_high"],
                    sell_target_price=prices["sell_target"],
                    stop_loss_price=prices["stop_loss"],
                    reward_risk_ratio=prices["rr_ratio"],
                    trading_rule_tag=rule_tag,
                    rationale=reasons[:4],
                )
            )

        stock_recs.sort(key=lambda r: r.composite_score, reverse=True)

        # 5. Evaluate all 18 A-Share ETFs (with 0.001 CNY precision, CSI300 20d Alpha, T+0 tags)
        csi300_snap = tech_map.get("510300.SH")
        bench_20d = csi300_snap.ret_20d_pct if csi300_snap else 0.0
        etf_recs: list[ActionableRecommendation] = []

        for etf in self.universe.etfs():
            snap = tech_map.get(etf.symbol)
            if snap is None:
                continue
            q = rt_quotes.get(etf.symbol)
            cur_px = float(q.get("last", snap.latest_price)) if q else snap.latest_price
            prev_c = float(q.get("prev_close", snap.prev_close)) if q else snap.prev_close
            pct_chg = (
                float(q["pct_chg"])
                if (q and "pct_chg" in q)
                else round(((cur_px - prev_c) / max(prev_c, 0.001)) * 100.0, 2)
            )
            turn_yi = (float(q.get("turnover", snap.avg_turnover_20d)) if q else snap.avg_turnover_20d) / 1e8

            alpha_20d = round(snap.ret_20d_pct - bench_20d, 2)
            alpha_score = float(np.clip(55.0 + alpha_20d * 3.8, 15.0, 96.0))
            sec_heat = sector_heat_lookup.get(etf.sector, 54.0)
            news_score, _, news_reasons = self.news_funnel.aggregate_symbol_news(etf.symbol, analyzed_news)

            raw_etf_score = (
                0.38 * snap.tech_score
                + 0.24 * snap.flow_score
                + 0.22 * sec_heat
                + 0.16 * alpha_score
            )
            comp_score = round(float(np.clip(raw_etf_score * regime_mult, 0.0, 100.0)), 1)

            is_etf_lim_up = self.rules.is_limit_up_locked(etf, cur_px, prev_c)
            tier, tier_cn = self._classify_tier(
                comp_score=comp_score,
                has_veto=False,
                snap=snap,
                pct_chg=pct_chg,
                is_etf=True,
                is_limit_up=is_etf_lim_up,
            )
            prices = self._compute_buy_sell_prices(etf, cur_px, snap, pct_chg, tier)

            etf_reasons: list[str] = []
            if is_etf_lim_up:
                etf_reasons.append("⚡ 场内价格触及涨停且可能伴随短线溢价，切勿涨停追高，待回踩均价线分批配置")
            if etf.t0_tradable:
                etf_reasons.append("支持场内 T+0 日内回转交易，且免征印花税，适合波段与日内价差")
            else:
                etf_reasons.append(f"场内免征印花税（0.001元报价精度），跟踪【{etf.sector}】一篮子核心龙头")
            if abs(alpha_20d) >= 1.0 and etf.symbol != "510300.SH":
                etf_reasons.append(f"近20日相对沪深300超额收益 Alpha {alpha_20d:+.2f}%")
            etf_reasons.extend(snap.rationale[:2])
            if news_reasons:
                etf_reasons.extend(news_reasons[:1])

            limit_str = "±20%涨跌幅" if etf.board == BoardType.STAR_CHINEXT or etf.symbol.startswith("588") else "±10%涨跌幅"
            t_mode = "T+0 日内回转" if etf.t0_tradable else "T+1 交割"
            rule_tag = f"{etf.etf_category or 'A股ETF'} · {t_mode} · 免印花税 · {limit_str}"

            etf_recs.append(
                ActionableRecommendation(
                    symbol=etf.symbol,
                    name=etf.name,
                    asset_type=AssetType.ETF,
                    market=etf.market,
                    currency=etf.currency,
                    sector=etf.sector,
                    etf_category=etf.etf_category,
                    paired_symbol=None,
                    ah_ratio_pct=None,
                    t0_tradable=etf.t0_tradable,
                    lot_size=etf.lot_size,
                    current_price=self.rules.round_security_price(etf, cur_px),
                    pct_chg=pct_chg,
                    ret_5d_pct=snap.ret_5d_pct,
                    alpha_20d_pct=alpha_20d,
                    vol_ratio_20d=snap.vol_ratio_20d,
                    turnover_yi=round(turn_yi, 2),
                    composite_score=comp_score,
                    tech_score=snap.tech_score,
                    flow_score=snap.flow_score,
                    ah_or_etf_score=round(alpha_score, 1),
                    news_score=round(news_score, 1),
                    sector_score=round(sec_heat, 1),
                    tier=tier,
                    tier_cn=tier_cn,
                    ideal_buy_price=prices["ideal_buy"],
                    buy_zone_low=prices["buy_low"],
                    buy_zone_high=prices["buy_high"],
                    sell_target_price=prices["sell_target"],
                    stop_loss_price=prices["stop_loss"],
                    reward_risk_ratio=prices["rr_ratio"],
                    trading_rule_tag=rule_tag,
                    rationale=etf_reasons[:4],
                )
            )

        etf_recs.sort(key=lambda r: r.composite_score, reverse=True)

        # Build executive summary banner text
        top_sec_names = "、".join(f"{s.sector}({s.avg_pct_chg:+.2f}%)" for s in focus_sectors[:3]) or "暂无明显单边主线"
        avoid_sec_names = "、".join(s.sector for s in avoid_sectors[:2]) or "暂无显著破位板块"
        sb_cnt = sum(1 for r in stock_recs if r.tier == "STRONG_BUY")
        b_cnt = sum(1 for r in stock_recs if r.tier == "BUY")
        sell_cnt = sum(1 for r in stock_recs if r.tier in ("SELL", "STRONG_SELL"))
        etf_buy_cnt = sum(1 for r in etf_recs if r.tier in ("STRONG_BUY", "BUY"))

        summary_text = (
            f"全市场共扫描 {len(updated_sectors)} 大行业板块、{len(stock_recs)} 只 A+H 核心股票及 {len(etf_recs)} 只场内 ETF："
            f"当前主线聚焦【{top_sec_names}】，建议规避【{avoid_sec_names}】；"
            f"个股筛出强烈买入 {sb_cnt} 只、推荐买入 {b_cnt} 只、建议卖出/减仓 {sell_cnt} 只；"
            f"ETF 筛出推荐买入配置 {etf_buy_cnt} 只。"
        )

        return FullMarketScanResult(
            sectors=updated_sectors,
            focus_sectors=focus_sectors,
            avoid_sectors=avoid_sectors,
            stock_recommendations=stock_recs,
            etf_recommendations=etf_recs,
            market_summary_text=summary_text,
        )

    def _classify_tier(
        self,
        comp_score: float,
        has_veto: bool,
        snap: TechnicalSnapshot,
        pct_chg: float,
        is_etf: bool = False,
        is_limit_up: bool = False,
    ) -> tuple[str, str]:
        th = self.settings.scoring.thresholds
        strong_buy_th = th.strong_buy - (2.0 if is_etf else 0.0)
        buy_th = th.buy - (2.0 if is_etf else 0.0)

        if (
            has_veto
            or comp_score < 38.5
            or (snap.latest_price < snap.low_20d_prev * 0.998 and snap.vol_ratio_20d >= 1.25)
            or (snap.latest_price < snap.ema_5 < snap.ema_20 < snap.ema_60 and pct_chg <= -1.5)
        ):
            return "STRONG_SELL", "🚨 强烈建议卖出/规避"
        if (
            comp_score <= th.sell
            or (snap.rsi_14 > 82.0 and pct_chg < -0.5)
            or (snap.latest_price < snap.ema_20 < snap.ema_60 and (pct_chg <= -0.4 or snap.ret_5d_pct <= -2.5))
        ):
            return "SELL", "🟢 建议逢高卖出/减仓"
        if is_limit_up:
            return "WATCH", "👀 涨停关注·等回踩低吸"
        if comp_score >= strong_buy_th:
            return "STRONG_BUY", "🔥 强烈推荐买入"
        if comp_score >= buy_th:
            return "BUY", "🔴 推荐逢低买入"
        if comp_score >= th.watch:
            return "WATCH", "👀 重点关注跟踪"
        return "NEUTRAL", "⚖️ 中性持有观望"

    def _compute_buy_sell_prices(
        self,
        sec: SecurityInfo,
        cur_px: float,
        snap: TechnicalSnapshot,
        pct_chg: float,
        tier: str,
    ) -> dict[str, float]:
        atr = max(snap.atr_14, cur_px * (0.009 if sec.asset_type == AssetType.ETF else 0.012))
        stop_mult = 1.75 if sec.asset_type == AssetType.ETF else self.settings.risk.atr_stop_multiplier
        target_mult = 3.2 if sec.asset_type == AssetType.ETF else 3.8

        if tier in ("SELL", "STRONG_SELL"):
            # Bearish / Exit setup:
            # sell_target = recommended immediate or intraday bounce exit price
            if tier == "STRONG_SELL":
                sell_exit = max(cur_px, min(snap.vwap, cur_px * 1.006))
            else:
                sell_exit = max(cur_px, min(max(snap.vwap, cur_px + 0.25 * atr), cur_px * 1.02))
            # ideal_buy = lower structural stabilization support before re-entering
            reentry_support = min(snap.low_20d_prev * 0.992, cur_px - 2.1 * atr)
            buy_low = reentry_support - 0.45 * atr
            buy_high = reentry_support + 0.15 * atr
            # stop_loss = upside invalidation / hard resistance cap
            stop_cap = max(snap.ema_20, cur_px + 1.3 * atr)

            s_exit_r = self.rules.round_security_price(sec, max(sell_exit, 0.01))
            b_ideal_r = self.rules.round_security_price(sec, max(reentry_support, 0.01))
            b_low_r = self.rules.round_security_price(sec, max(buy_low, 0.01))
            b_high_r = self.rules.round_security_price(sec, max(buy_high, b_low_r))
            stop_r = self.rules.round_security_price(sec, max(stop_cap, s_exit_r))
            rr = round(abs(s_exit_r - b_ideal_r) / max(abs(stop_r - s_exit_r), 1e-4), 2)
            return {
                "ideal_buy": b_ideal_r,
                "buy_low": b_low_r,
                "buy_high": b_high_r,
                "sell_target": s_exit_r,
                "stop_loss": stop_r,
                "rr_ratio": max(1.0, min(rr, 5.0)),
            }

        # Bullish / Watch / Neutral entry setup:
        # Avoid chasing extended intraday spikes (> +3.5%): anchor ideal entry to intraday VWAP / pullback
        if pct_chg > 3.5:
            ideal_entry = max(snap.prev_close * 1.012, min(cur_px * 0.99, max(snap.vwap, cur_px - 0.45 * atr)))
        else:
            ideal_entry = min(cur_px, (cur_px * 0.65 + min(cur_px, snap.vwap) * 0.35))

        buy_low = max(ideal_entry - 0.50 * atr, min(snap.ema_20 * 0.992, ideal_entry * 0.985))
        buy_high = min(cur_px * 1.006, ideal_entry + 0.30 * atr)
        if buy_high < buy_low:
            buy_high = ideal_entry + 0.20 * atr

        stop_loss = min(buy_low - 0.55 * atr, ideal_entry - stop_mult * atr)
        raw_target = max(snap.high_20d_prev * 1.018, ideal_entry + target_mult * atr)
        # Ensure minimum positive upside above round-trip costs
        min_target = ideal_entry * (1.032 if sec.asset_type == AssetType.ETF else 1.048)
        sell_target = max(raw_target, min_target)

        ideal_r = self.rules.round_security_price(sec, ideal_entry)
        low_r = self.rules.round_security_price(sec, buy_low)
        high_r = self.rules.round_security_price(sec, max(buy_high, ideal_r))
        stop_r = self.rules.round_security_price(sec, max(stop_loss, 0.005))
        target_r = self.rules.round_security_price(sec, max(sell_target, high_r * 1.015))

        risk_dist = max(ideal_r - stop_r, ideal_r * 0.01)
        rr = round((target_r - ideal_r) / risk_dist, 2)
        return {
            "ideal_buy": ideal_r,
            "buy_low": low_r,
            "buy_high": high_r,
            "sell_target": target_r,
            "stop_loss": stop_r,
            "rr_ratio": max(1.1, min(rr, 6.0)),
        }
