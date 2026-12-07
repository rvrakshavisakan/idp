"""Validated, configurable parameters for the DAARS00 prototype."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RoutingWeights:
    destination_progress: float = 0.35
    link_quality: float = 0.15
    forwarding_reliability: float = 0.20
    connection_stability: float = 0.10
    energy_availability: float = 0.10
    buffer_capacity: float = 0.10

    def __post_init__(self) -> None:
        values = tuple(self.__dict__.values())
        if any(value < 0 for value in values) or abs(sum(values) - 1.0) > 1e-9:
            raise ValueError("routing weights must be non-negative and sum to 1.0")


@dataclass(frozen=True)
class DAARSConfig:
    protocol_version: int = 1
    ble_range_m: float = 20.0
    neighbour_timeout_s: float = 90.0
    directory_stale_after_s: float = 300.0
    directory_expire_after_s: float = 86_400.0
    summary_max_age_s: float = 600.0
    summary_max_bytes: int = 256_000
    max_summary_entries: int = 10_000
    max_route_hops: int = 64
    summary_future_skew_s: float = 30.0
    expired_metadata_retention_s: float = 3_600.0
    rssi_smoothing_alpha: float = 0.35
    prophet_p_init: float = 0.75
    prophet_beta: float = 0.25
    prophet_gamma: float = 0.98
    prophet_aging_interval_s: float = 3_600.0
    reliability_alpha: float = 0.25
    max_destination_progress: float = 0.5
    min_battery_percent: float = 5.0
    min_utility: float = 0.12
    hysteresis_margin: float = 0.03
    initial_replica_budget: int = 1
    max_hops: int = 32
    min_prediction_confidence: float = 0.0
    allow_cold_start: bool = True
    cold_start_min_link_quality: float = 0.2
    prediction_confidence_encounter_target: int = 5
    prediction_confidence_recency_window_s: float = 604_800.0
    encounter_history_limit: int = 20
    battery_capacity_mj: float = 10_000.0
    radio_tx_energy_mj: float = 0.25
    radio_rx_energy_mj: float = 0.15
    weights: RoutingWeights = field(default_factory=RoutingWeights)

    def __post_init__(self) -> None:
        if self.protocol_version < 1 or self.ble_range_m <= 0 or self.neighbour_timeout_s <= 0:
            raise ValueError("protocol version, range, and neighbour timeout must be positive")
        if min(self.directory_stale_after_s, self.directory_expire_after_s,
               self.summary_max_age_s, self.prophet_aging_interval_s) <= 0:
            raise ValueError("directory, summary, and aging intervals must be positive")
        if self.directory_expire_after_s < self.directory_stale_after_s:
            raise ValueError("directory expiry must not precede the stale threshold")
        for name in ("prophet_p_init", "prophet_beta", "prophet_gamma", "reliability_alpha", "min_utility", "min_prediction_confidence", "cold_start_min_link_quality"):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be in [0, 1]")
        if not 0.0 <= self.min_battery_percent <= 100.0:
            raise ValueError("min_battery_percent must be in [0, 100]")
        if self.max_destination_progress <= 0 or self.hysteresis_margin < 0 or self.summary_max_bytes < 1:
            raise ValueError("progress scale and summary size must be positive; hysteresis cannot be negative")
        if self.battery_capacity_mj <= 0 or self.radio_tx_energy_mj < 0 or self.radio_rx_energy_mj < 0:
            raise ValueError("battery capacity must be positive and radio energy costs cannot be negative")
        if self.initial_replica_budget < 1 or self.max_hops < 1 or self.max_route_hops < 1 or self.max_summary_entries < 1:
            raise ValueError("replica budget and hop limit must be positive")
        if not 0.0 < self.rssi_smoothing_alpha <= 1.0:
            raise ValueError("rssi_smoothing_alpha must be in (0, 1]")
        if self.summary_future_skew_s < 0 or self.expired_metadata_retention_s < 0:
            raise ValueError("summary skew and duplicate metadata retention cannot be negative")
        if self.prediction_confidence_encounter_target < 1 or self.prediction_confidence_recency_window_s <= 0 or self.encounter_history_limit < 1:
            raise ValueError("confidence and encounter-history parameters must be positive")
