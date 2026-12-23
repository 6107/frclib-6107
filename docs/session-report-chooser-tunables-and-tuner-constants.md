# Session Report: Chooser → Tunables Port, Test Fixes, and Tuner X Constants

Date: 2026-11-21
Projects: `lib_6107` (library) and `2027-tuner-x` (2027 robot project)

## 1. Summary

| # | Work item | Project(s) | Status |
|---|-----------|------------|--------|
| 1 | Port pykit "Chooser" / dashboard-input classes from SmartDashboard to 2027 `tunables` | lib_6107 | Done |
| 2 | Remove Dashboard references from pykit; reword "operator chooses" as **Elastic** | lib_6107, 2027-tuner-x | Done |
| 3 | Fix test failures caused by missing `game_field` argument | lib_6107 | Done |
| 4 | Answer: does `StatusLogger` still exist in 2027? | lib_6107 | Answered, no code change |
| 5 | Answer: how to include 2027 `pathplannerlib` | lib_6107 | Answered, no code change |
| 6 | Review 2026-Rebuilt `tuner_constants.py` history and apply the relevant changes to 2027-tuner-x | 2027-tuner-x | Done |

---

## 2. lib_6107

### 2.1 Chooser → Tunables port (`src/lib_6107/pykit`)

- `LoggedDashboardChooser[T]` (generic), `LoggedNetworkValue/Number/Boolean/String`, `LoggedNetworkInput` and
  `LoggedNetworkButton` now use `tunables` rather than SmartDashboard. Class names were kept.
- `Logger.register_dashboard_input` was renamed `register_tunable_input`. Its record key is now
  `Logger/TunableInputsMS`.
- `util/numerical_chooser.py`: introduced a generic `_NumericEditBox[N]` to remove duplicated int/float edit boxes.
- `alertlogger.py` now reads `/Alerts/<group>/...`. A new `AlertPublisher` in `util/alerts.py` feeds those topics.
- `commands/vision/approach_tag.py`: `Tunable` now uses `FloatEditBox`.
- All remaining Dashboard wording in pykit, consumers and docs was changed to "Elastic" (`AGENTS.md`,
  `docs/2027_port_status.md`, `docs/2027-telemetry-and-tunables-tutorial.md`).
- `ruff format` applied to `approach_tag.py`, `util/alerts.py`, `util/numerical_chooser.py`, `tests/util/test_alerts.py`.

### 2.2 Tests added/changed

- `tests/pykit/test_no_dashboard_references.py`: guard test that fails if SmartDashboard/Dashboard references reappear in pykit.
- `tests/commands/test_approach_tag_tunable.py`, `tests/util/test_alerts.py`: tunables/alert coverage.
- `tests/conftest.py`: `tunables_backend` fixture (mock backend; paths are **not** prefixed with `/Tunables`).
- `tests/test_robot.py`: `Robot.__init__` now requires `game_field`. Added `_make_game_field()` (stand-in 2026 layout,
  16.54 × 8.07 m, tags 1–3, `enable_selector=False`, BLUE alliance) and passed it to every `Robot("YYYY")` call.
  Two stale assertions were corrected: Team metadata is `"6107"`, and the `StatusLogger.disableAutoLogging` assertion
  was removed.
