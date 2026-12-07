"""Metrics collected from actual simulator events."""
from __future__ import annotations

from dataclasses import dataclass, field
from statistics import mean


@dataclass
class SimulationMetrics:
    created: int = 0
    delivered: int = 0
    expired: int = 0
    transmissions: int = 0
    successful_transmissions: int = 0
    duplicate_transmissions: int = 0
    delivery_delays_s: list[float] = field(default_factory=list)
    delivery_hops: list[int] = field(default_factory=list)
    peak_buffer_percent: float = 0.0
    directory_updates: int = 0
    directory_unique_destinations: int = 0
    directory_coverage: float = 0.0
    average_directory_learning_delay_s: float = 0.0
    directory_update_overhead_bytes: int = 0
    stale_directory_entry_ratio: float = 0.0
    directory_propagation_success_rate: float = 0.0
    directory_lookup_time_ms: float = 0.0
    direct_indirect_classification_accuracy: float = 1.0
    energy_consumption_estimate_mj: float = 0.0

    @property
    def delivery_ratio(self) -> float:
        return self.delivered / self.created if self.created else 0.0

    @property
    def average_delay_s(self) -> float:
        return mean(self.delivery_delays_s) if self.delivery_delays_s else 0.0

    @property
    def p95_delay_s(self) -> float:
        if not self.delivery_delays_s:
            return 0.0
        values = sorted(self.delivery_delays_s)
        return values[max(0, int(0.95 * len(values) + 0.999) - 1)]

    @property
    def forwarding_overhead(self) -> float:
        return self.successful_transmissions / self.delivered if self.delivered else 0.0

    @property
    def duplicate_transmission_ratio(self) -> float:
        return self.duplicate_transmissions / self.transmissions if self.transmissions else 0.0

    @property
    def message_drop_ratio(self) -> float:
        return self.expired / self.created if self.created else 0.0
