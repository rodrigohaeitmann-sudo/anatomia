/**
 * A triangle surface on the CPU, for the tools that work on the skin (docs/plano-revisao-modelos.md, phase 4): where a
 * ray meets it, the point of it nearest to another, and the shortest way between two of its points along it.
 *
 * Points of the surface are kept as (triangle, weights): they stay on the same spot of the skin when the breast changes
 * its shape or the arm moves, and are only looked up again in the new positions.
 */
export type Vec3 = [number, number, number];
/** A spot of the surface: triangle and barycentric weights. */
export type SurfaceSpot = { face: number; weights: Vec3 };
export type SurfaceHit = SurfaceSpot & { point: Vec3; distance: number };

const LEAF = 8;
/** points added inside each edge where the way is first searched; it is pulled straight afterwards */
const STEPS = 3;
/** how often the way may go round the other side of a vertex while it is pulled straight */
const MOST_TURNS = 600;

/** Neighbours of the triangles: who shares which edge. */
type Topology = {
  /** the two vertices of every edge */
  edges: Uint32Array;
  /** the triangles on both sides of every edge (-1 at an open border) */
  facesOfEdge: Int32Array;
  /** the edges of every triangle; edge k faces its corner k */
  edgesOfFace: Uint32Array;
  /** triangles round every vertex: around[start[v]..start[v + 1]] */
  start: Uint32Array;
  around: Uint32Array;
};

/** Heap of (key, id) pairs, smallest key first. */
class Heap {
  private keys = new Float64Array(1024);
  private ids = new Uint32Array(1024);
  size = 0;
  /** key of the last pair taken out */
  key = 0;
  push(key: number, id: number) {
    if (this.size === this.ids.length) {
      const [keys, ids] = [new Float64Array(2 * this.size), new Uint32Array(2 * this.size)];
      keys.set(this.keys);
      ids.set(this.ids);
      [this.keys, this.ids] = [keys, ids];
    }
    const { keys, ids } = this;
    let i = this.size++;
    while (i > 0) {
      const up = (i - 1) >> 1;
      if (keys[up] <= key) break;
      keys[i] = keys[up];
      ids[i] = ids[up];
      i = up;
    }
    keys[i] = key;
    ids[i] = id;
  }
  pop(): number {
    const { keys, ids } = this;
    const top = ids[0];
    this.key = keys[0];
    const n = --this.size;
    const [key, id] = [keys[n], ids[n]];
    let i = 0;
    for (;;) {
      let child = 2 * i + 1;
      if (child >= n) break;
      if (child + 1 < n && keys[child + 1] < keys[child]) child++;
      if (keys[child] >= key) break;
      keys[i] = keys[child];
      ids[i] = ids[child];
      i = child;
    }
    keys[i] = key;
    ids[i] = id;
    return top;
  }
}

type Vec2 = [number, number];
const cross2 = (o: Vec2, a: Vec2, b: Vec2) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
const apart = (a: ArrayLike<number>, b: ArrayLike<number>) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

export class SurfaceMesh {
  readonly positions: Float32Array;
  readonly index: Uint32Array;
  readonly triangles: number;
  /** triangles in the order of the tree, its boxes (min, max) and its nodes (first child or first triangle, count) */
  private order: Uint32Array;
  private boxes: Float32Array;
  private nodes: Int32Array;
  private nodeCount = 0;
  private topology: Topology | null = null;

  constructor(positions: Float32Array, index: Uint32Array) {
    this.positions = positions;
    this.index = index;
    this.triangles = index.length / 3;
    this.order = new Uint32Array(0);
    this.boxes = new Float32Array(0);
    this.nodes = new Int32Array(0);
  }

  /** The same triangles with their vertices elsewhere (another state of the breast, another pose of the arm). */
  moved(positions: Float32Array): SurfaceMesh {
    const out = new SurfaceMesh(positions, this.index);
    out.topology = this.topology;
    return out;
  }

