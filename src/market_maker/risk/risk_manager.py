"""Risk management and circuit breakers."""

from typing import Optional, Tuple
from dataclasses import dataclass


@dataclass
class RiskState:
    """Current risk state."""
    inventory: int
    cash: float
    equity: float
    is_safe: bool
    reason: str = ""


class RiskManager:
    """Manages pre-trade risk controls and circuit breakers."""

    def __init__(self, max_inventory: int, soft_limit: int, max_order_size: int):
        self.max_inventory = max_inventory
        self.soft_limit = soft_limit
        self.max_order_size = max_order_size
        self.session_loss_limit = -0.1  # 10% loss limit
        self.initial_cash = 0.0
        self.session_pnl: float = 0.0

    def initialize(self, initial_cash: float) -> None:
        """Set initial cash for drawdown calculation."""
        self.initial_cash = initial_cash

    def check_quote(self, bid_price: Optional[float], bid_size: Optional[int],
                    ask_price: Optional[float], ask_size: Optional[int],
                    inventory: int, mid_price: Optional[float]) -> Tuple[bool, str]:
        """
        Pre-trade risk check for quotes.
        Returns (is_valid, reason).
        """
        # Check inventory limits
        if bid_size and inventory + bid_size >= self.max_inventory:
            return False, "Hard inventory limit on bid side"
        if ask_size and inventory - ask_size <= -self.max_inventory:
            return False, "Hard inventory limit on ask side"

        # Soft limit - reduce exposure
        if inventory >= self.soft_limit:
            # Prefer selling, limit buying
            if bid_size and bid_size > self.max_order_size // 2:
                return False, "Soft inventory limit - bid size too large"
        elif inventory <= -self.soft_limit:
            if ask_size and ask_size > self.max_order_size // 2:
                return False, "Soft inventory limit - ask size too large"

        # Price sanity check
        if mid_price:
            if bid_price and ask_price:
                spread = ask_price - bid_price
                max_spread = mid_price * 0.1  # 10% max spread
                if spread > max_spread:
                    return False, "Spread too wide"

                # Bid/ask ordering
                if bid_price >= ask_price:
                    return False, "Bid >= Ask"

        return True, ""

    def check_order(self, side: str, price: float, size: int,
                    inventory: int, mid_price: Optional[float]) -> Tuple[bool, str]:
        """
        Check if a specific order is allowed.
        Returns (is_valid, reason).
        """
        # Size check
        if size > self.max_order_size:
            return False, f"Order size {size} exceeds max {self.max_order_size}"

        # Inventory check
        new_inventory = inventory + (size if side == "buy" else -size)
        if abs(new_inventory) >= self.max_inventory:
            return False, "Order would breach hard inventory limit"

        # Price check
        if mid_price:
            max_deviation = mid_price * 0.5  # 50% price deviation limit
            if abs(price - mid_price) > max_deviation:
                return False, "Price deviation too large"

        return True, ""

    def session_drawdown_check(self, current_equity: float) -> bool:
        """Check if session drawdown limit breached."""
        if self.initial_cash <= 0:
            return False

        drawdown = (current_equity - self.initial_cash) / self.initial_cash
        return drawdown < self.session_loss_limit

    def emergency_state(self, inventory: int, cash: float,
                       mid_price: Optional[float]) -> RiskState:
        """Get current risk state."""
        equity = cash + (inventory * mid_price if mid_price else 0)
        is_safe = abs(inventory) < self.max_inventory * 0.9

        return RiskState(
            inventory=inventory,
            cash=cash,
            equity=equity,
            is_safe=is_safe,
        )