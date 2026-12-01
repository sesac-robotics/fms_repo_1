# Validation record

## Scope and provenance

This bundle preserves the physical trial runtime and includes only its imported
modules, required sensor package subset, map inputs, packaging and regression
tests. Browser UI, simulator executables, old lane planners and old test maps
are absent. Packaging metadata and two test fixture paths are adapted for this
self-contained layout; the 31 deployed runtime files are unchanged by SHA-256.
Some shared modules contain inactive general-mode branches. Physical evidence
applies only to the manually anchored `direct_trial=true` configuration.

The change is additive under `amode_driving/real_graph_trial`. Existing parent
package placeholders and all FMS, DB, Android and Admin contracts stay unchanged.
Explicit colcon base paths avoid the parent package discovery boundary.
The repository AGENTS.md and Git Workflow section 2.1 were checked; engineering
standards and driving architecture references were reviewed during the original
implementation. No system-state or client-interface redesign is introduced here.

## Physical evidence before packaging

The user observed successful real-track following and goal arrival on Pinky e086.
Two onboard controller logs contain `Reached the goal!`:

- `2026-12-01-15-59-10-669191-raspi-7993/launch.log`
- `2026-12-01-16-01-19-902926-raspi-8288/launch.log`

These are controller tolerance decisions, not measured endpoint accuracy.
Collision-stop/abort events on earlier attempts do not establish obstacle detours.
Raw logs are not bundled. No physical drive, sensor launch or simulation is run
as part of this packaging validation. The deployed robot files are read only.

## Packaging checks

- Ruff 0.11.13 lint: passed. Ruff format check: 43 files already formatted.
- Python AST, package XML, local relative-import closure: passed.
- Runtime SHA-256: all 31 files match the deployed robot.
- All five map input SHA-256 values match the prepared source data.
- Formatted Python source maximum: 199 physical lines, no file over 200.
- Explicit `colcon list --base-paths .../real_graph_trial/src` discovers exactly
  the intended `amode_driving` and `amode_manual_trial` packages.
- ROS 2 Jazzy colcon build: both packages passed (2 packages, about 2 seconds).
- Regression tests against the freshly installed packages: **102 passed**
  in 2.16 seconds. No ROS node, simulator or physical command was started.
- Remote `main` and the authorized branch were both at
  `23bcce014995768c450bf0af582d2161858e219b` before staging.

Commands, from this repository checkout:

```bash
source /opt/ros/jazzy/setup.bash
colcon --log-base /tmp/amode-upload-validation/log build \
  --base-paths Device/AMOVehicle/AmoControlBoard/DrivingController/amode_driving/real_graph_trial/src \
  --build-base /tmp/amode-upload-validation/build \
  --install-base /tmp/amode-upload-validation/install \
  --packages-select amode_driving amode_manual_trial
source /tmp/amode-upload-validation/install/setup.bash
python3 -m pytest -q \
  Device/AMOVehicle/AmoControlBoard/DrivingController/amode_driving/real_graph_trial/src/amode_manual_trial/test \
  Device/AMOVehicle/AmoControlBoard/DrivingController/amode_driving/real_graph_trial/src/amode_driving/test
```

Staged review passed: exactly 62 added files under `real_graph_trial`, with no
modifications to existing files. Total content is about 2.87 MB; the largest
file is the 1.73 MB GeoJSON. Expected generated/device-profile paths are ignored
and intended source/map inputs remain trackable. Private-key/token signatures
and excluded path checks passed. No build products, device profiles or raw logs
are staged. Push is deferred for the user's requested pre-push review.

## Remaining verification

- A fresh installation on another robot has not been tested.
- Automatic localization, arbitrary-start merging and obstacle detour/return are
  outside the physically validated trial.
- Map-wide route coverage, measured tracking error and repeatability remain open.
- Existing parent `amode_driving` is a placeholder; build only this bundle's `src`.
