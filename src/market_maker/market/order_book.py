"""Order book management."""

from typing import List, Optional
from pydantic import BaseModel


class BookLevel(BaseModel):
    """Order book level."""
    price: float
    size: int


class OrderBook:
    """Manages order book state."""

    def __init__(self, max_levels: int = 10):
        self.max_levels = max_levels
        self.bids: List[BookLevel] = []
        self.asks: List[BookLevel] = []
        self.last_update: int = 0

    def update(self, bids: List[dict], asks: List[dict], timestamp: int) -> None:
        """Update book from level data."""
        self.bids = [BookLevel(price=b["price"], size=b["size"]) for b in bids[:self.max_levels]]
        self.asks = [BookLevel(price=a["price"], size=a["size"]) for a in asks[:self.max_levels]]
        self.last_update = timestamp

    @property
    def best_bid(self) -> Optional[BookLevel]:
        """Get best bid level."""
        return self.bids[0] if self.bids else None

    @property
    def best_ask(self) -> Optional[BookLevel]:
        """Get best ask level."""
        return self.asks[0] if self.asks else None

    @property
    def mid_price(self) -> Optional[float]:
        """Calculate mid price."""
        if self.best_bid and self.best_ask:
            return (self.best_bid.price + self.best_ask.price) / 2
        return None

    @property
    def bid_ask_spread(self) -> Optional[float]:
        """Calculate spread."""
        if self.best_bid and self.best_ask:
            return self.best_ask.price - self.best_bid.price
        return None

    def is_valid(self) -> bool:
        """Check if book state is valid (bid < ask)."""
        if self.best_bid and self.best_ask:
            return self.best_bid.price < self.best_ask.price
        return True  # Empty book is valid

    def total_bid_size(self) -> int:
        """Sum total bid size."""
        return sum(b.size for b in self.bids)

    def total_ask_size(self) -> int:
        """Sum total ask size."""
        return sum(a.size for a in self.asks)