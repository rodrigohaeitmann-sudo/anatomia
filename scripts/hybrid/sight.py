"""From where a point of the model is seen: used to place the camera when a landmark or a structure is opened by its name
(build_landmark_cards.py). A depth map of what is shown is drawn for a ring of directions round the body; a point is seen
when nothing lies in front of it."""
from __future__ import annotations

import numpy as np

CELL = 3.0  # mm
IN_FRONT = 6.0  # mm that may lie before a point that is still on the surface
AZIMUTHS = np.radians(np.arange(0.0, 360.0, 22.5))
ELEVATIONS = np.radians([10.0, -15.0, 35.0])


def directions() -> np.ndarray:
    """Unit vectors from the model to the camera (viewer axes: y up, z to the front), level ones first."""
    return np.array([[np.sin(a) * np.cos(e), np.sin(e), np.cos(a) * np.cos(e)] for e in ELEVATIONS for a in AZIMUTHS])


class DepthMap:
    """What lies in front, cell by cell, as seen from a direction."""

    def __init__(self, points: np.ndarray, way: np.ndarray) -> None:
        right = np.cross([0.0, 1.0, 0.0], way)
        right /= np.linalg.norm(right)
        self.axes = np.stack([right, np.cross(way, right), way])
        seen = points @ self.axes.T
        self.lo = seen[:, :2].min(0) - 2 * CELL
        self.shape = np.ceil((seen[:, :2].max(0) + 2 * CELL - self.lo) / CELL).astype(int) + 1
        self.front = np.full(self.shape.prod(), -np.inf)
        np.maximum.at(self.front, self.cell(seen), seen[:, 2])

    def cell(self, seen: np.ndarray) -> np.ndarray:
        at = np.clip(((seen[:, :2] - self.lo) / CELL).astype(int), 0, self.shape - 1)
        return at[:, 0] * self.shape[1] + at[:, 1]

    def before(self, points: np.ndarray) -> np.ndarray:
        """How far in front of every point (mm) the nearest thing to the camera is."""
        seen = points @ self.axes.T
        return np.maximum(self.front[self.cell(seen)] - seen[:, 2], 0.0)

    def cells(self, points: np.ndarray) -> np.ndarray:
        return np.unique(self.cell(points @ self.axes.T))


def dense(points: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """Vertices, centres of the triangles and middles of their sides: no holes in the depth map."""
    corner = points[faces]
    return np.vstack([points, corner.mean(1), *(0.5 * (corner[:, i] + corner[:, (i + 1) % 3]) for i in range(3))])


def best_for_points(maps: list[DepthMap], ways: np.ndarray, points: np.ndarray, outwards: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For every point, the direction nearest to `outwards` from which it is seen (or least covered); mm in front of it there."""
    before = np.stack([m.before(points) for m in maps])
    cost = np.where(before > IN_FRONT, 1.5 + before / 100, 0.0) - (ways @ outwards.T) - 0.15 * (np.arange(len(ways)) < len(AZIMUTHS))[:, None]
    best = cost.argmin(0)
    return ways[best], before[best, np.arange(len(points))]


def best_for_patch(maps: list[DepthMap], ways: np.ndarray, points: np.ndarray) -> tuple[np.ndarray, float]:
    """The direction from which most of a surface is seen, and the share of it (of its outline there)."""
    best = (-1.0, ways[0], 0.0)
    for k, (m, way) in enumerate(zip(maps, ways)):
        seen = len(m.cells(points[m.before(points) < IN_FRONT])) if (m.before(points) < IN_FRONT).any() else 0
        whole = len(m.cells(points))
        score = seen + 0.05 * whole + (0.1 * seen if k < len(AZIMUTHS) else 0.0)
        if score > best[0]:
            best = (score, way, seen / whole)
    return best[1], best[2]
