from __future__ import annotations

from datetime import date, datetime, time, timedelta
import hashlib
import time as _time
import httpx
import numpy as np
import pandas as pd

from quant_ah.core.calendar import TradingCalendar
from quant_ah.core.models import MarketType, NewsEvent, SecurityInfo
from quant_ah.data.market_provider import MarketDataProvider
from quant_ah.data.universe import SecurityMaster
from quant_ah.hk1347.models import HK1347IntradayPoint


class HK1347RealtimeProvider:
    """Dedicated low-latency data provider exclusively for 01347.HK (Hua Hong Grace / Hua Hong Semiconductor).

    Pulls 0-second real-time HKEX LV1 quotes (`r_hk01347`), 1-minute intraday bars (`minute/query?code=hk01347`),
    paired STAR-Market A-share quotes (`sh688347`), semiconductor peers (`r_hk00981`, `sh588200`, `hkHSI`, `hkHSTECH`),
    and live HKD/CNY FX (`whHKDCNY`). Supports deterministic offline fallback when `prefer_live=False`.
    """

    SYMBOL_H = "01347.HK"
    SYMBOL_A = "688347.SH"

    def __init__(
        self,
        universe: SecurityMaster,
        market_provider: MarketDataProvider,
        calendar: TradingCalendar,
        prefer_live: bool = True,
    ) -> None:
        self.universe = universe
        self.market_provider = market_provider
        self.calendar = calendar
        self.prefer_live = prefer_live
        self._daily_cache: tuple[float, pd.DataFrame, pd.DataFrame] | None = None
        self._news_cache: tuple[float, list[NewsEvent]] | None = None
        self._last_live_bundle: dict | None = None

    def fetch_hk1347_news(self, as_of: datetime, force_refresh: bool = False) -> list[NewsEvent]:
        """Fast single-company news & announcement fetcher exclusively for 01347.HK / 688347.SH."""
        if not self.prefer_live:
            return [
                NewsEvent(
                    event_id=hashlib.md5(f"{as_of.date()}-hk1347-fab".encode()).hexdigest()[:16],
                    published_at=datetime.combine(as_of.date(), time(9, 10, 0)),
                    source="HKEXNEWS",
                    title="华虹半导体(01347.HK)：无锡12英寸特色工艺晶圆厂产能利用率保持高位运行",
                    content="公司功率器件、嵌入式非易失性存储器及模拟电源管理代工订单稳步恢复。",
                    symbols=[self.SYMBOL_H, self.SYMBOL_A],
                )
            ]

        now_mono = _time.monotonic()
        if not force_refresh and self._news_cache is not None and (now_mono - self._news_cache[0]) < 180.0:
            return [ev for ev in self._news_cache[1] if ev.published_at <= as_of]

        events: list[NewsEvent] = []
        cutoff_recent = as_of - timedelta(days=14)
        try:
            import akshare as ak  # type: ignore

            df = ak.stock_news_em(symbol="688347")
            if df is not None and not df.empty:
                for _, row in df.head(8).iterrows():
                    raw_ts = str(row.get("发布时间", "") or "").strip()
                    try:
                        pub_dt = datetime.fromisoformat(raw_ts)
                    except ValueError:
                        continue
                    if pub_dt < cutoff_recent or pub_dt > as_of:
                        continue
                    title = str(row.get("新闻标题", "") or "").strip()
                    content = str(row.get("新闻内容", "") or "").strip()
                    src = str(row.get("文章来源", "EASTMONEY") or "EASTMONEY").strip()
                    if not title:
                        continue
                    events.append(
                        NewsEvent(
                            event_id=hashlib.md5(f"hk1347-{raw_ts}-{title[:24]}".encode()).hexdigest()[:16],
                            published_at=pub_dt,
                            source=src,
                            title=title,
                            content=content,
                            symbols=[self.SYMBOL_H, self.SYMBOL_A],
                        )
                    )
        except Exception:
            pass

        self._news_cache = (now_mono, events)
        return events

    def get_hk_session_status(self, as_of: datetime) -> tuple[str, str]:
        sched = self.calendar.get_review_schedule(as_of.date())
        if not sched.hk_open:
            return "CLOSED", "港股休市 · 展示最新收盘与下一交易日预案点位"

        t = as_of.time()
        if t < time(9, 0):
            return "PRE_MARKET", "港股盘前待开市 (09:00 竞价 / 09:30 连续交易)"
        if time(9, 0) <= t < time(9, 30):
            return "PRE_OPEN_AUCTION", "港股开市前竞价时段 (09:00-09:30)"
        if time(9, 30) <= t < time(12, 0):
            return "MORNING_SESSION", "港股早盘连续交易中 (实时 0 延迟刷新)"
        if sched.hk_half_day:
            if time(12, 0) <= t <= time(12, 10):
                return "CLOSING_AUCTION", "港股半日市收市竞价时段 (CAS)"
            return "CLOSED", "港股半日市已收盘 · 展示收盘锁定点位"
        if time(12, 0) <= t < time(13, 0):
            return "LUNCH_BREAK", "港股午间休市 (13:00 午盘复牌)"
        if time(13, 0) <= t < time(16, 0):
            return "AFTERNOON_SESSION", "港股午盘连续交易中 (实时 0 延迟刷新)"
        if time(16, 0) <= t <= time(16, 10):
            return "CLOSING_AUCTION", "港股收市竞价时段 (16:00-16:10 CAS)"
        return "CLOSED", "港股今日已收盘 · 展示收盘价与次日预案点位"

    @staticmethod
    def _http_get(url: str, *, headers: dict[str, str], timeout: float) -> httpx.Response:
        """Calls httpx.get (preserving test monkeypatches) with trust_env=False fallback for IPv6 NO_PROXY."""
        try:
            return httpx.get(url, headers=headers, timeout=timeout)
        except httpx.InvalidURL:
            with httpx.Client(trust_env=False, timeout=timeout, headers=headers) as cli:
                return cli.get(url)

    def _try_backup_ifzq_hk1347_parts(self, headers: dict[str, str]) -> list[str] | None:
        """Backup live quote channel via Tencent minute/query CDN when qt.gtimg.cn hiccups."""
        try:
            r = self._http_get(
                "https://web.ifzq.gtimg.cn/appstock/app/minute/query?code=hk01347",
                headers=headers,
                timeout=4.5,
            )
            if r.status_code == 200:
                qt_arr = (
                    r.json()
                    .get("data", {})
                    .get("hk01347", {})
                    .get("qt", {})
                    .get("hk01347")
                )
                if isinstance(qt_arr, list) and self._valid_quote([str(x) for x in qt_arr]):
                    return [str(x) for x in qt_arr]
        except Exception:
            pass
        return None

    def _return_cached_live_or_offline(self, as_of: datetime) -> dict:
        """Prevents transient network timeouts from dropping live ~78 HKD price to 25.95 synthetic."""
        if self._last_live_bundle is not None:
            cached = {
                k: (dict(v) if isinstance(v, dict) else v)
                for k, v in self._last_live_bundle.items()
            }
            cached["hk1347"]["data_mode"] = "LIVE_HKEX_CACHED_LAST"
            return cached
        return self._build_offline_bundle(as_of, fallback=True)

    def fetch_live_bundle(self, as_of: datetime) -> dict:
        """Fetches real-time 0-delay 01347.HK tick + peer quotes + FX with retry & last-good cache."""
        if not self.prefer_live:
            return self._build_offline_bundle(as_of)

        query_codes = "r_hk01347,hk01347,sh688347,r_hk00981,hk00981,sh588200,hkHSI,hkHSTECH,whHKDCNY"
        headers = {
            "Referer": "https://gu.qq.com/",
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
        }
        raw_map: dict[str, list[str]] = {}
        for _attempt in range(2):
            try:
                resp = self._http_get(f"https://qt.gtimg.cn/q={query_codes}", headers=headers, timeout=5.0)
                if resp.status_code == 200 and "~" in resp.text:
                    for line in resp.text.strip().splitlines():
                        if "=" not in line or "~" not in line:
                            continue
                        lhs, rhs = line.split("=", 1)
                        key = lhs.strip().removeprefix("v_")
                        parts = rhs.strip('";').split("~")
                        if len(parts) >= 10:
                            raw_map[key] = parts
                    if self._valid_quote(raw_map.get("r_hk01347")) or self._valid_quote(raw_map.get("hk01347")):
                        break
            except Exception:
                continue

        hk_parts = (
            raw_map.get("r_hk01347")
            if self._valid_quote(raw_map.get("r_hk01347"))
            else raw_map.get("hk01347")
        )
        is_zero_delay = "r_hk01347" in raw_map and hk_parts is raw_map.get("r_hk01347")

        if not hk_parts or not self._valid_quote(hk_parts):
            hk_parts = self._try_backup_ifzq_hk1347_parts(headers)
            is_zero_delay = False

        if not hk_parts or not self._valid_quote(hk_parts):
            return self._return_cached_live_or_offline(as_of)

        try:
            hk_quote = self._parse_hk1347_parts(
                hk_parts,
                data_mode="LIVE_HKEX_LV1_REALTIME" if is_zero_delay else "LIVE_HKEX_SNAPSHOT",
            )

            fx = 0.8515
            fx_parts = raw_map.get("whHKDCNY")
            if fx_parts and len(fx_parts) > 3 and fx_parts[3]:
                try:
                    fx_val = float(fx_parts[3])
                    if 0.70 < fx_val < 1.15:
                        fx = fx_val
                except ValueError:
                    pass

            a_quote = self._parse_simple_quote(raw_map.get("sh688347"), is_a_share=True)
            smic_parts = (
                raw_map.get("r_hk00981")
                if self._valid_quote(raw_map.get("r_hk00981"))
                else raw_map.get("hk00981")
            )
            smic_quote = self._parse_simple_quote(smic_parts, is_a_share=False)
            etf_quote = self._parse_simple_quote(raw_map.get("sh588200"), is_a_share=True)
            hsi_quote = self._parse_simple_quote(raw_map.get("hkHSI"), is_a_share=False)
            hstech_quote = self._parse_simple_quote(raw_map.get("hkHSTECH"), is_a_share=False)

            live_bundle = {
                "hk1347": hk_quote,
                "fx_hkd_cny": fx,
                "a688347": a_quote,
                "smic_h": smic_quote,
                "chip_etf": etf_quote,
                "hsi": hsi_quote,
                "hstech": hstech_quote,
            }
            self._last_live_bundle = {
                k: (dict(v) if isinstance(v, dict) else v)
                for k, v in live_bundle.items()
            }
            return live_bundle
        except Exception:
            return self._return_cached_live_or_offline(as_of)

    def fetch_intraday_minutes(self, quote_snap: dict) -> list[HK1347IntradayPoint]:
        """Fetches 1-minute real-time intraday curve (`HH:MM`, price, cumulative VWAP, minute volume)."""
        if self.prefer_live:
            headers = {
                "Referer": "https://gu.qq.com/",
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
            }
            try:
                resp = self._http_get(
                    "https://web.ifzq.gtimg.cn/appstock/app/minute/query?code=hk01347",
                    headers=headers,
                    timeout=5.5,
                )
                if resp.status_code == 200:
                    rows = (
                        resp.json()
                        .get("data", {})
                        .get("hk01347", {})
                        .get("data", {})
                        .get("data", [])
                    )
                    if rows:
                        pts: list[HK1347IntradayPoint] = []
                        prev_cum_vol = 0.0
                        for row in rows:
                            tokens = str(row).strip().split()
                            if len(tokens) < 4:
                                continue
                            hhmm_raw = tokens[0].zfill(4)
                            hhmm = f"{hhmm_raw[:2]}:{hhmm_raw[2:]}"
                            px = float(tokens[1])
                            cum_vol = float(tokens[2])
                            cum_amt = float(tokens[3])
                            min_vol = max(0.0, cum_vol - prev_cum_vol)
                            prev_cum_vol = cum_vol
                            vwap = cum_amt / cum_vol if cum_vol > 0 else px
                            pts.append(
                                HK1347IntradayPoint(
                                    time=hhmm,
                                    price=round(px, 3),
                                    vwap=round(vwap, 3),
                                    volume_shares=round(min_vol, 0),
                                )
                            )
                        if pts:
                            # Align final tick with 0-delay LV1 price if newer
                            live_last = float(quote_snap.get("last", pts[-1].price))
                            live_vwap = float(quote_snap.get("vwap", pts[-1].vwap))
                            qt_str = str(quote_snap.get("quote_time", ""))
                            if ":" in qt_str:
                                time_part = qt_str.split()[-1][:5]
                                if len(time_part) == 5 and time_part > pts[-1].time:
                                    pts.append(
                                        HK1347IntradayPoint(
                                            time=time_part,
                                            price=round(live_last, 3),
                                            vwap=round(live_vwap, 3),
                                            volume_shares=0.0,
                                        )
                                    )
                                else:
                                    pts[-1] = HK1347IntradayPoint(
                                        time=pts[-1].time,
                                        price=round(live_last, 3),
                                        vwap=round(live_vwap, 3),
                                        volume_shares=pts[-1].volume_shares,
                                    )
                            return pts
            except Exception:
                pass

        return self._generate_synthetic_intraday(quote_snap)

    def fetch_pair_daily_history(
        self,
        end_date: date,
        hk_rt: dict,
        a_rt: dict | None,
        lookback_days: int = 120,
        force_refresh: bool = False,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Fetches QFQ daily history ONLY for 01347.HK and 688347.SH (avoids scanning all 66 stocks)."""
        sec_h = self.universe.get(self.SYMBOL_H)
        sec_a = self.universe.get(self.SYMBOL_A)
        assert sec_h is not None and sec_a is not None

        now_mono = _time.monotonic()
        if (
            self.prefer_live
            and not force_refresh
            and self._daily_cache is not None
            and (now_mono - self._daily_cache[0]) < 60.0
        ):
            base_h, base_a = self._daily_cache[1], self._daily_cache[2]
            return (
                self.market_provider._apply_realtime_overlay(base_h, sec_h, end_date, hk_rt),
                self.market_provider._apply_realtime_overlay(base_a, sec_a, end_date, a_rt),
            )

        if self.prefer_live:
            headers = {
                "Referer": "https://gu.qq.com/",
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
            }
            df_h = None
            df_a = None
            try:
                with httpx.Client(trust_env=False, timeout=8.0, headers=headers) as client:
                    df_h = self.market_provider._try_fetch_tencent_daily(
                        sec_h, end_date, lookback_days, client=client
                    )
                    df_a = self.market_provider._try_fetch_tencent_daily(
                        sec_a, end_date, lookback_days, client=client
                    )
            except Exception:
                df_h = None
                df_a = None
            if df_h is not None and len(df_h) >= 30 and df_a is not None and len(df_a) >= 30:
                self._daily_cache = (now_mono, df_h, df_a)
                return (
                    self.market_provider._apply_realtime_overlay(df_h, sec_h, end_date, hk_rt),
                    self.market_provider._apply_realtime_overlay(df_a, sec_a, end_date, a_rt),
                )
            if self._daily_cache is not None:
                # Reuse last known good real QFQ history on transient HTTP hiccups
                base_h, base_a = self._daily_cache[1], self._daily_cache[2]
                return (
                    self.market_provider._apply_realtime_overlay(base_h, sec_h, end_date, hk_rt),
                    self.market_provider._apply_realtime_overlay(base_a, sec_a, end_date, a_rt),
                )

        dates = pd.bdate_range(end=end_date, periods=lookback_days)
        syn_h = self.market_provider._generate_realistic_series(sec_h, dates, seed=1347)
        syn_a = self.market_provider._generate_realistic_series(sec_a, dates, seed=688347)
        return (
            self.market_provider._apply_realtime_overlay(syn_h, sec_h, end_date, hk_rt),
            self.market_provider._apply_realtime_overlay(syn_a, sec_a, end_date, a_rt),
        )

    @staticmethod
    def _valid_quote(parts: list[str] | None) -> bool:
        if not parts or len(parts) < 35 or not parts[3]:
            return False
        try:
            return float(parts[3]) > 0
        except ValueError:
            return False

    @staticmethod
    def _safe_float(parts: list[str], idx: int, default: float = 0.0) -> float:
        if idx >= len(parts) or not parts[idx]:
            return default
        try:
            return float(parts[idx])
        except ValueError:
            return default

    def _parse_hk1347_parts(self, p: list[str], data_mode: str) -> dict:
        last_p = self._safe_float(p, 3)
        prev_c = self._safe_float(p, 4, last_p) or last_p
        open_p = self._safe_float(p, 5, last_p) or last_p
        vol_shares = self._safe_float(p, 6, 0.0)
        bid1 = self._safe_float(p, 9, last_p) or last_p
        ask1 = self._safe_float(p, 19, last_p) or last_p
        high_p = max(self._safe_float(p, 33, last_p) or last_p, open_p, last_p)
        low_raw = self._safe_float(p, 34, last_p)
        low_p = min(low_raw if low_raw > 0 else last_p, open_p, last_p)
        turnover_hkd = self._safe_float(p, 37, 0.0)
        chg = self._safe_float(p, 31, last_p - prev_c)
        pct_chg = self._safe_float(p, 32, ((last_p - prev_c) / max(prev_c, 0.01)) * 100.0)
        amp_pct = self._safe_float(p, 43, ((high_p - low_p) / max(prev_c, 0.01)) * 100.0)
        mkt_cap_yi = self._safe_float(p, 45, 0.0) or self._safe_float(p, 44, 0.0)
        high_52w = self._safe_float(p, 48, 0.0)
        low_52w = self._safe_float(p, 49, 0.0)
        turn_rate = self._safe_float(p, 58, 0.0)
        feed_vwap = self._safe_float(p, 73, 0.0)

        calc_vwap = (
            turnover_hkd / vol_shares
            if (vol_shares > 0 and turnover_hkd > 0 and low_p * 0.9 <= (turnover_hkd / vol_shares) <= high_p * 1.1)
            else 0.0
        )
        vwap_val = (
            feed_vwap
            if (low_p * 0.92 <= feed_vwap <= high_p * 1.08)
            else (calc_vwap if calc_vwap > 0 else (open_p + high_p + low_p + 2.0 * last_p) / 5.0)
        )
        eng_name = p[46].strip() if len(p) > 46 and p[46].strip() else "HUA HONG GRACE"
        qt_ts = p[30].strip() if len(p) > 30 and p[30].strip() else datetime.now().strftime("%Y/%m/%d %H:%M:%S")

        return {
            "symbol": self.SYMBOL_H,
            "name": "华虹宏力 (华虹半导体)",
            "english_name": eng_name,
            "last": round(last_p, 3),
            "prev_close": round(prev_c, 3),
            "open": round(open_p, 3),
            "high": round(high_p, 3),
            "low": round(low_p, 3),
            "vwap": round(vwap_val, 3),
            "bid1": round(bid1, 3),
            "ask1": round(ask1, 3),
            "change": round(chg, 3),
            "pct_chg": round(pct_chg, 2),
            "amplitude_pct": round(amp_pct, 2),
            "volume": round(vol_shares, 0),
            "turnover": round(turnover_hkd, 2),
            "turnover_rate_pct": round(turn_rate, 2),
            "market_cap_yi_hkd": round(mkt_cap_yi, 2) if mkt_cap_yi > 0 else None,
            "high_52w": round(high_52w, 2) if high_52w > 0 else None,
            "low_52w": round(low_52w, 2) if low_52w > 0 else None,
            "quote_time": qt_ts,
            "data_mode": data_mode,
        }

    def _parse_simple_quote(self, p: list[str] | None, is_a_share: bool) -> dict | None:
        if not self._valid_quote(p):
            return None
        assert p is not None
        last_p = self._safe_float(p, 3)
        prev_c = self._safe_float(p, 4, last_p) or last_p
        open_p = self._safe_float(p, 5, last_p) or last_p
        high_p = max(self._safe_float(p, 33, last_p) or last_p, open_p, last_p)
        low_raw = self._safe_float(p, 34, last_p)
        low_p = min(low_raw if low_raw > 0 else last_p, open_p, last_p)
        raw_vol = self._safe_float(p, 6, 0.0)
        raw_amt = self._safe_float(p, 37, 0.0)
        vol = raw_vol * 100.0 if is_a_share else raw_vol
        amt = raw_amt * 10000.0 if is_a_share else raw_amt
        pct = self._safe_float(p, 32, ((last_p - prev_c) / max(prev_c, 0.01)) * 100.0)
        vwap = amt / vol if (vol > 0 and amt > 0) else (open_p + high_p + low_p + 2.0 * last_p) / 5.0
        return {
            "last": round(last_p, 3),
            "prev_close": round(prev_c, 3),
            "open": round(open_p, 3),
            "high": round(high_p, 3),
            "low": round(low_p, 3),
            "volume": round(vol, 0),
            "turnover": round(amt, 2),
            "vwap": round(vwap, 3),
            "pct_chg": round(pct, 2),
            "quote_time": p[30].strip() if len(p) > 30 else "",
        }

    def _build_offline_bundle(self, as_of: datetime, fallback: bool = False) -> dict:
        sec_h = self.universe.get(self.SYMBOL_H)
        sec_a = self.universe.get(self.SYMBOL_A)
        assert sec_h is not None and sec_a is not None

        dates = pd.bdate_range(end=as_of.date(), periods=60)
        df_h = self.market_provider._generate_realistic_series(sec_h, dates, seed=1347)
        df_a = self.market_provider._generate_realistic_series(sec_a, dates, seed=688347)
        rh = df_h.iloc[-1]
        ra = df_a.iloc[-1]

        last_h = float(rh["close"])
        prev_h = float(rh["prev_close"])
        high_h = float(rh["high"])
        low_h = float(rh["low"])
        open_h = float(rh["open"])
        vwap_h = float(rh["vwap"])
        pct_h = round(((last_h - prev_h) / max(prev_h, 0.01)) * 100.0, 2)

        last_a = float(ra["close"])
        prev_a = float(ra["prev_close"])
        pct_a = round(((last_a - prev_a) / max(prev_a, 0.01)) * 100.0, 2)

        return {
            "hk1347": {
                "symbol": self.SYMBOL_H,
                "name": "华虹宏力 (华虹半导体)",
                "english_name": "HUA HONG GRACE",
                "last": round(last_h, 3),
                "prev_close": round(prev_h, 3),
                "open": round(open_h, 3),
                "high": round(high_h, 3),
                "low": round(low_h, 3),
                "vwap": round(vwap_h, 3),
                "bid1": round(last_h - 0.05, 3),
                "ask1": round(last_h, 3),
                "change": round(last_h - prev_h, 3),
                "pct_chg": pct_h,
                "amplitude_pct": round(((high_h - low_h) / max(prev_h, 0.01)) * 100.0, 2),
                "volume": float(rh["volume"]),
                "turnover": float(rh["turnover"]),
                "turnover_rate_pct": 2.35,
                "market_cap_yi_hkd": 1345.0,
                "high_52w": round(float(df_h["high"].max()) * 1.12, 2),
                "low_52w": round(float(df_h["low"].min()) * 0.88, 2),
                "quote_time": as_of.strftime("%Y/%m/%d %H:%M:%S"),
                "data_mode": "OFFLINE_FALLBACK" if fallback else "OFFLINE_SYNTHETIC",
            },
            "fx_hkd_cny": 0.9180,
            "a688347": {
                "last": round(last_a, 2),
                "prev_close": round(prev_a, 2),
                "open": round(float(ra["open"]), 2),
                "high": round(float(ra["high"]), 2),
                "low": round(float(ra["low"]), 2),
                "volume": float(ra["volume"]),
                "turnover": float(ra["turnover"]),
                "vwap": round(float(ra["vwap"]), 2),
                "pct_chg": pct_a,
                "quote_time": as_of.strftime("%Y%m%d%H%M%S"),
            },
            "smic_h": {"last": 51.80, "pct_chg": 0.95},
            "chip_etf": {"last": 1.625, "pct_chg": 1.24},
            "hsi": {"last": 22480.0, "pct_chg": 0.76},
            "hstech": {"last": 3530.0, "pct_chg": 1.18},
        }

    @staticmethod
    def _generate_synthetic_intraday(quote_snap: dict) -> list[HK1347IntradayPoint]:
        open_p = float(quote_snap["open"])
        high_p = float(quote_snap["high"])
        low_p = float(quote_snap["low"])
        last_p = float(quote_snap["last"])
        total_vol = max(float(quote_snap.get("volume", 1.8e7)), 1e6)

        slots: list[str] = []
        for h in range(9, 12):
            start_m = 30 if h == 9 else 0
            for m in range(start_m, 60, 5):
                slots.append(f"{h:02d}:{m:02d}")
        for h in range(13, 16):
            for m in range(0, 60, 5):
                slots.append(f"{h:02d}:{m:02d}")
        slots.append("16:00")

        n = len(slots)
        rng = np.random.default_rng(134701)
        t_space = np.linspace(0.0, 1.0, n)
        wave = np.sin(t_space * np.pi * 2.2) * (high_p - low_p) * 0.28
        noise = rng.normal(0.0, max((high_p - low_p) * 0.05, 0.04), size=n)
        raw_path = open_p + (last_p - open_p) * t_space + wave + noise
        raw_path[0] = open_p
        raw_path[-1] = last_p
        raw_path = np.clip(raw_path, low_p, high_p)

        per_vol = total_vol / n
        cum_vol = 0.0
        cum_amt = 0.0
        pts: list[HK1347IntradayPoint] = []
        for idx, slot in enumerate(slots):
            px = float(raw_path[idx])
            v = per_vol * (1.45 if idx < 6 or idx > n - 6 else 0.9)
            cum_vol += v
            cum_amt += px * v
            pts.append(
                HK1347IntradayPoint(
                    time=slot,
                    price=round(px, 3),
                    vwap=round(cum_amt / max(cum_vol, 1.0), 3),
                    volume_shares=round(v, 0),
                )
            )
        return pts
