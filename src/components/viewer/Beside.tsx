"use client";

import { useEffect, useRef, type RefObject } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import type { Landmark } from "@/lib/modelConfig";
import type { SectionResult } from "@/lib/sectioning";
import type { FrozenModel } from "./HybridModel";
import { PROBE_LAYER } from "./PinProbes";
import { SectionCaps } from "./SectionCaps";

/** A still copy of the model (HybridModel.freeze) with the faces of its cut and the point its view turned round. */
export type StillModel = FrozenModel & { section: SectionResult | null; facing: THREE.Vector3 | null; anchor: Landmark };

/** The side of a comparison that stays. It is taken from the model on the screen once that is asked for (`take`) and in place. */
export type Beside = {
  id: number;
  title: string;
  detail: string;
  model: StillModel | null;
  take: boolean;
};

/**
 * Two models seen by one camera. The still one stands in the same scene, hidden; in every frame it is drawn alone first
 * and its picture copied to a canvas of its own, then the live model is drawn as always. So both turn together, and the
 * labels, taps and tools of the live side know nothing of it.
 */
export function StillPass({ still, body, picture }: { still: StillModel; body: RefObject<THREE.Group | null>; picture: RefObject<HTMLCanvasElement | null> }) {
  const invalidate = useThree((state) => state.invalidate);
  const holder = useRef<THREE.Group>(null);
  // (put in by hand: the copy outlives this canvas, and goes on in the next one when the layout changes)
  useEffect(() => {
    const group = holder.current;
    group?.add(still.root);
    invalidate();
    return () => {
      if (still.root.parent === group) still.root.removeFromParent();
    };
  }, [still, invalidate]);
  useFrame(({ gl, scene, camera }) => {
    const [group, own, canvas] = [body.current, holder.current, picture.current];
    const context = canvas?.getContext("2d");
    if (group && own && canvas && context) {
      const live = group.children.filter((child) => child !== own && child.visible);
      live.forEach((child) => (child.visible = false));
      own.visible = true;
      // the body may have been turned for the view of the live side since the copy was made
      still.planes.forEach(({ rest, world }) => world.copy(rest).applyMatrix4(group.matrixWorld));
      camera.layers.disable(PROBE_LAYER); // (the pins ask the live picture what covers them)
      gl.render(scene, camera);
      const { width, height } = gl.domElement;
      if (canvas.width !== width || canvas.height !== height) Object.assign(canvas, { width, height });
      context.clearRect(0, 0, width, height);
      context.drawImage(gl.domElement, 0, 0);
      camera.layers.enable(PROBE_LAYER);
      own.visible = false;
      live.forEach((child) => (child.visible = true));
    }
    gl.render(scene, camera);
  }, 1);
  return (
    <group ref={holder} visible={false}>
      <SectionCaps section={still.section} planeNormal={still.facing} selected={null} />
    </group>
  );
}

/** A finger or the wheel on the still side turns the camera both share: it goes to the controls of the live canvas, which then hold the pointer. */
export function forward(event: PointerEvent | WheelEvent, to: HTMLElement | undefined) {
  if (!to) return;
  if (event instanceof WheelEvent) event.preventDefault();
  const Kind = event.constructor as new (type: string, init: PointerEventInit | WheelEventInit) => Event;
  to.dispatchEvent(new Kind(event.type, event));
}
