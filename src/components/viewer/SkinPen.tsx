"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Line } from "@react-three/drei";
import { useThree } from "@react-three/fiber";
import * as THREE from "three";
import { lineLength, OFF_MM, resampled, type DrawingResult, type ReferenceLine } from "@/lib/skinDrawing";
import type { Vec3 } from "@/lib/surfaceMesh";
import type { SkinAnchor } from "@/lib/viewerTypes";
import type { BodyNow } from "./bodyNow";
import { beforeSkin, mm } from "./shared";

// The pen of the tool "Desenhar na pele" (docs/plano-revisao-modelos.md, 4.3), and what it drew.

const PEN = "#3b2f8f";
const REFERENCE = "#111827";
/** the pen on the line, near it and off it (OFF_MM): also told apart by the ticks to the line, and in words on the card */
export const offColors = ["#1f7a4d", "#d98a00", "#c2261d"] as const;
const classOf = (off: number) => (off <= OFF_MM[0] ? 0 : off <= OFF_MM[1] ? 1 : 2);

/** pixels between the points looked for along the way of the pointer */
const PIXELS = 5;
/** a step longer than this (mm) is over the edge of something nearer: another line starts there */
const JUMP_MM = 30;
/** shorter than this (mm) it was a tap */
const LEAST_MM = 4;
/** a line is kept off the skin by this much (mm), or the skin would swallow it */
const RAISED_MM = 0.9;

type Buttons = { LEFT?: THREE.MOUSE | null; MIDDLE?: THREE.MOUSE | null; RIGHT?: THREE.MOUSE | null };
type Touches = { ONE?: THREE.TOUCH | null; TWO?: THREE.TOUCH | null };
type Orbit = { mouseButtons: Buttons; touches: Touches };

const units = (p: Vec3): Vec3 => [p[0] * mm, p[1] * mm, p[2] * mm];
const apart = (a: Vec3, b: Vec3) => Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
/** the hand shakes: each point goes a little towards its neighbours */
const steadied = (points: Vec3[]) => points.map((point, i): Vec3 => (i && i < points.length - 1 ? (point.map((value, c) => value / 2 + (points[i - 1][c] + points[i + 1][c]) / 4) as Vec3) : point));

/**
 * One finger, or the left button, draws where it starts on the skin; from outside the body it turns the model, as do two
 * fingers and the right button. The lines are handed over as spots of the tissue, 2 mm apart.
 */
