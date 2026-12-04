"""Tests for rolling trade-flow imbalance used by the toxicity filters."""

from market_maker.features.feature_engine import FeatureEngine


def _features(engine: FeatureEngine, trades: list[dict]) -> dict:
    return engine.get_features(
        bid={"price": 99.99, "size": 10},
        ask={"price": 100.01, "size": 10},
        trades=trades,
    )


def test_trade_imbalance_persists_through_no_trade_events_then_expires():
    engine = FeatureEngine()
    first = _features(engine, [{"size": 10, "is_buy": True, "price": 100.01}])
    assert first["trade_imbalance_event"] == 1.0
    assert first["trade_imbalance"] == 1.0

    for _ in range(19):
        current = _features(engine, [])
        assert current["trade_imbalance"] == 1.0

    expired = _features(engine, [])
    assert expired["trade_imbalance"] == 0.0
    assert expired["rolling_trade_buy_volume"] == 0


def test_equal_buy_and_sell_volume_produces_neutral_rolling_signal():
    engine = FeatureEngine()
    _features(engine, [{"size": 10, "is_buy": True, "price": 100.01}])
    result = _features(engine, [{"size": 10, "is_buy": False, "price": 99.99}])

    assert result["trade_imbalance_event"] == -1.0
    assert result["trade_imbalance"] == 0.0
    assert result["rolling_trade_buy_volume"] == 10
    assert result["rolling_trade_sell_volume"] == 10


def test_rolling_trade_imbalance_is_volume_weighted_and_bounded():
    engine = FeatureEngine()
    _features(engine, [{"size": 30, "is_buy": True, "price": 100.01}])
    result = _features(engine, [{"size": 10, "is_buy": False, "price": 99.99}])

    assert result["trade_imbalance"] == 0.5
    assert -1.0 <= result["trade_imbalance"] <= 1.0
