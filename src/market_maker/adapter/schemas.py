"""Canonical event and action models used inside the Yubi agent.

These are the project's normalized models, not a claim about an external
Yubi protocol schema. The adapter maps documented aliases into these fields.
"""

from enum import Enum
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, ConfigDict


class EventType(str, Enum):
    BOOK_UPDATE = "book_update"
    TRADE = "trade"
    ORDER_ACK = "order_ack"
    FILL = "fill"
    CANCEL = "cancel"
    HEARTBEAT = "heartbeat"
    CONFIG = "config"


class OrderType(str, Enum):
    LIMIT = "limit"
    MARKET = "market"
    CANCEL = "cancel"
    CANCEL_REPLACE = "cancel_replace"


class Side(str, Enum):
    BUY = "buy"
    SELL = "sell"


class BookLevel(BaseModel):
    price: float
    size: int


class MarketEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")

    event_type: EventType
    timestamp: int
    symbol: str
    bid_levels: List[BookLevel] = Field(default_factory=list)
    ask_levels: List[BookLevel] = Field(default_factory=list)
    trades: List[Dict[str, Any]] = Field(default_factory=list)
    order_id: Optional[str] = None
    order_action: Optional[Dict[str, Any]] = None
    # None means the event did not carry an account snapshot; do not reset
    # the internal position/cash state to zero on an order-only event.
    inventory: Optional[int] = None
    cash: Optional[float] = None


class QuoteAction(BaseModel):
    action_type: str  # quote, cancel, cancel_replace, no_action
    bid_price: Optional[float] = None
    bid_size: Optional[int] = None
    ask_price: Optional[float] = None
    ask_size: Optional[int] = None
    order_id: Optional[str] = None
    timestamp: Optional[int] = None


class Order(BaseModel):
    order_id: str
    side: Side
    price: float
    size: int
    remaining: int
    status: str = "open"
    timestamp: int = 0
