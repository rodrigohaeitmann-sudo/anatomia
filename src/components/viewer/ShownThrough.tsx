"use client";

import { useEffect, useMemo } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import { PROBE_LAYER } from "./PinProbes";
import { isMesh, recordFor } from "./shared";

/** after the opaque meshes and before the see-through layers, which then lie over it */
const ORDER = 1.5;
const OPACITY = 0.5;

/**
 * The part of some structures (or meshes) that others cover, drawn pale over what covers it: a question can be about a
 * nerve under a muscle without taking the muscle away. It follows the meshes themselves: pose, breast, step and cut.
 */
export function ShownThrough({ root, about, color }: { root: THREE.Object3D; about: string[]; color: string }) {
  const invalidate = useThree((state) => state.invalidate);
  const { group, pairs, material } = useMemo(() => {
    const wanted = new Set(about);
    const group = new THREE.Group();
    const material = new THREE.MeshBasicMaterial({ color, transparent: true, opacity: OPACITY, depthWrite: false, depthFunc: THREE.GreaterDepth });
    const pairs: { source: THREE.Mesh; pale: THREE.Mesh }[] = [];
    root.traverse((source) => {
      if (!isMesh(source)) return;
      const record = recordFor(source);
      if (!record || record.tissue === "skin" || !(wanted.has(record.structure) || wanted.has(record.name))) return;
      const pale = new THREE.Mesh(source.geometry, material);
      pale.renderOrder = ORDER;
      pale.layers.set(PROBE_LAYER);
      pale.frustumCulled = false;
      pale.matrixAutoUpdate = false;
      pale.matrixWorldAutoUpdate = false;
      pale.raycast = () => undefined;
      group.add(pale);
      pairs.push({ source, pale });
    });
    return { group, pairs, material };
  }, [root, about, color]);

  useEffect(() => {
    invalidate();
    return () => material.dispose();
  }, [group, material, invalidate]);

  useFrame(() => {
    for (const { source, pale } of pairs) {
      let shown = source.visible;
      for (let above = source.parent; shown && above; above = above.parent) shown = above.visible;
      pale.visible = shown;
      if (!shown) continue;
      if (pale.geometry !== source.geometry) pale.geometry = source.geometry;
      pale.morphTargetInfluences = source.morphTargetInfluences;
      pale.matrixWorld.copy(source.matrixWorld);
      material.clippingPlanes = (source.material as THREE.Material).clippingPlanes;
    }
  });
  return <primitive object={group} />;
}
