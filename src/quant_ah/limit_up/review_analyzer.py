from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import json
import os
from pathlib import Path
from typing import Any
import uuid

import pandas as pd

from quant_ah.core.config import DATA_DIR
from quant_ah.limit_up.models import (
    AdaptiveStrategyState,
    ContinuationTier,
    LimitUpDashboardResponse,
    LimitUpReviewReport,
    LimitUpStockItem,
    SectorReviewItem,
    StreakLadderRow,
)


def _rel_or_abs(path: Path) -> str:
    try:
        return str(path.relative_to(DATA_DIR.parent))
    except ValueError:
        return str(path)


def _atomic_write_text(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp{target.suffix}")
    try:
        tmp.write_text(content, encoding="utf-8")
        tmp.replace(target)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


class LimitUpReviewAnalyzer:
    """Builds comprehensive A-share limit-up review analysis reports with T+1 attribution & adaptive strategy output."""

    def __init__(self, storage_dir: Path | None = None) -> None:
        self.storage_dir = storage_dir or (DATA_DIR / "limit_up")
        self.reviews_dir = self.storage_dir / "reviews"
        self.daily_dir = self.storage_dir / "daily"
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.reviews_dir.mkdir(parents=True, exist_ok=True)
        self.daily_dir.mkdir(parents=True, exist_ok=True)

    def generate_review_report(
        self,
        dashboard: LimitUpDashboardResponse,
        strategy_state: AdaptiveStrategyState,
        parquet_df: pd.DataFrame | None = None,
        target_snapshot_id: str | None = None,
        strategy_auto_updated: bool = False,
    ) -> LimitUpReviewReport:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        all_stocks: list[LimitUpStockItem] = [
            st for sec in dashboard.sectors for st in sec.stocks
        ]
        all_stocks.sort(key=lambda x: (-x.continuation_score, -x.streak_count, x.first_seal_time))

        tot_sealed = len(all_stocks)
        tot_broken = dashboard.total_broken_count
        seal_rate = dashboard.market_seal_rate_pct
        total_seal_bn = round(sum(s.seal_funds_cny_mn for s in all_stocks) / 100.0, 2)
        total_turn_bn = round(sum(s.turnover_cny_mn for s in all_stocks) / 100.0, 2)
        cm20_cnt = sum(1 for s in all_stocks if s.limit_pct_rule >= 20)
        st_cnt = sum(1 for s in all_stocks if s.is_st)
        cm10_cnt = max(0, tot_sealed - cm20_cnt - st_cnt)

        # 1. Emotion cycle stage & diagnosis
        emo = dashboard.market_emotion_score
        if emo >= 72:
            stage = "主升亢奋发酵期"
            emo_diag = (
                f"情绪温度 {emo:.0f}℃，封板率达 {seal_rate:.1f}%，最高连板拓展至 {dashboard.max_streak_count} 板，"
                f"全市场买一锁仓封单合计 {total_seal_bn:.2f} 亿元。资金接力意愿极强，核心主线具备强溢价惯性，但需警惕后排跟风缩量加速后的分歧。"
            )
        elif emo >= 55:
            stage = "结构性轮动活跃期"
            emo_diag = (
                f"情绪温度 {emo:.0f}℃，封板率 {seal_rate:.1f}%（封死 {tot_sealed} 只 / 炸板 {tot_broken} 只），"
                f"总封单 {total_seal_bn:.2f} 亿元。市场呈现结构化抱团特征，前排核心板块龙头与良性换手 2 板赚钱效应清晰，中后排跟风易冲高回落。"
            )
        elif emo >= 40:
            stage = "分歧博弈震荡期"
            emo_diag = (
                f"情绪温度 {emo:.0f}℃，炸板家数 {tot_broken} 只（封板率 {seal_rate:.1f}%），多空分歧加剧。"
                f"操作上应严格执行去弱留强，仅聚焦早盘快速封死、封成比充沛的主线前排，坚决规避午后偷袭与高换手烂板。"
            )
        else:
            stage = "退潮高炸板防守期"
            emo_diag = (
                f"情绪温度仅 {emo:.0f}℃，封板率低至 {seal_rate:.1f}%，亏钱效应扩散。"
                f"自适应打分模型已自动切换防守门控、上调封单锁筹与早盘定力权重，建议严控仓位，宁缺毋滥。"
            )

        # 2. Streak Ladder Analysis
        by_board: dict[int, list[LimitUpStockItem]] = defaultdict(list)
        for s in all_stocks:
            lvl = min(4, max(1, s.streak_count))
            by_board[lvl].append(s)

        ladder_defs = [
            (4, "4连板及以上 (高标空间龙)"),
            (3, "3连板 (2进3成妖分水岭)"),
            (2, "2连板 (1进2确认接力梯队)"),
            (1, "首板涨停 (新题材发酵底座)"),
        ]
        streak_ladder: list[StreakLadderRow] = []
        for b_num, b_title in ladder_defs:
            grp = by_board.get(b_num, [])
            cnt = len(grp)
            if cnt == 0 and b_num >= 3:
                streak_ladder.append(
                    StreakLadderRow(
                        streak_level=b_title,
                        board_count_num=b_num,
                        stock_count=0,
                        share_pct=0.0,
                        avg_continuation_score=0.0,
                        avg_seal_funds_mn=0.0,
                        avg_turnover_pct=0.0,
                        high_prob_count=0,
                        representative_stocks=[],
                        diagnosis="当前该身位出现断层空缺，资金高度受限或等待中位晋级补位",
                    )
                )
                continue
            if cnt == 0:
                continue
            share = round(cnt / max(1, tot_sealed) * 100.0, 1)
            avg_sc = round(sum(x.continuation_score for x in grp) / cnt, 1)
            avg_sf = round(sum(x.seal_funds_cny_mn for x in grp) / cnt, 1)
            avg_hs = round(sum(x.turnover_rate_pct for x in grp) / cnt, 1)
            hp_c = sum(1 for x in grp if x.tier == ContinuationTier.HIGH_PROB_SURGE)
            reps = [
                f"{x.name}({x.symbol}·{x.sector}·{x.continuation_score:.1f}分)"
                for x in grp[:4]
            ]
            if b_num >= 3:
                diag = f"高标梯队共 {cnt} 只，均分 {avg_sc:.1f}，重点观察换手承接防缩量断层"
            elif b_num == 2:
                diag = f"1进2中坚层 {cnt} 只（极高概率 {hp_c} 只），是次日 2进3 龙头核心选股池"
            else:
                diag = f"首板储备 {cnt} 只（占 {share:.1f}%），优选早盘首封先锋博弈次日 1进2 溢价"
            streak_ladder.append(
                StreakLadderRow(
                    streak_level=b_title,
                    board_count_num=b_num,
                    stock_count=cnt,
                    share_pct=share,
                    avg_continuation_score=avg_sc,
                    avg_seal_funds_mn=avg_sf,
                    avg_turnover_pct=avg_hs,
                    high_prob_count=hp_c,
                    representative_stocks=reps,
                    diagnosis=diag,
                )
            )

        # 3. Mainline Sector Cluster Reviews
        sector_reviews: list[SectorReviewItem] = []
        for sg in dashboard.sectors[:8]:
            dragon = next((s for s in sg.stocks if "空间龙" in s.sector_role), sg.stocks[0])
            vanguard = min(sg.stocks, key=lambda s: s.first_seal_time)
            anchor = max(sg.stocks, key=lambda s: s.float_mkt_cap_bn * 0.4 + s.turnover_cny_mn * 0.6)
            has_multi = sg.max_streak >= 2
            has_cap = anchor.float_mkt_cap_bn >= 150.0
            if sg.sealed_count >= 3 and has_multi and has_cap:
                echelon = "🐉 空间龙+先锋+容量中军齐备"
            elif sg.sealed_count >= 2 and (has_multi or sg.sector_seal_rate_pct >= 70.0):
                echelon = "⚡ 主线集群双核共振"
            elif sg.sealed_count == 1 and sg.broken_count >= 1:
                echelon = "⚠️ 独苗封板·板块分歧较大"
            else:
                echelon = "🌱 局部题材试错发酵"

            if sg.sector_seal_rate_pct >= 75.0 and sg.sealed_count >= 2:
                comment = (
                    f"封板率 {sg.sector_seal_rate_pct:.0f}%、合计封单 {sg.total_seal_funds_mn:.0f} 百万，"
                    f"前排核心 {dragon.name}({dragon.continuation_score:.1f}分) 锁筹有力，次日板块持续性预期强。"
                )
            elif sg.broken_count >= sg.sealed_count and sg.broken_count > 0:
                comment = (
                    f"板块内封死 {sg.sealed_count} 只但炸板 {sg.broken_count} 只，日内兑现分歧明显，"
                    f"仅看前排活口 {dragon.name} 竞价承接，严禁追后排跟风。"
                )
            else:
                comment = (
                    f"板块封板 {sg.sealed_count} 只（最高 {sg.max_streak} 板），均分 {sg.avg_continuation_score:.1f} 分，"
                    f"观察次日能否放量扩散晋级。"
                )

            sector_reviews.append(
                SectorReviewItem(
                    sector=sg.sector,
                    macro_theme=sg.macro_theme,
                    sealed_count=sg.sealed_count,
                    broken_count=sg.broken_count,
                    seal_rate_pct=sg.sector_seal_rate_pct,
                    max_streak=sg.max_streak,
                    total_seal_funds_mn=sg.total_seal_funds_mn,
                    total_turnover_mn=sg.total_turnover_mn,
                    avg_score=sg.avg_continuation_score,
                    dragon_name=f"{dragon.name} ({dragon.zt_stats_label})",
                    vanguard_name=f"{vanguard.name} ({vanguard.first_seal_time[:5]}首封)",
                    anchor_name=f"{anchor.name} ({anchor.float_mkt_cap_bn:.0f}亿市值)",
                    echelon_status=echelon,
                    review_comment=comment,
                )
            )

        # 4. Early Strong vs Divergence Reseal vs Trap Warnings
        early_strong = [
            {
                "symbol": s.symbol,
                "name": s.name,
                "sector": s.sector,
                "zt_stats_label": s.zt_stats_label,
                "first_seal_time": s.first_seal_time,
                "seal_funds_cny_mn": s.seal_funds_cny_mn,
                "seal_to_turnover_pct": s.seal_to_turnover_pct,
                "turnover_rate_pct": s.turnover_rate_pct,
                "continuation_score": s.continuation_score,
                "tier_cn": s.tier_cn,
            }
            for s in all_stocks
            if s.broken_count == 0 and s.first_seal_time <= "10:05:00" and s.continuation_score >= 68.0
        ][:6]

        divergence_reseal = [
            {
                "symbol": s.symbol,
                "name": s.name,
                "sector": s.sector,
                "zt_stats_label": s.zt_stats_label,
                "board_shape": s.board_shape,
                "broken_count": s.broken_count,
                "turnover_rate_pct": s.turnover_rate_pct,
                "seal_funds_cny_mn": s.seal_funds_cny_mn,
                "continuation_score": s.continuation_score,
                "note": f"盘中开板 {s.broken_count} 次换手 {s.turnover_rate_pct:.1f}% 回封，次日看竞价高开弱转强确认",
            }
            for s in all_stocks
            if (s.broken_count >= 1 or s.board_shape == "T字回封板") and s.continuation_score >= 58.0
        ][:6]

        trap_warnings = [
            {
                "symbol": s.symbol,
                "name": s.name,
                "sector": s.sector,
                "board_shape": s.board_shape,
                "first_seal_time": s.first_seal_time,
                "turnover_rate_pct": s.turnover_rate_pct,
                "broken_count": s.broken_count,
                "continuation_score": s.continuation_score,
                "risk_reason": "；".join(s.risk_flags) if s.risk_flags else "封单薄弱或后排跟风，防一日游回落",
            }
            for s in sorted(all_stocks, key=lambda x: x.continuation_score)
            if s.tier == ContinuationTier.TRAP_CAUTION or len(s.risk_flags) >= 2
        ][:6]

        # 5. Historical T+1 Verification Attribution Summary
        t1_summary = self._build_t1_attribution_summary(parquet_df, target_snapshot_id)

        # 6. Actionable Tomorrow Playbook
        top_picks_names = "、".join(
            f"{s.name}({s.symbol}·{s.continuation_score:.1f}分)"
            for s in dashboard.top_candidates[:3]
        ) or "暂无高分标的"
        top_sec_names = "、".join(g.sector for g in dashboard.sectors[:3]) or "暂无集中主线"
        trap_names = "、".join(f"{t['name']}({t['board_shape']})" for t in trap_warnings[:3]) or "尾盘弱封与天量烂板"

        tomorrow_playbook = [
            f"🎯 【核心主线聚焦】优先围绕「{top_sec_names}」前排梯队展开，重点跟踪高分精选池：{top_picks_names}。",
            (
                f"⏱️ 【09:20~09:25 竞价锚点】当前自适应极高概率门槛为 ≥{strategy_state.high_prob_threshold:.1f} 分；"
                "次日竞价若高开 +2.5%~+7.0% 且封单/量比未明显撤单，属标准强更强信号；若核心高标竞价意外水下低开 <-2%，视为情绪不及预期放弃追高。"
            ),
            (
                f"🔄 【换手接力甜点区】策略自校准当前黄金换手带为 {strategy_state.optimal_turnover_low_pct:.1f}%~{strategy_state.optimal_turnover_high_pct:.1f}%，"
                "开盘后前 15 分钟分歧不破分时均价线的换手回封板性价比高于缩量顶一字。"
            ),
            f"🚨 【高危排雷禁区】坚决回避 {trap_names} 等触发风控封顶标的，持仓者若次日早盘不能迅速弱转强应果断兑现控险。",
        ]

        top_pick_headline = (
            f"前排核心：{top_picks_names}"
            if dashboard.top_candidates
            else "当前无满足极高概率门槛标的，防守观望为主"
        )
        headline_verdict = (
            f"【{dashboard.trade_date} 涨停深度复盘】全市场封板 {tot_sealed} 只 / 炸板 {tot_broken} 只（封板率 {seal_rate:.1f}%），"
            f"处于「{stage}（{emo:.0f}℃）」；最高空间 {dashboard.max_streak_count} 连板，"
            f"打分策略运行 {strategy_state.version}（{'本次已根据复盘自动进化校准' if strategy_auto_updated else '自适应参数生效中'}），{top_pick_headline}。"
        )

        report = LimitUpReviewReport(
            generated_at=now_str,
            trade_date=dashboard.trade_date,
            market_session_label=dashboard.market_session_label,
            snapshot_id=target_snapshot_id,
            strategy_version=strategy_state.version,
            strategy_auto_updated=strategy_auto_updated,
            headline_verdict=headline_verdict,
            emotion_score=emo,
            emotion_label=dashboard.market_emotion_label,
            emotion_cycle_stage=stage,
            emotion_diagnosis=emo_diag,
            total_sealed_count=tot_sealed,
            total_broken_count=tot_broken,
            market_seal_rate_pct=seal_rate,
            max_streak_count=dashboard.max_streak_count,
            max_streak_stocks=dashboard.max_streak_stocks,
            total_seal_funds_bn=total_seal_bn,
            total_zt_turnover_bn=total_turn_bn,
            board_10cm_count=cm10_cnt,
            board_20cm_count=cm20_cnt,
            st_sealed_count=st_cnt,
            streak_ladder=streak_ladder,
            sector_reviews=sector_reviews,
            early_strong_boards=early_strong,
            divergence_reseal_boards=divergence_reseal,
            trap_warning_boards=trap_warnings,
            t1_verification_summary=t1_summary,
            adaptive_strategy=strategy_state,
            tomorrow_playbook=tomorrow_playbook,
        )
        md_text = self._render_review_markdown(report)
        report.markdown_report = md_text

        # Persist review report locally (both Markdown & JSON)
        md_file = self.reviews_dir / f"{dashboard.trade_date}_limit_up_review_analysis.md"
        json_file = self.reviews_dir / f"{dashboard.trade_date}_limit_up_review_analysis.json"
        latest_json = self.storage_dir / "latest_review_report.json"

        _atomic_write_text(md_file, md_text)
        report.saved_files = {
            "review_markdown_path": _rel_or_abs(md_file),
            "review_json_path": _rel_or_abs(json_file),
            "strategy_state_path": _rel_or_abs(self.storage_dir / "adaptive_strategy_state.json"),
        }
        serialized = json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2)
        _atomic_write_text(json_file, serialized)
        _atomic_write_text(latest_json, serialized)
        return report

    def load_latest_review_report(self) -> dict[str, Any] | None:
        latest_json = self.storage_dir / "latest_review_report.json"
        if not latest_json.exists():
            return None
        try:
            return json.loads(latest_json.read_text(encoding="utf-8"))
        except Exception:
            return None

    def _build_t1_attribution_summary(
        self, parquet_df: pd.DataFrame | None, target_snapshot_id: str | None
    ) -> dict[str, Any]:
        if parquet_df is None or parquet_df.empty or "next_close_pct" not in parquet_df.columns:
            return {
                "has_verified_data": False,
                "verified_snapshot_count": 0,
                "verified_stock_count": 0,
                "message": "本地暂无已完成次日(T+1)行情核验的历史涨停快照；今日涨停池已自动持久化保存，次日开盘/收盘后点击复盘即可输出实盘胜率归因。",
                "high_prob_stats": {},
                "trap_tier_stats": {},
                "best_hits": [],
                "miss_cases": [],
            }

        v_mask = parquet_df["next_close_pct"].notna()
        if "verify_status" in parquet_df.columns:
            v_mask = v_mask & parquet_df["verify_status"].isin(["VERIFIED_NEXT_DAY", "VERIFIED_T1"])
        v_df = parquet_df[v_mask].copy()
        if v_df.empty:
            return {
                "has_verified_data": False,
                "verified_snapshot_count": 0,
                "verified_stock_count": 0,
                "message": "本地已归档涨停快照处于「待次日开盘验证」或「当日盘中跟踪」状态，待下一交易日行情生成后自动完成 T+1 实盘回测归因。",
                "high_prob_stats": {},
                "trap_tier_stats": {},
                "best_hits": [],
                "miss_cases": [],
            }

        snap_cnt = int(v_df["snapshot_id"].nunique()) if "snapshot_id" in v_df.columns else 1
        sort_cols = [c for c in ("saved_at", "snapshot_id") if c in v_df.columns]
        if sort_cols:
            v_df = v_df.sort_values(sort_cols, ascending=True)
        dedup = v_df.drop_duplicates(subset=["trade_date", "symbol"], keep="last")

        def _tier_metrics(sub: pd.DataFrame) -> dict[str, Any]:
            if sub.empty:
                return {"count": 0}
            o = pd.to_numeric(sub["next_open_pct"], errors="coerce")
            h = pd.to_numeric(sub["next_high_pct"], errors="coerce")
            c = pd.to_numeric(sub["next_close_pct"], errors="coerce")
            win = ((h >= 2.5) | (c > 0.0)).mean() * 100.0
            reseal = (
                sub["hit_next_limit_up"].fillna(False).astype(bool).mean() * 100.0
                if "hit_next_limit_up" in sub.columns
                else 0.0
            )
            return {
                "count": int(len(sub)),
                "win_rate_pct": round(float(win), 1),
                "close_up_rate_pct": round(float((c > 0).mean() * 100.0), 1),
                "re_seal_rate_pct": round(float(reseal), 1),
                "avg_open_pct": round(float(o.mean()), 2),
                "avg_high_pct": round(float(h.mean()), 2),
                "avg_close_pct": round(float(c.mean()), 2),
            }

        hp_stats = _tier_metrics(dedup[dedup["tier"] == "HIGH_PROB_SURGE"])
        good_stats = _tier_metrics(dedup[dedup["tier"] == "GOOD_PREMIUM"])
        trap_sub = dedup[dedup["tier"] == "TRAP_CAUTION"]
        trap_stats = _tier_metrics(trap_sub)
        if not trap_sub.empty:
            c_trap = pd.to_numeric(trap_sub["next_close_pct"], errors="coerce")
            trap_stats["avoid_loss_hit_rate_pct"] = round(float((c_trap <= 0.0).mean() * 100.0), 1)

        dedup_sorted = dedup.sort_values("next_close_pct", ascending=False)
        best_hits = [
            {
                "trade_date": str(r["trade_date"]),
                "symbol": str(r["symbol"]),
                "name": str(r["name"]),
                "sector": str(r["sector"]),
                "continuation_score": round(float(r["continuation_score"]), 1),
                "tier_cn": str(r.get("tier_cn") or r["tier"]),
                "next_open_pct": round(float(r["next_open_pct"]), 2),
                "next_high_pct": round(float(r["next_high_pct"]), 2),
                "next_close_pct": round(float(r["next_close_pct"]), 2),
                "verdict_label": str(r.get("verdict_label") or ""),
            }
            for _, r in dedup_sorted.head(5).iterrows()
        ]

        miss_df = dedup[
            ((dedup["tier"].isin(["HIGH_PROB_SURGE", "GOOD_PREMIUM"])) & (pd.to_numeric(dedup["next_close_pct"], errors="coerce") < -1.0))
            | ((dedup["tier"] == "TRAP_CAUTION") & (pd.to_numeric(dedup["next_close_pct"], errors="coerce") > 3.0))
        ]
        miss_cases = [
            {
                "trade_date": str(r["trade_date"]),
                "symbol": str(r["symbol"]),
                "name": str(r["name"]),
                "sector": str(r["sector"]),
                "continuation_score": round(float(r["continuation_score"]), 1),
                "tier_cn": str(r.get("tier_cn") or r["tier"]),
                "next_close_pct": round(float(r["next_close_pct"]), 2),
                "reflection": (
                    "高分标的次日兑现回落：已反馈至因子IC校准，降低单一过热指标暴露"
                    if str(r["tier"]) != "TRAP_CAUTION"
                    else "低分排雷标的超预期弱转强：多受突发题材消息催化驱动"
                ),
            }
            for _, r in miss_df.head(4).iterrows()
        ]

        hp_close = hp_stats.get("avg_close_pct")
        tr_close = trap_stats.get("avg_close_pct")
        alpha_spread = (
            round(float(hp_close - tr_close), 2)
            if hp_close is not None and tr_close is not None
            else None
        )

        return {
            "has_verified_data": True,
            "verified_snapshot_count": snap_cnt,
            "verified_stock_count": int(len(dedup)),
            "target_snapshot_id": target_snapshot_id,
            "high_vs_trap_close_spread_pct": alpha_spread,
            "high_prob_stats": hp_stats,
            "good_premium_stats": good_stats,
            "trap_tier_stats": trap_stats,
            "best_hits": best_hits,
            "miss_cases": miss_cases,
            "message": (
                f"累计完成 {snap_cnt} 批归档、{len(dedup)} 只涨停股次日真实行情核验："
                f"🔥极高概率组综合胜率 {hp_stats.get('win_rate_pct', '--')}%（次日均收 {hp_stats.get('avg_close_pct', 0.0):+.2f}%），"
                + (f"较⚠️排雷组超额溢价 {alpha_spread:+.2f}%。" if alpha_spread is not None else "高分精选分层区分度显著。")
            ),
        }

    @staticmethod
    def _render_review_markdown(rep: LimitUpReviewReport) -> str:
        lines: list[str] = [
            f"# 📊 A股涨停板深度复盘分析与自适应打分策略进化报告（{rep.trade_date}）",
            "",
            f"- **复盘生成时间**：`{rep.generated_at}` ｜ **交易时段**：{rep.market_session_label}",
            f"- **情绪周期定位**：**{rep.emotion_cycle_stage}**（情绪温度 **{rep.emotion_score:.0f}℃**）",
            f"- **全市场涨停生态**：封死涨停 **{rep.total_sealed_count}** 只（10cm 主板 {rep.board_10cm_count} 只 / 20cm+ 双创北证 {rep.board_20cm_count} 只 / ST {rep.st_sealed_count} 只）｜ 炸板 **{rep.total_broken_count}** 只 ｜ 封板率 **{rep.market_seal_rate_pct:.1f}%**",
            f"- **封单与成交沉淀**：买一排队总封单 **{rep.total_seal_funds_bn:.2f} 亿元** ｜ 涨停池总成交 **{rep.total_zt_turnover_bn:.2f} 亿元** ｜ 最高空间 **{rep.max_streak_count} 连板**",
            f"- **当前生效打分策略版本**：`{rep.strategy_version}`（{rep.adaptive_strategy.active_regime_mode}）",
            "",
            f"> **核心复盘摘要**：{rep.emotion_diagnosis}",
            "",
            "---",
            "",
            "## 一、连板晋级梯队与空间高度复盘",
            "",
            "| 连板梯队身位 | 涨停家数 | 占比 | 梯队续涨均分 | 平均封单(百万) | 平均换手率 | 极高概率数 | 代表标杆个股 | 梯队结构诊断 |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- | :--- |",
        ]
        for row in rep.streak_ladder:
            reps_txt = "、".join(row.representative_stocks) if row.representative_stocks else "--"
            lines.append(
                f"| **{row.streak_level}** | {row.stock_count} | {row.share_pct:.1f}% | "
                f"{row.avg_continuation_score:.1f} | {row.avg_seal_funds_mn:.1f} | {row.avg_turnover_pct:.1f}% | "
                f"{row.high_prob_count} | {reps_txt} | {row.diagnosis} |"
            )

        lines.extend(
            [
                "",
                "## 二、核心主线板块集群与龙头阵眼复盘",
                "",
                "| 细分板块 (大类赛道) | 封板/炸板 | 封板率 | 最高板 | 总封单(百万) | 空间龙 | 首封先锋 | 容量中军 | 梯队阵型 | 板块复盘研判 |",
                "| :--- | :---: | :---: | :---: | :---: | :--- | :--- | :--- | :--- | :--- |",
            ]
        )
        for sr in rep.sector_reviews:
            lines.append(
                f"| **{sr.sector}** ({sr.macro_theme}) | {sr.sealed_count} / {sr.broken_count} | {sr.seal_rate_pct:.1f}% | "
                f"{sr.max_streak}板 | {sr.total_seal_funds_mn:.1f} | {sr.dragon_name} | {sr.vanguard_name} | "
                f"{sr.anchor_name} | {sr.echelon_status} | {sr.review_comment} |"
            )

        lines.extend(["", "## 三、盘口强弱异动与高危一日游排雷复盘", ""])
        if rep.early_strong_boards:
            lines.append("### 1. 早盘硬核铁板标杆（10:05 前一封到底 · 零炸板）")
            for x in rep.early_strong_boards:
                lines.append(
                    f"- **{x['name']} (`{x['symbol']}` · {x['sector']} · {x['zt_stats_label']})**："
                    f"首封 `{x['first_seal_time']}`，封单 {x['seal_funds_cny_mn']:.1f} 百万（封成比 {x['seal_to_turnover_pct']:.1f}%），"
                    f"换手 {x['turnover_rate_pct']:.1f}%，续涨评分 **{x['continuation_score']:.1f} 分**（{x['tier_cn']}）。"
                )
            lines.append("")
        if rep.trap_warning_boards:
            lines.append("### 2. 一日游 / 核按钮高危排雷警示名单")
            for t in rep.trap_warning_boards:
                lines.append(
                    f"- ⚠️ **{t['name']} (`{t['symbol']}` · {t['sector']} · {t['board_shape']})**："
                    f"评分仅 **{t['continuation_score']:.1f} 分**（首封 `{t['first_seal_time']}` / 换手 {t['turnover_rate_pct']:.1f}% / 炸板 {t['broken_count']} 次）—— {t['risk_reason']}。"
                )
            lines.append("")

        lines.extend(["## 四、本地归档 T+1 实盘回测验证与盈亏归因", ""])
        t1 = rep.t1_verification_summary
        lines.append(f"- **验证概览**：{t1.get('message', '')}")
        if t1.get("has_verified_data"):
            hp = t1.get("high_prob_stats") or {}
            tr = t1.get("trap_tier_stats") or {}
            if hp.get("count"):
                lines.append(
                    f"- **🔥极高概率组 ({hp['count']}只)**：实盘综合胜率 **{hp['win_rate_pct']:.1f}%** ｜ "
                    f"次日均开 **{hp['avg_open_pct']:+.2f}%** ｜ 盘中均高 **{hp['avg_high_pct']:+.2f}%** ｜ "
                    f"次日均收 **{hp['avg_close_pct']:+.2f}%** ｜ 连板晋级率 **{hp['re_seal_rate_pct']:.1f}%**"
                )
            if tr.get("count"):
                lines.append(
                    f"- **⚠️排雷警示组 ({tr['count']}只)**：次日均收 **{tr['avg_close_pct']:+.2f}%** ｜ "
                    f"成功规避收跌/零溢价命中率 **{tr.get('avoid_loss_hit_rate_pct', 0.0):.1f}%**"
                )
            if t1.get("best_hits"):
                lines.append("- **历史最佳命中标杆**：" + "；".join(
                    f"{b['name']}({b['trade_date']} 评分{b['continuation_score']} → 次日收{b['next_close_pct']:+.2f}%)"
                    for b in t1["best_hits"][:4]
                ))
        lines.append("")

        lines.extend(
            [
                "## 五、可以自动更新的涨停股打分策略清单与当前自校准参数",
                "",
                f"> **策略进化说明**：{rep.adaptive_strategy.update_summary}",
                "",
                "| 策略代码与名称 | 自动更新类型 | 基准权重 → 当前权重 | 实测有效性 | 当前生效动态参数 | 自动更新校准机制 |",
                "| :--- | :--- | :---: | :--- | :--- | :--- |",
            ]
        )
        for sp in rep.adaptive_strategy.strategies:
            w_col = (
                f"{sp.base_weight_pct:.1f}% → **{sp.current_weight_pct:.1f}%** ({sp.weight_delta_pct:+.1f}%)"
                if sp.base_weight_pct is not None and sp.current_weight_pct is not None
                else "门控阈值动态调节"
            )
            lines.append(
                f"| **{sp.name}** (`{sp.code}`) | {sp.category} | {w_col} | "
                f"{sp.effectiveness_label} | {sp.active_params_text} | {sp.auto_update_logic} |"
            )

        lines.extend(["", "## 六、明日集合竞价与接力实操纪律剧本", ""])
        for item in rep.tomorrow_playbook:
            lines.append(f"- {item}")
        lines.append("")
        return "\n".join(lines)
