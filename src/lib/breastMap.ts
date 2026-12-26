/**
 * Breast chart and ptosis/hypertrophy map, evaluated on the device.
 *
 * Mirror of scripts/hybrid/build_breast.py (see docs/plano-mamoplastia.md): the pipeline measures the
 * chart on the model's own skin and breast meshes and ships it as a small parametric model
 * (src/data/breastModel.json + breast-chart.bin); this module applies it to any point. Vertices of the
 * real meshes, labels, markings and surgical pieces therefore all move with the same function.
 * scripts/hybrid/check_breast_map.mjs compares both implementations on test vectors written by the pipeline.
 *
 * Chart (per side): u = rref * angle about a vertical trunk axis (lateral +), v = height above the
 * nipple, r = radius; depth d = r - B(u, v) in front of the base surface B (the trunk without the
 * mound). Everything here is in millimetres except the public entry points, which take model units.
 * After the flows the pouch is rounded (round_pouch): by themselves they leave ridges at the flanks and a square pouch.
 * Grids and curves are sampled with Catmull-Rom and every transition whose derivative enters a velocity is C2
 * (docs/plano-pele-habito-vasos.md): a slope jump of the map shows as a crease in the skin.
 *
 * No imports on purpose: the check script loads this file directly with Node.
 */

export type BreastSideData = {
  /** +1 operative side (lateral = -x), -1 contralateral */
  s: number;
  xc: number;
  zc: number;
  y0: number;
  u0: number;
  v0: number;
  nu: number;
  nv: number;
  byteOffset: number;
  qmin: number;
  qstep: number;
  /** rest thickness of the mound (skin over the base), same window and step, starts here in the bin */
  thicknessOffset: number;
  foldRange: number[];
  /** where the map fades out, medially and laterally (mm): a little past the ends of the fold */
  reach: number[];
  fold: number[];
  hinge: number[];
  top: number[];
  nippleChart: number[];
  /** medial and lateral fades of this breast (mm): the model's, scaled by its fold width */
  taperMedialMm?: number;
  taperMm?: number;
  /** depth factors of this breast in place of the state's (the contralateral one: same volume in every state) */
  depth?: Record<string, number>;
  /** the box of the pouch in every state, in the order of the states */
  pouches: BreastPouch[];
  meshes: string[];
  nac: NacData;
};

/**
 * Nipple-areola complex of a side at rest (first) and in every state (scripts/hybrid/nipple_areola.py), in mm: its centre
 * on the skin, the axes of its frame (lateral, up, outward: nine numbers), the radius of the areola, the scale of the
 * nipple and, in the bin from byteOffset (int16, `step` mm), the height of the skin over the plane of the frame on a polar
 * grid that goes `reach` radii out. `ducts`: the meshes that end in the nipple; within the first of the distances `gathered`
 * (mm from the centre, at rest) they go with it, from the second on with the breast.
 */
export type NacData = {
  centre: number[][];
  axes: number[][];
  radius: number[];
  scale: number[];
  rings: number;
  sectors: number;
  reach: number;
  step: number;
  byteOffset: number;
  meshes: { nipple: string; areola: string };
  ducts: string[];
  gathered: [number, number];
};
export type NacPart = keyof NacData["meshes"];
/** The frame of the complex at some breast level (mm). */
export type NacFrame = { centre: [number, number, number]; lateral: [number, number, number]; up: [number, number, number]; outward: [number, number, number]; radius: number };

/** Pouch of a state before it is rounded: middle and half width, the level its lower half starts at, its lower contour, the radius of the wall there; its depth and how much of the pole is left at every height (curves sampled every round.stepMm). */
export type BreastPouch = { uc: number; w: number; vc: number; low: number; wall: number; depth: number[]; left: number[] };

/** Growth of the mound in a state: factors for depth, width about the nipple meridian and length below the fold; `hang` thins the pouch as it hangs. */
export type BreastGrowth = { depth: number; width: number; length: number; hang: number };

/**
 * Slide of the breast of reference over the chest (slide in build_breast.py): how far (mm); where in the chart it does (none,
 * whole between the middle two, none) and from which depth in front of the wall; the power of the change of area of the skin
 * its depth goes with, and the factor of the depth that keeps its volume.
 */
export type BreastShift = { medialMm: number; upMm: number; u: number[]; v: number[]; deep: number[]; slope: number; depth: number };

export type BreastStateData = {
  id: string;
  label: string;
  short: string;
  descent: number;
  tilt: number;
  growth: BreastGrowth;
  /** the breast of reference, the last state, is that of the rest slid over the chest: no descent and no growth */
  shift?: BreastShift;
  description: string;
  /** volume (mL) of the breast a reduction of this state aims at (hypertrophy grades G3, G4) */
  resultMl?: number;
};

