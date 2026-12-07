"""Run the generated DAARS00 multi-hop directory and delivery demonstration."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from config import DAARSConfig
from simulation.scenario_generator import make_chain


def run_demo() -> dict:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    config = DAARSConfig(ble_range_m=20.0, directory_stale_after_s=5.0,
                         directory_expire_after_s=300.0, summary_max_age_s=120.0,
                         initial_replica_budget=1, min_utility=0.05)
    simulator, ids = make_chain(node_count=6, spacing_m=15.0, config=config)
    a, b, c, d, e, f = ids
    # Let metadata propagate across multiple separate BLE contacts.
    simulator.run(steps=6, dt=1.0, move=False)
    directory_before = simulator.nodes[a].get_destination_directory(simulator.time)
    message = simulator.create_message(a, f, "DAARS00 multi-hop demonstration", ttl_s=120.0)
    forwarding_events = simulator.step(dt=1.0, move=False)

    # Demonstrate store-carry-forward with all current neighbours out of range.
    simulator.positions[b] = (100.0, 100.0)
    simulator.positions[c] = (120.0, 100.0)
    simulator.positions[d] = (140.0, 100.0)
    simulator.positions[e] = (160.0, 100.0)
    simulator.positions[f] = (180.0, 100.0)
    waiting_message = simulator.create_message(a, f, "queued until a relay appears", ttl_s=120.0)
    no_relay_events = simulator.step(dt=1.0, move=False)
    waiting_status = simulator.nodes[a].messages[waiting_message.message_id].status.value
    simulator.step(dt=10.0, move=False)
    stale_after = simulator.nodes[a].get_destination_directory(simulator.time)

    # Restore the chain before the absolute TTL; the retained message is reconsidered.
    for index, device_id in enumerate(ids):
        simulator.positions[device_id] = (index * 15.0, 0.0)
    resumed_events = simulator.step(dt=1.0, move=False)
    result = {
        "node_a": a,
        "destination_f": f,
        "directory_before_forwarding": directory_before,
        "first_message_id": message.message_id,
        "first_message_delivered": message.message_id in simulator.nodes[f].delivered_messages,
        "first_forwarding_events": [event for event in simulator.events if event.get("message_id") == message.message_id],
        "no_relay_message_id": waiting_message.message_id,
        "no_relay_status": waiting_status,
        "no_relay_events": no_relay_events,
        "stale_or_uncertain_entries": [entry for entry in stale_after if entry["status"] == "STALE_OR_UNCERTAIN"],
        "resumed_events": resumed_events,
        "waiting_message_delivered": waiting_message.message_id in simulator.nodes[f].delivered_messages,
        "metrics": {
            "created": simulator.metrics.created,
            "delivered": simulator.metrics.delivered,
            "delivery_ratio": simulator.metrics.delivery_ratio,
            "transmissions": simulator.metrics.transmissions,
            "average_delivery_delay_s": simulator.metrics.average_delay_s,
            "p95_delivery_delay_s": simulator.metrics.p95_delay_s,
            "forwarding_overhead": simulator.metrics.forwarding_overhead,
            "energy_consumption_estimate_mj": simulator.metrics.energy_consumption_estimate_mj,
            "stale_directory_entry_ratio": simulator.metrics.stale_directory_entry_ratio,
        },
    }
    return result


if __name__ == "__main__":
    result = run_demo()
    reports = Path(__file__).parent / "reports"
    reports.mkdir(exist_ok=True)
    output_file = reports / "demo_output.json"
    output_file.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({
        "report": str(output_file),
        "first_message_delivered": result["first_message_delivered"],
        "known_directory_destinations": len(result["directory_before_forwarding"]),
        "no_relay_status": result["no_relay_status"],
        "stale_entries": len(result["stale_or_uncertain_entries"]),
        "waiting_message_delivered_after_contact_return": result["waiting_message_delivered"],
        "metrics": result["metrics"],
    }, indent=2))
