from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

from quant_ah.core.config import AppSettings


class USMarketRuleEngine:
    """Dedicated US Equity microstructure engine: Reg NMS tick sizes, SEC/FINRA fees, T+0/PDT rules, and ET DST sessions."""

    ET_TZ = ZoneInfo("America/New_York")
    BJ_TZ = ZoneInfo("Asia/Shanghai")

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.us_rules = settings.market_rules.get("US_STOCK", {})

    def get_tick_size(self, price: float) -> float:
        """Reg NMS Rule 612: $0.01 for stocks >= $1.00, $0.0001 for sub-dollar stocks."""
        if price < 1.0:
            return float(self.us_rules.get("sub_dollar_tick_size", 0.0001))
        return float(self.us_rules.get("tick_size", 0.01))

    def round_price(self, price: float) -> float:
        tick = self.get_tick_size(max(price, 0.0001))
        decimals = 4 if tick < 0.01 else 2
        rounded = round(round(price / tick) * tick, decimals)
        return max(tick, rounded)

    def estimate_one_way_cost_pct(self, price: float, is_sell: bool) -> float:
        """Estimates single-side friction percentage for liquid US equities/ETFs."""
        fees = self.us_rules.get("fees", {})
        comm = float(fees.get("commission_rate", 0.00012))
        sec_fee = float(fees.get("sec_regulatory_fee_sell", 0.0000278)) if is_sell else 0.0
        taf_per_share = float(fees.get("finra_taf_per_share_sell", 0.000166)) if is_sell else 0.0
        taf_pct = taf_per_share / max(price, 1.0)
        tick = self.get_tick_size(max(price, 0.5))
        slip_ticks = float(fees.get("estimated_slippage_ticks", 1.0)) * 0.5
        spread_slip = (tick * slip_ticks) / max(price, 0.5)
        return (comm + sec_fee + taf_pct + spread_slip) * 100.0

    def estimate_round_trip_cost_bps(self, price: float) -> float:
        rt_pct = self.estimate_one_way_cost_pct(price, False) + self.estimate_one_way_cost_pct(price, True)
        return round(rt_pct * 100.0, 2)

    def get_session_status(self, now: datetime | None = None) -> tuple[str, str, str]:
        """Returns (session_code, session_status_cn, dst_mode_cn) aware of US Eastern Daylight/Standard Time."""
        ref = now or datetime.now(tz=self.BJ_TZ)
        if ref.tzinfo is None:
            ref = ref.replace(tzinfo=self.BJ_TZ)
        et_now = ref.astimezone(self.ET_TZ)
        is_dst = bool(et_now.dst())
        dst_cn = (
            "美东夏令时 EDT · 盘中 21:30-04:00"
            if is_dst
            else "美东冬令时 EST · 盘中 22:30-05:00"
        )

        # Weekend check in US Eastern Time
        if et_now.weekday() >= 5:
            return "CLOSED", f"休市周末 ({et_now.strftime('%m-%d %H:%M')} ET)", dst_cn

        t = et_now.time()
        if time(4, 0) <= t < time(9, 30):
            return "PRE_MARKET", f"🌅 美股盘前交易中 ({et_now.strftime('%H:%M')} ET)", dst_cn
        if time(9, 30) <= t < time(16, 0):
            return "REGULAR", f"🟢 美股盘中连续交易 ({et_now.strftime('%H:%M')} ET)", dst_cn
        if time(16, 0) <= t < time(20, 0):
            return "AFTER_HOURS", f"🌙 美股盘后交易中 ({et_now.strftime('%H:%M')} ET)", dst_cn
        return "CLOSED", f"⏸️ 美股夜盘休市 ({et_now.strftime('%H:%M')} ET)", dst_cn
