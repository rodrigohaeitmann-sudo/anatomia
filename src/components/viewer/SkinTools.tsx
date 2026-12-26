"use client";

import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import { Line } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import type { Palpation } from "@/lib/palpation";
import { lens } from "@/lib/skinLens";
import type { Vec3 } from "@/lib/surfaceMesh";
import { lengthText } from "@/lib/units";
import type { WayOnSkin } from "./bodyNow";
import { beforeSkin, mm } from "./shared";
import { Tag } from "./StudyLayers";

// What the tools that work on the skin draw over the model (docs/plano-revisao-modelos.md, 4.1 and 4.2). Points come in mm on
// the axes of the model, from the meshes as they are at the moment (bodyNow.ts).

const units = (p: Vec3): Vec3 => [p[0] * mm, p[1] * mm, p[2] * mm];

/** radius (mm) of the window in the skin round what the finger feels: wider over a bone that lies deep */
export const lensMm = (depthMm: number) => Math.min(Math.max(22 + 0.5 * depthMm, 26), 60);
const OPEN_MS = 260;

/** Opens the round window of the skin (skinLens.ts) over a point; null closes it. */
export function SkinLens({ centre, radius }: { centre: Vec3 | null; radius: number }) {
  const place = useRef<THREE.Group>(null);
  const opened = useRef(0);
  const invalidate = useThree((state) => state.invalidate);
  const key = centre?.map((value) => value.toFixed(2)).join() ?? "";
  useLayoutEffect(() => {
    opened.current = performance.now();
    invalidate();
  }, [key, invalidate]);
  useEffect(
    () => () => {
      lens.value.w = 0;
      invalidate();
    },
    [invalidate],
  );
  useFrame(() => {
    if (!centre || !place.current) {
      lens.value.w = 0;
      return;
    }
    const at = place.current.getWorldPosition(new THREE.Vector3());
    const t = Math.min(1, (performance.now() - opened.current) / OPEN_MS);
    lens.value.set(at.x, at.y, at.z, radius * mm * (1 - (1 - t) ** 3));
    if (t < 1) invalidate();
  });
  return <group ref={place} position={centre ? units(centre) : [0, 0, 0]} />;
}

function Dot({ at, color, size, order = 23 }: { at: Vec3; color: string; size: number; order?: number }) {
  return (
    <mesh position={units(at)} renderOrder={order} raycast={() => undefined}>
      <sphereGeometry args={[size * mm, 16, 12]} />
      <meshBasicMaterial color={color} depthTest={false} transparent />
    </mesh>
  );
}

/** A name stands on the far side of its point, out of the window over the finger. */
function beyond(from: Vec3, to: Vec3, by = 9): Vec3 {
  const d = [to[0] - from[0], to[1] - from[1], to[2] - from[2]];
  const size = Math.hypot(...d);
  return size < 1 ? to : [to[0] + (d[0] / size) * by, to[1] + (d[1] / size) * by, to[2] + (d[2] / size) * by];
}

/** The finger: where it touches, the bone it meets and the nearest landmark, with the way to it. */
export function FingerMark({ found }: { found: Palpation }) {
  const { at, under, landmark } = found;
  return (
    <group>
      <Dot at={at} color="#ffffff" size={2} />
      {under && (
        <>
          <Line points={[units(at), units(under.point)]} color="#ffffff" lineWidth={2} depthTest={false} transparent renderOrder={22} />
          <Dot at={under.point} color="#38bdf8" size={2.6} />
        </>
      )}
      {landmark && (
        <>
          <Line points={[units(under?.point ?? at), units(landmark.point)]} color="#f59e0b" lineWidth={2} dashed dashSize={3 * mm} gapSize={2 * mm} depthTest={false} transparent renderOrder={22} />
          <Dot at={landmark.point} color="#f59e0b" size={3.4} />
          <Tag position={units(beyond(under?.point ?? at, landmark.point))} tone="amber">
            {landmark.name}
          </Tag>
        </>
      )}
    </group>
  );
}

const TAPE = "#0284c7";

/** The tape: along the skin where both points are on it, and the straight line. */
export function TapeMark({ ends, way }: { ends: Vec3[]; way: WayOnSkin | null }) {
  const points = useMemo(() => way?.points.map(units) ?? [], [way]);
  const middle = useMemo<Vec3 | null>(() => {
    if (!way || points.length < 2) return null;
    if (points.length === 2) return [(points[0][0] + points[1][0]) / 2, (points[0][1] + points[1][1]) / 2, (points[0][2] + points[1][2]) / 2];
    // half way along it, not among its corners
    const at = new Array<number>(points.length).fill(0);
    for (let i = 1; i < points.length; i++) at[i] = at[i - 1] + Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1], points[i][2] - points[i - 1][2]);
    return points[at.findIndex((length) => length >= at[at.length - 1] / 2)];
  }, [way, points]);
  return (
    <group>
      {(way ? [way.from, way.to] : ends).map((point, index) => (
        <Dot key={index} at={point} color={TAPE} size={2.2} />
      ))}
      {way && points.length > 1 && (
        <>
          {/* what the body hides of it stays faintly in sight */}
          <Line points={points} color={TAPE} lineWidth={3} depthTest={false} transparent opacity={way.skinMm === null ? 1 : 0.28} renderOrder={21} />
          {way.skinMm !== null && (
            <>
              <Line points={points} color={TAPE} lineWidth={4} renderOrder={6} {...beforeSkin} />
              <Line points={[units(way.from), units(way.to)]} color="#475569" lineWidth={1.4} dashed dashSize={3 * mm} gapSize={3 * mm} depthTest={false} transparent opacity={0.55} renderOrder={21} />
            </>
          )}
        </>
      )}
      {way && middle && (
        <Tag position={middle} tone="sky">
          {lengthText(way.skinMm ?? way.lineMm)}
        </Tag>
      )}
    </group>
  );
}

/** "Palpe e confirme": where the finger went, where the landmark lies under the skin and the way from one to the other. */
export function PalpateFeedback({ finger, landmark, name, way }: { finger: Vec3; landmark: Vec3; name: string; way: WayOnSkin | null }) {
  const points = useMemo(() => way?.points.map(units) ?? [], [way]);
  return (
    <group>
      <Dot at={way?.from ?? finger} color="#db2777" size={2.6} />
      {points.length > 1 && <Line points={points} color="#db2777" lineWidth={3} dashed dashSize={3 * mm} gapSize={2 * mm} depthTest={false} transparent renderOrder={22} />}
      {way && <Line points={[units(way.to), units(landmark)]} color="#ffffff" lineWidth={2} depthTest={false} transparent renderOrder={22} />}
      <Dot at={landmark} color="#22c55e" size={3.4} />
      {/* past the window over the bone */}
      <Tag position={units(beyond(way?.from ?? finger, landmark, 30))} tone="amber">
        {name}
        {way ? ` · erro ${lengthText(way.skinMm ?? way.lineMm)}` : ""}
      </Tag>
    </group>
  );
}
