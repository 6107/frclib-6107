# Phase 2 Modifications: pyfrc Removal and Native HAL Build

Branch: `2027-systemcore-port` (local only). Environment: Ubuntu 24.04 (glibc 2.39), Python 3.14 (pyenv),
RobotPy 2027.0.0a8.
Scope: remove the deprecated pyfrc dependency and get the real `robotpy-native-wpihal` a8 running on Ubuntu 24.04.
Per request, photonlibpy, pathplanner and navx areas were avoided (except a trivial type-hint import fix in
`navx_imu.py`).

## Test results

| State                   | Result                                |
|-------------------------|---------------------------------------|
| End of phase 1          | 955 passed, 21 skipped, 0 failed      |
| Current (after phase 2) | 971 passed, 21 skipped, 0 failed      |

Run with `.venv/bin/python -m pytest -q -p no:cacheprovider`.

## Commits

| Commit  | Summary                                                                                    |
|---------|--------------------------------------------------------------------------------------------|
| eb2a5fe | Remove pyfrc; drive `PhysicsEngine` from `Robot.simulation_periodic`; re-enable physics tests |

## 1. pyfrc removal

pyfrc is archived; robot testing and simulation were folded into WPILib in 2027 (`wpilib.simulation`,
`wpilib.testing`, `python -m robotpy sim|test`). Details in `docs/phase-2-pyfrc-removal.md`.

- `PhysicsInterface` type hints (subsystem, drivetrain, gyros) now use `lib_6107.physics.PhysicsEngine`.
- Fixed wiring bugs: `Robot.simulation_init` called `PhysicsEngine(self, container)` (wrong arity); nothing called
  `update_sim`. Added `Robot.simulation_periodic`, which drives `update_sim(now, dt)`.
- `RoboRioSim.setVInVoltage` changed to `set_vin_voltage`.
- Removed `example/physics.py`, `example/tests/pyfrc_test.py` and the `pyfrc` pin in `example/requirements.txt`.
- `tests/test_physics.py` updated to `PhysicsEngine(robot)`, un-skipped, removed from `collect_ignore`; added two
  `simulation_periodic` tests (+16 tests overall).
- Docs/comments (AGENTS.md, copilot-instructions, constants, robot, physics, `scripts/check_2027_imports.py`)
  no longer reference pyfrc as a dependency.

## 2. Native wpihal on Ubuntu 24.04 (environment only, not committed)

The a8 `robotpy-native-wpihal` Linux wheel is built on a newer distro. The cause is the prebuilt native libraries
in the wheel, not Ubuntu's Python or the pyenv build of 3.14 (both use the system glibc 2.39).

- `libwpiHal.so` required glibc 2.41. Rebuilt from allwpilib at `2612c9c88` (the commit pinned in mostrobotpy
  `rdev.toml`) with CMake + `g++-14` (installed via apt, needed for C++23 `<print>`). Result needs glibc <= 2.34.
- `libMrcLib.so` (prebuilt, no source located) imports `sched_setattr` (glibc 2.41). Satisfied by a small
  `libsched_shim.so` compiled from a 5-line C file that issues the syscall.
- Repackaged as `/tmp/wheelhouse/robotpy_native_wpihal-2027.0.0a8-py3-none-manylinux_2_38_x86_64.whl` and installed
  with `uv pip install --find-links /tmp/wheelhouse --no-deps robotpy-native-wpihal==2027.0.0a8`.
- Verified: `hal.initialize()` works, `RuntimeType.SIMULATION`, full suite passes.
- Build trees live in `/tmp` (`allwpilib`, `wbuild`, `shim`); they are not persistent. Real 2027 development
  is planned on Windows 11, where the stock wheel imports without issue.

## Open tasks

- Write `wpilib.testing` based robot tests (`robot`/`control` fixtures, `wpilib.testing.robot_tests`); blocked for
  the example robot by the items below.
- Confirm `simulation_periodic` timing in a real `robotpy sim` run (only mock-tested so far).
- `uv.lock` / `example/uv.lock` may still carry pyfrc pins; regenerate when refreshed.
- Carry-over from phase 1: SmartDashboard/SendableChooser remnants (`LoggedDashboardChooser`,
  `LoggedNetworkButton`, `util/field.py`), camelCase vision command helpers, unverified CTRE/Pigeon2 hardware APIs,
  `example/robotcontainer.py` imports an undefined `LEFT_CAMERA_INFO`, evaluate `OpModeRobot`, docstring sweep,
  21 skipped tests, `util/test_competition.py` still in the `conftest` ignore list.
- Phase 8 (lint, bandit, release hardening) remains deferred.

## Blockers

| Blocker                                                           | Impact                                        |
|-------------------------------------------------------------------|-----------------------------------------------|
| photonlibpy fails to import (`Timer.getMonotonicTimestamp`)       | Vision subsystems/commands, example robot     |
| `robotpy-pathplannerlib` has no 2027 build                        | PathPlanner commands/tests                    |
| `navx` is a1 only (camelCase API)                                 | NavX gyro, sim device                         |
| Local-only wpihal wheel; `uv sync --locked` fails on Ubuntu/CI    | Linux CI cannot install the a8 stack          |
