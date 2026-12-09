"""Controller geometry shared by the live and recorded 3D views."""

from itertools import product

import numpy as np
from mpl_toolkits.mplot3d.art3d import Line3DCollection, Poly3DCollection


# Box dimensions are used only when a controller asset is unavailable.
DEVICES = (
    ("左手柄", "pico/left_handle/absolute_pose", "#007a76", (0.055, 0.13, 0.065), "left"),
    ("右手柄", "pico/right_handle/absolute_pose", "#bd640c", (0.055, 0.13, 0.065), "right"),
)
CORNERS = np.array(list(product((-0.5, 0.5), repeat=3)))
FACES = np.array([[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1],
                  [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]])
AXIS_COLORS = ["#da3e42", "#359348", "#2866d1"]
AXIS_TIPS = 0.14 * np.eye(3)


class DeviceGlyph:
    def __init__(self, axes, name, color, size, model=None):
        self.albedo = None
        if model is not None:
            self.vertices, self.faces, self.albedo = model
            a, b, c = self.vertices[self.faces].transpose(1, 0, 2)
            normals = np.cross(b - a, c - a)
            self.normals = normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
            # Keep the shallow buttons visible over the large faceplate triangles.
            self.body = Poly3DCollection([], linewidths=0, antialiased=False, zsort="max")
        else:
            self.vertices, self.faces = CORNERS * size, FACES
            self.body = Poly3DCollection([], facecolors=color, edgecolors=color, alpha=0.45)
        axes.add_collection3d(self.body)
        self.triad = Line3DCollection([], colors=AXIS_COLORS, linewidths=1.4)
        axes.add_collection3d(self.triad)
        self.label = axes.text(0, 0, 0, name, color=color, fontsize=11, weight="bold",
                               ha="center", clip_on=True)
        self.set_visible(False)

    def set_visible(self, visible):
        self.body.set_visible(visible)
        self.triad.set_visible(visible)
        self.label.set_visible(visible)

    def place(self, position, rotation):
        vertices = position + rotation.apply(self.vertices)
        self.body.set_verts(vertices[self.faces])
        if self.albedo is not None:
            local_light = rotation.inv().apply([0.36, 0.8, 0.48])
            shade = 0.79 + 0.21 * (self.normals @ local_light)
            self.body.set_facecolor(self.albedo * shade[:, None])
        tips = position + rotation.apply(AXIS_TIPS)
        self.triad.set_segments([(position, tip) for tip in tips])
        self.label.set_position_3d(position + [0, 0.10, 0])
        self.set_visible(True)

