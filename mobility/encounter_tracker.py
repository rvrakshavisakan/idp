"""Encounter statistics that do not require GPS or physical movement direction."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class EncounterStats:
    count: int = 0
    last_start: float | None = None
    last_end: float | None = None
    total_duration_s: float = 0.0
    intervals_s: list[float] = field(default_factory=list)
    active_since: float | None = None

    @property
    def mean_interval_s(self) -> float | None:
        return sum(self.intervals_s) / len(self.intervals_s) if self.intervals_s else None

    @property
    def regularity(self) -> float:
        if len(self.intervals_s) < 2:
            return 0.0
        mean = self.mean_interval_s or 0.0
        if mean <= 0:
            return 0.0
        variance = sum((value - mean) ** 2 for value in self.intervals_s) / len(self.intervals_s)
        return max(0.0, min(1.0, 1.0 - (variance ** 0.5) / mean))


class EncounterTracker:
    def __init__(self, history_limit: int = 20):
        self.history_limit = history_limit
        self.stats: dict[str, EncounterStats] = {}

    def connected(self, peer_id: str, now: float) -> None:
        stats = self.stats.setdefault(peer_id, EncounterStats())
        if stats.active_since is not None:
            return
        if stats.last_start is not None:
            stats.intervals_s.append(max(0.0, now - stats.last_start))
            stats.intervals_s = stats.intervals_s[-self.history_limit:]
        stats.count += 1
        stats.last_start = now
        stats.active_since = now

    def disconnected(self, peer_id: str, now: float) -> None:
        stats = self.stats.get(peer_id)
        if not stats or stats.active_since is None:
            return
        stats.total_duration_s += max(0.0, now - stats.active_since)
        stats.last_end = now
        stats.active_since = None

    def confidence(self, peer_id: str) -> float:
        stats = self.stats.get(peer_id)
        if not stats:
            return 0.0
        return min(1.0, 0.2 * min(stats.count, 5) + 0.2 * stats.regularity + 0.6 * min(1.0, stats.total_duration_s / 600.0))

    def as_dict(self, peer_id: str) -> dict:
        stats = self.stats.get(peer_id, EncounterStats())
        return {"count": stats.count, "last_start": stats.last_start, "last_end": stats.last_end,
                "total_duration_s": stats.total_duration_s, "mean_interval_s": stats.mean_interval_s,
                "regularity": stats.regularity}