export type BreastModelParams = {
  unitsPerMm: number;
  rref: number;
  cell: number;
  /** lateral fade of the map (mm); the medial one is taperMedialMm */
  taperMm: number;
  taperMedialMm: number;
  /** the map is off out of the shipped window (fading over windowFadeMm) and more than belowHingeMm below the hinge */
  gate: { belowHingeMm: number; fadeMm: number; windowFadeMm: number };
  flow: { shear: number; shearFold: number; shearBlend: number[]; rise: number; decel: number[]; lmin: number; stepMm: number };
  tilt: { reach: number; fade: number[]; stepMm: number };
  /** hypertrophy flow: superficial layer, blend above the fold, hang scale (mm), RK4 steps over unit time, and the rest
   * mound thickness under which the depth growth fades (the border of the mound keeps its slope) */
  growth: { shear: number; blend: number; hangMm: number; steps: number; fadeMm: number; /** heights over the hinge between which the depth growth falls to the last value */ upper: number[] };
  /** round pouch: see round_pouch in build_breast.py */
  round: { depth: number; length: number; narrow: number; most: number; even: number; lean: number; leanMm: number; outside: number; wallMm: number; from: number[]; easeMm: number; leftLeast: number; beyondMm: number; fadeMm: number; stepMm: number };
  states: BreastStateData[];
};

const smoothstep = (t: number) => {
  const x = t < 0 ? 0 : t > 1 ? 1 : t;
  return x * x * (3 - 2 * x);
};
const dsmoothstep = (t: number) => {
  const x = t < 0 ? 0 : t > 1 ? 1 : t;
  return 6 * x * (1 - x);
};
/** C2 transitions: where their derivative enters a velocity it must stay continuous, or the flow creases the tissue */
const smootherstep = (t: number) => {
  const x = t < 0 ? 0 : t > 1 ? 1 : t;
  return x * x * x * (x * (6 * x - 15) + 10);
};
const dsmootherstep = (t: number) => {
  const x = t < 0 ? 0 : t > 1 ? 1 : t;
  return 30 * x * x * (1 - x) * (1 - x);
};
/** Catmull-Rom weights (C1 interpolation, no slope jump on the grid lines), in the order of build_breast.py. */
const catmullRom = (t: number, out: number[]) => {
  const t2 = t * t;
  const t3 = t2 * t;
  out[0] = (-t3 + 2 * t2 - t) / 2;
  out[1] = (3 * t3 - 5 * t2 + 2) / 2;
  out[2] = (-3 * t3 + 4 * t2 + t) / 2;
  out[3] = (t3 - t2) / 2;
};

/** x for small x, levelling off at `top` (smooth and increasing). */
const levelOff = (x: number, top: number) => x / Math.cbrt(1 + (x / top) ** 3);

/** weights below this move nothing (NOTHING of build_breast.py) */
const NOTHING = 1e-7;

/** One breast: chart, base surface and the state maps. */
export class BreastSide {
  readonly data: BreastSideData;
  private readonly p: BreastModelParams;
  private readonly base: Float64Array;
  private readonly thickness: Float64Array;
  // scratch pair returned by the inner maps (avoids allocating per vertex)
  private oa = 0;
  private od = 0;
  private readonly wu = [0, 0, 0, 0];
  private readonly wv = [0, 0, 0, 0];

  /** `bin`: the whole breast-chart.bin; this side's base surface starts at data.byteOffset (uint16, little endian). */
  constructor(data: BreastSideData, params: BreastModelParams, bin: ArrayBuffer) {
    this.data = data;
    this.p = params;
    const count = data.nu * data.nv;
    const view = new DataView(bin, data.byteOffset, count * 2);
    this.base = new Float64Array(count);
    for (let i = 0; i < count; i++) this.base[i] = view.getUint16(i * 2, true) * data.qstep + data.qmin;
    const thickness = new DataView(bin, data.thicknessOffset, count * 2);
    this.thickness = new Float64Array(count);
    for (let i = 0; i < count; i++) this.thickness[i] = thickness.getUint16(i * 2, true) * data.qstep;
  }

  /** Bicubic Catmull-Rom sample of a window grid at (u, v) mm, clamped (edges repeated), as cubic_2d in Python. */
  private grid(values: Float64Array, u: number, v: number) {
    const { u0, v0, nu, nv } = this.data;
    const cell = this.p.cell;
    let fu = (u - u0) / cell;
    let fv = (v - v0) / cell;
    fu = fu < 0 ? 0 : fu > nu - 1 ? nu - 1 : fu;
    fv = fv < 0 ? 0 : fv > nv - 1 ? nv - 1 : fv;
    const i = Math.min(Math.floor(fu), nu - 2);
    const j = Math.min(Math.floor(fv), nv - 2);
    catmullRom(fu - i, this.wu);
    catmullRom(fv - j, this.wv);
    let out = 0;
    for (let a = 0; a < 4; a++) {
      let ii = i + a - 1;
      ii = ii < 0 ? 0 : ii > nu - 1 ? nu - 1 : ii;
      let row = 0;
      for (let b = 0; b < 4; b++) {
        let jj = j + b - 1;
        jj = jj < 0 ? 0 : jj > nv - 1 ? nv - 1 : jj;
        row += this.wv[b] * values[ii * nv + jj];
      }
      out += this.wu[a] * row;
    }
    return out;
  }

