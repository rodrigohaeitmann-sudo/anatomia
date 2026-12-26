/**
 * The skin as one surface, for the tools that palpate, measure and draw on it (docs/plano-revisao-modelos.md, phase 4).
 *
 * The app draws it in parts: the trunk, the arms, the faces of the axilla and, in the steps of an operation, the skin of
 * the operated area in its pieces. Here the parts are put together where they are at the moment: borders that run along
 * each other become one, so that a way along the skin goes from one part to the next as it does on the body, and stops
 * at an open wound.
 */
import { SurfaceMesh, type SurfaceSpot, type Vec3 } from "@/lib/surfaceMesh";

/**
 * A part of the skin: its vertices (mm) and triangles; `window` > 0 inside an opening of the part, which ends where it is
 * 0; `inward`: its triangles look into the body, and are turned to look out as those of the other parts.
 */
export type SkinSheet = { positions: Float32Array; index: ArrayLike<number>; window?: ArrayLike<number> | null; inward?: boolean };

export type JoinedSkin = {
  surface: SurfaceMesh;
  /** for every triangle of the surface: the part it comes from, and which triangle of that part */
  sheet: Uint16Array;
  source: Uint32Array;
  /** length of the borders that were sewn to another, and of those that stay open (mm) */
  sewnMm: number;
  openMm: number;
};

/** vertices of two borders nearer than this are the same one (mm): more would fold the smallest triangles of the steps on each other */
const SAME = 0.01;
/** borders that run along each other up to this far apart are sewn: the skin of a step overlaps that of the trunk by 1.5 mm */
const NEAR = 2.6;
/** cosine from which on two borders count as running against each other */
const AGAINST = -0.3;
/** a gap of up to so many edges, this long all round (mm), is left by the sewing and not by the skin */
const GAP_EDGES = 8;
const GAP_MM = 20;

const apart = (a: Vec3, b: Vec3) => Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);

/** Half-edges (3 · triangle + corner: from that corner to the next) that belong to one triangle only. */
function openEdges(corners: ArrayLike<number>, vertices: number): number[] {
  const total = corners.length;
  const room = new Uint32Array(vertices + 1);
  const next = (h: number) => (h % 3 === 2 ? h - 2 : h + 1);
  for (let h = 0; h < total; h++) room[Math.min(corners[h], corners[next(h)]) + 1]++;
  for (let v = 0; v < vertices; v++) room[v + 1] += room[v];
  const other = new Uint32Array(total);
  const half = new Uint32Array(total);
  const shared = new Uint8Array(total);
  const used = new Uint32Array(vertices);
  for (let h = 0; h < total; h++) {
    const [i, j] = [corners[h], corners[next(h)]];
    const [a, b] = i < j ? [i, j] : [j, i];
    let q = room[a];
    const end = q + used[a];
    while (q < end && other[q] !== b) q++;
    if (q < end) shared[q] = 1;
    else {
      other[q] = b;
      half[q] = h;
      used[a]++;
    }
  }
  const out: number[] = [];
  for (let v = 0; v < vertices; v++) for (let q = room[v]; q < room[v] + used[v]; q++) if (!shared[q]) out.push(half[q]);
  return out;
}

/**
 * Makes the skin round the vertices of the borders one sheet everywhere: where welding laid more than two triangles on an
 * edge, those that go on flattest stay together, and parts that touch in a vertex only get one each. Returns the copies.
 */