export function SkinPen({ body, root, onStrokes }: { body: BodyNow; root: THREE.Object3D; onStrokes: (strokes: SkinAnchor[][]) => void }) {
  const gl = useThree((state) => state.gl);
  const camera = useThree((state) => state.camera);
  const controls = useThree((state) => state.controls) as unknown as Orbit | null;
  const connected = useThree((state) => state.events.connected) as HTMLElement | undefined;
  const [live, setLive] = useState<Vec3[][]>([]);
  const done = useRef(onStrokes);
  done.current = onStrokes;

  useEffect(() => {
    if (!controls) return;
    const canvas = gl.domElement;
    const stage = connected ?? canvas;
    const before = { mouse: { ...controls.mouseButtons }, touches: { ...controls.touches }, cursor: canvas.style.cursor };
    controls.mouseButtons.RIGHT = THREE.MOUSE.ROTATE;
    controls.touches.TWO = THREE.TOUCH.DOLLY_ROTATE;
    canvas.style.cursor = "crosshair";

    const raycaster = new THREE.Raycaster();
    const at = new THREE.Vector2();
    const inverse = new THREE.Matrix4();
    const cast = (x: number, y: number): Vec3 | null => {
      const box = canvas.getBoundingClientRect();
      raycaster.setFromCamera(at.set(((x - box.left) / box.width) * 2 - 1, 1 - ((y - box.top) / box.height) * 2), camera);
      inverse.copy(root.matrixWorld).invert();
      const { origin, direction } = raycaster.ray;
      const from = origin.clone().applyMatrix4(inverse).divideScalar(mm);
      const way = direction.clone().transformDirection(inverse);
      return body.seen(from.toArray(), way.toArray());
    };

    const over = (point: Vec3) => body.raised([point], RAISED_MM).map(units);

    const down = new Set<number>();
    let pen: number | null = null;
    let pieces: Vec3[][] = [];
    /** the same points as they are drawn, over the skin */
    let drawn: Vec3[][] = [];
    let last = [0, 0];
    let onSkin = false;
    const drop = () => {
      pen = null;
      pieces = [];
      drawn = [];
      setLive([]);
    };
    const start = (event: PointerEvent) => {
      // (the pins and buttons over the model keep their taps)
      if (event.target !== canvas) return;
      down.add(event.pointerId);
      if (down.size > 1) return drop();
      const point = event.button === 0 ? cast(event.clientX, event.clientY) : null;
      controls.mouseButtons.LEFT = point ? null : THREE.MOUSE.ROTATE;
      controls.touches.ONE = point ? null : THREE.TOUCH.ROTATE;
      if (!point) return;
      pen = event.pointerId;
      pieces = [[point]];
      drawn = [over(point)];
      last = [event.clientX, event.clientY];
      onSkin = true;
    };
    const move = (event: PointerEvent) => {
      if (event.pointerId !== pen) return;
      const between = event.getCoalescedEvents?.() ?? [];
      for (const { clientX, clientY } of between.length ? between : [event]) {
        const [dx, dy] = [clientX - last[0], clientY - last[1]];
        const steps = Math.max(1, Math.ceil(Math.hypot(dx, dy) / PIXELS));
        for (let k = 1; k <= steps; k++) {
          const point = cast(last[0] + (k * dx) / steps, last[1] + (k * dy) / steps);
          const piece = pieces[pieces.length - 1];
          const step = point ? apart(piece[piece.length - 1], point) : 0;
          if (point && (!onSkin || step > JUMP_MM)) {
            pieces.push([point]);
            drawn.push(over(point));
          } else if (point && step >= 0.6) {
            piece.push(point);
            drawn[drawn.length - 1].push(...over(point));
          }
          onSkin = Boolean(point);
        }
        last = [clientX, clientY];
      }
      setLive(drawn.map((piece) => [...piece]));
    };
    const end = (event: PointerEvent) => {
      down.delete(event.pointerId);
      if (event.pointerId !== pen) return;
      const lines = event.type === "pointercancel" ? [] : pieces.filter((piece) => lineLength(piece) >= LEAST_MM);
      drop();
      const { surface } = body.skin();
      const strokes = lines.map((line) =>
        steadied(steadied(resampled(line))).flatMap((point) => {
          const spot = surface.closest(point, 8);
          return spot ? [body.anchorOf(spot)] : [];
        }),
      );
      if (strokes.length) done.current(strokes);
    };
    // the skin is put together before the first line, not under the pen
    const early = window.setTimeout(() => {
      cast(0, 0);
      body.skin().surface.normal({ face: 0, weights: [1, 0, 0] }, 1);
    }, 80);
    // (before the handlers of the camera, on the same element)
    stage.addEventListener("pointerdown", start, { capture: true });
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", end);
    return () => {
      window.clearTimeout(early);
      stage.removeEventListener("pointerdown", start, { capture: true });
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", end);
      window.removeEventListener("pointercancel", end);
      Object.assign(controls.mouseButtons, before.mouse);
      Object.assign(controls.touches, before.touches);
      canvas.style.cursor = before.cursor;
    };
  }, [body, root, controls, camera, gl, connected]);

  return (
    <group>
      {live.map((piece, i) => (
        <PenLine key={i} points={piece} color={PEN} />
      ))}
    </group>
  );
}

/** A line over the skin (units of the model); what the body hides of it stays faintly in sight. */
function PenLine({ points, color, colors, width = 4, dashed = false }: { points: Vec3[]; color?: string; colors?: THREE.Color[]; width?: number; dashed?: boolean }) {
  if (points.length < 2) return null;
  const look = { points, color: colors ? "#ffffff" : color, vertexColors: colors as unknown as [number, number, number][] | undefined, raycast: () => undefined };
  return (
    <group>
      <Line {...look} lineWidth={width * 0.75} depthTest={false} transparent opacity={0.25} renderOrder={21} />
      <Line {...look} {...beforeSkin} lineWidth={width} renderOrder={6} dashed={dashed} dashSize={4 * mm} gapSize={2.5 * mm} />
    </group>
  );
}

/** What was drawn: in the ink of the pen, or against the reference, coloured by how far from it, with ticks to it. */
export function DrawnMark({ body, strokes, result, reference }: { body: BodyNow; strokes: Vec3[][]; result: DrawingResult | null; reference: ReferenceLine[] }) {
  const palette = useMemo(() => offColors.map((color) => new THREE.Color(color)), []);
  const over = useMemo(() => strokes.map((stroke) => body.raised(stroke, RAISED_MM).map(units)), [strokes, body]);
  const dashes = useMemo(() => reference.map((line) => body.raised(line.points, RAISED_MM).map(units)), [reference, body]);
  const ticks = useMemo(() => {
    const out: Vec3[] = [];
    result?.off.forEach((stroke, s) =>
      stroke.forEach((item, i) => {
        if (i % 5 === 2 && item.mm > OFF_MM[0]) out.push(units(strokes[s][i]), units(item.at));
      }),
    );
    return out;
  }, [result, strokes]);
  return (
    <group>
      {dashes.map((points, i) => (
        <PenLine key={i} points={points} color={REFERENCE} width={2.6} dashed />
      ))}
      {ticks.length > 1 && <Line segments points={ticks} color={REFERENCE} lineWidth={1.2} depthTest={false} transparent opacity={0.7} renderOrder={20} raycast={() => undefined} />}
      {over.map((points, s) => (
        <PenLine key={s} points={points} color={PEN} colors={result?.off[s]?.map((item) => palette[classOf(item.mm)])} />
      ))}
    </group>
  );
}
