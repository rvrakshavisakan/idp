"""Compact JSON routing-summary encoding and untrusted-input validation."""
from __future__ import annotations

import json
import math
from uuid import UUID

from core.models import RoutingSummary


class SummaryValidationError(ValueError):
    pass


def serialize_summary(summary: RoutingSummary) -> bytes:
    return json.dumps(summary.to_dict(), sort_keys=True, separators=(",", ":")).encode("utf-8")


def validate_summary(raw: bytes | str | dict, *, peer_id: str, protocol_version: int, now: float,
                     max_age_s: float, max_bytes: int, max_entries: int = 10_000,
                     future_skew_s: float = 30.0) -> tuple[dict, str]:
    if isinstance(raw, bytes):
        if len(raw) > max_bytes:
            raise SummaryValidationError("summary exceeds configured size limit")
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SummaryValidationError("summary is not valid UTF-8 JSON") from exc
    elif isinstance(raw, str):
        if len(raw.encode("utf-8")) > max_bytes:
            raise SummaryValidationError("summary exceeds configured size limit")
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise SummaryValidationError("summary is not valid JSON") from exc
    else:
        value = raw
        if len(json.dumps(value, separators=(",", ":")).encode("utf-8")) > max_bytes:
            raise SummaryValidationError("summary exceeds configured size limit")
    if not isinstance(value, dict):
        raise SummaryValidationError("summary must be an object")
    required = {"sender_device_id", "sequence_number", "generated_at", "protocol_version", "predictability",
                "prediction_confidence", "forwarding_reliability", "available_buffer_percentage", "battery_percentage", "directory", "signature"}
    if not required.issubset(value):
        raise SummaryValidationError("summary is missing required fields")
    if not set(value).issubset(required):
        raise SummaryValidationError("summary contains unsupported fields for this protocol version")
    try:
        UUID(value["sender_device_id"])
    except (ValueError, TypeError, AttributeError) as exc:
        raise SummaryValidationError("sender identity is not a UUID") from exc
    if value["sender_device_id"] != peer_id:
        raise SummaryValidationError("summary sender does not match authenticated peer")
    if type(value["sequence_number"]) is not int or value["sequence_number"] < 1:
        raise SummaryValidationError("sequence number must be a positive integer")
    if value["protocol_version"] != protocol_version:
        raise SummaryValidationError("unsupported protocol version")
    timestamp = value["generated_at"]
    if not isinstance(timestamp, (int, float)) or not math.isfinite(timestamp) or timestamp > now + future_skew_s or now - timestamp > max_age_s:
        raise SummaryValidationError("summary timestamp is outside the freshness window")
    for field in ("predictability", "prediction_confidence", "forwarding_reliability"):
        mapping = value[field]
        if not isinstance(mapping, dict) or len(mapping) > max_entries:
            raise SummaryValidationError(f"{field} must be a bounded object")
        for key, score in mapping.items():
            try:
                UUID(key)
            except (ValueError, TypeError, AttributeError) as exc:
                raise SummaryValidationError(f"{field} contains an invalid device ID") from exc
            if not isinstance(score, (int, float)) or not math.isfinite(score) or not 0 <= score <= 1:
                raise SummaryValidationError(f"{field} contains a value outside [0, 1]")
    if not isinstance(value["directory"], list) or len(value["directory"]) > max_entries:
        raise SummaryValidationError("directory must be a bounded list")
    directory_fields = {"destination_device_id", "path", "updated_at", "last_confirmed_at", "predictability",
                        "prediction_confidence", "route_confidence", "protocol_version", "identity_reference"}
    for item in value["directory"]:
        if not isinstance(item, dict) or not set(item).issubset(directory_fields):
            raise SummaryValidationError("directory contains an invalid entry schema")
    for field in ("available_buffer_percentage", "battery_percentage"):
        score = value[field]
        if not isinstance(score, (int, float)) or not math.isfinite(score) or not 0 <= score <= 100:
            raise SummaryValidationError(f"{field} must be between 0 and 100")
    signature = value.get("signature")
    if not isinstance(signature, str) or len(signature) != 64:
        raise SummaryValidationError("signature has an invalid format")
    unsigned = dict(value)
    unsigned.pop("signature", None)
    return unsigned, signature