  // ---- chart ----------------------------------------------------------------------------------------
  /** Base surface radius at (u, v): bicubic (Catmull-Rom), clamped to the shipped window. */
  baseAt(u: number, v: number) {
    return this.grid(this.base, u, v);
  }

  /** Rest thickness of the mound (skin over the base) at (u, v). */
  thicknessAt(u: number, v: number) {
    return this.grid(this.thickness, u, v);
  }

  private curve(values: number[], u: number) {
    return this.sample(values, (u - this.data.u0) / this.p.cell);
  }

  /** Catmull-Rom sample of evenly spaced values at a fractional index (clamped, edges repeated). */
  private sample(values: number[], f: number) {
    const n = values.length;
    f = f < 0 ? 0 : f > n - 1 ? n - 1 : f;
    const i = Math.min(Math.floor(f), n - 2);
    catmullRom(f - i, this.wu);
    let out = 0;
    for (let k = 0; k < 4; k++) {
      let ii = i + k - 1;
      ii = ii < 0 ? 0 : ii > n - 1 ? n - 1 : ii;
      out += this.wu[k] * values[ii];
    }
    return out;
  }

  /** 1 over the central meridians, 0 at the medial and lateral ends of the fold (C2). */
  taper(u: number) {
    const [lo, hi] = this.data.reach;
    return smootherstep((u - lo) / (this.data.taperMedialMm ?? this.p.taperMedialMm)) * smootherstep((hi - u) / (this.data.taperMm ?? this.p.taperMm));
  }

  /** 1 where the map acts; 0 out of the shipped window and far below the hinge (the abdomen never moves). */
  gate(u: number, v: number, hinge: number) {
    const { u0, v0, nu, nv } = this.data;
    const { cell } = this.p;
    const { belowHingeMm, fadeMm, windowFadeMm } = this.p.gate;
    const fu = (u - u0) / cell;
    const fv = (v - v0) / cell;
    const edge = Math.min(Math.min(fu, nu - 1 - fu), Math.min(fv, nv - 1 - fv)) * cell;
    return smootherstep(edge / windowFadeMm) * smootherstep((v - hinge + belowHingeMm) / fadeMm);
  }

  // ---- flows (incompressible in the chart, attached to the wall) ----------------------------------------
  private va = 0;
  private vd = 0;

  /** Ptosis: the tissue descends along the wall beyond a shear layer (thin over the fascia, thick around the fold). */
  private descend(a: number, d: number, s: number, top: number) {
    const { shear, shearFold, shearBlend, rise, decel, lmin } = this.p.flow;
    const x = (a - shearBlend[0]) / (shearBlend[1] - shearBlend[0]);
    const delta = shearFold + (shear - shearFold) * smootherstep(x);
    const ddelta = ((shear - shearFold) * dsmootherstep(x)) / (shearBlend[1] - shearBlend[0]);
    const t = d <= 0 ? 0 : d / delta;
    const tc = t < 1 ? t : 1;
    const profile = tc * tc * (3 - 2 * tc);
    const integral = t < 1 ? tc * tc * tc - 0.5 * tc * tc * tc * tc : 0.5 + (t - 1);
    const up = smootherstep((top - a) / rise);
    const dup = -dsmootherstep((top - a) / rise) / rise;
    const y = (a - decel[0]) / (decel[1] - decel[0]);
    const down = lmin + (1 - lmin) * smootherstep(y);
    const ddown = ((1 - lmin) * dsmootherstep(y)) / (decel[1] - decel[0]);
    const drive = up * down;
    const ddrive = dup * down + up * ddown;
    this.va = -s * drive * profile;
    this.vd = s * (ddrive * delta * integral + drive * ddelta * (integral - t * profile));
  }

  /** Tilt (major ptosis): below the fold the tissue descends the more the farther it is from the wall. */
  private tilt(a: number, d: number, k: number) {
    const { reach, fade } = this.p.tilt;
    const x = (a - fade[0]) / (fade[1] - fade[0]);
    const m = 1 - smootherstep(x);
    const dm = -dsmootherstep(x) / (fade[1] - fade[0]);
    const t = (d > 0 ? d : 0) / reach;
    this.va = (-k * m * reach * t * t) / (1 + t * t);
    this.vd = k * dm * reach * reach * (t - Math.atan(t));
  }

