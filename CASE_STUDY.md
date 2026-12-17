# FleetOS | From an alert to a reversible rollout

[Public demo](https://fleetos-production-85efef4c.up.railway.app/) · [Setup and architecture](README.md) · [Walkthrough](https://github.com/ccgspsps/FleetOS/releases/download/v1.0.0/FleetOS-Walkthrough.mp4)

## Engineering question

Can an engineer investigate a suspicious report and test a software response without changing anyone else's fleet? FleetOS separates a shared, read-only telemetry stream from session-specific deployment records. That lets visitors compare the same incident while testing different releases.

## Investigating a fault

The simulator injects three labeled 20-second bursts per minute. EV-0001 reports high battery temperature, EV-0002 loses charge and EV-0003 reports a tire pressure spike. Trigger thresholds are 55 °C or higher, at least 0.5 percentage points lost in a tick, or pressure at least 8 psi away from 41 psi. Temperature is critical. The other two rules issue warnings. Reports of the same kind on the same vehicle within 12 seconds update one incident. Incident records expire after 24 hours.

The public acceptance run recorded EV-0001 at **66 °C** against a **55 °C** threshold. The assistant returned the rule, timestamp, observed value and stored samples. A separate request matched 131 vehicles over 60 mph with AC on. The test checked all 100 returned records against both filters. Counts change as the fleet moves.

![Stored incident evidence](alerts.png)

### Choosing the detector

The reproducible benchmark trains Isolation Forest on 3,000 generated normal examples, then compares both approaches on 1,000 other normal examples and 300 synthetic faults. There are 100 faults of each kind, including milder values below the rule thresholds.

| Detector | Detected faults | Missed faults | False alarms | Recall |
| --- | ---: | ---: | ---: | ---: |
| Rules | 229 | 71 | 0 | 76.3% |
| Isolation Forest | 79 | 221 | 9 | 26.3% |

Rules drive alerts because they caught more labeled faults and were easier to explain. The model supplies a second opinion on the latest reading. The benchmark covers hand-designed distributions and offers no evidence of performance on real vehicles. Zero false alarms on this sample is not a guarantee.

## Recovering from a partial deployment

A deployment snapshots each eligible vehicle’s previous version. Four batches of 25 run against an isolated version overlay. The simulator deliberately fails every 20th installation. The completed test showed **95 successes and five failures**. Rollback restored all 95 changed versions and left five untouched. Local checks compared the full job before and after rollback with SQL. The hosted test checked the persisted API state and the original inventory.

![Completed rollout](rollout.png)

A confirmed light flash produced a fourth audit entry after queueing, completion and rollback. Missing or invalid session tokens returned 401, an unsupported command returned 422 and an unconfirmed deployment returned 409. A second session saw an empty audit log.

![Rollback and audit trail](rollback.png)

## Performance and regression report

Measured on December 17, 2026 with one Python HTTP client pool, four concurrent workers and 20 full-fleet reads per environment. Each read includes transfer and JSON decoding of 1,000 vehicles. The 95th percentile is the 19th sorted observation.

| Environment | Median | p95 | Completed requests/s |
| --- | ---: | ---: | ---: |
| Local API | 92.2 ms | 106.5 ms | 41.69 |
| Railway public HTTPS | 199.6 ms | 317.6 ms | 19.72 |

These short checks do not establish sustained capacity. Local full-fleet WebSocket message delays were 72, 65, 65, 56 and 68 ms, measured from the simulator timestamp to client decode. The mean interval was 5.001 seconds. Five samples matched PostgreSQL and the history API. EV-1000 went offline after three missed reports and came back after resuming.

A fresh Chrome session loaded the public map, filtered vehicles, inspected charts, explained an incident, ran the AC query and verified deployment, rollback and command feedback. At 390 pixels wide all four views fit without horizontal overflow. Chrome recovered after a simulated network outage. The static production build passed.

## Release boundaries

The Railway trial runs a single Docker service plus PostgreSQL. The demo keeps six minutes of telemetry to limit disk usage. There is no connection to a physical vehicle. The public assistant uses local TF-IDF intent retrieval, bounded filters and evidence templates. The optional OpenAI integration was tested with mocked success, malformed output and timeout responses only. No provider key was configured. The next production steps would be authenticated roles, a durable deployment queue, longer load tests and validation against independently labeled data.