  // ---- tree ----------------------------------------------------------------------------------------------------------
  /** Builds the tree the first time it is needed. */
  private grow() {
    if (this.nodeCount) return;
    const { positions: p, index, triangles: n } = this;
    const order = (this.order = new Uint32Array(n));
    const centre = new Float32Array(n * 3);
    for (let t = 0; t < n; t++) {
      order[t] = t;
      for (let c = 0; c < 3; c++) centre[3 * t + c] = (p[3 * index[3 * t] + c] + p[3 * index[3 * t + 1] + c] + p[3 * index[3 * t + 2] + c]) / 3;
    }
    const capacity = Math.max(1, 4 * Math.ceil(n / LEAF));
    this.boxes = new Float32Array(capacity * 6);
    this.nodes = new Int32Array(capacity * 2);
    this.nodeCount = 1;
    const stack: [number, number, number][] = [[0, 0, n]];
    while (stack.length) {
      const [node, from, to] = stack.pop()!;
      const box = this.boxes.subarray(6 * node, 6 * node + 6);
      box.fill(Infinity, 0, 3);
      box.fill(-Infinity, 3, 6);
      const lo = [Infinity, Infinity, Infinity];
      const hi = [-Infinity, -Infinity, -Infinity];
      for (let i = from; i < to; i++) {
        const t = order[i];
        for (let c = 0; c < 3; c++) {
          for (let k = 0; k < 3; k++) {
            const x = p[3 * index[3 * t + k] + c];
            if (x < box[c]) box[c] = x;
            if (x > box[3 + c]) box[3 + c] = x;
          }
          const m = centre[3 * t + c];
          if (m < lo[c]) lo[c] = m;
          if (m > hi[c]) hi[c] = m;
        }
      }
      let axis = 0;
      for (let c = 1; c < 3; c++) if (hi[c] - lo[c] > hi[axis] - lo[axis]) axis = c;
      if (to - from <= LEAF || !(hi[axis] - lo[axis] > 0)) {
        this.nodes[2 * node] = from;
        this.nodes[2 * node + 1] = to - from;
        continue;
      }
      const middle = (from + to) >> 1;
      select(order, centre, axis, from, to - 1, middle);
      const child = this.nodeCount;
      this.nodeCount += 2;
      this.nodes[2 * node] = child;
      this.nodes[2 * node + 1] = 0;
      stack.push([child, from, middle], [child + 1, middle, to]);
    }
  }

  /** Where the ray first meets the surface (`accept`: triangles that count). */
  raycast(origin: Vec3, way: Vec3, accept?: (face: number) => boolean): SurfaceHit | null {
    this.grow();
    const { boxes, nodes, order, index, positions: p } = this;
    const inverse = [1 / way[0], 1 / way[1], 1 / way[2]];
    const enter = (node: number, best: number) => {
      let near = 0;
      let far = best;
      for (let c = 0; c < 3; c++) {
        let a = (boxes[6 * node + c] - origin[c]) * inverse[c];
        let b = (boxes[6 * node + 3 + c] - origin[c]) * inverse[c];
        if (a > b) [a, b] = [b, a];
        if (a > near) near = a;
        if (b < far) far = b;
      }
      return near <= far ? near : Infinity;
    };
    let best = Infinity;
    let hit: SurfaceHit | null = null;
    const stack = [0];
    while (stack.length) {
      const node = stack.pop()!;
      if (enter(node, best) === Infinity) continue;
      const count = nodes[2 * node + 1];
      if (!count) {
        const child = nodes[2 * node];
        const [a, b] = [enter(child, best), enter(child + 1, best)];
        // the nearer child is searched first
        if (a <= b) {
          if (b < Infinity) stack.push(child + 1);
          if (a < Infinity) stack.push(child);
        } else {
          if (a < Infinity) stack.push(child);
          stack.push(child + 1);
        }
        continue;
      }
      for (let i = nodes[2 * node]; i < nodes[2 * node] + count; i++) {
        const t = order[i];
        const [a, b, c] = [3 * index[3 * t], 3 * index[3 * t + 1], 3 * index[3 * t + 2]];
        const e1 = [p[b] - p[a], p[b + 1] - p[a + 1], p[b + 2] - p[a + 2]];
        const e2 = [p[c] - p[a], p[c + 1] - p[a + 1], p[c + 2] - p[a + 2]];
        const h = [way[1] * e2[2] - way[2] * e2[1], way[2] * e2[0] - way[0] * e2[2], way[0] * e2[1] - way[1] * e2[0]];
        const det = e1[0] * h[0] + e1[1] * h[1] + e1[2] * h[2];
        if (Math.abs(det) < 1e-20) continue;
        const s = [origin[0] - p[a], origin[1] - p[a + 1], origin[2] - p[a + 2]];
        const u = (s[0] * h[0] + s[1] * h[1] + s[2] * h[2]) / det;
        if (u < -1e-6 || u > 1 + 1e-6) continue;
        const q = [s[1] * e1[2] - s[2] * e1[1], s[2] * e1[0] - s[0] * e1[2], s[0] * e1[1] - s[1] * e1[0]];
        const v = (way[0] * q[0] + way[1] * q[1] + way[2] * q[2]) / det;
        if (v < -1e-6 || u + v > 1 + 1e-6) continue;
        const distance = (e2[0] * q[0] + e2[1] * q[1] + e2[2] * q[2]) / det;
        if (distance <= 0 || distance >= best || (accept && !accept(t))) continue;
        best = distance;
        hit = { face: t, weights: [1 - u - v, u, v], point: [origin[0] + distance * way[0], origin[1] + distance * way[1], origin[2] + distance * way[2]], distance };
      }
    }
    return hit;
  }

