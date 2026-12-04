"""Tests for rolling depth-normalized order-flow imbalance."""

from market_maker.features.feature_engine import FeatureEngine


def test_normalized_ofi_is_bounded_and_detects_bid_depth_increase():
    engine = FeatureEngine()
    first = engine.update_normalized_ofi(100.0, 10, 101.0, 10)
    second = engine.update_normalized_ofi(100.0, 20, 101.0, 10)

    assert first == 0.0
    assert 0.0 < second <= 1.0


def test_normalized_ofi_detects_ask_depth_decrease_as_buy_pressure():
    engine = FeatureEngine()
    engine.update_normalized_ofi(100.0, 10, 101.0, 20)
    signal = engine.update_normalized_ofi(100.0, 10, 101.0, 5)

    assert signal > 0.0
    assert signal <= 1.0


def test_normalized_ofi_handles_missing_or_crossed_book_safely():
    engine = FeatureEngine()
    initial = engine.update_normalized_ofi(100.0, 10, 101.0, 10)

    assert engine.update_normalized_ofi(None, 0, 101.0, 10) == initial
    assert engine.update_normalized_ofi(102.0, 10, 101.0, 10) == initial
