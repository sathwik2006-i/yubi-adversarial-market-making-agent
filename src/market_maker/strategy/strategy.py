"""Market-making agent with explicit inbound order-event dispatch.

The strategy emits the existing two-sided quote action. Optional individual
cancel actions are supported by the adapter but remain disabled by default
until the official evaluator's cancellation contract is confirmed.
"""

from typing import Any, Dict, Optional

from market_maker.adapter import YubiAdapter
from market_maker.adapter.schemas import EventType, QuoteAction
from market_maker.config import Config
from market_maker.execution.order_manager import OrderManager
from market_maker.features.feature_engine import FeatureEngine
from market_maker.market.position_tracker import PositionTracker
from market_maker.risk.risk_manager import RiskManager
from market_maker.risk.toxicity_controller import ToxicityController
from market_maker.strategy.avellaneda_stoikov import AvellanedaStoikov


class MarketMakerAgent:
    """Stateful strategy, position and execution-event coordinator."""

    def __init__(self, config: Config, adapter: YubiAdapter):
        self.config = config
        self.adapter = adapter
        self.features = FeatureEngine(
            volatility_window=config.volatility_window,
            vpinn_bucket_volume=config.vpin_bucket_volume,
        )
        self.strategy = AvellanedaStoikov(config)
        self.risk = RiskManager(
            max_inventory=config.max_inventory,
            soft_limit=config.soft_inventory_limit,
            max_order_size=config.max_order_size,
        )
        self.toxicity = ToxicityController(config)
        self.position = PositionTracker(max_position=config.max_inventory)
        self.orders = OrderManager()
        self.last_quote: Optional[QuoteAction] = None
        self.last_timestamp = 0
        self.last_risk_reason = ""
        self.last_execution_event: Dict[str, Any] = {}
        self.last_book_mid: Optional[float] = None

    @staticmethod
    def _no_action(timestamp: int) -> QuoteAction:
        return QuoteAction(action_type="no_action", timestamp=timestamp)

    @staticmethod
    def _event_data(event) -> Dict[str, Any]:
        return dict(event.order_action or {})

    @staticmethod
    def _parse_bool(value: Any, default: bool = False) -> bool:
        if value is None:
            return default
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value != 0
        text = str(value).strip().lower()
        if text in {"1", "true", "yes", "on", "accepted", "success"}:
            return True
        if text in {"0", "false", "no", "off", "rejected", "denied", "failed"}:
            return False
        return default

    def _sync_account_snapshot(self, event) -> None:
        """Only overwrite state for fields actually present in the event."""
        self.position.update_from_event(
            inventory=event.inventory,
            cash=event.cash,
        )

    def _handle_order_ack(self, event) -> QuoteAction:
        data = self._event_data(event)
        order_id = event.order_id or data.get("order_id") or data.get("client_order_id")
        if not order_id:
            self.last_execution_event = {"type": "order_ack", "accepted": False, "reason": "missing_order_id"}
            return self._no_action(event.timestamp)

        raw_status = str(data.get("status", "")).lower()
        accepted_value = data.get("accepted")
        accepted = self._parse_bool(
            accepted_value,
            default=raw_status not in {"rejected", "reject", "denied"},
        )
        try:
            ok = self.orders.acknowledge(
                str(order_id),
                accepted=accepted,
                status=raw_status or None,
                remaining=data.get("remaining"),
                timestamp=event.timestamp,
                side=data.get("side"),
                price=data.get("price"),
                size=data.get("order_size", data.get("original_size", data.get("size", data.get("quantity")))),
            )
        except (TypeError, ValueError, OverflowError):
            ok = False
        self._sync_account_snapshot(event)
        self.last_execution_event = {
            "type": "order_ack", "order_id": str(order_id),
            "accepted": bool(ok and accepted),
            "status": self.orders.get_order(str(order_id)).status if self.orders.get_order(str(order_id)) else "unknown",
        }
        return self._no_action(event.timestamp)

    def _handle_cancel_ack(self, event) -> QuoteAction:
        data = self._event_data(event)
        order_id = event.order_id or data.get("order_id") or data.get("client_order_id")
        accepted_value = data.get("accepted")
        status = str(data.get("status", "cancelled")).lower()
        accepted = self._parse_bool(
            accepted_value,
            default=status not in {"rejected", "reject", "denied", "open"},
        )
        ok = bool(order_id) and self.orders.acknowledge_cancel(
            str(order_id), accepted=accepted, timestamp=event.timestamp
        )
        self._sync_account_snapshot(event)
        self.last_execution_event = {
            "type": "cancel_ack", "order_id": str(order_id) if order_id else None,
            "accepted": bool(ok and accepted),
        }
        return self._no_action(event.timestamp)

    def _handle_fill(self, event) -> QuoteAction:
        data = self._event_data(event)
        order_id = event.order_id or data.get("order_id") or data.get("client_order_id")
        quantity = data.get("quantity", data.get("size"))
        price = data.get("price")
        side = data.get("side")
        fee = data.get("fee", 0.0)
        fill_id = data.get("fill_id", data.get("execution_id"))

        accepted_fill = False
        reason = ""
        if not order_id or quantity is None or price is None:
            reason = "missing_required_fill_fields"
        else:
            try:
                normalized = self.orders.fill(
                    order_id=str(order_id),
                    quantity=int(quantity),
                    price=float(price),
                    timestamp=event.timestamp,
                    fill_id=str(fill_id) if fill_id is not None else None,
                    side=str(side) if side is not None else None,
                    fee=float(fee),
                    allow_external=True,
                    external_order_size=data.get("order_size", data.get("original_size")),
                    external_remaining=data.get("remaining"),
                )
            except (TypeError, ValueError, OverflowError):
                normalized = None
            if normalized is None:
                reason = "fill_rejected_by_order_manager"
            elif normalized.get("duplicate"):
                reason = "duplicate_fill_ignored"
            else:
                accepted_fill = self.position.record_fill(
                    order_id=normalized["order_id"],
                    side=normalized["side"],
                    price=normalized["price"],
                    quantity=normalized["quantity"],
                    timestamp=normalized["timestamp"],
                    fee=normalized["fee"],
                    fill_id=normalized["fill_id"],
                )
                if not accepted_fill:
                    reason = "duplicate_position_fill_ignored"

        # When a venue includes an account snapshot, it is authoritative and
        # reconciles any locally applied execution accounting.
        self._sync_account_snapshot(event)
        self.last_execution_event = {
            "type": "fill", "order_id": str(order_id) if order_id else None,
            "accepted": accepted_fill, "reason": reason,
        }
        return self._no_action(event.timestamp)

    def _maybe_emit_cancel(self, bid_size: int, ask_size: int, timestamp: int) -> Optional[QuoteAction]:
        if not bool(getattr(self.config, "emit_cancel_actions", False)):
            return None
        disabled_sides = set()
        if bid_size <= 0:
            disabled_sides.add("buy")
        if ask_size <= 0:
            disabled_sides.add("sell")
        for side in ("buy", "sell"):
            if side not in disabled_sides:
                continue
            for order in self.orders.active_orders(side=side):
                if self.orders.request_cancel(order.order_id, timestamp=timestamp):
                    return QuoteAction(
                        action_type="cancel",
                        order_id=order.order_id,
                        timestamp=timestamp,
                    )
        return None

    def process_event(self, event) -> Optional[QuoteAction]:
        """Dispatch execution events separately from market-data events."""
        self.last_timestamp = int(event.timestamp)

        if event.event_type == EventType.ORDER_ACK:
            return self._handle_order_ack(event)
        if event.event_type == EventType.FILL:
            return self._handle_fill(event)
        if event.event_type == EventType.CANCEL:
            return self._handle_cancel_ack(event)
        if event.event_type in {EventType.HEARTBEAT, EventType.CONFIG}:
            self._sync_account_snapshot(event)
            return self._no_action(event.timestamp)
        if event.event_type not in {EventType.BOOK_UPDATE, EventType.TRADE}:
            return self._no_action(event.timestamp)

        self._sync_account_snapshot(event)
        inventory = int(self.position.inventory)
        cash = float(self.position.cash)

        bid = event.bid_levels[0] if event.bid_levels else None
        ask = event.ask_levels[0] if event.ask_levels else None
        bid_dict = bid if isinstance(bid, dict) else (
            {"price": bid.price, "size": bid.size} if bid else None
        )
        ask_dict = ask if isinstance(ask, dict) else (
            {"price": ask.price, "size": ask.size} if ask else None
        )

        # Trade-only events without a current book update features only when a
        # cached quoteable book is available; otherwise return safely.
        if bid_dict is None or ask_dict is None:
            action = self._no_action(event.timestamp)
            self.last_quote = action
            return action

        features = self.features.get_features(bid_dict, ask_dict, event.trades)
        mid_price = features.get("mid_price") or features.get("micro_price")
        if mid_price is not None:
            self.last_book_mid = float(mid_price)

        equity = None
        if mid_price is not None:
            equity = cash + inventory * float(mid_price)

        decision = self.toxicity.evaluate(
            features=features,
            inventory=inventory,
            equity=equity,
        )

        bid_price, bid_size, ask_price, ask_size = self.strategy.calculate_quotes(
            features, inventory, cash
        )
        if bid_price is None or ask_price is None:
            action = self._no_action(event.timestamp)
            self.last_quote = action
            return action

        bid_price, bid_size, ask_price, ask_size = self.toxicity.apply_to_quote(
            decision=decision,
            bid_price=bid_price,
            bid_size=bid_size,
            ask_price=ask_price,
            ask_size=ask_size,
            inventory=inventory,
            mid_price=mid_price,
        )

        self.last_risk_reason = ""
        if bid_price is not None and bid_size > 0:
            bid_ok, bid_reason = self.risk.check_order(
                side="buy", price=float(bid_price), size=int(bid_size),
                inventory=inventory, mid_price=mid_price,
            )
            if not bid_ok:
                bid_size = 0
                self.last_risk_reason = bid_reason

        if ask_price is not None and ask_size > 0:
            ask_ok, ask_reason = self.risk.check_order(
                side="sell", price=float(ask_price), size=int(ask_size),
                inventory=inventory, mid_price=mid_price,
            )
            if not ask_ok:
                ask_size = 0
                self.last_risk_reason = ";".join(
                    item for item in (self.last_risk_reason, ask_reason) if item
                )

        cancel_action = self._maybe_emit_cancel(
            bid_size=int(bid_size or 0),
            ask_size=int(ask_size or 0),
            timestamp=event.timestamp,
        )
        if cancel_action is not None:
            self.last_quote = cancel_action
            return cancel_action

        action = QuoteAction(
            action_type="quote",
            bid_price=bid_price,
            bid_size=int(bid_size or 0),
            ask_price=ask_price,
            ask_size=int(ask_size or 0),
            timestamp=event.timestamp,
        )
        self.last_quote = action
        return action

    def handle_fill(self, fill_data: Dict[str, Any]) -> None:
        """Compatibility helper for local demos/backtests."""
        self.position.record_fill(
            order_id=fill_data["order_id"],
            side=fill_data["side"],
            price=fill_data["price"],
            quantity=fill_data["quantity"],
            timestamp=fill_data.get("timestamp", 0),
            fee=fill_data.get("fee", 0.0),
            fill_id=fill_data.get("fill_id"),
        )
