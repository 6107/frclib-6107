# Device and Subsystem Telemetry Metrics

The lib_6017/pykit subdirectory contains a telemetry framework for collecting and logging data from
devices and subsystems. The framework is designed to be flexible and extensible, allowing developers to
easily add new telemetry sources and sinks. This documents addresses metrics available for most devices
and subsystems.

Not all possible metrics will be implemented for every device or subsystem. The framework is designed to be flexible
and extensible, allowing developers to easily add new telemetry sources and sinks. This document addresses metrics
available for most devices and subsystems.

For each section/subsystem, a table of the known metrics are listed is with the **Path**, **Type**, **Period**,
and Description". Metrics that are not yet implemented have a description with either *--future--* or *-- n/a --*
to indicate if there are any future plans to support the metric.

Period is the number of Robot loop cycles between each telemetry update. A period of 1 means that the
metric is updated every loop cycle (typically 20 mS). A period of 0 means that the metric is updated
at startup only.

So a period of 200 with a 20 mS period would be 4 seconds. A value of 200 will typically actually use
a value that is a prime number such as 199. Using primes for different metrics limits the chances that
a large number of metrics that are not updated each cycle are not all updated at once.

## Revisions

| Revision       | Description|
|:-----:|:---|
|2027.0.0.1| Initial first alpha release of 2027 code. Based on 2027.0.0.0-alpha-8 of WPILib |
|2027.1.0b1| Beta-1 release. `RobotController` dropped `get_comments`/`get_rsl_state`/`get_voltage_3v3`; `LoggedSystemStats` (pykit-6107) dropped `Comments`/`RSLState`/`3v3CurrentVolts` and added `CPU/Utilization`, `RAMAvailable`, `StorageAvailable`, `BrownoutCount` |

# SystemCore Telemetry

All paths should be prefixed with `SystemCore/` to indicate that the metric is from the SystemCore subsystem.
The authoritative field list lives in `pykit-6107`'s `pykit/inputs/loggablesystemstats.py`.

| Path       | Type | Period | Description |
|:--- | :----: | :----: | :------- |
| `SerialNumber` | `str` | 0 | SystemCore serial number |
| `TeamNumber` | `int` | 0 | Team number |
| `Versions/pykit` | `str` | 0 | `pykit-6107` version |
| `Versions/WPILib` | `str` | 0 | WPILib version |
| | |  | |
| `SystemActive` | `bool` |199| Whether the system is active |
| `BatteryVoltage` | `float` |199| Battery voltage |
| `BrownedOut` | `bool` |199| Brownout status |
| `BrownoutCount` | `int` |199| Number of brownouts since boot |
| `CommsDisabledCount` | `int` |199| Number of times comms have been disabled |
| `EpochTimeValid` | `bool` |199| Whether epoch time is valid (renamed from `SystemTimeValid`; gates when `WPILOGWriter` finalizes the wall-clock filename) |
| `CPU/Temperature` | `float` |199| CPU temperature (°C) |
| `CPU/Utilization` | `float` |199| CPU utilization (%) |
| `RAMAvailable` | `float` |199| Available RAM |
| `StorageAvailable` | `float` |199| Available storage |
| `3v3Enabled` | `bool` |199| 3.3V rail is enabled |
| `3v3Current` | `float` |199| 3.3V rail current (A) |
| `3v3FaultCount` | `int` |199| 3.3V rail fault count|
| | |  | |
| `NTClients/*` | — |499| Per-client NetworkTables connection info |

The number of method calls to extract the SystemCore metrics is significant. In the **akit** framework, the
SystemCore metrics are collected in by a C++ thread tha provides the metrics via a shared memory interface. Such
an approach is not available in the **pykit** framework, so the metrics are collected in Python code at this time.
In this version of pykit, these metrics are located in the pykit/inputs/loggablesystemstats.py file.


## Power Distribution & Rail Status
 - Battery voltage (`RobotController.get_battery_voltage()`)
 - Brownout status (`RobotController.is_browned_out()`) / count (`RobotController.get_brownout_count()`)
 - Input Current/Voltage (`PowerDistribution.get_input_current()`, `PowerDistribution.get_input_voltage()`)
 - 3.3V rail current/fault/enabled (`RobotController.get_current_3v3()`, `get_fault_count_3v3()`, `get_enabled_3v3()`)

