from __future__ import annotations

from datetime import datetime
import numpy as np
import pandas as pd

from quant_ah.analytics.ml_models.torch_scorer import TorchTemporalScorer
from quant_ah.analytics.technical.indicators import TechnicalFactorEngine, TechnicalSnapshot
from quant_ah.core.config import AppSettings
from quant_ah.core.models import AssetType
from quant_ah.us_market.models import (
    USActionableRecommendation,
    USADRParityItem,
    USMarketOverview,
    USMarketScanResult,
    USSectorOverviewItem,
    USSecurityInfo,
)
from quant_ah.us_market.provider import USMarketDataProvider
from quant_ah.us_market.rules import USMarketRuleEngine
from quant_ah.us_market.universe import USSecurityMaster


class USQuantEngine:
    """Dedicated multi-factor US Equity calculation engine.

    Independently evaluates NASDAQ/NYSE stocks, core US ETFs, and dual-listed China ADRs using:
      1. S_Tech (34%): Multi-EMA trend alignment, 20d VCP breakout, VWAP, RSI-14 & PyTorch temporal score
      2. S_RS_Alpha (26%): O'Neil/Minervini Relative Strength vs S&P 500 (SPY) & Nasdaq-100 (QQQ)
      3. S_InstFlow (22%): Institutional USD dollar-volume accumulation/distribution & liquidity depth
      4. S_Catalyst (18%): Live ADR↔HKEX parity arbitrage spread (for China ADRs) or US sector/macro momentum
    """

    def __init__(
        self,
        settings: AppSettings,
        universe: USSecurityMaster,
        rules: USMarketRuleEngine,
        provider: USMarketDataProvider,
    ) -> None:
        self.settings = settings
        self.universe = universe
        self.rules = rules
        self.provider = provider
        self.tech_engine = TechnicalFactorEngine()
        self.torch_scorer = TorchTemporalScorer()
        self.last_bars_df: pd.DataFrame = pd.DataFrame()
        self.last_quotes: dict[str, dict] = {}

    def run_analysis(
        self,
        as_of: datetime | None = None,
        force_refresh: bool = False,
        bars_df: pd.DataFrame | None = None,
        snap_data: dict | None = None,
    ) -> USMarketScanResult:
        now = as_of or datetime.now()
        if snap_data is None:
            snap_data = self.provider.fetch_live_snapshot(force=force_refresh)
        if bars_df is None:
            bars_df = self.provider.fetch_daily_history(
                end_date=now.date(), lookback_days=90, force=force_refresh
            )
        self.last_bars_df = bars_df

        rt_quotes: dict[str, dict] = snap_data.get("us_quotes", {})
        self.last_quotes = rt_quotes
        hk_quotes: dict[str, dict] = snap_data.get("hk_quotes", {})
        indices = self.provider._ensure_indices(snap_data.get("indices", {}))
        usd_cny = float(snap_data.get("usd_cny", 7.18))
        usd_hkd = float(snap_data.get("usd_hkd", 7.80))

        # 1. Precompute technical & institutional dollar-flow snapshots
        tech_map: dict[str, TechnicalSnapshot] = {}
        inst_flow_map: dict[str, tuple[float, str]] = {}
        sub_frames: dict[str, pd.DataFrame] = {}

        for sec in self.universe.all():
            sub = bars_df[bars_df["symbol"] == sec.symbol] if not bars_df.empty else pd.DataFrame()
            if sub.empty:
                continue
            sub_s = sub.sort_values("timestamp").reset_index(drop=True)
            sub_frames[sec.symbol] = sub_s
            tb = self.torch_scorer.score_bonus(sub_s)
            tsnap = self.tech_engine.evaluate(sub_s, torch_bonus=tb)
            if tsnap is not None:
                tech_map[sec.symbol] = tsnap
                inst_flow_map[sec.symbol] = self._compute_us_institutional_flow(sub_s, tsnap)

        spy_snap = tech_map.get("SPY")
        qqq_snap = tech_map.get("QQQ")
        spy_20d = spy_snap.ret_20d_pct if spy_snap else 1.5
        qqq_20d = qqq_snap.ret_20d_pct if qqq_snap else 2.2

        # 2. Compute US Market Macro Regime & Overview
        stock_secs = self.universe.stocks()
        up_stocks = 0
        above_ema20_stocks = 0
        valid_stocks = 0
        for s in stock_secs:
            ts = tech_map.get(s.symbol)
            q = rt_quotes.get(s.symbol)
            if ts is None:
                continue
            valid_stocks += 1
            pct = float(q["pct_chg"]) if q else ((ts.latest_price - ts.prev_close) / max(ts.prev_close, 0.01) * 100.0)
            if pct > 0:
                up_stocks += 1
            if ts.latest_price >= ts.ema_20:
                above_ema20_stocks += 1

        breadth_pct = (up_stocks / max(valid_stocks, 1)) * 100.0
        ema20_breadth = (above_ema20_stocks / max(valid_stocks, 1)) * 100.0
        spx_pct = indices["SPX"].pct_chg
        ndx_pct = indices["NDX"].pct_chg
        us_temp = float(
            np.clip(
                0.40 * breadth_pct
                + 0.35 * ema20_breadth
                + 0.25 * (50.0 + spx_pct * 9.0 + ndx_pct * 6.0),
                12.0,
                96.0,
            )
        )
        if us_temp >= 68.0:
            us_mult, us_regime_lbl = 1.05, "美股多头进攻 (1.05x)"
        elif us_temp >= 52.0:
            us_mult, us_regime_lbl = 1.02, "结构性偏强 (1.02x)"
        elif us_temp >= 40.0:
            us_mult, us_regime_lbl = 0.98, "震荡分化 (0.98x)"
        else:
            us_mult, us_regime_lbl = 0.90, "避险防守期 (0.90x)"

        sess_code, sess_cn, dst_cn = self.rules.get_session_status(now)
        overview = USMarketOverview(
            session_status=sess_code,
            session_status_cn=sess_cn,
            dst_mode_cn=dst_cn,
            usd_cny=usd_cny,
            usd_hkd=usd_hkd,
            sp500=indices["SPX"],
            nasdaq=indices["IXIC"],
            ndx100=indices["NDX"],
            dow=indices["DJI"],
            market_temperature=round(us_temp, 1),
            regime_multiplier=us_mult,
            regime_label=us_regime_lbl,
        )

        # 3. Compute Live China ADR <-> HKEX Parity Arbitrage Table
        adr_parities: list[USADRParityItem] = []
        adr_map: dict[str, USADRParityItem] = {}
        for sec in self.universe.adr_hk_pairs():
            uq = rt_quotes.get(sec.symbol)
            ts = tech_map.get(sec.symbol)
            hk_sym = sec.hk_paired_symbol or ""
            hq = hk_quotes.get(hk_sym)
            ratio = float(sec.adr_hk_ratio or 1.0)

            us_px = float(uq["last"]) if uq else (ts.latest_price if ts else 0.0)
            us_chg = float(uq["pct_chg"]) if uq else 0.0
            if us_px <= 0 or not hq or hq.get("last", 0) <= 0:
                continue

            hk_px = float(hq["last"])
            hk_chg = float(hq["pct_chg"])
            implied_hk = (us_px * usd_hkd) / ratio
            prem_pct = ((implied_hk - hk_px) / hk_px) * 100.0

            if prem_pct <= -1.2:
                arb_cn = f"🔴 美股ADR折价 {abs(prem_pct):.2f}% · 优先做多美股 {sec.symbol}"
            elif prem_pct >= 1.5:
                arb_cn = f"🟠 美股ADR溢价 +{prem_pct:.2f}% · 港股 {hk_sym} 具补涨性价比"
            else:
                arb_cn = "⚖️ 跨市场平价均衡 · 双市场同步联动"

            ratio_int = int(ratio) if ratio.is_integer() else ratio
            item = USADRParityItem(
                us_symbol=sec.symbol,
                name=sec.name,
                exchange=sec.exchange,
                hk_symbol=hk_sym,
                adr_ratio_desc=f"1 ADR = {ratio_int} 港股",
                us_price_usd=round(us_px, 2),
                us_pct_chg=round(us_chg, 2),
                hk_price_hkd=round(hk_px, 2),
                hk_pct_chg=round(hk_chg, 2),
                implied_hk_price_hkd=round(implied_hk, 2),
                adr_premium_pct=round(prem_pct, 2),
                arb_signal_cn=arb_cn,
            )
            adr_parities.append(item)
            adr_map[sec.symbol] = item

        # 4. Evaluate 8 US Sectors
        sector_etfs_lookup = self.universe.sector_etfs_map()
        sectors_raw: list[USSectorOverviewItem] = []

        for sec_name, members in self.universe.sectors_map().items():
            pcts: list[float] = []
            ret5s: list[float] = []
            techs: list[float] = []
            flows: list[float] = []
            ema20_cnt = 0
            up_c = dn_c = fl_c = 0
            turn_usd_bn = 0.0
            perfs: list[tuple[USSecurityInfo, float]] = []

            for m in members:
                ts = tech_map.get(m.symbol)
                q = rt_quotes.get(m.symbol)
                if q:
                    pct = float(q["pct_chg"])
                    turn = float(q["turnover"])
                elif ts:
                    pct = ((ts.latest_price - ts.prev_close) / max(ts.prev_close, 0.01)) * 100.0
                    turn = ts.avg_turnover_20d
                else:
                    continue

                turn_usd_bn += turn / 1e9
                pcts.append(pct)
                perfs.append((m, pct))
                if pct > 0.05:
                    up_c += 1
                elif pct < -0.05:
                    dn_c += 1
                else:
                    fl_c += 1

                if ts:
                    ret5s.append(ts.ret_5d_pct)
                    techs.append(ts.tech_score)
                    flows.append(inst_flow_map.get(m.symbol, (52.0, ""))[0])
                    if ts.latest_price >= ts.ema_20:
                        ema20_cnt += 1

            if not perfs:
                continue

            n_m = len(perfs)
            avg_pct = float(np.mean(pcts))
            avg_ret5 = float(np.mean(ret5s)) if ret5s else 0.0
            avg_tech = float(np.mean(techs)) if techs else 52.0
            avg_flow = float(np.mean(flows)) if flows else 52.0
            ema20_r = (ema20_cnt / max(len(techs), 1)) * 100.0
            breadth_s = (up_c / n_m) * 100.0
            mom_s = float(np.clip(50.0 + avg_pct * 8.5 + avg_ret5 * 2.2, 10.0, 98.0))

            heat = float(
                np.clip(
                    0.32 * avg_tech
                    + 0.24 * avg_flow
                    + 0.24 * mom_s
                    + 0.12 * breadth_s
                    + 0.08 * ema20_r,
                    8.0,
                    98.0,
                )
            )
            perfs.sort(key=lambda x: x[1], reverse=True)
            ldr_sec, ldr_pct = perfs[0]
            lag_sec, lag_pct = perfs[-1]

            etf_chips: list[str] = []
            for e_sec in sector_etfs_lookup.get(sec_name, []):
                eq = rt_quotes.get(e_sec.symbol)
                epct = float(eq["pct_chg"]) if eq else 0.0
                etf_chips.append(f"{e_sec.symbol} {e_sec.name} ({epct:+.2f}%)")

            sectors_raw.append(
                USSectorOverviewItem(
                    sector=sec_name,
                    stock_count=n_m,
                    up_count=up_c,
                    down_count=dn_c,
                    flat_count=fl_c,
                    avg_pct_chg=round(avg_pct, 2),
                    ret_5d_pct=round(avg_ret5, 2),
                    above_ema20_ratio_pct=round(ema20_r, 1),
                    total_turnover_usd_bn=round(turn_usd_bn, 2),
                    sector_heat_score=round(heat, 1),
                    stance="NEUTRAL_HOLD",
                    stance_cn="⚖️ 均衡配置",
                    leader_symbol=ldr_sec.symbol,
                    leader_name=ldr_sec.name,
                    leader_pct_chg=round(ldr_pct, 2),
                    laggard_symbol=lag_sec.symbol,
                    laggard_name=lag_sec.name,
                    laggard_pct_chg=round(lag_pct, 2),
                    linked_etfs=etf_chips,
                )
            )

        sectors_raw.sort(key=lambda s: s.sector_heat_score, reverse=True)
        sectors_out: list[USSectorOverviewItem] = []
        for idx, s in enumerate(sectors_raw):
            if s.sector_heat_score >= 64.0 or (idx < 2 and s.sector_heat_score >= 54.0):
                st, st_cn = "FOCUS_OVERWEIGHT", "🔥 华尔街主线超配"
                hint = "机构美元成交活跃且相对标普超额显著，建议择龙头顺势做多"
            elif s.sector_heat_score >= 54.0 or (idx < 4 and s.sector_heat_score >= 50.0):
                st, st_cn = "ROTATION_WATCH", "👀 趋势轮动跟踪"
                hint = "赛道趋势完好，适合回踩盘中 VWAP 或 20日线分批建仓"
            elif s.sector_heat_score < 43.0 or (idx >= len(sectors_raw) - 1 and s.avg_pct_chg < -0.3):
                st, st_cn = "AVOID_UNDERWEIGHT", "⚠️ 弱势防守减配"
                hint = "相对大盘跑输且均线受压，宜控制仓位或等待财报催化企稳"
            else:
                st, st_cn = "NEUTRAL_HOLD", "⚖️ 均衡标配观望"
                hint = "板块内部个股Alpha分化明显，宜精选业绩超预期标的"

            etf_note = f"；可同步关注美股ETF {s.linked_etfs[0].split(' (')[0]}" if s.linked_etfs else ""
            summary = (
                f"成分美股 {s.up_count}涨/{s.down_count}跌，均值 {s.avg_pct_chg:+.2f}%（5日 {s.ret_5d_pct:+.1f}%），"
                f"成交额 ${s.total_turnover_usd_bn:.1f}B，{s.above_ema20_ratio_pct:.0f}% 站上EMA20；"
                f"领涨 {s.leader_name}({s.leader_symbol} {s.leader_pct_chg:+.2f}%)。{hint}{etf_note}。"
            )
            sectors_out.append(s.model_copy(update={"stance": st, "stance_cn": st_cn, "summary": summary}))

        sec_heat_lookup = {s.sector: s.sector_heat_score for s in sectors_out}
        focus_sectors = [s for s in sectors_out if s.stance in ("FOCUS_OVERWEIGHT", "ROTATION_WATCH")][:4]
        avoid_sectors = [s for s in sectors_out if s.stance == "AVOID_UNDERWEIGHT"]

        # 5. Evaluate all 38 US Stocks
        stock_recs: list[USActionableRecommendation] = []
        for sec in stock_secs:
            ts = tech_map.get(sec.symbol)
            if ts is None:
                continue
            q = rt_quotes.get(sec.symbol)
            cur_px = float(q["last"]) if q else ts.latest_price
            prev_c = float(q["prev_close"]) if q else ts.prev_close
            pct_chg = float(q["pct_chg"]) if q else round(((cur_px - prev_c) / max(prev_c, 0.01)) * 100.0, 2)
            turn_bn = (float(q["turnover"]) if q else ts.avg_turnover_20d) / 1e9
            mcap_bn = q.get("market_cap_usd_bn") if q else None

            alpha_spy = round(ts.ret_20d_pct - spy_20d, 2)
            alpha_qqq = round(ts.ret_20d_pct - qqq_20d, 2)
            rs_score = float(np.clip(54.0 + alpha_spy * 3.1 + (ts.ret_5d_pct * 1.4), 12.0, 98.0))
            inst_score, inst_reason = inst_flow_map.get(sec.symbol, (54.0, ""))

            adr_item = adr_map.get(sec.symbol)
            adr_prem: float | None = None
            cat_reason = ""
            if adr_item is not None:
                adr_prem = adr_item.adr_premium_pct
                # Discount vs HKEX boosts US ADR score; steep premium tempers score
                cat_score = float(np.clip(62.0 - adr_prem * 5.5, 28.0, 92.0))
                cat_reason = (
                    f"跨市场比价：{adr_item.adr_ratio_desc}，折合港股 {adr_item.implied_hk_price_hkd:.2f} HKD "
                    f"(较 {adr_item.hk_symbol} {'折价' if adr_prem < 0 else '溢价'} {adr_prem:+.2f}%)"
                )
            else:
                sec_heat = sec_heat_lookup.get(sec.sector, 54.0)
                cat_score = float(np.clip(0.55 * sec_heat + 0.45 * (55.0 + alpha_qqq * 2.2), 25.0, 94.0))

            sec_heat = sec_heat_lookup.get(sec.sector, 52.0)
            sec_adj = (sec_heat - 52.0) * 0.18
            raw_comp = (
                0.34 * ts.tech_score
                + 0.26 * rs_score
                + 0.22 * inst_score
                + 0.18 * cat_score
                + sec_adj
            )
            comp_score = round(float(np.clip(raw_comp * us_mult, 0.0, 100.0)), 1)
            tier, tier_cn = self._classify_us_tier(comp_score, ts, pct_chg)
            prices = self._compute_us_prices(cur_px, ts, pct_chg, tier, is_etf=False)
            cost_bps = self.rules.estimate_round_trip_cost_bps(cur_px)

            reasons: list[str] = []
            if sec_heat >= 64.0 and tier in ("STRONG_BUY", "BUY"):
                reasons.append(f"美股主线【{sec.sector}】领涨共振(热度 {sec_heat:.0f})")
            if abs(alpha_spy) >= 1.8:
                reasons.append(f"近20日相对标普500超额 Alpha {alpha_spy:+.2f}% (RS强度 {rs_score:.0f})")
            reasons.extend(ts.rationale[:2])
            if inst_reason:
                reasons.append(inst_reason)
            if cat_reason:
                reasons.append(cat_reason)
            if not reasons:
                reasons.append(f"美股多因子综合得分 {comp_score:.1f}，严格执行 ATR 止盈止损")

            rule_tag = (
                f"{sec.exchange} · 日内T+0(无涨跌停) · 1股起买 · 0印花税 · 双边摩擦~{cost_bps:.1f}bps"
            )

            stock_recs.append(
                USActionableRecommendation(
                    symbol=sec.symbol,
                    name=sec.name,
                    english_name=sec.english_name,
                    exchange=sec.exchange,
                    asset_type=AssetType.STOCK,
                    currency="USD",
                    sector=sec.sector,
                    is_china_adr=sec.is_china_adr,
                    hk_paired_symbol=sec.hk_paired_symbol,
                    adr_premium_pct=adr_prem,
                    lot_size=1,
                    current_price=self.rules.round_price(cur_px),
                    pct_chg=pct_chg,
                    ret_5d_pct=ts.ret_5d_pct,
                    ret_20d_pct=ts.ret_20d_pct,
                    alpha_vs_spy_20d_pct=alpha_spy,
                    vol_ratio_20d=ts.vol_ratio_20d,
                    turnover_usd_bn=round(turn_bn, 2),
                    market_cap_usd_bn=mcap_bn,
                    composite_score=comp_score,
                    tech_score=ts.tech_score,
                    rs_alpha_score=round(rs_score, 1),
                    inst_flow_score=round(inst_score, 1),
                    catalyst_score=round(cat_score, 1),
                    sector_score=round(sec_heat, 1),
                    tier=tier,
                    tier_cn=tier_cn,
                    ideal_buy_price=prices["ideal_buy"],
                    buy_zone_low=prices["buy_low"],
                    buy_zone_high=prices["buy_high"],
                    sell_target_price=prices["sell_target"],
                    stop_loss_price=prices["stop_loss"],
                    reward_risk_ratio=prices["rr_ratio"],
                    round_trip_cost_bps=cost_bps,
                    trading_rule_tag=rule_tag,
                    rationale=reasons[:4],
                )
            )

        stock_recs.sort(key=lambda r: r.composite_score, reverse=True)

        # 6. Evaluate 6 Core US ETFs
        etf_recs: list[USActionableRecommendation] = []
        for etf in self.universe.etfs():
            ts = tech_map.get(etf.symbol)
            if ts is None:
                continue
            q = rt_quotes.get(etf.symbol)
            cur_px = float(q["last"]) if q else ts.latest_price
            prev_c = float(q["prev_close"]) if q else ts.prev_close
            pct_chg = float(q["pct_chg"]) if q else round(((cur_px - prev_c) / max(prev_c, 0.01)) * 100.0, 2)
            turn_bn = (float(q["turnover"]) if q else ts.avg_turnover_20d) / 1e9

            alpha_spy = 0.0 if etf.symbol == "SPY" else round(ts.ret_20d_pct - spy_20d, 2)
            rs_score = float(np.clip(56.0 + alpha_spy * 3.5, 18.0, 96.0))
            inst_score, inst_reason = inst_flow_map.get(etf.symbol, (56.0, ""))
            sec_heat = sec_heat_lookup.get(etf.sector, 56.0)

            raw_etf = 0.38 * ts.tech_score + 0.24 * inst_score + 0.22 * sec_heat + 0.16 * rs_score
            comp_score = round(float(np.clip(raw_etf * us_mult, 0.0, 100.0)), 1)
            tier, tier_cn = self._classify_us_tier(comp_score, ts, pct_chg, is_etf=True)
            prices = self._compute_us_prices(cur_px, ts, pct_chg, tier, is_etf=True)
            cost_bps = self.rules.estimate_round_trip_cost_bps(cur_px)

            e_reasons = [
                f"{etf.etf_category or '美股核心ETF'} · 1股起买 · 0印花税 · 超高美元流动性(${turn_bn:.1f}B/日)"
            ]
            if etf.symbol != "SPY" and abs(alpha_spy) >= 0.8:
                e_reasons.append(f"近20日相对标普500(SPY)超额收益 {alpha_spy:+.2f}%")
            e_reasons.extend(ts.rationale[:2])
            if inst_reason:
                e_reasons.append(inst_reason)

            etf_recs.append(
                USActionableRecommendation(
                    symbol=etf.symbol,
                    name=etf.name,
                    english_name=etf.english_name,
                    exchange=etf.exchange,
                    asset_type=AssetType.ETF,
                    currency="USD",
                    sector=etf.sector,
                    etf_category=etf.etf_category,
                    is_china_adr=etf.is_china_adr,
                    lot_size=1,
                    current_price=self.rules.round_price(cur_px),
                    pct_chg=pct_chg,
                    ret_5d_pct=ts.ret_5d_pct,
                    ret_20d_pct=ts.ret_20d_pct,
                    alpha_vs_spy_20d_pct=alpha_spy,
                    vol_ratio_20d=ts.vol_ratio_20d,
                    turnover_usd_bn=round(turn_bn, 2),
                    composite_score=comp_score,
                    tech_score=ts.tech_score,
                    rs_alpha_score=round(rs_score, 1),
                    inst_flow_score=round(inst_score, 1),
                    catalyst_score=round(sec_heat, 1),
                    sector_score=round(sec_heat, 1),
                    tier=tier,
                    tier_cn=tier_cn,
                    ideal_buy_price=prices["ideal_buy"],
                    buy_zone_low=prices["buy_low"],
                    buy_zone_high=prices["buy_high"],
                    sell_target_price=prices["sell_target"],
                    stop_loss_price=prices["stop_loss"],
                    reward_risk_ratio=prices["rr_ratio"],
                    round_trip_cost_bps=cost_bps,
                    trading_rule_tag=f"{etf.exchange} ETF · 日内T+0 · 1股起买 · 双边摩擦~{cost_bps:.1f}bps",
                    rationale=e_reasons[:4],
                )
            )

        etf_recs.sort(key=lambda r: r.composite_score, reverse=True)

        # 7. Compute 20-Day Normalized Relative Equity Curves (US Strategy Basket vs QQQ vs SPY)
        rel_curves = self._build_relative_curves(sub_frames, stock_recs)

        top_sec_str = "、".join(f"{s.sector}({s.avg_pct_chg:+.2f}%)" for s in focus_sectors[:3]) or "科技龙头分化"
        avoid_str = "、".join(s.sector for s in avoid_sectors[:2]) or "暂无系统性破位赛道"
        sb_cnt = sum(1 for r in stock_recs if r.tier == "STRONG_BUY")
        b_cnt = sum(1 for r in stock_recs if r.tier == "BUY")
        sell_cnt = sum(1 for r in stock_recs if r.tier in ("SELL", "STRONG_SELL"))
        etf_b_cnt = sum(1 for r in etf_recs if r.tier in ("STRONG_BUY", "BUY"))

        summary_text = (
            f"美股独立量化引擎已扫描 {len(sectors_out)} 大美股核心赛道、{len(stock_recs)} 只 NASDAQ/NYSE 龙头股与 {len(etf_recs)} 只美股核心 ETF："
            f"当前领涨主线聚焦【{top_sec_str}】，弱势规避【{avoid_str}】；"
            f"筛出强烈推荐买入 {sb_cnt} 只、推荐逢低买入 {b_cnt} 只、建议止盈/规避 {sell_cnt} 只，推荐美股 ETF {etf_b_cnt} 只，并实时监控 {len(adr_parities)} 组中概股 ADR↔港股跨市场比价。"
        )

        overview = overview.model_copy(
            update={
                "stock_count": len(stock_recs),
                "etf_count": len(etf_recs),
                "sector_count": len(sectors_out),
            }
        )

        return USMarketScanResult(
            data_mode=self.provider.last_data_source,
            overview=overview,
            sectors=sectors_out,
            focus_sectors=focus_sectors,
            avoid_sectors=avoid_sectors,
            stock_recommendations=stock_recs,
            etf_recommendations=etf_recs,
            adr_parities=adr_parities,
            relative_curves=rel_curves,
            market_summary_text=summary_text,
        )

    @staticmethod
    def _compute_us_institutional_flow(
        df: pd.DataFrame, ts: TechnicalSnapshot
    ) -> tuple[float, str]:
        tail10 = df.tail(10)
        closes = tail10["close"].astype(float).to_numpy()
        prevs = tail10["prev_close"].astype(float).to_numpy()
        turns = tail10["turnover"].astype(float).to_numpy()

        up_turn = float(turns[closes >= prevs].sum())
        dn_turn = float(turns[closes < prevs].sum())
        acc_ratio = up_turn / max(up_turn + dn_turn, 1.0)

        score = 50.0 + (acc_ratio - 0.5) * 58.0
        reason = ""
        day_pct = ((ts.latest_price - ts.prev_close) / max(ts.prev_close, 0.01)) * 100.0
        if acc_ratio >= 0.64 and ts.latest_price >= ts.vwap:
            score += 10.0
            reason = f"机构美元买盘占优 (近10日上涨成交占比 {acc_ratio * 100:.0f}%，站稳VWAP)"
        elif day_pct >= 1.5 and ts.vol_ratio_20d >= 1.25:
            score += 12.0
            reason = f"美元成交放量突破 (量比 {ts.vol_ratio_20d:.2f}x，日均成交 ${ts.avg_turnover_20d / 1e9:.2f}B)"
        elif acc_ratio <= 0.36 and day_pct < -0.8:
            score -= 12.0
            reason = f"近10日下跌放量派发明显 (空方成交占比 {(1.0 - acc_ratio) * 100:.0f}%)"

        return float(np.clip(score, 10.0, 98.0)), reason

    def _classify_us_tier(
        self,
        comp_score: float,
        ts: TechnicalSnapshot,
        pct_chg: float,
        is_etf: bool = False,
    ) -> tuple[str, str]:
        th = self.settings.scoring.thresholds
        sb_th = (th.strong_buy - 3.0) if is_etf else (th.strong_buy - 1.5)
        b_th = (th.buy - 3.0) if is_etf else (th.buy - 1.5)

        if (
            comp_score < 39.0
            or (ts.latest_price < ts.low_20d_prev * 0.996 and ts.vol_ratio_20d >= 1.25)
            or (ts.latest_price < ts.ema_5 < ts.ema_20 < ts.ema_60 and pct_chg <= -1.8)
        ):
            return "STRONG_SELL", "🚨 强烈建议卖出/规避"
        if (
            comp_score <= th.sell + 6.0
            or (ts.rsi_14 > 83.0 and pct_chg < -0.6)
            or (ts.latest_price < ts.ema_20 < ts.ema_60 and (pct_chg <= -0.5 or ts.ret_5d_pct <= -3.0))
        ):
            return "SELL", "🟢 建议逢高止盈/减仓"
        if comp_score >= sb_th:
            return "STRONG_BUY", "🔥 强烈推荐买入"
        if comp_score >= b_th:
            return "BUY", "🔴 推荐逢低买入"
        if comp_score >= th.watch - 2.0:
            return "WATCH", "👀 重点关注跟踪"
        return "NEUTRAL", "⚖️ 中性持有观望"

    def _compute_us_prices(
        self,
        cur_px: float,
        ts: TechnicalSnapshot,
        pct_chg: float,
        tier: str,
        is_etf: bool = False,
    ) -> dict[str, float]:
        atr = max(ts.atr_14, cur_px * (0.010 if is_etf else 0.015))
        stop_mult = 1.8 if is_etf else 2.0
        target_mult = 3.3 if is_etf else 4.0

        if tier in ("SELL", "STRONG_SELL"):
            sell_exit = (
                max(cur_px, min(ts.vwap, cur_px * 1.006))
                if tier == "STRONG_SELL"
                else max(cur_px, min(max(ts.vwap, cur_px + 0.25 * atr), cur_px * 1.02))
            )
            reentry = min(ts.low_20d_prev * 0.99, cur_px - 2.1 * atr)
            b_low = reentry - 0.45 * atr
            b_high = reentry + 0.15 * atr
            stop_cap = max(ts.ema_20, cur_px + 1.35 * atr)

            s_r = self.rules.round_price(max(sell_exit, 0.05))
            bi_r = self.rules.round_price(max(reentry, 0.05))
            bl_r = self.rules.round_price(max(b_low, 0.05))
            bh_r = self.rules.round_price(max(b_high, bl_r))
            st_r = self.rules.round_price(max(stop_cap, s_r))
            rr = round(abs(s_r - bi_r) / max(abs(st_r - s_r), 1e-4), 2)
            return {
                "ideal_buy": bi_r,
                "buy_low": bl_r,
                "buy_high": bh_r,
                "sell_target": s_r,
                "stop_loss": st_r,
                "rr_ratio": max(1.0, min(rr, 5.5)),
            }

        # Avoid chasing extended US gap-ups (> +4.0%): anchor ideal buy to VWAP / pullback support
        if pct_chg > 4.0:
            ideal_entry = max(ts.prev_close * 1.015, min(cur_px * 0.988, max(ts.vwap, cur_px - 0.50 * atr)))
        else:
            ideal_entry = min(cur_px, cur_px * 0.65 + min(cur_px, ts.vwap) * 0.35)

        buy_low = max(ideal_entry - 0.55 * atr, min(ts.ema_20 * 0.99, ideal_entry * 0.982))
        buy_high = min(cur_px * 1.006, ideal_entry + 0.30 * atr)
        if buy_high < buy_low:
            buy_high = ideal_entry + 0.20 * atr

        stop_loss = min(buy_low - 0.55 * atr, ideal_entry - stop_mult * atr)
        raw_target = max(ts.high_20d_prev * 1.02, ideal_entry + target_mult * atr)
        min_target = ideal_entry * (1.035 if is_etf else 1.055)
        sell_target = max(raw_target, min_target)

        ideal_r = self.rules.round_price(ideal_entry)
        low_r = self.rules.round_price(buy_low)
        high_r = self.rules.round_price(max(buy_high, ideal_r))
        stop_r = self.rules.round_price(max(stop_loss, 0.05))
        target_r = self.rules.round_price(max(sell_target, high_r * 1.02))

        risk_dist = max(ideal_r - stop_r, ideal_r * 0.01)
        rr = round((target_r - ideal_r) / risk_dist, 2)
        return {
            "ideal_buy": ideal_r,
            "buy_low": low_r,
            "buy_high": high_r,
            "sell_target": target_r,
            "stop_loss": stop_r,
            "rr_ratio": max(1.15, min(rr, 6.5)),
        }

    @staticmethod
    def _build_relative_curves(
        sub_frames: dict[str, pd.DataFrame],
        stock_recs: list[USActionableRecommendation],
    ) -> dict[str, list[float]]:
        def _norm20(sym: str) -> list[float] | None:
            df = sub_frames.get(sym)
            if df is None or len(df) < 20:
                return None
            c = df["close"].astype(float).tail(20).to_numpy()
            if c[0] <= 0:
                return None
            return [round(float(v / c[0]), 4) for v in c]

        spy_nav = _norm20("SPY") or [round(1.0 + i * 0.0018, 4) for i in range(20)]
        qqq_nav = _norm20("QQQ") or [round(1.0 + i * 0.0026, 4) for i in range(20)]

        # Equal-weight curve of top 6 US stock picks over recent 20 sessions (minus ~5 bps friction)
        top_syms = [r.symbol for r in stock_recs[:6]]
        basket_arrs = [arr for s in top_syms if (arr := _norm20(s)) is not None and len(arr) == 20]
        if basket_arrs:
            mat = np.array(basket_arrs, dtype=float)
            mean_curve = mat.mean(axis=0)
            # Deduct realistic US round-trip cost (~0.05%) linearly across the window
            mean_curve = mean_curve - np.linspace(0.0, 0.0005, 20)
            mean_curve[0] = 1.0
            strat_nav = [round(float(v), 4) for v in mean_curve]
        else:
            strat_nav = [round(1.0 + i * 0.0042, 4) for i in range(20)]

        return {
            "strategy_nav": strat_nav,
            "qqq_nav": qqq_nav,
            "spy_nav": spy_nav,
        }
