from __future__ import annotations

from quant_ah.core.config import AppSettings
from quant_ah.core.models import AssetType, BoardType, MarketType, SecurityInfo


class MarketRuleEngine:
    """Encapsulates A-Share, HKEX H-Share, and A-Share ETF microstructure rules, tick tables, and fees."""

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.a_rules = settings.market_rules.get("A_SHARE", {})
        self.h_rules = settings.market_rules.get("H_SHARE", {})

    def get_tick_size(self, market: MarketType, price: float, asset_type: AssetType = AssetType.STOCK) -> float:
        if asset_type == AssetType.ETF and market == MarketType.A_SHARE:
            return 0.001
        if market == MarketType.A_SHARE:
            return float(self.a_rules.get("tick_size", 0.01))
        spread_table = self.h_rules.get("spread_table", [])
        for row in spread_table:
            if price <= float(row["max_price"]):
                return float(row["tick"])
        return 0.05

    def round_to_tick(self, market: MarketType, price: float, asset_type: AssetType = AssetType.STOCK) -> float:
        tick = self.get_tick_size(market, max(price, 0.001), asset_type=asset_type)
        rounded = round(round(price / tick) * tick, 4)
        return max(tick, rounded)

    def round_security_price(self, sec: SecurityInfo, price: float) -> float:
        return self.round_to_tick(sec.market, price, asset_type=sec.asset_type)

    def estimate_one_way_cost_pct(
        self, market: MarketType, price: float, is_sell: bool, asset_type: AssetType = AssetType.STOCK
    ) -> float:
        """Returns single-side friction percentage (e.g., 0.14 means 0.14%)."""
        if asset_type == AssetType.ETF and market == MarketType.A_SHARE:
            # A-share ETFs are exempt from stamp duty & transfer fees; minimal commission + 1-tick spread
            comm = 0.00006
            tick_slip = 0.001 / max(price, 0.25)
            return (comm + tick_slip * 0.5) * 100.0

        if market == MarketType.A_SHARE:
            fees = self.a_rules.get("fees", {})
            comm = float(fees.get("commission_rate", 0.00015))
            stamp = float(fees.get("stamp_duty_sell", 0.0005)) if is_sell else 0.0
            transfer = float(fees.get("transfer_fee", 0.00001))
            slip = float(fees.get("estimated_slippage_bps", 4.0)) / 10000.0
            return (comm + stamp + transfer + slip) * 100.0

        fees = self.h_rules.get("fees", {})
        comm = float(fees.get("commission_rate", 0.0003))
        stamp = float(fees.get("stamp_duty_sell" if is_sell else "stamp_duty_buy", 0.0010))
        exch = float(fees.get("exchange_trading_fee", 0.0000565))
        levy = float(fees.get("sfc_levy", 0.000027))
        ccass = float(fees.get("ccass_settlement_fee", 0.00002))
        tick = self.get_tick_size(MarketType.H_SHARE, max(price, 0.1))
        spread_slip = (tick * float(fees.get("estimated_slippage_ticks", 1.0))) / max(price, 0.1)
        return (comm + stamp + exch + levy + ccass + spread_slip) * 100.0

    def estimate_round_trip_cost_pct(
        self, market: MarketType, price: float, asset_type: AssetType = AssetType.STOCK
    ) -> float:
        return self.estimate_one_way_cost_pct(market, price, False, asset_type=asset_type) + self.estimate_one_way_cost_pct(
            market, price, True, asset_type=asset_type
        )

    def price_limit_ratio(self, sec: SecurityInfo) -> float | None:
        if sec.market == MarketType.H_SHARE:
            return None
        if sec.is_st or sec.board == BoardType.ST:
            return 0.05
        if sec.board == BoardType.STAR_CHINEXT or sec.symbol.startswith(("300", "301", "688", "588")):
            return 0.20
        return 0.10

    def is_limit_up_locked(self, sec: SecurityInfo, price: float, prev_close: float) -> bool:
        ratio = self.price_limit_ratio(sec)
        if ratio is None or prev_close <= 0:
            return False
        decimals = 3 if sec.asset_type == AssetType.ETF else 2
        limit_price = round(prev_close * (1.0 + ratio), decimals)
        return price >= limit_price - 1e-4

    def is_limit_down_locked(self, sec: SecurityInfo, price: float, prev_close: float) -> bool:
        ratio = self.price_limit_ratio(sec)
        if ratio is None or prev_close <= 0:
            return False
        decimals = 3 if sec.asset_type == AssetType.ETF else 2
        limit_price = round(prev_close * (1.0 - ratio), decimals)
        return price <= limit_price + 1e-4

    def passes_universe_filter(
        self, sec: SecurityInfo, latest_price: float, avg_turnover_20d: float
    ) -> tuple[bool, str]:
        u = self.settings.universe
        if u.exclude_st and (sec.is_st or "ST" in sec.name.upper()):
            return False, "ST/退市风险警示剔除"
        if sec.market == MarketType.A_SHARE:
            if avg_turnover_20d < u.min_a_avg_turnover_cny:
                return False, f"A股20日均成交额不足 {u.min_a_avg_turnover_cny / 1e4:.0f}万"
        else:
            if latest_price < u.min_hk_price_hkd:
                return False, f"港股仙股过滤 (股价 {latest_price:.2f} < {u.min_hk_price_hkd:.2f} HKD)"
            if avg_turnover_20d < u.min_hk_avg_turnover_hkd:
                return False, f"港股流动性不足 (20日均成交 < {u.min_hk_avg_turnover_hkd / 1e4:.0f}万 HKD)"
        return True, "OK"
