# Phase 1 Modifications: Port to RobotPy 2027.0.0a8 / Systemcore

Branch: `2027-systemcore-port` (local only, based on `2026`, baseline tag `pre-2027-port`).
Environment: Ubuntu 24.04, Python 3.14, RobotPy 2027.0.0a8 (alpha-8 required).
Scope: plan phases 0-7. Phase 8 (lint, bandit, release hardening) is deliberately deferred.

## Test results

| State                       | Result                                                 |
|-----------------------------|--------------------------------------------------------|
| 2026 baseline (before port) | 609 passed, 74 failed, 128 errors, 9 collection errors |
| Current                     | 955 passed, 21 skipped, 0 failed                       |

Run with `.venv/bin/python -m pytest -q -p no:cacheprovider`.

## Commits

| Commit  | Summary                                                                       |
|---------|-------------------------------------------------------------------------------|
| 35a056a | Skip all tests while porting (`scripts/skip_tests.py`, `tests/conftest.py`)   |
| 6328c3f | Depend on the 2027 alpha-8 stack; mechanical import rewrites                  |
| 9ab02d6 | util and pykit core ported to 2027 APIs                                       |
| 64f676c | Robot lifecycle hooks and operator interface                                  |
| 6129122 | Tunables-backed edit boxes, `LoggedMechanism2d.publish()`, `Color` constants  |
| 1c7d6ba | snake_case clean-break rename of lib_6107 API; `LoggedRobot` on HAL notifier  |
| c8207e9 | REV, NavX3, `RobotState`, smoke-import fixes, new tests                       |
| 8c7793b | Status doc; example `CANBus`/swerve constants fix                             |

## What was done

### Phase 0-1: Branch, baseline, test skipping
- Created the local branch and the `pre-2027-port` tag, then recorded the baseline.
- Skipped every test with `@pytest.mark.skip(reason="Feature is currently under development")`.
  Tests were un-skipped as each area was ported (`scripts/unskip_tests.py`).

### Phase 2: Packaging and imports
- Added `robotpy-fields` and `robotpy-navx`, allowed pre-releases, and refreshed `uv.lock`.
- Rewrote imports mechanically; `scripts/check_2027_imports.py` flags leftover 2026 imports.

### Phase 3: pykit and util
- `DriverStationBackend` replaces the old `DriverStation` class. `LoggedDriverStation` uses the new schema.
- `Alert(group, id, text, Level)`; `PowerDistribution` takes a `CANPort` (new `can_port` parameter, default `CAN_S0`).
- New `pykit/timeutil.py` bridges pykit microseconds and WPILib nanoseconds (`RobotController.set_time_source`).
- WPILib, ntcore and commands2 calls switched to snake_case.

### Phase 4: snake_case rename of lib_6107's own API
- About 65 own-defined camelCase functions were renamed with no aliases (user decision). Examples:
  `recordOutput` to `record_output`, `updateInputs` to `update_inputs`, `isFinished` to `is_finished`,
  `getSubTable` to `get_sub_table`. Call sites in src, tests, example and docs were updated.
- The `addDataReciever` typo was kept (`add_data_receiver`).

### Phase 5: Lifecycle and operator interface
- Robot hooks renamed (`robot_init`, `robot_periodic`, `disabled_init`, `autonomous_*`, `teleop_*`).
  Test mode is now Utility (`utility_*`).
- `LoggedRobot` main loop uses the 2027 HAL notifier API
  (`create_notifier`, `set_notifier_alarm`, `wait_for_object`, `destroy_notifier`).
- Operator interface: `CommandDualShock4Controller` replaces PS4, `GenericHID` from `wpilib`,
  rumble via `get_hid().set_rumble` with `LEFT_RUMBLE`/`RIGHT_RUMBLE`.

### Phase 6: Telemetry layer
- `numerical_chooser.py` rewritten on `tunables` (`IntegerEditBox`, `FloatEditBox`, `.value`).
- `LoggedMechanism2d` no longer extends `NTSendable`; `publish(table)` replaces `initSendable`.
  `Color.kXxx` is now `Color.XXX`.
