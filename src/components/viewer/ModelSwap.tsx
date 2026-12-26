"use client";

import { Component, Suspense, useEffect, useRef, useSyncExternalStore, type MutableRefObject, type ReactNode } from "react";
import { useGLTF } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import type * as THREE from "three";
import { assetUrl } from "@/lib/assets";
import { modelProgress } from "@/lib/modelFile";

/** What is seen until the first model is in place: how much of `path` is here, then (null) that its parts are being put together. */
export function LoadingModel({ path }: { path: string | null }) {
  const percent = useSyncExternalStore(modelProgress.subscribe, () => modelProgress.of(path), () => null);
  return (
    <div className="grid h-full place-items-center">
      <div
        role="progressbar"
        aria-label={path ? "Carregando o modelo" : "Montando o modelo"}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent ?? undefined}
        className="w-56 rounded-2xl border border-line bg-surface px-4 py-3 text-center text-[13px] font-semibold text-ink shadow-glass"
      >
        {path ? `Carregando o modelo…${percent === null ? "" : ` ${percent}%`}` : "Montando o modelo…"}
        <div className="mt-2 h-1 overflow-hidden rounded bg-line">
          <div className={`h-full rounded bg-ink ${percent === null ? "animate-pulse" : ""}`} style={{ width: `${percent ?? 100}%` }} />
        </div>
      </div>
    </div>
  );
}

/** Over the stage when there is no model to show. */
export function NoModel({ text, onRetry }: { text: string; onRetry: () => void }) {
  return (
    <div className="absolute inset-0 z-20 grid place-items-center px-6">
      <div role="alert" className="flex max-w-[320px] flex-col items-center gap-3 rounded-[22px] border border-line bg-surface px-6 py-5 text-center shadow-menu">
        <p className="text-[15px] font-medium leading-snug text-ink">{text}</p>
        <button type="button" onClick={onRetry} className="rounded-full bg-ink px-5 py-2.5 text-sm font-semibold text-on-ink">
          Tentar de novo
        </button>
      </div>
    </div>
  );
}

/** A fault of the 3D canvas (no graphics card for it, a file that is broken) takes only its place, not the whole app. */
export class ViewerGuard extends Component<{ children: ReactNode; onRetry: () => void }, { fault: boolean }> {
  state = { fault: false };
  static getDerivedStateFromError() {
    return { fault: true };
  }
  render() {
    if (!this.state.fault) return this.props.children;
    const drawable = typeof document !== "undefined" && Boolean(document.createElement("canvas").getContext("webgl2"));
    return (
      <NoModel
        text={drawable ? "O modelo não pôde ser montado." : "Este navegador não consegue desenhar em 3D (WebGL 2). Tente outro, ou ligue a aceleração gráfica nos ajustes dele."}
        onRetry={() => {
          this.props.onRetry();
          this.setState({ fault: false });
        }}
      />
    );
  }
}

function Parsed({ path, onReady }: { path: string; onReady: (path: string) => void }) {
  useGLTF(assetUrl(path), false, true);
  useEffect(() => onReady(path), [path, onReady]);
  return null;
}
/** one that cannot be read is let go: the model on the screen stays */
class LetGo extends Component<{ children: ReactNode }, { fault: boolean }> {
  state = { fault: false };
  static getDerivedStateFromError() {
    return { fault: true };
  }
  render() {
    return this.state.fault ? null : this.props.children;
  }
}
/** Reads the next model while another is on the screen, and tells when it can be put in place at once. */
export const NextModel = (props: { path: string; onReady: (path: string) => void }) => (
  <LetGo key={props.path}>
    <Suspense fallback={null}>
      <Parsed {...props} />
    </Suspense>
  </LetGo>
);

export type Picture = {
  /** copies what is on the screen */
  take: (to: HTMLCanvasElement) => void;
  /** ms since the last frame was drawn: nothing has moved since then */
  still: () => number;
};

/** A picture of the canvas, to cover it while another model takes its place. */
export function PictureTaker({ picture }: { picture: MutableRefObject<Picture | null> }) {
  const { gl, scene, camera } = useThree();
  const last = useRef(0);
  useFrame(() => {
    last.current = performance.now();
  });
  useEffect(() => {
    const own: Picture = {
      take: (to) => {
        gl.render(scene, camera);
        Object.assign(to, { width: gl.domElement.width, height: gl.domElement.height });
        to.getContext("2d")?.drawImage(gl.domElement, 0, 0);
      },
      still: () => performance.now() - last.current,
    };
    picture.current = own;
    return () => {
      if (picture.current === own) picture.current = null;
    };
  }, [gl, scene, camera, picture]);
  return null;
}

/** frames slower than this (ms), while the model is turned by hand, are drawn with fewer pixels until it stops */
const SLOW_FRAME_MS = 45;
/** frames that tell it */
const TELLING = 6;
/** share of the pixels' side kept then; never less than one per point of the screen */
const FEWER = 0.6;

/** Keeps the model turning smoothly on a slow graphics card: fewer pixels while it moves, all of them as soon as it stops. */
export function SteadyTurning() {
  const { controls, gl, setDpr, invalidate } = useThree();
  /** whole: the pixels per point to go back to, while there are fewer */
  const turn = useRef({ moving: false, frames: 0, spent: 0, whole: 0 });
  // (the change is made right before a frame is drawn: it empties the canvas)
  useFrame(() => {
    const t = turn.current;
    if (!t.moving || t.whole) return;
    const ratio = gl.getPixelRatio();
    if (t.frames >= TELLING && t.spent / t.frames > SLOW_FRAME_MS && ratio > 1) {
      t.whole = ratio;
      setDpr(Math.max(1, ratio * FEWER));
      return;
    }
    // how long until the browser is ready for another, whether the finger goes on or not
    const start = performance.now();
    requestAnimationFrame(() => {
      t.frames += 1;
      t.spent += performance.now() - start;
    });
  });
  useEffect(() => {
    const orbit = controls as unknown as THREE.EventDispatcher<{ start: object; end: object }> | null;
    if (!orbit) return;
    const t = turn.current;
    let timer = 0;
    const start = () => {
      window.clearTimeout(timer);
      Object.assign(t, { moving: true, frames: 0, spent: 0 });
    };
    const stop = () => {
      t.moving = false;
      if (!t.whole) return;
      setDpr(t.whole);
      t.whole = 0;
      invalidate();
    };
    // (it glides on for a moment after the finger is lifted)
    const end = () => {
      timer = window.setTimeout(stop, 350);
    };
    orbit.addEventListener("start", start);
    orbit.addEventListener("end", end);
    return () => {
      orbit.removeEventListener("start", start);
      orbit.removeEventListener("end", end);
      window.clearTimeout(timer);
      stop();
    };
  }, [controls, invalidate, setDpr]);
  return null;
}
