# DAARS00 Python Prototype

DAARS00 is a proposed, decentralized, application-level relay-selection design. This prototype does not present DAARS00 as a standardized protocol and does not claim that its performance is proven. It uses a simulated BLE discovery and transport layer; Android BLE is outside this Python implementation.

## Run the demonstration

Requires Python 3.10 or newer. The implementation uses only the Python standard library.

```powershell
cd outputs/DAARS00
python main.py
```

The demo constructs a six-node chain, lets routing summaries and destination advertisements propagate, sends a message to a multi-hop destination, isolates the source to show store-carry-forward, checks stale directory information, then restores contacts before the message TTL expires. Its directory and utility breakdowns are generated from simulator state.

## Run tests and baseline comparison

```powershell
cd outputs/DAARS00
python -m unittest discover -s tests -v
python evaluate.py
```

`evaluate.py` runs Epidemic, Spray-and-Wait, PROPHET-style, and DAARS00 selection policies against matched seven-node stationary, regular, random, mixed, sparse, dense, and intermittent scenarios. It writes actual run metrics to `reports/baseline_results.json` and `reports/baseline_results.md`. These small synthetic runs are implementation checks, not evidence of general performance; use larger mobility traces before drawing research conclusions.

## Architecture

- `core/`: UUID identity, message and summary models, and one independent node instance.
- `discovery/`: simulated neighbour observations and smoothed RSSI-based link quality.
- `directory/`: local distributed directory, route candidates, loop checks, freshness, staleness, and filtering APIs.
- `communication/`: JSON summary encoding and bounded schema validation.
- `security/`: identity-verifier boundary and simulation-only registered-key HMAC.
- `predictability/`: PROPHET-inspired direct, transitive, aging, and confidence calculations.
- `mobility/`: encounter records and simulation-only stationary, regular, random, and mixed position models.
- `relay_selection/`: hard eligibility checks and explainable WSM candidate ranking.
- `forwarding/`: acknowledged transfer, duplicate suppression, replica splitting, absolute expiry, and retained-message retry.
- `simulation/`: dynamic contact generation, scenario helpers, metrics, and baseline policy adapters.
- `tests/`: unit and integration coverage.

Each simulated node owns its directory, encounter history, predictability table, messages, and routing choices. The simulator uses positions only to produce pairwise contact events. Routing code receives no coordinates and makes no global topology query.

## Directory service

`Node.get_destination_directory()` returns known destinations excluding the local device, with status, hop count, next hop, last-update time, freshness, confidence, alternative next hops, and known route paths. Also available are `get_direct_destinations()`, `get_indirect_destinations()`, and `get_stale_destinations()`.

Directory advertisements are untrusted summaries. The receiver checks identity and path shape, rejects loops, compares freshness, and keeps alternative first-hop candidates. Advertised destinations are never marked directly reachable unless locally observed during a current contact. The local directory is only the destinations learned by that node; it is not a complete network registry.

## Security and Android boundary

The Python simulator's HMAC keys are held in an in-memory shared trust registry so tests can model authenticated peers. This is deliberately labeled simulation-only; it is not a deployable identity or key-management design. Replace `IdentityVerifier` with Android public-key verification and platform-backed key storage. Routing summaries omit private keys and message contents. Message payloads move only during simulated forwarding transfers.

`Node`, `DestinationDirectory`, `RoutingSummary`, the discovery boundary, and `ForwardingEngine` are transport-independent. A Kotlin adapter can map summaries and directory entries to GATT payloads, replace simulated discovery, and call the same destination lookup and forwarding APIs. No Python module controls Bluetooth hardware.

## Prototype limits

- The mobility models and link-quality mapping are simulation assumptions; RSSI is not interpreted as distance by the relay scorer.
- Prediction confidence is a transparent heuristic, not a calibrated probability.
- The simulator uses sequential event processing; it does not model radio contention, packet fragmentation, GATT timing, cryptographic public-key costs, or operating-system background restrictions.
- The energy estimate charges configurable transmit and receive costs for message transfers; it excludes scanning, connection setup, and routing-summary exchanges.
- Baseline outputs reflect only the configured synthetic workload. They must not be generalized as measured real-world performance.