Note: beta-1 `RobotController` dropped `get_comments()`, `get_rsl_state()`, and the 5V/6V rail and
voltage-diagnostic getters (`get_voltage_3v3()`, `get_voltage_5v()`, `get_voltage_6v()`,
`get_current_5v()`, `get_current_6v()`, `get_fault_count_5v()`, `get_fault_count_6v()`,
`get_enabled_5v()`, `get_enabled_6v()`); only the 3.3V rail remains on SystemCore.

## Onboard Accelerometer
 - Acceleration (`BuiltInAccelerometer.getX()`, `BuiltInAccelerometer.getY()`, `BuiltInAccelerometer.getZ()`)

## CAN Bus / Device Telemetry
Via the CANStatus object returned by `RobotController.getCANStatus()`, the following metrics are available:
 - CAN Bus Utilization ('RobotController.getCANStatus().busUtilization')
 - CAN Bus Off Count ('RobotController.getCANStatus().busOffCount')
 - CAN Bus TX Error Count ('RobotController.getCANStatus().txErrorCount')
 - CAN Bus RX Error Count ('RobotController.getCANStatus().rxErrorCount')
 - CAN Bus TX Overflow Count ('RobotController.getCANStatus().txFullCount')

## CPU, System Time, and Hardware Metadata

 - CPU Temperature: RobotController.getCPUTemp() (In Celsius, essential for monitoring roboRIO thermal throttling).
 - System Time Validity: RobotController.isSystemTimeValid() (True if synced via Network Tables/Driver Station).
 - RSL State: RobotController.getRSLState() (Returns whether the Robot Signal Light is currently illuminated).

# SystemCore / WPILOG Telemetry
  primary_status = wpilib.RobotController.get_can_status(self.primary_bus)
  expansion_status = wpilib.RobotController.get_can_status(self.expansion_bus)

        # Update telemetry streams cleanly
        self.telemetry_stream.pub_double("diagnostics/primary_util", primary_status.bus_utilization)
        self.telemetry_stream.pub_double("diagnostics/expansion_util", expansion_status.bus_utilization)
        self.telemetry_stream.pub_int("diagnostics/loop_timestamp", loop_time_ns)

# Network Tables

    nt_clients_table = table.get_sub_table("NTClients")

    # Query current NetworkTables connections
    nt_connections = NetworkTableInstance.getDefault().getConnections()

    # Build set of currently connected remote client IDs
    nt_remote_ids = set()
    for connection in nt_connections:
        # Track disconnections by removing from last_nt_remote_ids if present
        if connection.remote_id in LoggedSystemStats.last_nt_remote_ids:
            LoggedSystemStats.last_nt_remote_ids.remove(connection.remote_id)
        # Add to current set
        nt_remote_ids.add(connection.remote_id)

        # Log metadata for this connected client
        nt_client_table = nt_clients_table.get_sub_table(connection.remote_id)
        nt_client_table.put("Connected", True)
        nt_client_table.put("IPAddress", connection.remote_ip)
        nt_client_table.put("RemotePort", connection.remote_port)
        nt_client_table.put("ProtocolVersion", connection.protocol_version)

            # Mark any clients that were previously connected but are now disconnected
            # These are the remote IDs that were in last_nt_remote_ids but not in nt_remote_ids
            for remoteId in LoggedSystemStats.last_nt_remote_ids:
                nt_client_table = nt_clients_table.get_sub_table(remoteId)
                nt_client_table.put("Connected", False)

            # Update tracking set for next sample
            LoggedSystemStats.last_nt_remote_ids = nt_remote_ids

# WPILib Misc Metrics
    FPGAVersion", getFPGAVersion()[0])
    FPGARevision", getFPGARevision()[0]
    SerialNumber", getSerialNumber())
    Comments", getComments())
    TeamNumber", getTeamNumber())
    FPGAButton", getFPGAButton()[0])

            table.put("SystemActive", getSystemActive()[0])
            table.put("BrownedOut", getBrownedOut()[0])
            table.put("CommsDisabledCount", getCommsDisableCount()[0])
            table.put("RSLState", getRSLState()[0])
            table.put("SystemTimeValid", getSystemTimeValid()[0])

# CTRE Phoenix 6 Telemetry

# Rev Robotics Telemetry

# Other
