# Phase 3 Modifications – Test Re-enablement and SmartDashboard Replacement

Branch: `2027-systemcore-port` (local only; `main` untouched). Target: RobotPy 2027.0.0a8 / Systemcore.

## 1. Test re-enablement (commit `cef4e96`)

Nearly every test already passed; the work was new tests plus the porting bugs they exposed.

| Metric            | Before | After |
|-------------------|--------|-------|
| Passed            | 971    | 1044  |
| Skipped           | 21     | 21 (all `test_pathplanner.py`) |
| Line coverage     | 47%    | 52% (before the SmartDashboard work below) |

Source fixes: `BaseCommand` target resolution, `Field.__init__`, `FlipUtil.field_pose`,
`LoggedDashboardChooser` ported to `tunables.Selectable`.
New tests: `fliputil`, `statistics`, `field`, `phoenix6` utils/signals/alert, chooser, `BaseCommand`,
`ArcadeDrive`, `SubsystemBase`, `subsystems/pykit` IO classes.

## 2. SmartDashboard replacement

SmartDashboard, Shuffleboard and Sendable do not exist in WPILib 2027. Replacement rules:

| 2026 pattern                                  | 2027 replacement |
|-----------------------------------------------|------------------|
| `SmartDashboard.put_number/put_string(...)`    | `Logger.record_output("Path/Key", value)` (shows in AdvantageScope and on NT4 dashboards such as Elastic) |
| `SmartDashboard.put_string("command/<name>")`  | `BaseCommand.record_status(text)` -> `Commands/<Name>/Status` |
| `SmartDashboard.putData("Field", field2d)`     | `tunables.publish("Field", field2d)` (verified working with `Field2d`) |
| `SendableChooser` / `putData(chooser)`         | `LoggedDashboardChooser` (`tunables.Selectable`) |
| Editable numbers/booleans/strings              | `tunables` edit boxes (`LoggedNetwork*`) |

All of the ~40 commented-out / `print("... not supported in 2027")` sites dated from the 2027 port
(Nov 10-11) and were converted:

| Area | Telemetry path(s) |
|------|-------------------|
| `BaseCommand.record_status` (used by `AimToDirection`, `GoToPoint`, `SwerveToPoint`, `ApproachTag`, `ApproachManually`) | `Commands/<Name>/Status` |
| `GoToPoint` heading target | `Commands/<Name>/HeadingTargetDegrees` |
| `TrackTagCommand` | `Commands/<Name>/TagError` |
| `Gyro.dashboard_initialize/periodic` | `Gyro/Type`, `Gyro/Yaw`, `Gyro/Angle`, `Gyro/Pitch`, `Gyro/Roll` |
| `DriveSubsystem.dashboard_periodic` (sim) | `Drivetrain/x`, `Drivetrain/y`, `Drivetrain/heading` |
| `RpmSubsystem.dashboard_periodic` | `<long_name>/voltage`, `<long_name>/supply_current` (goal/current/tolerance already logged each periodic) |
| `VisionSubsystem` / `LimelightVision` | `Vision/Camera/<name>/Name`, `/Type`, `/Heartbeat`, `/LastHeartbeatTime` |
| `Robot` CPU usage | `Periodic/Robot/auto-periodic-%`, `Periodic/Robot/teleop-periodic-%` |
| `Robot` field | `tunables.publish("Field", self.field)` (simulation and real robot) |
| Simulated battery (`physics.py`) | `Simulation/BatteryVoltage` |

Also: removed dead `# from wpilib import SmartDashboard` lines, the stale NT3 chooser-listener comment in
`util/field.py`, and updated related docstrings. New tests: `tests/commands/test_command_status.py`.
Suite: **1044 passed, 21 skipped**.

## 3. Open gaps (tracked)

### Coverage gaps (0% unless noted)
- `subsystems/drivetrain/drivesubsystem.py`, `ctre_drivesubsystem.py`, `ctre_swervedrive.py`
- `subsystems/rpm/rpm_subsystem.py`, `ctre_rpm_subsystem.py`, `rev_rpm_subsystem.py`
- `subsystems/vision/limelightvision.py`, `odometry/limelight_ctre_odometry.py`; `visionsubsystem.py` (27%)
- `commands/drivetrain/trajectory.py`; `gotopoint.py` (15%), `swervetopoint.py` (17%), `aimtodirection.py` (23%)
- `commands/vision/find_object`, `follow_object`, `set_camera_pipeline`, `track_tag_command`, `turn_to_object`; `approach_tag.py` (9%)
- Partial: `wpilogreader` 34%, `elastic_utils` 50%, `util/field.py` 50%, `robot_state` 51%, `util/rev/utils` 60%, `gyro.py` 62%
- Template files `_command_template.py`, `_commandgroup_template.py` (intentionally 0%)

### SmartDashboard follow-ups
- **`AlertLogger` is non-functional in 2027.** It subscribes to `/SmartDashboard/<group>/errors|warnings|info`,
  but `wpiutil.Alert` in alpha-8 publishes no NT topics without a telemetry backend (verified: no topics
  after `Alert.set(True)`). Proposed fix: a lib_6107 alert registry that tracks `Alert` objects
  (`Alert.get()/get_text()/get_level()`) and logs them per group.
- `LoggedNetworkButton`, `LoggedNetwork*`, `nt4Publisher` docstrings/examples still reference
  `/SmartDashboard/...` NT paths. NT paths still work, so this is cosmetic; decide whether to rename the
  default root table.
- `limelight_odometry.py` has a large commented-out block using `SendableChooser`; port to
  `LoggedDashboardChooser` when that module is re-enabled.
- `pathplanner.py` docstrings mention a "sendable chooser" (deferred with pathplanner).

### Behavioral questions for the team
- `ArcadeDrive` clamps constant speeds with `max(0.0, speed)`, which blocks reverse.

## 4. Blockers

| Blocker | Impact |
|---------|--------|
| `photonlibpy` fails to import (`Timer.getMonotonicTimestamp`) | `photonvision.py`, `photonvision_sim.py` untestable |
| `pathplannerlib` has no 2027 build | `test_pathplanner.py` (21 tests) skipped |
| `navx` only available as alpha-1 | NavX gyro partially verified |
| `robotpy-native-wpihal` a8 wheel needs glibc 2.41 | Linux uses a locally built wheel (`/tmp/wheelhouse`); not reproducible in CI |
| `uv sync --locked` fails on Linux / CI | CI workflow needs the lock fixed |
| `AprilTagFieldLayout` absent in alpha-8 | `Field._layout` stays `None` |
| `util/test_competition.py` targets a removed module | Ignored in `tests/conftest.py` |
| Pigeon2 / CTRE drivetrain / CTRE RPM unverified against real 2027 vendor APIs | Needs Windows + hardware |
| `example/robotcontainer.py` imports undefined `LEFT_CAMERA_INFO` | Example does not run |
| `OpModeRobot` not yet evaluated | Possible lifecycle changes |

Phase 8 (lint/ruff/pylint/bandit) remains deferred.