function parted(corners: number[], total: number, where: (v: number) => Vec3, onBorder: Iterable<number>): number[] {
  const touched = new Uint8Array(total);
  for (const v of onBorder) touched[v] = 1;
  const next = (h: number) => (h % 3 === 2 ? h - 2 : h + 1);
  const near: number[] = [];
  const edges = new Map<number, number[]>();
  for (let h = 0; h < corners.length; h++) {
    const [a, b] = [corners[h], corners[next(h)]];
    if (touched[a]) near.push(h);
    if (!touched[a] && !touched[b]) continue;
    const key = a < b ? a * total + b : b * total + a;
    const list = edges.get(key);
    if (list) list.push(h);
    else edges.set(key, [h]);
  }
  // the corners (3 · triangle + corner) at a vertex hang together over the edges their triangles share
  const parent = new Map<number, number>();
  const rootOf = (c: number) => {
    let root = c;
    for (let up = parent.get(root); up !== undefined; up = parent.get(root)) root = up;
    if (root !== c) parent.set(c, root);
    return root;
  };
  const join = (a: number, b: number) => {
    const [x, y] = [rootOf(a), rootOf(b)];
    if (x !== y) parent.set(y, x);
  };
  const normalOf = (h: number): Vec3 => {
    const f = h - (h % 3);
    const [a, b, c] = [where(corners[f]), where(corners[f + 1]), where(corners[f + 2])];
    const n = cross([b[0] - a[0], b[1] - a[1], b[2] - a[2]], [c[0] - a[0], c[1] - a[1], c[2] - a[2]]);
    const size = Math.hypot(...n) || 1;
    return [n[0] / size, n[1] / size, n[2] / size];
  };
  const pair = (h: number, g: number) => {
    const against = corners[h] === corners[next(g)];
    join(h, against ? next(g) : g);
    join(next(h), against ? g : next(g));
  };
  for (const list of edges.values()) {
    if (list.length === 2) pair(list[0], list[1]);
    if (list.length < 3) continue;
    const normals = list.map(normalOf);
    const options = list.flatMap((h, i) => list.slice(i + 1).map((g, k) => ({ i, j: i + 1 + k, fit: dot(normals[i], normals[i + 1 + k]) - (corners[h] === corners[g] ? 4 : 0) })));
    const taken = new Set<number>();
    for (const { i, j } of options.sort((x, y) => y.fit - x.fit)) {
      if (taken.has(i) || taken.has(j)) continue;
      taken.add(i).add(j);
      pair(list[i], list[j]);
    }
  }
  const copies: number[] = [];
  const kept = new Map<number, number>();
  const own = new Map<number, number>();
  const now = near.map((c): [number, number] => {
    const [v, root] = [corners[c], rootOf(c)];
    if (!kept.has(v)) kept.set(v, root);
    if (kept.get(v) === root) return [c, v];
    if (!own.has(root)) {
      own.set(root, total + copies.length);
      copies.push(v);
    }
    return [c, own.get(root)!];
  });
  for (const [c, v] of now) corners[c] = v;
  return copies;
}

/** Things kept by the cell of space they are in. */
class Grid {
  private cells = new Map<number, number[]>();
  constructor(size: number) {
    this.size = size;
  }
  private size: number;
  private key(x: number, y: number, z: number) {
    return ((x + 4096) * 8192 + y + 4096) * 8192 + z + 4096;
  }
  /** Puts an item into every cell of the box. */
  add(item: number, lo: ArrayLike<number>, hi: ArrayLike<number>) {
    const { size } = this;
    for (let x = Math.floor(lo[0] / size); x <= Math.floor(hi[0] / size); x++)
      for (let y = Math.floor(lo[1] / size); y <= Math.floor(hi[1] / size); y++)
        for (let z = Math.floor(lo[2] / size); z <= Math.floor(hi[2] / size); z++) {
          const key = this.key(x, y, z);
          const list = this.cells.get(key);
          if (list) list.push(item);
          else this.cells.set(key, [item]);
        }
  }
  at(p: ArrayLike<number>): readonly number[] {
    return this.cells.get(this.key(Math.floor(p[0] / this.size), Math.floor(p[1] / this.size), Math.floor(p[2] / this.size))) ?? [];
  }
}

