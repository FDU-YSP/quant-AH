from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import chinese_calendar


# Common HK-specific public holidays / half-day eves (month, day) approximations & overrides
HK_FIXED_HOLIDAYS = {
    (1, 1),    # New Year's Day
    (7, 1),    # HKSAR Establishment Day
    (10, 1),   # National Day
    (12, 25),  # Christmas Day
    (12, 26),  # Boxing Day
}

# Known HK movable holidays for 2025-2027 (Good Friday, Easter Monday, Buddha's Birthday, Chung Yeung, etc.)
HK_SPECIFIC_HOLIDAY_DATES = {
    date(2026, 4, 3),
    date(2026, 4, 6),
    date(2026, 4, 7),
    date(2026, 5, 25),
    date(2026, 6, 19),
    date(2026, 9, 26),
    date(2026, 10, 19),
}

HK_HALF_DAY_EVES = {
    (12, 24),  # Christmas Eve
    (12, 31),  # New Year's Eve
}


@dataclass(frozen=True)
class DailyReviewSchedule:
    trade_date: date
    a_open: bool
    hk_open: bool
    hk_half_day: bool
    should_run_review: bool
    scenario: str
    stage1_a_snapshot_time: str | None
    final_review_trigger_time: str | None


class TradingCalendar:
    """Dual-market (A-Share + HKEX H-Share) calendar & dynamic Close+30min review scheduler."""

    def __init__(self, post_market_delay_minutes: int = 30) -> None:
        self.delay_minutes = post_market_delay_minutes

    def is_a_share_open(self, d: date) -> bool:
        if d.weekday() >= 5:
            return False
        try:
            # Mainland stock exchanges do NOT trade on weekend make-up workdays, and close on legal holidays
            return not chinese_calendar.is_holiday(d)
        except NotImplementedError:
            # Fallback if chinese_calendar year table hasn't covered far-future year
            return d.weekday() < 5 and (d.month, d.day) not in {(1, 1), (5, 1), (10, 1), (10, 2), (10, 3)}

    def is_hk_share_open(self, d: date) -> bool:
        if d.weekday() >= 5:
            return False
        if (d.month, d.day) in HK_FIXED_HOLIDAYS or d in HK_SPECIFIC_HOLIDAY_DATES:
            return False
        return True

    def is_hk_half_day(self, d: date) -> bool:
        if not self.is_hk_share_open(d):
            return False
        return (d.month, d.day) in HK_HALF_DAY_EVES

    def _add_delay(self, hhmm: str) -> str:
        hh, mm = map(int, hhmm.split(":"))
        dt = datetime(2026, 1, 1, hh, mm) + timedelta(minutes=self.delay_minutes)
        return dt.strftime("%H:%M")

    def get_review_schedule(self, d: date) -> DailyReviewSchedule:
        a_open = self.is_a_share_open(d)
        hk_open = self.is_hk_share_open(d)
        hk_half = self.is_hk_half_day(d)

        if not a_open and not hk_open:
            return DailyReviewSchedule(
                trade_date=d,
                a_open=False,
                hk_open=False,
                hk_half_day=False,
                should_run_review=False,
                scenario="HOLIDAY_CLOSED",
                stage1_a_snapshot_time=None,
                final_review_trigger_time=None,
            )

        if a_open and hk_open:
            if hk_half:
                # Rare case: A-share full day (15:00) + HK half day (12:10) -> max close is 15:00 -> 15:30
                return DailyReviewSchedule(
                    trade_date=d,
                    a_open=True,
                    hk_open=True,
                    hk_half_day=True,
                    should_run_review=True,
                    scenario="JOINT_HK_HALF_DAY",
                    stage1_a_snapshot_time=self._add_delay("15:00"),
                    final_review_trigger_time=self._add_delay("15:00"),
                )
            return DailyReviewSchedule(
                trade_date=d,
                a_open=True,
                hk_open=True,
                hk_half_day=False,
                should_run_review=True,
                scenario="JOINT_TRADING_DAY",
                stage1_a_snapshot_time=self._add_delay("15:00"),   # 15:30
                final_review_trigger_time=self._add_delay("16:10"),  # 16:40 (after HK 16:00-16:10 CAS)
            )

        if a_open and not hk_open:
            return DailyReviewSchedule(
                trade_date=d,
                a_open=True,
                hk_open=False,
                hk_half_day=False,
                should_run_review=True,
                scenario="A_SHARE_ONLY",
                stage1_a_snapshot_time=self._add_delay("15:00"),
                final_review_trigger_time=self._add_delay("15:00"),  # 15:30
            )

        # HK open only (Mainland holiday)
        close_str = "12:10" if hk_half else "16:10"
        return DailyReviewSchedule(
            trade_date=d,
            a_open=False,
            hk_open=True,
            hk_half_day=hk_half,
            should_run_review=True,
            scenario="HK_HALF_DAY_ONLY" if hk_half else "HK_FULL_DAY_ONLY",
            stage1_a_snapshot_time=None,
            final_review_trigger_time=self._add_delay(close_str),  # 12:40 or 16:40
        )

    def previous_trading_day(self, d: date) -> date:
        cur = d - timedelta(days=1)
        while not (self.is_a_share_open(cur) or self.is_hk_share_open(cur)):
            cur -= timedelta(days=1)
        return cur
