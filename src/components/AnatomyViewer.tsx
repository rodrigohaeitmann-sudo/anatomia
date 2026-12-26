"use client";

import { Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type MutableRefObject } from "react";
import { OrbitControls } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Shirt } from "lucide-react";
import { createPortal } from "react-dom";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import type { PackView, ViewOrientation } from "@/data/packs";
import { surgicalSpaces } from "@/data/surgicalSpaces";
import { modelLandmarks as L, modelMeshes, modelStructures, type Landmark, type ModelMeshRecord } from "@/lib/modelConfig";
import type { Palpation } from "@/lib/palpation";
import { computeSection, sectionPlane, type SectionAxis, type SectionResult } from "@/lib/sectioning";
import { cutFaceOf } from "@/lib/sectionPlaces";
import { defaultStudy, hiddenByLayer, skeleton, type CutState, type DissectionState, type PickInfo, type RulerEnd, type SkinAnchor, type StructureVisibility, type StudyState, type ViewMode } from "@/lib/viewerTypes";
import { landmarkById, layerAttachments, layerFibres, layerLandmarks, partById, perforatorZones, regionByStructure, skinMarkings, type LayerAttachment, type Zone } from "@/lib/anatomyLayers";
import { manipulations as manipulationDefs } from "@/data/surgicalSpaces";
import { boneMatrices, loadPose, posedLandmark, variantOf } from "@/lib/armPoses";
import type { BreastSide } from "@/lib/breastMap";
import { planPieceStructures, plansOf } from "@/lib/breastAnatomy";
import { breastLevel, breastStateAt, displacePoints, loadBreastSides, type BreastSideId } from "@/lib/breastStates";
import { ARM_SKIN, showsArms, skinPartOf, skinPartShown, THIGHS_CUT_MM, TRUNK_SKIN } from "@/lib/skinParts";
import { skinUniforms } from "@/lib/skinShader";
import { heldInBody, isReconstruction, stepArrows, stepFramesOf, stepReplacesOf, stepSkinIdsOf, stepStructuresOf, stepSurfaceIdsOf } from "@/lib/mammaplastySteps";
import { hiddenInSteps } from "@/lib/surgeryVisibility";
import { frameWeight, type StepPlayer } from "@/lib/stepPlayer";
import { endSwing, type Orbit } from "@/lib/orbit";
import type { Area, PinRoom } from "@/lib/pinLayout";
import { PinStore } from "@/lib/pinStore";
import type { ArRun } from "@/lib/ar";
import { calm } from "@/lib/calm";
import { nextFrame } from "@/lib/frames";
import type { ModelFile } from "@/lib/modelFile";
import type { DrawingReference } from "@/lib/drawingReferences";
import { AttachmentAreas, FibreLines, LandmarkDots, PerforatorZones, QuizFeedback, RegionHighlight, SkinMarkings, skinMarkNames, useLayerBuffers } from "./viewer/StudyLayers";
import { typing } from "@/components/ui/focus";
import { Circ } from "@/components/ui/kit";
import { askedColor, viewAnnotations, wallColor, type AnnotationEntry, type LabelMode } from "@/lib/annotations";
import { annotationAnchors, askedPoint, labelCourses, labelPlaces, PackOverlay, SelectionMarker, SpaceOverlay, type AnnotationProps, type Sight } from "./viewer/Guides";
import { ArStage, heading, type ArCopy } from "./viewer/ArStage";
import { forward, StillPass, type Beside, type StillModel } from "./viewer/Beside";
import { CameraLights } from "./viewer/CameraLights";
import { FloorShadow } from "./viewer/FloorShadow";
import { Inspector } from "./viewer/Inspector";
import { LoadingModel, NextModel, NoModel, PictureTaker, SteadyTurning, ViewerGuard, type Picture } from "./viewer/ModelSwap";
import { PinOverlay } from "./viewer/PinOverlay";
import { ShownThrough } from "./viewer/ShownThrough";
import { PinProjector } from "./viewer/PinProbes";
import { PinSeeker } from "./viewer/PinSeeker";
import { HybridModel, superficialForCut, type ModelHandle, type PlaneSet } from "./viewer/HybridModel";
import { SectionCaps } from "./viewer/SectionCaps";
import { FingerMark, lensMm, PalpateFeedback, SkinLens, TapeMark } from "./viewer/SkinTools";
import { DrawnMark, SkinPen } from "./viewer/SkinPen";
import { useSkinTools, type DrawingTold, type DrawnInput } from "./viewer/useSkinTools";
import type { Presence, WayOnSkin } from "./viewer/bodyNow";
import { isMesh, meshRecordByName, mm, resolvePoint, structureById, v3 } from "./viewer/shared";

/** the section and its plane: a place of the model, and how far along it (0 to 1) */
export type SectionReport = { result: SectionResult; axis: SectionAxis; positionModel: number; at: number } | null;
/** Skin of the step-by-step views: as each view draws it, or always opaque or see-through (the user's choice). */
export type SkinMode = "auto" | "opaque" | "translucent";
type Motion = { technique: string; from: number; to: number; level: number; active: boolean; end: number };
/** `from`: the side it is seen from (model space), when it is not that of the view; `distance`: as in a view (1: a whole breast) */
export type FocusRequest = { structure: string; nonce: number; point?: Landmark; from?: Landmark; distance?: number } | null;
/** The landmark a question asks for: to be touched on the bone, or under the skin ("palpe e confirme"). */
export type QuizTarget = { kind: "landmark" | "palpate"; id: string; name: string; guess: Landmark | null; finger: SkinAnchor | null };
/**
 * What a question with options is about (src/lib/quizQuestions.ts): coloured and always shown, and pointed at by a pin
 * with a question mark, or with its name once it was answered.
 */
export type AskedStructure = { about: string[]; pin: string | null; name: string | null };
/** "Desenhar na pele": the lines so far and, once it is to be compared, the reference they are measured against. */
export type DrawingRequest = { strokes: SkinAnchor[][]; reference: DrawingReference | null; compared: boolean };
/** personal note pinned to a point of the model (drawn as a rose pin with a pen) */
export type NotePin = { key: string; point: Landmark; text: string };

type AnatomyViewerProps = {
  view: PackView;
  viewKey: string;
  caption: string;
  visibility: StructureVisibility;
  viewMode: ViewMode;
  /** each new value puts the camera back where the view has it */
  frameSignal: number;
  /** the model on the screen, and the better one that may take its place */
  file: ModelFile;
  lowPower: boolean;
  cut: CutState;
  dissection: DissectionState;
  selected: string | null;
  focus: FocusRequest;
  onSelect: (structure: string | null, info?: PickInfo) => void;
  /** opens the structure card (pins' "Ver ficha"); defaults to onSelect */
  onOpenDetails?: (structure: string) => void;
  onSection: (report: SectionReport) => void;
  /** "mobile": compact pins and touch framing; "desktop": full labels. The canvas always fills its container. */
  layout?: "desktop" | "mobile";
  labelMode?: LabelMode;
  activePin?: string | null;
  onPin?: (key: string | null) => void;
  /** screen area covered by floating UI (px), used to keep the model centred in what is visible */
  insets?: PinRoom["insets"];
  study?: StudyState;
  selectedPart?: string | null;
  selectedLandmark?: string | null;
  /** muscle whose attachment areas are on screen (drawn see-through) */
  attachmentFocus?: string | null;
  /** reviewed landmark status / corrected positions */
  review?: Record<string, { status: string; point?: Landmark } | undefined>;
  /** the tool Palpar: the spot of the skin under the finger, and what lies there */
  finger?: SkinAnchor | null;
  onPalpation?: (found: Palpation | null) => void;
  rulerEnds?: RulerEnd[];
  onRuler?: (way: WayOnSkin | null) => void;
  quiz?: QuizTarget | null;
  asked?: AskedStructure | null;
  /** the way along the skin from the finger to the landmark that was asked for */
  onExam?: (way: WayOnSkin | null) => void;
  drawing?: DrawingRequest | null;
  /** lines the pen has just drawn */
  onStrokes?: (strokes: SkinAnchor[][]) => void;
  /** length of what was drawn, and how it compares */
  onDrawing?: (told: DrawingTold | null) => void;
  onPickLandmark?: (id: string, info?: PickInfo) => void;
  onPickAttachment?: (item: LayerAttachment) => void;
  /** upper-limb pose id (build_poses.py) or null for the anatomical position; changes are animated */
  pose?: string | null;
  onPoseSettled?: (pose: string | null) => void;
  /** breast state id (src/data/breastModel.json: ptosis grades) or null for the breast as scanned; changes are animated */
  breast?: string | null;
  onBreastSettled?: (state: string | null) => void;
  /** step-by-step views: skin as drawn, or forced opaque or see-through; the toggle shows when onSkinMode is given */
  skinMode?: SkinMode;
  onSkinMode?: (mode: SkinMode) => void;
  /** step-by-step views: told where the sequence is, and commands it (the timeline) */
  player?: StepPlayer;
  /** a comparison: one side of the screen keeps a still copy of the model, and the other goes on as before */
  beside?: Beside | null;
  onStill?: (id: number, model: StillModel) => void;
  onSwapSides?: () => void;
  onEndComparison?: () => void;
  /** what the live side of a comparison belongs to (its pack) */
  detail?: string;
  /** the model on a table, in the picture of the phone's camera */
  ar?: ArRun | null;
  /** gives a still copy of what is on the screen (the caller disposes of it); null while it is not in place */
  grab?: MutableRefObject<(() => ArCopy | null) | null>;
  /** structures the user made see-through (ficha: Transparência) */
  userTranslucent?: string[];
  /** the user's notes on this view */
  notePins?: NotePin[];
  onOpenNote?: (key: string) => void;
};

const POSE_MS = 950;
/** animation time per breast level (one ptosis grade), and its ceiling */
const BREAST_MS = 700;
const BREAST_MAX_MS = 1500;
/** animation time per key frame of a step-by-step sequence, and its ceiling */
const SURGERY_MS = 1500;
const SURGERY_MAX_MS = 4500;
/** height of the floor the figure stands on: just below the cut faces of the thighs */
const FLOOR = THIGHS_CUT_MM * mm - 0.02;
const emptyAnchors = new Map<string, Landmark>();
const noInsets = { top: 0, bottom: 0, right: 0 };
/** what the bars over the camera of an AR session take (ArOverlay.tsx) */
const AR_BARS = { top: 76, bottom: 150 };
/** width of the picture of the view that opens Quick Look (px), and the colour behind the model in it */
const AR_PICTURE = 640;
const AR_PAPER = "#F8F2E9";
const emptyNotes: NotePin[] = [];
const ASKED_PIN = "asked";
const noEnds: RulerEnd[] = [];
/** pen lines, measures and limits: what a drawing on the skin is about, not to be seen before it is compared */
const inked = new Set(modelStructures.filter((item) => item.meshNames.length > 0 && item.meshNames.every((name) => meshRecordByName.get(name)?.tissue === "marking")).map((item) => item.id));
const noTint = new Map<string, string>();
const none = new Set<string>();
const skinOnly = new Set([TRUNK_SKIN]);
/** the bones of the arms, which stand alone when the skin of the arms is not shown */
const armBones = new Set(modelMeshes.filter((mesh) => mesh.tissue === "bone" && /humerus|radius|ulna/i.test(mesh.sourceName)).map((mesh) => mesh.name));
/** what is seen while the skin is felt: the skin, and the skeleton in the window over the finger */
const feltAlways = [...skeleton, TRUNK_SKIN, "nipple-areola", "contralateral-breast"];
const noteColor = "#8A5864";
const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

