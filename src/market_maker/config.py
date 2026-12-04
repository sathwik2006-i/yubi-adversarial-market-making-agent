from dataclasses import dataclass, field
import os
from typing import Optional


@dataclass
class Config:
    """Configuration for the market-making agent."""

    # Risk parameters
    max_inventory: int = 100
    soft_inventory_limit: int = 80
    max_order_size: int = 10

    # Spread parameters. The slightly wider base quote was retained after
    # controlled five-seed synthetic tests improved directional markouts.
    base_spread: float = 0.015
    inventory_risk_aversion: float = 0.1
    volatility_window: int = 100

    # Toxicity detection
    vpin_bucket_volume: int = 1000
    vpin_threshold: float = 0.5
    hawkes_alpha: float = 0.5
    hawkes_beta: float = 1.0

    # Stateful toxicity controller thresholds. Volatility is per-event
    # rolling log-return standard deviation (not annualized).
    toxicity_flow_alpha: float = 0.35
    toxicity_flow_caution_threshold: float = 0.30
    toxicity_flow_block_threshold: float = 0.55
    # Calibrated defensive settings from the included synthetic research
    # report. Volatility caution intentionally reduces quote size sharply;
    # the official venue's cancel/zero-size semantics must be confirmed.
    toxicity_caution_size_multiplier: float = 0.05
    toxicity_reduce_only_multiplier: float = 0.05
    toxicity_volatility_caution: float = 0.00040
    toxicity_volatility_halt: float = 0.00075
    toxicity_vpin_caution: float = 0.65
    toxicity_vpin_halt: float = 0.85
    toxicity_caution_spread_multiplier: float = 5.0
    toxicity_halt_spread_multiplier: float = 6.0
    session_drawdown_limit: float = 0.10

    # Quote parameters
    min_quote_lifetime: int = 100
    cancel_threshold: float = 0.001

    # Outbound cancel actions use the project adapter's canonical wire shape.
    # Keep disabled until the official evaluator confirms this contract.
    emit_cancel_actions: bool = field(
        default_factory=lambda: os.getenv("YUBI_EMIT_CANCEL_ACTIONS", "0").strip().lower()
        in {"1", "true", "yes", "on"}
    )

    # RL optional
    use_rl: bool = False

    # Environment
    seed: Optional[int] = None
    log_level: str = "INFO"
