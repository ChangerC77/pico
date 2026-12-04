"""Read the pose formats saved by the PICO collector."""

import h5py
import numpy as np
from scipy.spatial.transform import Rotation

from pico_pose import HEADSET_FRAME, PREVIOUS_FRAMES, TRACKING_FRAME
from recording_files import DATA_DIR


def read_poses(file, name, count, *, allow_missing=False):
    dataset = file.get(name)
    if not isinstance(dataset, h5py.Dataset) or dataset.shape != (count, 7):
        raise ValueError(f"{name} 应有 {count} 行，每行 7 个位姿分量")
    values = np.asarray(dataset, dtype=float)
    valid = np.isfinite(values).all(axis=1) & (np.linalg.norm(values[:, 3:], axis=1) > 1e-8)
    if allow_missing:
        valid |= np.isnan(values).all(axis=1)
    if not valid.all():
        raise ValueError(f"{name} 第 {np.flatnonzero(~valid)[0] + 1} 帧位姿无效")
    frame = dataset.attrs.get("frame_id", "")
    return values, frame.decode() if isinstance(frame, bytes) else frame


def accumulate_motion(deltas, start_x):
    # The translation in row i is expressed in the previous controller's axes.
    result = np.empty_like(deltas)
    position = np.array([start_x, 0.0, 0.0])
    orientation = Rotation.identity()
    for i, (delta, turn) in enumerate(zip(deltas[:, :3], Rotation.from_quat(deltas[:, 3:]))):
        position += orientation.apply(delta)
        orientation = orientation * turn
        result[i, :3] = position
        result[i, 3:] = orientation.as_quat()
    return result


def load_recording(path):
    if path.suffix == ".partial":
        raise ValueError("录制尚未保存，请先按 B 完成录制")
    with h5py.File(path, "r") as file:
        stamps = file.get("timestamp_ns")
        if not isinstance(stamps, h5py.Dataset) or stamps.ndim != 1 or stamps.dtype.kind != "i":
            raise ValueError("缺少一维整数时间戳 timestamp_ns")
        stamps = stamps[:]
        if not len(stamps):
            raise ValueError("录制含 0 帧，没有可回放的位姿")
        if np.any(stamps[1:] < stamps[:-1]):
            raise ValueError("录制时间戳发生倒退")
        seconds = (stamps - stamps[0]) / 1e9
        poses = {}
        if any(f"{side}_tracking_pose" in file for side in PREVIOUS_FRAMES):
            for side in PREVIOUS_FRAMES:
                values, frame = read_poses(file, f"{side}_tracking_pose", len(stamps), allow_missing=True)
                if frame != TRACKING_FRAME:
                    raise ValueError(f"{side}_tracking_pose 的追踪坐标系无效")
                poses[side] = values
            if any(np.isfinite(p[:, 0]).any() for p in poses.values()):
                return seconds, poses, "PICO 追踪坐标系（米）"

        frames = {}
        for side in PREVIOUS_FRAMES:
            poses[side], frames[side] = read_poses(file, f"{side}_pose", len(stamps))

    if frames == PREVIOUS_FRAMES:
        for side, offset in (("left", -0.18), ("right", 0.18)):
            poses[side] = accumulate_motion(poses[side], offset)
        return seconds, poses, "帧间增量重建（米）　左右手的初始位置和朝向为示意"
    if frames["left"] == frames["right"] and frames["left"] in (TRACKING_FRAME, "pico_headset", HEADSET_FRAME):
        return seconds, poses, f"录制坐标系 {frames['left']}（米）"
    raise ValueError(f"无法识别位姿坐标系：{frames}")
