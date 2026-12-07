"""Small strategy adapters used only for controlled baseline comparisons."""
from __future__ import annotations

from relay_selection.engine import RelaySelector


class StrategySelector(RelaySelector):
    """DAARS00, Epidemic, Spray-and-Wait, and PROPHET-style relay policies.

    All strategies share the simulator's hard safety filters, TTL, buffer and battery limits.
    Epidemic replication is bounded by the same per-message token budget as the other policies.
    """
    SUPPORTED = {"daars00", "epidemic", "spray_and_wait", "prophet"}

    def __init__(self, strategy: str = "daars00"):
        if strategy not in self.SUPPORTED:
            raise ValueError(f"unsupported strategy: {strategy}")
        self.strategy = strategy

    def select(self, node, message, peers, now, *, allow_multiple=False, max_relays=1):
        decision = super().select(node, message, peers, now, allow_multiple=allow_multiple, max_relays=max_relays)
        candidates = [item for item in decision.candidate_rankings if item["device_id"] not in decision.rejected_candidates]
        if self.strategy == "epidemic":
            thresholded = [item for item in candidates if item["utility"] > 0]
            count = max(1, min(max_relays if allow_multiple else 1, message.replica_budget - 1 if message.replica_budget > 1 else 1))
            decision.selected_device_ids = [item["device_id"] for item in thresholded[:count]]
            decision.selection_reason = "Epidemic baseline: replicate to eligible contacts within the shared replica budget."
        elif self.strategy == "prophet":
            candidates.sort(key=lambda item: (-node.peer_predictability.get(item["device_id"], {}).get(message.destination_device_id, 0.0),
                                              -item["utility"], item["device_id"]))
            if candidates:
                decision.selected_device_ids = [candidates[0]["device_id"]]
                decision.selection_reason = "PROPHET baseline: selected the contact with greatest advertised destination predictability."
        elif self.strategy == "spray_and_wait":
            decision.selection_reason = "Spray-and-Wait baseline: one eligible relay per encounter with token splitting."
        return decision
