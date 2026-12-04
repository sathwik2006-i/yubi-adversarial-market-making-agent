"""Tests for directional flow blocking in the quote strategy."""

from market_maker.config import Config
from market_maker.strategy.avellaneda_stoikov import AvellanedaStoikov


def _features(trade_imbalance: float) -> dict:
    return {
        "micro_price": 100.0,
        "mid_price": 100.0,
        "volatility": 0.0001,
        "ofi": 0.0,
        "vpin": 0.0,
        "trade_imbalance": trade_imbalance,
    }


def test_buy_pressure_blocks_ask_when_flat_or_short():
    strategy = AvellanedaStoikov(Config())
    _, _, _, ask_size = strategy.calculate_quotes(_features(1.0), 0, 10000.0)
    assert ask_size == 0


def test_sell_pressure_blocks_bid_when_flat_or_long():
    strategy = AvellanedaStoikov(Config())
    _, bid_size, _, _ = strategy.calculate_quotes(_features(-1.0), 0, 10000.0)
    assert bid_size == 0


def test_inventory_limit_blocks_exposure_increasing_side():
    strategy = AvellanedaStoikov(Config())
    _, bid_size, _, _ = strategy.calculate_quotes(_features(0.0), 99, 10000.0)
    assert bid_size == 0

    _, _, _, ask_size = strategy.calculate_quotes(_features(0.0), -99, 10000.0)
    assert ask_size == 0