/**
 * The model's anterior faces +Z and the operative (right) side lies towards -X. Each orientation turns
 * the model (yaw) so the region of interest faces a camera placed on the +X/+Z side.
 */
const orientations: Record<ViewOrientation, { yaw: number; offset: Landmark }> = {
  anterior: { yaw: -0.15, offset: [-3.6, 2.05, 4.2] },
  anterolateral: { yaw: 0.08, offset: [-3.6, 2.05, 4.2] },
  // in front of the operated breast, a little to its side, at the height of the nipple (shape and lower pole)
  frontal: { yaw: -0.15, offset: [-2.6, 0.45, 5.2] },
  // from in front and below the operated breast: the lower pole, the fold and the sutures of an inverted T
  inferior: { yaw: -0.15, offset: [-2.3, -2.3, 4.8] },
  lateral: { yaw: 2.23, offset: [2.9, 1.7, 3.7] },
  // true profile at eye level (the nipple is read against the inframammary fold: no looking down on it)
  profile: { yaw: 2.23, offset: [3.0, 0.15, 3.83] },
  axillary: { yaw: 2.21, offset: [2.2, 1.7, 3.0] },
  posterior: { yaw: -2.47, offset: [4.1, 2.2, 5.2] },
  posterolateral: { yaw: 3.03, offset: [4.1, 2.2, 5.2] },
};

function framing(orientation: ViewOrientation, anchor: Landmark, distanceScale = 1, from?: Landmark, turn?: [right: number, up: number]) {
  const preset = orientations[orientation];
  const rotation = new THREE.Euler(0, preset.yaw, 0);
  const target = v3(anchor).applyEuler(rotation);
  const offset = v3(preset.offset);
  if (from) offset.copy(v3(from).applyEuler(rotation).setLength(offset.length()));
  else if (turn) {
    const { radius, theta, phi } = new THREE.Spherical().setFromVector3(offset);
    offset.setFromSphericalCoords(radius, THREE.MathUtils.clamp(phi - THREE.MathUtils.degToRad(turn[1]), 0.02, Math.PI - 0.02), theta + THREE.MathUtils.degToRad(turn[0]));
  }
  return { rotation, target, position: target.clone().add(offset.multiplyScalar(distanceScale)) };
}

/**
 * Tone mapping and light (docs/plano-pele-habito-vasos.md, phase G). "neutral" (Khronos PBR Neutral) keeps the colours
 * of the tissues and the contrast of the volumes; "?tm=aces" in the address brings back the earlier filmic look, for
 * side-by-side comparison.
 */
type Look = { toneMapping: THREE.ToneMapping; exposure: number; environment: number; hemisphere: number; lights: { key: number; fill: number; rim: number; bounce: number }; skinSaturation: number };
const LOOKS: Record<"neutral" | "aces", Look> = {
  neutral: { toneMapping: THREE.NeutralToneMapping, exposure: 1.0, environment: 0.45, hemisphere: 0.3, lights: { key: 2.1, fill: 0.5, rim: 0.9, bounce: 0.3 }, skinSaturation: 0.8 },
  aces: { toneMapping: THREE.ACESFilmicToneMapping, exposure: 1.05, environment: 0.55, hemisphere: 0.4, lights: { key: 2, fill: 0.6, rim: 1, bounce: 0.35 }, skinSaturation: 1 },
};
const lookOf = (): Look => (typeof window !== "undefined" && new URLSearchParams(window.location.search).get("tm") === "aces" ? LOOKS.aces : LOOKS.neutral);

function StudioEnvironment({ intensity }: { intensity: number }) {
  const { gl, scene } = useThree();
  useEffect(() => {
    const pmrem = new THREE.PMREMGenerator(gl);
    const environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    scene.environment = environment;
    scene.environmentIntensity = intensity;
    return () => {
      scene.environment = null;
      environment.dispose();
      pmrem.dispose();
    };
  }, [gl, scene, intensity]);
  return null;
}

/** width over height of the canvas of an upright phone, for which the views say how far the camera stands back */
const PHONE_SHAPE = 0.5;
/** ... and of a canvas on which none of them needs to */
const WIDE_SHAPE = 0.8;

type Place = { position: THREE.Vector3; target: THREE.Vector3 };
const UP = new THREE.Vector3(0, 1, 0);

/** Takes the camera to another place, round what it looks at and not through the body. Returns what stops it on the way. */
function travel(camera: THREE.Camera, orbit: Orbit, goal: Place, ms: number, invalidate: () => void, done?: () => void) {
  endSwing(camera, orbit);
  const from = new THREE.Spherical().setFromVector3(camera.position.clone().sub(orbit.target));
  const to = new THREE.Spherical().setFromVector3(goal.position.clone().sub(goal.target));
  const turn = THREE.MathUtils.euclideanModulo(to.theta - from.theta + Math.PI, 2 * Math.PI) - Math.PI;
  const start = performance.now();
  const fromTarget = orbit.target.clone();
  const now = new THREE.Spherical();
  // half the way round the body takes some more time
  const lasts = ms * (1 + (0.6 * Math.abs(turn)) / Math.PI);
  let frame = 0;
  const step = (time: number) => {
    const t = calm() ? 1 : Math.min(1, Math.max(0, (time - start) / lasts));
    const k = ease(t);
    now.set(THREE.MathUtils.lerp(from.radius, to.radius, k), THREE.MathUtils.lerp(from.phi, to.phi, k), from.theta + turn * k);
    orbit.target.lerpVectors(fromTarget, goal.target, k);
    camera.position.setFromSpherical(now).add(orbit.target);
    orbit.update();
    invalidate();
    if (t < 1) frame = requestAnimationFrame(step);
    else done?.();
  };
  frame = requestAnimationFrame(step);
  return () => cancelAnimationFrame(frame);
}

/**
 * Puts the camera where the view asks for it, or takes it there: always in the steps of a surgery (`smooth`), and when the
 * frame of the same scene is asked for again and nothing has shifted it (`settled`). When only the `stage` changes, the
 * side the user looks from stays: the camera goes along with what the view looks at, as near as the view is. The same when
 * the canvas gets another shape (a panel opens, the window is resized): only how far `back` the camera stands changes.
 */
