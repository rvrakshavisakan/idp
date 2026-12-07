"""PROPHET-inspired encounter predictability with aging and confidence."""
from __future__ import annotations

from time import time


class ProphetEngine:
    def __init__(self, owner_id: str, p_init: float = 0.75, beta: float = 0.25, gamma: float = 0.98,
                 aging_interval_s: float = 3600.0, confidence_encounter_target: int = 5,
                 confidence_recency_window_s: float = 604_800.0):
        self.owner_id = owner_id
        self.p_init = p_init
        self.beta = beta
        self.gamma = gamma
        self.aging_interval_s = aging_interval_s
        self.confidence_encounter_target = confidence_encounter_target
        self.confidence_recency_window_s = confidence_recency_window_s
        self.values: dict[str, float] = {}
        self.last_updated: dict[str, float] = {}
        self.encounter_count: dict[str, int] = {}
        self.last_summary_sequence: dict[str, int] = {}
        self._last_aged_at: float | None = None

    def direct_encounter(self, peer_id: str, now: float | None = None) -> float:
        now = time() if now is None else now
        self.age(now)
        old = self.values.get(peer_id, 0.0)
        value = old + (1.0 - old) * self.p_init
        self.values[peer_id] = min(1.0, value)
        self.last_updated[peer_id] = now
        self.encounter_count[peer_id] = self.encounter_count.get(peer_id, 0) + 1
        return self.values[peer_id]

    def receive_summary(self, peer_id: str, sequence: int, advertised: dict[str, float], now: float | None = None) -> bool:
        now = time() if now is None else now
        if sequence <= self.last_summary_sequence.get(peer_id, -1):
            return False
        self.last_summary_sequence[peer_id] = sequence
        p_ab = self.get(peer_id, now)
        for destination, raw_value in advertised.items():
            if destination in {self.owner_id, peer_id} or not isinstance(raw_value, (int, float)):
                continue
            p_bd = max(0.0, min(1.0, float(raw_value)))
            p_old = self.get(destination, now)
            self.values[destination] = min(1.0, max(0.0, p_old + (1.0 - p_old) * p_ab * p_bd * self.beta))
            self.last_updated[destination] = now
        return True

    def age(self, now: float | None = None) -> None:
        now = time() if now is None else now
        if self._last_aged_at is None:
            self._last_aged_at = now
            return
        intervals = int(max(0.0, now - self._last_aged_at) // self.aging_interval_s)
        if intervals <= 0:
            return
        factor = self.gamma ** intervals
        self.values = {key: max(0.0, min(1.0, value * factor)) for key, value in self.values.items()}
        self._last_aged_at += intervals * self.aging_interval_s

    def get(self, device_id: str, now: float | None = None) -> float:
        self.age(now)
        return self.values.get(device_id, 0.0)

    def confidence(self, device_id: str, now: float | None = None, summary_freshness: float = 1.0) -> float:
        now = time() if now is None else now
        count_score = min(1.0, self.encounter_count.get(device_id, 0) / self.confidence_encounter_target)
        recency = max(0.0, min(1.0, 1.0 - max(0.0, now - self.last_updated.get(device_id, 0.0)) / self.confidence_recency_window_s))
        return max(0.0, min(1.0, (0.55 * count_score + 0.45 * recency) * summary_freshness))

    def snapshot(self, now: float | None = None) -> dict[str, float]:
        self.age(now)
        return dict(self.values)
