import { useCallback, useSyncExternalStore } from "react";
import type { Landmark } from "@/lib/modelConfig";

/**
 * Where a point of the model is for the viewer: in front, behind another structure, or on the other side of the body.
 * Measured on the image itself (viewer/PinProbes.tsx).
 */
export type PinState = "front" | "covered" | "far";

/** `course`: other points, on the picture, of the line it names (a scar, a cut, a mark of the pen) */
export type ProjectedPin = { key: string; x: number; y: number; visible: boolean; state: PinState; course?: [number, number][] };

/**
 * Positions of the pins on the screen and what covers them. It lives outside React's state: while the camera moves it
 * changes in every frame, and only the components that read it render again.
 */
export class PinStore {
  pins: ProjectedPin[] = [];
  /** how large a mm of the model is on the screen, at the nearest pin (px) */
  pxPerMm = 1;
  /** covered labels are looking for a place that is seen (viewer/PinSeeker.tsx) */
  seeking = false;
  /** the graphics card has not yet told what covers the pins in the picture drawn last (viewer/PinProbes.tsx) */
  waiting = false;
  private states = new Map<string, PinState>();
  private probes = new Map<string, Landmark>();
  private listeners = new Set<() => void>();
  private probeListeners = new Set<() => void>();
  private signature = "";

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  /** points measured besides the pins (titles of zones, names of skin markings), by key */
  extraProbes = () => this.probes;

  onProbes = (listener: () => void) => {
    this.probeListeners.add(listener);
    return () => {
      this.probeListeners.delete(listener);
    };
  };

  addProbe(key: string, point: Landmark) {
    this.probes.set(key, point);
    this.probeListeners.forEach((listener) => listener());
    return () => {
      this.probes.delete(key);
      this.states.delete(key);
      this.probeListeners.forEach((listener) => listener());
    };
  }

  stateOf = (key: string): PinState => this.states.get(key) ?? "front";

  setPins(pins: ProjectedPin[], pxPerMm = this.pxPerMm) {
    this.pxPerMm = pxPerMm;
    const signature = pins.map(({ key, x, y, visible, state, course }) => `${key}:${Math.round(x)}:${Math.round(y)}:${visible}:${state}:${course?.at(-1)?.map(Math.round)}`).join("|");
    if (signature === this.signature) return;
    this.signature = signature;
    this.pins = pins;
    this.emit();
  }

  /** returns whether anything changed */
  setStates(states: Map<string, PinState>) {
    let changed = false;
    states.forEach((state, key) => {
      if (this.states.get(key) === state) return;
      this.states.set(key, state);
      changed = true;
    });
    if (!changed) return false;
    this.pins = this.pins.map((pin) => {
      const state = this.stateOf(pin.key);
      return state === pin.state ? pin : { ...pin, state };
    });
    this.emit();
    return true;
  }

  private emit() {
    this.listeners.forEach((listener) => listener());
  }
}

const nothing: ProjectedPin[] = [];
const never = () => () => undefined;

export function usePins(store: PinStore) {
  return useSyncExternalStore(
    store.subscribe,
    () => store.pins,
    () => nothing,
  );
}

export function usePinState(store: PinStore | null, key: string): PinState {
  const read = useCallback(() => (store ? store.stateOf(key) : "front"), [store, key]);
  return useSyncExternalStore(store ? store.subscribe : never, read, () => "front" as PinState);
}
