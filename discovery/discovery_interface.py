"""Transport-independent neighbour-discovery contract and simulator implementation."""
from __future__ import annotations

from typing import Protocol
import math
import random


class DiscoveryInterface(Protocol):
    def scan(self, positions: dict[str, tuple[float, float]], rng: random.Random) -> dict[str, dict[str, float]]: ...


class SimulatedDiscoveryEngine:
    """Turns simulator-only positions into pairwise RSSI observations."""
    def __init__(self, range_m: float = 20.0):
        if range_m <= 0:
            raise ValueError("range must be positive")
        self.range_m = range_m

    def scan(self, positions: dict[str, tuple[float, float]], rng: random.Random) -> dict[str, dict[str, float]]:
        visible = {device_id: {} for device_id in positions}
        ids = sorted(positions)
        for index, left in enumerate(ids):
            for right in ids[index + 1:]:
                distance = math.dist(positions[left], positions[right])
                if distance <= self.range_m:
                    # Noise helps exercise smoothing. This RSSI estimate is not fed back as a distance.
                    rssi = -45.0 - 45.0 * distance / self.range_m + rng.uniform(-2.0, 2.0)
                    visible[left][right] = rssi
                    visible[right][left] = rssi
        return visible