  /** The point of the surface nearest to `at`. */
  closest(at: Vec3, within = Infinity): SurfaceHit | null {
    this.grow();
    const { boxes, nodes, order, index, positions: p } = this;
    const away = (node: number) => {
      let sum = 0;
      for (let c = 0; c < 3; c++) {
        const d = Math.max(boxes[6 * node + c] - at[c], 0, at[c] - boxes[6 * node + 3 + c]);
        sum += d * d;
      }
      return sum;
    };
    let best = within * within;
    let hit: SurfaceHit | null = null;
    const stack = [0];
    while (stack.length) {
      const node = stack.pop()!;
      if (away(node) >= best) continue;
      const count = nodes[2 * node + 1];
      if (!count) {
        const child = nodes[2 * node];
        if (away(child) < away(child + 1)) stack.push(child + 1, child);
        else stack.push(child, child + 1);
        continue;
      }
      for (let i = nodes[2 * node]; i < nodes[2 * node] + count; i++) {
        const t = order[i];
        const weights = nearestInTriangle(p, 3 * index[3 * t], 3 * index[3 * t + 1], 3 * index[3 * t + 2], at);
        const point = this.point({ face: t, weights });
        const d = (point[0] - at[0]) ** 2 + (point[1] - at[1]) ** 2 + (point[2] - at[2]) ** 2;
        if (d < best) {
          best = d;
          hit = { face: t, weights, point, distance: 0 };
        }
      }
    }
    if (hit) hit.distance = Math.sqrt(best);
    return hit;
  }

  /** Where a spot of the surface is. */
  point({ face, weights }: SurfaceSpot): Vec3 {
    const { positions: p, index } = this;
    const out: Vec3 = [0, 0, 0];
    for (let k = 0; k < 3; k++) for (let c = 0; c < 3; c++) out[c] += weights[k] * p[3 * index[3 * face + k] + c];
    return out;
  }

  /** Which way is out at a spot: the mean of the triangles round it, by area, as far as `reach` from it. */
  normal(spot: SurfaceSpot, reach: number): Vec3 {
    const at = this.point(spot);
    const { facesOfEdge, edgesOfFace, start, around } = this.topologyOf();
    let own = this.areaNormal(spot.face);
    let first = spot.face;
    // (a sliver, as where pieces of skin meet, may look anywhere: the largest triangle beside it tells the side)
    for (let k = 0, size = 20 * Math.hypot(...own); k < 3; k++) {
      const v = this.index[3 * spot.face + k];
      for (let i = start[v]; i < start[v + 1]; i++) {
        const n = this.areaNormal(around[i]);
        if (Math.hypot(...n) > size) [own, first, size] = [n, around[i], Math.hypot(...n)];
      }
    }
    const out: Vec3 = [0, 0, 0];
    const seen = new Set([first]);
    const queue = [first];
    while (queue.length && seen.size < 4000) {
      const face = queue.pop()!;
      const n = this.areaNormal(face);
      for (let c = 0; c < 3; c++) out[c] += n[c];
      for (let k = 0; k < 3; k++) {
        const edge = edgesOfFace[3 * face + k];
        for (const next of [facesOfEdge[2 * edge], facesOfEdge[2 * edge + 1]]) {
          if (next < 0 || seen.has(next)) continue;
          seen.add(next);
          const middle = this.point({ face: next, weights: [1 / 3, 1 / 3, 1 / 3] });
          // (a fold brings skin that looks the other way near: it does not count)
          const n2 = this.areaNormal(next);
          if (Math.hypot(middle[0] - at[0], middle[1] - at[1], middle[2] - at[2]) < reach && n2[0] * own[0] + n2[1] * own[1] + n2[2] * own[2] > 0) queue.push(next);
        }
      }
    }
    const size = Math.hypot(...out) || 1;
    return [out[0] / size, out[1] / size, out[2] / size];
  }

