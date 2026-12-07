"""Event-driven BLE-range simulator with node-local routing decisions."""
from __future__ import annotations

import logging
import os
import random
from statistics import mean
from time import perf_counter
from time import time

from config import DAARSConfig
from communication.simulated_transport import SimulatedTransport
from core.models import DeviceIdentity, Message
from core.node import Node
from discovery.discovery_interface import SimulatedDiscoveryEngine
from forwarding.engine import ForwardingEngine
from mobility.models import MobilityModel, Stationary
from security.identity_verifier import SimulatedIdentityVerifier
from simulation.metrics import SimulationMetrics

log = logging.getLogger(__name__)


class NetworkSimulator:
    def __init__(self, *, config: DAARSConfig | None = None, seed: int = 7,
                 mobility: MobilityModel | None = None, start_time: float | None = None,
                 forwarding: ForwardingEngine | None = None):
        self.config = config or DAARSConfig()
        self.rng = random.Random(seed)
        self.seed = seed
        self.mobility = mobility or Stationary()
        self.discovery = SimulatedDiscoveryEngine(self.config.ble_range_m)
        self.nodes: dict[str, Node] = {}
        self.positions: dict[str, tuple[float, float]] = {}
        self.time = time() if start_time is None else start_time
        self.forwarding = forwarding or ForwardingEngine()
        self.transport = SimulatedTransport()
        self.forwarding.transport = self.transport
        self.events: list[dict] = []
        self.metrics = SimulationMetrics()
        self._trusted_keys: dict[str, bytes] = {}
        self._last_directory_sizes: dict[str, int] = {}
        self._first_direct_seen: dict[str, float] = {}
        self._learned_at: dict[tuple[str, str], float] = {}
        self._initial_battery_mj: dict[str, float] = {}

    def add_node(self, device_id: str | None = None, position: tuple[float, float] = (0.0, 0.0), *,
                 battery_percent: float = 100.0, storage_capacity_bytes: int = 10_000_000) -> Node:
        identity = DeviceIdentity(device_id) if device_id else DeviceIdentity.generate()
        if identity.device_id in self.nodes:
            raise ValueError("duplicate device identity")
        key = os.urandom(32)
        self._trusted_keys[identity.device_id] = key
        verifier = SimulatedIdentityVerifier(identity.device_id, key, self._trusted_keys)
        node = Node(identity, config=self.config, verifier=verifier, battery_percent=battery_percent,
                    storage_capacity_bytes=storage_capacity_bytes)
        # All verifier instances refer to this live registry for simulation-only peer checks.
        for existing in self.nodes.values():
            if isinstance(existing.verifier, SimulatedIdentityVerifier):
                existing.verifier._trusted_keys = self._trusted_keys
        self.nodes[node.device_id] = node
        self.positions[node.device_id] = position
        self._last_directory_sizes[node.device_id] = 0
        self._initial_battery_mj[node.device_id] = node._battery_mj
        return node

    def create_message(self, source_id: str, destination_id: str, payload: bytes | str, *, ttl_s: float = 3600.0,
                       priority: int = 0, replica_budget: int | None = None) -> Message:
        message = self.nodes[source_id].create_message(destination_id, payload, ttl_s=ttl_s, priority=priority,
                                                       replica_budget=replica_budget, now=self.time)
        self.metrics.created += 1
        self.events.append({"time": self.time, "type": "message_created", "node": source_id,
                            "message_id": message.message_id, "destination": destination_id})
        return message

    def step(self, dt: float = 1.0, *, move: bool = True) -> list[dict]:
        if dt < 0:
            raise ValueError("simulation time cannot move backwards")
        self.time += dt
        if move:
            self.positions = {device_id: self.mobility.move(device_id, position, dt, self.rng)
                              for device_id, position in self.positions.items()}
        visible: dict[str, dict[str, float]] = {device_id: {} for device_id in self.nodes}
        ids = sorted(self.nodes)
        visible = self.discovery.scan(self.positions, self.rng)
        contacts: list[tuple[str, str]] = []
        for device_id, node in self.nodes.items():
            newly, lost = node.neighbours.update_connections(visible[device_id], self.time)
            for peer_id in newly:
                node.discover(peer_id, visible[device_id][peer_id], self.time)
                node.encounters.connected(peer_id, self.time)
                node.prophet.direct_encounter(peer_id, self.time)
            for peer_id in lost:
                node.disconnect(peer_id, self.time)
            for peer_id in visible[device_id]:
                self._first_direct_seen.setdefault(peer_id, self.time)
                node.directory.observe_direct(peer_id, self.time, predictability=node.prophet.get(peer_id, self.time),
                                              confidence=node.prophet.confidence(peer_id, self.time))
        seen: set[tuple[str, str]] = set()
        for node_id, neighbours in visible.items():
            for peer_id in neighbours:
                pair = tuple(sorted((node_id, peer_id)))
                if pair not in seen:
                    seen.add(pair)
                    contacts.append(pair)
        # Summary exchanges are compact metadata-only transfers; message bytes are not included.
        for left_id, right_id in contacts:
            left, right = self.nodes[left_id], self.nodes[right_id]
            before = len(left.directory.get_all_known_destinations(self.time))
            self.transport.exchange_routing_summaries(left, right, self.time)
            self.metrics.directory_updates += max(0, len(left.directory.get_all_known_destinations(self.time)) - before)
            left.peer_message_ids[right_id] = set(right.messages) | set(right.delivered_messages)
            right.peer_message_ids[left_id] = set(left.messages) | set(left.delivered_messages)
        tick_events: list[dict] = []
        # Node order is deterministic for reproducible experiments. Each node selects its own next hop.
        for node_id in ids:
            node = self.nodes[node_id]
            for event in self.forwarding.process_pending(node, self.nodes, self.time):
                event.update({"time": self.time, "node": node_id})
                tick_events.append(event)
                self.events.append(event)
        self.metrics.expired += sum(1 for event in tick_events if event["type"] == "expired")
        self._record_learning_times()
        self._collect_metrics()
        return tick_events

    def run(self, steps: int, dt: float = 1.0, *, move: bool = True) -> SimulationMetrics:
        for _ in range(steps):
            self.step(dt, move=move)
        return self.metrics

    def _collect_metrics(self) -> None:
        self.metrics.transmissions = self.forwarding.transmissions
        self.metrics.successful_transmissions = self.forwarding.successful_transmissions
        self.metrics.duplicate_transmissions = self.forwarding.duplicate_transmissions
        all_nodes = list(self.nodes.values())
        delivered: dict[str, Message] = {}
        total_entries = stale_entries = 0
        lookup_samples: list[float] = []
        directory_accepted = directory_received = 0
        expected_classifications = correct_classifications = 0
        for node in all_nodes:
            node.expire_messages(self.time)
            entries = node.get_destination_directory(self.time)
            total_entries += len(entries)
            stale_entries += sum(entry["status"] == "STALE_OR_UNCERTAIN" for entry in entries)
            directory_accepted += node.directory_advertisements_accepted
            directory_received += node.directory_advertisements_received
            connected_ids = {item.device_id for item in node.neighbours.connected()}
            for entry in entries:
                start = perf_counter()
                node.directory.lookup(entry["device_id"], self.time)
                lookup_samples.append((perf_counter() - start) * 1000.0)
                expected = entry["device_id"] in connected_ids
                observed = entry["status"] == "DIRECTLY_REACHABLE"
                expected_classifications += 1
                correct_classifications += expected == observed
            for message_id, message in node.delivered_messages.items():
                delivered[message_id] = message
            if node.storage_capacity_bytes:
                used = 100.0 - node.buffer_percent
                self.metrics.peak_buffer_percent = max(self.metrics.peak_buffer_percent, used)
        self.metrics.delivered = len(delivered)
        self.metrics.delivery_delays_s = [max(0.0, (message.delivered_at if message.delivered_at is not None else self.time) - message.created_at) for message in delivered.values()]
        self.metrics.delivery_hops = [max(0, len(message.path) - 1) for message in delivered.values()]
        self.metrics.directory_unique_destinations = max((len(node.directory.get_all_known_destinations(self.time)) for node in all_nodes), default=0)
        self.metrics.directory_coverage = mean((len(node.get_destination_directory(self.time)) / max(1, len(all_nodes) - 1)) for node in all_nodes) if all_nodes else 0.0
        self.metrics.average_directory_learning_delay_s = mean(self._learned_at.values()) if self._learned_at else 0.0
        self.metrics.directory_update_overhead_bytes = sum(node.summary_bytes_sent for node in all_nodes)
        self.metrics.stale_directory_entry_ratio = stale_entries / total_entries if total_entries else 0.0
        self.metrics.directory_propagation_success_rate = directory_accepted / directory_received if directory_received else 0.0
        self.metrics.directory_lookup_time_ms = mean(lookup_samples) if lookup_samples else 0.0
        self.metrics.direct_indirect_classification_accuracy = correct_classifications / expected_classifications if expected_classifications else 1.0
        self.metrics.energy_consumption_estimate_mj = sum(self._initial_battery_mj.get(node.device_id, 0.0) - node._battery_mj for node in all_nodes)

    def _record_learning_times(self) -> None:
        for node in self.nodes.values():
            for entry in node.directory.get_all_known_destinations(self.time):
                key = (node.device_id, entry.destination_device_id)
                if key not in self._learned_at:
                    first_contact = self._first_direct_seen.get(entry.destination_device_id, self.time)
                    self._learned_at[key] = max(0.0, self.time - first_contact)
