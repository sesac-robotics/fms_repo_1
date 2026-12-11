# Repository checks

Run from the repository root on Python 3.12 with uv. The tree check reads the Git index, so stage only the paths under review before running it. The history check uses two existing commit references. In a shallow clone, fetch the full range first.

```sh
uv sync --locked
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked python -m unittest discover -s tests/repository
uv run --locked python -m unittest discover -s maps/tests -t maps
uv run --locked python -m unittest discover -s Equipment/AMOVehicle/AmoControlBoard/DrivingController/basic_drive/tests -t Equipment/AMOVehicle/AmoControlBoard/DrivingController/basic_drive
uv run --locked python tests/repository/check_tree.py
uv run --locked python tests/repository/check_commits.py origin/dev HEAD
```

For a release use the current remote main commit as the base. The 50 MiB per-blob limit and credential checks cover incoming commits even when a later commit deletes a file. The scanner detects known token formats, private keys and sensitive filenames. Review the staged diff manually for other secrets. Keep output and raw evidence outside the repository.

The checks validate directory guides, selected legacy paths, local Markdown links, source length, Python formatting and lint, and the checks themselves. Add application builds and tests alongside each verified import. There are no application runtimes in the reconstruction commit.

## Live presentation

Run `./demo` on the presenter desktop. The [guide](../tests/integration/README.md)
lists prerequisites and controls. The default four-car presentation starts at
the depot with one vehicle ready and three charging. Use `./demo 8` only for
the optional larger layout check.
Match the vehicle and customer stops on Android, FMS and Admin Web.
Check pickup and destination arrival clocks against real elapsed seconds.
Hide stale ETAs. Check the unloading guide appears only on FMS during cart
return. Android and Admin Web must retain the street overview throughout.
Follow the taxi, rental and cargo bookings for a full cycle. Check the rental
clock starts at handover and cart detachment precedes cargo completion.
The vehicle marker must move on all three maps and disappear from Android
at completion. Open browser details, filter history and verify refresh.
Confirm the next booking updates the passenger marker and the most recent
event appears at the top right. Click the car on the FMS map to inspect
its telemetry, assignment, charger evidence and recent history. Follow the
vehicle after drop-off. It must return to the assigned bay, finish charging
and receive release evidence before taking another ride. Normal dispatch
outside the presentation still permits reassignment during a return.
The Events badge counts vehicles requiring attention. Select a vehicle event
to inspect it without issuing a command. On Android, expand Trip details before
arrival and verify that the next automatic booking waits until details close.
Close the FMS window to end this in-memory session. Only the demo package
and its temporary ADB tunnel belong to this session.

Use the following check without an emulator or desktop after syncing Main Control.
It exercises the passenger HTTP gateway and both TCP ports on loopback.

```bash
mc=Service/AMOMainServer/AmoMainControlService
PYTHONPATH=maps:UI/MainControllerPC/AMOAdmin:Service/WebServer/AmoWebService \
  "$mc/.venv/bin/python" -m pytest -q tests/integration/fleet/test*.py
```

Build the web client with the same helper as the launcher. With npm on PATH,
run the interface checks in the frontend directory.

```bash
cd Service/WebServer/AmoWebService/frontend/admin
bash build.sh
npm run check
npm test
```

Run the Android checks below with `-PamoLive=true` as well to build the separate demo APK.

