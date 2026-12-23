# Phase 2: pyfrc Removal

pyfrc is archived. Its README states: "robot testing and simulation have been folded into wpilib starting with
the 2027 season". The 2027 stack installed here provides the replacements:

- `wpilib.simulation` (sim classes, `DriverStationSim`, `pause_timing`, ...)
- `wpilib.testing` (pytest plugin with `robot` / `control` fixtures, `RobotTestController`, and
  `wpilib.testing.robot_tests` with ready-made autonomous/teleop/opmode smoke tests)
- `python -m robotpy sim` / `python -m robotpy test` (robotpy-cli) to run simulation and tests.

## What relied on pyfrc and what changed

| Area                                                              | Change                                                                          |
|-------------------------------------------------------------------|---------------------------------------------------------------------------------|
| `PhysicsInterface` type hints (subsystem, drivetrain, gyros)      | Now typed as `lib_6107.physics.PhysicsEngine` (TYPE_CHECKING import)            |
| `lib_6107/physics.py` docs and API                                | Reworded; `PhysicsEngine(robot)`; `RoboRioSim.set_vin_voltage`                  |
| `Robot.simulation_init` / new `Robot.simulation_periodic`         | Engine created without pyfrc; `update_sim(now, dt)` is now driven by the robot  |
| `example/physics.py`                                              | Removed (pyfrc physics-module hook; the base engine is driven by `Robot`)       |
| `example/tests/pyfrc_test.py`                                     | Removed (`from pyfrc.tests import *`)                                           |
| `example/requirements.txt`                                        | `pyfrc` pin removed                                                             |
| `tests/test_physics.py`                                           | Updated to the new signature, un-skipped and re-enabled (+2 tests)              |
| AGENTS.md, copilot-instructions, constants/robot docstrings       | pyfrc references replaced                                                       |

Test count: 971 passed, 21 skipped, 0 failed.

## Follow-ups (new tests to write)

- Add `from wpilib.testing.robot_tests import *` to an example/tests module once the example robot imports
  (blocked by the missing `LEFT_CAMERA_INFO`, photonlibpy and the navx modules).
- Write `wpilib.testing` based robot tests using the `robot`/`control` fixtures.
- Confirm `simulation_periodic` timing in a real `robotpy sim` run (a NT/GUI run was not done here).
- `uv.lock`/`example/uv.lock` may still carry pyfrc pins; regenerate when the locks are refreshed.
