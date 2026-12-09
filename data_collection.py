"""Record both controllers' frame-to-frame motion and tracking poses. A starts, B saves."""

from collections import deque
from functools import partial
from math import isfinite
from pathlib import Path
from time import monotonic

import h5py
import rclpy
from geometry_msgs.msg import PoseStamped
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from sensor_msgs.msg import Joy

from pico_pose import PREVIOUS_FRAMES, TRACKING_FRAME
from recording_files import DATA_DIR, reserve_recording

QUEUE_SIZE = 64
PAIR_WAIT_SECONDS = 0.25
BATCH_SIZE = 50


def stamp_ns(msg):
    stamp = msg.header.stamp
    return stamp.sec * 1_000_000_000 + stamp.nanosec


def pose_values(msg):
    position = msg.pose.position
    q = msg.pose.orientation
    values = (position.x, position.y, position.z, q.x, q.y, q.z, q.w)
    if all(map(isfinite, values)) and any(values[3:]):
        return values
    return None


class Recording:
    def __init__(self, directory):
        self.path, self.partial_path = reserve_recording(directory)
        self.file = None
        try:
            self.file = h5py.File(self.partial_path, "w")
            self.file.create_dataset("timestamp_ns", (0,), maxshape=(None,),
                                     chunks=(BATCH_SIZE,), dtype="i8")
            self.file["timestamp_ns"].attrs["source"] = "ROS header.stamp"
            for side, frame_id in PREVIOUS_FRAMES.items():
                for suffix, frame in (("pose", frame_id), ("tracking_pose", TRACKING_FRAME)):
                    dataset = self.file.create_dataset(f"{side}_{suffix}", (0, 7), maxshape=(None, 7),
                                                       chunks=(BATCH_SIZE, 7), dtype="f8")
                    dataset.attrs["columns"] = "x,y,z,qx,qy,qz,qw"
                    dataset.attrs["frame_id"] = frame
                    dataset.attrs["position_unit"] = "m"
                self.file[f"{side}_pose"].attrs["transform"] = "inverse(T_previous) @ T_current"
        except Exception:
            if self.file is not None:
                self.file.close()
            self.partial_path.unlink()
            raise
        self.buffer = []
        self.written = 0
        self.skipped = 0

    def append(self, stamp, left, right, left_tracking=None, right_tracking=None):
        if (left is None or right is None or left.header.frame_id != PREVIOUS_FRAMES["left"]
                or right.header.frame_id != PREVIOUS_FRAMES["right"]):
            self.skipped += 1
            return
        left_values, right_values = pose_values(left), pose_values(right)
        if left_values is None or right_values is None:
            self.skipped += 1
            return
        tracking = []
        for msg in (left_tracking, right_tracking):
            values = pose_values(msg) if msg is not None and msg.header.frame_id == TRACKING_FRAME else None
            tracking.append(values or (float("nan"),) * 7)
        self.buffer.append((stamp, left_values, right_values, *tracking))
        if len(self.buffer) >= BATCH_SIZE:
            self.flush()

    def flush(self):
        if not self.buffer:
            return
        end = self.written + len(self.buffer)
        columns = zip(*self.buffer)
        names = ("timestamp_ns", "left_pose", "right_pose", "left_tracking_pose", "right_tracking_pose")
        for name, values in zip(names, columns):
            dataset = self.file[name]
            dataset.resize(end, axis=0)
            dataset[self.written:end] = values
        self.file.flush()
        self.written = end
        self.buffer.clear()

    def finish(self):
        try:
            self.flush()
            self.file.attrs["skipped_frames"] = self.skipped
        finally:
            self.file.close()
        self.path.hardlink_to(self.partial_path)
        self.partial_path.unlink()


class DataCollector(Node):
    def __init__(self):
        super().__init__("pico_data_collection")
        output = self.declare_parameter("output_dir", str(DATA_DIR)).value
        self.directory = Path(output).expanduser().resolve()
        self.recording = None
        self.previous_buttons = (False, False)
        self.pose_caches = {}
        self.button_frames = deque()
        for side in PREVIOUS_FRAMES:
            for topic, key in (("relative_pose", side), ("absolute_pose", f"{side}_tracking")):
                cache = self.pose_caches[key] = {}
                self.create_subscription(PoseStamped, f"pico/{side}_handle/{topic}",
                                         partial(self.on_pose, cache), QUEUE_SIZE)
        self.create_subscription(Joy, "pico/right_handle/joy", self.on_buttons, QUEUE_SIZE)
        self.create_timer(0.05, self.process_frames)
        self.get_logger().info(f"等待右手柄 A 开始录制，B 停止保存。输出目录 {self.directory}")

    def on_pose(self, cache, msg):
        cache[stamp_ns(msg)] = msg
        if len(cache) > QUEUE_SIZE:
            del cache[next(iter(cache))]
        self.process_frames()

    def on_buttons(self, msg):
        if len(msg.buttons) < 2:
            return
        a, b = bool(msg.buttons[0]), bool(msg.buttons[1])
        self.button_frames.append((stamp_ns(msg), a, b, monotonic() + PAIR_WAIT_SECONDS))
        self.process_frames()

    def process_frames(self, force=False):
        # The pose and button topics share a publisher stamp but can arrive in any order.
        # Process buttons in order even if one controller never supplies its pose.
        while self.button_frames:
            stamp, a, b, deadline = self.button_frames[0]
            complete = all(stamp in cache for cache in self.pose_caches.values())
            if not complete and not force:
                if len(self.button_frames) < QUEUE_SIZE and monotonic() < deadline:
                    break
            self.button_frames.popleft()
            poses = {key: cache.pop(stamp, None) for key, cache in self.pose_caches.items()}
            prev_a, prev_b = self.previous_buttons
            self.previous_buttons = (a, b)
            if b and not prev_b:
                self.stop_recording()
            elif a and not prev_a and not b and self.recording is None:
                self.recording = Recording(self.directory)
                self.get_logger().info(f"开始录制 {self.recording.path}")
            if self.recording is not None:
                self.recording.append(stamp, **poses)

    def stop_recording(self):
        if self.recording is None:
            return
        recording = self.recording
        self.recording = None
        recording.finish()
        print(f"已保存 {recording.path}，共 {recording.written} 帧，跳过 {recording.skipped} 帧。",
              flush=True)


def main(args=None):
    rclpy.init(args=args)
    node = DataCollector()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        try:
            node.process_frames(force=True)
            node.stop_recording()
        finally:
            node.destroy_node()
            rclpy.try_shutdown()


if __name__ == "__main__":
    main()
