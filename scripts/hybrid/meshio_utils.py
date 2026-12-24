"""Mesh loading and registration helpers for the hybrid torso pipeline.

Every loader returns (vertices float64[N,3], faces int64[M,3]) in the source
file's own coordinate frame. Registration helpers never alter a mesh's shape:
they only estimate rigid/similarity transforms between frames.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np
import trimesh
from scipy.spatial import cKDTree


def load_obj(path: Path) -> tuple[np.ndarray, np.ndarray]:
    """Vertices and triangles of an OBJ file (polygons are split into fans)."""
    lines = path.read_text(encoding="latin1").splitlines()
    verts = np.array(" ".join(line[2:] for line in lines if line.startswith("v ")).split(), dtype=np.float64)
    count = sum(line.startswith("v ") for line in lines)
    verts = verts.reshape(count, -1)[:, :3]
    corners = [[token.partition("/")[0] for token in line.split()[1:]] for line in lines if line.startswith("f ")]
    if all(len(c) == 3 for c in corners):
        faces = np.array(corners, dtype=np.int64).reshape(-1, 3)
    else:
        faces = np.array([(c[0], c[k], c[k + 1]) for c in corners for k in range(1, len(c) - 1)], dtype=np.int64).reshape(-1, 3)
    return verts, np.where(faces > 0, faces - 1, faces + count)


def load_stl(path: Path) -> tuple[np.ndarray, np.ndarray]:
    raw = path.read_bytes()
    count = struct.unpack("<I", raw[80:84])[0]
    dtype = np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")])
    tris = np.frombuffer(raw[84 : 84 + count * 50], dtype=dtype)["v"].reshape(-1, 3).astype(np.float64)
    faces = np.arange(len(tris)).reshape(-1, 3)
    return tris, faces


def load_za(extracted_dir: Path, name: str) -> tuple[np.ndarray, np.ndarray]:
    pos = np.fromfile(extracted_dir / f"{name}.pos.bin", dtype=np.float32).reshape(-1, 3).astype(np.float64)
    idx_path = extracted_dir / f"{name}.idx.bin"
    if idx_path.exists():
        faces = np.fromfile(idx_path, dtype=np.uint32).reshape(-1, 3).astype(np.int64)
    else:
        faces = np.arange(len(pos)).reshape(-1, 3)
    return pos, faces


def load_glb_meshes(path: Path) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Returns every mesh of a glTF scene in scene (world) coordinates, keyed by node name."""
    scene = trimesh.load(path, force="scene", process=False)
    out: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for node in scene.graph.nodes_geometry:
        transform, geom_name = scene.graph[node]
        mesh = scene.geometry[geom_name]
        verts = trimesh.transform_points(np.asarray(mesh.vertices, dtype=np.float64), transform)
        out[node] = (verts, np.asarray(mesh.faces, dtype=np.int64))
    return out


def weld(verts: np.ndarray, faces: np.ndarray) -> trimesh.Trimesh:
    mesh = trimesh.Trimesh(verts, faces, process=False)
    mesh.merge_vertices(digits_vertex=5)
    mesh.update_faces(mesh.nondegenerate_faces())
    mesh.remove_unreferenced_vertices()
    return mesh


