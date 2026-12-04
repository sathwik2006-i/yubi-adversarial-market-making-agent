"""Unit tests for feature engine."""

import pytest
from market_maker.features.feature_engine import FeatureEngine


def test_micro_price_basic():
    """Test micro-price calculation using PDF formula: (bid_price * ask_size + ask_price * bid_size) / total_size"""
    engine = FeatureEngine()

    # Equal sizes: (100*10 + 101*10) / 20 = 1005/20 = 100.5
    price, valid = engine.micro_price(100.0, 101.0, 10, 10)
    assert abs(price - 100.5) < 0.01
    assert valid

    # Large bid size: (100*10 + 101*100) / 110 = 11100/110 = 100.91
    price, valid = engine.micro_price(100.0, 101.0, 100, 10)
    expected = (100 * 10 + 101 * 100) / 110  # = 100.91
    assert abs(price - expected) < 0.01

    # Large ask size: (100*100 + 101*10) / 110 = 11010/110 = 100.09
    price, valid = engine.micro_price(100.0, 101.0, 10, 100)
    expected = (100 * 100 + 101 * 10) / 110  # = 100.09
    assert abs(price - expected) < 0.01


def test_micro_price_zero_volume():
    """Test micro-price fallback on zero volume."""
    engine = FeatureEngine()

    price, valid = engine.micro_price(100.0, 101.0, 0, 0)
    assert price == 100.5
    assert not valid


def test_ofi_calculation():
    """Test OFI calculation."""
    engine = FeatureEngine()

    # Initial state - first call returns 0 (no previous state for OFI change)
    ofi = engine.update_ofi(100.0, 10, 101.0, 10)
    assert ofi == 0.0  # First call, no change

    # Second call: bid price up (101 >= 100) adds bid_size, ask price same (101 <= 101) adds ask_size
    # OFI += 15 + 10 = 25
    ofi = engine.update_ofi(101.0, 15, 101.0, 10)
    assert ofi == 25

    # Third call: bid same (101 >= 101) adds bid_size, ask down (100 < 101) adds ask_size
    # OFI += 15 + 10 = 25, total = 50
    ofi = engine.update_ofi(101.0, 15, 100.0, 10)
    assert ofi == 50


def test_vpin_bucket():
    """Test VPIN bucket filling."""
    engine = FeatureEngine(vpinn_bucket_volume=100)

    # Add volume, not enough to fill bucket
    vpin = engine.update_vpin(30, 20)
    assert vpin == 0.0  # Not enough volume

    # Add more to fill bucket (total 30+20=50, need 100)
    vpin = engine.update_vpin(40, 30)
    # Bucket should be full now: total=100
    # VPIN = |buy - sell| / total = |70 - 50| / 100 = 0.2
    assert abs(vpin - 0.2) < 0.1


def test_quote_size_inventory_skew():
    """Test quote size adjustment for inventory."""
    from market_maker.config import Config
    from market_maker.strategy.avellaneda_stoikov import AvellanedaStoikov

    config = Config()
    strategy = AvellanedaStoikov(config)

    # Normal inventory
    bid, ask = strategy.quote_size(0, 10)
    assert bid == 10
    assert ask == 10

    # Long position
    bid, ask = strategy.quote_size(90, 10)
    assert bid < ask  # Reduce buy size when long

    # Short position
    bid, ask = strategy.quote_size(-90, 10)
    assert ask < bid  # Reduce sell size when short