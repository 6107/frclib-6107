# 2027 Telemetry and Tunables APIs — A Tutorial for lib_6107 Developers

**Audience:** experienced programmers working on `lib_6107` (RobotPy 2027.0.0a8 / Systemcore).
**Scope:** the new `telemetry` and `tunables` Python packages, what they replace from 2026, how `lib_6107`
uses (and misuses) them today, and how they relate to our `pykit` logging/replay pipeline.

> **Status of claims.** Everything marked **[verified]** was executed against the installed alpha-8 wheels in
> `.venv` (with `MockTelemetryBackend` / `MockTunableBackend` or a Python backend subclass). Items marked
> **[from source]** come from the allwpilib design docs/sources (`telemetry/doc/*.md`, `tunables/doc/*.md`,
> `RobotBase.cpp`, `IterativeRobotBase.cpp` in `wpilibsuite/allwpilib`) and were not run. Items marked
> **[open]** are unverified. These are **alpha-8** APIs and may change.

---

## Table of contents

1. [Big picture](#1-big-picture)
2. [Threading and thread safety](#2-threading-and-thread-safety)
3. [What they replace (2026 → 2027)](#3-what-they-replace-2026--2027)
4. [The telemetry API](#4-the-telemetry-api)
5. [The tunables API](#5-the-tunables-api)
6. [Backends: the default wiring](#6-backends-the-default-wiring)
7. [How lib_6107 uses them today](#7-how-lib_6107-uses-them-today)
8. [Telemetry backends vs. pykit, and log replay](#8-telemetry-backends-vs-pykit-and-log-replay)
9. [Recommended architecture and migration path](#9-recommended-architecture-and-migration-path)
10. [Testing patterns](#10-testing-patterns)
11. [Caveats, gaps and open questions](#11-caveats-gaps-and-open-questions)

---

## 1. Big picture

WPILib 2027 splits the old `SmartDashboard`/`Shuffleboard`/`Sendable` family by **data direction**:

| Direction | 2027 API | Properties |
|---|---|---|
| Robot → outside world (output only) | `telemetry` | Fire-and-forget, thread-safe, no `update()` call, backend decides where data goes |
| Outside world ↔ robot (tuning/selection) | `tunables` | Bidirectional, callbacks on remote change, driven by `TunableRegistry.update()` once per loop, **not** thread-safe |

Both are thin front-ends over a pluggable **backend** (NetworkTables by default; DataLog, Mock, Discard, Multi, or
custom). The threading rules differ and matter for the 20 mS loop; they are in §2.

```mermaid
flowchart LR
    subgraph Robot code
        A["telemetry.log / log_unit / get_table<br/>(any thread)"]
        B["tunables.add_* / publish / Selectable<br/>(main thread only)"]
    end
    A --> TR[TelemetryRegistry<br/>longest-prefix routing]
    B --> UR[TunableRegistry<br/>longest-prefix routing]
    TR --> TB1[NetworkTablesTelemetryBackend<br/>/Telemetry]
    TR --> TB2[DataLogTelemetryBackend]
    TR --> TB3[Mock / Discard / Multi / custom]
    UR --> UB1[NetworkTablesTunableBackend<br/>/Tunables]
    UR --> UB2[MockTunableBackend]
    TB1 --> D[Dashboards: Elastic, AdvantageScope, Glass]
    UB1 <--> D
```

---

## 2. Threading and thread safety

Read this section before the API chapters: it sets the rules every later example assumes, and the 20 mS loop budget
makes it a design constraint, not a footnote.

### 2.1 The rules at a glance

| Component | Thread model | What you must do |
|---|---|---|
| `telemetry.log`, `log_unit`, `TelemetryTable.*` | **Any thread.** Each call is thread-safe; no `update()` needed **[from source]** | Copy mutable data first; do not mutate a list/`bytearray`/struct while `log()` is reading it |
| `TelemetryLoggable.log_to()` | Runs on the **calling** thread; it is a series of independent table writes, **not** an atomic snapshot **[from source]** | Log an immutable snapshot, or hold your own state lock while logging |
| Concurrent writes to one path | Safe, but the resulting order is unspecified; racing incompatible types → one wins, the other is skipped with a warning **[from source]** | Establish names, types, properties and `keep_duplicates` during init |
| Custom `TelemetryBackend` / `TelemetryEntry` | The registry does **not** serialize calls into a backend **[from source]**; **[verified]** a Python entry runs on whichever thread called `telemetry.log` | The backend must be internally thread-safe (fine-grained locks) |
| `Tunable`, `ComplexTunable`, `Selectable` | **Main robot thread only.** Not internally thread-safe, and the GIL does not make them so **[from source]** | Hand data to/from workers through a queue or an immutable snapshot |
| `TunableRegistry.update()` | Called once per loop by the robot loop; applies remote writes, runs getters/setters/`on_tune` callbacks under a recursive global **update mutex** **[from source]** | Keep callbacks short; see 2.4 |
| `TunableRegistry.with_update_mutex()` | Context manager in alpha-8 (the upstream docs show a `func` argument; the installed wheel does not accept one) **[verified]** | Short critical sections; every competing access, including the main loop's, must use it |
| `on_tune` callbacks | Run on **the thread that calls `update()`** **[verified]**: a worker that calls `update()` runs them on the worker | Never call `update()` from a worker |

The one-line summary: **telemetry is write-from-anywhere; tunables are main-thread-only.**

### 2.2 Which threads exist

| Thread | Created by | What runs on it | Source |
|---|---|---|---|
| **Main robot thread** | `LoggedRobot.start_competition` (HAL notifier wait loop) | `Logger.periodic_before_user()`, `_loop_func()` (`robot_periodic`, command scheduler, subsystems, **`TunableRegistry.update()`**), `Logger.periodic_after_user()` including **every receiver's `put_table()`** (`NT4Publisher`, `WPILOGWriter`) | `pykit/loggedrobot.py:225-300`, `pykit/logger.py:499-600` |
| **NetworkTables native threads** | ntcore | Network I/O, client/server sync, listener dispatch. Values handed to a topic from the main thread are sent by these threads, so dashboard round-trip does not block the loop | **[general]** (not in this repo) |
| **DataLog background writer thread** | `DataLogBackgroundWriter` (native C++) | Flushes to disk every 0.25 s and renames the file; outside the GIL and the loop. `append_*` calls still happen on the main thread (in-memory buffer writes) | `pykit/wpilog/wpilogwriter.py:152`, `docs/WPILOG-Background-Writer.md` |
| **Driver Station / HAL native threads** | HAL | Packet receive, notifier. Not touched by user code | **[general]** |
| **Arbitrary user threads** | Not created by lib_6107 | Anything that calls `print()` (captured by `_ConsoleRecorder`), plus any future vision, odometry or CAN callback threads | grep of `src/`: the only `threading` use is `_ConsoleRecorder`'s lock (`pykit/logger.py:81`); the rest is commented out (`util/asyncio_wrapper.py`) |
| **Python-side backend callbacks** | Whoever calls `telemetry.log` | A Python `TelemetryEntry.log_*` override; needs the GIL | **[verified]** |

`lib_6107` itself starts **no Python threads**. Everything it does in Python, including logging, serialization,
delta detection and every receiver, therefore runs inside the 20 mS main loop (see 7.7 for what that costs).

### 2.3 Thread boundaries at a glance

```mermaid
flowchart LR
    subgraph MAIN["Main robot thread (20 mS budget)"]
        direction TB
        LR1[LoggedRobot loop] --> PB[Logger.periodic_before_user]
        PB --> LF[_loop_func: robot_periodic, commands, subsystems]
        LF --> TU[TunableRegistry.update<br/>holds update mutex, runs on_tune]
        TU --> PA[Logger.periodic_after_user]
        PA --> CL[LogTable.clone]
        CL --> RX1[NT4Publisher.put_table]
        CL --> RX2[WPILOGWriter.put_table]
        LF --> TL[telemetry.log]
    end
    subgraph USER["Any other Python thread (user-created or print callers)"]
        UT["telemetry.log from worker"]
        PR["print → _ConsoleRecorder → Logger.record_output"]
    end
    subgraph NATIVE["Native threads (no GIL, outside the loop)"]
        NTIO[ntcore network I/O]
        DLW[DataLogBackgroundWriter flush + rename]
    end
    TL -->|thread-safe| REG[TelemetryRegistry → backend]
    UT -->|thread-safe| REG
    REG --> NTB[NetworkTablesTelemetryBackend] --> NTIO
    RX1 --> NTIO
    RX2 --> DLW
    PR -. "NOT thread-safe: writes LogTable on the caller's thread" .-> PA
    TU -. "main thread only" .- LF
    NTIO -- remote write --> TU
```

### 2.4 Pitfalls (with evidence)

1. **Update-mutex contention stalls the loop** **[verified]**. A worker held `with_update_mutex()` for 200 mS; the
   main thread's `TunableRegistry.update()` blocked for 200 mS (10 loop periods). The mutex is global and held
   during `update()` while backends, getters, setters and callbacks run. Keep both the worker's critical section
   and your `on_tune` callbacks to a few microseconds, with no I/O, no CAN config calls and no `join()`.
2. **Callback thread follows `update()`** **[verified]**. `on_tune` ran on the worker that called `update()`.
3. **Python backends run on the caller's thread** **[verified]**: a Python entry received calls from both
   `MainThread` and `worker-1` (4000 calls in total). The GIL protects single bytecodes, not compound operations such
   as `LogTable.put_value`'s check-then-set, so a Python backend must lock around its own state. (This is why the
   `PykitTelemetryBackend` in §8.3 needs a lock before production use.)
4. **Application locks plus the update mutex can deadlock** if `update()` (holding the mutex) calls a getter/callback
   that waits for your lock while another thread holds that lock and waits for the mutex. Always take the update
   mutex first, or use a queue/snapshot handoff that never nests the locks **[from source]**.
5. **`telemetry.log(obj)` is not a snapshot.** Fields of a `TelemetryLoggable` can be observed half-updated.
6. **pykit's `Logger.record_output` is not thread-safe** (code read, not reproduced as a failure): `LogTable.put`
   mutates a plain `dict`, while the main thread iterates it in `LogTable.clone`. See 7.7.
7. **Aliased list values** **[verified]**: `LogValue` stores the caller's list by reference. If code records a list,
   mutates it in place and records it again, the old and new `LogValue`s are the same object, so the receivers'
   delta detection sees "no change" and the update is never published or written. Copy lists on entry (`list(v)`);
   this is also a prerequisite for any snapshot handoff to a worker (9.5).

### 2.5 Patterns that work

**Worker → telemetry (preferred; no handoff needed)**

```python
class TargetTracker(threading.Thread):
    def run(self) -> None:
        while not self._stop.is_set():
            pose = self._solve()  # worker-private state
            telemetry.log("Vision/TargetPose", pose)  # copy mutable buffers first; see 2.1
            telemetry.log("Vision/Latency", self._latency_s)
```

**Worker → tunables (queue, no direct tunable access from the worker)**

```python
import queue


class Worker(threading.Thread):
    def __init__(self) -> None:
        super().__init__(daemon=True)
        self._gain = tunables.add_double("Vision/Gain", 1.0)
        self.requests: queue.SimpleQueue[float] = queue.SimpleQueue()  # worker → main

    # main thread, in periodic(): apply requests, then publish via the tunable
    def periodic(self) -> None:
        while not self.requests.empty():
            self._gain.set(self.requests.get_nowait())
```

**Tunable → worker (immutable snapshot published from `on_tune`, read lock-free)**

```python
@dataclass(frozen=True)
class DriveConfig:
    kp: float
    max_speed: float


class Subsystem:
    def __init__(self) -> None:
        self._cfg = DriveConfig(0.05, 4.0)  # replaced atomically; readers never mutate it
        self._kp = tunables.add_double("Drive/kP", self._cfg.kp, on_tune=self._on_kp)

    def _on_kp(self, value: float) -> None:  # runs on the main thread inside update()
        self._cfg = dataclasses.replace(self._cfg, kp=value)  # a worker just reads self._cfg
```

**Occasional direct access from a worker (rare)**

```python
with tunables.TunableRegistry.with_update_mutex():  # alpha-8: context manager
    gain = drive_gain.get()  # copy out; do not keep a mutable reference
```

**Measured cost of a Python telemetry backend** (dev x86-64 Ubuntu 24.04, Python 3.14, 20 000 `telemetry.log(float)`
calls; **not** measured on Systemcore): Python `TelemetryBackend` ≈ 2.7 µs/call, `MockTelemetryBackend` ≈ 0.95 µs,
`DiscardTelemetryBackend` ≈ 0.59 µs. A bridge adds about 2 µs per logged value to the thread making the call, so
500 values per loop is about 1 mS before any `LogTable` work.

---

## 3. What they replace (2026 → 2027)

| 2026 idiom | 2027 replacement | Notes |
|---|---|---|
| `SmartDashboard.putNumber/putBoolean/putString` | `telemetry.log("Path/Key", value)` | Type inferred from the Python value |
| `SmartDashboard.putNumberArray` etc. | `telemetry.log(name, seq, element_type=float)` | `element_type` is **required** for sequences |
| `SmartDashboard.putData(name, Sendable)` for **output-only** objects (`Field2d`, `Mechanism2d`) | `telemetry.log(name, obj)` | Object implements `TelemetryLoggable` |
| `SmartDashboard.putData(...)` / `getNumber` pairs for **tuning** | `tunables.add_double(...)`, `tunables.publish(...)` | `on_tune` callback instead of polling |
| `SendableChooser` | `tunables.Selectable[T]` | `add`, `add_default`, `get_selected`, `on_change` |
| `NTSendable` / `SendableBuilder` | `ComplexTunable.publish_tunables(table)` / `TelemetryLoggable.log_to(table)` | Python classes implement `log_to` and optionally `get_telemetry_type()` |
| `SmartDashboard.updateValues()` | (nothing) | Registry is updated by `IterativeRobotBase` every loop |
| Shuffleboard layouts | (removed) | Use dashboard-side layouts (Elastic) |
| `DataLogManager.logNetworkTables` as the sole log path | `DataLogTelemetryBackend` (or keep `DataLogManager`) | Telemetry can be logged without going through NT |
| `wpiutil.Alert` publishing `/SmartDashboard/<group>/*` | Alerts handled by an in-process manager | **No NT topics in alpha-8** — see §7.4 |

Migration rule of thumb: **`put*` only → `telemetry.log`; `put*` + `get*` on the same key → `tunables.add_*`.**

---

## 4. The telemetry API

### 4.1 Basics

```python
import telemetry
import wpilib
from wpimath.geometry import Pose2d, Rotation2d

# Scalars: type comes from the Python type (bool, int -> int64, float -> double, str)
telemetry.log("Drive/LeftPower", 0.5)
telemetry.log("Drive/Enabled", True)
telemetry.log("Drive/Mode", "teleop")

# Units: sets the "unit" property; performs NO conversion
telemetry.log_unit("Drive/Speed", 2.0, "m/s")

# Arrays: element_type is required
telemetry.log("Drive/ModuleSpeeds", [1.0, 1.1, 0.9, 1.0], element_type=float)

# WPILib structs are packed (type "struct:Pose2d") and their schema is registered with the backend
telemetry.log("Drive/Pose", Pose2d(1.0, 2.0, Rotation2d(0.5)))

# Output-only complex objects (Field2d, Mechanism2d, ...) implement TelemetryLoggable
telemetry.log("Field", self.field)
```

Dispatch rules **[from source: `PyTelemetryTable.cpp`, `python.md`]**:

| Python value | Logged as |
|---|---|
| `bool`, `int`, `float`, `str` | boolean / int64 / double / string |
| `bytes`-like | raw (type string `raw` unless given) |
| object with `log_to(table)` | child table; `get_telemetry_type()` sets the `.type` entry |
| `wpistruct` object | raw, type `struct:Name`, schema registered via `TelemetryRegistry.add_schema` |
| sequence + `element_type` | typed array; struct class → `struct:Name[]`; `object` → `str()` of each |
| anything else | `str(value)` |

**[verified]** Logging a `Pose2d` records a raw value with type string `struct:Pose2d`; logging a `Field2d`
records `/Field/.type = "Field2d"` and `/Field/Robot` as `struct:Pose2d[]`.

### 4.2 Tables, properties and duplicates

```python
drive = telemetry.get_table("Drive")  # TelemetryTable; get_path() == "/Drive/"
drive.log("Left", 0.5)  # same as telemetry.log("Drive/Left", 0.5)
drive.log_unit("Speed", 2.0, "m/s")
drive.set_property("Speed", "foo", '"bar"')  # (name, key, JSON-encoded value)
drive.keep_duplicates("Heartbeat")  # backend should not suppress repeated equal values
```

- **Thread safety:** all telemetry calls are thread-safe and need no `update()`. Copy mutable data before logging.
- **Duplicates:** the API documents that duplicate values are *normally ignored* and `keep_duplicates` opts out.
  Dedup is a *backend* behavior: **[verified]** `MockTelemetryBackend` records *every* call, including
  duplicates, so do not rely on it to test dedup; the NT backend's behavior was **[not run]**.
- **Typing a table:** `TelemetryTable.set_type/get_type/has_type` set the `.type` metadata used by dashboards
  to pick a widget.

### 4.3 Implementing `TelemetryLoggable`

```python
class Elevator:
    def get_telemetry_type(self) -> str:
        return "Elevator"  # dashboard widget hint (optional)

    def log_to(self, table: telemetry.TelemetryTable) -> None:
        table.log_unit("Height", self._height_m, "m")
        table.log("AtGoal", self._at_goal)
        table.log("Setpoint", self._setpoint)


# usage
telemetry.log("Subsystems/Elevator", self.elevator)  # call every loop, from any thread
```

### 4.4 Sequence: a `telemetry.log` call

```mermaid
sequenceDiagram
    box rgb(255,245,225) Calling thread (main robot thread OR any worker)
    participant U as User code
    participant T as telemetry.log
    participant R as TelemetryRegistry
    participant B as Backend (longest prefix)
    participant E as TelemetryEntry
    end
    box rgb(235,245,255) Native threads
    participant N as ntcore / DataLog writer
    end
    U->>T: log("Drive/Speed", 2.0)
    T->>R: get_backend("/Drive/Speed")
    R-->>T: backend (e.g. NetworkTablesTelemetryBackend)
    T->>B: get_entry("/Drive/Speed") (cached after first call)
    B-->>T: entry
    T->>E: log_double(2.0, timestamp)
    Note over E: Python-subclass entries run here, on the calling thread, and need their own locking
    E-->>N: queue/publish (NT topic / DataLog record)
    Note over N: network send and disk flush happen asynchronously on native threads
```

The whole chain up to `E` executes **synchronously on the calling thread**; no handoff happens inside
`telemetry.log`. See §2 for the concurrency rules.

If no backend matches, `DiscardTelemetryBackend` is used and a warning
`Telemetry '<path>': warning: no backend for path` is printed **[verified]**.

### 4.5 Prefix routing and fan-out

```python
from telemetry import TelemetryRegistry, MultiTelemetryBackend

# longest-prefix match wins  [verified with MockTelemetryBackend]
TelemetryRegistry.register_backend("", main_backend)
TelemetryRegistry.register_backend("/Debug", debug_backend)

# fan-out to several sinks  [verified]
TelemetryRegistry.register_backend("", MultiTelemetryBackend([nt_backend, datalog_backend]))
```

---

## 5. The tunables API

### 5.1 Basics

```python
import tunables

kp = tunables.add_double("Drive/kP", 0.05, on_tune=lambda v: self._pid.setP(v))
enabled = tunables.add_boolean("Drive/UseSlew", True)
laps = tunables.add_int("Auto/Laps", 2)

# in periodic code:
power = kp.get() * error
```

- `add_*` creates a `Tunable[T]` (`add_boolean/int/long/float/double`, or generic `add`), publishes it, and
  returns the handle. `get()` returns the current value; `set()` changes it locally.
- `on_tune` fires **only for remote writes**, from within `TunableRegistry.update()` (once per loop, after
  `robotPeriodic`), on the calling thread. **[verified]**
- Options: `robust=True` (echo the value back), `mutable=False` (reject remote writes — **[verified]** value
  stays at its initial value), `mutate()` for in-place edits of struct values, and
  `TunableRegistry.get_tune_revision(obj)` as a cheap "was this tuned?" token (**[verified]**: 0 → 1 after one
  remote write).

### 5.2 Getter/setter ("published") tunables

When the real state lives elsewhere (a motor controller config, a PID object), publish accessors instead of
owning a value:

```python
table = tunables.get_table("Drive")
table.publish_double("MaxSpeed", lambda: self._max_speed, self._set_max_speed)
# getter-backed tunables are polled automatically (ALWAYS_GET)
```

**[verified]** a setter that clamps (`min(x, 5.0)`) is respected and the clamped value is echoed back to the
backend.

### 5.3 `ComplexTunable` (replaces `Sendable` / `NTSendable`)

```python
class TunablePID(tunables.ComplexTunable):
    def __init__(self) -> None:
        self.p = tunables.Tunable(1.0)
        self.d = tunables.Tunable(0.0)

    def get_tunable_type(self) -> str:  # optional, dashboard hint
        return "PIDController"

    def publish_tunables(self, table) -> None:
        table.publish("p", self.p)
        table.publish("d", self.d)


pid = TunablePID()
tunables.publish("Arm/PID", pid)  # returns False (and warns) if the name already exists
```

**[verified]** a remote write to `/Arm/PID/p` updates `pid.p` on the next `TunableRegistry.update()`.

### 5.4 `Selectable[T]` (replaces `SendableChooser`)

```python
auto = tunables.Selectable[Command]()
auto.add_default("Do nothing", InstantCommand())
auto.add("Two piece", TwoPiece())
auto.on_change(lambda cmd: print("selected", cmd))
tunables.publish("Auto", auto)

selected = auto.get_selected()
```

**[verified]** default selection is returned until a remote write to `/Auto/selected` changes it, and
`on_change` fires from `update()`. Publishing the same name twice returns `False` and prints
`Tunable warning: Tunable already exists: /Auto`.
**[from source]** The NT backend also exposes a legacy `SendableChooser`-compatible view at
`/SmartDashboard/<name>` so older dashboards keep working.

### 5.5 Sequence: remote tune

```mermaid
sequenceDiagram
    box rgb(235,245,255) Native threads (ntcore)
    participant D as Dashboard (remote)
    participant NT as NT /Tunables/Drive/kP
    end
    box rgb(255,245,225) Main robot thread
    participant L as IterativeRobotBase loop
    participant R as TunableRegistry
    participant B as TunableBackend
    participant C as on_tune callback
    end
    D->>NT: write 0.1
    Note over NT: value stored by an ntcore thread
    Note over L: robotPeriodic() runs
    L->>R: TunableRegistry.update()
    Note over R: acquires global update mutex
    R->>B: poll changed tunables
    B-->>R: kP = 0.1
    R->>R: store value, bump tune revision
    R->>C: on_tune(0.1)
    Note over R: releases update mutex
    Note over L: next loop: kp.get() == 0.1
```

The thread boundary is the **NT value store**; everything from `update()` onward is the main thread, inside the
20 mS loop and inside the update mutex. A slow `on_tune` therefore delays the loop directly (see §2.4 and §9.5).

**[from source]** `IterativeRobotBase::LoopFunc` calls `TunableRegistry::Update()` right after
`RobotPeriodic()` (`IterativeRobotBase.cpp:158`); `OpModeRobot` does the same. `LoggedRobot` extends
`IterativeRobotBase` and calls `_loop_func()`, so this should also hold for us **[open: not exercised
empirically on hardware]**.

### 5.6 Threading

Tunables are **not** thread-safe and are meant to be used from the main robot thread only. Callbacks always run on
the thread that calls `update()`. For a secondary thread, use a queue or an immutable snapshot; if you must touch a
tunable directly, use the **context-manager** form `with TunableRegistry.with_update_mutex():` (**[verified]** the
`with_update_mutex(func)` form shown in the upstream docs raises `TypeError` in alpha-8). Full rules, patterns and
a measured 200 mS stall are in §2.

---

## 6. Backends: the default wiring

A **backend** is the sink behind a registry. A telemetry backend turns `get_entry(path)` into a
`TelemetryEntry` whose `log_*` methods store a value; a tunable backend does the equivalent bidirectionally.

**[from source: `RobotBase.cpp` ~223–228]** The `RobotBase` constructor registers:

| Registry | Prefix | Backend | Resulting location |
|---|---|---|---|
| Telemetry | `""` | `NetworkTablesTelemetryBackend(inst, "/Telemetry")` | `telemetry.log("Drive/x")` → NT `/Telemetry/Drive/x` |
| Tunables | `""` | `NetworkTablesTunableBackend(inst, "/Tunables")` | `tunables.publish("Field", f)` → NT `/Tunables/Field` |

`RobotBase` also starts the NT server (`networktables.json` in sim), installs the warning reporters and
publishes `/Robot/ProgramStartTime`.

Other backends exported by `wpilib`/`telemetry`/`tunables`:

| Backend | Registry | Purpose |
|---|---|---|
| `DataLogTelemetryBackend(log, prefix)` | telemetry | Write telemetry straight to a WPILOG `DataLog` |
| `MockTelemetryBackend`, `MockTunableBackend` | both | Unit tests (record / inject values) |
| `DiscardTelemetryBackend` | telemetry | No-op; default when nothing matches |
| `MultiTelemetryBackend([...])` | telemetry | Fan-out to several backends |
| (none) | tunables | **There is no DataLog tunable backend and no Multi tunable backend** |

`DataLogManager` (`start`, `stop`, `log`, `log_network_tables`, `log_console_output`, ...) remains available; by
default it logs NT changes (including `/Telemetry` and `/Tunables`) to `WPILIB_TBD_*.wpilog` in a USB `logs`
folder or `/home/systemcore/logs`.

### 6.1 Can a backend be written in Python?

| Registry | Python subclass of the backend base class | Evidence |
|---|---|---|
| Telemetry | **Yes** | **[verified]** a `TelemetryBackend` + `TelemetryEntry` subclass registered at `/py` received `get_entry("/py/x")` and `log_double(5.0)` for `telemetry.log("py/x", 5.0)` |
| Tunables | **No** | **[verified]** `class PyB(tunables.TunableBackend)` → `TypeError: No constructor defined!`; stub: "Backends must be implemented in native code" |

This asymmetry drives much of the architecture in §9.

**Threading consequence [verified].** A Python telemetry backend is called on *whatever thread called
`telemetry.log`* (4000 calls from `MainThread` and a worker were both seen by one entry), and the registry does not
serialize calls into it. Any Python `TelemetryBackend`/`TelemetryEntry` must therefore protect its own state, and
every call costs the caller about 2.7 µs on the dev machine (§2.5). The default NT backend and the DataLog backend are
native and designed for concurrent logging **[from source]**.

### 6.2 Which thread does each default backend use?

| Backend | `log_*` runs on | Wire/disk I/O runs on |
|---|---|---|
| `NetworkTablesTelemetryBackend` | Caller thread (native code, thread-safe) | ntcore threads |
| `DataLogTelemetryBackend` | Caller thread (native, thread-safe) | DataLog writer thread |
| `NetworkTablesTunableBackend` | Main thread, inside `TunableRegistry.update()` | ntcore threads (remote writes arrive asynchronously, applied at `update()`) |
| Python `TelemetryBackend` subclass | Caller thread, needs the GIL | Whatever you build |
| `MockTelemetryBackend` | Caller thread | n/a |

---

## 7. How lib_6107 uses them today

### 7.1 Summary

| Area | Where | Uses 2027 API? | Assessment |
|---|---|---|---|
| Chooser | `pykit/networktables/loggeddashboardchooser.py` (`tunables.Selectable`, `tunables.publish(key, ...)` at :239) | Tunables | **Good use.** |
| Numeric tuning | `util/numerical_chooser.py:108,132` (`tunables.add_int/add_double(..., on_tune=...)`) | Tunables | **Good use.** |
| Field | `robot.py:342` `tunables.publish("Field", self.field)` | Tunables | **Suboptimal** (see 7.2) |
| Approach-tag tunables | `commands/vision/approach_tag.py:210` | Tunables | OK; keeps handles in a list |
| `LoggedMechanism2d.publish()` | `pykit/LoggedMechanism2d.py` | Tunables | Should be `TelemetryLoggable` (7.5) |
| `LoggedNetworkNumber/String/Boolean/Value` | `pykit/networktables/loggednetwork*.py` | Tunables (`add_double/add_boolean/add`) | **Ported** (7.3) |
| `AlertLogger` | `pykit/alertlogger.py` | **No** — subscribes to `/Alerts/<group>/errors|warnings|info` | Fed by `AlertPublisher` in `util/alerts.py` (7.4) |
| Telemetry in general | everywhere | **No `import telemetry` anywhere in `src/` or `example/`** | Gap (7.6) |

### 7.2 `Field2d` published as a tunable

`Field2d` is both a `TelemetryLoggable` and a `ComplexTunable`. The design docs say to use
`telemetry.log("Field", field)` for **output-only** use, and `tunables.publish` **only if dashboard edits must
flow back** (e.g., dragging the robot pose in a dashboard). `lib_6107` publishes it as a tunable on both real and
simulated robots (an intentional choice made when SmartDashboard was removed, and it keeps parity with legacy
dashboards). If we never accept dashboard-originated pose edits, `telemetry.log("Field", self.field)` each loop is
the lighter, thread-safe choice. This is a *design decision to revisit*, not a bug.

### 7.3 `LoggedNetwork*` inputs (ported)

These classes are now backed by `tunables` (`add_double`, `add_boolean`, `add`), so they appear in Elastic as
editable values. They still record the value in pykit's log through `Logger.register_tunable_input`, so replay stays
deterministic. `LoggedDashboardChooser[T]` wraps a `tunables.Selectable` and logs under
`NetworkInputs/Tunables/<key>`; plain values log under `NetworkInputs/<key>`.

```python
self._tunable = tunables.add_double(key, default)  # edited from Elastic
value = self._tunable.get()  # refreshed once per loop by TunableRegistry.update()
# pykit logs `value` under NetworkInputs/<key> and replays it
```

`util/numerical_chooser.py` (`IntegerEditBox`/`FloatEditBox`) share a generic `_NumericEditBox[N]` base.

### 7.4 `Alert` / `AlertLogger`

`wpiutil.Alert` goes through an in-process alert manager and **publishes nothing to NetworkTables in alpha-8**.
`AlertLogger` therefore never sees data. Candidate redesign: poll
`wpilib.simulation.AlertSim.get_all()/get_active()` (usable in sim only) or maintain our own registry in
`util/alerts.py` that records `Alerts/<group>/errors|warnings|info` through `Logger.record_output` (or
`telemetry.log`). Tracked as an open item in `docs/phase-3-modifications.md`.

### 7.5 `LoggedMechanism2d`

WPILib's `Mechanism2d`/`MechanismObject2d` are native `TelemetryLoggable`s. Our `LoggedMechanism2d` family is an
NTSendable-era reimplementation used for pykit logging. The cleanest 2027 shape is a `log_to(table)` method on
each class so a single `telemetry.log("Mech", mech)` (or `Logger.record_output("Mech", mech)` via the bridge in
§9) produces both dashboard and log output.

### 7.6 Where telemetry could be used but isn't

- WPILib-native `TelemetryLoggable` objects: `Field2d`, `Mechanism2d`, driver-station controllers, PWM motors,
  `DifferentialDrive`, etc. They can be logged with one call, but today nothing routes them into pykit's log.
- `log_unit` for physical quantities (currently `Logger.record_output(key, value, unit=...)` handles this only for
  pykit-originated data).
- Dashboard-only debug values that do not need replay.

### 7.7 Thread usage today, and what could move off the main thread

**Where things run now [from source].** Every pykit step runs on the single main robot thread, in this order inside
one loop iteration: `periodic_before_user` (including `LoggedNetwork*` polling) → user code → `TunableRegistry.update()`
→ `periodic_after_user` (driver-station, system stats, PDP, auto-log outputs, alert polling, timing metrics,
`LogTable.clone`, then **`put_table` on every receiver, serially**). Only native work (ntcore sends, the DataLog
writer's disk flush) is off-thread. lib_6107 starts no Python threads.

**Measured cost on the dev machine (400-entry table, 25 % of entries changing per cycle; not Systemcore):**

| Step | Time |
|---|---|
| `LogTable.clone` | 0.05 mS |
| `WPILOGWriter.put_table` (delta detect + `append_*`) | ≈ 1.0 mS |
| `NT4Publisher.put_table` (delta detect + `set_*`) | ≈ 0.66 mS |
| **Receivers total** | **≈ 1.7 mS (about 8 % of the 20 mS budget)** |
| `clone` + `SimpleQueue.put` (all that must stay on the main thread if receivers move) | 0.06 mS |

Real tables are larger and the Systemcore CPU is slower, so expect this to grow; it is the largest single piece of
pure-Python work that does not need to be on the main thread in a live match.

**Existing thread hazards (found by code reading; not fixed by this document):**

1. **Console capture is cross-thread** (`_ConsoleRecorder`, `pykit/logger.py` ~60–135). It wraps `stdout`/`stderr`
   with a lock for its own state, then calls `Logger.record_output("Console", line)` on whichever thread printed.
   `LogTable.put` is an unlocked dict write, while the main thread concurrently iterates it in `LogTable.clone`. A
   print from a worker at the wrong moment can raise `RuntimeError: dictionary changed size during iteration`, which
   `LoggedRobot` swallows via `contextlib.suppress(Exception)` (so a cycle's log would silently be dropped).
   **[open: reasoned from code, not reproduced]**. Only the last line per cycle is kept for the `Console` key.
2. **`LogValue` aliases caller lists** **[verified]** (§2.4): in-place mutation followed by re-recording defeats
   delta detection and rewrites history in already-cloned tables, because `LogTable.clone` is a shallow dict copy.
3. **Receivers hold per-receiver `last_table` state** touched only by the main thread today; any offload must keep
   that true (one worker only).
4. **`LoggedNetwork*` inputs poll raw ntcore entries on the main thread**, which is correct, and must stay there:
   it is the live/replay input boundary.

**What can move to a worker in non-replay modes** (details and prerequisites in §9.5):

| Candidate | Saves on the main thread | Must stay on main |
|---|---|---|
| Receiver fan-out (`NT4Publisher`, `WPILOGWriter` `put_table`) | ≈ 1.7 mS+ per loop | `LogTable.clone` and the enqueue |
| Console line capture + pass-through write | Variable; removes the cross-thread race | Draining queued lines into the table once per cycle |
| Low-rate sampling (system stats, PDP/CAN reads, battery) | CAN/HAL call latency | Copying the latest snapshot into the table each cycle |
| Heavy `on_tune` work (CAN `configurator.apply`) | Blocking CAN round-trips inside `update()` | Receiving the value in `on_tune` and enqueueing it |
| Python bridge backend (§8.3) | Per-call merge cost | Merging buffered values into the cycle's `LogTable` |

Not movable: `process_inputs` (input/replay boundary), `AutoLogOutputManager.publish_all` (reads robot state),
`TunableRegistry.update()`, and any WPILib or vendor object that is not documented thread-safe.

---

## 8. Telemetry backends vs. pykit, and log replay

### 8.1 How pykit works today

```mermaid
sequenceDiagram
    box rgb(255,245,225) Main robot thread (20 mS budget)
    participant R as LoggedRobot loop
    participant L as Logger (pykit)
    participant U as User code / subsystems
    participant NT as NT4Publisher (/AdvantageKit)
    participant W as WPILOGWriter
    end
    box rgb(235,245,255) Native threads
    participant NTIO as ntcore I/O
    participant DLW as DataLogBackgroundWriter
    end
    R->>L: periodic_before_user()
    Note over L: REAL/SIM: new cycle, timestamp<br/>REPLAY: replaySource.update_table(), load DS, raise SystemExit at EOF
    R->>U: _loop_func()
    U->>L: process_inputs(prefix, inputs)  (to_log or from_log)
    U->>L: record_output(key, value, unit)
    R->>L: periodic_after_user()
    L->>L: save DS / SystemStats / PDP, AutoLogOutputs, AlertLogger, timing
    L->>NT: put_table(cloned LogTable)  (synchronous, ≈0.7 mS)
    NT-->>NTIO: set_* (async send)
    L->>W: put_table(cloned LogTable)  (synchronous, ≈1.0 mS)
    W-->>DLW: append_* → buffer, flushed by writer thread
```

Everything above the native-thread box is **serial on one thread**; `print()` from any other thread also enters
`Logger.record_output` (7.7).

Key facts (`src/lib_6107/pykit/`):

- `Logger` (`logger.py`) is a class-level singleton. `record_output` (`:259`) writes into `RealOutputs`
  (`ReplayOutputs` in replay); `process_inputs` (`:302`) calls `to_log` live or `from_log` in replay; receivers
  are added with `add_data_receiver` (`:324`).
- `LoggedRobot.start_competition` drives a HAL-notifier loop: `periodic_before_user` → `_loop_func` →
  `periodic_after_user`. In replay it disables timing and runs as fast as possible; `Logger` installs a WPILib time
  source from the log timestamp (`logger.py:412`).
- `robot.py:198–231` wires receivers: REAL → `NT4Publisher(True)` + `WPILOGWriter` (USB `/U/logs`, fallback
  `/home/lvuser/pyLogs`); SIM → `WPILOGWriter` + `NT4Publisher`; REPLAY → `WPILOGReader(LOG_PATH)` +
  `WPILOGWriter("<log>_sim.wpilog")`.
- `NT4Publisher` writes raw ntcore generic publishers under `/AdvantageKit` (or `/PyKit`), with delta detection and
  `unit` properties. AdvantageScope reads this live.
- `WPILOGWriter` writes a WPILOG with extra header `"PyKit"`, a `/Timestamp` entry per cycle, and
  `structschema` records. `WPILOGReader` **rejects logs without that header**
  (`wpilogreader.py:79`) and groups records by the `/Timestamp` entry.

### 8.2 What "replay" actually requires

Replay is not just "read old output". It requires:

1. **Inputs captured** at the point the program consumed them (sensors, DS state, dashboard inputs), keyed so they
   can be fed back (`process_inputs` / `LoggedNetwork*` / `LoggedDriverStation`).
2. **A cycle-aligned timeline** (`/Timestamp`) so the program's time source can be driven by the log.
3. **Outputs re-recorded** under `ReplayOutputs` so real and replayed outputs can be compared side by side in
   AdvantageScope.

The 2027 telemetry API provides none of (1)–(3): it is output-only, has no concept of cycles, and offers no read
path. Therefore the telemetry API **cannot replace** pykit's replay machinery; it can only be a *source of outputs*
for it.

### 8.3 Can pykit sit behind the telemetry API?

**Yes, as a telemetry backend.** Because `TelemetryBackend`/`TelemetryEntry` can be subclassed in Python
(§6.1), a bridge can route every `telemetry.log` call into a pykit `LogTable`. A proof-of-concept was run against
the alpha-8 wheels:

```python
from telemetry import TelemetryBackend, TelemetryEntry
from lib_6107.pykit.logtable import LogTable
from lib_6107.pykit.logvalue import LogValue

T = LogValue.LoggableType


class PykitEntry(TelemetryEntry):
    def __init__(self, table: LogTable, key: str) -> None:
        super().__init__()
        self._table, self._key, self._unit = table, key, None

    def set_property(self, key, value):  # log_unit() arrives as a JSON-encoded property
        if key == "unit":
            import json

            self._unit = json.loads(value)

    def _put(self, kind, value, type_str=""):
        self._table.put_value(self._key, LogValue.with_type(kind, value, type_str, self._unit))

    def log_boolean(self, v, ts=0):
        self._put(T.Boolean, v)

    def log_int64(self, v, ts=0):
        self._put(T.Integer, v)

    def log_double(self, v, ts=0):
        self._put(T.Double, v)

    def log_string(self, v, type_string="string", ts=0):
        self._put(T.String, v)

    def log_raw(self, v, type_string="raw", ts=0):
        self._put(T.Raw, bytes(v), type_string)

    def log_double_array(self, v, ts=0):
        self._put(T.DoubleArray, list(v))

    # ... boolean/int64/string arrays and float likewise


class PykitTelemetryBackend(TelemetryBackend):
    def __init__(self, table: LogTable) -> None:
        super().__init__()
        self._table = table

    def get_entry(self, path: str) -> TelemetryEntry:
        return PykitEntry(self._table, path.lstrip("/"))

    def add_schema(self, name, type, schema):  # str or bytes overload
        data = schema.encode() if isinstance(schema, str) else bytes(schema)
        self._table.put_value(f".schema/{name}", LogValue.with_type(T.Raw, data, type))

    def has_schema(self, name):
        return f".schema/{name}" in self._table.get_all()
```

**[verified]** After registering it with `TelemetryRegistry.register_backend("", PykitTelemetryBackend(table))`,
logging `float`, `bool`, `int`, `str`, `log_unit(...)`, a float array, a `Pose2d` and a `Field2d` produced:

```
/.schema/struct:Pose2d   Raw  structschema   (+ Translation2d, Rotation2d)
/Drive/left              Double 3.2
/Drive/speed             Double unit="m/s"
/Field/.type             String "Field2d"
/Field/Robot             Raw    struct:Pose2d[]
/arr  DoubleArray, /flag Boolean, /n Integer, /name String, /pose Raw struct:Pose2d
```

which matches the shape pykit's own `LogTable.put()` produces for the same Pose2d (raw + `structschema`
entries), so `WPILOGWriter` and AdvantageScope would treat it identically.

Caveats on the prototype (status: **proof of concept, partially validated**):

- It writes to a caller-supplied table. In production it must write into the *current cycle's* `RealOutputs`
  sub-table, which changes every cycle (`Logger` clones/rotates entries). Telemetry is documented as callable from
  any thread and **[verified]** a Python backend is invoked on the caller's thread, but `LogTable` is not
  thread-safe, so the prototype as shown is only safe if every `telemetry.log` call is made from the main thread.
  The thread-safe version is the buffer-and-merge design below.
- Only a subset of `log_*` overrides is shown; the base class has int8/16/32, float and all array variants.
- Each call crosses the C++→Python trampoline and takes the GIL. **[verified, dev machine]** A trivial Python
  entry costs ≈ 2.7 µs per call (vs 0.6–1.0 µs for native discard/mock backends), so ~2 µs of overhead per logged
  value lands on the *calling* thread. With a buffering entry that holds a lock, expect slightly more; Systemcore
  is **[open]**.
- It was run with the local wheel build of `robotpy-native-wpihal` on Ubuntu 24.04 (see
  `docs/phase-2-modifications.md`); behavior on Windows 11 is expected to be the same but was not run there.

**Thread-safe buffer-and-merge design [design, not yet built].** Keep the per-call work to an append and do the
`LogTable` write on the main thread once per cycle:

```python
class BufferedPykitEntry(TelemetryEntry):
    def __init__(self, backend: "BufferedPykitBackend", key: str) -> None:
        super().__init__()
        self._backend, self._key, self._unit = backend, key, None

    def _put(self, kind, value, type_str=""):
        # list(...)/bytes(...) copies here so the caller can keep mutating its own buffer
        self._backend.pending.put((self._key, kind, value, type_str, self._unit))  # SimpleQueue: thread-safe

    def log_double(self, v, ts=0):
        self._put(T.Double, v)

    def log_double_array(self, v, ts=0):
        self._put(T.DoubleArray, list(v))

    # ... remaining overrides identical to the prototype


class BufferedPykitBackend(TelemetryBackend):
    def __init__(self) -> None:
        super().__init__()
        self.pending: queue.SimpleQueue = queue.SimpleQueue()
        self._schemas: dict[str, tuple] = {}  # guarded by _lock; add_schema may race
        self._lock = threading.Lock()

    def get_entry(self, path):
        return BufferedPykitEntry(self, path.lstrip("/"))

    def drain_into(self, outputs: LogTable) -> None:  # called by Logger.periodic_after_user (main thread)
        while True:
            try:
                key, kind, value, type_str, unit = self.pending.get_nowait()
            except queue.Empty:
                return
            outputs.put_value(key, LogValue.with_type(kind, value, type_str, unit))
```

Why a queue rather than a lock around `LogTable`: a lock would make a vision-thread `telemetry.log` block while the
main thread clones or iterates the table; a `SimpleQueue` never blocks either side. Last-writer-wins per key then
falls out of draining in order. The queue must be bounded or drained every cycle, or a stalled main loop will grow
memory.

While doing this experiment we found and fixed a real bug: `LogTable.put()` for structs used the removed
camelCase `wpistruct.getTypeName/getSchema/forEachNested/packArray` names, which silently failed (the `put`
swallows exceptions), so struct logging produced nothing. They are now `get_type_name`, `get_schema`,
`for_each_nested`, `pack_array`, plus `unpack_array` in `autolog.py`, with regression tests in
`tests/pykit/test_logtable.py`.

### 8.4 Why DataLog telemetry/`DataLogManager` logs are not a replay solution

| Property | `DataLogTelemetryBackend` / `DataLogManager` log | pykit `WPILOGWriter` log |
|---|---|---|
| Header `"PyKit"` | no | yes (required by `WPILOGReader`) |
| `/Timestamp` per-cycle record | no | yes |
| Inputs vs. outputs split | no (everything is "just data") | yes (`RealOutputs`, inputs under their prefixes) |
| Runs on native threads / lower CPU | yes | Python writer thread (`DataLogBackgroundWriter`) |
| Readable in AdvantageScope | yes | yes |

They are excellent as a *supplementary* log (console output, NT changes, native telemetry) but a replay run fed
by one will fail the header check.

### 8.5 Current state of playback

- Works: AdvantageScope live viewing via `/AdvantageKit` NT4 topics; `.wpilog` playback in AdvantageScope;
  headless replay by setting `LOG_PATH` and running in sim (`WPILOGReader` → `Logger.set_replay_source`).
- Gap: telemetry emitted by WPILib-native objects (or any future `telemetry.log`) is **not** in the PyKit log, so
  replay and AdvantageScope's pykit view do not contain it.
- Gap: in REPLAY mode, any live `telemetry.log` would reach the default NT backend and be re-published as if it
  were new data (double publication) unless discarded.

---

## 9. Recommended architecture and migration path

### 9.1 Target design

```mermaid
flowchart TB
    subgraph MAIN["Main robot thread (20 mS budget)"]
        S[Subsystems / commands]
        L[pykit Logger + LogTable<br/>inputs, replay, time source]
        DR[BufferedPykitBackend.drain_into]
        CL[LogTable.clone + enqueue]
        TU[TunableRegistry.update → on_tune]
    end
    subgraph ANY["Any thread: vision, odometry, print callers"]
        N[telemetry.log from WPILib objects / workers]
        CON[print → console queue]
    end
    subgraph WORKER["pykit receiver worker (non-replay only)"]
        Q[bounded queue] --> W[WPILOGWriter.put_table]
        Q --> P[NT4Publisher.put_table]
    end
    subgraph NATIVE["Native threads"]
        NTIO[ntcore I/O]
        DLW[DataLogBackgroundWriter]
    end
    S -- "process_inputs / record_output" --> L
    N -- "telemetry.log (thread-safe)" --> M[MultiTelemetryBackend]
    M --> NTB[NetworkTablesTelemetryBackend /Telemetry] --> NTIO
    M --> PB[BufferedPykitBackend: SimpleQueue]
    PB -- "merged once per cycle" --> DR --> L
    CON -- "drained once per cycle" --> L
    L --> CL --> Q
    W --> DLW
    P --> NTIO
    RS[WPILOGReader] -- "replay: receivers stay synchronous" --> L
    DASH[Dashboard tuning] <--> TU
    TU -- "value consumed at runtime" --> S
    TU -. "LoggedNetwork* logs value as a pykit input" .-> L
```

Dashed/boxed regions are thread boundaries. Everything crossing a boundary goes through a thread-safe API
(`telemetry.log`) or a queue; nothing shares a mutable `LogTable` between threads.

Principles:

1. **Keep pykit `Logger`/`LogTable` as the facade for inputs, replay, cycle timestamps and time control.** Nothing
   in the 2027 API replaces this.
2. **Add the `PykitTelemetryBackend`** (and register it through `MultiTelemetryBackend` together with the native NT
   backend) so native-`TelemetryLoggable` objects and any direct `telemetry.log` calls land in `RealOutputs` and
   therefore in the PyKit WPILOG and AdvantageScope.
3. **Keep `WPILOGWriter` and the `"PyKit"` header.** Use `DataLogManager` as a supplementary log only.
4. **Move dashboard inputs to `tunables`** (`LoggedNetwork*`, choosers, `NumericalChooser`), but still record the
   consumed value through `process_inputs`-style logging so replay stays deterministic.
5. **In REPLAY mode, register a `DiscardTelemetryBackend`** (or route to the `ReplayOutputs` sub-table) to avoid
   double publication.
6. **Because tunables backends must be native**, tunables are never recorded by a Python backend. Their effective
   values must be logged explicitly (principle 4); do not expect `/Tunables/*` to appear in the PyKit log
   automatically.
7. **Respect thread ownership (§2).** `LogTable`, `Logger` internals and all tunables stay main-thread-only;
   anything arriving from another thread (telemetry calls, console lines) is buffered in a queue and merged on the
   main thread once per cycle; in live (non-replay) modes the receivers' `put_table` work may move to a single
   worker (§9.5).

### 9.2 Optional inversion: `record_output` → `telemetry.log`

A later step could make `Logger.record_output` forward to `telemetry.log`, with the pykit bridge as one sink. It
would give native-speed NT/DataLog sinks and a single user-facing API, but adds trampoline/GIL overhead for the
Python sink and complicates replay (outputs would have to be suppressed or redirected). **Recommendation:** do not
do this until the bridge's per-call cost is measured and the 20 mS budget is confirmed.

### 9.3 Namespaces

Two NT trees would coexist: `/AdvantageKit` (pykit, consumed by AdvantageScope) and `/Telemetry` (native). Options:
(a) accept both (simple, a little duplicate data for anything logged through both paths); (b) register the native NT
backend with a different prefix or drop it and let pykit's `NT4Publisher` publish everything; (c) later replace
`NT4Publisher` entirely with native NT. Option (a) is the lowest-risk first step.

### 9.4 Step-by-step migration

| # | Step | Risk | Notes |
|---|---|---|---|
| 1 | Update `LoggedNetwork*` docstrings; swap transport to `tunables.add_*` while keeping pykit input logging | Low | Behavior-preserving; tests can use `MockTunableBackend` |
| 2 | Redesign `AlertLogger` (poll `AlertSim` in sim / own registry on real) | Medium | Currently non-functional |
| 3 | Decide `Field2d`: `telemetry.log` vs `tunables.publish` | Low | See 7.2 |
| 4 | Productionize `PykitTelemetryBackend` as the buffer-and-merge `BufferedPykitBackend` (§8.3): queue, per-cycle drain, remaining overrides, tests with `MockTelemetryBackend` as oracle | Medium | Measure `Logger/*MS` and `LogTracer/RobotPeriodic/TotalMS` |
| 5 | Register `Multi(nt, pykit)` in `Robot.__init__` (REAL/SIM) and `Discard` in REPLAY | Medium | Verify AdvantageScope shows native telemetry |
| 6 | Make `LoggedMechanism2d*` implement `log_to` | Low | |
| 7 | Add `DataLogManager` (or `DataLogTelemetryBackend`) as a supplementary log, if wanted | Low | Do not use for replay |
| 8 | Evaluate the `record_output` → `telemetry.log` inversion (§9.2) | High | Only after benchmarks |
| 9 | Thread hygiene: copy lists in `LogValue`/`record_output`; make console capture queue-and-drain (§9.5 A, B) | Low | Fixes the two latent hazards in 7.7; prerequisite for 10 |
| 10 | Receiver worker thread for `NT4Publisher`/`WPILOGWriter` in non-replay modes (§9.5 C) | Medium | Gate on measured `periodic_after_user` time on Systemcore |
| 11 | Low-rate sampling worker and `on_tune` offload for CAN configuration (§9.5 D, E) | Medium | Only where a call is shown to block |

### 9.5 Worker-thread offload proposals (live modes only)

Goal: reduce the pure-Python and blocking work inside the 20 mS main loop **without** changing what ends up in the
log. All of these are **[design proposals; not implemented or benchmarked on Systemcore]**. All must be disabled
when `ROBOT_MODE == REPLAY`: replay depends on strictly ordered, synchronous receivers so the output log matches
the input log cycle for cycle, and the `SystemExit` at end-of-log must flush everything.

**Prerequisites (do first, they are bug fixes on their own)**

- Copy list values when recording (`LogValue.__init__` or `record_output`), so queued snapshots are immutable
  (§2.4 item 7). `LogTable.put_value` also mutates the incoming `LogValue` for empty arrays; copy there too.
- Use a bounded `queue.SimpleQueue`-style handoff with an explicit overflow policy, an exception logger inside the
  worker (an exception on a worker is otherwise silent), and a `Logger.end()` that drains and joins.

**A. Console capture (fixes the race in 7.7).** `_ConsoleRecorder` appends `(timestamp, line)` to a `SimpleQueue`
from any thread and writes through to the original stream. `periodic_after_user` drains the queue into
`outputTable["Console"]` on the main thread. No `LogTable` is touched off-thread.

**B. Copy-on-record values** (the prerequisite above) are the main-thread cost of making later steps safe; the
copy is O(list length) and is small next to the 1.7 mS of receiver work.

**C. Receiver fan-out worker.**

```mermaid
sequenceDiagram
    box rgb(255,245,225) Main robot thread
    participant M as periodic_after_user
    participant Q as bounded queue
    end
    box rgb(235,255,235) Receiver worker thread
    participant K as worker loop
    participant NT as NT4Publisher.put_table
    participant W as WPILOGWriter.put_table
    end
    box rgb(235,245,255) Native threads
    participant IO as ntcore / DataLogBackgroundWriter
    end
    M->>M: LogTable.clone (≈0.05 mS)
    M->>Q: put(snapshot)  (≈0.01 mS)
    Note over M: loop continues, ≈1.7 mS of receiver work leaves the main thread
    Q->>K: get(snapshot)
    K->>NT: put_table
    NT-->>IO: set_*
    K->>W: put_table
    W-->>IO: append_*
```

- `last_table` delta state is then owned by the worker alone (single worker keeps ordering).
- Overflow policy: NT can **drop-oldest** (stale data has no value on a live dashboard); WPILOG should be lossless
  or at least flag the drop in the log (`Logger/Dropped`), because a gap corrupts replay.
- **GIL caveat [open]:** on standard (GIL) CPython the worker's Python bytecode still competes with the main thread
  for the GIL, so the guaranteed benefit is moving the work out of the *critical path* and smoothing jitter, not
  free parallelism. Real parallelism only comes from native calls that release the GIL (ntcore network I/O and the
  DataLog flush already do). Benchmark `LogTracer/RobotPeriodic/TotalMS` before and after on Systemcore.
- Do not add a worker for a receiver that only takes microseconds; the queue wake-up costs about as much.

**D. Low-rate sampling worker.** Reads that are slow or blocking (PDP/CAN currents, `LoggedSystemStats` fields
that call into HAL/CAN, battery and brownout stats) can be sampled at ~5 Hz by one worker into an immutable
snapshot (`dataclass(frozen=True)`, replaced atomically); the main thread copies the latest snapshot into the table
every cycle. Not valid in replay (values come from the log). `LoggedSystemStats` already throttles static values
(once) and some every 200 cycles; this extends that idea to the live reads.

**E. Heavy `on_tune` work.** `on_tune` runs inside `TunableRegistry.update()` on the main thread and under the
update mutex (§2.4 item 1). `NumericalChooser._on_tune` is cheap and fine as-is. Anything that blocks on CAN (CTRE
`configurator.apply`, REV `configure`) must not run there:

```python
def _on_kp(self, v: float) -> None:  # main thread, inside update(): enqueue only
    self._config_requests.put(("kP", v))


def _config_worker(self) -> None:  # worker: slow CAN apply, outside the mutex and the loop
    while True:
        name, v = self._config_requests.get()
        self._motor.configurator.apply(self._cfg_with(name, v))  # results back via a queue / snapshot
```

Check vendor thread-safety first (confirm in the Phoenix 6 and REVLib docs that the call may be made from a
non-main thread **[open]**).

**F. Python bridge backend.** Use the buffer-and-merge design (§8.3) so telemetry calls from vision/odometry threads
cost ≈ one queue put on the calling thread; merging is done on the main thread in `drain_into` (≈ a dict write
per value).

**What must stay on the main thread:** `process_inputs` (input/replay boundary), `AutoLogOutputManager.publish_all`
(reads robot state), `TunableRegistry.update()`, anything reading WPILib/vendor objects not documented as
thread-safe, `LogTable.clone`, and all replay-mode receivers.

**How to validate each step:** add `LogTracer` spans around `periodic_after_user`; compare
`LogTracer/RobotPeriodic/TotalMS` (p50 and p99/max) before and after on the actual Systemcore; run a replay and diff
the produced `*_sim.wpilog` against the baseline to prove no data changed.

---

## 10. Testing patterns

### 10.1 Telemetry

```python
import telemetry
from telemetry import TelemetryRegistry, MockTelemetryBackend


def test_logs_speed():
    backend = MockTelemetryBackend()
    TelemetryRegistry.reset()
    TelemetryRegistry.register_backend("", backend)

    telemetry.log_unit("Drive/Speed", 2.0, "m/s")

    actions = backend.get_actions()  # every call is recorded, including duplicates
    assert actions
```

### 10.2 Tunables **[verified]**

```python
import tunables
from tunables import MockTunableBackend, TunableRegistry


def test_tuning_round_trip():
    backend = MockTunableBackend()
    TunableRegistry.reset()
    TunableRegistry.register_backend("", backend)

    fired = []
    kp = tunables.add_double("Drive/kP", 0.05, on_tune=fired.append)
    assert kp.get() == 0.05

    backend.set_double("/Drive/kP", 0.1)  # simulate a dashboard write
    TunableRegistry.update()  # what the robot loop does each cycle

    assert kp.get() == 0.1
    assert fired == [0.1]
```

Always call `TunableRegistry.reset()` / `TelemetryRegistry.reset()` in a fixture so tests do not leak backends.

### 10.3 Thread-safety tests

```python
import threading
from telemetry import MockTelemetryBackend, TelemetryRegistry
import telemetry


def test_telemetry_from_many_threads():
    backend = MockTelemetryBackend()
    TelemetryRegistry.reset()
    TelemetryRegistry.register_backend("", backend)

    def work(i: int) -> None:
        for n in range(500):
            telemetry.log(f"T{i}/x", float(n))

    threads = [threading.Thread(target=work, args=(i,)) for i in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]

    assert len(backend.get_actions()) >= 4 * 500  # none lost, no exception on any thread
```

For custom code, assert the invariants from §2 directly: a Python backend records the set of `threading.current_thread().name`
values it saw (**[verified]** this showed both `MainThread` and the worker), a queue-based handoff delivers every
item exactly once and in order, and a worker that holds `TunableRegistry.with_update_mutex()` delays the next
`TunableRegistry.update()` by about its hold time. Keep the hold time small in tests (tens of mS) so they stay fast.

---

## 11. Caveats, gaps and open questions

- **Alpha-8**: names and behavior may change before the 2027 season; re-verify on each alpha/beta.
- **Linux wheel**: `robotpy-native-wpihal` alpha-8 requires glibc 2.41; on Ubuntu 24.04 (glibc 2.39) we use a
  locally built wheel (`docs/phase-2-modifications.md`). Real target is Windows 11.
- **Python tunable backends are impossible** (no constructor); only telemetry backends can be written in Python.
- **Open / unverified:**
  - whether the NT telemetry backend actually suppresses duplicate values (documented as the default; the mock
    does not);
  - that the Python `LoggedRobot` loop actually triggers `TunableRegistry.update()` on hardware (true by source);
  - per-call overhead of a Python telemetry backend on Systemcore (≈ 2.7 µs/call measured on a dev PC only);
  - **threads:** whether worker offload of the pykit receivers gives a real gain under the GIL (the numbers in
    §7.7 are dev-machine only); whether the `_ConsoleRecorder` cross-thread `LogTable` race occurs in practice
    (reasoned from code, not reproduced); whether a free-threaded Python build is available for Systemcore;
    vendor-library thread-safety for CAN configuration calls from a worker;
  - the bridge prototype is a proof of concept and is **not** part of the shipped library yet; the
    buffer-and-merge variant (§8.3) is a design only;
  - whether to keep `/AdvantageKit` and `/Telemetry` as parallel trees (§9.3).
- **Documentation mismatch [verified]:** upstream docs show `TunableRegistry.with_update_mutex(func)`; alpha-8 takes
  no argument and returns a context manager.
- **Pre-existing bugs found while researching threads (reported, not fixed):** `LogValue` aliases caller lists
  (defeats delta detection, §2.4 item 7); `_ConsoleRecorder` writes the log table from arbitrary threads (7.7);
  `WPILOGWriter(filename, path)` ignores `path` in simulation because of a conditional-expression precedence error
  in `actual_path`.
- **Related docs:** `docs/Telemetry.md` (metrics catalog), `docs/phase-3-modifications.md` (gaps/blockers),
  `docs/pykit-akit/`, `docs/WPILOG-Background-Writer.md`.
- **Upstream references:** `wpilibsuite/allwpilib` → `telemetry/doc/{telemetry,python,cpp}.md`,
  `tunables/doc/{tunables,python,cpp}.md`, `wpilibc/.../framework/RobotBase.cpp`,
  `.../IterativeRobotBase.cpp`.