- `SmartDashboard` mentions in docstrings and live code replaced by `Logger.record_output`.

### Phase 7: Hardware
- **REV:** snake_case API, enum renames (`REVLibError.OK`, `PersistMode.PERSIST_PARAMETERS`, `IdleMode.BRAKE`, ...),
  `Signal.get()` reads, closed-loop and feed-forward config renames. REV now reports rotations and RPM, so the
  subsystem converts to radians on read. Fault bitfields renamed (`raw_bits`, `esc_eeprom`, ...).
- **NavX3:** `navx_imu.py` moved to `navx.Navx` (CAN or USB). Default CAN ID is `NavX.DEFAULT_CAN_ID = 0` (a guess).
  `is_calibrating` now reflects connection state only.
- **Drivetrain:** `desaturate_wheel_velocities`, SysId `Config(step_voltage, ramp_rate, record_state)`,
  `state_enum_to_string`, `ChassisVelocities.to_robot_relative`.
- **RobotState:** odometry is created by `RobotState.configure(kinematics)` instead of importing a missing
  top-level `constants` module. Callers must call it before `periodic()`.
- **Smoke imports:** every module imports except `photonvision.py` and `photonvision_sim.py`.
- **Example:** `tuner_constants.py` uses `CANBus("")` and `with_network(canbus)`; `example/constants.py` now imports.

### New tests
`test_loggedrobot.py`, `test_numerical_chooser.py`, `test_navx_imu.py`, `test_rev_utils.py`, `test_robot_state.py`.

## Still open

1. `SmartDashboard`/`SendableChooser` remnants: `LoggedDashboardChooser`, `LoggedNetworkButton`, `util/field.py`.
2. Vision commands still use camelCase helpers (`getA`, `getHB`, `getTurnRate`, `setPipeline`, `getPipeline`, `setOnlyTagIds`).
3. Remaining camelCase external calls in `photonvision.py` (`getBestTarget`, `getTagPose`, `getTimestampSeconds`, ...)
   and commented PathPlanner code; each must be verified against the installed package.
4. Pigeon2, CTRE drivetrain and CTRE rpm code import but are not verified against 2027 Phoenix 6 hardware APIs.
5. `NavX` simulation uses the old `SimDeviceSim("navX-Sensor[4]")`, which the new `navx` package may not provide.
6. `example/robotcontainer.py` imports `LEFT_CAMERA_INFO`, never defined in `example/constants.py` (pre-existing),
   so `example/robot.py` does not import.
7. Evaluate `OpModeRobot` as the new Systemcore robot base.
8. Docstring and comment sweep for 2027 naming in files not yet touched; add tests for modules still lacking them.
9. 21 tests remain skipped; `tests/test_physics.py` and `tests/util/test_competition.py` are ignored in `conftest.py`.
10. Phase 8: lint (ruff, pylint), bandit, release hardening, CI verification.

## Blockers

| Blocker                                     | Impact                                                                      |
|---------------------------------------------|-----------------------------------------------------------------------------|
| `photonlibpy` import fails                  | `Timer.getMonotonicTimestamp` missing; `photonvision*.py` cannot be imported |
| `robotpy-pathplannerlib` has no 2027 build  | Latest is 2026.1.2; `test_pathplanner.py` skipped, PathPlanner code disabled |
| `robotpy-navx` only has 2027.0.0a1          | New `Navx` API only; no calibration state, no sim device                     |
| `robotpy-native-wpihal` 2027a8 needs glibc 2.41 | Ubuntu 24.04 has 2.39; local patched wheel works, CI `uv sync --locked` breaks |

## Notes
- Never update `main`; commit locally only with the Copilot co-author trailer.
- Stage specific paths only. Avoid `.idea`, `docs/*.pdf`, `example/uv.lock`, `networktables.json`.
