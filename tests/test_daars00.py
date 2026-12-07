from __future__ import annotations

import unittest

from config import DAARSConfig
from core.models import DeviceIdentity, MessageStatus, Reachability
from directory.destination_directory import DestinationDirectory
from predictability.prophet_engine import ProphetEngine
from simulation.scenario_generator import make_chain


def uid(number: int) -> str:
    return f"00000000-0000-4000-8000-{number:012d}"


class IdentityAndConfigTests(unittest.TestCase):
    def test_device_identity_generation_and_validation(self):
        one, two = DeviceIdentity.generate(), DeviceIdentity.generate()
        self.assertNotEqual(one.device_id, two.device_id)
        with self.assertRaises(ValueError):
            DeviceIdentity("not-a-uuid")

    def test_weight_validation(self):
        with self.assertRaises(ValueError):
            from config import RoutingWeights
            RoutingWeights(destination_progress=0.5)


class DirectoryTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.directory = DestinationDirectory(uid(1), stale_after_s=10, expire_after_s=100)

    def test_direct_entry_becomes_uncertain_after_disconnect(self):
        self.directory.observe_direct(uid(2), self.now)
        self.assertEqual(self.directory.lookup(uid(2), self.now).reachability_status, Reachability.DIRECTLY_REACHABLE)
        self.directory.mark_disconnected(uid(2))
        self.assertEqual(self.directory.to_public_dict(self.directory.lookup(uid(2), self.now), self.now)["status"], Reachability.STALE_OR_UNCERTAIN.value)

    def test_indirect_path_propagates_and_rejects_loop(self):
        accepted = self.directory.merge_advertisements(uid(2), [{
            "destination_device_id": uid(3), "path": [uid(2), uid(3)], "updated_at": self.now,
            "predictability": 0.4, "prediction_confidence": 0.5, "route_confidence": 0.8,
            "protocol_version": 1,
        }], 1, self.now)
        self.assertEqual(accepted, 1)
        entry = self.directory.lookup(uid(3), self.now)
        self.assertEqual(entry.route_candidates[uid(2)].path, (uid(1), uid(2), uid(3)))
        invalid = {"destination_device_id": uid(4), "path": [uid(2), uid(1), uid(4)],
                   "updated_at": self.now, "protocol_version": 1}
        self.assertEqual(self.directory.merge_advertisements(uid(2), [invalid], 2, self.now), 0)

    def test_multiple_advertisers_preserve_alternative_next_hops(self):
        ad = {"destination_device_id": uid(5), "updated_at": self.now,
              "predictability": 0.3, "prediction_confidence": 0.6, "route_confidence": 0.7,
              "protocol_version": 1}
        first = {**ad, "path": [uid(2), uid(5)]}
        second = {**ad, "path": [uid(3), uid(4), uid(5)], "route_confidence": 0.8}
        self.directory.merge_advertisements(uid(2), [first], 1, self.now)
        self.directory.merge_advertisements(uid(3), [second], 1, self.now)
        public = self.directory.to_public_dict(self.directory.lookup(uid(5), self.now), self.now)
        self.assertEqual(set(public["alternative_next_hops"]), {uid(2), uid(3)})
        self.assertEqual(public["hop_count"], 3)

    def test_indirect_alternative_survives_loss_of_direct_link(self):
        self.directory.observe_direct(uid(3), self.now)
        advertisement = {"destination_device_id": uid(3), "path": [uid(2), uid(3)],
                         "updated_at": self.now, "route_confidence": 0.7,
                         "protocol_version": 1}
        self.directory.merge_advertisements(uid(2), [advertisement], 1, self.now)
        self.directory.mark_disconnected(uid(3))
        result = self.directory.to_public_dict(self.directory.lookup(uid(3), self.now), self.now)
        self.assertEqual(result["status"], Reachability.KNOWN_INDIRECT.value)
        self.assertEqual(result["next_hop_device_id"], uid(2))

    def test_stale_and_expiration(self):
        ad = {"destination_device_id": uid(6), "path": [uid(2), uid(6)], "updated_at": self.now,
              "protocol_version": 1, "route_confidence": 0.5}
        self.directory.merge_advertisements(uid(2), [ad], 1, self.now)
        self.assertEqual(self.directory.lookup(uid(6), self.now + 11).reachability_status, Reachability.STALE_OR_UNCERTAIN)
        self.assertEqual(self.directory.cleanup(self.now + 101), [uid(6)])

    def test_self_is_not_returned(self):
        self.directory.observe_direct(uid(1), self.now)
        self.assertEqual(self.directory.get_all_known_destinations(self.now), [])


