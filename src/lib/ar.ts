/**
 * Augmented reality: the model of the view on a table, seen through the camera of the phone. Chrome on Android draws it
 * live, in a WebXR session. Safari on the iPhone has no such sessions: it opens a still copy of the model in its own
 * viewer, Quick Look (src/lib/quickLook.ts).
 */
export type ArWay = "live" | "quicklook" | "none";

/** What the device can do; it is asked once. */
let known: Promise<ArWay> | null = null;
export function findArWay(): Promise<ArWay> {
  known ??= (async (): Promise<ArWay> => {
    if (await navigator.xr?.isSessionSupported("immersive-ar").catch(() => false)) return "live";
    return document.createElement("a").relList?.supports?.("ar") ? "quicklook" : "none";
  })();
  return known;
}

/** Asks for the camera; to be called from a tap. `root`: what stays drawn over the picture of the camera. */
export function askSession(root: HTMLElement): Promise<XRSession> {
  return navigator.xr!.requestSession("immersive-ar", { requiredFeatures: ["hit-test"], optionalFeatures: ["dom-overlay", "anchors"], domOverlay: { root } });
}

export type ArSize = { id: "half" | "life"; label: string; scale: number };
/** half its size it fits on a table; at life size it stands on it as a bust would */
export const arSizes: ArSize[] = [
  { id: "half", label: "Metade", scale: 0.5 },
  { id: "life", label: "Tamanho real", scale: 1 },
];
export const AR_SCALE = { min: 0.15, max: 1.6 };
/** The axis of the trunk, about which the model stands and turns: the midline, in the middle of the rib cage (mm). */
export const TRUNK_AXIS = { x: 41.6, z: -36 };

/** `seeking`: no table has been seen yet; `found`: a tap puts the model where the ring is; `placed`: it stands there */
export type ArPhase = "seeking" | "found" | "placed";

/** what the panel over the camera does to the model */
export type ArControl = {
  place: () => void;
  /** takes it up again, to put it somewhere else */
  lift: () => void;
  /** radians about its own axis, more than 0 as a finger that goes to the right turns it */
  turn: (angle: number) => void;
  /** a tap on it, at these shares of the width and the height of the screen */
  tap: (x: number, y: number) => void;
};

/** A session on the screen. */
export type ArRun = {
  session: XRSession;
  /** the panel over the camera: the labels are drawn there */
  root: HTMLElement;
  phase: ArPhase;
  /** 1: life size */
  scale: number;
  control: { current: ArControl | null };
  onPhase: (phase: ArPhase) => void;
};
