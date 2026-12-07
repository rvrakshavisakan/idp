"""Simulated discovery and local neighbour state."""
from __future__ import annotations

from time import time

from core.models import NeighbourRecord


class NeighbourManager:
    def __init__(self, timeout_s: float = 90.0, rssi_smoothing: float = 0.35):
        self.timeout_s = timeout_s
        self.rssi_smoothing = rssi_smoothing
        self.neighbours: dict[str, NeighbourRecord] = {}

    @staticmethod
    def link_quality_from_rssi(rssi: float) -> float:
        # An application-level monotonic estimate, not a distance estimate.
        return max(0.0, min(1.0, (rssi + 100.0) / 60.0))

    def observe(self, device_id: str, rssi: float, now: float | None = None, connected: bool = True) -> NeighbourRecord:
        now = time() if now is None else now
        old = self.neighbours.get(device_id)
        if old is None:
            quality = self.link_quality_from_rssi(rssi)
            record = NeighbourRecord(device_id, rssi, now, now, connected, 0.5, quality, 1, now if connected else None, now if connected else None)
        else:
            old.rssi = self.rssi_smoothing * rssi + (1 - self.rssi_smoothing) * old.rssi
            old.last_seen = now
            old.encounter_count += 1
            old.estimated_link_quality = self.link_quality_from_rssi(old.rssi)
            if connected and not old.connection_status:
                old.connected_since = now
            if connected:
                old.last_connected_at = now
            old.connection_status = connected
            record = old
        self.neighbours[device_id] = record
        return record

    def update_connections(self, visible: dict[str, float], now: float | None = None) -> tuple[set[str], set[str]]:
        now = time() if now is None else now
        previous = {key for key, value in self.neighbours.items() if value.connection_status}
        current = set(visible)
        for device_id, rssi in visible.items():
            self.observe(device_id, rssi, now, True)
        for device_id in previous - current:
            record = self.neighbours[device_id]
            record.connection_status = False
            record.connected_since = None
        return current - previous, previous - current

    def expire(self, now: float | None = None) -> list[str]:
        now = time() if now is None else now
        expired = [key for key, value in self.neighbours.items() if now - value.last_seen > self.timeout_s]
        for key in expired:
            del self.neighbours[key]
        return expired

    def connected(self) -> list[NeighbourRecord]:
        return [record for record in self.neighbours.values() if record.connection_status]

