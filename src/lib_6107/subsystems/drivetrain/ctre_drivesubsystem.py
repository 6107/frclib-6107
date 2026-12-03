# ------------------------------------------------------------------------ #
#      o-o      o                o                                         #
#     /         |                |                                         #
#    O     o  o O-o  o-o o-o     |  oo o--o o-o o-o                        #
#     \    |  | |  | |-' |   \   o | | |  |  /   /                         #
#      o-o o--O o-o  o-o o    o-o  o-o-o--O o-o o-o                        #
#             |                           |                                #
#          o--o                        o--o                                #
#                        o--o      o         o                             #
#                        |   |     |         |  o                          #
#                        O-Oo  o-o O-o  o-o -o-    o-o o-o                 #
#                        |  \  | | |  | | |  |  | |     \                  #
#                        o   o o-o o-o  o-o  o  |  o-o o-o                 #
#                                                                          #
#    Jemison High School - Huntsville Alabama                              #
# ------------------------------------------------------------------------ #
"""
Swerve Drive Subsystem Module

This module implements the drive subsystem based on CTRE Phoenix6 swerve modules.
"""

import logging
from collections import OrderedDict
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from commands2 import Command
from phoenix6 import swerve, units, utils
from phoenix6.swerve import SwerveModule
from phoenix6.swerve.requests import FieldCentric, RobotCentric
from phoenix6.swerve.swerve_drivetrain import SwerveDrivetrain
from phoenix6.swerve.utility.kinematics import (
    ChassisVelocities,  # TODO: Can we convert to wpimath units more easily than using vendor specific objects in common base code
)
from wpimath import Pose2d, Pose3d, Rotation2d, SwerveDrive4Kinematics, SwerveModulePosition, SwerveModuleVelocity
from wpimath.units import meters

from lib_6107.pykit.logger import Logger
from lib_6107.pykit.logtracer import LogTracer
from lib_6107.subsystems.constants import DriveConstants
from lib_6107.subsystems.drivetrain.ctre_swervedrive import CtreSwerveModule
from lib_6107.subsystems.drivetrain.drivesubsystem import DriveSubsystem, SwerveModuleStates
from lib_6107.subsystems.pykit.drive_state_io import DriveStateIO
from lib_6107.subsystems.pykit.swervedrive_io import SwerveModuleIO

if TYPE_CHECKING:
    from lib_6107.robotcontainer import RobotContainer

logger = logging.getLogger(__name__)


