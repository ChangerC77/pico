"""Display both controllers at measured poses in the same PICO tracking space."""

from functools import partial
from threading import Event, Lock, Thread
from time import monotonic

import matplotlib
import numpy as np
import rclpy
from geometry_msgs.msg import PoseStamped
from rclpy.executors import ExternalShutdownException, SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data

from pico_pose import TRACKING_FRAME, tracking_pose
from .controller_model import load_controller
from .pose_glyph import DEVICES, DeviceGlyph

matplotlib.use("Qt5Agg")
from matplotlib import pyplot as plt


POSE_TIMEOUT = 1.0


def unpack_pose(msg):
    if msg.header.frame_id != TRACKING_FRAME:
        raise ValueError("坐标系不匹配")
    p, q = msg.pose.position, msg.pose.orientation
    return tracking_pose((p.x, p.y, p.z, q.x, q.y, q.z, q.w))


class PoseViewer(Node):
    def __init__(self):
        super().__init__("pico_pose_viewer")
        plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Noto Sans CJK JP", "DejaVu Sans"]
        self.figure = plt.figure(figsize=(8.4, 6.6))
        self.figure.canvas.manager.set_window_title("PICO 三维位姿")
        self.figure.subplots_adjust(left=0.04, right=0.95, top=0.86, bottom=0.10)
        self.figure.text(0.06, 0.93, "左右手柄位姿", fontsize=18, weight="bold")
        self.status = self.figure.text(0.06, 0.04, "", fontsize=10, color="#435060")

        self.axes = self.figure.add_subplot(111, projection="3d")
        self.axes.set(xlabel="X (m)", ylabel="Y (m)", zlabel="Z (m)")
        self.axes.set_box_aspect((1, 1, 1))
        self.axes.view_init(elev=20, azim=145, vertical_axis="y")
        self.center = np.zeros(3)
        self.radius = 0.32

        self.glyphs = {}
        self.sample_lock = Lock()
        self.latest = {}
        self.rejected = {}
        missing_models = []
        for name, topic, color, size, side in DEVICES:
            model = None
            try:
                model = load_controller(side)
            except (OSError, ImportError, ValueError) as error:
                self.get_logger().warning(f"{name}模型加载失败：{error}")
                missing_models.append(name)
            self.glyphs[name] = DeviceGlyph(self.axes, name, color, size, model)
            self.create_subscription(PoseStamped, topic, partial(self.on_pose, name), qos_profile_sensor_data)

        self.set_bounds()
        caption = "PICO 追踪坐标系（米）　手柄局部轴：X 红　Y 绿　Z 蓝"
        if missing_models:
            caption += "　方框代替缺失模型：" + "、".join(missing_models)
        self.figure.text(0.06, 0.88, caption, fontsize=10)
        self.drawn = {}
        self.status.set_text("等待左右手柄位姿…")
        self.timer = self.figure.canvas.new_timer(interval=40)
        self.timer.add_callback(self.update_view)
        self.timer.start()

    def set_bounds(self):
        x, y, z = ((v - self.radius, v + self.radius) for v in self.center)
        self.axes.set(xlim=x, ylim=y, zlim=z)

    def on_pose(self, name, msg):
        received = monotonic()
        try:
            position, rotation = unpack_pose(msg)
        except ValueError as error:
            with self.sample_lock:
                self.rejected[name] = (received, str(error))
            return
        with self.sample_lock:
            self.latest[name] = (received, position, rotation)
            self.rejected.pop(name, None)

    def receive_poses(self, stop):
        executor = SingleThreadedExecutor(context=self.context)
        executor.add_node(self)
        try:
            while not stop.is_set() and self.context.ok():
                executor.spin_once(timeout_sec=0.1)
        except ExternalShutdownException:
            pass
        finally:
            executor.shutdown()

    def update_view(self):
        if not self.context.ok():
            plt.close(self.figure)
            return

        with self.sample_lock:
            now = monotonic()
            live = {name: s for name, s in self.latest.items() if now - s[0] < POSE_TIMEOUT}
            problems = {name: reason for name, (t, reason) in self.rejected.items()
                        if now - t < POSE_TIMEOUT}
        missing = [f"{name}：{problems.get(name, '等待数据')}" for name in self.glyphs if name not in live]
        status = "　".join(missing) if missing else "已收到左右手柄位姿"
        stamps = {name: sample[0] for name, sample in live.items()}
        if stamps == self.drawn and status == self.status.get_text():
            return
        for name, glyph in self.glyphs.items():
            if name in live:
                _, position, rotation = live[name]
                glyph.place(position, rotation)
            else:
                glyph.set_visible(False)
        if live:
            points = np.array([sample[1] for sample in live.values()])
            if not self.drawn or np.max(np.abs(points - self.center)) > self.radius - 0.15:
                self.center = (points.min(axis=0) + points.max(axis=0)) / 2
                self.radius = max(0.32, np.ptp(points, axis=0).max() / 2 + 0.18)
                self.set_bounds()
        self.status.set_text(status)
        self.drawn = stamps
        self.figure.canvas.draw_idle()


def main(args=None):
    rclpy.init(args=args)
    viewer = PoseViewer()
    stop = Event()
    receiver = Thread(target=viewer.receive_poses, args=(stop,), name="pico-pose-receiver")
    receiver.start()
    try:
        plt.show()
    except KeyboardInterrupt:
        pass
    finally:
        viewer.timer.stop()
        stop.set()
        receiver.join()
        viewer.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
