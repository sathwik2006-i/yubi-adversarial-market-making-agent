"""Evaluation metrics for the market making agent."""

from dataclasses import dataclass, field
from typing import List, Optional
import math


@dataclass
class Metrics:
    """Track and compute performance metrics."""

    # P&L tracking
    gross_pnl: float = 0.0
    fees: float = 0.0
    net_pnl: float = 0.0
    inventory_changes: int = 0

    # Risk tracking
    max_inventory: int = 0
    peak_equity: float = 0.0
    trough_equity: float = float("inf")
    max_drawdown: float = 0.0

    # Execution tracking
    total_quotes: int = 0
    successful_quotes: int = 0
    cancelled_quotes: int = 0

    # History for volatility
    equity_history: List[float] = field(default_factory=list)
    inventory_history: List[int] = field(default_factory=list)

    def update_equity(self, equity: float) -> None:
        """Update equity history for drawdown calculation."""
        self.equity_history.append(equity)
        if equity > self.peak_equity:
            self.peak_equity = equity
        if equity < self.trough_equity:
            self.trough_equity = equity

        # Calculate drawdown
        if self.peak_equity > 0:
            drawdown = (self.peak_equity - equity) / self.peak_equity
            if drawdown > self.max_drawdown:
                self.max_drawdown = drawdown

    def record_fill(self, notional: float, fee: float) -> None:
        """Record a fill."""
        self.gross_pnl += notional
        self.fees += fee
        self.net_pnl = self.gross_pnl - self.fees

    def record_inventory(self, position: int) -> None:
        """Record inventory level."""
        self.inventory_history.append(position)
        if abs(position) > self.max_inventory:
            self.max_inventory = abs(position)

    def sharpe_ratio(self, risk_free_rate: float = 0.0) -> float:
        """Calculate Sharpe ratio from equity history."""
        if len(self.equity_history) < 2:
            return 0.0

        returns = []
        for i in range(1, len(self.equity_history)):
            if self.equity_history[i-1] != 0:
                r = (self.equity_history[i] - self.equity_history[i-1]) / abs(self.equity_history[i-1])
                returns.append(r)

        if not returns:
            return 0.0

        mean = sum(returns) / len(returns)
        std = math.sqrt(sum((r - mean)**2 for r in returns) / len(returns))

        if std == 0:
            return 0.0

        return (mean - risk_free_rate) / std

    @property
    def results(self) -> dict:
        """Return metric dictionary."""
        return {
            "net_pnl": self.net_pnl,
            "gross_pnl": self.gross_pnl,
            "fees": self.fees,
            "max_inventory": self.max_inventory,
            "max_drawdown": self.max_drawdown,
            "sharpe_ratio": self.sharpe_ratio(),
            "total_quotes": self.total_quotes,
        }