class CtreDriveSubsystem(DriveSubsystem):
    """
    Swerve Drive Subsystem for 4-wheel drive FRC robot.
    """

    VISION_MAX_AGE: float = 1.0
    """Measurements older than this many seconds are rejected (older than the pose buffer is useful for)."""

    VISION_FUTURE_TOLERANCE: float = 0.05
    """Measurements stamped further in the future than this are rejected (wrong time base)."""

    VISION_MAX_PER_CYCLE: int = 4
    """Upper bound on measurements fused per periodic, to bound main-thread cost."""

    def __init__(self, tuner_x_subsystem, consts: DriveConstants, container: RobotContainer):
        """
        Initialize the Drive Subsystem.

        Sets up all swerve modules, gyro sensor, slew rate limiters, and SysId routines.
        Configures Phoenix6 swerve drive requests with deadband settings. In simulation mode,
        starts the simulation thread for physics updates.

        :param consts: Swerve drivetrain constants from tuner
        :param modules: List of swerve module objects (4 modules in order: FL, FR, BL, BR)
        :param container: RobotContainer reference for robot state and constants
        :type container: RobotContainer
        """
        if consts.VendorConstants.vendor != "CTRE":
            raise TypeError(f"Expected CTRE vendor constants, got {consts.VendorConstants.vendor}")

        self._tuner_x_subsystem = tuner_x_subsystem

        # One native get_state() per periodic; every accessor returns this cached snapshot
        self._state: SwerveDrivetrain.SwerveDriveState = None
        self._state_inputs = DriveStateIO.DriveStateIOInputs()
        self._vision_accepted = 0
        self._vision_rejected = 0
        self._vision_this_cycle = 0

        # The modules are created in the following order in our tuner_constants 'create_drivetrain' func
        modules: Sequence[SwerveModule] = tuner_x_subsystem.modules

        swerve_modules: OrderedDict[str, SwerveModuleIO] = OrderedDict(
            [
                ("front-left", CtreSwerveModule(modules[0], "front-left", container)),
                ("front-right", CtreSwerveModule(modules[1], "front-right", container)),
                ("back-left", CtreSwerveModule(modules[2], "back-left", container)),
                ("back-right", CtreSwerveModule(modules[3], "back-right", container)),
            ]
        )
        super().__init__(consts, swerve_modules, container)

        # Some useful requests amd constants
        max_speed = container.robot.robot_constants.MAX_SPEED
        max_angular_rate = (
            container.robot.robot_constants.MAX_ANGULAR_VELOCITY
        )  # 3/4 of a rotation per second max angular velocity

        # Setting up bindings for necessary control of the Phoenix6 swerve drive platform.
        # This sets a deadband for both the speed and rotation control
        #  Use open-loop control for drive motors
        self._field_centric_drive: FieldCentric = (
            FieldCentric()
            .with_deadband(max_speed * container.robot.robot_constants.JOYSTICK_DEADBAND)
            .with_rotational_deadband(max_angular_rate * container.robot.robot_constants.JOYSTICK_DEADBAND)
            .with_drive_request_type(swerve.SwerveModule.DriveRequestType.OPEN_LOOP_VOLTAGE)
        )

        self._robot_centric_drive: RobotCentric = (
            RobotCentric()
            .with_deadband(max_speed * container.robot.robot_constants.JOYSTICK_DEADBAND)
            .with_rotational_deadband(max_angular_rate * container.robot.robot_constants.JOYSTICK_DEADBAND)
            .with_drive_request_type(swerve.SwerveModule.DriveRequestType.OPEN_LOOP_VOLTAGE)
        )

        self._is_field_centric = True

        self._brake = swerve.requests.SwerveDriveBrake()

        self._point = swerve.requests.PointWheelsAt()

        self._forward_straight = swerve.requests.RobotCentric().with_drive_request_type(
            swerve.SwerveModule.DriveRequestType.OPEN_LOOP_VOLTAGE
        )
        # Swerve request to apply during path following
        self.apply_robot_speeds = swerve.requests.ApplyRobotVelocity()

        # Swerve requests to apply during SysId characterization
        self._translation_characterization = swerve.requests.SysIdSwerveTranslation()
        self._steer_characterization = swerve.requests.SysIdSwerveSteerGains()
        self._rotation_characterization = swerve.requests.SysIdSwerveRotation()

        # Initialization complete
        self._initialized = True

    def set_operator_forward_direction(self, field_direction: Rotation2d) -> None:
        """
        Takes the ForwardPerspectiveValue.BLUE_ALLIANCE perspective direction and treats
        it as the forward direction for ForwardPerspectiveValue.OPERATOR_PERSPECTIVE.

        If the operator is in the Blue Alliance Station, this should be 0 degrees.
        If the operator is in the Red Alliance Station, this should be 180 degrees.

        This does not change the robot pose, which is in the
        ForwardPerspectiveValue.BLUE_ALLIANCE perspective. As a result, the robot
        pose may need to be reset using reset_pose.

        :param field_direction: Heading indicating which direction is forward from
                                the ForwardPerspectiveValue.BLUE_ALLIANCE perspective
        :type field_direction: Rotation2d
        """
        self._tuner_x_subsystem.set_operator_forward_direction(field_direction)

    @property
    def drive_request(self) -> FieldCentric | RobotCentric:
        """
        Get the current drive request mode (field-centric or robot-centric).

        :returns: Currently active drive request
        :rtype: FieldCentric | RobotCentric
        """
        return self._field_centric_drive if self._is_field_centric else self._robot_centric_drive

    def drive_with_pathplanner_path(self, chassis_speeds: ChassisVelocities, feed_forward: list[float]) -> None:
        # TODO: Wire into pathplanner config and debug

        Logger.record_output("drive/swerve/commandedSpeeds", chassis_speeds)
        (
            self.set_control(
                self.apply_robot_speeds.with_velocity(ChassisVelocities.discretize(chassis_speeds, self._period))
                .with_wheel_force_feedforwards_x(feed_forward.robot_relative_forces_x_newtons)
                .with_wheel_force_feedforwards_y(feed_forward.robot_relative_forces_y_newtons)
            ),
        )

    def set_field_centric_drive(self, field_centric: bool) -> None:
        """
        Set the drive mode between field-centric and robot-centric.

        Field-centric: Movement is relative to the field, with forward always away from the driver.
        Robot-centric: Movement is relative to the robot's orientation.

        :param field_centric: True for field-centric, False for robot-centric
        :type field_centric: bool
        """
        logger.info(f"Setting field centric drive to {field_centric}")
        self._is_field_centric = field_centric

    @property
    def point_at_request(self) -> swerve.requests.PointWheelsAt:
        """
        Get the point wheels request for manual wheel angle control.

        :returns: PointWheelsAt request object
        :rtype: swerve.requests.PointWheelsAt
        """
        return self._point

    @property
    def forward_straight_request(self) -> RobotCentric:
        """
        Get the forward straight request for driving in a straight line.

        :returns: RobotCentric request configured for straight movement
        :rtype: RobotCentric
        """
        return self._forward_straight

    @property
    def brake_request(self) -> swerve.requests.SwerveDriveBrake:
        """
        Get the brake request for locking all swerve modules.

        :returns: SwerveDriveBrake request object
        :rtype: swerve.requests.SwerveDriveBrake
        """
        return self._brake

    def apply_request(self, request: Callable[[], swerve.requests.SwerveRequest]) -> Command:
        """
        Returns a command that applies the specified control request to this swerve drivetrain.

        :param request: Lambda returning the request to apply
        :type request: Callable[[], swerve.requests.SwerveRequest]
        :returns: Command to run
        :rtype: Command
        """
        return self.run(lambda: self._tuner_x_subsystem.set_control(request()))

    def set_control(self, request: swerve.requests.SwerveRequest) -> None:
        """
        Apply a control request directly to the swerve drivetrain.

        Used by the base DriveSubsystem's SysId characterization routines and
        drive_with_pathplanner_path(), which call self.set_control(...)
        directly (not via apply_request()/Command).

        :param request: Control request to apply
        :type request: swerve.requests.SwerveRequest
        """
        self._tuner_x_subsystem.set_control(request)

    def add_vision_measurement(
        self,
        vision_robot_pose: Pose2d | Pose3d,
        timestamp: units.second,
        vision_measurement_std_devs: tuple[float, float, float] | None = None,
    ):
        """
        Adds a vision measurement to the Kalman Filter. This will correct the
        odometry pose estimate while still accounting for measurement noise.

        Note that the vision measurement standard deviations passed into this method
        will continue to apply to future measurements until a subsequent call to
        set_vision_measurement_std_devs or this method.

        :param vision_robot_pose:           The pose of the robot as measured by the vision camera.
        :type vision_robot_pose:            Pose2d
        :param timestamp:                   The timestamp of the vision measurement in seconds.
        :type timestamp:                    second
        :param vision_measurement_std_devs: Standard deviations of the vision pose measurement
                                            in the form [x, y, theta]ᵀ, with units in meters
                                            and radians.
        :type vision_measurement_std_devs:  tuple[float, float, float] | None
        """
        if isinstance(vision_robot_pose, Pose3d):
            vision_robot_pose = vision_robot_pose.to_pose2d()

        # Timestamps must use the utils.get_current_time_seconds() epoch (no FPGA conversion in 2027)
        reason = self._vision_reject_reason(timestamp)
        if reason is not None:
            self._vision_rejected += 1
            Logger.record_output("Drive/Vision/LastRejectReason", reason)
            Logger.record_output("Drive/Vision/Rejected", self._vision_rejected)
            return False

        self._vision_accepted += 1
        self._vision_this_cycle += 1
        self._tuner_x_subsystem.add_vision_measurement(vision_robot_pose, timestamp, vision_measurement_std_devs)
        Logger.record_output("Drive/Vision/Accepted", self._vision_accepted)
        return True

    def _vision_reject_reason(self, timestamp: units.second) -> str | None:
        """
        Return why a measurement must not be fused, or None when it is acceptable.

        Cheap checks only (no native calls): the bounded per-cycle count keeps the cost of this on the
        20 ms main thread predictable.
        """
        now = utils.get_current_time_seconds()
        if timestamp > now + self.VISION_FUTURE_TOLERANCE:
            return "future_timestamp"
        if now - timestamp > self.VISION_MAX_AGE:
            return "stale_timestamp"
        if self._vision_this_cycle >= self.VISION_MAX_PER_CYCLE:
            return "per_cycle_cap"
        return None

    def sample_pose_at(self, timestamp: units.second) -> Pose2d | None:
        """
        Return the pose at a given timestamp, if the buffer is not empty.

        :param timestamp: The timestamp of the pose in seconds.
        :type timestamp: second
        :returns: The pose at the given timestamp (or None if the buffer is empty).
        :rtype: Pose2d | None
        """
        return self._tuner_x_subsystem.sample_pose_at(timestamp)

    def set_module_states(self, module_states: SwerveModuleStates) -> None:
        """
        Set the module state. The modules in the sequence are always provided (and used) in the
        order when the SwerveDriveKinematics object was created. Convention is typically:

           (Front Left, Front Right, Rear Left, Rear Right)
        """
        from phoenix6.controls import PositionVoltage, VelocityTorqueCurrentFOC

        angle_setter: PositionVoltage = PositionVoltage(0, 0, enable_foc=False, override_brake_dur_neutral=False)
        velocity_setter: VelocityTorqueCurrentFOC = VelocityTorqueCurrentFOC(0, 0)
        ticks_per_revolution = 4096
        # wheel_radius: meters = WHEEL_RADIUS
        wheel_circumference: meters = self.robot.robot_constants.WHEEL_CIRCUMFERENCE

        for index, module in enumerate(self._tuner_x_subsystem.modules):
            drive_motor = module.drive_motor
            steer_motor = module.steer_motor

            state: SwerveModuleVelocity = module_states[index]
            state.optimize(module.get_position(False).angle)

            # Convert linear speed (m/s) to wheel rotations per second (RPS)
            wheel_rps = state.velocity / wheel_circumference
            angle_to_set = (state.angle.degrees() / 360.0) * ticks_per_revolution

            steer_motor.set_control(angle_setter.with_position(angle_to_set))
            drive_motor.set_control(velocity_setter.with_velocity(wheel_rps))

    def apply_states(
        self,
        module_states: tuple[SwerveModuleVelocity, SwerveModuleVelocity, SwerveModuleVelocity, SwerveModuleVelocity],
    ) -> None:
        # desaturate the states
        front_left_state, front_right_state, back_left_state, back_right_state = (
            SwerveDrive4Kinematics.desaturate_wheel_velocities(
                module_states, self.robot.robot_constants.MAX_WHEEL_LINEAR_VELOCITY
            )
        )

        self._expected_swerve_states = (front_left_state, front_right_state, back_left_state, back_right_state)

        # TODO: Is this method ever called?  What is its purpose?

        self._swerve_modules["front-left"].apply_states(front_left_state)
        self._swerve_modules["front-right"].apply_states(front_right_state)
        self._swerve_modules["back-left"].apply_states(back_left_state)
        self._swerve_modules["back-right"].apply_states(back_right_state)

    def set_motor_brake(self, brake: bool) -> None:
        if brake:
            self.stop()
            self.set_control(self.brake_request)
        else:
            self.set_straight()

    def set_straight(self) -> None:
        """
        Sets the wheels straight so we can push the robot.
        """
        self.set_control(self.point_at_request.with_module_direction(Rotation2d(0.0)))

    def get_module_positions(
        self,
    ) -> tuple[SwerveModulePosition, SwerveModulePosition, SwerveModulePosition, SwerveModulePosition]:
        """
        Get the current position of each swerve module, read from the Tuner X drivetrain's modules
        (order: FL, FR, BL, BR).
        """
        pos = [m.get_position(True) for m in self._tuner_x_subsystem.modules]
        return pos[0], pos[1], pos[2], pos[3]

    #########################################################################################
    # Tuner subsystem methods called by our base classes. These need to be overloaded as we need
    # to construct our Tuner subsystem in the main application (not this library) since it is
    # generated by the Tuner-X tool and we need to pass in the constants and modules.

    def _start_sim_thread(self):
        """
        The Tuner X generated drivetrain already runs its own simulation Notifier, so a second one
        here would call update_sim_state twice per period. Only start ours if the tuner has none.
        """
        if getattr(self._tuner_x_subsystem, "_sim_notifier", None) is not None:
            return
        super()._start_sim_thread()

    def update_sim_state(self, dt: units.second, supply_voltage: units.volt) -> None:
        """
        Updates all simulation state variables for this drivetrain. Called periodically by
        DriveSubsystem's simulation thread (see _start_sim_thread).

        This forwards to the underlying CTRE TunerSwerveDrivetrain instance, which is what
        actually drives the TalonFX/CANcoder simulated CAN signals each sim loop. Without this,
        drive/steer motor Velocity and Position status signals never get refreshed in
        simulation and eventually report as stale.

        :param dt: Time since the last update call
        :type dt: units.second
        :param supply_voltage: Voltage as seen at the motor controllers
        :type supply_voltage: units.volt
        """
        self._tuner_x_subsystem.update_sim_state(dt, supply_voltage)

    def reset_pose(self, pose: Pose2d) -> None:
        """
        Resets the pose of the robot. The pose should be from the
        ForwardPerspectiveValue.BLUE_ALLIANCE perspective.

        :param pose: Pose to make the current pose
        :type pose: Pose2d
        """
        self._tuner_x_subsystem.reset_pose(pose)
        self._state = None

    def set_vision_measurement_std_devs(self, vision_measurement_std_devs: tuple[float, float, float]) -> None:
        """
        Sets the pose estimator's trust of global measurements. This might be used to
        change trust in vision measurements after the autonomous period, or to change
        trust as distance to a vision target increases.

        :param vision_measurement_std_devs: Standard deviations of the vision
                                            measurements. Increase these numbers to
                                            trust global measurements from vision less.
                                            This matrix is in the form [x, y, theta]ᵀ,
                                            with units in meters and radians.
        :type vision_measurement_std_devs:  tuple[float, float, float]
        """
        self._tuner_x_subsystem.set_vision_measurement_std_devs(vision_measurement_std_devs)

    def seed_field_centric(self, rotation: Rotation2d | None = None) -> None:
        """
        Resets the rotation of the robot pose to the given value from
        the ForwardPerspectiveValue.OPERATOR_PERSPECTIVE perspective.
        This makes the current orientation of the robot minus
        `rotation` the X forward for field-centric maneuvers.

        This is equivalent to calling reset_rotation with
        `rotation + self.get_operator_perspective()`.
        """
        rotation = rotation or Rotation2d()
        self._tuner_x_subsystem.seed_field_centric(rotation)

    def refresh_state(self) -> None:
        """
        Take the single native snapshot for this cycle and publish it as the ``Drive/State`` pykit input.
        """
        self._state = self._tuner_x_subsystem.get_state()
        self._vision_this_cycle = 0
        DriveStateIO.update_from_state(self._state_inputs, self._state)
        Logger.process_inputs("Drive/State", self._state_inputs)

        # Also output individual module velocity/direction to update drivetrain image in AdvantageScop
        if self._state is not None:
            Logger.record_output("SwerveStates/Measured", self._state.module_velocities)

        LogTracer.record("DriveState")

    def periodic(self) -> None:
        if not self.is_initialized:
            return
        self.refresh_state()
        super().periodic()

    def get_state(self):
        """
        Gets the state of the swerve drivetrain captured at the start of this cycle.
        This includes information such as the pose estimate, module states, and chassis speeds.

        The first call before any periodic (or after a pose reset) reads the native state once.

        :returns: Current state of the drivetrain
        :rtype: SwerveDriveState
        """
        if self._state is None:
            self._state = self._tuner_x_subsystem.get_state()
        return self._state
