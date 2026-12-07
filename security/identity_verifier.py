"""Authentication boundary and explicitly simulated HMAC identity verifier."""
from __future__ import annotations

import hashlib
import hmac
import json
from typing import Protocol


class IdentityVerifier(Protocol):
    def sign(self, device_id: str, payload: dict) -> str: ...
    def verify(self, device_id: str, payload: dict, signature: str) -> bool: ...


class SimulatedIdentityVerifier:
    """Simulation-only registered-key HMAC; replace with public-key verification on Android."""
    def __init__(self, device_id: str, private_simulation_key: bytes, trusted_keys: dict[str, bytes] | None = None):
        self.device_id = device_id
        self._own_key = private_simulation_key
        self._trusted_keys = trusted_keys if trusted_keys is not None else {device_id: private_simulation_key}

    @staticmethod
    def _canonical(payload: dict) -> bytes:
        return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    def sign(self, device_id: str, payload: dict) -> str:
        if device_id != self.device_id:
            raise ValueError("verifier can only sign for its own identity")
        return hmac.new(self._own_key, self._canonical(payload), hashlib.sha256).hexdigest()

    def verify(self, device_id: str, payload: dict, signature: str) -> bool:
        key = self._trusted_keys.get(device_id)
        if key is None or not isinstance(signature, str):
            return False
        expected = hmac.new(key, self._canonical(payload), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)
