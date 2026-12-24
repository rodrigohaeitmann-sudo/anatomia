"use client";

import { useEffect, useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import { endSwing, type Orbit } from "@/lib/orbit";
import type { PinStore } from "@/lib/pinStore";

declare global {
  interface Window {
    __viewer?: {
      /** the model is in place, nothing moves and the picture on the screen is the last one */
      ready: () => boolean;
      /** turns the camera from the framing of the view: degrees to its right and up, and a factor of the distance */
      orbit: (right: number, up: number, distance: number) => void;
      /** x and y in the pixels of the picture */
      pins: () => { key: string; state: string; visible: boolean; x: number; y: number }[];
      /** what is drawn, to be looked into by a check */
      scene: THREE.Scene;
      camera: THREE.Camera;
      /** the point it looks at */
      target: THREE.Vector3 | null;
      redraw: () => void;
    };
  }
}

/** ms without a new frame that count as a still picture */
const STILL_MS = 600;

/**
 * A handle for the automatic captures and checks of the app (scripts/app): it exists only with `?inspect` in the
 * address. They place the camera at exact angles and wait for the picture instead of for a fixed time.
 */
export function Inspector({ busy, store }: { busy: boolean; store: PinStore }) {
  const { camera, controls, invalidate, scene } = useThree();
  const last = useRef(0);
  const asked = useRef(0);
  const base = useRef<THREE.Vector3 | null>(null);
  const busyRef = useRef(busy);
  useEffect(() => {
    // the picture that counts is one drawn after the model is in place
    if (busyRef.current && !busy) {
      asked.current = performance.now();
      invalidate();
    }
    busyRef.current = busy;
  }, [busy, invalidate]);
  useFrame(() => {
    last.current = performance.now();
  });
  useEffect(() => {
    if (!new URLSearchParams(window.location.search).has("inspect")) return;
    const orbit = controls as unknown as Orbit | null;
    window.__viewer = {
      ready: () => !busyRef.current && !store.seeking && last.current > asked.current && performance.now() - last.current > STILL_MS,
      orbit: (right, up, distance) => {
        if (!orbit) return;
        endSwing(camera, orbit);
        base.current ??= camera.position.clone().sub(orbit.target);
        const spherical = new THREE.Spherical().setFromVector3(base.current);
        spherical.theta += THREE.MathUtils.degToRad(right);
        spherical.phi = THREE.MathUtils.clamp(spherical.phi - THREE.MathUtils.degToRad(up), 0.02, Math.PI - 0.02);
        spherical.radius *= distance;
        camera.position.copy(orbit.target).add(new THREE.Vector3().setFromSpherical(spherical));
        orbit.update();
        asked.current = performance.now();
        invalidate();
      },
      pins: () => store.pins.map(({ key, state, visible, x, y }) => ({ key, state, visible, x: Math.round(x), y: Math.round(y) })),
      scene,
      camera,
      target: orbit?.target ?? null,
      redraw: () => {
        asked.current = performance.now();
        invalidate();
      },
    };
    return () => {
      delete window.__viewer;
    };
  }, [camera, controls, invalidate, scene, store]);
  return null;
}
