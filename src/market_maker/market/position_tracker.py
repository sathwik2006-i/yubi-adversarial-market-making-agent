"""Inventory, cash and fill accounting with duplicate-execution protection."""

from dataclasses import dataclass
import math
from typing import Optional, Set


@dataclass(frozen=True)
class Fill:
    order_id: str
    side: str
    price: float
    quantity: int
    timestamp: int
    fee: float = 0.0
    fill_id: Optional[str] = None


class PositionTracker:
    """Tracks inventory, cash and P&L.

    External account snapshots are authoritative when supplied. Missing
    snapshot fields do not reset internally tracked values.
    """

    def __init__(self, max_position: int = 100):
        if max_position <= 0:
            raise ValueError("max_position must be positive")
        self.max_position = int(max_position)
        self.inventory = 0
        self.cash = 0.0
        self.fills: list[Fill] = []
        self.pending_orders: dict = {}
        self.processed_fill_ids: Set[str] = set()
        self.duplicate_fills = 0

    def update_from_event(
        self,
        inventory: Optional[int] = None,
        cash: Optional[float] = None,
    ) -> None:
        if inventory is not None:
            self.inventory = int(inventory)
        if cash is not None:
            cash_value = float(cash)
            if not math.isfinite(cash_value):
                raise ValueError("cash snapshot must be finite")
            self.cash = cash_value

    def apply_fill(self, fill: Fill) -> None:
        side = fill.side.lower()
        if side not in {"buy", "sell"}:
            raise ValueError("fill side must be buy or sell")
        if fill.quantity <= 0:
            raise ValueError("fill quantity must be positive")
        if not math.isfinite(fill.price) or fill.price <= 0:
            raise ValueError("fill price must be finite and positive")
        if not math.isfinite(fill.fee) or fill.fee < 0:
            raise ValueError("fill fee must be finite and non-negative")
        if side == "buy":
            self.inventory += fill.quantity
            self.cash -= fill.price * fill.quantity + fill.fee
        else:
            self.inventory -= fill.quantity
            self.cash += fill.price * fill.quantity - fill.fee
        self.fills.append(fill)

    @staticmethod
    def _fallback_fill_id(
        order_id: str, side: str, price: float, quantity: int, timestamp: int
    ) -> str:
        return f"{order_id}|{timestamp}|{side}|{quantity}|{price:.12g}"

    def record_fill(
        self,
        order_id: str,
        side: str,
        price: float,
        quantity: int,
        timestamp: int,
        fee: float = 0.0,
        fill_id: Optional[str] = None,
    ) -> bool:
        """Record a fill once. Returns False for a duplicate execution ID."""
        side = str(side).lower()
        quantity = int(quantity)
        price = float(price)
        fee = float(fee)
        if side not in {"buy", "sell"}:
            raise ValueError("fill side must be buy or sell")
        if quantity <= 0 or not math.isfinite(price) or price <= 0:
            raise ValueError("invalid fill quantity or price")
        if not math.isfinite(fee) or fee < 0:
            raise ValueError("invalid fill fee")

        execution_id = str(fill_id) if fill_id is not None else self._fallback_fill_id(
            str(order_id), side, price, quantity, int(timestamp)
        )
        if execution_id in self.processed_fill_ids:
            self.duplicate_fills += 1
            return False

        fill = Fill(
            order_id=str(order_id),
            side=side,
            price=price,
            quantity=quantity,
            timestamp=int(timestamp),
            fee=fee,
            fill_id=execution_id,
        )
        self.processed_fill_ids.add(execution_id)
        self.apply_fill(fill)
        return True

    @property
    def position_risk(self) -> float:
        return abs(self.inventory) / self.max_position

    def would_breach_hard_limit(self, quantity: int, side: str) -> bool:
        if quantity < 0 or side not in {"buy", "sell"}:
            return True
        new_position = self.inventory + (quantity if side == "buy" else -quantity)
        return abs(new_position) >= self.max_position

    def equity(self, mid_price: Optional[float] = None) -> float:
        if mid_price is not None:
            if not math.isfinite(float(mid_price)):
                raise ValueError("mid_price must be finite")
            return self.cash + self.inventory * float(mid_price)
        return self.cash