  /** RK4 over unit time of one of the two fields; the result is left in oa/od. */
  private integrate(tilting: boolean, a: number, d: number, s: number, top: number, steps: number) {
    const h = 1 / steps;
    for (let n = 0; n < steps; n++) {
      if (tilting) this.tilt(a, d, s);
      else this.descend(a, d, s, top);
      const k1a = this.va, k1d = this.vd;
      if (tilting) this.tilt(a + 0.5 * h * k1a, d + 0.5 * h * k1d, s);
      else this.descend(a + 0.5 * h * k1a, d + 0.5 * h * k1d, s, top);
      const k2a = this.va, k2d = this.vd;
      if (tilting) this.tilt(a + 0.5 * h * k2a, d + 0.5 * h * k2d, s);
      else this.descend(a + 0.5 * h * k2a, d + 0.5 * h * k2d, s, top);
      const k3a = this.va, k3d = this.vd;
      if (tilting) this.tilt(a + h * k3a, d + h * k3d, s);
      else this.descend(a + h * k3a, d + h * k3d, s, top);
      a += (h * (k1a + 2 * k2a + 2 * k3a + this.va)) / 6;
      d = Math.max(d + (h * (k1d + 2 * k2d + 2 * k3d + this.vd)) / 6, 0);
    }
    this.oa = a;
    this.od = d;
  }

  // ---- hypertrophy flow ------------------------------------------------------------------------------
  private gu = 0;
  private ga = 0;
  private gd = 0;

  /**
   * Velocity of the hypertrophy flow (rates: logarithms of the width, length and depth factors; `fade`: the depth growth
   * of the point, less where the mound is thin at rest); left in gu/ga/gd.
   */
  private growthVelocity(u: number, a: number, d: number, um: number, lw: number, ll: number, ld: number, hang: number, fade: number) {
    const { shear, blend, hangMm, upper } = this.p.growth;
    const taper = this.taper(u);
    const superficial = smoothstep(d / shear) * taper;
    const below = smoothstep((blend - a) / (2 * blend));
    const thin = 1 - hang * taper * smoothstep(-a / hangMm);
    this.gu = lw * superficial * (u - um);
    this.ga = ll * superficial * below * a;
    const low = 1 - (1 - upper[2]) * smootherstep((a - upper[0]) / (upper[1] - upper[0]));
    this.gd = d * (ld * taper * fade * low + Math.log(thin > 1e-3 ? thin : 1e-3));
  }

  /** The growth as a flow (RK4 over unit time): it cannot fold the tissue and the wall keeps its place. Result in gu/ga/gd. */
  private grow(u: number, a: number, d: number, um: number, g: BreastGrowth, fade: number) {
    const lw = Math.log(g.width);
    const ll = Math.log(g.length);
    const ld = Math.log(g.depth);
    const hang = g.hang;
    const steps = this.p.growth.steps;
    const h = 1 / steps;
    for (let n = 0; n < steps; n++) {
      this.growthVelocity(u, a, d, um, lw, ll, ld, hang, fade);
      const k1u = this.gu, k1a = this.ga, k1d = this.gd;
      this.growthVelocity(u + 0.5 * h * k1u, a + 0.5 * h * k1a, d + 0.5 * h * k1d, um, lw, ll, ld, hang, fade);
      const k2u = this.gu, k2a = this.ga, k2d = this.gd;
      this.growthVelocity(u + 0.5 * h * k2u, a + 0.5 * h * k2a, d + 0.5 * h * k2d, um, lw, ll, ld, hang, fade);
      const k3u = this.gu, k3a = this.ga, k3d = this.gd;
      this.growthVelocity(u + h * k3u, a + h * k3a, d + h * k3d, um, lw, ll, ld, hang, fade);
      u += (h * (k1u + 2 * k2u + 2 * k3u + this.gu)) / 6;
      a += (h * (k1a + 2 * k2a + 2 * k3a + this.ga)) / 6;
      d = Math.max(d + (h * (k1d + 2 * k2d + 2 * k3d + this.gd)) / 6, 0);
    }
    this.gu = u;
    this.ga = a;
    this.gd = d;
  }

