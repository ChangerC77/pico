"""Schematic PICO 4 Ultra mesh, centered at the eye midpoint with -Z forward."""

import numpy as np
from matplotlib.colors import to_rgb


def _profile(count, exponent):
    angle = np.arange(count) * (2 * np.pi / count)
    xy = np.array([np.cos(angle), np.sin(angle)])
    return np.sign(xy) * np.abs(xy) ** exponent


def headset_model():
    """Return the local vertices in metres, triangle indices and face colors."""
    vertices, faces, colors = [], [], []

    def loft(rings, color):
        # Each closed cross section runs counterclockwise along the sweep.
        base = len(vertices)
        rings = np.asarray(rings)
        layers, count, _ = rings.shape
        vertices.extend(rings.reshape(-1, 3))
        first_face = len(faces)
        for layer in range(layers - 1):
            for j in range(count):
                a = base + layer * count + j
                b = base + layer * count + (j + 1) % count
                faces.extend([(a, b, b + count), (a, b + count, a + count)])
        for layer, reverse in [(0, True), (layers - 1, False)]:
            center = len(vertices)
            vertices.append(rings[layer].mean(axis=0))
            for j in range(count):
                a = base + layer * count + j
                b = base + layer * count + (j + 1) % count
                faces.append((center, b, a) if reverse else (center, a, b))
        colors.extend([to_rgb(color)] * (len(faces) - first_face))

    def housing(sections, color, offset=(0, 0), curve=0, count=24, exponent=0.65):
        x, y = _profile(count, exponent)
        rings = [np.column_stack((offset[0] + rx*x, offset[1] + ry*y, z + curve*x*x))
                 for z, rx, ry in sections]
        loft(rings, color)

    # Dimensions are approximate millimetres relative to the tracking origin.
    housing([(-65, 77, 36), (-60, 84, 41), (-41, 87, 45), (-21, 82, 40)],
            "#e6e7e8", curve=13)
    housing([(-70, 67, 30), (-67, 76, 35), (-64, 78, 36)], "#78818c", curve=13)
    housing([(-71, 30, 7), (-69, 32, 8)], "#454e59", offset=(0, -3), curve=2)
    for x in (-22, 22):
        housing([(-72, 4, 4), (-70, 4.5, 4.5)], "#152836", offset=(x, -3), count=12, exponent=1)
    housing([(-25, 82, 39), (-15, 80, 40), (-8, 75, 36)], "#3e4248", curve=12)
    for x in (-32, 32):
        housing([(-9, 27, 27), (-5, 24, 24)], "#273844", offset=(x, 0), count=16)

    # Continuous side band from one temple around the back to the other.
    u, v = _profile(8, 0.45)
    side_band = []
    for t in np.linspace(-2.0, 2.0, 23):
        x, z = 89 * np.sin(t), 38 + 111 * np.cos(t)
        dx, dz = 89 * np.cos(t), -111 * np.sin(t)
        length = np.hypot(dx, dz)
        side_band.append(np.column_stack((x + 3*u*dz/length, 10 + 8*v, z - 3*u*dx/length)))
    loft(side_band, "#d9dcdf")
    housing([(128, 55, 21), (143, 61, 27), (153, 53, 23)], "#50565d", offset=(0, 9))

    # The top strap arches from the visor to the rear pad.
    top_band = []
    for t in np.linspace(0, np.pi, 15):
        y, z = 23 + 78 * np.sin(t), 49 - 90 * np.cos(t)
        dy, dz = 78 * np.cos(t), 90 * np.sin(t)
        length = np.hypot(dy, dz)
        top_band.append(np.column_stack((10*u, y + 2*v*dz/length, z - 2*v*dy/length)))
    loft(top_band, "#93979c")
    return np.asarray(vertices) * 0.001, np.asarray(faces), np.asarray(colors)
