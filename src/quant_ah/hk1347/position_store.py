from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import uuid

from quant_ah.core.config import DATA_DIR
from quant_ah.hk1347.models import HK1347PositionConfig


class HK1347PositionStore:
    """Persistent atomic store for the user's current 01347.HK holding cost price and share count."""

    LOT_SIZE = 1000

    def __init__(self, storage_path: Path | None = None) -> None:
        self.storage_path = storage_path or (DATA_DIR / "hk1347_position.json")

    def get(self) -> HK1347PositionConfig:
        if not self.storage_path.exists():
            return HK1347PositionConfig()
        try:
            raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
            cfg = HK1347PositionConfig.model_validate(raw)
            if cfg.cost_price is not None and cfg.cost_price <= 0:
                cfg.cost_price = None
            if cfg.shares <= 0:
                cfg.shares = self.LOT_SIZE
            return cfg
        except Exception:
            return HK1347PositionConfig()

    def _atomic_save(self, cfg: HK1347PositionConfig) -> HK1347PositionConfig:
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.storage_path.with_name(
            f".{self.storage_path.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp.json"
        )
        try:
            tmp.write_text(
                json.dumps(cfg.model_dump(mode="json"), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            tmp.replace(self.storage_path)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        return cfg

    def update(
        self,
        cost_price: float | None,
        shares: int | None = None,
        note: str = "",
    ) -> HK1347PositionConfig:
        cur = self.get()
        clean_cost = round(float(cost_price), 3) if (cost_price is not None and cost_price > 0) else None
        clean_shares = int(shares) if (shares is not None and shares > 0) else (cur.shares or self.LOT_SIZE)
        cfg = HK1347PositionConfig(
            cost_price=clean_cost,
            shares=clean_shares,
            updated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            note=note.strip(),
        )
        return self._atomic_save(cfg)

    def clear(self) -> HK1347PositionConfig:
        cfg = HK1347PositionConfig(
            cost_price=None,
            shares=self.LOT_SIZE,
            updated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            note="已清空持仓（空仓模式）",
        )
        return self._atomic_save(cfg)

    def apply_trade(
        self,
        side: str,
        trade_price: float,
        trade_shares: int = 1000,
        one_way_fee_pct: float = 0.14,
    ) -> HK1347PositionConfig:
        """Adjusts average cost price and share count after a BUY (add/open) or SELL (trim/T+0) execution."""
        direction = side.strip().upper()
        if direction not in ("BUY", "SELL"):
            raise ValueError("交易方向必须为 BUY 或 SELL")
        if trade_price <= 0:
            raise ValueError("成交价必须大于 0")
        if trade_shares <= 0:
            raise ValueError("成交股数必须大于 0")

        cur = self.get()
        fee_mult_buy = 1.0 + max(0.0, one_way_fee_pct) / 100.0
        fee_mult_sell = 1.0 - max(0.0, one_way_fee_pct) / 100.0

        if direction == "BUY":
            eff_buy_px = trade_price * fee_mult_buy
            if cur.cost_price is None or cur.cost_price <= 0 or cur.shares <= 0:
                new_shares = int(trade_shares)
                new_cost = round(eff_buy_px, 3)
                note = f"新建仓买入 {trade_shares:,} 股 @ {trade_price:.2f} HKD（含单边税费）"
            else:
                new_shares = int(cur.shares + trade_shares)
                new_cost = round(
                    (cur.cost_price * cur.shares + eff_buy_px * trade_shares) / new_shares,
                    3,
                )
                note = f"加仓买入 {trade_shares:,} 股 @ {trade_price:.2f} HKD → 新均价 {new_cost:.3f}"
            return self.update(cost_price=new_cost, shares=new_shares, note=note)

        # SELL
        if cur.cost_price is None or cur.cost_price <= 0 or cur.shares <= 0:
            raise ValueError("当前未设置持仓成本，无法执行卖出减仓摊薄计算")

        remaining = int(cur.shares - trade_shares)
        if remaining <= 0:
            return self.clear()

        net_sell_proceeds = trade_price * fee_mult_sell * trade_shares
        remaining_cost_total = cur.cost_price * cur.shares - net_sell_proceeds
        # Allow very low diluted cost (floor at 0.01 HKD so cost_price > 0 stays in position mode)
        new_cost = round(max(0.01, remaining_cost_total / remaining), 3)
        note = f"卖出减仓/做T {trade_shares:,} 股 @ {trade_price:.2f} HKD → 摊薄后新均价 {new_cost:.3f}"
        return self.update(cost_price=new_cost, shares=remaining, note=note)