  // ---- round pouch -----------------------------------------------------------------------------------
  /**
   * The tissue of a state with the round pouch, by three shears in turn (none can fold it): the front falls towards the
   * sides and the flanks empty with the pole; the lower contour rises towards the sides; the pouch narrows towards its
   * front and its lower contour and leans towards the midline. Takes u, v and the depth from gu/ga/gd and leaves the result there.
   */
  private round(pouch: BreastPouch) {
    const { depth, length, narrow, most, even, lean, leanMm, outside, wallMm, from, easeMm, beyondMm, fadeMm, stepMm } = this.p.round;
    const [lo, hi] = this.data.reach;
    const u = this.gu;
    let v = this.ga;
    let d = this.gd;
    let a = (u - pouch.uc) / pouch.w;
    const fade = 1 - smootherstep((Math.abs(a) - 1) / outside);
    const side = a * a * fade;
    // depth
    const flank = (1 - this.taper(u)) * smootherstep((u - lo + beyondMm) / fadeMm) * smootherstep((hi + beyondMm - u) / fadeMm);
    if (side > 0) d *= Math.sqrt(1 - (depth * smootherstep((from[0] - v) / (from[0] - from[1])) * side) / 2);
    if (flank > 0) d *= this.sample(pouch.left, (v - this.data.v0) / stepMm) ** flank;
    if (fade > 0) {
      const hold = smootherstep(d / wallMm);
      // height
      let under = Math.max(pouch.vc - v, 0);
      v += hold * under * smootherstep(under / easeMm) * (1 - Math.sqrt(1 - (length * side) / 2));
      // width
      const here = smootherstep((from[0] - v) / (from[0] - from[1]));
      const front = levelOff((d / this.sample(pouch.depth, (v - this.data.v0) / stepMm)) ** 2, 1.5);
      under = levelOff((Math.max(pouch.vc - v, 0) / (pouch.vc - pouch.low)) ** 2, 1.4);
      const cd = depth * here;
      const width = Math.sqrt(1 - (cd * front) / 2 - (length * under) / 2 + (cd * length * front * under) / 3) * (pouch.wall / (pouch.wall + d)) ** (narrow * here);
      a *= 1 - levelOff(Math.max(1 - width, 0), most) * (even + (1 - even) * a * a) * fade * hold;
      this.gu = pouch.uc + a * pouch.w - ((lean * d * d) / (d * d + leanMm * leanMm)) * fade;
    }
    this.ga = v;
    this.gd = d;
  }

  // ---- the breast of reference -----------------------------------------------------------------------
  private rampSlope = 0;

  /** 1 between the middle two of the four ends, 0 out of the other two (C2); its slope is left in rampSlope. */
  private ramp(x: number, [a, b, c, d]: number[]) {
    const up = smootherstep((x - a) / (b - a));
    const down = 1 - smootherstep((x - c) / (d - c));
    this.rampSlope = (dsmootherstep((x - a) / (b - a)) / (b - a)) * down - (up * dsmootherstep((x - c) / (d - c))) / (d - c);
    return up * down;
  }

  /** The breast slid over the chest: a chart point of the rest with its depth, its place left in gu, ga (u, v) and gd (r). */
  private slide(shift: BreastShift, factor: number, u: number, v: number, depth: number, gate: number) {
    const wu = this.ramp(u, shift.u);
    const du = this.rampSlope;
    const wv = this.ramp(v, shift.v);
    const dv = this.rampSlope;
    const [held, free] = shift.deep;
    const way = gate * wu * wv * smootherstep((depth - held) / (free - held));
    const spread = 1 - shift.medialMm * du * wv + shift.upMm * wu * dv;
    const thick = 1 + gate * (spread ** shift.slope * factor - 1);
    this.gu = u - shift.medialMm * way;
    this.ga = v + shift.upMm * way;
    this.gd = this.baseAt(this.gu, this.ga) + (depth > 0 ? depth * thick : depth);
  }

  /** The columns the maps can move: past the fades of the flows and out of the sides of every pouch nothing does. */
  private span(): [number, number] {
    const { outside, beyondMm } = this.p.round;
    const pouches = this.data.pouches;
    return [
      Math.min(this.data.reach[0] - beyondMm, ...pouches.map((pouch) => pouch.uc - (1 + outside) * pouch.w)),
      Math.max(this.data.reach[1] + beyondMm, ...pouches.map((pouch) => pouch.uc + (1 + outside) * pouch.w)),
    ];
  }

  // ---- public ---------------------------------------------------------------------------------------
  /** Chart coordinates (mm) of a rest point given in model units: u (lateral +), v (height above the nipple), depth in front of the base. */
  chart(x: number, y: number, z: number): [number, number, number] {
    const { s, xc, zc, y0 } = this.data;
    const { unitsPerMm, rref } = this.p;
    const dx = -s * (x / unitsPerMm - xc);
    const dz = z / unitsPerMm - zc;
    const u = rref * Math.atan2(dx, dz);
    const v = y / unitsPerMm - y0;
    return [u, v, Math.hypot(dx, dz) - this.baseAt(u, v)];
  }