  private areaNormal(face: number): Vec3 {
    const { positions: p, index } = this;
    const [a, b, c] = [3 * index[3 * face], 3 * index[3 * face + 1], 3 * index[3 * face + 2]];
    const e1 = [p[b] - p[a], p[b + 1] - p[a + 1], p[b + 2] - p[a + 2]];
    const e2 = [p[c] - p[a], p[c + 1] - p[a + 1], p[c + 2] - p[a + 2]];
    return [e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]];
  }

  // ---- the way along the surface ---------------------------------------------------------------------------------------
  /** Edges, the triangles on both sides of each, and the triangles round every vertex. */
  private topologyOf(): Topology {
    if (this.topology) return this.topology;
    const { index, triangles } = this;
    const vertices = this.positions.length / 3;
    // edges by their lower vertex: room for every side of every triangle, filled with the ones that are new
    const room = new Uint32Array(vertices + 1);
    for (let t = 0; t < triangles; t++) for (let k = 0; k < 3; k++) room[Math.min(index[3 * t + ((k + 1) % 3)], index[3 * t + ((k + 2) % 3)]) + 1]++;
    for (let v = 0; v < vertices; v++) room[v + 1] += room[v];
    const other = new Uint32Array(triangles * 3);
    const number = new Uint32Array(triangles * 3);
    const used = new Uint32Array(vertices);
    const edges = new Uint32Array(triangles * 6);
    const facesOfEdge = new Int32Array(triangles * 6).fill(-1);
    const edgesOfFace = new Uint32Array(triangles * 3);
    let count = 0;
    for (let t = 0; t < triangles; t++) {
      for (let k = 0; k < 3; k++) {
        const [i, j] = [index[3 * t + ((k + 1) % 3)], index[3 * t + ((k + 2) % 3)]];
        const [a, b] = i < j ? [i, j] : [j, i];
        let edge = -1;
        for (let q = room[a]; q < room[a] + used[a]; q++) if (other[q] === b) edge = number[q];
        if (edge < 0) {
          edge = count++;
          other[room[a] + used[a]] = b;
          number[room[a] + used[a]++] = edge;
          edges[2 * edge] = a;
          edges[2 * edge + 1] = b;
          facesOfEdge[2 * edge] = t;
        } else if (facesOfEdge[2 * edge + 1] < 0) facesOfEdge[2 * edge + 1] = t;
        edgesOfFace[3 * t + k] = edge;
      }
    }
    const start = new Uint32Array(vertices + 1);
    for (let i = 0; i < index.length; i++) start[index[i] + 1]++;
    for (let v = 0; v < vertices; v++) start[v + 1] += start[v];
    const fill = start.slice();
    const around = new Uint32Array(index.length);
    for (let i = 0; i < index.length; i++) around[fill[index[i]]++] = Math.floor(i / 3);
    this.topology = { edges: edges.slice(0, 2 * count), facesOfEdge: facesOfEdge.slice(0, 2 * count), edgesOfFace, start, around };
    return this.topology;
  }

  private corner(v: number): Vec3 {
    const p = this.positions;
    return [p[3 * v], p[3 * v + 1], p[3 * v + 2]];
  }

  /**
   * The triangles a short way from one spot to another goes through, by A* over the vertices and STEPS points inside
   * every edge; null when the two lie on parts that do not hang together.
   */
  private sleeve(from: SurfaceSpot, to: SurfaceSpot): number[] | null {
    const { edges, facesOfEdge, edgesOfFace, start, around } = this.topologyOf();
    const { index, positions: p } = this;
    const vertices = p.length / 3;
    const total = vertices + (edges.length / 2) * STEPS;
    const far = new Float64Array(total).fill(Infinity);
    const before = new Int32Array(total).fill(-1);
    const via = new Int32Array(total).fill(-1);
    const done = new Uint8Array(total);
    const [a, b] = [this.point(from), this.point(to)];
    const at: Vec3 = [0, 0, 0];
    const place = (node: number, out: Vec3) => {
      if (node < vertices) {
        for (let c = 0; c < 3; c++) out[c] = p[3 * node + c];
        return;
      }
      const e = Math.floor((node - vertices) / STEPS);
      const f = (((node - vertices) % STEPS) + 1) / (STEPS + 1);
      const [i, j] = [3 * edges[2 * e], 3 * edges[2 * e + 1]];
      for (let c = 0; c < 3; c++) out[c] = p[i + c] + f * (p[j + c] - p[i + c]);
    };
    const heap = new Heap();
    const reach = (face: number, here: Vec3, sum: number, node: number) => {
      for (let q = 0; q < 3 + 3 * STEPS; q++) {
        const edge = q < 3 ? -1 : edgesOfFace[3 * face + Math.floor((q - 3) / STEPS)];
        const next = q < 3 ? index[3 * face + q] : vertices + edge * STEPS + ((q - 3) % STEPS);
        // (a third triangle on an edge ends there)
        if (done[next] || (edge >= 0 && facesOfEdge[2 * edge] !== face && facesOfEdge[2 * edge + 1] !== face)) continue;
        place(next, at);
        const d = sum + apart(here, at);
        if (d >= far[next]) continue;
        far[next] = d;
        before[next] = node;
        via[next] = face;
        heap.push(d + apart(at, b), next);
      }
    };
    reach(from.face, a, 0, -1);
    let best = Infinity;
    let end = -1;
    const here: Vec3 = [0, 0, 0];
    while (heap.size) {
      const node = heap.pop();
      if (heap.key >= best) break;
      if (done[node]) continue;
      done[node] = 1;
      place(node, here);
      const [first, last] = node < vertices ? [start[node], start[node + 1]] : [0, 2];
      for (let i = first; i < last; i++) {
        const face = node < vertices ? around[i] : facesOfEdge[2 * Math.floor((node - vertices) / STEPS) + i];
        if (face < 0) continue;
        if (face === to.face) {
          const whole = far[node] + apart(here, b);
          if (whole < best) {
            best = whole;
            end = node;
          }
        }
        reach(face, here, far[node], node);
      }
    }
    if (end < 0) return null;
    // from the points of the way to the triangles between them; at a vertex, those round it
    const faces = [to.face];
    for (let node = end; node >= 0; node = before[node]) {
      const next = faces[faces.length - 1];
      const face = via[node];
      if (face === next) continue;
      if (node < vertices) {
        const [one, two] = [this.round(node, next, face, 0), this.round(node, next, face, 1)];
        const turn = one && two ? (one.length <= two.length ? one : two) : (one ?? two);
        if (!turn) return null;
        faces.push(...turn.slice(1));
      } else faces.push(face);
    }
    return faces.reverse();
  }

  /** The triangles round a vertex from one to another, both included, by one side (0) or the other (1); null past a border. */
  private round(vertex: number, from: number, to: number, side: 0 | 1): number[] | null {
    const { facesOfEdge, edgesOfFace } = this.topologyOf();
    const { index } = this;
    const out = [from];
    // leave through the edge that faces the next or the last of the two other corners
    let k = 0;
    while (index[3 * from + k] !== vertex) k++;
    let edge = edgesOfFace[3 * from + ((k + (side ? 1 : 2)) % 3)];
    let face = from;
    while (face !== to) {
      const [one, two] = [facesOfEdge[2 * edge], facesOfEdge[2 * edge + 1]];
      const next = one === face ? two : two === face ? one : -1;
      if (next < 0 || out.length > 200) return null;
      out.push(next);
      for (let q = 0; q < 3; q++) {
        const e = edgesOfFace[3 * next + q];
        // of the two edges of the triangle at the vertex, the one we did not come through
        if (e !== edge && index[3 * next + q] !== vertex) {
          edge = e;
          break;
        }
      }
      face = next;
    }
    return out;
  }

  /** Angle of a triangle at one of its vertices. */
  private angleAt(face: number, vertex: number): number {
    const { index } = this;
    let k = 0;
    while (index[3 * face + k] !== vertex) k++;
    const o = this.corner(vertex);
    return angleOf(this.corner(index[3 * face + ((k + 1) % 3)]), o, this.corner(index[3 * face + ((k + 2) % 3)]));
  }

  /**
   * The shortest way from one spot to another along the surface: its length and the points where it crosses the edges.
   * The triangles found by the search are laid flat, the way is pulled straight inside them, and wherever it still bends
   * round a vertex that is shorter to pass on the other side, the triangles are changed for those of that side.
   * Null when the spots lie on parts that do not hang together.
   */
  path(from: SurfaceSpot, to: SurfaceSpot): { length: number; points: Vec3[] } | null {
    // where two ways round a hollow are nearly as long, the search may take one going and the other coming: the shorter counts
    const there = this.wayFrom(from, to);
    const back = there && this.wayFrom(to, from);
    return back && back.length < there.length ? { length: back.length, points: back.points.reverse() } : there;
  }

  private wayFrom(from: SurfaceSpot, to: SurfaceSpot): { length: number; points: Vec3[] } | null {
    const [a, b] = [this.point(from), this.point(to)];
    if (from.face === to.face) return { length: apart(a, b), points: [a, b] };
    let faces = this.sleeve(from, to);
    if (!faces) return null;
    const { facesOfEdge, edgesOfFace, start, around } = this.topologyOf();
    const { index } = this;
    const whole = (vertex: number) => {
      let sum = 0;
      for (let i = start[vertex]; i < start[vertex + 1]; i++) sum += this.angleAt(around[i], vertex);
      return sum;
    };
    let taut = this.pull(faces, from, to);
    for (let turn = 0; turn < MOST_TURNS; turn++) {
      let changed = false;
      for (const bend of taut.bends) {
        // (a hair less than straight: the others are ways that cannot get shorter)
        if (whole(bend.vertex) - bend.angle > Math.PI - 1e-3) continue;
        const [first, last] = [faces[bend.first], faces[bend.last]];
        // the side the way does not go by: it does not begin with the next triangle
        const other = ([0, 1] as const).map((side) => this.round(bend.vertex, first, last, side)).find((list) => list && list[1] !== faces![bend.first + 1]);
        if (!other) continue;
        const next = tidy([...faces.slice(0, bend.first), ...other, ...faces.slice(bend.last + 1)]);
        const pulled = this.pull(next, from, to);
        if (pulled.length >= taut.length - 1e-9) continue;
        faces = next;
        taut = pulled;
        changed = true;
        break;
      }
      if (!changed) break;
    }
    // where the straight pieces cross the edges
    const points: Vec3[] = [a];
    for (let i = 0; i + 1 < faces.length; i++) {
      const shared = [0, 1, 2].map((k) => edgesOfFace[3 * faces![i] + k]).find((e) => facesOfEdge[2 * e] === faces![i + 1] || facesOfEdge[2 * e + 1] === faces![i + 1])!;
      const [u, v] = this.edgeCorners(shared);
      const f = taut.crossings[i];
      const point: Vec3 = [u[0] + f * (v[0] - u[0]), u[1] + f * (v[1] - u[1]), u[2] + f * (v[2] - u[2])];
      if (apart(point, points[points.length - 1]) > 1e-6) points.push(point);
    }
    points.push(b);
    return { length: taut.length, points };

    function tidy(list: number[]) {
      // into a triangle and out again, or through one twice: the part between is left out
      const seen = new Map<number, number>();
      const out: number[] = [];
      for (const face of list) {
        const at = seen.get(face);
        if (at !== undefined) for (const gone of out.splice(at + 1)) seen.delete(gone);
        else {
          seen.set(face, out.length);
          out.push(face);
        }
      }
      return out;
    }
  }

  private edgeCorners(edge: number): [Vec3, Vec3] {
    const { edges } = this.topologyOf();
    return [this.corner(edges[2 * edge]), this.corner(edges[2 * edge + 1])];
  }

  /**
   * The triangles laid flat one after the other and the shortest way inside them (funnel algorithm): its length, where
   * it crosses each shared edge (0..1 from its first vertex) and the vertices it bends round, with the angle on the side
   * of the triangles.
   */
  private pull(faces: number[], from: SurfaceSpot, to: SurfaceSpot) {
    const { edges, facesOfEdge, edgesOfFace } = this.topologyOf();
    const { index } = this;
    const at = new Map<number, Vec2>();
    const flat = (face: number, spot: Vec3): Vec2 => {
      const out: Vec2 = [0, 0];
      for (let k = 0; k < 3; k++) {
        const q = at.get(index[3 * face + k])!;
        out[0] += spot[k] * q[0];
        out[1] += spot[k] * q[1];
      }
      return out;
    };
    const [i0, i1, i2] = [index[3 * faces[0]], index[3 * faces[0] + 1], index[3 * faces[0] + 2]];
    const [p0, p1, p2] = [this.corner(i0), this.corner(i1), this.corner(i2)];
    at.set(i0, [0, 0]);
    at.set(i1, [span(p0, p1), 0]);
    at.set(i2, third(p0, p1, p2, [0, 0], [span(p0, p1), 0], 1));
    // how the last triangle was laid: 1 = its corners, in their order, turn to the left. (It is followed from one to the
    // next, not read from where they came to lie: a triangle without area does not tell, and the way would fold back there.)
    let laid: 1 | -1 = 1;
    const origin = flat(faces[0], from.weights);
    const left: Vec2[] = [];
    const right: Vec2[] = [];
    const leftOf: number[] = [];
    const rightOf: number[] = [];
    for (let i = 0; i + 1 < faces.length; i++) {
      let edge = -1;
      let k = 0;
      for (; k < 3; k++) {
        edge = edgesOfFace[3 * faces[i] + k];
        if (facesOfEdge[2 * edge] === faces[i + 1] || facesOfEdge[2 * edge + 1] === faces[i + 1]) break;
      }
      const [u, v] = [edges[2 * edge], edges[2 * edge + 1]];
      const [fu, fv] = [at.get(u)!, at.get(v)!];
      // the side of the edge the triangle lies on
      const side = index[3 * faces[i] + ((k + 1) % 3)] === u ? laid : -laid;
      // going out over the edge with the triangle at its left, the end of the edge is on the left hand
      const [l, r] = side > 0 ? [v, u] : [u, v];
      left.push(at.get(l)!);
      right.push(at.get(r)!);
      leftOf.push(l);
      rightOf.push(r);
      // the corner of the next triangle goes to the other side of the edge
      let q = 0;
      while (index[3 * faces[i + 1] + q] === u || index[3 * faces[i + 1] + q] === v) q++;
      const w = index[3 * faces[i + 1] + q];
      const place = third(this.corner(u), this.corner(v), this.corner(w), fu, fv, side > 0 ? -1 : 1);
      laid = (index[3 * faces[i + 1] + ((q + 1) % 3)] === u ? -side : side) as 1 | -1;
      // (a vertex can come back further on, laid somewhere else: only the last triangles count)
      at.set(w, place);
    }
    const goal = flat(faces[faces.length - 1], to.weights);
    // the funnel: from the last bend, the narrowest view through the edges so far
    const n = left.length;
    type Turn = { at: Vec2; vertex: number; gate: number };
    const turns: Turn[] = [{ at: origin, vertex: -1, gate: -1 }];
    let apex = origin;
    let [l, r] = [origin, origin];
    let [li, ri] = [-1, -1];
    const bend = (toLeft: boolean) => {
      const gate = toLeft ? li : ri;
      apex = toLeft ? l : r;
      turns.push({ at: apex, vertex: (toLeft ? leftOf : rightOf)[gate], gate });
      l = r = apex;
      li = ri = gate;
      return gate + 1;
    };
    for (let i = 0; ; ) {
      if (i === n) {
        // the goal outside the view: one more bend, at the side it lies behind
        if (!same(apex, r) && cross2(apex, r, goal) < 0) i = bend(false);
        else if (!same(apex, l) && cross2(apex, l, goal) > 0) i = bend(true);
        else break;
        continue;
      }
      const [nl, nr] = [left[i], right[i]];
      if (cross2(apex, r, nr) >= 0) {
        // the right side has gone past the left one: the way bends there
        if (!same(apex, r) && !same(apex, l) && cross2(apex, l, nr) >= 0) {
          i = bend(true);
          continue;
        }
        r = nr;
        ri = i;
      }
      if (cross2(apex, l, nl) <= 0) {
        if (!same(apex, l) && !same(apex, r) && cross2(apex, r, nl) <= 0) {
          i = bend(false);
          continue;
        }
        l = nl;
        li = i;
      }
      i++;
    }
    turns.push({ at: goal, vertex: -1, gate: n });
    let length = 0;
    const crossings: number[] = [];
    for (let k = 1; k < turns.length; k++) {
      const [p, q] = [turns[k - 1], turns[k]];
      length += Math.hypot(q.at[0] - p.at[0], q.at[1] - p.at[1]);
      for (let i = p.gate + 1; i <= Math.min(q.gate, n - 1); i++) {
        // the edge is stored from its lower vertex to its higher one
        const [u, v] = leftOf[i] < rightOf[i] ? [left[i], right[i]] : [right[i], left[i]];
        const [d0, d1] = [cross2(p.at, q.at, u), cross2(p.at, q.at, v)];
        crossings.push(Math.abs(d0 - d1) > 1e-15 ? Math.min(Math.max(d0 / (d0 - d1), 0), 1) : 0);
      }
    }
    const bends: { vertex: number; angle: number; first: number; last: number }[] = [];
    for (let k = 1; k < turns.length - 1; k++) {
      const { at: o, vertex, gate } = turns[k];
      const has = (i: number) => i >= 0 && i < n && (leftOf[i] === vertex || rightOf[i] === vertex);
      let [first, last] = [gate, gate];
      while (has(first - 1)) first--;
      while (has(last + 1)) last++;
      const end = (i: number) => (leftOf[i] === vertex ? right[i] : left[i]);
      let angle = flatAngle(turns[k - 1].at, o, end(first)) + flatAngle(end(last), o, turns[k + 1].at);
      for (let i = first; i < last; i++) angle += flatAngle(end(i), o, end(i + 1));
      bends.push({ vertex, angle, first, last: last + 1 });
    }
    return { length, crossings, bends };
  }
}