function CameraDirector({ frame, signature, stage, scene, back, smooth, settled }: { frame: Place & { rotation: THREE.Euler }; signature: string; stage: string; scene: string; back: number; smooth: boolean; settled: boolean }) {
  const { camera, controls, invalidate } = useThree();
  const last = useRef<{ signature: string; scene: string; back: number; frame: Place & { rotation: THREE.Euler } } | null>(null);
  /** where it is going, while it is on its way */
  const goingTo = useRef<Place | null>(null);
  // (before the next picture: the body has turned for the new view already)
  useLayoutEffect(() => {
    const orbit = controls as unknown as Orbit | null;
    const was = last.current;
    last.current = orbit && { signature, scene, back, frame };
    const goal = { position: frame.position.clone(), target: frame.target.clone() };
    const resized = Boolean(was && was.signature === signature && was.scene === scene && was.back !== back);
    if (orbit && was && (smooth || resized)) {
      const now = goingTo.current ?? { position: camera.position.clone(), target: orbit.target.clone() };
      // the body turns under the camera between two sides: the camera goes round with it, and then on from there
      const turned = frame.rotation.y - was.frame.rotation.y;
      if (turned) [camera.position, orbit.target].forEach((point) => point.applyAxisAngle(UP, turned));
      if (was.signature === signature) {
        goal.target.copy(now.target).add(frame.target).sub(was.frame.target);
        const nearer = frame.position.distanceTo(frame.target) / was.frame.position.distanceTo(was.frame.target);
        goal.position.copy(now.position).sub(now.target).multiplyScalar(nearer).add(goal.target);
      }
    }
    // the first framing of a canvas is put at once, and so is the one of another shape, or the camera goes on to it
    if (!orbit || !was || calm() || (resized ? !goingTo.current : !(smooth || (settled && was.scene === scene)))) {
      goingTo.current = null;
      if (orbit) endSwing(camera, orbit);
      camera.position.copy(goal.position);
      if (orbit) {
        orbit.target.copy(goal.target);
        orbit.update();
      } else {
        camera.lookAt(goal.target);
      }
      invalidate();
      return;
    }
    if (camera.position.distanceTo(goal.position) < 1e-3 && orbit.target.distanceTo(goal.target) < 1e-3) return;
    goingTo.current = goal;
    const stop = travel(camera, orbit, goal, 900, invalidate, () => (goingTo.current = null));
    // who takes hold of the model has it
    const taken = () => {
      stop();
      goingTo.current = null;
    };
    orbit.addEventListener("start", taken);
    return () => {
      stop();
      orbit.removeEventListener("start", taken);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signature, stage, back, controls]);
  return null;
}

/**
 * Arrows of the motion of a surgical step (src/data/mammaplastySteps.json): each grows from where a part was to where
 * it goes while its step plays, stays a moment once the step is over, then fades.
 */
function MotionArrows({ motion, technique }: { motion: MutableRefObject<Motion>; technique: string | null }) {
  const invalidate = useThree((state) => state.invalidate);
  const group = useMemo(() => {
    const root = new THREE.Group();
    for (const arrow of technique ? stepArrows(technique) : []) {
      const material = new THREE.MeshBasicMaterial({ color: arrow.color, transparent: true, opacity: 0, depthTest: false, depthWrite: false });
      const shaft = new THREE.Mesh(new THREE.CylinderGeometry(0.9 * mm, 0.9 * mm, 1, 10), material);
      const head = new THREE.Mesh(new THREE.ConeGeometry(2.6 * mm, 7 * mm, 14), material);
      shaft.renderOrder = head.renderOrder = 20;
      const item = new THREE.Group();
      item.add(shaft, head);
      item.visible = false;
      item.userData = { frame: arrow.frame, shaft, head, material, from: v3(arrow.from), to: v3(arrow.to) };
      root.add(item);
    }
    return root;
  }, [technique]);
  useEffect(
    () => () =>
      group.traverse((object) => {
        if (!isMesh(object)) return;
        object.geometry.dispose();
        (object.material as THREE.Material).dispose();
      }),
    [group],
  );
  const scratch = useMemo(() => ({ up: new THREE.Vector3(0, 1, 0), dir: new THREE.Vector3(), turn: new THREE.Quaternion() }), []);
  useFrame(() => {
    const m = motion.current;
    const fade = m.active ? 1 : Math.max(0, 1 - (performance.now() - m.end - 700) / 900);
    group.visible = Boolean(technique) && m.technique === technique && m.to > m.from && fade > 0;
    if (!group.visible) return;
    for (const item of group.children) {
      const { frame, shaft, head, material, from, to } = item.userData as { frame: number; shaft: THREE.Mesh; head: THREE.Mesh; material: THREE.MeshBasicMaterial; from: THREE.Vector3; to: THREE.Vector3 };
      const grown = Math.min(1, Math.max(0, m.level - (frame - 1)));
      item.visible = frame > m.from && frame <= Math.ceil(m.to) && grown > 0.02;
      if (!item.visible) continue;
      const { up, dir, turn } = scratch;
      dir.subVectors(to, from);
      const length = dir.length() * grown;
      dir.normalize();
      turn.setFromUnitVectors(up, dir);
      const headLength = Math.min(7 * mm, length * 0.5);
      shaft.scale.set(1, Math.max(length - headLength, 1e-4), 1);
      shaft.quaternion.copy(turn);
      shaft.position.copy(from).addScaledVector(dir, (length - headLength) / 2);
      head.scale.setScalar(headLength / (7 * mm));
      head.quaternion.copy(turn);
      head.position.copy(from).addScaledVector(dir, length - headLength / 2);
      material.opacity = 0.9 * fade;
    }
    if (!m.active) invalidate();
  });
  return <primitive object={group} />;
}

/**
 * Arm poses carry the view anchor with the deformed tissue: once a pose settles, camera and orbit target
 * glide by the anchor's displacement (world space), keeping the user's own orbit and zoom. A view change
 * (signature) resets the camera to the unshifted frame, so the glide restarts from zero.
 */
function CameraFollow({ shift, signature }: { shift: THREE.Vector3; signature: string }) {
  const { camera, controls, invalidate } = useThree();
  const applied = useRef(new THREE.Vector3());
  const lastSignature = useRef(signature);
  useEffect(() => {
    if (lastSignature.current !== signature) {
      lastSignature.current = signature;
      applied.current.set(0, 0, 0);
    }
    const start = applied.current.clone();
    const goal = shift.clone();
    if (start.distanceTo(goal) < 1e-6) return;
    const begin = performance.now();
    const next = new THREE.Vector3();
    let frame = 0;
    const step = (now: number) => {
      const k = calm() ? 1 : Math.min(1, (now - begin) / 550);
      next.lerpVectors(start, goal, ease(k));
      const delta = next.clone().sub(applied.current);
      camera.position.add(delta);
      const orbit = controls as unknown as { target: THREE.Vector3; update: () => void } | null;
      if (orbit) {
        orbit.target.add(delta);
        orbit.update();
      }
      applied.current.copy(next);
      invalidate();
      if (k < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shift.x, shift.y, shift.z, signature, controls]);
  return null;
}

/** The camera while a sequence is paused: free to be turned, it goes back to where it was when the sequence goes on. */
type HeldCamera = { hold: () => void; back: () => void; drop: () => void };
function CameraHold({ signature, held }: { signature: string; held: MutableRefObject<HeldCamera | null> }) {
  const { camera, controls, invalidate } = useThree();
  const kept = useRef<{ position: THREE.Vector3; target: THREE.Vector3 } | null>(null);
  // (another side to look from, or the framing asked for again: there is nothing to go back to)
  useEffect(() => {
    kept.current = null;
  }, [signature]);
  useEffect(() => {
    const orbit = controls as unknown as Orbit | null;
    let stop = () => undefined as void;
    held.current = {
      hold: () => {
        if (orbit) kept.current ??= { position: camera.position.clone(), target: orbit.target.clone() };
      },
      drop: () => {
        kept.current = null;
      },
      back: () => {
        const goal = kept.current;
        kept.current = null;
        if (!orbit || !goal || (camera.position.distanceTo(goal.position) < 1e-3 && orbit.target.distanceTo(goal.target) < 1e-3)) return;
        stop();
        stop = travel(camera, orbit, goal, 700, invalidate);
      },
    };
    return () => {
      stop();
      held.current = null;
    };
  }, [camera, controls, invalidate, held]);
  return null;
}

/** What a side of a comparison shows; on the still one, with the ways to swap them and to leave. `wide`: the buttons of the viewer are not on this side. */
function SideCaption({ title, detail, top, mobile, wide = false, onSwap, onEnd }: { title: string; detail: string; top: number; mobile: boolean; wide?: boolean; onSwap?: () => void; onEnd?: () => void }) {
  return (
    <div data-written className={`glass absolute z-10 flex items-center gap-1 rounded-[18px] border border-line py-1 text-xs leading-tight text-ink-2 shadow-glass ${mobile ? "left-3" : "left-4"} ${wide ? "max-w-[calc(100%-2rem)]" : "max-w-[calc(100%-5.5rem)]"} ${onEnd ? "pl-3 pr-1" : "pointer-events-none px-3"}`} style={{ top }}>
      <span className="min-w-0 py-0.5">
        <span className="block text-[11px] text-muted">{detail}</span>
        <span className="font-semibold text-ink">{title}</span>
      </span>
      {onSwap && <Circ icon="swap" size={mobile ? 36 : 30} iconSize={16} tone="clear" onClick={onSwap} label="Trocar os lados da comparação" className="shrink-0" />}
      {onEnd && <Circ icon="x" size={mobile ? 36 : 30} iconSize={15} tone="clear" onClick={onEnd} label="Sair da comparação" className="shrink-0" />}
    </div>
  );
}

function Invalidator({ deps }: { deps: unknown[] }) {
  const invalidate = useThree((state) => state.invalidate);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => invalidate(), deps);
  return null;
}

/**
 * Shifts the projection so the orbit target sits in the middle of the area left visible by the
 * floating UI (top bar, bottom sheet), keeping the on-screen scale unchanged. Animated.
 */
function ViewInsets({ top, bottom }: { top: number; bottom: number }) {
  const { camera, size, invalidate } = useThree();
  const current = useRef(0);
  useEffect(() => {
    const perspective = camera as THREE.PerspectiveCamera & { manual?: boolean };
    perspective.manual = true;
    const baseFov = 40;
    const goal = Math.max(-size.height * 0.3, Math.min(size.height * 0.45, (bottom - top) / 2));
    const start = current.current;
    const begin = performance.now();
    let frame = 0;
    const apply = (delta: number) => {
      const fullHeight = size.height + 2 * Math.abs(delta);
      const offsetY = delta >= 0 ? 2 * delta : 0;
      perspective.aspect = size.width / fullHeight;
      perspective.fov = (2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(baseFov / 2)) * (fullHeight / size.height)) * 180) / Math.PI;
      if (delta === 0) perspective.clearViewOffset();
      else perspective.setViewOffset(size.width, fullHeight, 0, offsetY, size.width, size.height);
      perspective.updateProjectionMatrix();
      invalidate();
    };
    const step = (now: number) => {
      const t = calm() ? 1 : Math.min(1, (now - begin) / 260);
      const eased = 1 - Math.pow(1 - t, 3);
      current.current = start + (goal - start) * eased;
      apply(current.current);
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [camera, size.width, size.height, top, bottom, invalidate]);
  return null;
}

/** radians of a turn, and share of the distance of a step, for each press of a key */
const KEY_TURN = Math.PI / 12;
const KEY_ZOOM = 0.16;

/** The keyboard moves the model as the finger does: Shift with an arrow turns it that way, + and − bring it closer and take it away. */
function CameraKeys() {
  const { camera, controls, invalidate } = useThree();
  useEffect(() => {
    const orbit = controls as unknown as { target: THREE.Vector3; update: () => void } | null;
    if (!orbit) return;
    /** still to be done: a held key adds to it */
    const left = { theta: 0, phi: 0, zoom: 0 };
    const now = new THREE.Spherical();
    let frame = 0;
    let last = 0;
    const step = (time: number) => {
      const share = calm() ? 1 : 1 - Math.exp(-Math.max(1, time - last) / 90);
      last = time;
      now.setFromVector3(camera.position.clone().sub(orbit.target));
      now.theta += left.theta * share;
      now.phi = THREE.MathUtils.clamp(now.phi + left.phi * share, 0.05, Math.PI - 0.05);
      now.radius *= Math.exp(left.zoom * share);
      camera.position.setFromSpherical(now).add(orbit.target);
      orbit.update();
      invalidate();
      left.theta *= 1 - share;
      left.phi *= 1 - share;
      left.zoom *= 1 - share;
      frame = Math.abs(left.theta) + Math.abs(left.phi) + Math.abs(left.zoom) > 1e-3 ? requestAnimationFrame(step) : 0;
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey || typing(event.target)) return;
      const turn = event.shiftKey ? ({ ArrowLeft: [1, 0], ArrowRight: [-1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] } as Record<string, [number, number]>)[event.key] : undefined;
      const zoom = ({ "+": -1, "=": -1, "-": 1, "−": 1 } as Record<string, number>)[event.key];
      if (!turn && !zoom) return;
      left.theta += (turn?.[0] ?? 0) * KEY_TURN;
      left.phi += (turn?.[1] ?? 0) * KEY_TURN;
      left.zoom += (zoom ?? 0) * KEY_ZOOM;
      event.preventDefault();
      if (frame) return;
      last = performance.now();
      frame = requestAnimationFrame(step);
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      cancelAnimationFrame(frame);
    };
  }, [camera, controls, invalidate]);
  return null;
}

/** Model-space extent along each axis, from the loaded geometry (rest pose). */
function modelExtent(root: THREE.Object3D) {
  root.updateMatrixWorld(true);
  const toModel = root.matrixWorld.clone().invert();
  const box = new THREE.Box3();
  const meshBox = new THREE.Box3();
  root.traverse((object) => {
    if (!isMesh(object)) return;
    object.geometry.computeBoundingBox();
    meshBox.copy(object.geometry.boundingBox!).applyMatrix4(toModel.clone().multiply(object.matrixWorld));
    box.union(meshBox);
  });
  return box;
}

export function AnatomyViewer(props: AnatomyViewerProps) {
  const { view, viewKey, caption, visibility, viewMode, frameSignal, file, lowPower, cut, dissection, selected, focus, onSelect, onOpenDetails, onSection, layout = "desktop", labelMode = "names", activePin = null, onPin } = props;
  const { study = defaultStudy, selectedPart = null, selectedLandmark = null, attachmentFocus = null, review = {}, finger = null, onPalpation, rulerEnds = noEnds, onRuler, quiz = null, asked = null, onExam, drawing = null, onStrokes, onDrawing, onPickLandmark, onPickAttachment, pose = null, onPoseSettled, breast = null, onBreastSettled, skinMode = "auto", onSkinMode, player, beside = null, onStill, onSwapSides, onEndComparison, detail, ar = null, grab, userTranslucent, notePins = emptyNotes, onOpenNote } = props;
  const mobile = layout === "mobile";
  const stageRef = useRef<HTMLDivElement>(null);
  const [upright, setUpright] = useState(false);
  /** width over height of the canvas, as far as it changes how far the camera stands */
  const [shape, setShape] = useState(WIDE_SHAPE);
  useLayoutEffect(() => {
    if (!stageRef.current) return;
    const measure = ({ width, height }: { width: number; height: number }) => {
      if (!width || !height) return;
      setUpright(height > width);
      setShape(Math.min(WIDE_SHAPE, Math.round((100 * width) / height) / 100));
    };
    const observer = new ResizeObserver(([entry]) => measure(entry.contentRect));
    measure(stageRef.current.getBoundingClientRect());
    observer.observe(stageRef.current);
    return () => observer.disconnect();
  }, []);
  /** two models: one over the other on an upright phone, between the bars, and one beside the other where there is width */
  const split = beside?.model ? (mobile && upright ? "rows" : "columns") : null;
  const insets = split === "rows" ? noInsets : props.insets;
  const [handle, setHandle] = useState<ModelHandle | null>(null);
  const [canvas, setCanvas] = useState(0);
  const modelPath = file.path;
  const [extent, setExtent] = useState<THREE.Box3 | null>(null);
  /** the section, the plane and the model it was made of, and the view */
  const [sliced, setSliced] = useState<{ section: SectionResult; cut: { plane: THREE.Plane }; handle: ModelHandle; of: string } | null>(null);
  const section = sliced?.section ?? null;
  const space = useMemo(() => surgicalSpaces.find((item) => item.id === dissection.space) ?? null, [dissection.space]);

  // ---- visibility (toggles, dissection depth, space) -------------------------------------------
  const hidden = useMemo(() => {
    const set = hiddenByLayer(dissection.layer);
    space?.hide?.forEach((id) => set.add(id));
    if (set.has(TRUNK_SKIN)) set.add(ARM_SKIN);
    return set;
  }, [dissection.layer, space]);
  const forced = useMemo(() => new Set(space ? [...space.walls.flatMap((wall) => wall.structures), ...space.contents] : []), [space]);
  // in the steps of a surgery, what keeps the breast as it was (and would stay where tissue is removed) is not shown
  const stepFrame = view.surgery?.frame ?? -1;
  const cutFrame = view.surgery ? stepFramesOf(view.surgery.technique).findIndex((item) => item.id === "resseccao") : -1;
  const inSteps = Boolean(view.surgery);
  // while the skin is felt the model shows it opaque, whatever the user has on, and the skeleton in the window over the finger
  const palpating = study.palpate || quiz?.kind === "palpate";
  // (the same while something is drawn on it)
  const closed = palpating || Boolean(drawing);
  const answerShown = drawing?.compared ? drawing.reference?.marking?.structure : undefined;
  const felt = useMemo(() => {
    if (!closed) return null;
    const ids = new Set(feltAlways);
    if (quiz || showsArms(view, pose)) ids.add(ARM_SKIN);
    if (view.surgery) {
      // with the wound open its pieces stay in it; under closed skin they would only hide the bones in the window
      const { technique, frame } = view.surgery;
      const open = frame > 0 && frame < stepFramesOf(technique).length - 1;
      (open ? stepStructuresOf(technique) : stepSurfaceIdsOf(technique)).forEach((id) => visibility[id] && ids.add(id));
    }
    if (!palpating) inked.forEach((id) => ids.delete(id));
    if (answerShown) ids.add(answerShown);
    return ids;
  }, [closed, palpating, answerShown, quiz, view, pose, visibility]);
  const askedStructures = useMemo(() => new Set(asked?.about.map((id) => meshRecordByName.get(id)?.structure ?? id)), [asked]);
  const visible = useCallback(
    (id: string) => askedStructures.has(id) || (felt ? felt.has(id) : (Boolean(visibility[id]) || forced.has(id)) && !hidden.has(id)) && !(inSteps && hiddenInSteps(id, stepFrame, cutFrame, view.surgery?.technique)),
    [askedStructures, visibility, hidden, forced, felt, inSteps, stepFrame, cutFrame, view.surgery?.technique],
  );
  const highlight = useMemo(() => {
    if (closed) return noTint;
    // one colour for what is asked, and no other beside it
    if (asked) return new Map(asked.about.map((id) => [id, askedColor]));
    const map = new Map<string, string>(Object.entries({ ...space?.tint, ...view.tint }));
    space?.walls.forEach((wall, index) =>
      wall.structures.forEach((id) => {
        const parts = wall.parts?.filter((name) => meshRecordByName.get(name)?.structure === id);
        (parts?.length ? parts : [id]).forEach((key) => map.set(key, wallColor(wall, index)));
      }),
    );
    return map;
  }, [space, view.tint, closed, asked]);
  const emphasised = useMemo(() => (closed || asked ? none : new Set([...(space?.contents ?? []), ...(view.focus ?? [])])), [space, view.focus, closed, asked]);
  const activeStructures = useMemo(() => (closed ? none : new Set(view.focus ?? [])), [view.focus, closed]);
  const entries = useMemo(() => {
    if (asked?.pin) return new Map<string, AnnotationEntry>([[ASKED_PIN, { key: ASKED_PIN, number: 0, mark: asked.name ? "✓" : "?", text: asked.name ?? "A estrutura da pergunta", color: askedColor, kind: "label" }]]);
    const map = new Map<string, AnnotationEntry>(viewAnnotations(view, space).map((entry) => [entry.key, entry]));
    notePins.forEach((note) => map.set(note.key, { key: note.key, number: 0, text: note.text, color: noteColor, kind: "note" }));
    return map;
  }, [view, space, notePins, asked]);
  // names are drawn by the DOM pins (pills): the 3D layer only keeps its markers
  const annotations: AnnotationProps = useMemo(() => ({ entries, mode: labelMode === "names" ? "pins" : labelMode }), [entries, labelMode]);
  // ---- the planes that open the model (in model space) ---------------------------------------------
  const cutModel = useMemo(() => {
    if (!cut.axis || !extent) return null;
    const component = cut.axis === "transverse" ? "y" : cut.axis === "sagittal" ? "x" : "z";
    const [from, size] = [extent.min[component], extent.max[component] - extent.min[component]];
    const position = cut.absolute ?? from + size * cut.position;
    return { plane: sectionPlane(cut.axis, position, cut.flip), position, at: (position - from) / size };
  }, [cut.axis, cut.position, cut.flip, cut.absolute, extent]);
  const skinModel = useMemo(() => {
    const midDepth = (L.nipple[2] + L.latissimusCenter[2]) / 2;
    if (dissection.skinWindow === "anterior") return new THREE.Plane().setFromNormalAndCoplanarPoint(new THREE.Vector3(0, 0, -1), new THREE.Vector3(0, 0, midDepth));
    if (dissection.skinWindow === "posterior") return new THREE.Plane().setFromNormalAndCoplanarPoint(new THREE.Vector3(0, 0, 1), new THREE.Vector3(0, 0, midDepth));
    if (dissection.skinWindow === "lateral") return new THREE.Plane().setFromNormalAndCoplanarPoint(new THREE.Vector3(1, 0, 0), new THREE.Vector3(L.nipple[0], 0, 0));
    return null;
  }, [dissection.skinWindow]);

  /** what the labels can point at: the structures that are drawn, and what those planes have left of them */
  const pointed = useMemo(() => [...new Set([...(view.labels ?? []), ...(view.ask ?? [])].map(({ structure }) => structure).concat(space?.walls.flatMap(({ structures }) => structures) ?? []))], [view, space]);
  const absent = pointed.filter((id) => !visible(id)).join();
  const sight = useMemo<Sight>(() => {
    const gone = new Set(absent.split(","));
    // (the section of the view before this one says nothing of this one)
    const opened = cutModel && sliced?.of === viewKey ? sliced : null;
    const behind = (plane: THREE.Plane, point: Landmark) => plane.distanceToPoint(v3(point)) < 0;
    return {
      visible: (id) => !gone.has(id),
      away: (id, point) => Boolean((opened && (cut.scope === "all" || superficialForCut.has(id)) && behind(opened.cut.plane, point)) || (skinModel && id === TRUNK_SKIN && behind(skinModel, point))),
      face: opened && cutFaceOf(opened.section, opened.cut.plane.normal),
    };
    // (the plane moves first and its section follows: the labels go with the section)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [absent, sliced, Boolean(cutModel), skinModel, cut.scope, viewKey]);
  const ownAnchors = useMemo(() => annotationAnchors(view, space, handle?.snap ?? null, sight), [view, space, handle, sight]);
  /** labels that something covered in the view, and where on the same structure they are seen */
  const [found, setFound] = useState<{ of: Map<string, Landmark>; points: Map<string, Landmark> } | null>(null);
  const anchors = useMemo(() => {
    if (asked?.pin) {
      const point = askedPoint(view, asked.pin, handle?.snap ?? null, sight);
      return point ? new Map([[ASKED_PIN, point]]) : emptyAnchors;
    }
    const map = labelMode === "hidden" ? new Map<string, Landmark>() : new Map([...ownAnchors, ...(found?.of === ownAnchors ? found.points : [])]);
    notePins.forEach((note) => map.set(note.key, note.point));
    return map;
  }, [view, handle, sight, ownAnchors, found, notePins, labelMode, asked]);
  const pinStore = useMemo(() => new PinStore(), []);
  const labelSpots = useMemo(() => (handle && ownAnchors.size ? labelPlaces(view, space, handle.snap, sight) : null), [handle, view, space, sight, ownAnchors]);
  const labelLines = useMemo(() => (handle && ownAnchors.size ? labelCourses(view, handle.snap, sight) : null), [handle, view, sight, ownAnchors]);
  const findPlaces = useCallback((points: Map<string, Landmark>) => setFound({ of: ownAnchors, points }), [ownAnchors]);
  const shellRef = useRef<HTMLDivElement>(null);
  /** size of what the pins lie over: the canvas, or the picture of the camera in an AR session */
  const [shellSize, setShellSize] = useState({ width: 0, height: 0 });
  const arRoot = ar?.root;
  useEffect(() => {
    const over = arRoot ?? shellRef.current;
    if (!over) return;
    const observer = new ResizeObserver(([entry]) => setShellSize({ width: entry.contentRect.width, height: entry.contentRect.height }));
    observer.observe(over);
    return () => observer.disconnect();
  }, [arRoot]);

  // ---- camera framing ---------------------------------------------------------------------------
  const orientation = view.orientation;
  const focusAnchor = focus ? (focus.point ?? handle?.snap(focus.structure, structureById.get(focus.structure)?.labelAnchor ?? L.breastCenter) ?? structureById.get(focus.structure)?.labelAnchor) : undefined;
  const viewAnchor = useMemo(() => {
    const [point, away] = [view.anchor ? resolvePoint(view.anchor) : undefined, view.anchorOffsetMm];
    return point && away ? v3(point).addScaledVector(v3(away), mm).toArray() : point;
  }, [view.anchor, view.anchorOffsetMm]);
  const anchor = focusAnchor ?? viewAnchor ?? (space ? resolvePoint(space.centre) : undefined) ?? L.breastCenter;
  // a step-by-step sequence shows the whole breast and the specimen beside it, and a profile the breast that hangs furthest
  // out: on an upright phone the camera steps back, as far as the view says if it does; in a small window of a computer, as
  // far as it takes to show as much width as on the phone
  const onPhone = view.narrow ?? (view.surgery ? 1.45 : orientation === "profile" ? 1.3 : view.cut ? 1.2 : 1);
  const back = split === "columns" ? (view.cut ? 1.65 : 1.45) : split ? 1 : Math.max(mobile ? onPhone : 1, (onPhone * PHONE_SHAPE) / shape);
  // ... and two views that turn round different points need both in the picture
  const facing = split && !focusAnchor ? beside?.model?.anchor : undefined;
  const between = facing ? Math.hypot(facing[0] - anchor[0], facing[1] - anchor[1], facing[2] - anchor[2]) : 0;
  const distance = Math.max((view.distance ?? (space ? 0.8 : 1)) * back, between * (split === "columns" ? 0.9 : 0.45));
  const frame = useMemo(() => framing(orientation, anchor, focusAnchor ? focus?.distance ?? 0.55 : distance, focus?.from, focusAnchor ? undefined : view.turn), [orientation, anchor, focusAnchor, distance, focus?.from, focus?.distance, view.turn]);
  /** the side of the body that the view shows */
  const seenFrom = useMemo(() => frame.position.clone().sub(frame.target), [frame]);
  const look = useMemo(lookOf, []);
  skinUniforms.uSkinSaturation.value = look.skinSaturation;
  const rotationMatrix = useMemo(() => new THREE.Matrix4().makeRotationFromEuler(frame.rotation), [frame.rotation]);
  // the steps of one surgical technique seen from the same side share the camera: the tissue moves, the point of view
  // the user chose stays
  const cameraSignature = `${view.surgery ? `passos:${view.surgery.technique}:${view.orientation}:${view.turn ?? ""}` : viewKey}|${space?.id ?? ""}|${focus?.nonce ?? ""}|${frameSignal}|${split ?? ""}|${facing?.join() ?? ""}`;

  // ---- clipping planes (defined in model space, applied in world space) --------------------------
  const cutWorld = useRef(new THREE.Plane()).current;
  const skinWorld = useRef(new THREE.Plane()).current;
  if (cutModel) cutWorld.copy(cutModel.plane).applyMatrix4(rotationMatrix);
  if (skinModel) skinWorld.copy(skinModel).applyMatrix4(rotationMatrix);
  const planes: PlaneSet = useMemo(
    () => ({ cut: cutModel ? cutWorld : null, cutScope: cut.scope, skin: skinModel ? skinWorld : null, step: null }),
    // only rebuild materials when a plane is switched on/off, not when it moves
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [Boolean(cutModel), cut.scope, Boolean(skinModel)],
  );

  // ---- study layers ------------------------------------------------------------------------------
  const displaced = useMemo(() => {
    const set = new Set<string>();
    for (const def of manipulationDefs) if ((dissection.manipulations[def.id] ?? 0) > 0) def.structures.forEach((id) => set.add(id));
    Object.entries(dissection.retracted).forEach(([id, amount]) => amount > 0 && set.add(id));
    return set;
  }, [dissection.manipulations, dissection.retracted]);
  // ---- arm pose: animate the morph targets, then let overlays follow the bones ----------------------
  const [settledPose, setSettledPose] = useState<string | null>(null);
  const [poseAnimating, setAnimating] = useState(false);
  const poseRun = useRef<{ id: string | null; t: number; token: number; root: THREE.Object3D | null }>({ id: null, t: 0, token: 0, root: null });
  const handleRef = useRef<ModelHandle | null>(null);
  useEffect(() => {
    if (!handle) return;
    handleRef.current = handle;
    const run = poseRun.current;
    // a model mounted anew (the browser took the graphics card away) is back in the anatomical position: the pose is put on again at once
    const fresh = run.root !== handle.root;
    if (fresh) {
      run.root = handle.root;
      run.id = null;
      run.t = 0;
    }
    if (run.id === pose && run.t === (pose ? 1 : 0)) return;
    // a new run supersedes any previous one (which stops at its next frame); it resumes from run.t
    const token = ++run.token;
    const live = () => run.token === token;
    const tween = (from: number, to: number) =>
      new Promise<void>((resolve) => {
        const start = performance.now();
        const step = (now: number) => {
          if (!live()) return resolve();
          const k = fresh || calm() ? 1 : Math.min(1, (now - start) / (POSE_MS * Math.abs(to - from) || 1));
          run.t = from + (to - from) * ease(k);
          handleRef.current?.setPoseFraction(run.t);
          if (k < 1) nextFrame(step);
          else resolve();
        };
        nextFrame(step);
      });
    (async () => {
      setAnimating(true);
      try {
        if (run.id && run.id !== pose && run.t > 0) await tween(run.t, 0);
        if (!live()) return;
        if (pose) {
          await handleRef.current?.preparePose(pose);
          if (!live()) return;
          if (run.id !== pose) run.t = 0;
          run.id = pose;
          await tween(run.t, 1);
        } else {
          await handleRef.current?.preparePose(null);
          run.id = null;
          run.t = 0;
        }
      } catch {
        // pose data unavailable (offline before the first download): stay in the current position
      }
      if (!live()) return;
      setAnimating(false);
      const settled = run.t > 0 ? run.id : null;
      setSettledPose(settled);
      onPoseSettled?.(settled);
      handleRef.current?.refresh();
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pose, handle]);
  useEffect(
    () => () => {
      poseRun.current.token += 1;
    },
    [],
  );
  // ---- breast state: animate the morph level, then let overlays follow the deformed skin ------------------
  const [settledBreast, setSettledBreast] = useState(0);
  const [breastAnimating, setBreastAnimating] = useState(false);
  const breastRun = useRef<{ level: number; token: number; root: THREE.Object3D | null }>({ level: 0, token: 0, root: null });
  useEffect(() => {
    if (!handle) return;
    handleRef.current = handle;
    const run = breastRun.current;
    const target = breastLevel(breast);
    const fresh = run.root !== handle.root;
    if (fresh) {
      run.root = handle.root;
      run.level = 0;
    }
    if (run.level === target) return;
    const token = ++run.token;
    const live = () => run.token === token;
    (async () => {
      setBreastAnimating(true);
      try {
        await handle.prepareBreast();
        if (!live()) return;
        const from = run.level;
        // the step-by-step sequences are drawn on one breast state: it is put on at once
        const duration = fresh || view.surgery || calm() ? 0 : Math.min(BREAST_MAX_MS, BREAST_MS * Math.abs(target - from));
        await new Promise<void>((resolve) => {
          const start = performance.now();
          const step = (now: number) => {
            if (!live()) return resolve();
            const k = duration ? Math.min(1, (now - start) / duration) : 1;
            run.level = k < 1 ? from + (target - from) * ease(k) : target;
            handleRef.current?.setBreastLevel(run.level);
            if (k < 1) nextFrame(step);
            else resolve();
          };
          nextFrame(step);
        });
      } catch {
        // chart unavailable (offline before the first download): the breast stays as it is
      }
      if (!live()) return;
      setBreastAnimating(false);
      setSettledBreast(run.level);
      onBreastSettled?.(breastStateAt(run.level)?.id ?? null);
      handleRef.current?.refresh();
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [breast, handle]);
  useEffect(
    () => () => {
      breastRun.current.token += 1;
    },
    [],
  );
  // ---- pieces of the surgical plans (pedicles, resections): downloaded and prepared case by case, when one is shown;
  // until they are in place the labels and pins wait, as during an animation
  const planKey = useMemo(() => plansOf(planPieceStructures.filter(visible)).join(","), [visible]);
  const [plansLoading, setPlansLoading] = useState(false);
  const plansDone = useRef<{ root: THREE.Object3D | null; key: string }>({ root: null, key: "" });
  useEffect(() => {
    if (!handle || !planKey || (plansDone.current.root === handle.root && plansDone.current.key === planKey)) {
      setPlansLoading(false);
      return;
    }
    let live = true;
    setPlansLoading(true);
    handle
      .preparePlans(planKey.split(",").map(Number))
      .then((added) => {
        if (!live) return;
        plansDone.current = { root: handle.root, key: planKey };
        setPlansLoading(false);
        // new pieces in the scene: the anchors of their labels have to be found again
        if (added) handle.refresh();
      })
      .catch(() => live && setPlansLoading(false));
    return () => {
      live = false;
    };
  }, [planKey, handle]);
  // ---- step-by-step sequence of an operation: animate the key frame, on the breast it was planned on ---
  const surgery = view.surgery ?? null;
  const [surgeryAnimating, setSurgeryAnimating] = useState(false);
  /** the timeline left the sequence between two stages, at this level ("held": the finger still moves it): what the view points at is not there yet */
  const [partway, setPartway] = useState<number | "held" | null>(null);
  const [replay, setReplay] = useState(0);
  const [resume, setResume] = useState(0);
  const heldCamera = useRef<HeldCamera | null>(null);
  const surgeryRun = useRef<{ technique: string | null; level: number; goal: string; token: number; root: THREE.Object3D | null; replay: number; resume: number }>({ technique: null, level: 0, goal: "", token: 0, root: null, replay: 0, resume: 0 });
  const motion = useRef<Motion>({ technique: "", from: 0, to: 0, level: 0, active: false, end: 0 });
  useEffect(() => {
    if (!handle) return;
    handleRef.current = handle;
    const run = surgeryRun.current;
    if (run.root !== handle.root) {
      // a model mounted anew has no sequence on: it is put on again at once
      run.root = handle.root;
      run.technique = null;
      run.level = 0;
      run.goal = "";
    }
    if (!surgery) {
      if (run.goal) {
        run.token += 1;
        run.goal = "";
        setSurgeryAnimating(false);
        setPartway(null);
      }
      player?.tell({ technique: null, level: 0, moving: false });
      void handle.setSkinHole(false);
      return;
    }
    const replaying = replay !== run.replay;
    const resuming = resume !== run.resume;
    run.replay = replay;
    run.resume = resume;
    const goal = `${surgery.technique}:${surgery.frame}`;
    // already there, or on the way
    if (!replaying && !resuming && run.goal === goal) return;
    run.goal = goal;
    if (!resuming) heldCamera.current?.drop();
    const token = ++run.token;
    const live = () => run.token === token;
    (async () => {
      setSurgeryAnimating(true);
      setPartway(null);
      player?.tell({ moving: true });
      try {
        await handle.prepareBreast();
        if (!live()) return;
        await handle.prepareSurgery(surgery.technique);
        if (!live()) return;
        await handle.setSkinHole(true, surgery.technique);
        if (!live()) return;
        // another technique starts at its frame; a replay starts where the view says
        let from = run.technique === surgery.technique && !surgery.instant ? run.level : surgery.frame;
        if (replaying) from = surgery.replayFrom ?? Math.max(0, surgery.frame - 1);
        run.technique = surgery.technique;
        const to = surgery.frame;
        // an in-between frame ("transposicao:1") counts half a step: the way through it is part of the step
        const lo = Math.floor(Math.min(from, to));
        const hi = Math.ceil(Math.max(from, to));
        const weight = stepFramesOf(surgery.technique)
          .slice(lo + 1, hi + 1)
          .reduce((sum, item) => sum + frameWeight(item.id), 0);
        // (who asks the device for less motion sees it move only when asking for it)
        const duration = calm() && !replaying && !resuming ? 0 : Math.min(SURGERY_MAX_MS, SURGERY_MS * weight * (resuming && hi > lo ? Math.abs(to - from) / (hi - lo) : 1));
        motion.current = { technique: surgery.technique, from, to, level: from, active: duration > 0, end: 0 };
        await new Promise<void>((resolve) => {
          const start = performance.now();
          const step = (now: number) => {
            if (!live()) return resolve();
            const k = duration ? Math.min(1, (now - start) / duration) : 1;
            run.level = from + (to - from) * ease(k);
            motion.current.level = run.level;
            handleRef.current?.setSurgeryLevel(run.level);
            player?.tell({ technique: surgery.technique, level: run.level });
            if (k < 1) nextFrame(step);
            else resolve();
          };
          nextFrame(step);
        });
        motion.current.active = false;
        motion.current.end = performance.now();
      } catch {
        // steps not downloaded (offline before the first visit): try again with the next change
        run.goal = "";
      }
      if (!live()) return;
      setSurgeryAnimating(false);
      player?.tell({ moving: false });
      handleRef.current?.refresh();
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [surgery?.technique, surgery?.frame, replay, resume, handle]);
  useEffect(
    () => () => {
      surgeryRun.current.token += 1;
    },
    [],
  );
  // the timeline
  useEffect(() => {
    if (!player) return;
    const run = surgeryRun.current;
    /** stops the animation where it is */
    const stop = () => {
      run.token += 1;
      setSurgeryAnimating(false);
      player.tell({ moving: false });
    };
    const arrived = () => run.goal === `${run.technique}:${run.level}`;
    /** at the stage of the view, whose labels come back; or on the way to it */
    const rest = () => {
      heldCamera.current?.hold();
      setPartway(arrived() ? null : run.level);
      handleRef.current?.refresh();
    };
    const remote = {
      seek: (level: number, from: number, to: number) => {
        if (!run.technique) return;
        stop();
        run.goal = `${run.technique}:${to}`; // the view that opens finds it there
        run.level = level;
        motion.current = { technique: run.technique, from, to, level, active: level < to, end: performance.now() };
        setPartway("held");
        handleRef.current?.setSurgeryLevel(level);
        player.tell({ level });
      },
      settle: rest,
      pause: () => {
        stop();
        rest();
      },
      resume: () => {
        heldCamera.current?.back();
        if (!arrived()) setResume((value) => value + 1);
      },
      replay: () => setReplay((value) => value + 1),
    };
    player.remote = remote;
    return () => {
      if (player.remote === remote) player.remote = null;
    };
  }, [player]);
  const animating = poseAnimating || breastAnimating || surgeryAnimating || plansLoading || partway === "held";
  /** what the view says is not on the model: its labels wait */
  const unsettled = !handle || animating || partway !== null;
  /** the plane of the cut is there and its section is not (or is that of the plane before) */
  const uncut = Boolean(cutModel) && (sliced?.cut !== cutModel || sliced?.handle !== handle);
  // the chart itself, to carry loose overlay points (skin markings, perforator zones) with the breast
  const [breastSides, setBreastSides] = useState<Record<BreastSideId, BreastSide> | null>(null);
  useEffect(() => {
    if (!settledBreast || breastSides) return;
    let alive = true;
    loadBreastSides()
      .then((sides) => alive && setBreastSides(sides))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [settledBreast, breastSides]);
  const mats = useMemo(() => boneMatrices(settledPose, 1), [settledPose]);
  /** where the point the view turns round is now, with the arm and the breast as they are */
  const anchorNow = useMemo(() => {
    if ((!settledPose && !settledBreast) || animating || focusAnchor || !handle || view.follow === false) return anchor;
    return handle.snap.follow(anchor);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settledPose, settledBreast, animating, Boolean(focusAnchor), handle, anchor[0], anchor[1], anchor[2], view.follow]);
  // (side by side the camera turns round the middle of the points of both sides)
  const anchorShift = useMemo(() => {
    const [x, y, z] = anchorNow.map((value, k) => (facing ? (value + facing[k]) / 2 : value) - anchor[k]);
    return new THREE.Vector3(x, y, z).applyEuler(frame.rotation);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [anchorNow, facing, anchor[0], anchor[1], anchor[2], frame.rotation]);

  /** what is drawn over the muscles and bones, and over the skin, is opened with them */
  const openings = useMemo(() => {
    const cuts = cutModel ? [cutWorld] : [];
    return { within: cut.scope === "all" ? cuts : [], onSkin: skinModel ? [...cuts, skinWorld] : cuts };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [Boolean(cutModel), Boolean(skinModel), cut.scope, cutWorld, skinWorld]);
  const landmarkItems = useMemo(() => {
    if (animating) return [];
    const items = layerLandmarks.filter((item) => (study.landmarks && visible(item.structure) && !displaced.has(item.structure)) || item.id === selectedLandmark);
    const placed = items.map((item) => {
      const rest = (review[item.id]?.point ?? item.point) as [number, number, number];
      return { ...item, point: settledPose ? posedLandmark(item.id, rest, mats, settledPose) : rest };
    });
    return placed.filter((item) => item.id === selectedLandmark || !sight.away(item.structure, item.point));
  }, [study.landmarks, visible, displaced, selectedLandmark, review, settledPose, mats, animating, sight]);
  /** where the bone landmark of a question is, once the bone has been touched */
  const quizPoint = useMemo(() => {
    const item = quiz?.kind === "landmark" && quiz.guess ? landmarkById.get(quiz.id) : undefined;
    return item ? posedLandmark(item.id, review[item.id]?.point ?? item.point, mats, settledPose) : null;
  }, [quiz?.kind, quiz?.guess, quiz?.id, review, mats, settledPose]);
  const attachmentItems = useMemo(() => {
    const muscle = attachmentFocus ?? null;
    return layerAttachments.filter((item) => {
      if (displaced.has(item.muscle) || displaced.has(item.boneStructure) || !visible(item.boneStructure)) return false;
      if (study.attachments === "all") return true;
      return item.muscle === muscle && (!selectedPart || !item.part || item.part === selectedPart);
    });
  }, [study.attachments, attachmentFocus, selectedPart, visible, displaced]);
  const fibreItems = useMemo(() => {
    if (study.fibres === "off") return [];
    return layerFibres.filter((item) => {
      if (!visible(item.structure) || displaced.has(item.structure)) return false;
      if (study.fibres === "all") return true;
      if (item.structure !== selected) return false;
      return !selectedPart || !item.part || item.part === selectedPart;
    });
  }, [study.fibres, selected, selectedPart, visible, displaced]);
  const selectedRegion = useMemo(() => {
    if (!selectedPart) return null;
    const structure = selectedPart.split("#")[0];
    const region = regionByStructure.get(structure)?.parts.find((part) => part.id === selectedPart);
    return region ? { structure, labelIndex: region.labelIndex } : null;
  }, [selectedPart]);
  const selectedMeshes = useMemo(() => {
    const part = selectedPart ? partById.get(selectedPart) : undefined;
    const names = part && "meshNames" in part ? (part as { meshNames: string[] }).meshNames : [];
    return names.length ? new Set(names) : null;
  }, [selectedPart]);
  // the skin of a surgical step: as the view draws it, or as the user asked (opaque or see-through)
  const skinIds = useMemo(() => (view.surgery ? ["skin", ...stepSkinIdsOf(view.surgery.technique)] : []), [view.surgery]);
  const translucent = useMemo(() => {
    if (closed) return none;
    const set = new Set([...(attachmentFocus ? [attachmentFocus] : []), ...(view.translucent ?? []), ...(userTranslucent ?? [])]);
    if (skinMode === "opaque") skinIds.forEach((id) => set.delete(id));
    if (skinMode === "translucent") skinIds.forEach((id) => set.add(id));
    return set;
  }, [attachmentFocus, view.translucent, skinMode, skinIds, userTranslucent, closed]);
  const solid = useMemo(() => {
    if (closed) return skinIds.length ? new Set(skinIds) : skinOnly;
    const set = new Set(view.solid ?? []);
    if (skinMode === "opaque") skinIds.forEach((id) => set.add(id));
    if (skinMode === "translucent") skinIds.forEach((id) => set.delete(id));
    return set;
  }, [view.solid, skinMode, skinIds, closed]);
  const skinOpaque = Boolean(view.surgery) && solid.has(stepSkinIdsOf(view.surgery?.technique ?? "")[0]);
  // in the steps of a reconstruction, the meshes of the trunk its sequence carries itself (moved by the operation)
  const replacedMeshes = useMemo(() => (view.surgery ? new Set(stepReplacesOf(view.surgery.technique).meshes) : null), [view.surgery]);
  // ---- tools that work on the skin: what is part of the body now, and what they find -------------------------------
  const armsShown = visible(ARM_SKIN);
  const hiddenMeshes = useMemo(() => (closed && !armsShown ? new Set([...(replacedMeshes ?? []), ...armBones]) : replacedMeshes), [closed, armsShown, replacedMeshes]);
  const present = useCallback(
    (record: ModelMeshRecord): Presence => {
      const part = skinPartOf(record);
      if (part) return skinPartShown(part, { trunk: true, arms: armsShown, closed: false, posed: Boolean(settledPose) });
      if (record.structure.startsWith("mamo-step-") || record.structure.startsWith("recon-")) return Boolean(visibility[record.structure]) || heldInBody(record.structure, view.surgery?.technique, stepFrame);
      const structure = structureById.get(record.structure);
      if (structure?.schematic || structure?.plan || replacedMeshes?.has(record.name) || (!armsShown && armBones.has(record.name))) return false;
      if (!inSteps || !hiddenInSteps(record.structure, stepFrame, cutFrame, view.surgery?.technique)) return true;
      const breastStays = !isReconstruction(view.surgery?.technique ?? "") || (view.surgery?.technique === "mastectomia" && stepFrame === 0);
      return (record.tissue === "gland" || record.tissue === "fat") && breastStays && "operated";
    },
    [visibility, replacedMeshes, armsShown, settledPose, inSteps, stepFrame, cutFrame, view.surgery?.technique],
  );
  const exam = useMemo(() => (quiz?.kind === "palpate" && quiz.finger ? { finger: quiz.finger, landmark: quiz.id } : null), [quiz?.kind, quiz?.finger, quiz?.id]);
  const drawnInput = useMemo((): DrawnInput | null => {
    if (!drawing) return null;
    const { strokes, reference, compared } = drawing;
    const line = compared && reference?.line ? skinMarkings.find((item) => item.id === reference.line!.marking) : undefined;
    // the lines of the body go with the breast, as the markings on the skin do
    if (!compared || !reference || (line && settledBreast && !breastSides)) return { strokes, reference: null };
    const points = line ? (settledBreast && breastSides ? displacePoints(breastSides, line.points, settledBreast) : line.points) : [];
    return { strokes, reference: { lines: line ? [{ id: line.id, label: reference.label, points: points.map((p): Landmark => [p[0] / mm, p[1] / mm, p[2] / mm]) }] : [], meshes: reference.marking?.meshes } };
  }, [drawing, settledBreast, breastSides]);
  const skinTools = useSkinTools({
    root: handle && !animating ? handle.root : null,
    wanted: closed || (study.ruler && study.rulerOnSkin) ? "skin" : study.ruler ? "points" : null,
    shape: [settledPose, settledBreast, surgery?.technique, surgery?.frame, replay, partway, ...displaced].join("|"),
    present,
    pose: settledPose,
    mats,
    review,
    finger: study.palpate ? finger : null,
    ends: study.ruler ? rulerEnds : noEnds,
    rulerOnSkin: study.rulerOnSkin,
    exam,
    drawing: drawnInput,
    onPalpation,
    onRuler,
    onExam,
    onDrawing,
  });
  // the window in the skin: over the finger, or over the landmark once the question is answered
  const lensAt = skinTools.found?.at ?? skinTools.answer?.way.to ?? null;
  const lensOver = skinTools.found?.under?.depthMm ?? (skinTools.answer ? v3(skinTools.answer.way.to).distanceTo(v3(skinTools.answer.landmark)) : 0);
  // skin markings and perforator zones are drawn on the trunk skin, which does not follow the arm (anatomical
  // position only) but does carry the breast: in a breast state their points go through the same map
  const overSkin = !settledPose && !animating && (!settledBreast || Boolean(breastSides));
  const zones = useMemo(() => {
    if (!overSkin) return [];
    const shown = perforatorZones.filter((zone) => study.zones.includes(zone.id));
    if (!settledBreast || !breastSides) return shown;
    const move = (strip: Zone["strip"]) => ({ left: displacePoints(breastSides, strip.left, settledBreast), right: displacePoints(breastSides, strip.right, settledBreast) });
    return shown.map((zone) => ({ ...zone, strip: move(zone.strip), emphasis: zone.emphasis ? move(zone.emphasis) : zone.emphasis }));
  }, [study.zones, overSkin, settledBreast, breastSides]);
  const markings = useMemo(() => {
    if (!overSkin || !study.markings) return [];
    if (!settledBreast || !breastSides) return skinMarkings;
    return skinMarkings.map((item) => ({ ...item, points: displacePoints(breastSides, item.points, settledBreast) }));
  }, [study.markings, overSkin, settledBreast, breastSides]);
  /** the names of those lines and zones join the pins, which make room for each other */
  const marks = useMemo(() => (labelMode === "hidden" || asked ? [] : skinMarkNames(markings, zones)), [markings, zones, labelMode, asked]);
  const allEntries = useMemo(() => (marks.length ? new Map([...entries, ...marks.map(({ entry }) => [entry.key, entry] as const)]) : entries), [entries, marks]);
  const allAnchors = useMemo(() => (marks.length ? new Map([...anchors, ...marks.map(({ entry, point }) => [entry.key, point] as const)]) : anchors), [anchors, marks]);
  const buffers = useLayerBuffers(attachmentItems.length > 0 || fibreItems.length > 0 || Boolean(selectedRegion));
  const reviewStatus = useMemo(() => Object.fromEntries(Object.entries(review).map(([id, entry]) => [id, entry?.status])), [review]);

  const handleReady = useCallback((next: ModelHandle) => {
    setHandle(next);
    setExtent((current) => current ?? modelExtent(next.root));
  }, []);

  // ---- comparison: a still copy of what is on the model ------------------------------------------
  const bodyRef = useRef<THREE.Group>(null);
  const pictureRef = useRef<HTMLCanvasElement>(null);
  const taken = useRef(0);
  // (looked at whenever something changes, until the view that was asked for stands still on the model with its cut filled)
  useEffect(() => {
    if (!beside?.take || taken.current === beside.id || !handle || animating || !handle.wears(visible)) return;
    const there = settledPose === pose && breastRun.current.level === breastLevel(breast) && (!surgery || partway !== null || (surgeryRun.current.technique === surgery.technique && surgeryRun.current.level === surgery.frame));
    if (!there || uncut) return;
    taken.current = beside.id;
    onStill?.(beside.id, { ...handle.freeze(), section: cutModel ? section : null, facing: cutModel?.plane.normal ?? null, anchor: anchorNow });
  });
  useEffect(() => {
    if (!grab) return;
    grab.current = () => {
      if (!handle || animating || !handle.wears(visible) || !picture.current) return null;
      if (uncut) return null;
      const [whole, small] = [document.createElement("canvas"), document.createElement("canvas")];
      picture.current.take(whole);
      small.width = AR_PICTURE;
      small.height = Math.round((AR_PICTURE * whole.height) / whole.width);
      const paper = small.getContext("2d")!;
      // (the canvas of the viewer is see-through, and the page behind it is not in the picture)
      paper.fillStyle = AR_PAPER;
      paper.fillRect(0, 0, small.width, small.height);
      paper.drawImage(whole, 0, 0, small.width, small.height);
      return { ...handle.freeze(), section: cutModel ? section : null, facing: cutModel?.plane.normal ?? null, anchor: anchorNow, yaw: heading(seenFrom) - (bodyRef.current?.rotation.y ?? 0), picture: small.toDataURL("image/jpeg", 0.85) };
    };
    return () => {
      grab.current = null;
    };
  });
  // the still side turns the same camera
  useEffect(() => {
    const picture = pictureRef.current;
    if (!picture) return;
    const send = (event: PointerEvent | WheelEvent) => forward(event, shellRef.current?.querySelector("canvas") ?? undefined);
    picture.addEventListener("pointerdown", send);
    picture.addEventListener("wheel", send, { passive: false });
    return () => {
      picture.removeEventListener("pointerdown", send);
      picture.removeEventListener("wheel", send);
    };
  }, [split]);

  // ---- cross-section (sliced by the processor) ---------------------------------------------------
  // it follows the plane while it is dragged, as often as the device can: a pass that is due takes the latest plane, and
  // after each of them the page has at least twice the time it took
  const slicing = useRef({ timer: 0, free: 0 });
  const slice = useRef(() => undefined as void);
  slice.current = () => {
    if (!cutModel || !handle || !cut.axis) return;
    const started = performance.now();
    const result = computeSection(handle.sliceTargets(visible), cut.axis, cutModel.plane);
    setSliced({ section: result, cut: cutModel, handle, of: viewKey });
    onSection({ result, axis: cut.axis, positionModel: cutModel.position, at: cutModel.at });
    slicing.current.free = performance.now() + Math.max(100, 2 * (performance.now() - started));
  };
  useEffect(() => {
    const pass = slicing.current;
    if (!cutModel || !handle || !cut.axis) {
      window.clearTimeout(pass.timer);
      pass.timer = 0;
      setSliced(null);
      onSection(null);
    } else if (!pass.timer) {
      pass.timer = window.setTimeout(() => {
        pass.timer = 0;
        slice.current();
      }, Math.max(40, pass.free - performance.now()));
    }
  }, [cutModel, handle, cut.axis, onSection]);
  useEffect(() => {
    const pass = slicing.current;
    return () => window.clearTimeout(pass.timer);
  }, []);


  // ---- a better model takes the place of the one on the screen ------------------------------------
  // it waits until it has been read, nothing moves, and no tool or comparison holds on to the model that is there; a
  // picture covers the moment in which the arm, the breast and the operation are put on the new one
  const [readyModel, setReadyModel] = useState<string | null>(null);
  const picture = useRef<Picture | null>(null);
  const coverRef = useRef<HTMLCanvasElement>(null);
  const [covered, setCovered] = useState(false);
  const replaced = useRef<ModelHandle | null>(null);
  const now = useRef({ handle, animating });
  now.current = { handle, animating };
  const { next: nextModel, take: takeModel } = file;
  const held = animating || !handle || Boolean(beside || drawing || quiz || asked || ar) || palpating || study.ruler;
  useEffect(() => {
    if (!nextModel || readyModel !== nextModel || held) return;
    let live = true;
    let timer = 0;
    const look = () => {
      const [camera, cover] = [picture.current, coverRef.current];
      if (!live) return;
      if (!camera || !cover || document.hidden || camera.still() < 900) {
        timer = window.setTimeout(look, 250);
        return;
      }
      camera.take(cover);
      replaced.current = now.current.handle;
      setCovered(true);
      takeModel(replaced.current?.root);
    };
    // (the arm of the new model comes from a file of its own)
    if (pose) loadPose(variantOf(nextModel), pose).then(look, look);
    else look();
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [nextModel, readyModel, held, pose, takeModel]);
  useEffect(() => {
    if (!covered) return;
    const start = performance.now();
    const timer = window.setInterval(() => {
      const placed = now.current.handle !== replaced.current && !now.current.animating && (picture.current?.still() ?? 0) > 150;
      if (placed || performance.now() - start > 12000) setCovered(false);
    }, 80);
    return () => window.clearInterval(timer);
  }, [covered]);

  const captionTop = (insets?.top ?? 0) + (mobile ? 10 : 16);
  /** what is written over the picture (the caption of a step, the names of zones): the labels keep off it */
  const [written, setWritten] = useState<Area[]>([]);
  useLayoutEffect(() => {
    const shell = shellRef.current;
    if (!shell) return;
    const items = [...shell.querySelectorAll("[data-written]")];
    const read = () => {
      const { left, top } = shell.getBoundingClientRect();
      setWritten(items.map((item) => item.getBoundingClientRect()).map((box) => ({ x: box.left - left, y: box.top - top, w: box.width, h: box.height })));
    };
    // (called at once, and again when the letters or the picture change size)
    const observer = new ResizeObserver(read);
    [shell, ...items].forEach((item) => observer.observe(item));
    return () => observer.disconnect();
  }, [view, space, split, asked, labelMode, closed, skinOpaque, detail, captionTop]);
  /** the two halves of a comparison, between the bars of the phone */
  const [above, below] = [props.insets?.top ?? 0, props.insets?.bottom ?? 0];
  const half = `calc((100% - ${above + below}px) / 2)`;
  const places = {
    still: split === "rows" ? { top: above, height: half, left: 0, right: 0 } : { top: 0, bottom: 0, left: 0, width: "50%" },
    live: split === "rows" ? { bottom: below, height: half, left: 0, right: 0 } : { top: 0, bottom: 0, left: split ? "50%" : 0, right: 0 },
  };

  const pins = allAnchors.size > 0 && (
    <PinOverlay
      store={pinStore}
      entries={allEntries}
      activePin={asked ? null : activePin}
      onPin={asked || !onPin ? () => undefined : onPin}
      onOpenDetails={ar || !onOpenDetails ? (structure) => onSelect(structure) : onOpenDetails}
      onOpenNote={ar ? undefined : onOpenNote}
      showNames={labelMode === "names" || Boolean(asked?.name)}
      sparse={Boolean(ar)}
      compact={mobile}
      width={shellSize.width}
      height={shellSize.height}
      insets={ar ? AR_BARS : insets ?? { top: 0, bottom: 0 }}
      written={ar ? undefined : written}
    />
  );

  // light sand stage (MamaFlow Anatomia): the canvas fills the area its layout gives it
  return (
    <div ref={stageRef} className="viewer-shell stage-bg absolute inset-0 overflow-hidden" aria-busy={!handle || animating}>
      {beside && split && (
        <div className="absolute overflow-hidden" style={places.still}>
          <canvas ref={pictureRef} className="absolute inset-0 h-full w-full cursor-grab touch-none" role="img" aria-label={`${beside.detail}: ${beside.title}`} />
          <SideCaption title={beside.title} detail={beside.detail} top={captionTop} mobile={mobile} wide={split === "columns"} onSwap={onSwapSides} onEnd={onEndComparison} />
          <div className={`pointer-events-none absolute bg-line ${split === "rows" ? "inset-x-0 bottom-0 h-px" : "inset-y-0 right-0 w-px"}`} aria-hidden />
        </div>
      )}
      <div ref={shellRef} className="absolute overflow-hidden" style={places.live}>
        <p className="sr-only" role="status">
          {caption}
        </p>
        {/* names of what is painted on the model: the zones of the view (not while a question may ask for them) and the space */}
        {!split && Boolean(space || (view.zones && !asked && labelMode !== "hidden")) && (
          <div className="pointer-events-none absolute left-3 z-10 flex max-w-[calc(100%-5.5rem)] flex-col items-start gap-1.5" style={{ top: (insets?.top ?? 0) + 12 }}>
            {[...(asked || labelMode === "hidden" ? [] : view.zones ?? []), ...(space ? [space] : [])].map((named) => (
              <span key={named.label} data-written className="glass flex items-center gap-1.5 rounded-full border border-line px-3 py-1.5 text-xs font-semibold leading-tight text-ink shadow-glass">
                {"color" in named && <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: named.color }} aria-hidden />}
                {named.label}
              </span>
            ))}
          </div>
        )}
        <ViewerGuard
          onRetry={() => {
            setHandle(null);
            file.retry();
          }}
        >
          <Canvas
            key={canvas}
            role="img"
            aria-label={`Modelo 3D: ${caption}`}
            frameloop="demand"
            camera={{ position: frame.position.toArray(), fov: 40, near: 0.05, far: 200 }}
            shadows={!lowPower}
            dpr={lowPower ? [1, 1.5] : [1, 2]}
            gl={{ antialias: true, localClippingEnabled: true, toneMapping: look.toneMapping, toneMappingExposure: look.exposure, powerPreference: "high-performance" }}
            onCreated={({ gl }) => {
              // phones take the graphics card from pages left in the background: the scene is then built again
              gl.domElement.addEventListener("webglcontextlost", () => window.setTimeout(() => gl.domElement.isConnected && setCanvas((value) => value + 1), 200));
            }}
            onPointerMissed={(event) => {
              if (event.type !== "click") return;
              onSelect(null);
              onPin?.(null);
            }}
          >
            <StudioEnvironment intensity={look.environment} />
            <hemisphereLight args={["#fffaf4", "#cdbba6", look.hemisphere]} />
            <CameraLights intensity={look.lights} shadows={!lowPower} />
            <group ref={bodyRef} rotation={frame.rotation}>
              {beside?.model && <StillPass still={beside.model} body={bodyRef} picture={pictureRef} />}
              {nextModel && handle && <NextModel path={nextModel} onReady={setReadyModel} />}
              {modelPath && (
                <Suspense fallback={null}>
                  <HybridModel
                    modelPath={modelPath}
                    visible={visible}
                    activeStructures={activeStructures}
                    viewMode={viewMode}
                    planes={planes}
                    selected={selected}
                    highlight={highlight}
                    emphasised={emphasised}
                    manipulation={dissection.manipulations}
                    retracted={dissection.retracted}
                    lowPower={lowPower}
                    selectedMeshes={selectedMeshes}
                    translucent={translucent}
                    solid={solid}
                    proximity={study.proximity}
                    fadeMs={view.surgery ? 650 : 0}
                    hiddenMeshes={hiddenMeshes}
                    posed={Boolean(pose || settledPose || poseAnimating)}
                    opened={stepFrame > 0 || Boolean(lensAt)}
                    pickSkin={palpating || (study.ruler && study.rulerOnSkin)}
                    onReady={handleReady}
                    onPick={(structure, info) => {
                      // a tap within 9 mm of a shown landmark picks the landmark (rulers and quizzes still get the point)
                      if (info && onPickLandmark && study.landmarks && !quiz) {
                        let best: string | null = null;
                        let bestMm = 9;
                        for (const item of landmarkItems) {
                          const d = Math.hypot(item.point[0] - info.point[0], item.point[1] - info.point[1], item.point[2] - info.point[2]) / mm;
                          if (d < bestMm) {
                            bestMm = d;
                            best = item.id;
                          }
                        }
                        if (best) {
                          onPickLandmark(best, info);
                          return;
                        }
                      }
                      onSelect(structure, info);
                    }}
                  />
                </Suspense>
              )}
              {landmarkItems.length > 0 && <LandmarkDots items={landmarkItems} selected={selectedLandmark} review={reviewStatus} showNames={labelMode !== "hidden" || Boolean(selectedLandmark)} />}
              {attachmentItems.length > 0 && !animating && (
                <AttachmentAreas items={attachmentItems} buffers={buffers} planes={openings.within} mats={settledPose ? mats : null} onPick={(item) => onPickAttachment?.(item)} />
              )}
              {fibreItems.length > 0 && !animating && <FibreLines items={fibreItems} buffers={buffers} planes={openings.within} pose={settledPose} />}
              {selectedRegion && !animating && <RegionHighlight key={settledPose ?? "rest"} root={handle?.root ?? null} structure={selectedRegion.structure} labelIndex={selectedRegion.labelIndex} buffers={buffers} planes={openings.within} />}
              {markings.length > 0 && <SkinMarkings markings={markings} planes={openings.onSkin} />}
              {zones.length > 0 && <PerforatorZones zones={zones} planes={openings.onSkin} />}
              {skinTools.found && <FingerMark found={skinTools.found} />}
              {skinTools.tape && <TapeMark ends={skinTools.tape.ends} way={skinTools.tape.way} />}
              {skinTools.answer && quiz && <PalpateFeedback {...skinTools.answer} name={quiz.name} />}
              {skinTools.body && skinTools.drawn && <DrawnMark body={skinTools.body} strokes={skinTools.drawn.strokes} result={skinTools.drawn.told.result} reference={skinTools.drawn.reference} />}
              {drawing && !drawing.compared && skinTools.body && handle && onStrokes && <SkinPen body={skinTools.body} root={handle.root} onStrokes={onStrokes} />}
              {palpating && <SkinLens centre={lensAt} radius={lensMm(lensOver)} />}
              {quizPoint && quiz && <QuizFeedback target={quizPoint} guess={quiz.guess} name={quiz.name} />}
              <SectionCaps section={section} planeNormal={cutModel ? cutModel.plane.normal : null} selected={selected} tint={highlight} />
              {!unsettled && !closed && !asked && <PackOverlay view={view} snap={handle?.snap ?? null} annotations={annotations} store={pinStore} />}
              <MotionArrows motion={motion} technique={view.surgery?.technique ?? null} />
              {space && !unsettled && !closed && !asked && <SpaceOverlay space={space} snap={handle?.snap ?? null} sight={sight} annotations={annotations} store={pinStore} />}
              {asked && handle && !animating && <ShownThrough root={handle.root} about={asked.about} color={askedColor} />}
              {selected && !animating && <SelectionMarker structure={selected} snap={handle?.snap ?? null} showName={!mobile && labelMode !== "hidden"} />}
            </group>
            <OrbitControls makeDefault enableDamping dampingFactor={0.12} />
            {ar ? (
              <ArStage run={ar} body={bodyRef} floor={FLOOR} from={seenFrom} signature={cameraSignature} />
            ) : (
              <>
                {!lowPower && <FloorShadow y={FLOOR} />}
                <CameraDirector frame={frame} signature={cameraSignature} stage={view.surgery ? viewKey : ""} scene={`${viewKey}|${focus?.nonce ?? ""}`} back={back} smooth={Boolean(view.surgery)} settled={anchorShift.lengthSq() === 0} />
                <CameraFollow shift={anchorShift} signature={cameraSignature} />
                <CameraHold signature={cameraSignature} held={heldCamera} />
                <CameraKeys />
                {insets && <ViewInsets top={insets.top} bottom={insets.bottom} />}
              </>
            )}
            <SteadyTurning />
            <PictureTaker picture={picture} />
            <Invalidator deps={[cutModel, skinModel, rotationMatrix]} />
            <Inspector view={viewKey} busy={!handle?.wears(visible) || animating || uncut} store={pinStore} />
            <PinProjector anchors={unsettled ? emptyAnchors : allAnchors} courses={labelLines} rotation={frame.rotation} store={pinStore} over={arRoot} />
            {labelSpots && !ar && !unsettled && !closed && !asked && labelMode !== "hidden" && found?.of !== ownAnchors && <PinSeeker places={labelSpots} rotation={frame.rotation} store={pinStore} onFound={findPlaces} />}
          </Canvas>
          {!handle && !file.failed && (
            <div className="pointer-events-none absolute inset-x-0" style={{ top: insets?.top ?? 0, bottom: insets?.bottom ?? 0 }}>
              <LoadingModel path={file.waiting} />
            </div>
          )}
        </ViewerGuard>
        <canvas ref={coverRef} aria-hidden className={`pointer-events-none absolute inset-0 h-full w-full transition-opacity duration-300 ${covered ? "opacity-100 !duration-0" : "opacity-0"}`} />
        {file.failed && <NoModel text="O modelo não carregou. Confira a conexão." onRetry={file.retry} />}
        {pins && (arRoot ? createPortal(pins, arRoot) : pins)}
        {/* (its caption may name what a question asks for, and the pin has the room) */}
        {split && !surgery && !asked?.pin && <SideCaption title={view.title} detail={detail ?? ""} top={captionTop} mobile={mobile} />}
        {surgery && !asked?.pin && (
          <div
            data-written
            className={`glass absolute z-10 flex flex-wrap items-center gap-1.5 rounded-[18px] border border-line py-1 pl-3 pr-1 text-xs text-ink-2 shadow-glass ${mobile ? "left-3 max-w-[calc(100%-5.5rem)]" : split ? "left-4 max-w-[calc(100%-5.5rem)]" : "left-4 max-w-[60%]"}`}
            style={{ top: captionTop }}
          >
            <span className="mr-0.5 py-1 leading-tight">
              {split && <span className="block text-[11px] text-muted">{detail}</span>}
              <span className="font-semibold text-ink">{split ? view.title : surgery.caption ?? stepFramesOf(surgery.technique)[surgery.frame]?.label}</span>
            </span>
            {/* (the tools on the skin show it closed) */}
            {onSkinMode && !closed && (
              <button
                type="button"
                onClick={() => onSkinMode(skinOpaque ? "translucent" : "opaque")}
                className="flex items-center gap-1 rounded-full bg-warm px-2.5 py-1 font-semibold text-ink transition active:bg-line"
                aria-label={skinOpaque ? "Deixar a pele transparente" : "Deixar a pele opaca"}
                aria-pressed={skinMode !== "auto"}
              >
                <Shirt size={12} /> {skinOpaque ? "Pele transparente" : "Pele opaca"}
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
