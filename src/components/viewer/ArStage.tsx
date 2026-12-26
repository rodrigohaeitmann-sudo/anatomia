"use client";

import { useEffect, useMemo, useRef, type RefObject } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import { TRUNK_AXIS, type ArRun } from "@/lib/ar";
import { calm } from "@/lib/calm";
import type { StillModel } from "./Beside";
import { mm } from "./shared";

/** metres of a unit of the scene */
const UNIT_M = 1e-3 / mm;
/** a surface counts as a table when its normal is no further than this from the vertical (its cosine) */
const LEVEL = 0.9;
/** ms in which the model turns to show the side of another view */
const TURN_MS = 800;
/** how often it is looked at what the lowest thing on the screen is (ms), and how fast the model comes down to it (1/s) */
const SOLE = { every: 500, rate: 5 };
/** the shadow under the thighs: half its width and its depth (mm), and how dark it is in the middle */
const SHADE = { width: 260, depth: 170, opacity: 0.42 };

/** The model on the screen, to be written for Quick Look: the heading of the side it shows, and a picture of it (data URL). */
export type ArCopy = StillModel & { yaw: number; picture: string };

const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
export const heading = (v: { x: number; z: number }) => Math.atan2(v.x, v.z);
/** the same direction as `angle`, less than half a turn from `near` */
const nearest = (angle: number, near: number) => near + THREE.MathUtils.euclideanModulo(angle - near + Math.PI, 2 * Math.PI) - Math.PI;

/** a dark spot that fades out to its border */
function softSpot() {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 128;
  const context = canvas.getContext("2d")!;
  const fade = context.createRadialGradient(64, 64, 0, 64, 64, 64);
  for (const at of [0, 0.35, 0.6, 0.8, 1]) fade.addColorStop(at, `rgba(30,22,20,${(1 - at) ** 1.6})`);
  context.fillStyle = fade;
  context.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(canvas);
}

const boxes = new WeakMap<object, { version: number; box: THREE.Box3 }>();
function boxOf(points: THREE.BufferAttribute | THREE.InterleavedBufferAttribute) {
  const { version } = "data" in points ? points.data : points;
  let known = boxes.get(points);
  if (known?.version !== version) boxes.set(points, (known = { version, box: new THREE.Box3().setFromBufferAttribute(points as THREE.BufferAttribute) }));
  return known.box;
}
/**
 * Height of the lowest thing that is shown, in the scene; a box is enough for it. The box is that of the shape a mesh has
 * now: the one three keeps holds every place a moving piece goes to, and the model would float over the table.
 */
function lowest(model: THREE.Object3D, but: THREE.Object3D) {
  const box = new THREE.Box3();
  let low = Infinity;
  model.traverseVisible((object) => {
    const { isMesh, geometry, matrixWorld, morphTargetInfluences: shares = [] } = object as THREE.Mesh;
    if (!isMesh || object === but || !geometry.attributes.position?.count) return;
    const shapes = (geometry.morphAttributes.position ?? []).map((shape, i) => ({ shape: boxOf(shape), share: shares[i] ?? 0 })).filter(({ share }) => share !== 0);
    const own = geometry.morphTargetsRelative ? 1 : 1 - shapes.reduce((sum, { share }) => sum + share, 0);
    const { min, max } = boxOf(geometry.attributes.position);
    box.min.copy(min).multiplyScalar(own);
    box.max.copy(max).multiplyScalar(own);
    for (const { shape, share } of shapes) {
      box.min.addScaledVector(shape.min, share);
      box.max.addScaledVector(shape.max, share);
    }
    low = Math.min(low, box.applyMatrix4(matrixWorld).min.y);
  });
  return low;
}

type Props = {
  run: ArRun;
  /** the model, turned as the view on the screen has it */
  body: RefObject<THREE.Group | null>;
  /** height of the floor of the page */
  floor: number;
  /** from what is looked at to the camera of the view: that side is turned to whoever holds the phone */
  from: THREE.Vector3;
  /** changes with every framing */
  signature: string;
};

/**
 * The scene in an AR session. The model stays as it is, in its own units, and it is the camera that is put into the scene:
 * it hangs on a rig that turns metres of the room into units of the scene (so nothing else needs to know, not the
 * shaders, the cuts, the labels or a tap). Until it is placed the rig is the room itself, in metres, with a ring where the
 * phone finds a level surface. From then on another view turns the model on its own axis, instead of moving the camera.
 */
