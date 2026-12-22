"use client";

import { useMemo, useRef } from "react";
import { ContactShadows } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";

const OPACITY = 0.45;
/** downward component of the direction of view from which the floor starts to show, and shows in full */
const SEEN = { from: 0.1, full: 0.42 };
/** frames drawn after each change of the model (the scene is drawn once more for it); orbiting reuses the shadow */
const FRAMES = 45;

/**
 * Shadow on the floor under the thighs. Seen level the floor is a line and the shadow would read as a grey bar behind
 * the body, so it fades as the eye comes down to it.
 */
export function FloorShadow({ y }: { y: number }) {
  const group = useRef<THREE.Group>(null);
  const direction = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera }) => {
    const floor = group.current?.children[0] as THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial> | undefined;
    if (!floor) return;
    const seen = THREE.MathUtils.smoothstep(-camera.getWorldDirection(direction).y, SEEN.from, SEEN.full);
    floor.material.opacity = OPACITY * seen;
    floor.visible = seen > 0;
  });
  return <ContactShadows ref={group} position={[0, y, 0]} opacity={0} scale={9} blur={2.6} far={5} frames={FRAMES} />;
}
