"""Application-level identities and serializable DAARS00 data models."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from time import time
from uuid import UUID, uuid4


@dataclass(frozen=True)
class DeviceIdentity:
    device_id: str
    created_at: float = field(default_factory=time)
    public_key_reference: str | None = None

    @classmethod
    def generate(cls) -> "DeviceIdentity":
        return cls(str(uuid4()))

    def __post_init__(self) -> None:
        try:
            canonical = str(UUID(self.device_id))
        except (ValueError, AttributeError) as exc:
            raise ValueError("device_id must be a UUID") from exc
        object.__setattr__(self, "device_id", canonical)


class Reachability(str, Enum):
    DIRECTLY_REACHABLE = "DIRECTLY_REACHABLE"
    KNOWN_INDIRECT = "KNOWN_INDIRECT"
    STALE_OR_UNCERTAIN = "STALE_OR_UNCERTAIN"


class MessageStatus(str, Enum):
    CREATED = "CREATED"
    STORED = "STORED"
    WAITING_FOR_RELAY = "WAITING_FOR_RELAY"
    FORWARDING = "FORWARDING"
    FORWARDED = "FORWARDED"
    DELIVERED = "DELIVERED"
    EXPIRED = "EXPIRED"


@dataclass
class NeighbourRecord:
    device_id: str
    rssi: float
    first_seen: float
    last_seen: float
    connection_status: bool = True
    connection_success_rate: float = 0.5
    estimated_link_quality: float = 0.5
    encounter_count: int = 1
    last_connected_at: float | None = None
    connected_since: float | None = None


@dataclass
class RouteAdvertisement:
    destination_device_id: str
    path: tuple[str, ...]
    advertised_by_device_id: str
    sequence_number: int
    updated_at: float
    last_confirmed_at: float | None
    predictability: float = 0.0
    prediction_confidence: float = 0.0
    route_confidence: float = 0.0
    protocol_version: int = 1
    identity_reference: str | None = None

    @property
    def hop_count(self) -> int:
        return max(0, len(self.path) - 1)


@dataclass
class DirectoryEntry:
    destination_device_id: str
    identity_reference: str | None
    first_discovered_at: float
    last_updated_at: float
    last_confirmed_at: float | None
    reachability_status: Reachability
    hop_count: int | None
    next_hop_device_id: str | None
    advertised_by_device_id: str | None
    route_candidates: dict[str, RouteAdvertisement] = field(default_factory=dict)
    destination_predictability: float = 0.0
    prediction_confidence: float = 0.0
    routing_information_freshness: float = 0.0
    route_confidence: float = 0.0
    encounter_information: dict[str, float | int] = field(default_factory=dict)
    protocol_version: int = 1


@dataclass
class Message:
    source_device_id: str
    destination_device_id: str
    payload: bytes
    created_at: float
    expiry_at: float
    priority: int = 0
    message_id: str = field(default_factory=lambda: str(uuid4()))
    replica_budget: int = 1
    status: MessageStatus = MessageStatus.CREATED
    previous_hop_device_id: str | None = None
    path: tuple[str, ...] = ()
    fragment_index: int | None = None
    fragment_count: int | None = None
    delivered_at: float | None = None

    def is_expired(self, now: float) -> bool:
        return now >= self.expiry_at

    def copy_for(self, receiver_id: str, budget: int, now: float) -> "Message":
        return Message(
            source_device_id=self.source_device_id,
            destination_device_id=self.destination_device_id,
            payload=self.payload,
            created_at=self.created_at,
            expiry_at=self.expiry_at,
            priority=self.priority,
            message_id=self.message_id,
            replica_budget=budget,
            status=MessageStatus.STORED,
            previous_hop_device_id=self.path[-1] if self.path else self.source_device_id,
            path=self.path + (receiver_id,),
            fragment_index=self.fragment_index,
            fragment_count=self.fragment_count,
        )


@dataclass
class RoutingSummary:
    sender_device_id: str
    sequence_number: int
    generated_at: float
    protocol_version: int
    predictability: dict[str, float]
    prediction_confidence: dict[str, float]
    forwarding_reliability: dict[str, float]
    available_buffer_percentage: float
    battery_percentage: float
    directory: list[dict]
    signature: str = ""

    def unsigned_dict(self) -> dict:
        return {
            "sender_device_id": self.sender_device_id,
            "sequence_number": self.sequence_number,
            "generated_at": self.generated_at,
            "protocol_version": self.protocol_version,
            "predictability": self.predictability,
            "prediction_confidence": self.prediction_confidence,
            "forwarding_reliability": self.forwarding_reliability,
            "available_buffer_percentage": self.available_buffer_percentage,
            "battery_percentage": self.battery_percentage,
            "directory": self.directory,
        }

    def to_dict(self) -> dict:
        value = self.unsigned_dict()
        value["signature"] = self.signature
        return value


@dataclass
class TransferAcknowledgement:
    message_id: str
    sender_device_id: str
    receiver_device_id: str
    accepted: bool
    issued_at: float
    reason: str
    signature: str = ""
    acknowledgement_id: str = field(default_factory=lambda: str(uuid4()))

    def unsigned_dict(self) -> dict:
        return {"acknowledgement_id": self.acknowledgement_id, "message_id": self.message_id,
                "sender_device_id": self.sender_device_id, "receiver_device_id": self.receiver_device_id,
                "accepted": self.accepted, "issued_at": self.issued_at, "reason": self.reason}


@dataclass
class ForwardingDecision:
    destination_device_id: str
    selected_device_ids: list[str] = field(default_factory=list)
    candidate_rankings: list[dict] = field(default_factory=list)
    rejected_candidates: dict[str, list[str]] = field(default_factory=dict)
    selection_reason: str = ""

    def to_dict(self) -> dict:
        return {
            "destination_device_id": self.destination_device_id,
            "selected_device_ids": list(self.selected_device_ids),
            "candidate_rankings": self.candidate_rankings,
            "rejected_candidates": self.rejected_candidates,
            "selection_reason": self.selection_reason,
        }
