"""A node-local directory of observed and advertised destinations."""
from __future__ import annotations

import math
from time import time
from uuid import UUID
from typing import Iterable

from core.models import DirectoryEntry, Reachability, RouteAdvertisement


class DestinationDirectory:
    """Distributed local view; indirect advertisements are never live links."""

    def __init__(self, owner_id: str, stale_after_s: float = 300.0, expire_after_s: float = 86_400.0,
                 protocol_version: int = 1, max_route_hops: int = 64, future_skew_s: float = 30.0):
        self.owner_id = owner_id
        self.stale_after_s = stale_after_s
        self.expire_after_s = expire_after_s
        self.protocol_version = protocol_version
        self.max_route_hops = max_route_hops
        self.future_skew_s = future_skew_s
        self._entries: dict[str, DirectoryEntry] = {}
        self._direct: dict[str, float] = {}
        self._uncertain: set[str] = set()

    def observe_direct(self, device_id: str, now: float | None = None, identity_reference: str | None = None, predictability: float = 0.0, confidence: float = 0.0) -> None:
        now = time() if now is None else now
        if device_id == self.owner_id:
            return
        existing = self._entries.get(device_id)
        first = existing.first_discovered_at if existing else now
        self._direct[device_id] = now
        self._uncertain.discard(device_id)
        route = RouteAdvertisement(device_id, (self.owner_id, device_id), self.owner_id, 0, now, now, predictability, confidence, 1.0, self.protocol_version, identity_reference)
        candidates = dict(existing.route_candidates) if existing else {}
        candidates[device_id] = route
        self._entries[device_id] = DirectoryEntry(
            destination_device_id=device_id,
            identity_reference=identity_reference,
            first_discovered_at=first,
            last_updated_at=now,
            last_confirmed_at=now,
            reachability_status=Reachability.DIRECTLY_REACHABLE,
            hop_count=1,
            next_hop_device_id=device_id,
            advertised_by_device_id=None,
            route_candidates=candidates,
            destination_predictability=predictability,
            prediction_confidence=confidence,
            routing_information_freshness=1.0,
            route_confidence=1.0,
            protocol_version=self.protocol_version,
        )

    def mark_disconnected(self, device_id: str) -> None:
        if self._direct.pop(device_id, None) is not None:
            entry = self._entries.get(device_id)
            if entry:
                entry.route_candidates.pop(device_id, None)
                if entry.route_candidates:
                    self._uncertain.discard(device_id)
                    best = max(entry.route_candidates.values(), key=lambda r: (r.route_confidence, r.updated_at, -r.hop_count))
                    entry.last_updated_at = best.updated_at
                    entry.last_confirmed_at = best.last_confirmed_at
                    entry.hop_count = best.hop_count
                    entry.next_hop_device_id = best.path[1] if len(best.path) > 1 else None
                    entry.advertised_by_device_id = best.advertised_by_device_id
                    entry.destination_predictability = best.predictability
                    entry.prediction_confidence = best.prediction_confidence
                    entry.route_confidence = best.route_confidence
                    entry.reachability_status = Reachability.KNOWN_INDIRECT
                else:
                    self._uncertain.add(device_id)
                    entry.hop_count = None
                    entry.next_hop_device_id = None
                    entry.route_confidence = 0.0
                    entry.reachability_status = Reachability.STALE_OR_UNCERTAIN

    def merge_advertisements(self, advertiser_id: str, advertisements: Iterable[dict], sequence: int, now: float | None = None) -> int:
        now = time() if now is None else now
        accepted = 0
        for raw in advertisements:
            try:
                dest = raw["destination_device_id"]
                if not isinstance(raw["path"], (list, tuple)):
                    continue
                path = tuple(raw["path"])
                updated_at = float(raw["updated_at"])
                last_confirmed_raw = raw.get("last_confirmed_at")
                last_confirmed = float(last_confirmed_raw) if last_confirmed_raw is not None else None
                predictability = float(raw.get("predictability", 0.0))
                pred_conf = float(raw.get("prediction_confidence", 0.0))
                route_conf = float(raw.get("route_confidence", 0.0))
                version = raw.get("protocol_version", self.protocol_version)
                identity_ref = raw.get("identity_reference")
            except (KeyError, TypeError, ValueError):
                continue
            try:
                UUID(dest)
                for path_id in path:
                    UUID(path_id)
            except (ValueError, TypeError, AttributeError):
                continue
            if (not isinstance(dest, str) or dest == self.owner_id or not path or path[0] != advertiser_id
                    or path[-1] != dest or len(set(path)) != len(path) or self.owner_id in path
                    or len(path) - 1 > self.max_route_hops or not 0.0 <= predictability <= 1.0
                    or not 0.0 <= pred_conf <= 1.0 or not 0.0 <= route_conf <= 1.0
                    or not math.isfinite(updated_at) or updated_at > now + self.future_skew_s or now - updated_at > self.expire_after_s
                    or (last_confirmed is not None and (not math.isfinite(last_confirmed) or last_confirmed > now + self.future_skew_s))
                    or type(version) is not int or version != self.protocol_version
                    or (identity_ref is not None and (not isinstance(identity_ref, str) or len(identity_ref) > 256))):
                continue
            full_path = (self.owner_id,) + path
            if len(full_path) - 1 > self.max_route_hops or len(set(full_path)) != len(full_path):
                continue
            advertisement = RouteAdvertisement(dest, full_path, advertiser_id, sequence, updated_at,
                                                last_confirmed,
                                                predictability, pred_conf, route_conf, version, identity_ref)
            old = self._entries.get(dest)
            if dest in self._direct:
                # Keep advertised alternatives in reserve without downgrading a live local link.
                if old:
                    old.route_candidates[advertiser_id] = advertisement
                accepted += 1
                continue
            self._uncertain.discard(dest)
            first = old.first_discovered_at if old else now
            candidate_key = advertiser_id
            if old and candidate_key in old.route_candidates:
                previous = old.route_candidates[candidate_key]
                # Prefer a newer advertisement; for equal timestamps keep the shorter route.
                if (updated_at, -advertisement.hop_count, sequence) < (previous.updated_at, -previous.hop_count, previous.sequence_number):
                    continue
            candidates = dict(old.route_candidates) if old else {}
            candidates[candidate_key] = advertisement
            best = max(candidates.values(), key=lambda r: (r.route_confidence, r.updated_at, -r.hop_count))
            self._entries[dest] = DirectoryEntry(
                destination_device_id=dest,
                identity_reference=identity_ref or (old.identity_reference if old else None),
                first_discovered_at=first,
                last_updated_at=max(updated_at, old.last_updated_at if old else updated_at),
                last_confirmed_at=max((v for v in [last_confirmed, old.last_confirmed_at if old else None] if v is not None), default=None),
                reachability_status=Reachability.KNOWN_INDIRECT,
                hop_count=best.hop_count,
                next_hop_device_id=best.path[1] if len(best.path) > 1 else None,
                advertised_by_device_id=best.advertised_by_device_id,
                route_candidates=candidates,
                destination_predictability=predictability if updated_at >= (old.last_updated_at if old else 0) else old.destination_predictability,
                prediction_confidence=pred_conf if updated_at >= (old.last_updated_at if old else 0) else old.prediction_confidence,
                routing_information_freshness=self._freshness(updated_at, now),
                route_confidence=best.route_confidence,
                encounter_information=dict(old.encounter_information) if old else {},
                protocol_version=version,
            )
            accepted += 1
        return accepted

    def export_summary(self, now: float | None = None) -> list[dict]:
        now = time() if now is None else now
        result: list[dict] = []
        for dest, entry in self._entries.items():
            if dest == self.owner_id or now - entry.last_updated_at > self.expire_after_s:
                continue
            for route in entry.route_candidates.values():
                if self.owner_id not in route.path or route.path[0] != self.owner_id:
                    continue
                result.append({
                    "destination_device_id": dest,
                    "path": list(route.path),
                    "updated_at": route.updated_at,
                    "last_confirmed_at": route.last_confirmed_at,
                    "predictability": entry.destination_predictability,
                    "prediction_confidence": entry.prediction_confidence,
                    "route_confidence": route.route_confidence,
                    "protocol_version": self.protocol_version,
                    "identity_reference": entry.identity_reference,
                })
        return result

    def refresh_direct(self, connected_ids: set[str], now: float | None = None) -> None:
        now = time() if now is None else now
        for device_id in list(self._direct):
            if device_id not in connected_ids:
                self._direct.pop(device_id, None)
        for device_id in connected_ids:
            if device_id != self.owner_id:
                # Preserve the original first-seen time where possible.
                existing = self._entries.get(device_id)
                self.observe_direct(device_id, now, existing.identity_reference if existing else None,
                                    existing.destination_predictability if existing else 0.0,
                                    existing.prediction_confidence if existing else 0.0)

    def cleanup(self, now: float | None = None) -> list[str]:
        now = time() if now is None else now
        expired = [key for key, entry in self._entries.items() if key not in self._direct and now - entry.last_updated_at > self.expire_after_s]
        for key in expired:
            self._entries.pop(key, None)
        for key, entry in self._entries.items():
            if key not in self._direct and (key in self._uncertain or now - entry.last_updated_at > self.stale_after_s):
                entry.reachability_status = Reachability.STALE_OR_UNCERTAIN
                entry.routing_information_freshness = self._freshness(entry.last_updated_at, now)
        return expired

    def get_all_known_destinations(self, now: float | None = None) -> list[DirectoryEntry]:
        self.cleanup(now)
        return sorted(self._entries.values(), key=lambda e: (e.reachability_status.value, e.destination_device_id))

    def get_destination_directory(self, now: float | None = None) -> list[dict]:
        return [self.to_public_dict(entry, now) for entry in self.get_all_known_destinations(now)]

    def get_direct_destinations(self, now: float | None = None) -> list[DirectoryEntry]:
        return [e for e in self.get_all_known_destinations(now) if e.reachability_status == Reachability.DIRECTLY_REACHABLE]

    def get_indirect_destinations(self, now: float | None = None) -> list[DirectoryEntry]:
        return [e for e in self.get_all_known_destinations(now) if e.reachability_status == Reachability.KNOWN_INDIRECT]

    def get_stale_destinations(self, now: float | None = None) -> list[DirectoryEntry]:
        return [e for e in self.get_all_known_destinations(now) if e.reachability_status == Reachability.STALE_OR_UNCERTAIN]

    def lookup(self, device_id: str, now: float | None = None) -> DirectoryEntry | None:
        self.cleanup(now)
        return self._entries.get(device_id)

    def to_public_dict(self, entry: DirectoryEntry, now: float | None = None) -> dict:
        now = time() if now is None else now
        age = max(0.0, now - entry.last_updated_at)
        status = Reachability.DIRECTLY_REACHABLE if entry.destination_device_id in self._direct else (
            Reachability.STALE_OR_UNCERTAIN if entry.destination_device_id in self._uncertain or age > self.stale_after_s else Reachability.KNOWN_INDIRECT)
        candidates = sorted(entry.route_candidates.values(), key=lambda r: (r.route_confidence, r.updated_at, -r.hop_count), reverse=True)
        best = candidates[0] if candidates else None
        return {
            "device_id": entry.destination_device_id,
            "identity_reference": entry.identity_reference,
            "status": status.value,
            "hop_count": 1 if status == Reachability.DIRECTLY_REACHABLE else (best.hop_count if best else entry.hop_count),
            "next_hop_device_id": entry.destination_device_id if status == Reachability.DIRECTLY_REACHABLE else (best.path[1] if best and len(best.path) > 1 else entry.next_hop_device_id),
            "advertised_by_device_id": entry.advertised_by_device_id,
            "last_updated_at": entry.last_updated_at,
            "last_confirmed_at": entry.last_confirmed_at,
            "routing_information_freshness": self._freshness(entry.last_updated_at, now),
            "destination_predictability": entry.destination_predictability,
            "prediction_confidence": entry.prediction_confidence,
            "route_confidence": best.route_confidence if best else entry.route_confidence,
            "alternative_next_hops": sorted({r.path[1] for r in candidates if len(r.path) > 1}),
            "route_paths": [list(r.path) for r in candidates],
            "protocol_version": entry.protocol_version,
        }

    def _freshness(self, updated_at: float, now: float) -> float:
        if self.expire_after_s <= 0:
            return 0.0
        return max(0.0, min(1.0, 1.0 - max(0.0, now - updated_at) / self.expire_after_s))
