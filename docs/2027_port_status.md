# 2027 / Systemcore Port Status

Branch: `2027-systemcore-port` (local only, based on `2026`; baseline tag `pre-2027-port`).
Target: RobotPy 2027.0.0a8, Python 3.14, Ubuntu 24.04 development host.

## Test results

| State | Result |
|-------|--------|
| 2026 baseline (before port) | 609 passed, 74 failed, 128 errors, 9 collection errors |
| 2027.0.0a8 (alpha) | 955 passed, 21 skipped, 0 failed |
| 2027.1.0b1 (beta-1) | 542 passed, 30 skipped, 3 xfailed, 0 failed |

## Completed phases

- **0-1** Branch, baseline, all tests initially skipped (`scripts/skip_tests.py`), then un-skipped per area.
- **2** Dependencies (`robotpy-fields`, `robotpy-navx`, pre-release allowed), mechanical import rewrites
  (`scripts/check_2027_imports.py`).
- **3** pykit/util: `DriverStationBackend`, `LoggedDriverStation` schema, `Alert(group, id, text, Level)`,
  `PowerDistribution(CANPort)`, ns/us time bridge (`pykit/timeutil.py`).
- **4** Clean-break snake_case rename of lib_6107's own API (no aliases), e.g. `record_output`, `update_inputs`.
- **5** Robot lifecycle (`robot_init`, `utility_*` replaces test mode), `LoggedRobot` on the HAL notifier API,
  operator interface (`CommandDualShock4Controller`, `GenericHID.RumbleType.LEFT_RUMBLE`).
- **6** Telemetry: tunables-backed edit boxes, `LoggedMechanism2d.publish(table)` replaces `NTSendable`.
- **7** Hardware: REV (snake_case, `Signal.get()`, native rotations/RPM converted to rad), NavX3 (`navx.Navx`),
  `RobotState.configure(kinematics)`, swerve kinematics names, SysId config kwargs, `CANBus`.
- **8 (beta-1)** Branch `wpilib-beta-1`: pinned `wpilib`/`robotpy`/`cpy6107`/`pykit-6107` to
  `2027.1.0b1` (Python bumped to >=3.15, see `src/lib_6107/util/free_threading.py`). Key breaking
  changes handled: robot lifecycle hooks renamed `*_init`/`*_exit` -> `*_start`/`*_end`
  (`disabled_start`, `simulation_start`, `utility_end`, ...); `wpilib.simulation.RoboRioSim` ->
  `SystemcoreSim`; `wpilib.DriverStationBackend` lost `get_alliance`/`get_location`/`is_disabled`
  (moved to `wpilib.MatchState`/`wpilib.RobotState`; `DriverStationBackend` now only has
  joystick/HID methods); `pykit-6107`'s `LoggedRobot` moved `CommandScheduler.run()` into its own
  base-class scheduler slot (`set_scheduler`/`_run_command_scheduler`) instead of user
  `robot_periodic()`; `robotpy_fields` now returns AprilTag poses in the `CENTER_RED_2027`
  coordinate convention (see `field/coordinates.py`) instead of `BLUE_ORIGIN_2026`.
  `robotpy-rev`/`robotpy-navx`/`photonlibpy` have no beta-1 release, so they were dropped as hard
  dependencies and are now optional/lazy imports (`util/telemetry_mode.py`,
  `subsystems/rpm/rpm_subsystem.py`, `subsystems/subsystem.py`), guarded in tests via
  `pytest.importorskip(...)`. `src/lib_6107/pykit/` (deleted earlier in commit `16ca8b1` when that
  code moved to the separate `pykit-6107` package) still had ~25 stale test files under
  `tests/pykit/*` plus two other files importing `lib_6107.pykit.*`; these were removed/repointed
  to `pykit.*` (the `pykit-6107` package already has its own equivalent, verified test suite).

## Remaining / not yet ported

- Phase 8 (lint, bandit, release hardening) intentionally deferred.
- `LoggedDashboardChooser`, `LoggedNetwork*` and `LoggedNetworkButton` are now tunables-backed (shown in Elastic);
  `AlertLogger` reads `/Alerts/<group>/...`, fed by `util/alerts.py` `AlertPublisher`.
- Field/AprilTag support moved to `lib_6107/field/` (`GameField`). The Limelight/PhotonVision hooks
  (`_on_field_change`, layout upload/estimator) are import-clean but untested; `photonlibpy` 2027.0.0a2 still imports
  the removed `AprilTagFieldLayout`. The 2027 field coordinate system is not yet known (2026 coordinates in use, see
  `field/coordinates.py`).
- Limelight-style camera helpers (`getA`, `getHB`) and `drivetrain.getTurnRate` used by old vision commands.
- Pigeon2/CTRE drivetrain and rpm code import cleanly but are untested against hardware APIs.
- `example/`: `robotcontainer.py` imports `LEFT_CAMERA_INFO` which `example/constants.py` never defined
  (pre-existing).

## Blockers

- ~~pyfrc blocker~~ resolved: pyfrc is deprecated; simulation and testing are part of WPILib in 2027
  (see `docs/phase-2-pyfrc-removal.md`).
- `photonlibpy` fails to import (`Timer.getMonotonicTimestamp`): `photonvision*.py` cannot be imported.
  Still true on beta-1; no beta-1-compatible release yet.
- `pathplannerlib` (the `6107/pathplanner` fork, a pure-Python package with no compiled extensions —
  there is no "cp315" wheel tag to wait on) had its dependency pins bumped locally to `>=2027.1.0b1`
  on 2026-12-22 (confirmed via `git diff` on `../pathplanner/pathplannerlib-python`; `uv lock` and the
  full test suite re-verified clean against it). Still open: (a) no beta-1-compatible release has
  been published to PyPI yet (latest `robotpy-pathplannerlib` there is `2026.1.2`), and (b) the
  vendor fork's `NamedCommands` API is still camelCase (`registerCommand`/`hasCommand`/`getCommand`,
  not `register_command`/`has_command`/`get_command`) — confirmed unchanged after the dependency
  bump: `tests/commands/test_pathplanner.py` and the four `*_pathplanner_register*` tests
  (`test_aimtodirection.py`, `test_arcade_drive.py`, `test_gotopoint.py`, `test_swervetopoint.py`)
  remain `@pytest.mark.skip`'d. A local editable source (`../pathplanner/pathplannerlib-python`) is
  used for development. Once a beta-1-compatible release is published **and** `NamedCommands` is
  renamed to snake_case, switch `pyproject.toml` off the editable source override (see
  `BETA-1-UPDATE-PLAN.md` task 12).
- `robotpy-navx` only has 2027.0.0a1 (new `Navx` CAN/USB API; no calibration state, no sim device);
  no beta-1-compatible release yet, so `navx` is now an optional import (see `pytest.importorskip`
  guards in `tests/subsystems/gyro/test_navx_imu.py`).
- `robotpy-rev` likewise has no beta-1-compatible release; optional import (`_MissingRev` fallback in
  `rpm_subsystem.py`, `pytest.importorskip("rev")` guards in `tests/subsystems/test_rev_*` and
  `tests/util/test_rev_*`).
- `robotpy-native-wpihal` 2027a8 wheels need glibc 2.41; Ubuntu 24.04 uses a locally patched wheel
  (local only; breaks `uv sync --locked` in CI). Still applies to the beta-1 wheels.