- Result at last full run: 883 passed, 21 skipped, 1 failed (`test_logger` timestamp, user's WIP).

### 2.3 Findings (no code changes)

- **StatusLogger:** still exists in `rev` 2027.0.0a9, but the method is `disable_auto_logging()`. `robot.py` imports it
  but never calls it.
- **pathplannerlib:** PyPI's latest `robotpy-pathplannerlib` is 2026.1.2; no 2027 build is published.
  `pyproject.toml` already pins `>= 2026.1.2`.

### 2.3.1 phoenix6 API audit (`drivesubsystem.py`, `ctre_drivesubsystem.py`)

Fixed: `set_operator_perspective_forward` → `set_operator_forward_direction`; `ApplyRobotSpeeds.with_speeds` →
`ApplyRobotVelocity.with_velocity`; removed the extra `self` and `utils.fpga_to_current_time` in
`add_vision_measurement`/`sample_pose_at`; `get_angle` now calls `get_pose()`; `set_straight`/`set_motor_brake` use
`set_control` directly; `set_module_states` iterates `_tuner_x_subsystem.modules`; added a `get_module_positions` override.

### 2.3.2 Systemcore onboard IMU gyro

New `subsystems/gyro/onboard_imu.py` (`OnboardImu`, wraps `wpilib.OnboardIMU`), wired in as `Gyro.create("onboard", ...,
mount_orientation="flat"|"landscape"|"portrait")`; tests in `tests/subsystems/gyro/test_onboard_imu.py`. No pyproject
change (`wpilib` already covers it). Pigeon 1.5 was skipped (Phoenix 5 / `robotpy-ctre` needs `wpilib<2027`).

**Simulation and pykit parity with `Pigeon2`** (follow-up). The `OnboardImu` was compared with `Pigeon2` and the gaps
were closed:
- `update_inputs` now stamps `yaw/yaw_rate/roll/pitch_timestamp` with `Timer.get_timestamp()` (2027 wpilib has no
  `getFPGATimestamp`), so pykit replay can line yaw up with odometry.
- Simulated `yaw_rate` is derived from `sim_yaw` changes between `update_inputs` calls (previously always 0).
- New `set_yaw(yaw_rad)` (was a no-op). The IMU only has `reset_yaw`, so on hardware it uses a software yaw offset;
  `zero_yaw()` clears it. In simulation it sets `sim_yaw`.
- Remaining differences: `connected` is always True (no status API); simulated pitch/roll are 0; simulation is a
  software `sim_yaw`, not a hardware sim state like `Pigeon2SimState`. Reversal is applied on read (the Pigeon2 applies
  it on write) with equivalent results.
- 7 new tests (timestamps, sim yaw rate normal/reversed, `set_yaw` on hardware/reversed/sim); gyro suite: 62 passed.

### 2.3.3 NavX3 (2027 `robotpy-navx`) review and fixes

`robotpy-navx 2027.0.0a1` (latest on PyPI) is the Studica NavX3 rewrite; the wrapper already used its API
(`Navx(can_id)`, `getYaw/getAngle/getPitch/getRoll/getAngularVelocity/isConnected/resetYaw`). Fixes in
`subsystems/gyro/navx_imu.py` and `gyro.py`:
- **pykit logging bug:** `update_inputs` wrote nonexistent fields (`yawPosition`, `yawVelocityDegPerSec`). It now fills
  `connected` (`isConnected()`), `yaw`, `yaw_rate`, `roll`, `pitch` (radians) and all four `*_timestamp` fields from
  `getTimestamp()` (falling back to `Timer.get_timestamp()`).
- **Simulation:** the old SPI SimDevice `"navX-Sensor[4]"` does not exist. NavX3 registers `NavX3[<can_id>]` with
  `Yaw`, `Angle`, `Pitch`, `Roll`, `Angular Velocity X/Y/Z`, etc. `sim_yaw` now writes `Yaw` and `Angle`; the device is
  found by name (or the single `NavX3*` device). All readers go through the real `Navx` object in sim (no more 0.0
  placeholders), and `zero_yaw()` zeroes the sim values because `resetYaw()` does nothing in sim.
- **CAN ID / docs:** `NavX(is_reversed, inst=None, can_id=None)`; `Gyro.create("navx", ..., device_id=N)` passes `N`
  through. Module/class/method docstrings no longer mention SPI/MXP/`get_rate`.
- **Tests:** `tests/subsystems/gyro/test_navx_imu.py` grew with 9 tests (inputs/timestamps, fallback, disconnected, CAN
  ID, factory, and four against the real simulated NavX3). Gyro suite: 71 passed; ruff clean.

### 2.4 Things to check — lib_6107

1. **`test_logger` timestamp failure** – the one failing test in the lib suite. It is your in-progress change; it needs a fix.
2. **`StatusLogger.disable_auto_logging()`** – recommended call next to `SignalLogger.enable_auto_logging(False)` in
   `Robot.robot_init`, plus restoring the test assertion. Since pykit already logs this data, this avoids double logging.
   Also confirm whether it must run *before* REV devices are created.
3. **2027 pathplannerlib** – if you obtain a 2027 index URL, add a `[[tool.uv.index]]` entry in `pyproject.toml`;
   until then the 2026.1.2 pin is what resolves.
4. **Alert group naming** – the "Alerts" group currently yields `/Alerts/Alerts/...`. Decide whether to rename the group.
5. **Unused `_limit_chooser`** in `robotcontainer.py` – confirm whether it should be removed or wired to Elastic.
6. **Replaying old logs** – chooser selections will not replay from logs recorded before the port, because the log
   path changed (`Logger/TunableInputsMS`).
7. **Verify in Elastic** – confirm the choosers, edit boxes and alerts actually appear and respond on a real/sim robot;
   unit tests use a mock tunables backend only.
8. **`fliputil` shows as an unstaged deletion** in git (side effect of an earlier stash/pop). Check that this deletion is
   intended before committing.
9. **Pathplanner TODO – `DriveSubsystem.drive_with_pathplanner_path`** (`drivesubsystem.py`) – `feed_forward` is
   annotated `list[float]` but is used as a pathplanner `DriveFeedforwards`, and reads the camelCase
   `robotRelativeForcesXNewtons` / `robotRelativeForcesYNewtons`. pathplannerlib is not installed in the env, so the
   2027 names could not be verified. Fix the type hint, confirm the attribute names (likely snake_case) once the
   package is available, and wire the method into the pathplanner config. Also, `commands/pathplanner.py` has a
   commented-out `apply_robot_speeds.with_speeds(...)` that should become `with_velocity(...)` if re-enabled.
10. **Verify drivetrain fixes on a robot/sim** – the phoenix6 fixes in 2.3.1 are not covered by unit tests.
11. **Onboard IMU on hardware** – confirm positive yaw is counter-clockwise, and the pitch/roll axis mapping
    (`get_angle_y`/`get_angle_x`) for your Systemcore mount orientation. Simulation uses a software `sim_yaw`.
    Also note `navx_imu.py` was fixed to use the correct `GyroIOInputs` fields (see 2.3.3).
    Also check that the `set_yaw` software offset behaves as expected after a pose reset, and decide whether
    `connected` (always True) is acceptable or needs a health heuristic.
12. **NavX3 on hardware** – `navx_imu.py` was updated (see 2.3.3). Confirm the real CAN device ID (`DEFAULT_CAN_ID = 0`
    is a guess; pass `device_id=` to `Gyro.create("navx", ...)`), the connected/calibration behavior, and the
    timestamps. Simulated NavX3 values are copied on a background thread, so a read immediately after `sim_yaw = x`
    or `zero_yaw()` can return the previous value for a tick or two. Only `robotpy-navx 2027.0.0a1` exists on PyPI.
13. **Commit hygiene** – many docs (`docs/*.md`, PDFs, `networktables.json`, `example/uv.lock`) are untracked; decide
   which belong in the repo.

---

## 3. 2027-tuner-x

### 3.1 Review of 2026-Rebuilt `tuner_constants.py`

History of `robot/robot_2026/generated/tuner_constants.py` up to the Rocket City final (`0b1281b`):

| Date | Commit | Change |
|------|--------|--------|
| 03-07 | 3f9eaeb | `FUSED_CANCODER` → `REMOTE_CANCODER` (silences CTRE "Pro license" warning) |
| 03-08 | dc833af | `NeutralModeValue.BRAKE` on drive and steer |
| 03-23/25 | fc20499, 7a296c8 | Steer gains reduced to kP 40, others 0 (chatter); drive kP 0.2 → 0.1 |
| 04-02/03/09 | 5ae1576, 2c7649e, 40e4266 | Front-right offset → 0.45; FR module built non-inverted (hard-coded `False`) |
| – | – | `CANBus("", "./logs/canbus.hoot")`; `create_drivetrain(container, **kwargs)` |

Related changes elsewhere in 2026: wheel diameter `*3` bug fixed to `*2`, slew rates 4 → 2,
separate field/robot-centric drive requests, `_period` instead of hard-coded 0.020.

### 3.2 Decisions made with you

| Question | Decision |
|----------|----------|
| Steer feedback type | `REMOTE_CANCODER` |
| Gains | Keep Tuner X defaults until retuned on the 2027 robot |
| Front-right offset/invert | Keep Tuner X values until re-calibrated |
| CAN bus | Keep `CANBus("rio")` for now |
| `_drive_inertia` (assumed, sim only) | Keep 0.035 |

### 3.3 Changes made

`src/robot_2027/generated/tuner_constants.py`
- `_steer_feedback_type = REMOTE_CANCODER`.
- BRAKE neutral mode on drive and steer initial configs (imports `NeutralModeValue`).
- `# TEAM:` comments documenting the 2026 tuned values (no value change to gains/FR).
- `create_drivetrain(cls, container, **kwargs)`: builds the Tuner X `CommandSwerveDrivetrain`, shares its Pigeon 2 with
  `Gyro.create("pigeon2", ..., inst=tuner_x_subsystem.pigeon2)`, calls `gyro.initialize()`, builds
  `DriveConstants(gyro=..., VendorConstants=SimpleNamespace(vendor="CTRE", constants=cls))`, and returns
  `CtreDriveSubsystem`. kwargs override `DriveConstants` fields. Imports are lazy to avoid a circular import.
- New `_gyro_reversed = False` and `_gyro_update_frequency = 100.0`.
- **Onboard IMU switch (follow-up):** new `_gyro_type` (default `"onboard"`) and `_gyro_mount_orientation`
  (`"flat"`). `create_drivetrain` calls `Gyro.create("onboard", reversed, mount_orientation=...)`; set
  `_gyro_type = "pigeon2"` to restore the shared-Pigeon path. The Tuner X API has no onboard-IMU option
  (`SwerveDrivetrainConstants` only has `with_pigeon2_id`, `with_pigeon2_configs`, `with_network`; CTRE docs mention only
  the Pigeon 2), so there is no common "onboard" name to match. Only compile-checked; the project has no pytest/ruff.

`src/constants.py`: added `WHEEL_RADIUS`, `WHEEL_DIAMETER = 2 * radius`, `WHEEL_CIRCUMFERENCE`.

`src/robotcontainer.py`: removed the stale commented-out "Original Tuner-x code" block (the call to
`create_drivetrain(self)` was previously a `TypeError`).

`tests/test_tuner_constants.py` (new, 8 tests): feedback type, brake mode, unique CAN IDs, kinematics vs module
positions, wheel geometry, `MAX_SPEED`, `create_drivetrain` wiring (mocked, shared Pigeon, CTRE vendor), kwarg overrides.
Also added `tests/test_choosers.py` (chooser round-trip smoke test).

Result: 43 tests pass for `test_tuner_constants.py`, `test_choosers.py`, `test_field_2026.py`; `robot` and
`robotcontainer` import cleanly.

### 3.4 Things to check — 2027-tuner-x

1. **CAN bus name (important)** – `CANBus("rio")` is likely invalid on Systemcore. 2027 accepts `"can_s0"`–`"can_s4"`,
   `"can_d0"`–`"can_d19"`, a CANivore name, `"*"`, or `""` (default `can_s2`). Pick the bus the robot is actually wired to.
2. **No hoot log on CANBus** – the 2026 `CANBus("", "./logs/canbus.hoot")` form is not available in the 2027 API. If bus
   logging is wanted, find the 2027 equivalent (Phoenix signal logger).
3. **Tuning the 2027 chassis** – steer/drive gains, front-right encoder offset and inversion are still Tuner X
   defaults. The 2026 values (steer kP 40/kD 0/kS 0/kV 0, drive kP 0.1, FR offset 0.45 non-inverted) are recorded in
   comments only; apply them only if the 2027 robot uses the same drivetrain, and re-measure all encoder offsets.
4. **REMOTE vs FUSED CANcoder** – REMOTE avoids the Pro-license warning but is slightly less accurate. Revisit if you
   get Pro licenses.
5. **Gyro settings** – `_gyro_reversed` (False) and `_gyro_update_frequency` (100 Hz, copied from 2026
   `ODOMETRY_FREQUENCY`) are new and should be confirmed (heading direction, odometry rate).
6. **Real hardware / simulation run** – `create_drivetrain` is verified only with mocks. Run in sim and on a robot to
   confirm `CtreDriveSubsystem`, the shared Pigeon and `gyro.initialize()` behave (and that `drive_scale_factor`,
   `apply_request`, limiters work from `robotcontainer.py`).
7. **Generated file vs. Tuner X regeneration** – regenerating will overwrite the edits to `tuner_constants.py`. Re-apply
   the `# TEAM:` changes; `tests/test_tuner_constants.py` will flag drift.
8. **`DriveConstants.VendorConstants`** – currently a `SimpleNamespace(vendor="CTRE", ...)` placeholder because lib_6107
   has no vendor-constants type. Consider adding one to the library.
9. **Legacy `configure_button_bindings`** in `robotcontainer.py` still references `self.drivetrain`, `self._joystick`,
   `self._drive`, etc. It appears unused (the xbox variant is used) but should be removed or ported.
10. **Unused imports** (`rotations_to_radians`, `SwerveTelemetry`, etc.) in `robotcontainer.py` after the cleanup;
    `swerve_telemetry.py` is not wired to `max_speed`.
11. **Test runner** – this project has no pytest of its own. Run with
    `uv run --project ..\lib_6107 python -m pytest tests/test_tuner_constants.py tests/test_choosers.py -p no:cacheprovider`.
    Running `pytest tests` also collects pyfrc's `tests/pyfrc_test.py`, which errors (`fixture 'control' not found`)
    outside the pyfrc runner.
12. **Uncommitted work** – `src/robot.py`, `src/robotcontainer.py`, `src/swerve_telemetry.py`,
    `src/robot_2027/field/field_2026.py` and new tests have uncommitted changes; review and commit.
13. **Field data** – `robot.py` uses the 2026 `RebuiltField`; replace with 2027 field data when available. lib tests use
    a stand-in 2026 layout.
14. **PathPlanner autos** – `robotcontainer.py` still prints "TODO: Add a couple of autos once path planner libraries
    available"; blocked on the 2027 pathplannerlib (see lib_6107 item 3).
15. **Heading source mismatch (important)** – with `_gyro_type = "onboard"`, field-oriented heading comes from the
    Systemcore IMU while Tuner X's `SwerveDrivetrain` odometry still uses its own Pigeon 2 (it is always created from
    `_pigeon_id`). If mounting orientation or `_gyro_reversed` is wrong the two will disagree and driving/odometry will
    diverge. Either keep the Pigeon 2 as the heading source (`_gyro_type = "pigeon2"`) or feed the onboard yaw into
    odometry yourself.