  /**
   * Displacement of `count` points in every state. `positions`: xyz in model units (rest positions).
   * Returns one Float32Array (xyz deltas, model units) per state, or null when no point of the set moves.
   */
  displacements(positions: ArrayLike<number>, count = positions.length / 3): Float32Array[] | null {
    const { s, xc, zc, y0 } = this.data;
    const { unitsPerMm, rref, states, flow } = this.p;
    const tiltReach = this.p.tilt.reach;
    const tiltStep = this.p.tilt.stepMm;
    const tiltFade = this.p.tilt.fade;
    const hingeCurve = this.data.hinge;
    const topCurve = this.data.top;
    const um = this.data.nippleChart[0];
    const sideDepth = this.data.depth ?? {};
    const growths = states.map((state) => (sideDepth[state.id] ? { ...state.growth, depth: sideDepth[state.id] } : state.growth));
    const [first, last] = this.span();
    // the breast of reference slides on a wider field than that of the flows, with some of what lies behind the base
    const slides = states.flatMap((state, k) => (state.shift ? [{ k, shift: state.shift, factor: sideDepth[state.id] ?? state.shift.depth }] : []));
    const held = Math.min(0, ...slides.map(({ shift }) => shift.deep[0]));
    let out: Float32Array[] | null = null;
    const put = (k: number, i: number, u: number, v: number, r: number) => {
      const target = out![k];
      const theta = u / rref;
      target[i * 3] = (xc - s * r * Math.sin(theta)) * unitsPerMm - positions[i * 3];
      target[i * 3 + 1] = (v + y0) * unitsPerMm - positions[i * 3 + 1];
      target[i * 3 + 2] = (zc + r * Math.cos(theta)) * unitsPerMm - positions[i * 3 + 2];
    };
    for (let i = 0; i < count; i++) {
      const x = positions[i * 3] / unitsPerMm;
      const y = positions[i * 3 + 1] / unitsPerMm;
      const z = positions[i * 3 + 2] / unitsPerMm;
      const dx = -s * (x - xc);
      const dz = z - zc;
      const u = rref * Math.atan2(dx, dz);
      const flows = u > first && u < last;
      if (!flows && !slides.some(({ shift }) => u > shift.u[0] && u < shift.u[3])) continue;
      const v = y - y0;
      const r = Math.hypot(dx, dz);
      const depth = r - this.baseAt(u, v);
      if (depth <= held) continue;
      const hinge = this.curve(hingeCurve, u);
      const gate = this.gate(u, v, hinge);
      if (gate <= NOTHING) continue;
      if (!out) out = states.map(() => new Float32Array(count * 3));
      for (const { k, shift, factor } of slides) {
        this.slide(shift, factor, u, v, depth, gate);
        put(k, i, this.gu, this.ga, this.gd);
      }
      if (!flows || depth <= 0) continue;
      const taper = this.taper(u);
      const amp = taper > NOTHING ? taper : 0;
      const fade = smootherstep(this.thicknessAt(u, v) / this.p.growth.fadeMm);
      const top = this.curve(topCurve, u) - hinge;
      // the descent of every state continues the previous one; tilt and growth are applied on top of it
      let a = v - hinge;
      let d = depth;
      let travelled = 0;
      for (let k = 0; k < states.length; k++) {
        const state = states[k];
        if (state.shift) continue;
        const descent = Math.ceil(Math.abs(state.descent - travelled) / flow.stepMm);
        if (descent > 0) {
          this.integrate(false, a, d, (state.descent - travelled) * amp, top, descent);
          a = this.oa;
          d = this.od;
          travelled = state.descent;
        }
        let a2 = a;
        let d2 = d;
        const tilting = Math.ceil((Math.abs(state.tilt) * tiltReach) / tiltStep);
        if (tilting > 0 && a < tiltFade[1]) {
          if (a <= tiltFade[0] && state.tilt >= 0) {
            // below the fold the tilt is a pure shear (d constant, constant descent): the exact solution, which is also
            // what RK4 gives there; above the fade the field is zero
            const t = (d > 0 ? d : 0) / tiltReach;
            a2 = a - (state.tilt * amp * tiltReach * t * t) / (1 + t * t);
          } else {
            this.integrate(true, a, d, state.tilt * amp, top, tilting);
            a2 = this.oa;
            d2 = this.od;
          }
        }
        // hypertrophy: thicker, wider about the meridian, longer below the fold; the pendulous pouch hangs thinner
        this.grow(u, a2, d2, um, growths[k], fade);
        this.ga += hinge;
        this.round(this.data.pouches[k]);
        // the gate fades the whole displacement, in chart coordinates
        put(k, i, u + gate * (this.gu - u), v + gate * (this.ga - v), r + gate * (this.baseAt(this.gu, this.ga) + this.gd - r));
      }
    }
    return out;
  }
}

/**
 * The axis of the shapes: 0 = the breast at rest, k = the k-th state, and on the other side of the rest, at -1, the breast of
 * reference, which is the last state. The states a (fractional) level lies between, as places in a list that starts with the
 * rest, and how far it is from the first to the second.
 */
export const REFERENCE_LEVEL = -1;
export function levelSpan(level: number, count: number): [number, number, number] {
  if (level < 0) return [0, count, Math.min(-level, 1)];
  const k = Math.min(level, count - 1);
  const lo = Math.min(Math.floor(k), count - 2);
  return [lo, lo + 1, k - lo];
}

