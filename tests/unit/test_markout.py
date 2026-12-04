"""Tests for the backtest markout diagnostics."""

from pathlib import Path
import sys
import math

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from backtest import MarkoutTracker  # noqa: E402


def test_buy_markout_sign_is_positive_when_mid_rises():
    tracker = MarkoutTracker()
    tracker.add_fill(tick=0, side="buy", fill_price=100.0, quantity=10)
    tracker.observe(tick=1, future_mid=100.1)

    result = tracker.summary()["buy"][1]
    assert result["quantity"] == 10
    assert math.isclose(result["avg_markout"], 0.1, rel_tol=0.0, abs_tol=1e-12)
    assert result["avg_bps"] > 0


def test_sell_markout_sign_is_positive_when_mid_falls():
    tracker = MarkoutTracker()
    tracker.add_fill(tick=0, side="sell", fill_price=100.0, quantity=4)
    tracker.observe(tick=1, future_mid=99.9)

    result = tracker.summary()["sell"][1]
    assert result["quantity"] == 4
    assert math.isclose(result["avg_markout"], 0.1, rel_tol=0.0, abs_tol=1e-12)
    assert result["avg_bps"] > 0


def test_markout_is_recorded_at_each_horizon_and_weighted_by_quantity():
    tracker = MarkoutTracker()
    tracker.add_fill(tick=0, side="buy", fill_price=100.0, quantity=2)
    tracker.add_fill(tick=0, side="buy", fill_price=100.0, quantity=8)

    tracker.observe(tick=1, future_mid=99.9)
    tracker.observe(tick=5, future_mid=99.8)
    tracker.observe(tick=10, future_mid=99.7)

    summary = tracker.summary()["buy"]
    assert summary[1]["quantity"] == 10
    assert summary[5]["quantity"] == 10
    assert summary[10]["quantity"] == 10
    assert summary[1]["avg_markout"] < 0
    assert summary[5]["avg_markout"] < summary[1]["avg_markout"]


def test_markout_rejects_invalid_side():
    tracker = MarkoutTracker()
    try:
        tracker.add_fill(tick=0, side="hold", fill_price=100.0, quantity=1)
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid side should raise ValueError")