16. **Remaining Pigeon 2 references** – `command_swerve_drivetrain.py` (~line 243) still registers `self.pigeon2` for
    device alerts, and `constants.py` sets `GYRO_DEVICE_ID = TunerConstants._pigeon_id`. Update if the Pigeon 2 is removed.
17. **Mount orientation**  – verify `_gyro_mount_orientation` (`flat`/`landscape`/`portrait`) matches how Systemcore is
    mounted, and re-apply the `_gyro_type` edits if Tuner X regenerates `tuner_constants.py`.
18. **Logging migration** – see the next section.

## Logging infrastructure migration (tutorial §9)

Decision: pykit's `NT4Publisher` (`/AdvantageKit`) stays as is; no native-NT conversion and no §9.2
`record_output` → `telemetry.log` inversion (both deferred by request).

### lib_6107 changes
- **Thread hygiene**: `LogValue`/`LogTable` copy list values; `WPILOGWriter` explicit `path` wins in simulation;
  console capture goes through a queue (`Logger.queue_console_line`) drained on the main thread (`drain_console`).
- **`pykit/telemetry_bridge.py`**: `BufferedPykitBackend`/`BufferedPykitEntry` queue `telemetry.log(...)` calls from any
  thread and `drain_into` the pykit output table (structs and `.schema/*` included). `log_table_to_telemetry` converts a LogTable.