/** The share of every state at a (fractional) level; what is missing to 1 is the rest. */
export function levelShares(level: number, count: number): number[] {
  const out = new Array<number>(count).fill(0);
  const [lo, hi, t] = levelSpan(level, count);
  if (lo > 0) out[lo - 1] = 1 - t;
  out[hi - 1] = t;
  return out;
}

/** Displacement of a rest-pose point at a (fractional) level: piecewise linear, exactly as the morph targets are blended. */
export function blendStates(deltas: Float32Array[], index: number, level: number): [number, number, number] {
  const shares = levelShares(level, deltas.length);
  return [0, 1, 2].map((c) => shares.reduce((sum, share, k) => (share ? sum + share * deltas[k][index * 3 + c] : sum), 0)) as [number, number, number];
}

/** Frame of the complex at a (fractional) level. */
export function nacFrameAt(data: NacData, level: number): NacFrame {
  const [lo, hi, t] = levelSpan(level, data.centre.length - 1);
  const mix = (a: number[], b: number[]) => a.map((value, i) => value * (1 - t) + b[i] * t);
  const unit = (v: number[]) => v.map((value) => value / (Math.hypot(...v) || 1)) as [number, number, number];
  const axes = mix(data.axes[lo], data.axes[hi]);
  return {
    centre: mix(data.centre[lo], data.centre[hi]) as [number, number, number],
    lateral: unit(axes.slice(0, 3)),
    up: unit(axes.slice(3, 6)),
    outward: unit(axes.slice(6, 9)),
    radius: data.radius[lo] * (1 - t) + data.radius[hi] * t,
  };
}

/** mm: the normal of the skin under the areola is taken from points this far away; rounds that find the point over the plate (nipple_areola.py) */
const NORMAL_STEP = 0.5;
const PLATE_ROUNDS = 8;
const { hypot, atan2, sqrt, max, min, sin, cos } = Math;

/**
 * Carries the nipple and the plate of the areola with the skin they stand on (mirror of `carry` in nipple_areola.py): the
 * map of the breast would stretch them. A point keeps its heading; the nipple stands along the axis of the frame and grows
 * by its scale, the plate stays as deep under the skin and widens with the areola.
 */
export class NippleAreola {
  readonly data: NacData;
  private readonly heights: Float64Array[];
  private readonly wr = [0, 0, 0, 0];
  private readonly wt = [0, 0, 0, 0];
  private readonly corners = [0, 1, 2, 3].map(() => [0, 0, 0]);

  constructor(data: NacData, bin: ArrayBuffer) {
    this.data = data;
    const count = (data.rings + 1) * data.sectors;
    this.heights = data.centre.map((_, k) => {
      const view = new DataView(bin, data.byteOffset + k * count * 2, count * 2);
      return Float64Array.from({ length: count }, (__, i) => view.getInt16(i * 2, true) * data.step);
    });
  }

  /** a ring of the grid at the fractional sector whose weights are in wt; before the centre the first ring half a turn on, past the last one its slope goes on */
  private ring(values: Float64Array, k: number, j: number) {
    const { rings, sectors } = this.data;
    const turn = k < 0 ? sectors / 2 : 0;
    const row = k < 0 ? -k : Math.min(k, rings);
    let out = 0;
    for (let d = 0; d < 4; d++) {
      const column = (((j + d - 1 + turn) % sectors) + sectors) % sectors;
      const value = values[row * sectors + column];
      out += this.wt[d] * (k > rings ? 2 * value - values[(rings - 1) * sectors + column] : value);
    }
    return out;
  }

  /** Height of the skin over the plane of state k at the distance rho (mm) and the heading theta. */
  height(k: number, rho: number, theta: number) {
    const { rings, sectors, reach, radius } = this.data;
    const values = this.heights[k];
    const x = (rho / (reach * radius[k])) * rings;
    const at = Math.min(x, rings);
    const i = Math.min(Math.floor(at), rings - 1);
    const turn = (theta / (2 * Math.PI)) * sectors;
    const y = ((turn % sectors) + sectors) % sectors;
    const j = Math.min(Math.floor(y), sectors - 1);
    catmullRom(at - i, this.wr);
    catmullRom(y - j, this.wt);
    let out = 0;
    for (let a = 0; a < 4; a++) out += this.wr[a] * this.ring(values, i + a - 1, j);
    if (x > rings) out += (x - rings) * (this.ring(values, rings, j) - this.ring(values, rings - 1, j));
    return out;
  }

  /** The skin of state k at the distance rho from the centre (local mm), into out. */
  private surface(k: number, rho: number, theta: number, out: number[]) {
    const z = this.height(k, rho, theta);
    const flat = sqrt(max(rho * rho - z * z, 0));
    out[0] = flat * cos(theta);
    out[1] = flat * sin(theta);
    out[2] = z;
    return out;
  }

