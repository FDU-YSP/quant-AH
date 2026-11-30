from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
import time as _time
import httpx
import numpy as np
import pandas as pd

from quant_ah.core.models import AssetType
from quant_ah.us_market.models import USIndexItem, USSecurityInfo
from quant_ah.us_market.universe import USSecurityMaster


US_SYNTHETIC_ANCHORS: dict[str, tuple[float, float, float, float]] = {
    # (base_price_usd, daily_drift, avg_turnover_usd, mkt_cap_usd_bn)
    "NVDA": (148.0, 0.0028, 2.6e10, 3620.0),
    "AVGO": (305.0, 0.0024, 6.8e9, 1420.0),
    "AMD": (165.0, 0.0020, 7.2e9, 270.0),
    "TSM": (195.0, 0.0022, 3.4e9, 1010.0),
    "ASML": (740.0, 0.0014, 1.5e9, 295.0),
    "MU": (112.0, 0.0025, 3.1e9, 128.0),
    "AAPL": (235.0, 0.0015, 1.1e10, 3550.0),
    "MSFT": (435.0, 0.0014, 8.5e9, 3240.0),
    "GOOGL": (182.0, 0.0016, 5.4e9, 2230.0),
    "AMZN": (212.0, 0.0021, 9.1e9, 2240.0),
    "META": (595.0, 0.0023, 7.8e9, 1510.0),
    "CRM": (325.0, 0.0015, 2.1e9, 310.0),
    "ORCL": (185.0, 0.0019, 2.4e9, 510.0),
    "PLTR": (66.0, 0.0032, 4.5e9, 150.0),
    "TSLA": (345.0, 0.0026, 2.4e10, 1110.0),
    "UBER": (74.0, 0.0012, 1.6e9, 156.0),
    "JPM": (245.0, 0.0016, 2.8e9, 690.0),
    "GS": (595.0, 0.0018, 1.5e9, 188.0),
    "V": (312.0, 0.0012, 1.9e9, 610.0),
    "COIN": (298.0, 0.0027, 4.2e9, 75.0),
    "LLY": (795.0, 0.0011, 3.3e9, 755.0),
    "UNH": (585.0, -0.0008, 2.2e9, 538.0),
    "ISRG": (535.0, 0.0017, 1.1e9, 190.0),
    "ABBV": (182.0, -0.0010, 1.4e9, 321.0),
    "COST": (965.0, 0.0016, 1.9e9, 428.0),
    "WMT": (92.0, 0.0018, 1.8e9, 740.0),
    "NFLX": (895.0, 0.0022, 2.9e9, 384.0),
    "DIS": (116.0, 0.0011, 1.3e9, 211.0),
    "XOM": (118.0, -0.0006, 2.1e9, 520.0),
    "CVX": (162.0, -0.0004, 1.4e9, 292.0),
    "GE": (182.0, 0.0019, 1.3e9, 198.0),
    "CAT": (402.0, 0.0015, 1.2e9, 194.0),
    "BABA": (88.5, 0.0018, 2.2e9, 212.0),
    "PDD": (116.0, 0.0014, 1.8e9, 161.0),
    "JD": (35.8, 0.0016, 8.5e8, 55.0),
    "BIDU": (86.4, -0.0012, 6.2e8, 30.5),
    "LI": (23.6, 0.0013, 4.8e8, 25.0),
    "NIO": (4.65, -0.0018, 3.9e8, 9.8),
    "SPY": (598.0, 0.0011, 2.8e10, 620.0),
    "QQQ": (512.0, 0.0015, 2.1e10, 315.0),
    "SOXX": (232.0, 0.0020, 1.9e9, 15.0),
    "XLK": (236.0, 0.0016, 1.6e9, 72.0),
    "XLF": (50.8, 0.0013, 1.8e9, 48.0),
    "KWEB": (30.4, 0.0014, 9.5e8, 6.8),
}

SYNTHETIC_HK_QUOTES: dict[str, tuple[float, float]] = {
    "09988.HK": (85.20, 1.85),   # BABA 1:8 -> implied ~ 86.4 HKD
    "09618.HK": (138.60, 1.42),  # JD   1:2 -> implied ~ 139.8 HKD
    "09888.HK": (83.90, -0.65),  # BIDU 1:8
    "02015.HK": (91.40, 1.15),   # LI   1:2
    "09866.HK": (36.10, -1.20),  # NIO  1:1
}


