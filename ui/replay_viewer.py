"""Play recorded left and right controller poses together on a timestamped timeline."""

from time import monotonic

import numpy as np
from matplotlib import pyplot as plt
from matplotlib.widgets import Slider
from scipy.spatial.transform import Rotation

from .controller_model import load_controller
from .pose_glyph import DEVICES, DeviceGlyph


class ReplayViewer:
    def __init__(self, filename, seconds, poses, caption):
        self.seconds = seconds
        self.poses = poses
        self.index = -1
        self.playing = len(seconds) > 1
        self.started_at = None
        plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Noto Sans CJK JP", "DejaVu Sans"]
        self.figure = plt.figure(figsize=(8.6, 7))
        self.figure.canvas.manager.set_window_title(f"PICO 录制回放 · {filename}")
        self.figure.subplots_adjust(left=0.04, right=0.96, top=0.86, bottom=0.17)
        self.figure.text(0.06, 0.95, filename, fontsize=13, weight="bold")
        self.figure.text(0.06, 0.90, caption, fontsize=10)
        self.status = self.figure.text(0.06, 0.035, "", fontsize=10)
        self.axes = self.figure.add_subplot(111, projection="3d")
        self.axes.set(xlabel="X (m)", ylabel="Y (m)", zlabel="Z (m)")
        self.axes.set_box_aspect((1, 1, 1))
        self.axes.view_init(elev=20, azim=145, vertical_axis="y")
        points = np.concatenate([track[:, :3] for track in poses.values()])
        low, high = np.nanmin(points, axis=0), np.nanmax(points, axis=0)
        center = (low + high) / 2
        radius = max(0.32, (high - low).max() / 2 + 0.18)
        x, y, z = zip(center - radius, center + radius)
        self.axes.set(xlim=x, ylim=y, zlim=z)

        self.glyphs = {}
        for name, _, color, size, side in DEVICES:
            try:
                model = load_controller(side)
            except (ImportError, OSError, ValueError) as error:
                print(f"{name}使用方框显示：{error}", flush=True)
                model = None
            self.glyphs[side] = DeviceGlyph(self.axes, name, color, size, model)

        self.slider = None
        if len(seconds) > 1:
            track = self.figure.add_axes([0.13, 0.09, 0.73, 0.035])
            self.slider = Slider(track, "帧", 1, len(seconds), valinit=1, valstep=1, valfmt="%d")
            self.slider.drawon = False
            self.slider.on_changed(self.seek)
        self.figure.canvas.mpl_connect("key_press_event", self.on_key)
        self.timer = self.figure.canvas.new_timer(interval=30)
        self.timer.add_callback(self.tick)
        self.figure.canvas.mpl_connect("close_event", lambda event: self.timer.stop())
        self.show_frame(0)
        if self.playing:
            self.timer.start()

    def show_frame(self, index):
        self.index = index
        missing = []
        for side, glyph in self.glyphs.items():
            pose = self.poses[side][index]
            if np.isfinite(pose[0]):
                glyph.place(pose[:3], Rotation.from_quat(pose[3:]))
            else:
                glyph.set_visible(False)
                missing.append("左手" if side == "left" else "右手")
        if self.slider is not None and self.slider.val != index + 1:
            self.slider.eventson = False
            self.slider.set_val(index + 1)
            self.slider.eventson = True
        if len(self.seconds) == 1:
            control = "仅一帧"
        elif self.playing:
            control = "空格暂停"
        elif index == len(self.seconds) - 1:
            control = "已播完，空格重播"
        else:
            control = "已暂停，空格继续"
        status = f"{self.seconds[index]:.2f} / {self.seconds[-1]:.2f} 秒　·　第 {index + 1}/{len(self.seconds)} 帧　·　{control}"
        if missing:
            status += "　缺少追踪位姿：" + "、".join(missing)
        self.status.set_text(status)
        self.figure.canvas.draw_idle()

    def seek(self, frame):
        index = int(frame) - 1
        self.started_at = monotonic() - self.seconds[index]
        self.show_frame(index)

    def on_key(self, event):
        if event.key != " " or len(self.seconds) == 1:
            return
        self.playing = not self.playing
        if self.playing:
            self.seek(1 if self.index == len(self.seconds) - 1 else self.index + 1)
            self.timer.start()
        else:
            self.timer.stop()
            self.show_frame(self.index)

    def tick(self):
        now = monotonic()
        if self.started_at is None:
            self.started_at = now
        index = self.seconds.searchsorted(now - self.started_at, side="right") - 1
        if index == len(self.seconds) - 1:
            self.playing = False
            self.timer.stop()
        if index != self.index or not self.playing:
            self.show_frame(index)