const same = (a: Vec2, b: Vec2) => a[0] === b[0] && a[1] === b[1];
const flatAngle = (a: Vec2, o: Vec2, b: Vec2) => Math.abs(Math.atan2(cross2(o, a, b), (a[0] - o[0]) * (b[0] - o[0]) + (a[1] - o[1]) * (b[1] - o[1])));
/** Length of an edge laid flat (mm). One without length, as where two pieces of skin are gathered, still has to show its two ends. */
const span = (a: Vec3, b: Vec3) => Math.max(apart(a, b), 1e-3);
function angleOf(a: Vec3, o: Vec3, b: Vec3): number {
  const [x, y, z] = [span(a, o), span(b, o), span(a, b)];
  return Math.acos(Math.min(Math.max((x * x + y * y - z * z) / (2 * x * y), -1), 1));
}
/** Third corner of a triangle whose first two are laid at `fu`, `fv`, on the given side of them. */
function third(u: Vec3, v: Vec3, w: Vec3, fu: Vec2, fv: Vec2, side: 1 | -1): Vec2 {
  const base = span(u, v);
  const [du, dv] = [span(u, w), span(v, w)];
  const x = (du * du - dv * dv + base * base) / (2 * base);
  const y = side * Math.sqrt(Math.max(du * du - x * x, 0));
  const [ex, ey] = [(fv[0] - fu[0]) / base, (fv[1] - fu[1]) / base];
  return [fu[0] + x * ex - y * ey, fu[1] + x * ey + y * ex];
}

