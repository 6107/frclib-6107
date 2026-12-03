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

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from typing import TYPE_CHECKING

import commands2.cmd as cmd
from commands2 import CommandScheduler, Subsystem
from commands2.command import Command
from pathplannerlib.auto import AutoBuilder, RobotConfig
from pathplannerlib.controller import PathFollowingController, PIDConstants, PPHolonomicDriveController
from pathplannerlib.logging import PathPlannerLogging
from pathplannerlib.util import DriveFeedforwards
from wpilib import Alliance, DriverStationBackend, get_deploy_directory
from wpimath import ChassisVelocities, Pose2d

from lib_6107.commands.drivetrain.aimtodirection import AimToDirection
from lib_6107.commands.drivetrain.arcade_drive import ArcadeDrive
from lib_6107.commands.drivetrain.gotopoint import GoToPoint
from lib_6107.commands.drivetrain.swervetopoint import SwerveMove, SwerveToPoint
from lib_6107.commands.vision.approach_tag import ApproachTag
from lib_6107.pykit.logger import Logger
from lib_6107.pykit.networktables.loggeddashboardchooser import LoggedDashboardChooser
from lib_6107.subsystems.drivetrain.ctre_drivesubsystem import CtreDriveSubsystem

if TYPE_CHECKING:
    from lib_6107.robotcontainer import RobotContainer
    from lib_6107.subsystems.drivetrain.drivesubsystem import DriveSubsystem

logger = logging.getLogger(__name__)


class PathPlanner:
    def __init__(self, drivetrain: DriveSubsystem, container: RobotContainer):
        self._drivetrain = drivetrain
        self._container = container

    def configure_auto_builder(self, default_command: str | None = "") -> LoggedDashboardChooser | None:

        # Register named commands first
        self.register_commands_and_triggers()

        # Does pathplanner exist yet?
        file_path = os.path.join(get_deploy_directory(), "pathplanner", "settings.json")

        if os.path.isfile(file_path) and os.access(file_path, os.R_OK):
            config = RobotConfig.from_gui_settings()

            if isinstance(self._drivetrain, CtreDriveSubsystem):

                def pose_supplier() -> Pose2d:
                    return self._drivetrain.get_state().pose

                reset_pose: Callable[[Pose2d], None] = self._drivetrain.reset_pose

                def speeds_supplier() -> ChassisVelocities:
                    return self._drivetrain.get_state().speeds

                # Consumer of ChassisVelocities and feedforwards to drive the robot
                # TODO:  Create a 'drive-with-path-planned' and set it to following
                #        see 'drivePathPlanned' in westwood project. Also it calls
                #        and does a log for each time called'.
                def output(speeds: ChassisVelocities, feedforwards: DriveFeedforwards) -> None:
                    self._drivetrain.set_control(
                        self._drivetrain.apply_robot_speeds.with_speeds(
                            ChassisVelocities.discretize(speeds, self._drivetrain.robot.getPeriod())
                        )
                        .with_wheel_force_feedforwards_x(feedforwards.robot_relative_forces_x_newtons)
                        .with_wheel_force_feedforwards_y(feedforwards.robot_relative_forces_y_newtons)
                    )

                controller: PathFollowingController = PPHolonomicDriveController(
                    PIDConstants(10.0, 0.0, 0.0),  # PID constants for translation
                    PIDConstants(7.0, 0.0, 0.0),  # PID constants for rotation
                )
                robot_config: RobotConfig = config

                def should_flip_path() -> bool:
                    return (DriverStationBackend.get_alliance() or Alliance.RED) == Alliance.BLUE

                subsystem: Subsystem = self._drivetrain

                AutoBuilder.configure(
                    pose_supplier,  # Supplier of current robot pose
                    reset_pose,  # Consumer for seeding pose against auto
                    speeds_supplier,  # Supplier of current robot speeds
                    output,
                    controller,
                    robot_config,
                    should_flip_path,
                    subsystem,  # Subsystem for requirements
                )
            else:
                raise NotImplementedError("Only CTRE/Phoenix6 drivetrains are currently supported")

            # Setup pykit support in PathPlanner
            command_count: dict[str, int] = {}

            def log_command_function(command: Command, active: bool) -> None:
                name = command.get_name()
                count = command_count.get(name, 0) + (1 if active else -1)
                command_count[name] = count
                Logger.record_output(f"Commands/{name}", count > 0)

            CommandScheduler.get_instance().on_command_initialize(lambda c: log_command_function(c, True))
            CommandScheduler.get_instance().on_command_finish(lambda c: log_command_function(c, False))
            CommandScheduler.get_instance().on_command_interrupt(lambda c: log_command_function(c, False))

            PathPlannerLogging.set_log_current_pose_callback(
                lambda pose: Logger.record_output("PathPlanner/CurrentPose", pose)
            )
            PathPlannerLogging.set_log_target_pose_callback(
                lambda pose: Logger.record_output("PathPlanner/TargetPose", pose)
            )
            PathPlannerLogging.set_log_active_path_callback(
                lambda poses: Logger.record_output("PathPlanner/CurrentPath", poses)
            )
            return self.build_auto_chooser(default_command or "")

        logger.error(f"PathPlanner settings {file_path} not found or is not readable")
        logger.error("Assuming this is an initial run to import Named Commands before creating first Paths/Autos")

        return LoggedDashboardChooser("Autonomous")

    def build_auto_chooser(self, default_auto_name: str = "") -> LoggedDashboardChooser:
        """
        Create and populate a sendable chooser with all PathPlannerAutos in the project and the default auto name selected.

        :param default_auto_name: the name of the default auto to be selected in the chooser
        :return: a sendable chooser object populated with all of PathPlannerAutos in the project
        """
        if not AutoBuilder.is_configured():
            raise RuntimeError("AutoBuilder was not configured before attempting to build an auto chooser")

        default_auto_added = False
        auto_folder_path = os.path.join(get_deploy_directory(), "pathplanner", "autos")

        try:
            auto_list = os.listdir(auto_folder_path)

        except FileNotFoundError:
            auto_list = []

        chooser = LoggedDashboardChooser("Autonomous")

        for auto in auto_list:
            auto = auto.removesuffix(".auto")
            if auto == default_auto_name:
                default_auto_added = True
                chooser.set_default_option(auto, AutoBuilder.build_auto(auto))

            else:
                try:
                    chooser.add_option(auto, AutoBuilder.build_auto(auto))

                except FileNotFoundError as e:
                    logger.error(f"AutoBuilder add option File not found exception: {e}")

                except Exception as e:
                    logger.error(f"AutoBuilder add option exception: {e}")

        if not default_auto_added:
            chooser.set_default_option("None", cmd.none())
        else:
            chooser.add_option("None", cmd.none())

        return chooser

    def register_commands_and_triggers(self) -> None:
        # Register Named Commands.
        #
        #   Format is  <command-object-name>, <first-required-parameter>
        commands = [
            # DriveTrian
            (ArcadeDrive, self._drivetrain),
            (AimToDirection, self._drivetrain),
            (GoToPoint, self._drivetrain),
            (SwerveToPoint, self._drivetrain),
            (SwerveMove, self._drivetrain),
            # Entertainment
        ]
        for obj, param in commands:
            obj.pathplanner_register(param)

        # And a few special ones depending upon support
        front_camera = self._drivetrain.container.camera("front")

        if front_camera is not None:
            # TODO: Add more to this location
            ApproachTag.pathplanner_register(self._drivetrain)
