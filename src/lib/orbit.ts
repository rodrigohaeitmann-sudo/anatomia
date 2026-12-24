import type * as THREE from "three";

/** The controls that turn the camera round the model, as far as the viewer touches them. */
export type Orbit = THREE.EventDispatcher<{ start: object }> & { target: THREE.Vector3; enableDamping: boolean; update: () => void };

/**
 * Ends the swing that a turn by hand leaves behind: the controls add it to the camera at every picture, also to one that
 * has just been taken somewhere else, and the new view would come out turned by it.
 */
export function endSwing(camera: THREE.Camera, orbit: Orbit) {
  const [position, target, damped] = [camera.position.clone(), orbit.target.clone(), orbit.enableDamping];
  orbit.enableDamping = false; // (without damping an update uses up all that is left)
  orbit.update();
  orbit.enableDamping = damped;
  camera.position.copy(position);
  orbit.target.copy(target);
}