export function ArStage({ run, body, floor, from, signature }: Props) {
  const { gl, scene, camera, controls, get } = useThree();
  const { session, control, onPhase } = run;
  const rig = useMemo(() => new THREE.Group(), []);
  /** where it stands (m), how it is turned (and on its way to `goal` since `since`), and what the panel asked for */
  const at = useRef({ spot: new THREE.Vector3(), turn: 0, start: 0, goal: 0, since: 0, yaw: 0, signature, wanted: false, lifted: false, anchor: null as XRAnchor | null, sole: floor, looked: 0 });
  const source = useRef<XRHitTestSource | null>(null);
  const phase = useRef(run.phase);
  const ring = useMemo(() => {
    const flat = (geometry: THREE.BufferGeometry, color: string, opacity: number) => {
      const mesh = new THREE.Mesh(geometry.rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color, transparent: true, opacity, depthTest: false, depthWrite: false, toneMapped: false, side: THREE.DoubleSide }));
      mesh.renderOrder = 30;
      return mesh;
    };
    const group = new THREE.Group();
    group.add(flat(new THREE.RingGeometry(0.066, 0.078, 56), "#ffffff", 0.95), flat(new THREE.CircleGeometry(0.066, 56), "#8A5864", 0.28), flat(new THREE.CircleGeometry(0.008, 24), "#ffffff", 0.95));
    group.visible = false;
    return group;
  }, []);
  const shade = useMemo(() => {
    const mesh = new THREE.Mesh(new THREE.PlaneGeometry(2 * SHADE.width * mm, 2 * SHADE.depth * mm).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ map: softSpot(), transparent: true, opacity: SHADE.opacity, depthWrite: false, toneMapped: false }));
    mesh.renderOrder = -1;
    mesh.raycast = () => undefined;
    return mesh;
  }, []);
  /** the foot of the axis, in the body */
  const foot = useMemo(() => new THREE.Vector3(TRUNK_AXIS.x * mm, floor, TRUNK_AXIS.z * mm), [floor]);
  const say = (next: ArRun["phase"]) => {
    if (phase.current === next) return;
    phase.current = next;
    onPhase(next);
  };

  // the camera of the page is lent to the room, and given back as it was
  useEffect(() => {
    const own = camera as THREE.PerspectiveCamera;
    const kept = { position: own.position.clone(), quaternion: own.quaternion.clone(), fov: own.fov, near: own.near, far: own.far };
    const orbit = controls as unknown as { enabled: boolean } | null;
    const model = body.current;
    const here = at.current;
    let live = true;
    scene.add(rig, ring);
    rig.add(own);
    model?.add(shade);
    shade.position.copy(foot);
    if (model) model.visible = false;
    if (orbit) orbit.enabled = false;
    // (in the room these are metres)
    Object.assign(own, { near: 0.03, far: 30 });
    gl.xr.setReferenceSpaceType("local");
    gl.xr.cameraAutoUpdate = false;
    // (glasses have no panel over the picture: there the hand puts it down)
    const select = () => {
      if (!session.domOverlayState) here.wanted = true;
    };
    session.addEventListener("select", select);
    (async () => {
      await gl.xr.setSession(session);
      const viewer = await session.requestReferenceSpace("viewer");
      const found = await session.requestHitTestSource?.({ space: viewer });
      if (live) source.current = found ?? null;
      else found?.cancel();
    })().catch(() => session.end().catch(() => undefined));
    return () => {
      live = false;
      session.removeEventListener("select", select);
      source.current?.cancel();
      source.current = null;
      here.anchor?.delete();
      scene.remove(rig, ring);
      own.removeFromParent();
      shade.removeFromParent();
      own.position.copy(kept.position);
      own.quaternion.copy(kept.quaternion);
      own.scale.set(1, 1, 1);
      Object.assign(own, { fov: kept.fov, near: kept.near, far: kept.far });
      own.updateProjectionMatrix();
      own.updateMatrixWorld();
      gl.xr.cameraAutoUpdate = true;
      if (model) model.visible = true;
      if (orbit) orbit.enabled = true;
      // (the page may have changed its size behind the camera, when the canvas could not)
      const { size, viewport } = get();
      gl.setPixelRatio(viewport.dpr);
      gl.setSize(size.width, size.height);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, gl, scene, camera, controls]);
  useEffect(
    () => () => {
      for (const mesh of [shade, ...ring.children] as THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial>[]) {
        mesh.geometry.dispose();
        mesh.material.map?.dispose();
        mesh.material.dispose();
      }
    },
    [shade, ring],
  );

  useEffect(() => {
    const own: ArRun["control"]["current"] = {
      place: () => {
        at.current.wanted = true;
      },
      lift: () => {
        at.current.lifted = true;
      },
      turn: (angle) => {
        at.current.turn -= angle;
        at.current.goal = at.current.turn;
      },
      // the canvas is told of a tap where it would have it: its ray leaves from the camera of the room
      tap: (x, y) => {
        const canvas = gl.domElement;
        const box = canvas.getBoundingClientRect();
        const init = { clientX: box.left + x * box.width, clientY: box.top + y * box.height, bubbles: true, cancelable: true, pointerId: 1, isPrimary: true, button: 0 };
        for (const type of ["pointerdown", "pointerup", "click"]) canvas.dispatchEvent(new PointerEvent(type, init));
      },
    };
    control.current = own;
    return () => {
      if (control.current === own) control.current = null;
    };
  }, [control, gl]);

  const scratch = useMemo(() => ({ point: new THREE.Vector3(), up: new THREE.Vector3(), quaternion: new THREE.Quaternion(), scale: new THREE.Vector3(), matrix: new THREE.Matrix4(), part: new THREE.Matrix4() }), []);
  // (before anything that asks where the camera is)
  useFrame((_, delta, frame?: XRFrame) => {
    const here = at.current;
    const model = body.current;
    const space = gl.xr.getReferenceSpace();
    const eyes = gl.xr.getCamera();
    const [eye, second] = eyes.cameras as THREE.PerspectiveCamera[];
    if (!frame || !space || !model || !eye) return;
    const { point, up, quaternion, scale, matrix, part } = scratch;
    /** the camera of the page goes where the phone is, seen from the rig (three does it only when it draws; and with one eye it leaves out the inverse) */
    const follow = () => {
      rig.updateMatrixWorld();
      eyes.projectionMatrixInverse.copy(eye.projectionMatrixInverse);
      gl.xr.updateCamera(camera as THREE.PerspectiveCamera);
      if (!second) return;
      // (for the two eyes of glasses three joins their fields, and takes metres for units of the scene: what is near would
      // not be drawn. A field a little wider than that of either does, and the camera of the page is the first eye)
      const { elements: field } = eyes.projectionMatrix.copy(eye.projectionMatrix);
      for (const [size, shift] of [[0, 8], [5, 9]]) {
        field[size] *= 0.9 / (1 + Math.abs(field[shift]));
        field[shift] = 0;
      }
      part.copy(rig.matrixWorld).invert().multiply(eye.matrixWorld).decompose(camera.position, camera.quaternion, camera.scale);
      camera.updateMatrixWorld(true);
      camera.projectionMatrix.copy(eye.projectionMatrix);
      camera.projectionMatrixInverse.copy(eye.projectionMatrixInverse);
    };
    /** the turn that shows the side of the view to who holds the phone, by the shorter way */
    const facing = () => nearest(heading(from) - heading({ x: camera.position.x - here.spot.x, z: camera.position.z - here.spot.z }), here.turn);
    if (here.lifted) {
      here.lifted = false;
      here.anchor?.delete();
      here.anchor = null;
      model.visible = false;
      say("seeking");
    }
    if (phase.current !== "placed") {
      rig.position.set(0, 0, 0);
      rig.quaternion.identity();
      rig.scale.setScalar(1);
      follow();
      const hit = source.current ? frame.getHitTestResults(source.current)[0] : undefined;
      const pose = hit?.getPose(space);
      if (pose) matrix.fromArray(pose.transform.matrix).decompose(point, quaternion, scale);
      const level = Boolean(pose) && up.set(0, 1, 0).applyQuaternion(quaternion).y > LEVEL;
      ring.visible = level;
      if (level) ring.position.copy(point);
      const wanted = here.wanted;
      here.wanted = false;
      if (!level || !wanted) {
        say(level ? "found" : "seeking");
        return;
      }
      here.spot.copy(point);
      here.turn = here.goal = facing();
      Object.assign(here, { yaw: model.rotation.y, signature });
      try {
        // (the phone goes on learning the room: an anchor stays with the table)
        hit!.createAnchor?.()?.then(
          (anchor) => {
            if (phase.current === "placed" && !here.anchor) here.anchor = anchor;
            else anchor.delete();
          },
          () => undefined,
        );
      } catch {
        // without anchors it stays where the ring was
      }
      ring.visible = false;
      model.visible = true;
      here.looked = 0;
      say("placed");
    }
    // it stands on what the view shows: the ribs alone do not float where the thighs would be under them
    const now = performance.now();
    if (now - here.looked > SOLE.every) {
      const low = lowest(model, shade);
      if (Number.isFinite(low)) {
        here.sole = low;
        if (!here.looked) foot.y = low;
      }
      here.looked = now;
    }
    foot.y += (here.sole - foot.y) * (1 - Math.exp(-SOLE.rate * Math.min(delta, 0.1)));
    shade.position.copy(foot);
    const kept = here.anchor && frame.getPose(here.anchor.anchorSpace, space);
    if (kept) here.spot.set(kept.transform.position.x, kept.transform.position.y, kept.transform.position.z);
    // a view turns the body for its own camera: in the room it stays as it was, and from there it goes round to the side of the view
    const by = model.rotation.y - here.yaw;
    for (const key of ["turn", "start", "goal", "yaw"] as const) here[key] += by;
    if (here.signature !== signature) Object.assign(here, { signature, start: here.turn, goal: facing(), since: calm() ? 0 : now });
    if (here.turn !== here.goal) {
      const t = Math.min(1, (now - here.since) / TURN_MS);
      here.turn = t < 1 ? here.start + (here.goal - here.start) * ease(t) : here.goal;
    }
    // from the room to the scene: the spot on the table goes to the foot of the axis of the trunk
    matrix.makeTranslation(point.copy(foot).applyEuler(model.rotation));
    const units = 1 / (UNIT_M * run.scale);
    matrix.multiply(part.makeScale(units, units, units));
    matrix.multiply(part.makeRotationY(here.turn));
    matrix.multiply(part.makeTranslation(-here.spot.x, -here.spot.y, -here.spot.z));
    matrix.decompose(rig.position, rig.quaternion, rig.scale);
    follow();
  }, -3);
  return null;
}
