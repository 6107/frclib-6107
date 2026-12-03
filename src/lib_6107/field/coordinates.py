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
FieldCoordinates: the single place that describes *how* field coordinates are laid out and how a pose is mirrored
for the other alliance.

The coordinate system changes in 2027. Until the 2027 field data is released we only know the 2026 convention, so
that is the only member below. When 2027 data is available:

1. Add a new ``FieldCoordinates`` member (for example ``BLUE_ORIGIN_2027``) and describe it in its comment.
2. Teach ``mirror_translation`` / ``mirror_rotation`` about it (one ``match`` arm each).
3. Pass it to the year's ``GameField`` subclass (``coordinates=...``) and to the ``FieldLayout`` factories.

Nothing else in lib_6107 should hard-code the origin, axis directions or the red-alliance mirroring rule. Always
go through ``GameField.coordinates`` / ``FlipUtil``.
"""

import json
import math
from enum import Enum
from math import pi
from pathlib import Path
from typing import TYPE_CHECKING

from wpilib import Alliance
from wpimath import Pose2d, Pose3d, Rotation2d, Rotation3d, Translation2d, Translation3d
from wpimath.units import meters, radians

if TYPE_CHECKING:
    from lib_6107.field.game_field import GameField


class FieldCoordinates(Enum):
    """Known field coordinate conventions"""

    # 2026 (and earlier) WPILib "always blue origin" convention (units are meters):
    #   * Origin (0, 0) is the corner at the right side of the blue alliance wall, seen from the blue driver station
    #   * +X points from the blue alliance wall toward the red alliance wall (along the field length)
    #   * +Y points to the left, as seen from the blue driver station (along the field width)
    #   * Rotation is counter-clockwise positive; 0 degrees faces +X (toward red)
    #   * Mirroring a pose for the red alliance rotates it 180 degrees about the field center
    #     (x -> length - x, y -> width - y, heading + 180 degrees)

    BLUE_ORIGIN_2026 = "blue-origin-2026"  # 2023 -> 2026

    # 2027 (and later) WPILib "center red origin" convention (units are meters):
    #   * The origin to the center of the field with the +X axis pointing away from the red
    #     alliance wall (toward the blue alliance wall)
    #   * +X points from the center line towards the blue wall. -X points from the center line towards
    #     the red wall.
    #   * +Y points to the left, as seen from the read driver stations (along the field width)
    #   * Rotation is counter-clockwise positive; 0 degrees faces +X (toward red)

    CENTER_RED_2027 = "center-red-2027"  # 2027+ SystemCore coordinates


DEFAULT_COORDINATES = FieldCoordinates.CENTER_RED_2027


class FlipUtil:
    """
    Utility for flipping wpilib geometry classes based on the current alliance

    :param game_field: The ``GameField`` supplying the alliance, field size and coordinate convention
    """

    def __init__(self, game_field: GameField):
        self._game_field = game_field

    @property
    def should_flip(self) -> bool:
        """
        :return: True if geometry should be flipped (we are on the red alliance)
        """
        match self._game_field.coordinates:
            case FieldCoordinates.BLUE_ORIGIN_2026:
                return self._game_field.alliance == Alliance.RED

        raise NotImplementedError(f"mirror_translation: unsupported coordinates {self._game_field.coordinates}")

    def field_pose(self, pose: Pose2d) -> Pose2d:
        """Flip a Pose2d based on the current alliance"""
        match self._game_field.coordinates:
            case FieldCoordinates.BLUE_ORIGIN_2026:
                return Pose2d(self.field_translation(pose.translation()), self.field_rotation(pose.rotation()))

        raise NotImplementedError(f"mirror_translation: unsupported coordinates {self._game_field.coordinates}")

    @staticmethod
    def field_translation(self, translation: Translation2d) -> Translation2d:
        """Flip a Translation2d based on the current alliance"""
        if self.should_flip:
            return self.mirror_translation(
                self._game_field.coordinates,
                translation,
                self._game_field.field_length,
                self._game_field.field_width,
            )
        return translation

    def field_rotation(self, rotation: Rotation2d) -> Rotation2d:
        """Flip a Rotation2d based on the current alliance"""
        if self.should_flip:
            return self.mirror_rotation(rotation)

        return rotation

    def mirror_translation(self, translation: Translation2d, length: meters, width: meters) -> Translation2d:
        """
        Mirror a translation to the other alliance's side of the field.

        :param translation: Translation to mirror
        :param length: Field length in meters
        :param width: Field width in meters
        """
        match self._game_field.coordinates:
            case FieldCoordinates.BLUE_ORIGIN_2026:
                return Translation2d(length, width) - translation

        raise NotImplementedError(f"mirror_translation: unsupported coordinates {self._game_field.coordinates}")

    def mirror_rotation(self, rotation: Rotation2d) -> Rotation2d:
        """
        Mirror a heading to the other alliance's side of the field.

        :param rotation: Rotation to mirror
        """
        match self._game_field.coordinates:
            case FieldCoordinates.BLUE_ORIGIN_2026:
                return rotation - Rotation2d(pi)

        raise NotImplementedError(f"mirror_rotation: unsupported coordinates {self._game_field.coordinates}")


def convert_2026_pose2d_to_2027(pose: Pose2d, field_length: float | int, field_width: float | int) -> Pose2d:
    """
    Converts a 2026 Blue-Wall Pose2d (x, y, radians) to 2027 Center/Red.

    :param pose:         Pose2d data in 2026 coordinate system
    :param field_length: Length of the field (in meters) (x-direction)
    :param field_width:  Width of the field (in meters) (y-direction)

    :return: 2027 Pose2d
    """
    x_2027: meters = (field_length / 2.0) - pose.x
    y_2027: meters = (field_width / 2.0) - pose.y

    # Add pi radians (180 deg) and wrap to [-pi, pi]
    rotation: radians = pose.rotation().radians()
    theta_2027: radians = math.atan2(math.sin(rotation + math.pi), math.cos(rotation + math.pi))

    return Pose2d(x_2027, y_2027, theta_2027)


def convert_2026_pose3d_to_2027(pose: Pose3d, field_length: float | int, field_width: float | int) -> Pose3d:
    """
    Converts a 2026 Blue-Wall Pose3d to 2027 Center/Red.

    :param pose:         Pose3d data in 2026 coordinate system
    :param field_length: Length of the field (in meters) (x-direction)
    :param field_width:  Width of the field (in meters) (y-direction)

    :return: 2027 Pose3d
    """
    # 1. Translate origin to center of field and flip X/Y axes (180-deg Z rotation)
    new_translation = Translation3d((field_length / 2.0) - pose.x, (field_width / 2.0) - pose.y, pose.z)

    # 2. Rotate orientation by 180 degrees (pi radians) around the global Z-axis
    new_rotation = pose.rotation().rotate_by(Rotation3d(0.0, 0.0, math.pi))

    return Pose3d(new_translation, new_rotation)


def convert_pose3d_dict_to_2027(pose: dict, length: float, width: float) -> dict:
    """Converts a WPILib JSON Pose3d dictionary to the 2027 Center/Red coordinate system."""
    trans = pose["translation"]
    quat = pose["rotation"]["quaternion"]

    # 1. Shift origin to center and flip X/Y axes (180-deg Z rotation)
    new_trans = {
        "x": (length / 2.0) - trans["x"],
        "y": (width / 2.0) - trans["y"],
        "z": trans["z"],
    }

    # 2. Left-multiply quaternion by 180-deg Z-axis rotation: q_rot = (W=0, X=0, Y=0, Z=1)
    w, x, y, z = quat["W"], quat["X"], quat["Y"], quat["Z"]
    new_quat = {
        "W": -z,
        "X": -y,
        "Y": x,
        "Z": w,
    }
    return {"translation": new_trans, "rotation": {"quaternion": new_quat}}


def convert_apriltag_json(input_path: str, output_path: str) -> None:
    """Reads a 2026 AprilTag JSON file and writes a 2027 Center/Red JSON file."""
    data = json.loads(Path(input_path).read_text(encoding="utf-8"))

    length = data["field"]["length"]
    width = data["field"]["width"]

    for tag in data["tags"]:
        tag["pose"] = convert_pose3d_dict_to_2027(tag["pose"], length, width)

    Path(output_path).write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"Converted {len(data['tags'])} tags to 2027 layout -> {output_path}")


if __name__ == "__main__":
    """
    You can use this file as a script to convert your 2026 data to 2027
    """
    import sys

    convert_apriltag_json(sys.argv[1], sys.argv[2])
