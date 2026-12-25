"use client";

import { useEffect, useMemo, useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import type { Landmark } from "@/lib/modelConfig";
import type { PinStore } from "@/lib/pinStore";
import { makeProbe, PROBE_NEAR_MM, probeRadius, type Probe } from "./PinProbes";
import { mm } from "./shared";

/** a point whose neighbours are hidden is only seen through a gap: it counts as this much further away (mm) */
const GAP_MM = 15;
/** for the wall of a space, told anywhere on it, a place in the open is worth a longer way */
const WALL_GAP_MM = 50;
const NEIGHBOURS = 4;
/** places a covered label looks at */
const PLACES = 100;
/** the places may change again and again, while a cut is dragged along the model: the search waits this long (ms) for them */
const WAIT = 200;

/** The nearest of the points that are seen; the first is the one that was asked for. */
export function nearestSeen(points: Landmark[], seen: boolean[], gapMm = GAP_MM): number {
  const apart = (a: Landmark, b: Landmark) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) / mm;
  let best = -1;
  let least = Infinity;
  points.forEach((point, i) => {
    if (!seen[i]) return;
    const near = points
      .map((other, k) => [k === i ? Infinity : apart(point, other), k] as const)
      .sort((a, b) => a[0] - b[0])
      .slice(0, NEIGHBOURS);
    const score = apart(points[0], point) + (gapMm * near.filter(([, k]) => !seen[k]).length) / (near.length || 1);
    if (score < least) [least, best] = [score, i];
  });
  return best;
}

/**
 * A label is given at the point where its structure is best told, but in the view something else may lie before it. Once
 * nothing moves any more, the points that turn out to be covered look for the nearest place of the same mesh that is seen:
 * the graphics card answers, as for the pins (PinProbes.tsx), so with the skin open, the breast hanging or the arm raised
 * the answer is that of the image. It is done once for each view: when the user turns the model the pins stay.
 */
export function PinSeeker({ places, rotation, store, onFound }: { places: Map<string, (count: number) => Landmark[]>; rotation: THREE.Euler; store: PinStore; onFound: (points: Map<string, Landmark>) => void }) {
  const { gl: renderer, invalidate, camera } = useThree();
  const cameraRef = useRef<THREE.Camera>(camera);
  cameraRef.current = camera;
  const done = useRef(onFound);
  done.current = onFound;
  const group = useMemo(() => new THREE.Group(), []);
  const work = useRef<(() => void) | null>(null);

  useEffect(() => {
    const gl = renderer.getContext() as WebGL2RenderingContext;
    const geometry = new THREE.OctahedronGeometry(1, 0);
    const material = new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false, transparent: true });
    let round: { key: string; points: Landmark[]; probes: Probe[] }[] = [];
    let timer = 0;
    let latest = 0;
    let drawn = false;
    let over = false;
    let ready = false;
    const world = new THREE.Vector3();
    const towards = new THREE.Vector3();
    const clear = () => {
      round.forEach(({ probes }) => probes.forEach(({ mesh, query }) => {
        group.remove(mesh);
        if (query) gl.deleteQuery(query);
      }));
      round = [];
    };
    const read = () => {
      window.clearTimeout(latest);
      window.clearTimeout(timer);
      timer = latest = 0;
      const probes = round.flatMap((item) => item.probes);
      for (const probe of probes) {
        if (!probe.pending || !probe.query || !gl.getQueryParameter(probe.query, gl.QUERY_RESULT_AVAILABLE)) continue;
        probe.passed = Boolean(gl.getQueryParameter(probe.query, gl.QUERY_RESULT));
        probe.pending = false;
        probe.answered = true;
      }
      if (probes.some((probe) => !probe.answered)) {
        // (what lies off the screen is never drawn, so nothing is told of it)
        if (probes.some((probe) => probe.pending)) timer = window.setTimeout(read, 24);
        else probes.forEach((probe) => !probe.answered && ((probe.passed = false), (probe.answered = true)));
        if (timer) return;
      }
      const told = round.map(({ key, points, probes: own }) => ({ key, points, seen: own.map((probe) => probe.passed) }));
      clear();
      if (told.every(({ points }) => points.length === 1)) {
        // the points that were asked for: only those that are covered look further
        const covered = told.filter(({ seen }) => !seen[0]).map(({ key }) => ({ key, points: places.get(key)!(PLACES) }));
        if (covered.some(({ points }) => points.length > 1)) return ask(covered.filter(({ points }) => points.length > 1));
        return finish(new Map());
      }
      finish(new Map(told.flatMap(({ key, points, seen }) => {
        const at = nearestSeen(points, seen, key.startsWith("wall:") ? WALL_GAP_MM : GAP_MM);
        return at > 0 ? [[key, points[at]] as const] : [];
      })));
    };
    const finish = (found: Map<string, Landmark>) => {
      over = true;
      store.seeking = false;
      // (the picture with the labels at their new places is still to come)
      store.waiting ||= found.size > 0;
      done.current(found);
    };
    const ask = (items: { key: string; points: Landmark[] }[]) => {
      const by = cameraRef.current;
      round = items.map(({ key, points }) => ({
        key,
        points,
        probes: points.map((point) => {
          const probe = makeProbe(gl, geometry, material, () => cameraRef.current, () => {
            if (!timer) timer = window.setTimeout(read, 24);
          });
          world.set(point[0], point[1], point[2]).applyEuler(rotation);
          towards.subVectors(by.position, world);
          const distance = towards.length();
          probe.mesh.position.copy(world).addScaledVector(towards, Math.min(PROBE_NEAR_MM * mm, distance * 0.5) / (distance || 1));
          probe.mesh.scale.setScalar(probeRadius(distance, by, renderer.domElement.clientHeight || 600));
          group.add(probe.mesh);
          return probe;
        }),
      }));
      drawn = false;
      invalidate();
    };

    const last = new THREE.Matrix4();
    let still = 0;
    store.seeking = true;
    work.current = () => {
      if (!ready || over) return;
      if (round.length) {
        // once the picture with the places in it is drawn, however long that takes: when none of them is on the screen no
        // answer ever starts the reading
        if (!drawn) latest = window.setTimeout(read, 100);
        drawn = true;
        return;
      }
      const now = cameraRef.current.matrixWorld;
      still = last.equals(now) ? still + 1 : 0;
      last.copy(now);
      if (still < 2) return invalidate();
      if (!places.size) return finish(new Map());
      ask([...places].map(([key, find]) => ({ key, points: find(1) })));
    };
    const wait = window.setTimeout(() => {
      ready = true;
      invalidate();
    }, WAIT);
    return () => {
      window.clearTimeout(wait);
      window.clearTimeout(timer);
      window.clearTimeout(latest);
      store.seeking = false;
      over = true;
      work.current = null;
      clear();
      geometry.dispose();
      material.dispose();
    };
  }, [places, rotation, renderer, group, invalidate, store]);
  useFrame(() => work.current?.());
  return <primitive object={group} />;
}