def unique_edges(tri: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Edges of a triangle mesh (sorted pairs of vertices, each once) and, per triangle, the index of its edges ab, bc, ca."""
    directed = np.asarray(tri)[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    edges, inverse = np.unique(np.sort(directed, 1), axis=0, return_inverse=True)
    return edges, inverse.reshape(-1, 3)


def halve_edges(tri: np.ndarray, of_tri: np.ndarray, marked: np.ndarray, size: np.ndarray, first: int) -> tuple[np.ndarray, np.ndarray]:
    """The triangles once every marked edge is halved, and the triangle each one comes from. The mesh stays conforming:
    the two triangles of an edge are split at the same vertex. `first` is the index of the middle of the first marked
    edge (the others follow in the order of the edges); `size`: how long each edge is (the longer of two is cut first)."""
    tri = np.asarray(tri)
    middle = np.full(len(marked), -1)
    middle[marked] = first + np.arange(int(marked.sum()))
    m, length = middle[of_tri], size[of_tri]
    count = (m >= 0).sum(1)
    rows = np.arange(len(tri))
    out, parent = [tri[count == 0]], [rows[count == 0]]

    def turned(which: np.ndarray, start: np.ndarray):
        """Corners a, b, c and middles of ab, bc, ca, starting from the corner `start`."""
        k = (start[:, None] + np.arange(3)) % 3
        return *np.take_along_axis(tri[which], k, 1).T, *np.take_along_axis(m[which], k, 1).T, np.take_along_axis(length[which], k, 1)

    def add(which: np.ndarray, *faces) -> None:
        for face in faces:
            out.append(np.stack(face, 1))
            parent.append(which)

    one = rows[count == 1]
    if len(one):
        a, b, c, ab, _, _, _ = turned(one, np.argmax(m[one] >= 0, 1))
        add(one, (a, ab, c), (ab, b, c))
    two = rows[count == 2]
    if len(two):
        a, b, c, ab, bc, _, long = turned(two, (np.argmax(m[two] < 0, 1) + 1) % 3)  # ca is the edge that stays whole
        add(two, (ab, b, bc))
        first_ab = long[:, 0] >= long[:, 1]
        add(two[first_ab], (a[first_ab], ab[first_ab], c[first_ab]), (ab[first_ab], bc[first_ab], c[first_ab]))
        rest = ~first_ab
        add(two[rest], (a[rest], ab[rest], bc[rest]), (a[rest], bc[rest], c[rest]))
    three = rows[count == 3]
    if len(three):
        a, b, c, ab, bc, ca, _ = turned(three, np.zeros(len(three), int))
        add(three, (a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))
    return np.vstack(out), np.concatenate(parent)


def apply(transform: np.ndarray, points: np.ndarray) -> np.ndarray:
    return points @ transform[:3, :3].T + transform[:3, 3]


def similarity_umeyama(src: np.ndarray, dst: np.ndarray, with_scale: bool = True) -> np.ndarray:
    mu_s, mu_d = src.mean(0), dst.mean(0)
    xs, xd = src - mu_s, dst - mu_d
    cov = xd.T @ xs / len(src)
    u, s, vt = np.linalg.svd(cov)
    d = np.eye(3)
    if np.linalg.det(u @ vt) < 0:
        d[2, 2] = -1
    rot = u @ d @ vt
    scale = (s * np.diag(d)).sum() / xs.var(0).sum() if with_scale else 1.0
    out = np.eye(4)
    out[:3, :3] = scale * rot
    out[:3, 3] = mu_d - scale * rot @ mu_s
    return out


def icp(src: np.ndarray, dst: np.ndarray, init: np.ndarray, iterations: int = 60, trim: float = 0.8, with_scale: bool = True) -> tuple[np.ndarray, float]:
    """Trimmed point-to-point ICP (similarity). Returns transform and RMS of kept pairs."""
    tree = cKDTree(dst)
    transform = init.copy()
    rms = np.inf
    for _ in range(iterations):
        moved = apply(transform, src)
        dist, idx = tree.query(moved)
        keep = dist <= np.quantile(dist, trim)
        step = similarity_umeyama(moved[keep], dst[idx[keep]], with_scale)
        transform = step @ transform
        new_rms = float(np.sqrt((dist[keep] ** 2).mean()))
        if abs(rms - new_rms) < 1e-7:
            break
        rms = new_rms
    return transform, rms


def sample_surface(verts: np.ndarray, faces: np.ndarray, count: int, seed: int = 0) -> np.ndarray:
    mesh = trimesh.Trimesh(verts, faces, process=False)
    points, _ = trimesh.sample.sample_surface(mesh, count, seed=seed)
    return np.asarray(points)


def dump_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
