# Architecture baseline

The supplied SW Dev drawing determines the component paths in the [directory index](../README.md).
Admin and fleet monitoring share a single PyQt6 process, login and role-aware navigation.
The customer client is Kotlin Android. The Python Web Service serves the customer API.
The live presentation adds a read-only Vue companion. The original classroom clients
remain separate. This branch runs without a Java gateway or Spring server.

| Initiator or producer | Peer | Target transport | Evidence for integration |
| --- | --- | --- | --- |
| PyQt Admin | Python Main Control | TCP | Role enforcement, session expiry, reconnect and observed status |
| Customer app | Python Web Service | HTTP over TLS in deployment | Authentication, idempotent booking and history isolation |
| Web Service | Main Control | TCP | Request correlation, timeout and error propagation |
| Main Control | PostgreSQL | TCP | Migration from a previous schema and a new database |
| Camera Streamer | AI Interface | UDP image stream | Vehicle identity, timestamp, loss and reordering |
| AI Interface | Vision and Main Control | HTTP | Match observation to frame and handle stale data |
| Main Control | Driving, depot and signal controllers | ROS 2 | Distinguish receipt, execution and observed state |
| Depot Controller | Parking and charging controllers | ROS 2 | Sensor evidence for occupancy and release |

## Decisions before importing code

- The previous staff sign-in used a browser route packaged with the old administrative frontend. Verify the replacement sign-in and callback separately from the PyQt user interface. Migrate legacy gateway-based signal commands deliberately.
- The earlier camera trial used ROS 2 best-effort delivery. Agree on the UDP framing or document a reviewed transport change before connecting both ends.
- Preserve database history when reviewing migrations. Test against an isolated upgrade fixture and a fresh database. Never initialize a replacement classroom database as part of this migration.
- Confirm taxi boarding, rental expiry and Cargo handoff guards with the state and scenario owners. A charging threshold alone cannot prove bay release or dispatch eligibility.

## Three-service presentation

The [one-command demo](../tests/integration/README.md) connects the Android demo
package to the customer gateway on IF-01, then Main Control on IF-02. FMS uses
IF-03. The restored [Vue source](https://github.com/sesac-robotics/fms_repo_1/tree/f73221aaf6b8a646d4cca6ae001451c1fca60be5/Server/WebServer/AmoWebService/frontend/admin)
runs on a separate loopback origin. A single-use link grants one tab access
to the simulated staff session. Browser users can inspect the fleet and
exercise staff administration. The gateway excludes vehicle and signal commands.
The optional taxi exercise has its own in-memory history and does not submit bookings.

SR-002 and SD-10 take precedence over the rental drawing's initial destination.
The caller supplies pickup and duration. A simulated handover starts the clock
and reveals a scripted destination. SD-11 uses separate observed loading,
coupling, drive-profile, pickup, delivery and detachment steps. The simulator
advances twice as fast as elapsed time. Pose age still uses UTC receipt time.
The presentation keeps simulated accounts, trips and evidence in memory.

## Regular service and administration

The normal Android client sends the same service codes to the passenger API.
V27 stores responsibility for each request, rental time and return intent,
and ordered cargo progress. The Main Control writer recovers these in the same
transaction model as taxi assignments and receipts. Existing rental and cargo
rows remain historical unless owned by that writer. Without a connected vehicle,
new requests wait for dispatch. Only an authenticated customer can set the
destination after handover and request return. Cargo uses separate IF-13 evidence.

The Admin Web launcher connects to IF-03. PostgreSQL holds staff accounts,
session revocations, Google subject links, approvals, menu labels and audit
records. Role checks run at Main Control. A staff decision and its session and
audit effects commit together. Desktop codes are single-use and expire after
60 seconds or a restart. The browser gateway has no database credentials.
[F-17 measurements and revision](../maps/amode_map/f17_features.py) define
one lower-left metre frame. The FMS floor plan and the navigation export retain
lane and signal detail. Driving consumes that export. Vision has no map reader yet.
Only FMS adds cart-return guides during TO_DECOUPLE and DECOUPLE_WAIT.
At build time Android and Admin Web derive one street overview and display
metadata from the validated graph. Neither client needs the navigation graph.
History replay requires the recorded frame and version to match the current map.

Main Control estimates travel time to the active customer stop from a fresh
position sample. The simulator integrates the remaining segments at their
speed limits and adjusts for playback speed. Regular reports use the lane
planner and configured speed. Android counts down from the sample timestamp
and hides estimates on expiry. A countdown never advances the trip state.

## Local taxi integration

The [fleet trial](../tests/integration/README.md) connects the Kotlin API,
the Python gateway, Main Control, PostgreSQL and the PyQt staff client.
The Web Service stays in the request path pending approval of the IF-02 change.
The local launch harness injects a ROS vehicle link into Main Control. Ordinary
startup keeps ROS vehicle links disabled unless explicitly configured. Vehicle command
acceptance, stopped pose, Vision confirmation and facility occupancy each
have separate evidence. The simulator uses its own traffic timing while the
IF-11 exchange independently verifies staff commands and displayed board state.

The passenger baseline is a selective import of local work on
`feature/android-taxi-baseline` at `59f247f`, including its uncommitted changes.
The Korean Android guide records the original client at `f73221a`.
The same revision's SignalKit firmware defines the six timing fields.
No field configuration, account data or model weights are included.
