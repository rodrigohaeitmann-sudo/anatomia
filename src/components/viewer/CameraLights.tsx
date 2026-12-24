"use client";

import { useEffect, useMemo, useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import { SHADOW_LENS, lampRadius } from "@/lib/softShadows";

/**
 * Lights that travel with the camera, as in an examination room where the lamp follows the examiner: the back, the
 * flank and the axilla are read in the same light as the front. The directions are those of the viewer (right, up,
 * towards the eye). The key light comes from the upper right and casts the shadows; a pale fill opens the side away
 * from it; a rim from behind parts the outline from the background; a warm bounce lifts what faces down.
 */
const KEY = new THREE.Vector3(0.6, 0.6, 0.53).normalize();
const FILL = new THREE.Vector3(-0.86, 0.18, 0.48).normalize();
const RIM = new THREE.Vector3(-0.42, 0.5, -0.76).normalize();
const BOUNCE = new THREE.Vector3(0.05, -0.7, 0.71).normalize();
/** distance of the key light from the point looked at (the whole model fits between it and the far plane) */
const REACH = 9;
/** half width of the shadow map: what the camera sees, in steps, so that the texels do not crawl while zooming */
const SHADOW = { min: 1.25, max: 4.25, step: 0.5, perDistance: 0.55 };

type Props = { intensity: { key: number; fill: number; rim: number; bounce: number }; shadows: boolean };

export function CameraLights({ intensity, shadows }: Props) {
  const { scene } = useThree();
  const key = useRef<THREE.DirectionalLight>(null);
  const fill = useRef<THREE.DirectionalLight>(null);
  const rim = useRef<THREE.DirectionalLight>(null);
  const bounce = useRef<THREE.DirectionalLight>(null);
  const target = useMemo(() => new THREE.Object3D(), []);
  const scratch = useMemo(() => ({ right: new THREE.Vector3(), up: new THREE.Vector3(), back: new THREE.Vector3(), looked: new THREE.Vector3(), eye: new THREE.Vector3() }), []);
  useEffect(() => {
    for (const light of [key, fill, rim, bounce]) if (light.current) light.current.target = target;
  }, [target]);
  useFrame(({ camera, controls }) => {
    const { right, up, back, looked, eye } = scratch;
    camera.updateMatrixWorld();
    camera.matrixWorld.extractBasis(right, up, back);
    // (in an AR session the camera measures the room in metres: its axes are not of length 1 here)
    for (const axis of [right, up, back]) axis.normalize();
    const orbit = controls as unknown as { target?: THREE.Vector3 } | null;
    if (orbit?.target) looked.copy(orbit.target);
    else looked.set(0, 0, 0);
    target.position.copy(looked);
    target.updateMatrixWorld();
    const put = (light: THREE.DirectionalLight | null, direction: THREE.Vector3) => {
      if (!light) return;
      light.position.copy(looked).addScaledVector(right, direction.x * REACH).addScaledVector(up, direction.y * REACH).addScaledVector(back, direction.z * REACH);
      light.updateMatrixWorld();
    };
    put(key.current, KEY);
    put(fill.current, FILL);
    put(rim.current, RIM);
    put(bounce.current, BOUNCE);
    // the reflections of the studio turn with the camera too
    scene.environmentRotation.y = Math.atan2(back.x, back.z);
    if (shadows && key.current) {
      const wanted = eye.setFromMatrixPosition(camera.matrixWorld).distanceTo(looked) * SHADOW.perDistance;
      const half = Math.min(SHADOW.max, Math.max(SHADOW.min, Math.ceil(wanted / SHADOW.step) * SHADOW.step));
      const lens = key.current.shadow.camera;
      if (lens.right !== half) {
        lens.left = lens.bottom = -half;
        lens.right = lens.top = half;
        lens.updateProjectionMatrix();
      }
      key.current.shadow.radius = lampRadius(half);
    }
  });
  return (
    <>
      <primitive object={target} />
      <directionalLight ref={key} intensity={intensity.key} castShadow={shadows} shadow-mapSize={[2048, 2048]} shadow-bias={-0.0002}>
        <orthographicCamera attach="shadow-camera" args={[-SHADOW.max, SHADOW.max, SHADOW.max, -SHADOW.max, SHADOW_LENS.near, SHADOW_LENS.far]} />
      </directionalLight>
      <directionalLight ref={fill} intensity={intensity.fill} color="#eeebe8" />
      <directionalLight ref={rim} intensity={intensity.rim} color="#fbf3ec" />
      <directionalLight ref={bounce} intensity={intensity.bounce} color="#ffd9c7" />
    </>
  );
}
