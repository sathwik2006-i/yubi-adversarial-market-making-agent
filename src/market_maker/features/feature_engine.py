"""Market microstructure feature engine.

Computes micro-price, realized volatility, legacy cumulative OFI,
rolling depth-normalized OFI, trade imbalance, and VPIN.
"""

from collections import deque
from typing import List, Optional

import numpy as np


class FeatureEngine:
    """Computes market microstructure features from top-of-book data."""

    def __init__(self, volatility_window: int = 100, vpinn_bucket_volume: int = 1000):
        self.volatility_window = max(2, int(volatility_window))
        self.vpinn_bucket_volume = max(1, int(vpinn_bucket_volume))

        history_size = max(10, self.volatility_window * 2)
        self.mid_prices = deque(maxlen=history_size)
        self.timestamps = deque(maxlen=history_size)

        # Backwards-compatible cumulative OFI state. Existing tests and
        # downstream code can continue to call update_ofi().
        self.ofi = 0.0
        self.prev_bid_price: Optional[float] = None
        self.prev_bid_size = 0
        self.prev_ask_price: Optional[float] = None
        self.prev_ask_size = 0

        # Independent state for a rolling, depth-normalized OFI signal.
        self.signal_prev_bid_price: Optional[float] = None
        self.signal_prev_bid_size = 0
        self.signal_prev_ask_price: Optional[float] = None
        self.signal_prev_ask_size = 0
        self.ofi_window = deque(maxlen=20)
        self.depth_window = deque(maxlen=20)
        self.last_normalized_ofi = 0.0

        # VPIN state.
        self.vpin_bucket_buy = 0
        self.vpin_bucket_sell = 0
        self.vpin_history: List[float] = []

        # Cumulative classified trade volume.
        self.buy_volume = 0
        self.sell_volume = 0

        # Rolling signed trade volume. A bounded event window makes the
        # directional-flow signal persist through short no-trade gaps while
        # avoiding an unbounded cumulative imbalance.
        self.trade_flow_window = deque(maxlen=20)

    @staticmethod
    def _clamp(value: float, lower: float, upper: float) -> float:
        return max(lower, min(upper, value))

    def micro_price(
        self,
        bid: Optional[float],
        ask: Optional[float],
        bid_size: int,
        ask_size: int,
    ) -> tuple[Optional[float], bool]:
        """Return the volume-weighted micro-price and validity flag."""
        if bid is None and ask is None:
            return None, False
        if bid is None:
            return ask, False
        if ask is None:
            return bid, False
        if ask < bid:
            return (bid + ask) / 2.0, False

        bid_size = max(0, int(bid_size))
        ask_size = max(0, int(ask_size))
        total_volume = bid_size + ask_size
        if total_volume <= 0:
            return (bid + ask) / 2.0, False

        price = (bid * ask_size + ask * bid_size) / total_volume
        return price, True

    def update_volatility(self, mid_price: float, timestamp: int) -> float:
        """Update rolling log-return volatility (per event, not annualized)."""
        if mid_price is None or mid_price <= 0:
            return 0.0

        self.mid_prices.append(float(mid_price))
        self.timestamps.append(int(timestamp))

        if len(self.mid_prices) < 10:
            return 0.0

        prices = np.asarray(self.mid_prices, dtype=float)
        log_returns = np.diff(np.log(prices))
        if len(log_returns) < 2:
            return 0.0

        return float(np.std(log_returns, ddof=1))

    def update_ofi(
        self,
        bid_price: Optional[float],
        bid_size: int,
        ask_price: Optional[float],
        ask_size: int,
    ) -> float:
        """Update legacy cumulative OFI (kept for compatibility)."""
        if bid_price is None or ask_price is None:
            return self.ofi

        bid_size = max(0, int(bid_size))
        ask_size = max(0, int(ask_size))
        ofi_change = 0.0

        if self.prev_bid_price is not None:
            if bid_price >= self.prev_bid_price:
                ofi_change += bid_size
            else:
                ofi_change -= self.prev_bid_size

        if self.prev_ask_price is not None:
            if ask_price <= self.prev_ask_price:
                ofi_change += ask_size
            else:
                ofi_change -= self.prev_ask_size

        self.prev_bid_price = bid_price
        self.prev_bid_size = bid_size
        self.prev_ask_price = ask_price
        self.prev_ask_size = ask_size
        self.ofi += ofi_change
        return self.ofi

    def update_normalized_ofi(
        self,
        bid_price: Optional[float],
        bid_size: int,
        ask_price: Optional[float],
        ask_size: int,
    ) -> float:
        """Return rolling OFI divided by rolling displayed depth.

        The signal is bounded to [-1, 1]. It uses independent book state so
        calls to the legacy update_ofi() method do not alter this calculation.
        """
        if bid_price is None or ask_price is None or ask_price < bid_price:
            return self.last_normalized_ofi

        bid_size = max(0, int(bid_size))
        ask_size = max(0, int(ask_size))
        change = 0.0

        if self.signal_prev_bid_price is not None:
            if bid_price > self.signal_prev_bid_price:
                change += bid_size
            elif bid_price < self.signal_prev_bid_price:
                change -= self.signal_prev_bid_size
            else:
                change += bid_size - self.signal_prev_bid_size

        if self.signal_prev_ask_price is not None:
            if ask_price < self.signal_prev_ask_price:
                change -= ask_size
            elif ask_price > self.signal_prev_ask_price:
                change += self.signal_prev_ask_size
            else:
                change += self.signal_prev_ask_size - ask_size

        self.signal_prev_bid_price = bid_price
        self.signal_prev_bid_size = bid_size
        self.signal_prev_ask_price = ask_price
        self.signal_prev_ask_size = ask_size

        depth = bid_size + ask_size
        if depth > 0:
            self.ofi_window.append(change)
            self.depth_window.append(depth)

        total_depth = sum(self.depth_window)
        if total_depth <= 0:
            self.last_normalized_ofi = 0.0
        else:
            self.last_normalized_ofi = self._clamp(
                sum(self.ofi_window) / total_depth,
                -1.0,
                1.0,
            )

        return self.last_normalized_ofi

    def normalized_ofi(self, ofi: float, depth: int) -> float:
        """Normalize a signed OFI value by absolute OFI plus market depth."""
        denominator = abs(float(ofi)) + max(0, int(depth))
        if denominator <= 0:
            return 0.0
        return self._clamp(float(ofi) / denominator, -1.0, 1.0)

    def update_trade_flow(
        self,
        trade_size: int,
        is_buy: bool,
        trade_price: float,
        bid: Optional[float],
        ask: Optional[float],
    ) -> int:
        """Update cumulative trade volume and return signed trade size."""
        if bid is None or ask is None or ask < bid:
            return 0
        trade_size = max(0, int(trade_size))
        if is_buy:
            self.buy_volume += trade_size
            return trade_size
        self.sell_volume += trade_size
        return -trade_size

    def update_vpin(self, buy_vol: int, sell_vol: int) -> float:
        """Update volume buckets and return the latest VPIN estimate."""
        self.vpin_bucket_buy += max(0, int(buy_vol))
        self.vpin_bucket_sell += max(0, int(sell_vol))

        bucket_total = self.vpin_bucket_buy + self.vpin_bucket_sell
        while bucket_total >= self.vpinn_bucket_volume:
            vpin = abs(self.vpin_bucket_buy - self.vpin_bucket_sell) / bucket_total
            self.vpin_history.append(float(vpin))
            if len(self.vpin_history) > 100:
                self.vpin_history.pop(0)

            excess = bucket_total - self.vpinn_bucket_volume
            if excess <= 0:
                self.vpin_bucket_buy = 0
                self.vpin_bucket_sell = 0
                break

            ratio_buy = self.vpin_bucket_buy / bucket_total
            ratio_sell = self.vpin_bucket_sell / bucket_total
            self.vpin_bucket_buy = int(excess * ratio_buy)
            self.vpin_bucket_sell = excess - self.vpin_bucket_buy
            bucket_total = self.vpin_bucket_buy + self.vpin_bucket_sell

        return self.vpin_history[-1] if self.vpin_history else 0.0

    def get_features(
        self,
        bid: Optional[dict],
        ask: Optional[dict],
        trades: List[dict],
    ) -> dict:
        """Calculate all features for the current market event."""
        bid_price = bid["price"] if bid else None
        bid_size = bid["size"] if bid else 0
        ask_price = ask["price"] if ask else None
        ask_size = ask["size"] if ask else 0

        mid_price = (
            (bid_price + ask_price) / 2.0
            if bid_price is not None and ask_price is not None
            else None
        )

        micro_price, valid = self.micro_price(
            bid_price, ask_price, bid_size, ask_size
        )

        features = {
            "mid_price": mid_price,
            "micro_price_valid": valid,
            "micro_price": micro_price,
            "volatility": 0.0,
            "ofi": 0.0,
            "ofi_raw": 0.0,
            "ofi_normalized": 0.0,
            "vpin": 0.0,
            "trade_buy_volume": self.buy_volume,
            "trade_sell_volume": self.sell_volume,
            "trade_imbalance": 0.0,
            "trade_imbalance_event": 0.0,
            "rolling_trade_buy_volume": 0,
            "rolling_trade_sell_volume": 0,
        }

        if mid_price is not None:
            features["volatility"] = self.update_volatility(mid_price, 0)

        raw_ofi = self.update_ofi(
            bid_price, bid_size, ask_price, ask_size
        )
        normalized_flow = self.update_normalized_ofi(
            bid_price, bid_size, ask_price, ask_size
        )

        features["ofi_raw"] = raw_ofi
        features["ofi_normalized"] = normalized_flow
        # Strategy's signal conversion expects OFI / 250 before tanh().
        features["ofi"] = normalized_flow * 250.0

        buy_vol = sum(
            max(0, int(t.get("size", 0)))
            for t in trades
            if t.get("is_buy", False)
        )
        sell_vol = sum(
            max(0, int(t.get("size", 0)))
            for t in trades
            if not t.get("is_buy", False)
        )

        event_total_volume = buy_vol + sell_vol
        event_imbalance = (
            (buy_vol - sell_vol) / event_total_volume
            if event_total_volume > 0 else 0.0
        )

        self.trade_flow_window.append((buy_vol, sell_vol))
        rolling_buy = sum(item[0] for item in self.trade_flow_window)
        rolling_sell = sum(item[1] for item in self.trade_flow_window)
        rolling_total = rolling_buy + rolling_sell

        features["trade_imbalance_event"] = event_imbalance
        features["trade_imbalance"] = (
            (rolling_buy - rolling_sell) / rolling_total
            if rolling_total > 0 else 0.0
        )
        features["rolling_trade_buy_volume"] = rolling_buy
        features["rolling_trade_sell_volume"] = rolling_sell

        self.buy_volume += buy_vol
        self.sell_volume += sell_vol
        features["trade_buy_volume"] = self.buy_volume
        features["trade_sell_volume"] = self.sell_volume
        features["vpin"] = self.update_vpin(buy_vol, sell_vol)

        return features
