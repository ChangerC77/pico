"""Validate PICO poses and compute local rigid-body motion between samples."""

import numpy as np
from scipy.spatial.transform import Rotation


# Older publishers labeled tracking-space (absolute) poses "pico_headset".
HEADSET_FRAME = "pico_headset_local"
TRACKING_FRAME = "pico_tracking"
PREVIOUS_FRAMES = {"left": "pico_left_handle_previous", "right": "pico_right_handle_previous"}


def tracking_pose(values):
    pose = np.asarray(values, dtype=float)
    if pose.shape != (7,) or not np.isfinite(pose).all():
        raise ValueError("位姿需要七个有限数值")
    if np.linalg.norm(pose[3:]) < 1e-8:
        raise ValueError("无效的追踪四元数")
    return pose[:3].copy(), Rotation.from_quat(pose[3:])


def relative_pose(reference, current):
    """Compute inverse(T_world_reference) * T_world_current."""
    origin, reference_rotation = reference
    current_position, current_rotation = current
    world_to_reference = reference_rotation.inv()
    position = world_to_reference.apply(current_position - origin)
    orientation = (world_to_reference * current_rotation).as_quat()
    # q and -q describe the same rotation. Report the shorter incremental turn.
    if orientation[3] < 0:
        orientation = -orientation
    return position, orientation
