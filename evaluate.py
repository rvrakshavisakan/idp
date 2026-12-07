"""Run reproducible baseline comparisons on matched topology and mobility traces."""
from __future__ import annotations

import json
from pathlib import Path

from config import DAARSConfig
from simulation.scenario_generator import make_scenario


def evaluate(repetitions: int = 3) -> list[dict]:
    results = []
    strategies = ("epidemic", "spray_and_wait", "prophet", "daars00")
    scenarios = ("stationary", "regular", "random", "mixed", "sparse", "dense", "intermittent")
    for scenario in scenarios:
        for strategy in strategies:
            totals = {"delivery_ratio": 0.0, "average_delay_s": 0.0, "p95_delay_s": 0.0,
                  "average_hops": 0.0, "forwarding_overhead": 0.0, "transmissions": 0.0,
                  "successful_transmissions": 0.0, "duplicate_transmissions": 0.0,
                  "message_drop_ratio": 0.0, "energy_consumption_estimate_mj": 0.0,
                  "peak_buffer_percent": 0.0, "directory_coverage": 0.0,
                  "average_directory_learning_delay_s": 0.0, "directory_update_overhead_bytes": 0.0,
                  "stale_directory_entry_ratio": 0.0, "directory_propagation_success_rate": 0.0,
                  "directory_lookup_time_ms": 0.0, "direct_indirect_classification_accuracy": 0.0,
                  "directory_known_at_source": 0.0}
            delays: list[float] = []
            delivered_count = 0
            for seed in range(repetitions):
                config = DAARSConfig(ble_range_m=20.0, initial_replica_budget=8,
                                 directory_stale_after_s=300.0, directory_expire_after_s=86_400.0,
                                 summary_max_age_s=600.0, min_utility=0.05)
                simulator, ids = make_scenario(scenario, node_count=7, seed=seed + 10, config=config, strategy=strategy)
                moving = scenario in {"regular", "random", "mixed", "intermittent"}
                simulator.run(steps=8, dt=5.0, move=moving)
                source, destination = ids[0], ids[-1]
                message = simulator.create_message(source, destination, f"workload-{seed}", ttl_s=200.0, replica_budget=8)
                simulator.run(steps=20, dt=5.0, move=moving)
                totals["delivery_ratio"] += float(message.message_id in simulator.nodes[destination].delivered_messages)
                if message.message_id in simulator.nodes[destination].delivered_messages:
                    delivered_count += 1
                    delivered = simulator.nodes[destination].delivered_messages[message.message_id]
                    delay = max(0.0, (delivered.delivered_at or simulator.time) - delivered.created_at)
                    delays.append(delay)
                    totals["average_hops"] += max(0, len(delivered.path) - 1)
                    totals["forwarding_overhead"] += simulator.metrics.forwarding_overhead
                for key in totals:
                    if key == "delivery_ratio" or key in {"average_delay_s", "p95_delay_s", "average_hops", "forwarding_overhead", "directory_known_at_source"}:
                        continue
                    if hasattr(simulator.metrics, key):
                        totals[key] += float(getattr(simulator.metrics, key))
                totals["directory_known_at_source"] += float(simulator.nodes[source].directory.lookup(destination, simulator.time) is not None)
            totals["average_delay_s"] = sum(delays) / delivered_count if delivered_count else 0.0
            if delays:
                sorted_delays = sorted(delays)
                totals["p95_delay_s"] = sorted_delays[max(0, int(0.95 * len(sorted_delays) + 0.999) - 1)]
            results.append({"scenario": scenario, "strategy": strategy,
                        **{key: (value if key == "average_delay_s" or key == "p95_delay_s" else value / repetitions) for key, value in totals.items()},
                        "delivered_runs": delivered_count,
                        "repetitions": repetitions,
                        "trace": f"7-node {scenario} scenario; same seeds, TTL, range, replica budget, and workload across policies"})
    return results


if __name__ == "__main__":
    results = evaluate()
    report_dir = Path(__file__).parent / "reports"
    report_dir.mkdir(exist_ok=True)
    (report_dir / "baseline_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    lines = ["# Baseline comparison results", "",
             "Generated from actual repeated simulations for seven topology and mobility scenarios. Policies share seeds, TTL, BLE range, replica budget, and workload within each scenario.",
             "These synthetic results are for implementation checks only and do not establish comparative performance in real BLE networks.", "",
             "| Scenario | Policy | Delivery ratio | Mean delay (s) | P95 delay (s) | Hops | Transmissions | Energy estimate (mJ) | Directory coverage |", "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for item in results:
        lines.append(f"| {item['scenario']} | {item['strategy']} | {item['delivery_ratio']:.2f} | {item['average_delay_s']:.2f} | {item['p95_delay_s']:.2f} | {item['average_hops']:.2f} | {item['transmissions']:.2f} | {item['energy_consumption_estimate_mj']:.2f} | {item['directory_coverage']:.2f} |")
    (report_dir / "baseline_results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))
