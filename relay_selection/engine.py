"""Hard candidate filtering and explainable WSM relay ranking."""
from __future__ import annotations

from core.models import ForwardingDecision, Message


class RelaySelector:
    def select(self, node, message: Message, peers: dict[str, object], now: float,
               *, allow_multiple: bool = False, max_relays: int = 1) -> ForwardingDecision:
        decision = ForwardingDecision(message.destination_device_id)
        eligible: list[tuple[str, dict]] = []
        current_predictability = node.prophet.get(message.destination_device_id, now)
        for record in node.neighbours.connected():
            candidate_id = record.device_id
            reasons: list[str] = []
            peer = peers.get(candidate_id)
            if candidate_id == node.device_id:
                reasons.append("candidate is the current node")
            if peer is None:
                reasons.append("no authenticated peer state")
            if candidate_id in message.path:
                reasons.append("candidate already appears in message path")
            if message.is_expired(now):
                reasons.append("message TTL expired")
            if message.replica_budget < 1:
                reasons.append("replication budget exhausted")
            if candidate_id in node.peer_message_ids and message.message_id in node.peer_message_ids[candidate_id]:
                reasons.append("candidate already possesses this message")
            if record.estimated_link_quality <= 0:
                reasons.append("link quality is unavailable")
            resources = node.peer_resources.get(candidate_id, {})
            if resources.get("battery_percentage", 0.0) < node.config.min_battery_percent:
                reasons.append("candidate battery is below threshold")
            if resources.get("available_buffer_percentage", 0.0) <= 0:
                reasons.append("candidate buffer is full")
            summary_at = node.peer_summary_at.get(candidate_id)
            if summary_at is None or now - summary_at > node.config.summary_max_age_s:
                reasons.append("routing summary is missing or stale")
            if reasons:
                decision.rejected_candidates[candidate_id] = reasons
                continue

            peer_values = node.peer_predictability.get(candidate_id, {})
            peer_conf = node.peer_prediction_confidence.get(candidate_id, {}).get(message.destination_device_id, 0.0)
            advertised_predictability = max(0.0, min(1.0, peer_values.get(message.destination_device_id, 0.0)))
            advertises_destination = message.destination_device_id in node.peer_advertised_destinations.get(candidate_id, set())
            raw_progress = max(0.0, min(1.0, (advertised_predictability - current_predictability) / node.config.max_destination_progress))
            if raw_progress <= 0.0 and not advertises_destination:
                if not node.config.allow_cold_start:
                    decision.rejected_candidates[candidate_id] = ["cold-start forwarding is disabled and no destination route information is known"]
                    continue
                if record.estimated_link_quality < node.config.cold_start_min_link_quality:
                    decision.rejected_candidates[candidate_id] = ["cold-start link quality is below fallback threshold"]
                    continue
            confidence_adjusted = raw_progress * max(0.0, min(1.0, peer_conf))
            if peer_conf < node.config.min_prediction_confidence:
                confidence_adjusted = 0.0
            freshness = max(0.0, min(1.0, 1.0 - max(0.0, now - summary_at) / node.config.summary_max_age_s))
            reliability = max(0.0, min(1.0, node.forwarding_reliability.get(candidate_id, 0.5)))
            stability = node.encounters.confidence(candidate_id)
            battery = resources.get("battery_percentage", 0.0) / 100.0
            buffer = resources.get("available_buffer_percentage", 0.0) / 100.0
            features = {
                "destination_progress_raw": raw_progress,
                "destination_progress": confidence_adjusted,
                "prediction_confidence": peer_conf,
                "link_quality": max(0.0, min(1.0, record.estimated_link_quality)),
                "forwarding_reliability": reliability,
                "connection_stability": max(0.0, min(1.0, stability)),
                "energy_availability": max(0.0, min(1.0, battery)),
                "buffer_capacity": max(0.0, min(1.0, buffer)),
                "routing_information_freshness": freshness,
                "advertises_destination": 1.0 if advertises_destination else 0.0,
            }
            weights = node.config.weights
            utility = (
                weights.destination_progress * features["destination_progress"]
                + weights.link_quality * features["link_quality"]
                + weights.forwarding_reliability * features["forwarding_reliability"]
                + weights.connection_stability * features["connection_stability"]
                + weights.energy_availability * features["energy_availability"]
                + weights.buffer_capacity * features["buffer_capacity"]
            )
            eligible.append((candidate_id, {"utility": utility, "features": features,
                                            "explanation": self._explain(features, utility, node.config.min_utility)}))

        eligible.sort(key=lambda item: (-item[1]["utility"], item[0]))
        decision.candidate_rankings = [{"device_id": candidate_id, **score} for candidate_id, score in eligible]
        passing = [(candidate_id, score) for candidate_id, score in eligible if score["utility"] >= node.config.min_utility]
        if not passing:
            decision.selection_reason = "No eligible candidate met the minimum utility threshold."
            return decision
        best_id, best_score = passing[0]
        previous_id = node.last_selected_by_destination.get(message.destination_device_id)
        if previous_id:
            previous = next((score for candidate_id, score in passing if candidate_id == previous_id), None)
            if previous and best_score["utility"] - previous["utility"] <= node.config.hysteresis_margin:
                best_id, best_score = previous_id, previous
        count = max_relays if allow_multiple else 1
        selected = passing[:max(1, count)]
        if message.replica_budget <= 1:
            selected = selected[:1]
        decision.selected_device_ids = [candidate_id for candidate_id, _ in selected]
        node.last_selected_by_destination[message.destination_device_id] = best_id
        decision.selection_reason = f"Selected {best_id} with utility {best_score['utility']:.3f}; hard eligibility checks passed."
        return decision

    @staticmethod
    def _explain(features: dict, utility: float, threshold: float) -> str:
        strongest = max(("destination progress", "link quality", "forwarding reliability", "connection stability", "energy availability", "buffer capacity"),
                        key=lambda name: features[name.replace(" ", "_")])
        return f"utility={utility:.3f}; strongest factor={strongest}; threshold={threshold:.3f}"