class USMarketDataProvider:
    """Dedicated real-time & forward-adjusted daily K-line data provider for US Equities, US Indices, FX & HK ADR pairs."""

    def __init__(self, universe: USSecurityMaster, prefer_live: bool = True) -> None:
        self.universe = universe
        self.prefer_live = prefer_live
        self._usd_cny = 7.1850
        self._usd_hkd = 7.7850
        self.last_data_source = "OFFLINE_SYNTHETIC" if not prefer_live else "INITIALIZING"
        self._snapshot_cache: tuple[float, dict] | None = None
        self._hist_cache: dict[tuple[date, int], tuple[float, pd.DataFrame]] = {}

    def fetch_live_snapshot(self, force: bool = False) -> dict:
        """Batch-fetches US stocks, US ETFs, 4 major US indices, USD/CNY & USD/HKD FX, and paired HK quotes in 1 HTTP call."""
        if not self.prefer_live:
            return self._build_synthetic_snapshot()

        now_m = _time.monotonic()
        if not force and self._snapshot_cache and (now_m - self._snapshot_cache[0]) < 15.0:
            return self._snapshot_cache[1]

        secs = self.universe.all()
        us_codes = [f"us{s.symbol}" for s in secs]
        hk_codes = [
            f"hk{s.hk_paired_symbol.split('.')[0].zfill(5)}"
            for s in self.universe.adr_hk_pairs()
            if s.hk_paired_symbol
        ]
        idx_codes = ["usINX", "usIXIC", "usNDX", "usDJI", "whUSDCNY", "whUSDHKD"]
        full_query = ",".join(us_codes + idx_codes + hk_codes)

        sec_by_qcode = {f"us{s.symbol}": s for s in secs}
        hk_sym_by_qcode = {
            f"hk{s.hk_paired_symbol.split('.')[0].zfill(5)}": s.hk_paired_symbol
            for s in self.universe.adr_hk_pairs()
            if s.hk_paired_symbol
        }

        us_quotes: dict[str, dict] = {}
        hk_quotes: dict[str, dict] = {}
        indices: dict[str, USIndexItem] = {}

        try:
            resp = httpx.get(f"https://qt.gtimg.cn/q={full_query}", timeout=7.0)
            if resp.status_code != 200:
                return self._build_synthetic_snapshot()

            for line in resp.text.strip().splitlines():
                if "=" not in line or "~" not in line:
                    continue
                lhs, rhs = line.split("=", 1)
                qcode = lhs.strip().removeprefix("v_")
                p = rhs.strip('";').split("~")
                if len(p) < 6:
                    continue

                if qcode == "whUSDCNY" and p[3]:
                    val = float(p[3])
                    if 5.5 < val < 8.8:
                        self._usd_cny = val
                    continue
                if qcode == "whUSDHKD" and p[3]:
                    val = float(p[3])
                    if 7.65 < val < 7.95:
                        self._usd_hkd = val
                    continue

                if qcode in ("usINX", "usIXIC", "usNDX", "usDJI") and len(p) > 32 and p[3]:
                    idx_names = {
                        "usINX": ("SPX", "标普500"),
                        "usIXIC": ("IXIC", "纳斯达克"),
                        "usNDX": ("NDX", "纳指100"),
                        "usDJI": ("DJI", "道琼斯"),
                    }
                    short_c, cn_n = idx_names[qcode]
                    indices[short_c] = USIndexItem(
                        code=short_c,
                        name=cn_n,
                        last=round(float(p[3]), 2),
                        change=round(float(p[31]) if p[31] else 0.0, 2),
                        pct_chg=round(float(p[32]) if p[32] else 0.0, 2),
                    )
                    continue

                if qcode in hk_sym_by_qcode and len(p) > 32 and p[3]:
                    hk_sym = hk_sym_by_qcode[qcode]
                    last_hk = float(p[3])
                    prev_hk = float(p[4]) if p[4] else last_hk
                    pct_hk = float(p[32]) if p[32] else ((last_hk - prev_hk) / max(prev_hk, 0.01) * 100.0)
                    hk_quotes[hk_sym] = {
                        "symbol": hk_sym,
                        "last": round(last_hk, 2),
                        "prev_close": round(prev_hk, 2),
                        "pct_chg": round(pct_hk, 2),
                    }
                    continue

                sec = sec_by_qcode.get(qcode)
                if sec is not None and len(p) >= 38 and p[3]:
                    last_p = float(p[3])
                    prev_c = float(p[4]) if p[4] else last_p
                    open_p = float(p[5]) if p[5] and float(p[5]) > 0 else last_p
                    vol_sh = float(p[6]) if p[6] else 0.0
                    high_p = float(p[33]) if p[33] and float(p[33]) > 0 else max(open_p, last_p)
                    low_p = float(p[34]) if p[34] and float(p[34]) > 0 else min(open_p, last_p)
                    turn_usd = float(p[37]) if p[37] else (vol_sh * last_p)
                    pct_chg = float(p[32]) if p[32] else ((last_p - prev_c) / max(prev_c, 0.01) * 100.0)
                    quote_ts = str(p[30]).strip()
                    kline_code = str(p[2]).strip() or sec.tencent_kline_code

                    mkt_cap_bn: float | None = None
                    if len(p) > 45 and p[45]:
                        try:
                            # Tencent p[45] for US stocks is in 亿 USD -> divide by 10 for 十亿 USD ($Bn)
                            mkt_cap_bn = round(float(p[45]) / 10.0, 2)
                        except ValueError:
                            mkt_cap_bn = None

                    vwap_val = (
                        turn_usd / vol_sh
                        if (vol_sh > 0 and turn_usd > 0 and low_p * 0.9 <= (turn_usd / vol_sh) <= high_p * 1.1)
                        else (open_p + high_p + low_p + 2.0 * last_p) / 5.0
                    )
                    us_quotes[sec.symbol] = {
                        "symbol": sec.symbol,
                        "kline_code": kline_code,
                        "name": sec.name,
                        "exchange": sec.exchange,
                        "last": round(last_p, 4 if last_p < 1.0 else 2),
                        "prev_close": round(prev_c, 4 if prev_c < 1.0 else 2),
                        "open": round(open_p, 4 if open_p < 1.0 else 2),
                        "high": round(high_p, 4 if high_p < 1.0 else 2),
                        "low": round(low_p, 4 if low_p < 1.0 else 2),
                        "volume": round(vol_sh, 0),
                        "turnover": round(turn_usd, 2),
                        "vwap": round(vwap_val, 4 if last_p < 1.0 else 2),
                        "pct_chg": round(pct_chg, 2),
                        "market_cap_usd_bn": mkt_cap_bn,
                        "quote_time": quote_ts,
                    }
        except Exception:
            return self._build_synthetic_snapshot()

        if not us_quotes:
            return self._build_synthetic_snapshot()

        self.last_data_source = f"LIVE_REALTIME ({len(us_quotes)} 只美股/ETF实时连接)"
        snap = {
            "us_quotes": us_quotes,
            "hk_quotes": hk_quotes,
            "indices": self._ensure_indices(indices),
            "usd_cny": round(self._usd_cny, 4),
            "usd_hkd": round(self._usd_hkd, 4),
        }
        self._snapshot_cache = (now_m, snap)
        return snap

    @staticmethod
    def _ensure_indices(indices: dict[str, USIndexItem]) -> dict[str, USIndexItem]:
        defaults = {
            "SPX": USIndexItem(code="SPX", name="标普500", last=6012.45, change=48.20, pct_chg=0.81),
            "IXIC": USIndexItem(code="IXIC", name="纳斯达克", last=19285.60, change=215.40, pct_chg=1.13),
            "NDX": USIndexItem(code="NDX", name="纳指100", last=21140.80, change=258.10, pct_chg=1.24),
            "DJI": USIndexItem(code="DJI", name="道琼斯", last=44720.30, change=195.50, pct_chg=0.44),
        }
        for k, v in defaults.items():
            indices.setdefault(k, v)
        return indices

    def fetch_daily_history(
        self, end_date: date | None = None, lookback_days: int = 90, force: bool = False
    ) -> pd.DataFrame:
        d = end_date or date.today()
        secs = self.universe.all()
        dates = pd.bdate_range(end=d, periods=lookback_days)

        if self.prefer_live:
            cache_key = (d, lookback_days)
            now_m = _time.monotonic()
            cached = self._hist_cache.get(cache_key)
            snap = self.fetch_live_snapshot(force=force)
            rt_quotes = snap.get("us_quotes", {})

            if not force and cached and (now_m - cached[0]) < 120.0:
                return cached[1]

            frames: list[pd.DataFrame] = []
            headers = {
                "Referer": "https://gu.qq.com/",
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
            }
            with httpx.Client(timeout=8.0, headers=headers) as client:
                def _load_one(sec: USSecurityInfo) -> tuple[USSecurityInfo, pd.DataFrame | None]:
                    q = rt_quotes.get(sec.symbol)
                    kcode = q["kline_code"] if (q and q.get("kline_code")) else sec.tencent_kline_code
                    df_live = self._try_fetch_us_kline(sec, kcode, d, lookback_days, q, client)
                    return sec, df_live

                with ThreadPoolExecutor(max_workers=10) as pool:
                    for idx, (sec, df_live) in enumerate(pool.map(_load_one, secs)):
                        if df_live is not None and len(df_live) >= 28:
                            frames.append(df_live)
                        else:
                            frames.append(self._generate_synthetic_series(sec, dates, seed=3000 + idx * 41))

            out_df = pd.concat(frames, ignore_index=True)
            self._hist_cache[cache_key] = (now_m, out_df)
            return out_df

        frames_syn = [
            self._generate_synthetic_series(sec, dates, seed=3000 + idx * 41)
            for idx, sec in enumerate(secs)
        ]
        return pd.concat(frames_syn, ignore_index=True)

    def _try_fetch_us_kline(
        self,
        sec: USSecurityInfo,
        kline_code: str,
        end_date: date,
        lookback_days: int,
        rt_quote: dict | None,
        client: httpx.Client,
    ) -> pd.DataFrame | None:
        param_code = f"us{kline_code}"
        urls = (
            f"https://web.ifzq.gtimg.cn/appstock/app/usfqkline/get?param={param_code},day,,,{lookback_days + 10},qfq",
            f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={param_code},day,,,{lookback_days + 10},qfq",
        )
        for url in urls:
            try:
                resp = client.get(url)
                if resp.status_code != 200:
                    continue
                payload = resp.json().get("data", {}).get(param_code, {})
                rows = payload.get("qfqday") or payload.get("day") or []
                if not rows:
                    continue

                parsed = []
                for r in rows:
                    if len(r) < 6:
                        continue
                    bar_dt = pd.to_datetime(r[0])
                    if bar_dt.date() > end_date:
                        continue
                    op, cl, hi, lo, vol = float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])
                    vwap = (op + hi + lo + 2.0 * cl) / 5.0
                    turn = float(r[8]) if (len(r) > 8 and str(r[8]).replace(".", "", 1).isdigit() and float(r[8]) > 0) else (vol * vwap)
                    parsed.append(
                        {
                            "symbol": sec.symbol,
                            "timestamp": bar_dt,
                            "open": op,
                            "high": hi,
                            "low": lo,
                            "close": cl,
                            "volume": vol,
                            "turnover": turn,
                            "vwap": vwap,
                        }
                    )
                if not parsed:
                    continue

                df = pd.DataFrame(parsed).sort_values("timestamp").reset_index(drop=True)
                if rt_quote and rt_quote.get("last", 0) > 0:
                    qt_str = str(rt_quote.get("quote_time", ""))[:10]
                    try:
                        qt_date = date.fromisoformat(qt_str)
                    except ValueError:
                        qt_date = df["timestamp"].iloc[-1].date()

                    if qt_date <= end_date:
                        last_dt = df["timestamp"].iloc[-1].date()
                        if last_dt == qt_date:
                            idx_last = df.index[-1]
                            df.loc[idx_last, "open"] = rt_quote["open"]
                            df.loc[idx_last, "high"] = max(float(df.loc[idx_last, "high"]), rt_quote["high"])
                            df.loc[idx_last, "low"] = min(float(df.loc[idx_last, "low"]), rt_quote["low"])
                            df.loc[idx_last, "close"] = rt_quote["last"]
                            if rt_quote["volume"] > 0:
                                df.loc[idx_last, "volume"] = rt_quote["volume"]
                            if rt_quote["turnover"] > 0:
                                df.loc[idx_last, "turnover"] = rt_quote["turnover"]
                            df.loc[idx_last, "vwap"] = rt_quote["vwap"]
                        elif last_dt < qt_date:
                            df = pd.concat(
                                [
                                    df,
                                    pd.DataFrame(
                                        [
                                            {
                                                "symbol": sec.symbol,
                                                "timestamp": pd.Timestamp(qt_date),
                                                "open": rt_quote["open"],
                                                "high": rt_quote["high"],
                                                "low": rt_quote["low"],
                                                "close": rt_quote["last"],
                                                "volume": rt_quote["volume"],
                                                "turnover": rt_quote["turnover"],
                                                "vwap": rt_quote["vwap"],
                                            }
                                        ]
                                    ),
                                ],
                                ignore_index=True,
                            )

                df["prev_close"] = df["close"].shift(1).bfill()
                df["southbound_net_inflow"] = 0.0
                return df.tail(lookback_days).reset_index(drop=True)
            except Exception:
                continue
        return None

    def _build_synthetic_snapshot(self) -> dict:
        dates = pd.bdate_range(end=date.today(), periods=40)
        us_quotes: dict[str, dict] = {}
        for idx, sec in enumerate(self.universe.all()):
            df = self._generate_synthetic_series(sec, dates, seed=3000 + idx * 41)
            r = df.iloc[-1]
            lc, pc = float(r["close"]), float(r["prev_close"])
            anchor = US_SYNTHETIC_ANCHORS.get(sec.symbol, (120.0, 0.001, 1.2e9, 100.0))
            us_quotes[sec.symbol] = {
                "symbol": sec.symbol,
                "kline_code": sec.tencent_kline_code,
                "name": sec.name,
                "exchange": sec.exchange,
                "last": round(lc, 2),
                "prev_close": round(pc, 2),
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "volume": float(r["volume"]),
                "turnover": float(r["turnover"]),
                "vwap": float(r["vwap"]),
                "pct_chg": round(((lc - pc) / max(pc, 0.01)) * 100.0, 2),
                "market_cap_usd_bn": anchor[3],
                "quote_time": str(r["timestamp"])[:10],
            }
        hk_quotes = {
            sym: {"symbol": sym, "last": px, "prev_close": round(px / (1.0 + chg / 100.0), 2), "pct_chg": chg}
            for sym, (px, chg) in SYNTHETIC_HK_QUOTES.items()
        }
        return {
            "us_quotes": us_quotes,
            "hk_quotes": hk_quotes,
            "indices": self._ensure_indices({}),
            "usd_cny": 7.1850,
            "usd_hkd": 7.7850,
        }

    def _generate_synthetic_series(
        self, sec: USSecurityInfo, dates: pd.DatetimeIndex, seed: int
    ) -> pd.DataFrame:
        rng = np.random.default_rng(seed)
        default_anchor = (150.0, 0.0012, 1.5e9, 120.0)
        base_px, drift, base_turn, _ = US_SYNTHETIC_ANCHORS.get(sec.symbol, default_anchor)
        n = len(dates)

        mkt_rng = np.random.default_rng(88)
        sp_shocks = mkt_rng.normal(0.0006, 0.0095, size=n)
        vol_scale = 0.009 if sec.asset_type == AssetType.ETF else 0.015
        idio = rng.normal(drift, vol_scale, size=n)
        rets = 0.55 * sp_shocks + 0.45 * idio

        if sec.symbol in ("NVDA", "AVGO", "PLTR", "META", "TSLA", "BABA", "SOXX", "QQQ"):
            rets[-6:-1] = np.array([0.005, -0.002, 0.007, 0.004, 0.008])
            rets[-1] = 0.034
        elif sec.symbol in ("UNH", "XOM", "BIDU"):
            rets[-3:] = np.array([-0.016, -0.022, -0.038])

        closes = base_px * np.cumprod(1.0 + rets)
        prev_closes = np.roll(closes, 1)
        prev_closes[0] = closes[0] / (1.0 + rets[0])

        spread = np.abs(rng.normal(0.013, 0.004, size=n))
        opens = prev_closes * (1.0 + rng.normal(0.0004, 0.004, size=n))
        highs = np.maximum(opens, closes) * (1.0 + spread * 0.62)
        lows = np.minimum(opens, closes) * (1.0 - spread * 0.55)

        vol_mult = np.ones(n) + np.abs(rng.normal(0.0, 0.24, size=n))
        if sec.symbol in ("NVDA", "AVGO", "PLTR", "TSLA", "BABA"):
            vol_mult[-1] = 2.15

        turnovers = base_turn * vol_mult
        volumes = turnovers / np.maximum(closes, 0.1)
        vwaps = (opens + highs + lows + 2.0 * closes) / 5.0

        return pd.DataFrame(
            {
                "symbol": sec.symbol,
                "timestamp": dates,
                "open": np.round(opens, 3),
                "high": np.round(highs, 3),
                "low": np.round(lows, 3),
                "close": np.round(closes, 3),
                "prev_close": np.round(prev_closes, 3),
                "volume": np.round(volumes, 0),
                "turnover": np.round(turnovers, 2),
                "vwap": np.round(vwaps, 3),
                "southbound_net_inflow": np.zeros(n),
            }
        )
