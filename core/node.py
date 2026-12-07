"""One independent DAARS00 participant and its local routing state."""
from __future__ import annotations

import logging
import math
import os
from time import time
from uuid import UUID

from config import DAARSConfig
from communication.routing_exchange import SummaryValidationError, serialize_summary, validate_summary
from core.models import DeviceIdentity, Message, MessageStatus, RoutingSummary
from directory.destination_directory import DestinationDirectory
from discovery.neighbour_manager import NeighbourManager
from mobility.encounter_tracker import EncounterTracker
from predictability.prophet_engine import ProphetEngine
from security.identity_verifier import IdentityVerifier, SimulatedIdentityVerifier

log = logging.getLogger(__name__)


class Node:
    def __init__(self, identity: DeviceIdentity | None = None, *, config: DAARSConfig | None = None,
                 verifier: IdentityVerifier | None = None, battery_percent: float = 100.0,
                 storage_capacity_bytes: int = 10_000_000):
        self.identity = identity or DeviceIdentity.generate()
        self.device_id = self.identity.device_id
        self.config = config or DAARSConfig()
        if not 0 <= battery_percent <= 100 or storage_capacity_bytes < 1:
            raise ValueError("battery and storage capacity are out of range")
        self.battery_capacity_mj = self.config.battery_capacity_mj
        self._battery_mj = self.battery_capacity_mj * battery_percent / 100.0
        self.storage_capacity_bytes = storage_capacity_bytes
        self.messages: dict[str, Message] = {}
        self.delivered_messages: dict[str, Message] = {}
        self.expired_ids: dict[str, float] = {}
        self.forwarding_reliability: dict[str, float] = {}
        self._received_sequences: dict[str, int] = {}
        self._received_acknowledgements: set[str] = set()
        self.peer_predictability: dict[str, dict[str, float]] = {}
        self.peer_prediction_confidence: dict[str, dict[str, float]] = {}
        self.peer_forwarding_reliability: dict[str, dict[str, float]] = {}
        self.peer_summary_at: dict[str, float] = {}
        self.peer_resources: dict[str, dict[str, float]] = {}
        self.peer_advertised_destinations: dict[str, set[str]] = {}
        self.peer_message_ids: dict[str, set[str]] = {}
        self.last_selected_by_destination: dict[str, str] = {}
        self._summary_sequence = 0
        self._payload_bytes = 0
        self.summary_bytes_sent = 0
        self.directory_advertisements_received = 0
        self.directory_advertisements_accepted = 0
        self.neighbours = NeighbourManager(self.config.neighbour_timeout_s, self.config.rssi_smoothing_alpha)
        self.directory = DestinationDirectory(self.device_id, self.config.directory_stale_after_s,
                                              self.config.directory_expire_after_s, self.config.protocol_version,
                                              self.config.max_route_hops, self.config.summary_future_skew_s)
        self.prophet = ProphetEngine(self.device_id, self.config.prophet_p_init, self.config.prophet_beta,
                                    self.config.prophet_gamma, self.config.prophet_aging_interval_s,
                                    self.config.prediction_confidence_encounter_target,
                                    self.config.prediction_confidence_recency_window_s)
        self.encounters = EncounterTracker(self.config.encounter_history_limit)
        self.verifier = verifier or SimulatedIdentityVerifier(self.device_id, os.urandom(32))

    @property
    def available_storage_bytes(self) -> int:
        return max(0, self.storage_capacity_bytes - self._payload_bytes)

    @property
    def buffer_percent(self) -> float:
        return 100.0 * self.available_storage_bytes / self.storage_capacity_bytes

    @property
    def battery_percent(self) -> float:
        return max(0.0, min(100.0, 100.0 * self._battery_mj / self.battery_capacity_mj))

    def consume_energy(self, energy_mj: float) -> None:
        self._battery_mj = max(0.0, self._battery_mj - max(0.0, energy_mj))

    def discover(self, peer_id: str, rssi: float = -65.0, now: float | None = None) -> bool:
        now = time() if now is None else now
        previous = self.neighbours.neighbours.get(peer_id)
        was_connected = bool(previous and previous.connection_status)
        self.neighbours.observe(peer_id, rssi, now, True)
        self.directory.observe_direct(peer_id, now, predictability=self.prophet.get(peer_id, now),
                                      confidence=self.prophet.confidence(peer_id, now))
        if not was_connected:
            self.prophet.direct_encounter(peer_id, now)
            self.encounters.connected(peer_id, now)
            log.info("%s discovered neighbour %s", self.device_id, peer_id)
        return not was_connected

    def disconnect(self, peer_id: str, now: float | None = None) -> None:
        now = time() if now is None else now
        record = self.neighbours.neighbours.get(peer_id)
        if record:
            record.connection_status = False
            record.connected_since = None
        self.directory.mark_disconnected(peer_id)
        self.encounters.disconnected(peer_id, now)

    def create_message(self, destination_device_id: str, payload: bytes | str, *, ttl_s: float = 3600.0,
                       priority: int = 0, replica_budget: int | None = None, now: float | None = None) -> Message:
        now = time() if now is None else now
        destination_device_id = str(UUID(destination_device_id))
        if destination_device_id == self.device_id:
            raise ValueError("destination cannot be the current node")
        if (not isinstance(now, (int, float)) or isinstance(now, bool)
                or not isinstance(ttl_s, (int, float)) or isinstance(ttl_s, bool)
                or not math.isfinite(now) or not math.isfinite(ttl_s)
                or not isinstance(payload, (str, bytes))):
            raise ValueError("creation time and TTL must be finite, and payload must be text or bytes")
        if type(priority) is not int:
            raise ValueError("priority must be an integer")
        data = payload.encode("utf-8") if isinstance(payload, str) else payload
        budget = self.config.initial_replica_budget if replica_budget is None else replica_budget
        if ttl_s <= 0 or type(budget) is not int or budget < 1:
            raise ValueError("TTL and replica budget must be positive")
        message = Message(self.device_id, destination_device_id, data, now, now + ttl_s, priority,
                          replica_budget=budget, status=MessageStatus.STORED, path=(self.device_id,))
        if not self._store(message):
            raise BufferError("insufficient local storage")
        return message

    def _store(self, message: Message) -> bool:
        if message.message_id in self.messages or message.message_id in self.delivered_messages:
            return False
        if len(message.payload) > self.available_storage_bytes:
            return False
        self.messages[message.message_id] = message
        self._payload_bytes += len(message.payload)
        return True

    def receive_message(self, message: Message, now: float | None = None) -> tuple[bool, str]:
        now = time() if now is None else now
        try:
            message.message_id = str(UUID(message.message_id))
            message.source_device_id = str(UUID(message.source_device_id))
            message.destination_device_id = str(UUID(message.destination_device_id))
        except (ValueError, TypeError, AttributeError):
            return False, "invalid identity or message ID"
        if not isinstance(message.path, (tuple, list)):
            return False, "message path must be a sequence"
        try:
            message.path = tuple(str(UUID(path_id)) for path_id in message.path)
        except (ValueError, TypeError, AttributeError):
            return False, "message path contains an invalid device identity"
        if message.previous_hop_device_id is not None:
            try:
                message.previous_hop_device_id = str(UUID(message.previous_hop_device_id))
            except (ValueError, TypeError, AttributeError):
                return False, "previous hop identity is invalid"
        if (not isinstance(message.created_at, (int, float)) or isinstance(message.created_at, bool)
                or not isinstance(message.expiry_at, (int, float)) or isinstance(message.expiry_at, bool)
                or not isinstance(now, (int, float)) or isinstance(now, bool)
                or not math.isfinite(message.created_at) or not math.isfinite(message.expiry_at) or not math.isfinite(now)
                or message.source_device_id == message.destination_device_id or message.expiry_at <= message.created_at
                or message.created_at > now + self.config.summary_future_skew_s
                or type(message.replica_budget) is not int or message.replica_budget < 1
                or type(message.priority) is not int or not isinstance(message.status, MessageStatus)
                or not message.path
                or message.path[0] != message.source_device_id or message.path[-1] != self.device_id
                or len(set(message.path)) != len(message.path)
                or len(message.path) > self.config.max_hops + 1
                or (len(message.path) > 1 and message.previous_hop_device_id != message.path[-2])
                or not isinstance(message.payload, bytes)):
            return False, "invalid source, path, previous hop, or payload"
        if message.fragment_count is not None and (type(message.fragment_count) is not int or message.fragment_count < 1
                                                   or type(message.fragment_index) is not int or message.fragment_index < 0
                                                   or message.fragment_index >= message.fragment_count):
            return False, "fragment information is invalid"
        if message.is_expired(now):
            self.expired_ids[message.message_id] = message.expiry_at
            return False, "message expired"
        if self.device_id in message.path[:-1]:
            return False, "loop or hop limit"
        if message.message_id in self.messages or message.message_id in self.delivered_messages or message.message_id in self.expired_ids:
            return False, "duplicate message"
        if self.device_id != message.destination_device_id and not self._store(message):
            return False, "insufficient storage"
        if self.device_id == message.destination_device_id:
            message.status = MessageStatus.DELIVERED
            message.delivered_at = now
            self.delivered_messages[message.message_id] = message
            return True, "delivered"
        return True, "stored"

    def remove_message(self, message_id: str, status: MessageStatus) -> None:
        message = self.messages.pop(message_id, None)
        if message:
            self._payload_bytes = max(0, self._payload_bytes - len(message.payload))
            message.status = status

    def expire_messages(self, now: float | None = None) -> list[str]:
        now = time() if now is None else now
        expired = []
        for message_id, message in list(self.messages.items()):
            if message.is_expired(now):
                self.remove_message(message_id, MessageStatus.EXPIRED)
                self.expired_ids[message_id] = message.expiry_at
                expired.append(message_id)
        self.expired_ids = {key: expiry for key, expiry in self.expired_ids.items()
                            if now < expiry + self.config.expired_metadata_retention_s}
        self.directory.cleanup(now)
        return expired

    def generate_summary(self, now: float | None = None) -> RoutingSummary:
        now = time() if now is None else now
        self._summary_sequence += 1
        directory = self.directory.export_summary(now)
        for item in directory:
            destination = item["destination_device_id"]
            item["predictability"] = self.prophet.get(destination, now)
            item["prediction_confidence"] = self.prophet.confidence(destination, now)
        summary = RoutingSummary(
            sender_device_id=self.device_id,
            sequence_number=self._summary_sequence,
            generated_at=now,
            protocol_version=self.config.protocol_version,
            predictability=self.prophet.snapshot(now),
            prediction_confidence={key: self.prophet.confidence(key, now) for key in self.prophet.values},
            forwarding_reliability=dict(self.forwarding_reliability),
            available_buffer_percentage=self.buffer_percent,
            battery_percentage=self.battery_percent,
            directory=directory,
        )
        summary.signature = self.verifier.sign(self.device_id, summary.unsigned_dict())
        return summary

    def receive_summary(self, peer_id: str, raw: bytes | dict | RoutingSummary, now: float | None = None) -> bool:
        now = time() if now is None else now
        record = self.neighbours.neighbours.get(peer_id)
        if record is None or not record.connection_status:
            return False
        if isinstance(raw, RoutingSummary):
            raw = serialize_summary(raw)
        try:
            unsigned, signature = validate_summary(raw, peer_id=peer_id, protocol_version=self.config.protocol_version,
                                                   now=now, max_age_s=self.config.summary_max_age_s,
                                                   max_bytes=self.config.summary_max_bytes,
                                                   max_entries=self.config.max_summary_entries,
                                                   future_skew_s=self.config.summary_future_skew_s)
        except SummaryValidationError as exc:
            log.warning("rejected routing summary from %s: %s", peer_id, exc)
            return False
        sequence = unsigned["sequence_number"]
        if sequence <= self._received_sequences.get(peer_id, 0):
            return False
        if not self.verifier.verify(peer_id, unsigned, signature):
            log.warning("rejected unauthenticated summary from %s", peer_id)
            return False
        self._received_sequences[peer_id] = sequence
        self.peer_predictability[peer_id] = dict(unsigned["predictability"])
        self.peer_prediction_confidence[peer_id] = dict(unsigned["prediction_confidence"])
        self.peer_summary_at[peer_id] = float(unsigned["generated_at"])
        self.peer_forwarding_reliability[peer_id] = dict(unsigned["forwarding_reliability"])
        self.peer_resources[peer_id] = {"battery_percentage": float(unsigned["battery_percentage"]),
                                        "available_buffer_percentage": float(unsigned["available_buffer_percentage"])}
        self.peer_advertised_destinations[peer_id] = {item["destination_device_id"] for item in unsigned["directory"]
                                                       if isinstance(item, dict) and isinstance(item.get("destination_device_id"), str)}
        self.prophet.receive_summary(peer_id, sequence, unsigned["predictability"], now)
        accepted = self.directory.merge_advertisements(peer_id, unsigned["directory"], sequence, now)
        self.directory_advertisements_received += len(unsigned["directory"])
        self.directory_advertisements_accepted += accepted
        log.debug("%s merged %d directory advertisements from %s", self.device_id, accepted, peer_id)
        return True

    def exchange_with(self, peer: "Node", now: float | None = None) -> tuple[bool, bool]:
        now = time() if now is None else now
        peer_summary = peer.generate_summary(now)
        self_summary = self.generate_summary(now)
        peer_bytes = len(serialize_summary(peer_summary))
        self_bytes = len(serialize_summary(self_summary))
        self.summary_bytes_sent += peer_bytes
        peer.summary_bytes_sent += self_bytes
        left = self.receive_summary(peer.device_id, peer_summary, now)
        right = peer.receive_summary(self.device_id, self_summary, now)
        return left, right

    def get_destination_directory(self, now: float | None = None) -> list[dict]:
        return self.directory.get_destination_directory(now)

    def get_direct_destinations(self, now: float | None = None):
        return self.directory.get_direct_destinations(now)

    def get_indirect_destinations(self, now: float | None = None):
        return self.directory.get_indirect_destinations(now)

    def get_stale_destinations(self, now: float | None = None):
        return self.directory.get_stale_destinations(now)
