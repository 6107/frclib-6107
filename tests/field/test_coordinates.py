"""Unit tests for field coordinate conversions, FlipUtil and layout season conversion."""

import json
import math

import pytest
from wpilib import Alliance
from wpimath import Pose2d, Pose3d, Rotation2d, Rotation3d, Translation2d

from lib_6107.field.coordinates import (
    DEFAULT_COORDINATES,
    FieldCoordinates,
    FlipUtil,
    convert_2026_pose2d_to_2027,
    convert_2026_pose3d_to_2027,
    convert_apriltag_json,
    convert_pose3d_dict_to_2027,
)
from lib_6107.field.layout import FieldLayout, FieldTag
from lib_6107.field.sources import _update_layout

LENGTH = 16.0
WIDTH = 8.0


class StubField:
    def __init__(self, alliance, coordinates=FieldCoordinates.BLUE_ORIGIN_2026):
        self.alliance = alliance
        self.coordinates = coordinates
        self.field_length = LENGTH
        self.field_width = WIDTH


def test_default_coordinates_is_2027():
    assert DEFAULT_COORDINATES is FieldCoordinates.CENTER_RED_2027


def test_convert_pose2d_moves_origin_and_rotates_180():
    result = convert_2026_pose2d_to_2027(Pose2d(2.0, 3.0, Rotation2d(0.0)), LENGTH, WIDTH)
    assert result.x == pytest.approx(6.0)
    assert result.y == pytest.approx(1.0)
    assert abs(result.rotation().radians()) == pytest.approx(math.pi)


def test_convert_pose2d_field_center_maps_to_origin():
    result = convert_2026_pose2d_to_2027(Pose2d(LENGTH / 2, WIDTH / 2, Rotation2d(0.0)), LENGTH, WIDTH)
    assert (result.x, result.y) == (pytest.approx(0.0), pytest.approx(0.0))


def test_convert_pose3d_keeps_height_and_rotates_yaw():
    result = convert_2026_pose3d_to_2027(Pose3d(2.0, 3.0, 0.5, Rotation3d(0.0, 0.0, 0.0)), LENGTH, WIDTH)
    assert result.x == pytest.approx(6.0)
    assert result.y == pytest.approx(1.0)
    assert result.z == pytest.approx(0.5)
    assert abs(result.rotation().z) == pytest.approx(math.pi)


def test_convert_pose3d_dict_matches_pose3d():
    pose = {"translation": {"x": 2.0, "y": 3.0, "z": 0.5}, "rotation": {"quaternion": {"W": 1.0, "X": 0.0, "Y": 0.0, "Z": 0.0}}}
    result = convert_pose3d_dict_to_2027(pose, LENGTH, WIDTH)
    assert result["translation"] == {"x": 6.0, "y": 1.0, "z": 0.5}
    assert result["rotation"]["quaternion"] == {"W": -0.0, "X": -0.0, "Y": 0.0, "Z": 1.0}


def test_convert_apriltag_json_round_trip(tmp_path):
    src = tmp_path / "in.json"
    dst = tmp_path / "out.json"
    tag = {
        "ID": 1,
        "pose": {"translation": {"x": 2.0, "y": 3.0, "z": 0.5}, "rotation": {"quaternion": {"W": 1.0, "X": 0.0, "Y": 0.0, "Z": 0.0}}},
    }
    src.write_text(json.dumps({"field": {"length": LENGTH, "width": WIDTH}, "tags": [tag]}))
    convert_apriltag_json(str(src), str(dst))
    out = json.loads(dst.read_text())
    assert out["tags"][0]["pose"]["translation"]["x"] == pytest.approx(6.0)


@pytest.mark.parametrize("alliance, expected", [(Alliance.RED, True), (Alliance.BLUE, False), (None, False)])
def test_should_flip_2026(alliance, expected):
    assert FlipUtil(StubField(alliance)).should_flip is expected


def test_should_flip_unsupported_coordinates_raises():
    with pytest.raises(NotImplementedError):
        _ = FlipUtil(StubField(Alliance.RED, FieldCoordinates.CENTER_RED_2027)).should_flip


def test_mirror_translation_and_rotation_2026():
    util = FlipUtil(StubField(Alliance.RED))
    mirrored = util.mirror_translation(Translation2d(2.0, 3.0), LENGTH, WIDTH)
    assert (mirrored.x, mirrored.y) == (pytest.approx(14.0), pytest.approx(5.0))
    assert abs(util.mirror_rotation(Rotation2d(0.0)).radians()) == pytest.approx(math.pi)


def test_mirror_unsupported_coordinates_raises():
    util = FlipUtil(StubField(Alliance.RED, FieldCoordinates.CENTER_RED_2027))
    with pytest.raises(NotImplementedError):
        util.mirror_translation(Translation2d(), LENGTH, WIDTH)
    with pytest.raises(NotImplementedError):
        util.mirror_rotation(Rotation2d())


def test_field_rotation_blue_unchanged_and_red_flipped():
    assert FlipUtil(StubField(Alliance.BLUE)).field_rotation(Rotation2d(0.5)).radians() == pytest.approx(0.5)
    assert abs(FlipUtil(StubField(Alliance.RED)).field_rotation(Rotation2d(0.0)).radians()) == pytest.approx(math.pi)


@pytest.mark.xfail(
    strict=True,
    reason="FlipUtil.field_translation is a @staticmethod taking self and passes extra args to mirror_translation",
)
def test_field_translation_mirrored_for_red():
    result = FlipUtil(StubField(Alliance.RED)).field_translation(Translation2d(2.0, 3.0))
    assert (result.x, result.y) == (pytest.approx(14.0), pytest.approx(5.0))


@pytest.mark.xfail(strict=True, reason="field_pose calls the broken field_translation")
def test_field_pose_flips_for_red():
    pose = FlipUtil(StubField(Alliance.RED)).field_pose(Pose2d(1.0, 1.0, Rotation2d(0.0)))
    assert (pose.x, pose.y) == (pytest.approx(15.0), pytest.approx(7.0))


def _layout(season: str, coordinates: FieldCoordinates) -> FieldLayout:
    tags = [FieldTag(1, Pose3d(2.0, 3.0, 0.5, Rotation3d()))]
    return FieldLayout("Test", LENGTH, WIDTH, tags=tags, season=season, game="G", coordinates=coordinates)


def test_update_layout_converts_pre_2027_to_2027():
    result = _update_layout(_layout("2026", FieldCoordinates.CENTER_RED_2027))
    assert result.season == "2027"
    assert result.coordinates is FieldCoordinates.CENTER_RED_2027
    pose = result.get_tag_pose(1)
    assert (pose.x, pose.y, pose.z) == (pytest.approx(6.0), pytest.approx(1.0), pytest.approx(0.5))


def test_update_layout_leaves_2027_and_other_conventions_alone():
    layout_2027 = _layout("2027", FieldCoordinates.CENTER_RED_2027)
    assert _update_layout(layout_2027) is layout_2027
    layout_blue = _layout("2026", FieldCoordinates.BLUE_ORIGIN_2026)
    assert _update_layout(layout_blue) is layout_blue


def test_update_layout_bad_season_returns_original():
    layout = _layout("", FieldCoordinates.CENTER_RED_2027)
    assert _update_layout(layout) is layout
