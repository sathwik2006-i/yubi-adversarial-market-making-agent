"""Inventory- and order-flow-aware Avellaneda-Stoikov strategy."""

import math
from typing import Optional, Tuple

from market_maker.config import Config


class AvellanedaStoikov:
    """Market-making strategy with inventory and directional-flow controls."""

    def __init__(self, config: Config):
        self.config = config
        self.gamma = config.inventory_risk_aversion
        self.last_micro_price: Optional[float] = None
        self.smoothed_flow = 0.0
        self.flow_smoothing_alpha = float(
            getattr(config, "flow_smoothing_alpha", 0.35)
        )
        self.flow_block_threshold = float(
            getattr(config, "flow_block_threshold", 0.15)
        )
        self.inventory_skew_spreads = float(
            getattr(config, "inventory_skew_spreads", 6.0)
        )
        self.flow_adjustment_spreads = float(
            getattr(config, "flow_adjustment_spreads", 6.0)
        )

    @staticmethod
    def _clamp(value: float, lower: float, upper: float) -> float:
        return max(lower, min(upper, value))

    def reservation_price(
        self,
        micro_price: float,
        inventory: int,
        volatility: float,
        time_horizon: float = 60,
        flow_adjustment: float = 0.0,
    ) -> float:
        safe_volatility = max(0.0, float(volatility))
        inventory_risk = (
            inventory
            * self.gamma
            * (safe_volatility ** 2)
            * max(0.0, time_horizon)
        )
        return micro_price - inventory_risk + flow_adjustment

    def base_half_spread(
        self,
        volatility: float,
        time_horizon: float = 60,
    ) -> float:
        safe_volatility = max(0.0, float(volatility))
        return max(0.0, self.config.base_spread) * max(
            1.0, safe_volatility * 10.0
        )

    def quote_skew(
        self,
        ofi: float,
        base_spread: float,
        inventory: int,
        vpin: float,
    ) -> Tuple[float, float]:
        ofi_norm = math.tanh(float(ofi) / 100.0)
        safe_vpin = self._clamp(float(vpin), 0.0, 1.0)
        uncertainty_factor = 1.0 + min(1.0, safe_vpin * 2.0)

        delta_ask = (
            base_spread
            * (1.0 + 0.5 * max(0.0, ofi_norm))
            * uncertainty_factor
        )
        delta_bid = (
            base_spread
            * (1.0 + 0.5 * max(0.0, -ofi_norm))
            * uncertainty_factor
        )
        return delta_bid, delta_ask

    def quote_size(
        self,
        inventory: int,
        base_size: int,
    ) -> Tuple[int, int]:
        base_size = max(0, int(base_size))
        if inventory >= self.config.soft_inventory_limit:
            return int(base_size * 0.5), base_size
        if inventory <= -self.config.soft_inventory_limit:
            return base_size, int(base_size * 0.5)
        return base_size, base_size

    def calculate_quotes(
        self,
        features: dict,
        inventory: int,
        cash: float,
    ) -> Tuple[Optional[float], Optional[int], Optional[float], Optional[int]]:
        micro_price = features.get("micro_price")
        volatility = features.get("volatility", 0.0) or 0.0
        ofi = features.get("ofi", 0.0) or 0.0
        vpin = features.get("vpin", 0.0) or 0.0
        mid_price = features.get("mid_price")
        trade_imbalance = features.get("trade_imbalance", 0.0) or 0.0

        if micro_price is None or micro_price <= 0:
            micro_price = mid_price
        if micro_price is None or micro_price <= 0:
            micro_price = self.last_micro_price
        if micro_price is None or micro_price <= 0:
            return None, None, None, None

        if mid_price is not None and mid_price > 0:
            self.last_micro_price = float(mid_price)

        trade_signal = self._clamp(float(trade_imbalance), -1.0, 1.0)
        ofi_signal = math.tanh(float(ofi) / 250.0)
        raw_flow_signal = self._clamp(
            0.70 * trade_signal + 0.30 * ofi_signal,
            -1.0,
            1.0,
        )

        alpha = self._clamp(self.flow_smoothing_alpha, 0.0, 1.0)
        self.smoothed_flow = (
            alpha * raw_flow_signal
            + (1.0 - alpha) * self.smoothed_flow
        )
        flow_signal = self._clamp(self.smoothed_flow, -1.0, 1.0)

        base_spread = self.base_half_spread(float(volatility))
        # Regime-aware spread: retain the tighter base spread when rolling
        # trade flow is balanced, widen only when the raw rolling trade
        # imbalance indicates a persistent one-sided regime.
        spread_flow_threshold = float(
            getattr(self.config, "spread_flow_threshold", 0.40)
        )
        spread_flow_multiplier = max(
            1.0, float(getattr(self.config, "spread_flow_multiplier", 1.5))
        )
        if abs(trade_signal) >= spread_flow_threshold:
            base_spread *= spread_flow_multiplier

        max_inventory = max(1, int(self.config.max_inventory))
        inventory_ratio = self._clamp(
            float(inventory) / max_inventory,
            -1.0,
            1.0,
        )

        flow_adjustment = (
            flow_signal * base_spread * self.flow_adjustment_spreads
        )
        inventory_adjustment = (
            -inventory_ratio * base_spread * self.inventory_skew_spreads
        )

        reservation = self.reservation_price(
            float(micro_price),
            int(inventory),
            float(volatility),
            time_horizon=60.0,
            flow_adjustment=flow_adjustment + inventory_adjustment,
        )

        delta_bid, delta_ask = self.quote_skew(
            ofi=flow_signal * 100.0,
            base_spread=base_spread,
            inventory=int(inventory),
            vpin=float(vpin),
        )

        base_size = max(0, int(self.config.max_order_size))
        bid_size, ask_size = self.quote_size(int(inventory), base_size)

        # Avoid adding exposure against a sustained directional signal.
        # Risk-reducing quotes remain possible on the side that reduces inventory.
        if flow_signal >= self.flow_block_threshold and inventory <= 0:
            ask_size = 0
        elif flow_signal <= -self.flow_block_threshold and inventory >= 0:
            bid_size = 0

        # Enforce strict hard inventory capacity. The RiskManager considers
        # reaching the hard limit itself a breach, hence the one-unit buffer.
        max_bid_capacity = max(0, max_inventory - int(inventory) - 1)
        max_ask_capacity = max(0, max_inventory + int(inventory) - 1)
        bid_size = min(bid_size, max_bid_capacity)
        ask_size = min(ask_size, max_ask_capacity)

        tick = 0.001
        bid_price = round((reservation - delta_bid) / tick) * tick
        ask_price = round((reservation + delta_ask) / tick) * tick
        if bid_price >= ask_price:
            ask_price = bid_price + tick

        return bid_price, bid_size, ask_price, ask_size
