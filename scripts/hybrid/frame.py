"""The two frames of the hybrid model.

Source frame (BodyParts3D): millimetres, +x = left, -y = anterior, +z = cranial. The body is upright and symmetric about
x = 0 within 4 mm (sternum and spinous processes).
Viewer frame (the GLB): y up, z anterior; the assembly is reflected as one body, so the source left side is shown as the
right side, at negative x. `VIEW_SCALE` units per millimetre.

The axes of the viewer frame are those of the body: the reflection and the exchange of axes, a uniform scale and a
translation, nothing else. (Until December 2026 the frame came from the similarity fitted between Z-Anatomy and
BodyParts3D, turned 2.65 degrees from the body: sternum and spine looked up to 14 mm off the midline.) The translation
keeps the centre of the trunk where that frame had it, so the camera presets still frame the same regions.
"""
from __future__ import annotations

import numpy as np

VIEW_SCALE = 0.006953
CENTRE = np.array([0.0, -100.0, 1180.0])  # a point on the axis of the trunk at the height of the nipples (source frame)
CENTRE_VIEW = np.array([0.29039, -0.04983, -0.21845])  # where the viewer shows it


def to_view(points: np.ndarray) -> np.ndarray:
    p = np.asarray(points, float) - CENTRE
    return np.stack([-p[..., 0], p[..., 2], -p[..., 1]], -1) * VIEW_SCALE + CENTRE_VIEW


def from_view(points: np.ndarray) -> np.ndarray:
    q = (np.asarray(points, float) - CENTRE_VIEW) / VIEW_SCALE
    return np.stack([-q[..., 0], -q[..., 2], q[..., 1]], -1) + CENTRE
