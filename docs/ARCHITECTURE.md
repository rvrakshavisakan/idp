# DAARS00 architecture and data flow

## Contact and summary flow

1. The simulator determines whether two positions are within the configured range and emits a contact event.
2. Each affected `Node` updates its own neighbour and encounter records and marks the peer directly reachable only while the contact is active.
3. The peers exchange signed, bounded JSON routing summaries. Summaries contain predictability, resource summaries, forwarding reliability, and directory advertisements, but not message payloads.
4. The receiving node checks peer identity, signature, schema, timestamp, protocol version, size, and per-peer sequence number before updating its own predictability and directory.
5. Directory merging prepends the local node to an advertised path, rejects repeated nodes and loops, retains alternative next hops, and ages old information.

## Message flow

The sender creates a message addressed to a final Device ID. If the destination is an authenticated live neighbour, forwarding attempts direct delivery first. Otherwise the relay selector considers only currently connected neighbours and applies hard checks for battery, buffer, duplicate possession, TTL, path loops, and summary freshness. Eligible contacts receive a transparent weighted score. If no candidate passes policy, the message remains stored and is evaluated again after later contacts.

Every receiver stores the original absolute expiry time and runs its own relay selection. A successful simulated acknowledgement is required before sender replica state changes. The default budget moves one copy at a time; configurable budgets are split between sender and receiver. Repeated message IDs, prior path members, expired messages, and over-limit hop paths are rejected.

## Future Kotlin mapping

| Python boundary | Android/Kotlin replacement |
| --- | --- |
| `NeighbourManager` observations | BLE scan and GATT connection callbacks |
| `RoutingSummary` JSON | Versioned GATT summary characteristic or chunked payload |
| `DestinationDirectory` | Room-backed local destination and route tables |
| `IdentityVerifier` | Android Keystore signing and peer public-key verification |
| `ForwardingEngine` transfer call | Authenticated GATT message transfer plus acknowledgement |
| `Node.get_destination_directory()` | Local application service/API for UI destination selection |

The Python HMAC verifier is only a simulation fixture. The mapping above describes interfaces, not a completed Android security protocol.

## Energy estimate

The simulator uses configurable transmit and receive costs from `DAARSConfig` to reduce each node's battery percentage after message transfer attempts. Reported energy totals only include those message-radio charges. Scanning, BLE connection establishment, summary exchange, phone platform overhead, and cryptographic processing are not modeled.
