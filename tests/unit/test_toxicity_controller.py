"""Tests for toxicity, volatility and session drawdown controls."""

from market_maker.config import Config
from market_maker.risk.toxicity_controller import ToxicityController


def features(flow=0.0, volatility=0.0001, vpin=0.0):
    return {
        "trade_imbalance": flow,
        "ofi_normalized": 0.0,
        "volatility": volatility,
        "vpin": vpin,
        "mid_price": 100.0,
    }


def evaluate_repeated(controller, data, inventory=0, equity=10_000.0, n=4):
    decision = None
    for _ in range(n):
        decision = controller.evaluate(data, inventory, equity)
    return decision


def test_buy_pressure_blocks_ask_for_flat_or_short_inventory():
    controller = ToxicityController(Config())
    decision = evaluate_repeated(controller, features(flow=1.0), inventory=0)
    assert decision.block_ask
    assert decision.ask_size_multiplier == 0.0


def test_buy_pressure_keeps_only_reduce_only_ask_for_long_inventory():
    controller = ToxicityController(Config())
    decision = evaluate_repeated(controller, features(flow=1.0), inventory=5)
    _, bid_size, _, ask_size = controller.apply_to_quote(
        decision, 99.9, 10, 100.1, 10, inventory=5, mid_price=100.0
    )
    assert decision.ask_reduce_only
    assert bid_size == 10
    assert 0 < ask_size <= 5


def test_sell_pressure_blocks_bid_for_flat_or_long_inventory():
    controller = ToxicityController(Config())
    decision = evaluate_repeated(controller, features(flow=-1.0), inventory=0)
    assert decision.block_bid
    assert decision.bid_size_multiplier == 0.0


def test_sell_pressure_keeps_only_reduce_only_bid_for_short_inventory():
    controller = ToxicityController(Config())
    decision = evaluate_repeated(controller, features(flow=-1.0), inventory=-6)
    _, bid_size, _, ask_size = controller.apply_to_quote(
        decision, 99.9, 10, 100.1, 10, inventory=-6, mid_price=100.0
    )
    assert decision.bid_reduce_only
    assert 0 < bid_size <= 6
    assert ask_size == 10


def test_volatility_caution_reduces_both_sizes_and_widens_spread():
    controller = ToxicityController(
        Config(
            toxicity_caution_size_multiplier=0.60,
            toxicity_caution_spread_multiplier=1.50,
        )
    )
    decision = controller.evaluate(features(volatility=0.0005), 0, 10_000.0)
    bid_price, bid_size, ask_price, ask_size = controller.apply_to_quote(
        decision, 99.99, 10, 100.01, 10, 0, 100.0
    )
    assert decision.mode == "CAUTION"
    assert bid_size == 6
    assert ask_size == 6
    assert ask_price - bid_price > 0.02


def test_calibrated_volatility_caution_suppresses_new_quotes():
    controller = ToxicityController(Config())
    decision = controller.evaluate(features(volatility=0.0005), 0, 10_000.0)
    _, bid_size, _, ask_size = controller.apply_to_quote(
        decision, 99.9, 10, 100.1, 10, 0, 100.0
    )
    assert decision.mode == "CAUTION"
    assert bid_size == 0
    assert ask_size == 0


def test_extreme_volatility_halts_new_risk_at_flat_inventory():
    controller = ToxicityController(Config())
    decision = controller.evaluate(features(volatility=0.002), 0, 10_000.0)
    _, bid_size, _, ask_size = controller.apply_to_quote(
        decision, 99.9, 10, 100.1, 10, 0, 100.0
    )
    assert decision.mode == "VOLATILITY_HALT"
    assert bid_size == 0
    assert ask_size == 0


def test_extreme_volatility_allows_only_small_risk_reducing_quote():
    controller = ToxicityController(Config())
    decision = controller.evaluate(features(volatility=0.002), 8, 10_000.0)
    _, bid_size, _, ask_size = controller.apply_to_quote(
        decision, 99.9, 10, 100.1, 10, 8, 100.0
    )
    assert bid_size == 0
    assert 0 < ask_size <= 8


def test_high_vpin_halts_new_risk():
    controller = ToxicityController(Config())
    decision = controller.evaluate(features(vpin=0.95), 0, 10_000.0)
    assert decision.mode == "VPIN_HALT"
    assert decision.block_bid and decision.block_ask


def test_drawdown_breaker_latches_until_reset():
    controller = ToxicityController(Config())
    controller.evaluate(features(), 0, 10_000.0)
    decision = controller.evaluate(features(), 0, 8_900.0)
    assert decision.session_halted
    assert decision.mode == "SESSION_HALT"

    recovered = controller.evaluate(features(), 0, 9_900.0)
    assert recovered.session_halted
    assert recovered.block_bid and recovered.block_ask

    controller.reset()
    reset_decision = controller.evaluate(features(), 0, 9_900.0)
    assert not reset_decision.session_halted


def test_neutral_market_keeps_default_quote_sizes():
    controller = ToxicityController(Config())
    decision = controller.evaluate(features(), 0, 10_000.0)
    _, bid_size, _, ask_size = controller.apply_to_quote(
        decision, 99.9, 10, 100.1, 10, 0, 100.0
    )
    assert bid_size == 10
    assert ask_size == 10
    assert decision.spread_multiplier == 1.0


def test_stats_count_controller_triggers():
    controller = ToxicityController(Config())
    evaluate_repeated(controller, features(flow=1.0), n=4)
    controller.evaluate(features(volatility=0.002), 0, 10_000.0)
    controller.evaluate(features(vpin=0.95), 0, 10_000.0)
    stats = controller.stats_snapshot()
    assert stats["evaluations"] == 6
    assert stats["directional_buy_pressure"] >= 1
    assert stats["volatility_halt"] == 1
    assert stats["vpin_halt"] == 1


def test_widened_quotes_remain_on_strategy_tick_grid():
    controller = ToxicityController(Config())
    decision = controller.evaluate(features(volatility=0.0005), 0, 10_000.0)
    bid, _, ask, _ = controller.apply_to_quote(
        decision, 99.9937, 10, 100.0062, 10, 0, 100.0
    )
    assert round(bid / 0.001) == bid / 0.001
    assert round(ask / 0.001) == ask / 0.001
    assert bid < ask
