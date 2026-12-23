/**
 * A marking drawn by the user on the skin, against the reference (docs/plano-revisao-modelos.md, 4.3): how far the pen
 * was from the line, and how much of the line was drawn. Everything in mm, on the axes of the model.
 */
import type { Vec3 } from "@/lib/surfaceMesh";

/** A line of a reference: what the marking of an operation, or a landmark line, is made of. */
export type ReferenceLine = { id: string; label: string; points: Vec3[] };

/** distance between the points a line is kept by */
export const SPACING_MM = 2;
/** up to here the pen was on the line, and up to here near it */
export const OFF_MM = [5, 10] as const;
/** a part of the reference was drawn when the pen passed this near to it */
const COVER_MM = 12;
/** a drawing is right with this mean distance and this share of the reference */
export const DRAWN_WELL = { meanMm: 8, covered: 0.8 };

export type LineResult = {
  id: string;
  label: string;
  /** mean distance from the drawn part of the line to the pen; null when nothing of it was drawn */
  meanMm: number | null;
  covered: number;
};
export type DrawingResult = {
  drawnMm: number;
  meanMm: number;
  mostMm: number;
  /** share of the reference that was drawn */
  covered: number;
  /** shares of what was drawn: on the line, near it, off it (OFF_MM) */
  shares: [number, number, number];
  lines: LineResult[];
  /** for every point of every stroke, how far it is from the reference and the point of it nearest to it */
  off: { mm: number; at: Vec3 }[][];
  ok: boolean;
};

const apart = (a: Vec3, b: Vec3) => Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
export const lineLength = (points: Vec3[]) => points.reduce((sum, point, i) => sum + (i ? apart(points[i - 1], point) : 0), 0);

/** The same line with points at even distances. */
export function resampled(points: Vec3[], spacing = SPACING_MM): Vec3[] {
  const length = lineLength(points);
  if (points.length < 2 || length < 1e-6) return points.slice(0, 1);
  const count = Math.max(1, Math.round(length / spacing));
  const out: Vec3[] = [points[0]];
  let [walked, i] = [0, 1];
  for (let k = 1; k < count; k++) {
    const want = (k * length) / count;
    let step = apart(points[i - 1], points[i]);
    while (walked + step < want && i < points.length - 1) {
      walked += step;
      i += 1;
      step = apart(points[i - 1], points[i]);
    }
    const t = step > 0 ? (want - walked) / step : 0;
    out.push([0, 1, 2].map((c) => points[i - 1][c] + t * (points[i][c] - points[i - 1][c])) as Vec3);
  }
  out.push(points[points.length - 1]);
  return out;
}

/** The point of some lines nearest to `p`. */
function nearest(p: Vec3, lines: Vec3[][]): { mm: number; at: Vec3 } {
  let best = Infinity;
  let at: Vec3 = p;
  for (const points of lines) {
    for (let i = Math.min(1, points.length - 1); i < points.length; i++) {
      const [a, b] = [points[Math.max(0, i - 1)], points[i]];
      const [dx, dy, dz] = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
      const size = dx * dx + dy * dy + dz * dz;
      const t = size > 0 ? Math.min(1, Math.max(0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy + (p[2] - a[2]) * dz) / size)) : 0;
      const [x, y, z] = [a[0] + t * dx, a[1] + t * dy, a[2] + t * dz];
      const d = (p[0] - x) ** 2 + (p[1] - y) ** 2 + (p[2] - z) ** 2;
      if (d < best) {
        best = d;
        at = [x, y, z];
      }
    }
  }
  return { mm: Math.sqrt(best), at };
}

/** How the strokes compare with the reference; null when there is nothing to compare. */
export function compareDrawing(strokes: Vec3[][], reference: ReferenceLine[]): DrawingResult | null {
  const drawn = strokes.filter((stroke) => stroke.length > 1);
  const lines = reference.filter((line) => line.points.length > 1);
  if (!drawn.length || !lines.length) return null;
  const targets = lines.map((line) => line.points);
  const off = strokes.map((stroke) => stroke.map((point) => nearest(point, targets)));
  const all = off.flat().map((item) => item.mm);
  const mean = (values: number[]) => values.reduce((a, b) => a + b, 0) / values.length;
  const share = (from: number, to: number) => all.filter((value) => value > from && value <= to).length / all.length;

  let [pointsOfAll, coveredOfAll] = [0, 0];
  const results = lines.map(({ id, label, points }): LineResult => {
    const samples = resampled(points);
    const distances = samples.map((point) => nearest(point, drawn).mm);
    const covered = distances.filter((value) => value <= COVER_MM);
    pointsOfAll += samples.length;
    coveredOfAll += covered.length;
    return { id, label, meanMm: covered.length ? mean(covered) : null, covered: covered.length / samples.length };
  });
  const meanMm = mean(all);
  const covered = coveredOfAll / pointsOfAll;
  return {
    drawnMm: drawn.reduce((sum, stroke) => sum + lineLength(stroke), 0),
    meanMm,
    mostMm: Math.max(...all),
    covered,
    shares: [share(-1, OFF_MM[0]), share(OFF_MM[0], OFF_MM[1]), share(OFF_MM[1], Infinity)],
    lines: results,
    off,
    ok: meanMm <= DRAWN_WELL.meanMm && covered >= DRAWN_WELL.covered,
  };
}