  /** Its outward normal there, into out. */
  private normal(k: number, rho: number, theta: number, out: number[]) {
    const r = max(rho, NORMAL_STEP);
    const turn = NORMAL_STEP / r;
    const [a, b, c, d] = this.corners;
    this.surface(k, r + NORMAL_STEP, theta, a);
    this.surface(k, r - NORMAL_STEP, theta, b);
    this.surface(k, r, theta + turn, c);
    this.surface(k, r, theta - turn, d);
    const [ux, uy, uz, vx, vy, vz] = [a[0] - b[0], a[1] - b[1], a[2] - b[2], c[0] - d[0], c[1] - d[1], c[2] - d[2]];
    out[0] = uy * vz - uz * vy;
    out[1] = uz * vx - ux * vz;
    out[2] = ux * vy - uy * vx;
    const length = hypot(out[0], out[1], out[2]);
    for (let i = 0; i < 3; i++) out[i] /= length;
    return out;
  }

  /** The displacements (model units, one array per state) that the map of the breast gives to rest-pose points of the ducts,
   *  changed in place: near the nipple they go with it. */
  gather(positions: ArrayLike<number>, deltas: Float32Array[], unitsPerMm: number) {
    const [[cx, cy, cz], [near, far]] = [this.data.centre[0], this.data.gathered];
    const found: number[] = [];
    const share: number[] = [];
    for (let i = 0; i < positions.length / 3; i++) {
      const away = hypot(positions[i * 3] / unitsPerMm - cx, positions[i * 3 + 1] / unitsPerMm - cy, positions[i * 3 + 2] / unitsPerMm - cz);
      const t = min(max((away - near) / (far - near), 0), 1);
      if (t >= 1) continue;
      found.push(i);
      share.push(1 - t * t * (3 - 2 * t));
    }
    const own = this.displacements(found.flatMap((i) => [positions[i * 3], positions[i * 3 + 1], positions[i * 3 + 2]]), "nipple", unitsPerMm);
    deltas.forEach((frame, k) => found.forEach((i, n) => {
      for (let c = 0; c < 3; c++) frame[i * 3 + c] += share[n] * (own[k][n * 3 + c] - frame[i * 3 + c]);
    }));
  }

  /** Displacements (model units) of rest-pose points of a part in every state. */
  displacements(positions: ArrayLike<number>, part: NacPart, unitsPerMm: number): Float32Array[] {
    const { centre, axes, radius, scale } = this.data;
    const count = Math.floor(positions.length / 3);
    const out = centre.slice(1).map(() => new Float32Array(count * 3));
    const [c0, a0] = [centre[0], axes[0]];
    const [place, n] = [[0, 0, 0], [0, 0, 1]];
    for (let i = 0; i < count; i++) {
      const dx = positions[i * 3] / unitsPerMm - c0[0];
      const dy = positions[i * 3 + 1] / unitsPerMm - c0[1];
      const dz = positions[i * 3 + 2] / unitsPerMm - c0[2];
      const x = dx * a0[0] + dy * a0[1] + dz * a0[2];
      const y = dx * a0[3] + dy * a0[4] + dz * a0[5];
      const z = dx * a0[6] + dy * a0[7] + dz * a0[8];
      // the point of the skin it belongs to (distance to the centre and heading) and its height over it
      let [rho, theta, above] = [hypot(x, y), atan2(y, x), 0];
      if (part === "nipple") {
        const flat = rho;
        for (let round = 0; round < 4; round++) rho = sqrt(flat * flat + this.height(0, rho, theta) ** 2);
        above = z - this.height(0, rho, theta);
      } else {
        let [fx, fy] = [x, y];
        rho = hypot(x, y, z);
        for (let round = 0; round < PLATE_ROUNDS; round++) {
          theta = atan2(fy, fx);
          rho = sqrt(fx * fx + fy * fy + this.height(0, rho, theta) ** 2);
          this.normal(0, rho, theta, n);
          this.surface(0, rho, theta, place);
          above = (x - place[0]) * n[0] + (y - place[1]) * n[1] + (z - place[2]) * n[2];
          [fx, fy] = [x - above * n[0], y - above * n[1]];
        }
      }
      for (let k = 1; k < centre.length; k++) {
        if (part === "nipple") {
          const grown = scale[k] / scale[0];
          this.surface(k, rho * grown, theta, place);
          place[2] += above * grown;
        } else {
          const r = (rho * radius[k]) / radius[0];
          this.normal(k, r, theta, n);
          this.surface(k, r, theta, place);
          for (let c = 0; c < 3; c++) place[c] += above * n[c];
        }
        for (let c = 0; c < 3; c++) out[k - 1][i * 3 + c] = (centre[k][c] + place[0] * axes[k][c] + place[1] * axes[k][3 + c] + place[2] * axes[k][6 + c]) * unitsPerMm - positions[i * 3 + c];
      }
    }
    return out;
  }
}