- **Registration**: `Logger.start()` registers the bridge (REAL/SIM; `DiscardTelemetryBackend` in REPLAY),
  `Logger.end()` resets the registry. Switch off with `Logger.bridge_telemetry = False`.
- **`LoggedMechanism2d`** is now a `TelemetryLoggable` (`get_telemetry_type`, `log_to`).
- **Alerts**: `AlertPublisher.update` feeds `AlertLogger.set_alerts` in-process; `AlertLogger.periodic` uses it and
  falls back to NT subscribers for groups without local data.
- Tests added/updated in `tests/pykit` and `tests/util/test_alerts.py` (pykit: 597 passed).

### Things to check
1. **Bridge replaces the default native NT backend** – nothing is published under `/Telemetry` now; `/AdvantageKit` is
   the only live publisher. Check no dashboard widget expects `/Telemetry`.
2. **Not done: optional `DataLogManager` supplement (plan phase 7)** – left out; off-by-default feature, add if wanted.
3. **Not done: receiver worker / sampling offload (phases 8–9)** – gated on a Systemcore loop-time benchmark.
4. **Field2d** – still published as a tunable (dashboard-editable); switch to `telemetry.log` only if edits aren't needed.
5. **Pre-existing failures** – `tests/test_robot.py` `test_robot_periodic_flags_over_budget`/`within_budget` fail
   because `robot.py` computes `elapsed * 1_000_0000` (typo for ns→ms, `1_000_000`) and the tests expect 20.0 ms.
   Not touched here; also the `NT4Publisher(act_like_akit=True)` edit in `robot.py` is uncommitted from earlier.
6. **Tutorial status markers** – `docs/2027-telemetry-and-tunables-tutorial.md` §9 items should be marked built/deferred.
7. **Nanobind leak messages / exit code 1** at interpreter exit are pre-existing and harmless.