The navigation and detail flow draw on the [instructor console](https://github.com/sesac-robotics/aiot_repo_3/tree/9ffe5a8a5024609ac07e546a890ae36938e9307f/gui/instructor_console) and [student client](https://github.com/sesac-robotics/aiot_repo_3/tree/9ffe5a8a5024609ac07e546a890ae36938e9307f/gui/student_client/student_gui). The FMS keeps its IF-03 snapshot and command path. The Android app uses the existing IF-01 trip feed.

## Fleet simulation

Run `bash tests/integration/fleet/run.sh` from the root with Docker, Jazzy,
colcon, uv, JDK 21 and Android SDK 36 available. See the
[walkthrough](../tests/integration/README.md). The launcher builds the messages,
starts a disposable PostgreSQL 17 container and binds temporary loopback ports.
It uses randomized namespaces on local domains 91–94 for vehicles, 95 for
the depot and 96 for the signal. It never reads the classroom DSN or starts an AVD.
After a successful run, inspect `build/fleet-result.png` for the PyQt event log.

Run the Android checks separately to exercise the entire JVM suite.

```bash
(
  cd UI/UserMobile/AndroidApp
  export ANDROID_HOME="${ANDROID_HOME:-$HOME/Android/Sdk}"
  ./gradlew :app:assembleDebug :app:testDebugUnitTest :app:lintDebug :app:ktlintCheck
)
```

## Vehicle contract tests

Run from the repository root on Ubuntu 24.04, ROS 2 Jazzy and Python 3.12.
Use a clean shell with no other workspace overlays. The binary message tests
use the system ROS interpreter. The normal Main Control tests need no ROS.
The database fixture creates a disposable PostgreSQL 17 container on loopback.
If Docker is unavailable, check pytest's skip report before claiming DB coverage.

```bash
(
  cd Service/AMOMainServer/AmoMainControlService
  uv sync --locked
  env -u PYTHONPATH uv run --locked pytest -q -rs
)
(
  cd UI/MainControllerPC/AMOAdmin
  uv sync --locked
  QT_QPA_PLATFORM=offscreen env -u PYTHONPATH uv run --locked pytest -q -rs
)
source /opt/ros/jazzy/setup.bash
export PYTHONNOUSERSITE=1
colcon build --base-paths interfaces/amo_msgs --packages-select amo_msgs \
  --executor sequential --cmake-args -DPython3_EXECUTABLE=/usr/bin/python3
source install/local_setup.bash
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export PYTHONPATH="$PWD/Service/AMOMainServer/AmoMainControlService:$PWD/maps:$PWD/UI/MainControllerPC/AMOAdmin:$PYTHONPATH"
export PYTHONPATH="$PWD/Equipment/AMOVehicle/AmoControlBoard/DrivingController/basic_drive:$PYTHONPATH"
/usr/bin/python3 -B -m unittest discover -s tests/integration/vehicle -v
```

Expect six integration tests with no skips. Two exercise JSON identity, deadlines and stopped poses. The two-node test uses domain 97
and a unique namespace on localhost. It exercises registration and all four
topics through the pickup wait command. The separate serialization test drives
the simulated ride through synthetic boarding, alighting and depot arrival,
then decodes the IF-03 response frame with the staff client's parser. It does
not infer docking or charging from arrival. No motor publisher is created.

## PostgreSQL services and Admin Web on 2026-12-11

The [service checks](../tests/integration/README.md) cover regular PostgreSQL operation, browser roles, the isolated scenario exercise and shared F-17 artwork. Both Flyway profiles upgraded to V27 in disposable storage. The classroom stack stayed unchanged.

## Earlier three-service presentation checks on 2026-12-11

On the working tree based on `c6120cd`, the commands above passed 234 Main
Control tests, 47 PyQt tests, 8 loopback tests, 8 Vue client tests and 39 JVM
tests per Android variant. Both builds passed Android lint with 21 warnings
each. The backend test client emitted one deprecation warning. The maps (20),
driving (16), repository (6) and local vehicle contract (6) checks passed.
The six-step taxi check also passed and removed its disposable database.
Ruff, ktlint, the frontend format check, the working-tree source length and guide
checks, and `git diff --check` passed. The index was left untouched.

The desktop launcher opened the four-car FMS, Chrome and the existing Google
Play emulator. Taxi, rental and cargo completed in sequence. Pausing automatic
booking and requesting a two-minute rental at S3 produced the same assignment
in Android and FMS. The emulator showed a rental countdown and route distance
on both taxi and cargo journeys. Chrome checks covered moving markers, vehicle details,
all three services in history, filtering by rental, customers and refresh.
Closing FMS removed the demo tunnel and Chrome profile and left the AVD running.
At that point only simulation accepted rental and cargo bookings. Physical movement,
cart hardware, camera accuracy and classroom sign-in were outside this run.

## Earlier taxi-only presentation checks on 2026-12-11

The Main Control suite passed 228 tests, including mock and PostgreSQL staff
projections for taxi, rental, Cargo and charging. PyQt passed 43 tests, and the
six isolated presentation tests covered the customer feed, optional larger
fleets and depot return under queued demand. The separate six-stage simulation
also passed. Starlette reported a test-client deprecation warning.

The shared F-17 depot polygon contains synthetic C1–C4 charging positions.
These are presentation fixtures. The first version of the Android automatic loop
exercised one-way taxi bookings. Rental and Cargo rows came from staff fixtures.

## Earlier passenger tracking and FMS checks on 2026-12-11

The commands above passed on the working tree based on `c6120cd2`. Main
Control passed 225 tests, PyQt 35, the isolated demo 3, maps 20, driving 16,
repository checks 5 and local ROS 2 checks 6. Both Android builds passed the
same 26 JVM tests, APK assembly and ktlint. Android lint reported 13 warnings
and zero errors per build. One warning concerns the layout editor constructor
for the programmatically created map. Starlette reported a deprecation warning.
Ruff and the tree validator passed. The validator used the working files,
including new source, without changing the Git index. No new commits were scanned.

The six-stage run completed and removed its disposable database. With
`./demo 8`, the Google Play emulator drew changing positions for the assigned
taxi, switched to the next assignment and cleared the marker on completion.
The test covers up to one second of device clock lag. The offscreen FMS
tests clicked markers from Home and full map, verified the newest log entry,
and scrolled to the twelfth vehicle. All motion and passenger data were
simulated. These checks do not qualify physical vehicles or a production fleet.

## Earlier integration result on 2026-12-11

The working tree based on `c6120cd2` passed 302 automated tests across Main
Control (213), PyQt (27), maps (20), driving (16), repository (5), ROS (6)
and Android JVM (15). The separate fleet run completed S1 → S2 and depot
return. The capacity test used mock vehicles with PostgreSQL. The Android
debug build, ktlint, Jazzy build, Ruff and the tree validator passed.
Android lint reported 12 warnings and zero errors. Gradle and Starlette
reported deprecations. No new commits were scanned. The tree check used
working files including untracked source to preserve the index.

The test uses synthetic Vision judgements and charger readings. The camera
pipeline, physical signal lights, IF-06 traffic permissions, live vehicle
domains, SLAM poses and on-device Android behavior need separate trials.
The test bay is a fixture at DEPOT. The F-17 test seed is isolated from the
v0.2 classroom schema data. Password sign-in and one-way rides are covered.
Registration, Google sign-in, fare settlement, rental and Cargo remain outside
this one-way profile.