export function joinSkin(sheets: SkinSheet[]): JoinedSkin {
  // ---- vertices and triangles of all the parts, cut at their openings
  const first: number[] = [];
  let total = 0;
  for (const { positions } of sheets) {
    first.push(total);
    total += positions.length / 3;
  }
  const own = total;
  const added: number[] = [];
  const corners: number[] = [];
  const sheet: number[] = [];
  const source: number[] = [];
  sheets.forEach(({ positions: p, index, window: w, inward }, s) => {
    const base = first[s];
    const count = p.length / 3;
    const cuts = new Map<number, number>();
    const cut = (i: number, j: number) => {
      const [a, b] = i < j ? [i, j] : [j, i];
      const key = a * count + b;
      let at = cuts.get(key);
      if (at === undefined) {
        const t = w![a] / (w![a] - w![b]);
        for (let c = 0; c < 3; c++) added.push(p[3 * a + c] + t * (p[3 * b + c] - p[3 * a + c]));
        at = own + added.length / 3 - 1;
        cuts.set(key, at);
      }
      return at;
    };
    for (let f = 0; f < index.length; f += 3) {
      const outline: number[] = [];
      for (let side = 0; side < 3; side++) {
        const [k, m] = inward ? [(3 - side) % 3, 2 - side] : [side, (side + 1) % 3];
        const [i, j] = [index[f + k], index[f + m]];
        const [out, outNext] = [!w || w[i] <= 0, !w || w[j] <= 0];
        if (out) outline.push(base + i);
        if (out !== outNext) outline.push(cut(i, j));
      }
      for (let k = 2; k < outline.length; k++) {
        corners.push(outline[0], outline[k - 1], outline[k]);
        sheet.push(s);
        source.push(f / 3);
      }
    }
  });
  total = own + added.length / 3;
  const points = new Float32Array(total * 3);
  sheets.forEach(({ positions }, s) => points.set(positions, 3 * first[s]));
  points.set(added, 3 * own);
  const where = (v: number): Vec3 => [points[3 * v], points[3 * v + 1], points[3 * v + 2]];

  // ---- the same vertex drawn by two parts
  const next = (h: number) => (h % 3 === 2 ? h - 2 : h + 1);
  let borders = openEdges(corners, total);
  const grid = new Grid(2 * NEAR);
  const into = new Map<number, number>();
  for (const h of borders) {
    for (const v of [corners[h], corners[next(h)]]) {
      if (into.has(v)) continue;
      const at = where(v);
      const twin = grid.at(at).find((u) => Math.hypot(points[3 * u] - at[0], points[3 * u + 1] - at[1], points[3 * u + 2] - at[2]) < SAME);
      into.set(v, twin ?? v);
      if (twin === undefined)
        grid.add(
          v,
          at.map((x) => x - SAME),
          at.map((x) => x + SAME),
        );
    }
  }
  into.forEach((u, v) => u === v && into.delete(v));
  if (into.size) for (let h = 0; h < corners.length; h++) corners[h] = into.get(corners[h]) ?? corners[h];
  // a border edge drawn by two parts is no border any more
  const twice = new Map<number, number>();
  const edgeKey = (h: number) => {
    const [a, b] = [corners[h], corners[next(h)]];
    return a < b ? a * total + b : b * total + a;
  };
  for (const h of borders) twice.set(edgeKey(h), (twice.get(edgeKey(h)) ?? 0) + 1);
  const lengthOf = (h: number) => apart(where(corners[h]), where(corners[next(h)]));
  let sewnMm = 0;
  for (const h of borders) if (twice.get(edgeKey(h))! > 1) sewnMm += lengthOf(h) / 2;
  borders = borders.filter((h) => twice.get(edgeKey(h)) === 1 && corners[h] !== corners[next(h)]);

  // ---- borders that run along each other: the vertices of each go into the edges of the other
  const lines = new Grid(2 * NEAR);
  const ways = new Map<number, Vec3[]>();
  const along = borders.map((h) => {
    const [a, b] = [where(corners[h]), where(corners[next(h)])];
    const size = lengthOf(h) || 1;
    const way: Vec3 = [(b[0] - a[0]) / size, (b[1] - a[1]) / size, (b[2] - a[2]) / size];
    for (const v of [corners[h], corners[next(h)]]) ways.set(v, [...(ways.get(v) ?? []), way]);
    return { h, a, way, size };
  });
  along.forEach(({ h, a }, i) => {
    const b = where(corners[next(h)]);
    lines.add(
      i,
      a.map((x, c) => Math.min(x, b[c]) - NEAR),
      a.map((x, c) => Math.max(x, b[c]) + NEAR),
    );
  });
  const inserted = new Map<number, { t: number; v: number }[]>();
  ways.forEach((directions, v) => {
    const at = where(v);
    const taken = new Set<number>();
    for (const direction of directions) {
      let best = NEAR;
      let edge = -1;
      let t = 0;
      for (const i of lines.at(at)) {
        const { h, a, way, size } = along[i];
        if (corners[h] === v || corners[next(h)] === v) continue;
        if (way[0] * direction[0] + way[1] * direction[1] + way[2] * direction[2] > AGAINST) continue;
        const s = Math.min(Math.max((at[0] - a[0]) * way[0] + (at[1] - a[1]) * way[1] + (at[2] - a[2]) * way[2], 0), size);
        const d = Math.hypot(at[0] - a[0] - s * way[0], at[1] - a[1] - s * way[1], at[2] - a[2] - s * way[2]);
        if (d < best) [best, edge, t] = [d, i, s];
      }
      if (edge < 0 || taken.has(edge)) continue;
      taken.add(edge);
      const { h } = along[edge];
      const list = inserted.get(h);
      if (list) list.push({ t, v });
      else inserted.set(h, [{ t, v }]);
    }
  });
  // near a corner the two borders may not agree on which of two vertices comes first: one of them gives way
  const leaves = new Map(borders.map((h) => [corners[h], h]));
  const arrives = new Map(borders.map((h) => [corners[next(h)], h]));
  const holds = (h: number | undefined, v: number) => h !== undefined && Boolean(inserted.get(h)?.some((item) => item.v === v));
  for (const [h, list] of [...inserted]) inserted.set(h, list.filter(({ v }) => !holds(leaves.get(v), corners[next(h)]) && !holds(arrives.get(v), corners[h])));
  const outCorners: number[] = [];
  const outSheet: number[] = [];
  const outSource: number[] = [];
  const emit = (face: number, a: number, b: number, c: number, ab: number[], bc: number[], ca: number[]) => {
    if (ab.length) {
      const chain = [a, ...ab, b];
      for (let i = 1; i < chain.length; i++) emit(face, chain[i - 1], chain[i], c, [], i === chain.length - 1 ? bc : [], i === 1 ? ca : []);
      return;
    }
    if (bc.length) return emit(face, b, c, a, bc, ca, ab);
    if (ca.length) return emit(face, c, a, b, ca, ab, bc);
    if (a === b || b === c || c === a) return;
    outCorners.push(a, b, c);
    outSheet.push(sheet[face]);
    outSource.push(source[face]);
  };
  const splits = (h: number) =>
    (inserted.get(h) ?? [])
      .sort((x, y) => x.t - y.t)
      .map((item) => item.v)
      .filter((v, i, list) => list.indexOf(v) === i);
  const none: number[] = [];
  for (let f = 0; f < corners.length / 3; f++) {
    const h = 3 * f;
    if (inserted.size && (inserted.has(h) || inserted.has(h + 1) || inserted.has(h + 2))) emit(f, corners[h], corners[h + 1], corners[h + 2], splits(h), splits(h + 1), splits(h + 2));
    else emit(f, corners[h], corners[h + 1], corners[h + 2], none, none, none);
  }
  // where a vertex of one border went past one of the other, a gap of a few edges is left between the two: it is filled
  let left = inserted.size ? openEdges(outCorners, total) : borders;
  if (inserted.size) {
    const from = new Map(left.map((h) => [outCorners[h], h]));
    const done = new Set<number>();
    for (const start of left) {
      if (done.has(start)) continue;
      const loop = [start];
      for (let h = from.get(outCorners[next(start)]); h !== undefined && h !== start && loop.length <= GAP_EDGES; h = from.get(outCorners[next(h)])) loop.push(h);
      if (loop.length > GAP_EDGES || loop.length < 3 || outCorners[next(loop[loop.length - 1])] !== outCorners[start]) continue;
      if (loop.reduce((sum, h) => sum + apart(where(outCorners[h]), where(outCorners[next(h)])), 0) > GAP_MM) continue;
      loop.forEach((h) => done.add(h));
      // (each new triangle runs along the edges the other way round)
      const face = Math.floor(start / 3);
      for (let k = 1; k + 1 < loop.length; k++) {
        outCorners.push(outCorners[loop[0]], outCorners[loop[k + 1]], outCorners[loop[k]]);
        outSheet.push(outSheet[face]);
        outSource.push(outSource[face]);
      }
    }
    left = left.filter((h) => !done.has(h));
  }
  const openMm = left.reduce((sum, h) => sum + (inserted.size ? apart(where(outCorners[h]), where(outCorners[next(h)])) : lengthOf(h)), 0);
  if (inserted.size) sewnMm += Math.max(borders.reduce((sum, h) => sum + lengthOf(h), 0) - openMm, 0) / 2;
  const copies = parted(outCorners, total, where, new Set([...ways.keys(), ...into.values()]));
  const all = new Float32Array(points.length + 3 * copies.length);
  all.set(points);
  copies.forEach((v, i) => all.set(where(v), points.length + 3 * i));
  return { surface: new SurfaceMesh(all, Uint32Array.from(outCorners)), sheet: Uint16Array.from(outSheet), source: Uint32Array.from(outSource), sewnMm, openMm };
}

/** Weights of a point in a triangle (of the point of its plane nearest to it; negative outside). */
export function weightsIn(at: Vec3, a: Vec3, b: Vec3, c: Vec3): Vec3 {
  const e1 = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
  const e2 = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
  const d = [at[0] - a[0], at[1] - a[1], at[2] - a[2]];
  const [d11, d12, d22] = [dot(e1, e1), dot(e1, e2), dot(e2, e2)];
  const [p1, p2] = [dot(d, e1), dot(d, e2)];
  const size = d11 * d22 - d12 * d12;
  if (!(size > 0)) return [1, 0, 0];
  const v = (d22 * p1 - d12 * p2) / size;
  const w = (d11 * p2 - d12 * p1) / size;
  return [1 - v - w, v, w];
}
const dot = (a: number[], b: number[]) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a: Vec3, b: Vec3): Vec3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];

export type { SurfaceSpot };