/** Quickselect: the item that belongs at `k` of order[from..to] by centre along the axis, smaller ones before it. */
function select(order: Uint32Array, centre: Float32Array, axis: number, from: number, to: number, k: number) {
  while (to > from) {
    const pivot = centre[3 * order[(from + to) >> 1] + axis];
    let i = from;
    let j = to;
    while (i <= j) {
      while (centre[3 * order[i] + axis] < pivot) i++;
      while (centre[3 * order[j] + axis] > pivot) j--;
      if (i <= j) {
        const swap = order[i];
        order[i] = order[j];
        order[j] = swap;
        i++;
        j--;
      }
    }
    if (k <= j) to = j;
    else if (k >= i) from = i;
    else return;
  }
}

/** Weights of the point of a triangle (offsets of its corners in `p`) nearest to `at` (Ericson, Real-Time Collision Detection). */
function nearestInTriangle(p: Float32Array, a: number, b: number, c: number, at: Vec3): Vec3 {
  const ab = [p[b] - p[a], p[b + 1] - p[a + 1], p[b + 2] - p[a + 2]];
  const ac = [p[c] - p[a], p[c + 1] - p[a + 1], p[c + 2] - p[a + 2]];
  const dot = (x: number[], y: number[]) => x[0] * y[0] + x[1] * y[1] + x[2] * y[2];
  const to = (i: number) => [at[0] - p[i], at[1] - p[i + 1], at[2] - p[i + 2]];
  const [pa, pb, pc] = [to(a), to(b), to(c)];
  const [d1, d2] = [dot(ab, pa), dot(ac, pa)];
  if (d1 <= 0 && d2 <= 0) return [1, 0, 0];
  const [d3, d4] = [dot(ab, pb), dot(ac, pb)];
  if (d3 >= 0 && d4 <= d3) return [0, 1, 0];
  const vc = d1 * d4 - d3 * d2;
  if (vc <= 0 && d1 >= 0 && d3 <= 0) return [1 - d1 / (d1 - d3), d1 / (d1 - d3), 0];
  const [d5, d6] = [dot(ab, pc), dot(ac, pc)];
  if (d6 >= 0 && d5 <= d6) return [0, 0, 1];
  const vb = d5 * d2 - d1 * d6;
  if (vb <= 0 && d2 >= 0 && d6 <= 0) return [1 - d2 / (d2 - d6), 0, d2 / (d2 - d6)];
  const va = d3 * d6 - d5 * d4;
  if (va <= 0 && d4 - d3 >= 0 && d5 - d6 >= 0) {
    const w = (d4 - d3) / (d4 - d3 + (d5 - d6));
    return [0, 1 - w, w];
  }
  const sum = va + vb + vc || 1;
  return [va / sum, vb / sum, vc / sum];
}
