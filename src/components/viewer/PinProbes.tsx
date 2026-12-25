"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import type { Landmark } from "@/lib/modelConfig";
import type { PinState, PinStore, ProjectedPin } from "@/lib/pinStore";
import { mm } from "./shared";

/**
 * Pins know what covers their point. A few invisible triangles are drawn at the point, a little towards the viewer, and
 * a second time PROBE_NEAR_MM + FAR_MM towards the viewer; the graphics card answers (occlusion query) whether any of their
 * pixels passed the depth test. So the answer is that of the image: with the arm raised, the breast in any state, the
 * layers hidden, cut or see-through (what is see-through does not cover). It arrives a frame or two later, without
 * stalling the drawing, and costs a few triangles per pin.
 */
export const PROBE_NEAR_MM = 4;
const PROBE_MM = 2;
/** from far away (a model on a table) a probe is never smaller than this on the screen, or no pixel of it would be drawn */
const PROBE_PX = 1.5;
/** a point deeper than this behind the nearest surface is on the other side of the body */
const FAR_MM = 70;
/** drawn after the opaque meshes and before the see-through ones, which may write depth */
export const PROBE_ORDER = 1;
/** a layer of their own: the contact shadow on the floor, drawn by another camera, does not see them */
export const PROBE_LAYER = 1;

export type Probe = {
  mesh: THREE.Mesh;
  query: WebGLQuery | null;
  open: boolean;
  pending: boolean;
  passed: boolean;
  answered?: boolean;
  /** a picture was drawn while the answer about the one before was still pending: nothing is known of it */
  missed?: boolean;
};

export function makeProbe(gl: WebGL2RenderingContext, geometry: THREE.BufferGeometry, material: THREE.Material, camera: () => THREE.Camera, onIssued: () => void): Probe {
  const mesh = new THREE.Mesh(geometry, material);
  const probe: Probe = { mesh, query: gl.createQuery(), open: false, pending: false, passed: true };
  mesh.renderOrder = PROBE_ORDER;
  mesh.layers.set(PROBE_LAYER);
  mesh.scale.setScalar(PROBE_MM * mm);
  mesh.raycast = () => undefined;
  mesh.onBeforeRender = (_renderer, _scene, by) => {
    if (!probe.query || by !== camera()) return;
    if (probe.pending) {
      probe.missed = true;
      return;
    }
    gl.beginQuery(gl.ANY_SAMPLES_PASSED_CONSERVATIVE, probe.query);
    probe.open = true;
  };
  mesh.onAfterRender = () => {
    if (!probe.open) return;
    gl.endQuery(gl.ANY_SAMPLES_PASSED_CONSERVATIVE);
    probe.open = false;
    probe.pending = true;
    onIssued();
  };
  return probe;
}

/** Radius of a probe at this distance from the camera, on a picture `height` px high (units of the scene). */
export const probeRadius = (distance: number, camera: THREE.Camera, height: number) => Math.max(PROBE_MM * mm, (2 * PROBE_PX * distance) / (camera.projectionMatrix.elements[5] * height));