class PredictabilityTests(unittest.TestCase):
    def test_direct_transitive_aging_and_summary_replay(self):
        engine = ProphetEngine(uid(1), p_init=0.5, beta=0.5, gamma=0.5, aging_interval_s=10)
        engine.direct_encounter(uid(2), 100)
        before = engine.get(uid(2), 100)
        self.assertAlmostEqual(before, 0.5)
        self.assertTrue(engine.receive_summary(uid(2), 1, {uid(3): 0.8}, 101))
        value = engine.get(uid(3), 101)
        self.assertGreater(value, 0)
        self.assertFalse(engine.receive_summary(uid(2), 1, {uid(3): 0.8}, 102))
        self.assertAlmostEqual(engine.get(uid(3), 102), value)
        engine.age(121)
        self.assertLess(engine.get(uid(3), 121), value)


class SimulationIntegrationTests(unittest.TestCase):
    def test_directory_propagates_across_multiple_hops(self):
        sim, ids = make_chain(node_count=6, spacing_m=15, config=DAARSConfig(summary_max_age_s=100))
        sim.run(steps=6, move=False)
        directory = {entry["device_id"]: entry for entry in sim.nodes[ids[0]].get_destination_directory(sim.time)}
        self.assertIn(ids[-1], directory)
        self.assertEqual(directory[ids[1]]["status"], Reachability.DIRECTLY_REACHABLE.value)
        self.assertIn(directory[ids[-1]]["status"], {Reachability.KNOWN_INDIRECT.value, Reachability.STALE_OR_UNCERTAIN.value})
        self.assertGreaterEqual(directory[ids[-1]]["hop_count"], 2)

    def test_multihop_message_delivery_and_per_hop_forwarding(self):
        config = DAARSConfig(summary_max_age_s=100, min_utility=0.01, initial_replica_budget=1)
        sim, ids = make_chain(node_count=5, spacing_m=15, config=config)
        sim.run(steps=6, move=False)
        message = sim.create_message(ids[0], ids[-1], "hello multi-hop", ttl_s=100)
        sim.run(steps=2, move=False)
        self.assertIn(message.message_id, sim.nodes[ids[-1]].delivered_messages)
        delivered = sim.nodes[ids[-1]].delivered_messages[message.message_id]
        self.assertEqual(delivered.path[0], ids[0])
        self.assertEqual(delivered.path[-1], ids[-1])
        self.assertEqual(len(delivered.path), 5)

    def test_direct_delivery(self):
        sim, ids = make_chain(node_count=2, spacing_m=10)
        sim.step(move=False)
        message = sim.create_message(ids[0], ids[1], "direct", ttl_s=20)
        sim.step(move=False)
        self.assertIn(message.message_id, sim.nodes[ids[1]].delivered_messages)

    def test_no_relay_retains_then_retries(self):
        config = DAARSConfig(summary_max_age_s=100, min_utility=0.01, directory_stale_after_s=5)
        sim, ids = make_chain(node_count=3, spacing_m=15, config=config)
        sim.run(steps=5, move=False)
        message = sim.create_message(ids[0], ids[-1], "carry", ttl_s=100)
        sim.positions[ids[1]] = (100, 100)
        sim.positions[ids[2]] = (120, 100)
        events = sim.step(move=False)
        self.assertIn(message.message_id, sim.nodes[ids[0]].messages)
        self.assertEqual(sim.nodes[ids[0]].messages[message.message_id].status, MessageStatus.WAITING_FOR_RELAY)
        self.assertTrue(any(event["type"] == "waiting" for event in events))
        sim.positions[ids[1]] = (15, 0)
        sim.positions[ids[2]] = (30, 0)
        sim.step(move=False)
        self.assertIn(message.message_id, sim.nodes[ids[-1]].delivered_messages)

    def test_expired_message_is_not_delivered_afterward(self):
        sim, ids = make_chain(node_count=2, spacing_m=100)
        message = sim.create_message(ids[0], ids[1], "short ttl", ttl_s=2)
        sim.run(steps=3, move=False)
        self.assertNotIn(message.message_id, sim.nodes[ids[1]].delivered_messages)
        self.assertNotIn(message.message_id, sim.nodes[ids[0]].messages)
        self.assertEqual(message.status, MessageStatus.EXPIRED)
        self.assertEqual(sim.metrics.expired, 1)

    def test_summary_authentication_and_duplicate_sequence(self):
        sim, ids = make_chain(node_count=2, spacing_m=10)
        sim.step(move=False)
        left, right = sim.nodes[ids[0]], sim.nodes[ids[1]]
        valid = right.generate_summary(sim.time)
        self.assertTrue(left.receive_summary(right.device_id, valid, sim.time))
        self.assertFalse(left.receive_summary(right.device_id, valid, sim.time))  # replayed sequence
        tampered = right.generate_summary(sim.time)
        tampered.battery_percentage = 1.0
        self.assertFalse(left.receive_summary(right.device_id, tampered, sim.time))

    def test_low_battery_candidate_is_rejected_before_scoring(self):
        sim, ids = make_chain(node_count=2, spacing_m=10)
        sim.nodes[ids[1]]._battery_mj = sim.nodes[ids[1]].battery_capacity_mj * 0.03
        sim.step(move=False)
        message = sim.create_message(ids[0], uid(20), "battery gate", ttl_s=30)
        events = sim.step(move=False)
        waiting = next(event for event in events if event["message_id"] == message.message_id)
        self.assertEqual(waiting["type"], "waiting")
        self.assertIn("candidate battery is below threshold", waiting["decision"]["rejected_candidates"][ids[1]])

    def test_candidate_decision_includes_weighted_feature_breakdown(self):
        sim, ids = make_chain(node_count=3, spacing_m=15,
                              config=DAARSConfig(summary_max_age_s=100, min_utility=0.01))
        sim.run(steps=4, move=False)
        message = sim.create_message(ids[0], ids[-1], "score features", ttl_s=30)
        decision = sim.forwarding.selector.select(sim.nodes[ids[0]], message, sim.nodes, sim.time)
        self.assertTrue(decision.selected_device_ids)
        breakdown = decision.candidate_rankings[0]["features"]
        self.assertIn("destination_progress", breakdown)
        self.assertIn("link_quality", breakdown)
        self.assertIn("forwarding_reliability", breakdown)
        self.assertIn("connection_stability", breakdown)
        self.assertIn("energy_availability", breakdown)
        self.assertIn("buffer_capacity", breakdown)

    def test_replica_budget_split_is_conserved(self):
        sim, ids = make_chain(node_count=3, spacing_m=15,
                              config=DAARSConfig(summary_max_age_s=100, min_utility=0.01, initial_replica_budget=4))
        sim.step(move=False)
        message = sim.create_message(ids[0], uid(21), "replica split", ttl_s=30, replica_budget=4)
        sim.step(move=False)
        sender_tokens = sim.nodes[ids[0]].messages[message.message_id].replica_budget
        receiver_tokens = sum(node.messages[message.message_id].replica_budget for node in sim.nodes.values() if message.message_id in node.messages)
        self.assertEqual(sender_tokens, 2)
        self.assertEqual(receiver_tokens, 4)

    def test_epidemic_baseline_can_select_multiple_eligible_relays(self):
        from simulation.scenario_generator import make_scenario
        config = DAARSConfig(initial_replica_budget=8, summary_max_age_s=100, min_utility=0.01)
        sim, ids = make_scenario("dense", node_count=5, config=config, strategy="epidemic")
        sim.step(move=False)
        message = sim.create_message(ids[0], uid(22), "epidemic baseline", ttl_s=30, replica_budget=8)
        decision = sim.forwarding.selector.select(sim.nodes[ids[0]], message, sim.nodes, sim.time,
                                                  allow_multiple=True, max_relays=4)
        self.assertGreater(len(decision.selected_device_ids), 1)


class MobilityTests(unittest.TestCase):
    def test_stationary_and_random_scenarios(self):
        from simulation.scenario_generator import make_scenario
        stationary, ids = make_scenario("stationary", node_count=4, seed=22)
        before = dict(stationary.positions)
        stationary.step(dt=10)
        self.assertEqual(stationary.positions, before)
        moving, _ = make_scenario("random", node_count=4, seed=22)
        before = dict(moving.positions)
        moving.step(dt=10)
        self.assertNotEqual(moving.positions, before)

    def test_shorter_and_longer_ble_ranges_change_discovery(self):
        short, short_ids = make_chain(node_count=2, spacing_m=15,
                                      config=DAARSConfig(ble_range_m=10))
        short.step(move=False)
        self.assertEqual(short.nodes[short_ids[0]].neighbours.connected(), [])
        long, long_ids = make_chain(node_count=3, spacing_m=15,
                                    config=DAARSConfig(ble_range_m=30))
        long.step(move=False)
        direct_ids = {record.device_id for record in long.nodes[long_ids[0]].neighbours.connected()}
        self.assertEqual(direct_ids, {long_ids[1], long_ids[2]})


if __name__ == "__main__":
    unittest.main()
