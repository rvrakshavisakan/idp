# Baseline comparison results

Generated from actual repeated simulations for seven topology and mobility scenarios. Policies share seeds, TTL, BLE range, replica budget, and workload within each scenario.
These synthetic results are for implementation checks only and do not establish comparative performance in real BLE networks.

| Scenario | Policy | Delivery ratio | Mean delay (s) | P95 delay (s) | Hops | Transmissions | Energy estimate (mJ) | Directory coverage |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| stationary | epidemic | 1.00 | 5.00 | 5.00 | 6.00 | 12.00 | 4.80 | 1.00 |
| stationary | spray_and_wait | 1.00 | 5.00 | 5.00 | 6.00 | 12.00 | 4.80 | 1.00 |
| stationary | prophet | 1.00 | 5.00 | 5.00 | 6.00 | 12.00 | 4.80 | 1.00 |
| stationary | daars00 | 1.00 | 5.00 | 5.00 | 6.00 | 12.00 | 4.80 | 1.00 |
| regular | epidemic | 1.00 | 5.00 | 5.00 | 1.00 | 1.00 | 0.40 | 1.00 |
| regular | spray_and_wait | 1.00 | 5.00 | 5.00 | 1.00 | 1.00 | 0.40 | 1.00 |
| regular | prophet | 1.00 | 5.00 | 5.00 | 1.00 | 1.00 | 0.40 | 1.00 |
| regular | daars00 | 1.00 | 5.00 | 5.00 | 1.00 | 1.00 | 0.40 | 1.00 |
| random | epidemic | 1.00 | 23.33 | 40.00 | 1.67 | 15.33 | 2.53 | 1.00 |
| random | spray_and_wait | 1.00 | 23.33 | 40.00 | 1.67 | 17.67 | 2.67 | 1.00 |
| random | prophet | 1.00 | 23.33 | 40.00 | 1.67 | 17.00 | 2.67 | 1.00 |
| random | daars00 | 1.00 | 23.33 | 40.00 | 1.67 | 17.67 | 2.67 | 1.00 |
| mixed | epidemic | 1.00 | 23.33 | 30.00 | 1.33 | 1.67 | 0.67 | 0.90 |
| mixed | spray_and_wait | 1.00 | 23.33 | 30.00 | 1.33 | 1.67 | 0.67 | 0.90 |
| mixed | prophet | 1.00 | 23.33 | 30.00 | 1.33 | 1.67 | 0.67 | 0.90 |
| mixed | daars00 | 1.00 | 23.33 | 30.00 | 1.33 | 1.67 | 0.67 | 0.90 |
| sparse | epidemic | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| sparse | spray_and_wait | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| sparse | prophet | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| sparse | daars00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| dense | epidemic | 1.00 | 5.00 | 5.00 | 1.00 | 1.00 | 0.40 | 1.00 |
| dense | spray_and_wait | 1.00 | 5.00 | 5.00 | 1.00 | 1.00 | 0.40 | 1.00 |
| dense | prophet | 1.00 | 5.00 | 5.00 | 1.00 | 1.00 | 0.40 | 1.00 |
| dense | daars00 | 1.00 | 5.00 | 5.00 | 1.00 | 1.00 | 0.40 | 1.00 |
| intermittent | epidemic | 1.00 | 25.00 | 25.00 | 2.00 | 16.00 | 2.40 | 1.00 |
| intermittent | spray_and_wait | 1.00 | 25.00 | 25.00 | 2.00 | 16.00 | 2.40 | 1.00 |
| intermittent | prophet | 1.00 | 25.00 | 25.00 | 2.00 | 16.00 | 2.40 | 1.00 |
| intermittent | daars00 | 1.00 | 25.00 | 25.00 | 2.00 | 16.00 | 2.40 | 1.00 |