/** Projects the anchors to the pixels of the canvas (or of `over`, what lies over the camera of an AR session) on every rendered frame, and keeps the store's positions and states up to date. */
export function PinProjector({ anchors, courses, rotation, store, over }: { anchors: Map<string, Landmark>; courses?: Map<string, Landmark[]> | null; rotation: THREE.Euler; store: PinStore; over?: HTMLElement }) {
  const { gl: renderer, invalidate, camera } = useThree();
  const cameraRef = useRef<THREE.Camera>(camera);
  cameraRef.current = camera;
  /** the camera that draws the picture: in an AR session, that of the session */
  const eye = () => (renderer.xr.isPresenting ? renderer.xr.getCamera().cameras[0] : cameraRef.current);
  const [extraVersion, setExtraVersion] = useState(0);
  useEffect(() => store.onProbes(() => setExtraVersion((value) => value + 1)), [store]);
  const points = useMemo(() => {
    const all = new Map<string, Landmark>(store.extraProbes());
    anchors.forEach((point, key) => all.set(key, point));
    return all;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [anchors, store, extraVersion]);

  const timer = useRef(0);
  const probes = useRef(new Map<string, { near: Probe; far: Probe }>());
  const group = useMemo(() => new THREE.Group(), []);
  useEffect(() => {
    camera.layers.enable(PROBE_LAYER);
  }, [camera]);

  // answers are read once the browser has them, outside the drawing: only then the pins change
  const read = useRef(() => undefined as void);
  read.current = () => {
    timer.current = 0;
    const gl = renderer.getContext() as WebGL2RenderingContext;
    let waiting = false;
    let missed = false;
    const states = new Map<string, PinState>();
    probes.current.forEach(({ near, far }, key) => {
      for (const probe of [near, far]) {
        if (!probe.pending || !probe.query) continue;
        if (!gl.getQueryParameter(probe.query, gl.QUERY_RESULT_AVAILABLE)) {
          waiting = true;
          continue;
        }
        probe.passed = Boolean(gl.getQueryParameter(probe.query, gl.QUERY_RESULT));
        probe.pending = false;
      }
      if (!near.pending && !far.pending) states.set(key, near.passed ? "front" : far.passed ? "covered" : "far");
    });
    if (!waiting) {
      probes.current.forEach((both) => {
        for (const probe of [both.near, both.far]) {
          missed ||= Boolean(probe.missed);
          probe.missed = false;
        }
      });
    }
    store.setStates(states);
    store.waiting = waiting || missed;
    if (waiting) timer.current = window.setTimeout(() => read.current(), 24);
    // (what is on the screen came after the picture that was told of: it is drawn once more, to be told of too)
    else if (missed) invalidate();
  };
  const issued = () => {
    store.waiting = true;
    if (!timer.current) timer.current = window.setTimeout(() => read.current(), 24);
  };

  useEffect(() => {
    const gl = renderer.getContext() as WebGL2RenderingContext;
    const geometry = new THREE.OctahedronGeometry(1, 0);
    const material = new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false, transparent: true });
    const made = new Map<string, { near: Probe; far: Probe }>();
    points.forEach((_, key) => {
      const near = makeProbe(gl, geometry, material, eye, issued);
      const far = makeProbe(gl, geometry, material, eye, issued);
      group.add(near.mesh, far.mesh);
      made.set(key, { near, far });
    });
    probes.current = made;
    store.waiting = made.size > 0;
    invalidate();
    return () => {
      window.clearTimeout(timer.current);
      timer.current = 0;
      store.waiting = false;
      made.forEach(({ near, far }) => {
        for (const probe of [near, far]) {
          group.remove(probe.mesh);
          if (probe.query) gl.deleteQuery(probe.query);
        }
      });
      probes.current = new Map();
      geometry.dispose();
      material.dispose();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [points, renderer, group, invalidate]);

  const scratch = useMemo(() => ({ world: new THREE.Vector3(), towards: new THREE.Vector3(), screen: new THREE.Vector3(), from: new THREE.Vector3() }), []);
  useFrame(({ camera: by, size: page }) => {
    const size = over ? { width: over.clientWidth, height: over.clientHeight } : page;
    const { world, towards, screen, from } = scratch;
    from.setFromMatrixPosition(by.matrixWorld);
    if (!timer.current) store.waiting = false;
    let nearest = Infinity;
    points.forEach((point, key) => {
      const probe = probes.current.get(key);
      if (!probe) return;
      world.set(point[0], point[1], point[2]).applyEuler(rotation);
      towards.subVectors(from, world);
      const distance = towards.length();
      nearest = Math.min(nearest, distance);
      towards.divideScalar(distance || 1);
      probe.near.mesh.position.copy(world).addScaledVector(towards, Math.min(PROBE_NEAR_MM * mm, distance * 0.5));
      probe.far.mesh.position.copy(world).addScaledVector(towards, Math.min((PROBE_NEAR_MM + FAR_MM) * mm, distance * 0.5));
      const radius = probeRadius(distance, by, size.height);
      probe.near.mesh.scale.setScalar(radius);
      probe.far.mesh.scale.setScalar(radius);
    });
    const pins: ProjectedPin[] = [];
    const place = (point: Landmark): [number, number] => {
      screen.set(point[0], point[1], point[2]).applyEuler(rotation).project(by);
      return [((screen.x + 1) / 2) * size.width, ((1 - screen.y) / 2) * size.height];
    };
    anchors.forEach((point, key) => {
      const course = courses?.get(key)?.map(place);
      const [x, y] = place(point);
      pins.push({ key, x, y, visible: screen.z < 1 && screen.z > -1, state: store.stateOf(key), course });
    });
    store.setPins(pins, (by.projectionMatrix.elements[5] * size.height * mm) / (2 * nearest));
  });
  // the pins of the previous view leave with it
  useEffect(() => () => store.setPins([]), [store]);
  return <primitive object={group} />;
}
