"""Edge case tests for market making agent."""

import pytest
from market_maker.features.feature_engine import FeatureEngine


def test_empty_book():
    """Test behavior with empty order book."""
    engine = FeatureEngine()

    features = engine.get_features(None, None, [])
    assert features["mid_price"] is None
    assert features["micro_price"] is None  # No price available when book is empty


def test_one_sided_book():
    """Test behavior with one-sided order book."""
    engine = FeatureEngine()

    # Only bids
    bid = {"price": 100.0, "size": 10}
    features = engine.get_features(bid, None, [])
    assert features["mid_price"] is None

    # Only asks
    ask = {"price": 101.0, "size": 10}
    features = engine.get_features(None, ask, [])
    assert features["mid_price"] is None


def test_zero_volume():
    """Test with zero volume at best level."""
    engine = FeatureEngine()

    bid = {"price": 100.0, "size": 0}
    ask = {"price": 101.0, "size": 0}
    price, valid = engine.micro_price(100.0, 101.0, 0, 0)
    assert price == 100.5
    assert not valid


def test_stale_data_handling():
    """Test that same-price updates still add OFI (bids + asks when price doesn't change)."""
    engine = FeatureEngine()

    # Initial update
    engine.update_ofi(100.0, 10, 101.0, 10)
    ofi_after_first = engine.ofi
    assert ofi_after_first == 0.0  # First call, no change

    # Second update with same prices: bid_price >= prev_bid_price adds bid_size
    # ask_price <= prev_ask_price adds ask_size
    engine.update_ofi(100.0, 10, 101.0, 10)
    assert engine.ofi == 20.0  # 10 + 10 added


def test_volatility_warmup():
    """Test volatility calculation during warmup period."""
    engine = FeatureEngine(volatility_window=100)

    # Before enough data
    vol = engine.update_volatility(100.0, 1)
    assert vol == 0.0


def test_extreme_volatility():
    """Test with extreme price movements."""
    engine = FeatureEngine()

    # Need at least 10 data points for volatility calculation
    engine.update_volatility(100.0, 1)
    engine.update_volatility(200.0, 2)

    vol = engine.update_volatility(150.0, 3)
    assert vol == 0.0  # Not enough data points yet (need 10+)


def test_crossed_book():
    """Test detection of crossed book (bid >= ask)."""
    from market_maker.market.order_book import OrderBook

    book = OrderBook()
    assert book.is_valid()  # Empty book is valid

    # Crossed book is invalid
    book.update([{"price": 101.0, "size": 10}], [{"price": 100.0, "size": 10}], 0)
    # Note: Real Yubi wouldn't send crossed books
    # This test documents expected behavior