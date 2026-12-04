"""Stateful toxicity and session-risk controller for market-making quotes.

The controller consumes observable microstructure features and returns quote
size/spread controls. It is intentionally deterministic and rule based; its
thresholds are configurable and must be calibrated with the official evaluator.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any


@dataclass(frozen=True)
class ToxicityDecision:
    """Controls to apply to a candidate two-sided quote."""

    mode: str = "NORMAL"
    reason: str = "normal"
    flow_score: float = 0.0
    volatility: float = 0.0
    vpin: float = 0.0
    bid_size_multiplier: float = 1.0
    ask_size_multiplier: float = 1.0
    spread_multiplier: float = 1.0
    block_bid: bool = False
    block_ask: bool = False
    bid_reduce_only: bool = False
    ask_reduce_only: bool = False
    session_halted: bool = False


class ToxicityController:
    """Detect directional/volatility toxicity and limit new risk.

    Buy pressure makes passive asks vulnerable to adverse selection; sell
    pressure makes passive bids vulnerable. Risk-reducing quotes may remain
    available at a reduced size. High volatility or high VPIN reduces both
    sides, while a session drawdown breach latches the controller off.
    """

    def __init__(self, config: Any):
        self.config = config
        self.flow_ema = 0.0
        self.peak_equity: float | None = None
        self.session_halted = False
        self.last_decision = ToxicityDecision()
        self.counters = {
            "evaluations": 0,
            "directional_buy_pressure": 0,
            "directional_sell_pressure": 0,
            "volatility_caution": 0,
            "volatility_halt": 0,
            "vpin_caution": 0,
            "vpin_halt": 0,
            "drawdown_halt": 0,
            "quotes_halted": 0,
        }

    @staticmethod
    def _clamp(value: float, lower: float, upper: float) -> float:
        return max(lower, min(upper, value))

    def reset(self) -> None:
        """Reset state for a new independent trading session."""
        self.flow_ema = 0.0
        self.peak_equity = None
        self.session_halted = False
        self.last_decision = ToxicityDecision()
        for key in self.counters:
            self.counters[key] = 0

    def _setting(self, name: str, default: float) -> float:
        value = getattr(self.config, name, default)
        try:
            result = float(value)
        except (TypeError, ValueError):
            return default
        return result if math.isfinite(result) else default

    def evaluate(
        self,
        features: dict[str, Any],
        inventory: int,
        equity: float | None = None,
    ) -> ToxicityDecision:
        """Evaluate current market state and return quote controls."""
        self.counters["evaluations"] += 1

        trade_imbalance = self._clamp(
            float(features.get("trade_imbalance", 0.0) or 0.0), -1.0, 1.0
        )
        normalized_ofi = features.get("ofi_normalized")
        if normalized_ofi is None:
            raw_ofi = float(features.get("ofi", 0.0) or 0.0)
            normalized_ofi = math.tanh(raw_ofi / 250.0)
        normalized_ofi = self._clamp(float(normalized_ofi or 0.0), -1.0, 1.0)

        flow_alpha = self._clamp(
            self._setting("toxicity_flow_alpha", 0.35), 0.0, 1.0
        )
        raw_flow = self._clamp(
            0.70 * trade_imbalance + 0.30 * normalized_ofi,
            -1.0,
            1.0,
        )
        self.flow_ema = (
            flow_alpha * raw_flow + (1.0 - flow_alpha) * self.flow_ema
        )
        flow_score = self._clamp(self.flow_ema, -1.0, 1.0)

        volatility = max(0.0, float(features.get("volatility", 0.0) or 0.0))
        vpin = self._clamp(float(features.get("vpin", 0.0) or 0.0), 0.0, 1.0)

        flow_caution = self._setting("toxicity_flow_caution_threshold", 0.30)
        flow_block = self._setting("toxicity_flow_block_threshold", 0.55)
        vol_caution = self._setting("toxicity_volatility_caution", 0.00035)
        vol_halt = self._setting("toxicity_volatility_halt", 0.0012)
        vpin_caution = self._setting("toxicity_vpin_caution", 0.65)
        vpin_halt = self._setting("toxicity_vpin_halt", 0.85)

        caution_size = self._clamp(
            self._setting("toxicity_caution_size_multiplier", 0.60), 0.0, 1.0
        )
        reduce_multiplier = self._clamp(
            self._setting("toxicity_reduce_only_multiplier", 0.25), 0.0, 1.0
        )
        caution_spread = max(
            1.0, self._setting("toxicity_caution_spread_multiplier", 1.50)
        )
        halt_spread = max(
            1.0, self._setting("toxicity_halt_spread_multiplier", 2.0)
        )

        bid_mult = 1.0
        ask_mult = 1.0
        spread_mult = 1.0
        block_bid = False
        block_ask = False
        bid_reduce_only = False
        ask_reduce_only = False
        reasons: list[str] = []
        mode = "NORMAL"

        # Directional toxicity: only the side exposed to the directional move
        # is disabled/reduced. A small reduce-only order is retained when it
        # moves an existing position toward flat.
        if flow_score >= flow_block:
            self.counters["directional_buy_pressure"] += 1
            reasons.append("buy_pressure")
            mode = "DIRECTIONAL_TOXIC"
            if inventory > 0:
                ask_mult = reduce_multiplier
                ask_reduce_only = True
            else:
                ask_mult = 0.0
                block_ask = True
        elif flow_score <= -flow_block:
            self.counters["directional_sell_pressure"] += 1
            reasons.append("sell_pressure")
            mode = "DIRECTIONAL_TOXIC"
            if inventory < 0:
                bid_mult = reduce_multiplier
                bid_reduce_only = True
            else:
                bid_mult = 0.0
                block_bid = True
        elif flow_score >= flow_caution:
            reasons.append("buy_pressure_caution")
            mode = "CAUTION"
            ask_mult = min(ask_mult, caution_size)
            spread_mult = max(spread_mult, caution_spread)
        elif flow_score <= -flow_caution:
            reasons.append("sell_pressure_caution")
            mode = "CAUTION"
            bid_mult = min(bid_mult, caution_size)
            spread_mult = max(spread_mult, caution_spread)

        # Volatility protection affects both sides. A full halt blocks new
        # risk, but leaves a small reduce-only quote for an existing position.
        volatility_halt = volatility >= vol_halt
        if volatility_halt:
            self.counters["volatility_halt"] += 1
            reasons.append("volatility_halt")
            mode = "VOLATILITY_HALT"
            spread_mult = max(spread_mult, halt_spread)
            bid_mult = 0.0
            ask_mult = 0.0
            block_bid = True
            block_ask = True
            bid_reduce_only = inventory < 0
            ask_reduce_only = inventory > 0
            if bid_reduce_only:
                bid_mult = reduce_multiplier
            if ask_reduce_only:
                ask_mult = reduce_multiplier
        elif volatility >= vol_caution:
            self.counters["volatility_caution"] += 1
            reasons.append("volatility_caution")
            if mode == "NORMAL":
                mode = "CAUTION"
            bid_mult = min(bid_mult, caution_size)
            ask_mult = min(ask_mult, caution_size)
            spread_mult = max(spread_mult, caution_spread)

        vpin_halt = vpin >= vpin_halt
        if vpin_halt:
            self.counters["vpin_halt"] += 1
            reasons.append("vpin_halt")
            mode = "VPIN_HALT"
            spread_mult = max(spread_mult, halt_spread)
            bid_mult = 0.0
            ask_mult = 0.0
            block_bid = True
            block_ask = True
            bid_reduce_only = inventory < 0
            ask_reduce_only = inventory > 0
            if bid_reduce_only:
                bid_mult = reduce_multiplier
            if ask_reduce_only:
                ask_mult = reduce_multiplier
        elif vpin >= vpin_caution:
            self.counters["vpin_caution"] += 1
            reasons.append("vpin_caution")
            if mode == "NORMAL":
                mode = "CAUTION"
            bid_mult = min(bid_mult, caution_size)
            ask_mult = min(ask_mult, caution_size)
            spread_mult = max(spread_mult, caution_spread)

        # Session drawdown breaker is latched until reset().
        if equity is not None and math.isfinite(float(equity)):
            equity = float(equity)
            if self.peak_equity is None:
                self.peak_equity = equity
            else:
                self.peak_equity = max(self.peak_equity, equity)

            drawdown_limit = self._clamp(
                self._setting("session_drawdown_limit", 0.10), 0.0, 1.0
            )
            if self.peak_equity > 0 and equity <= self.peak_equity * (1.0 - drawdown_limit):
                if not self.session_halted:
                    self.counters["drawdown_halt"] += 1
                self.session_halted = True

        if self.session_halted:
            mode = "SESSION_HALT"
            reasons.append("session_drawdown_limit")
            bid_mult = 0.0
            ask_mult = 0.0
            block_bid = True
            block_ask = True
            bid_reduce_only = False
            ask_reduce_only = False
            spread_mult = max(spread_mult, halt_spread)

        decision = ToxicityDecision(
            mode=mode,
            reason="+".join(reasons) if reasons else "normal",
            flow_score=flow_score,
            volatility=volatility,
            vpin=vpin,
            bid_size_multiplier=bid_mult,
            ask_size_multiplier=ask_mult,
            spread_multiplier=spread_mult,
            block_bid=block_bid,
            block_ask=block_ask,
            bid_reduce_only=bid_reduce_only,
            ask_reduce_only=ask_reduce_only,
            session_halted=self.session_halted,
        )
        if block_bid and block_ask:
            self.counters["quotes_halted"] += 1
        self.last_decision = decision
        return decision

    def apply_to_quote(
        self,
        decision: ToxicityDecision,
        bid_price: float | None,
        bid_size: int | None,
        ask_price: float | None,
        ask_size: int | None,
        inventory: int,
        mid_price: float | None,
    ) -> tuple[float | None, int, float | None, int]:
        """Apply controller multipliers, reduce-only caps and spread widening."""
        bid = max(0, int(bid_size or 0))
        ask = max(0, int(ask_size or 0))

        bid = int(math.floor(bid * decision.bid_size_multiplier))
        ask = int(math.floor(ask * decision.ask_size_multiplier))

        if decision.block_bid and not decision.bid_reduce_only:
            bid = 0
        if decision.block_ask and not decision.ask_reduce_only:
            ask = 0

        if decision.bid_reduce_only:
            if inventory < 0:
                # Preserve one unit of risk-reducing capacity when the quote
                # multiplier floors a small but valid order to zero.
                if bid_size and decision.bid_size_multiplier > 0:
                    bid = min(max(1, bid), abs(int(inventory)), int(bid_size))
                else:
                    bid = 0
            else:
                bid = 0
        if decision.ask_reduce_only:
            if inventory > 0:
                if ask_size and decision.ask_size_multiplier > 0:
                    ask = min(max(1, ask), int(inventory), int(ask_size))
                else:
                    ask = 0
            else:
                ask = 0

        if decision.session_halted:
            bid = 0
            ask = 0

        if mid_price is not None and mid_price > 0 and decision.spread_multiplier > 1.0:
            if bid_price is not None:
                bid_price = mid_price - (mid_price - bid_price) * decision.spread_multiplier
            if ask_price is not None:
                ask_price = mid_price + (ask_price - mid_price) * decision.spread_multiplier

        # Keep widened prices on the same 0.001 grid used by the strategy.
        # Confirm the official tick size before using this adapter in Yubi.
        tick = 0.001
        if bid_price is not None:
            bid_price = round(bid_price / tick) * tick
        if ask_price is not None:
            ask_price = round(ask_price / tick) * tick

        if bid_price is not None and ask_price is not None and bid_price >= ask_price:
            ask_price = bid_price + tick

        return bid_price, bid, ask_price, ask

    def stats_snapshot(self) -> dict[str, int]:
        """Return a detached snapshot of controller trigger counters."""
        return dict(self.counters)
