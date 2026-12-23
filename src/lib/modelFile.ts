import { useGLTF } from "@react-three/drei";
import { useCallback, useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { assetUrl } from "@/lib/assets";
import { hybridTorsoModel } from "@/lib/modelConfig";

/** The two levels of detail of the model: the whole one, and the one for phones, a third of its size. */
export const wholeModel = hybridTorsoModel.modelPath;
export const lightModel = wholeModel.replace(/\.glb$/, "-mobile.glb");

/** ms the whole model may still take to arrive; beyond that the light one comes first */
const PATIENCE_MS = 5000;
/** ms of a download that tell how fast it is */
const LOOK_MS = 800;
/** bytes/ms: a page whose own files came slower than this has the light model first */
const SLOW_PAGE = 1000;
/** times a download that was cut is started again while another model is on the screen, and ms before that */
const AGAIN = 3;
const AGAIN_MS = 20000;

/** `length` in bytes: 0 when it is not known */
type Progress = { start: number; got: number; length: number };
const inProgress = new Map<string, Progress>();
const listeners = new Set<() => void>();
/** How much of a model is here (whole %, null when that cannot be told), for the loading card: only the card is drawn again when it changes. */
export const modelProgress = {
  subscribe: (listener: () => void) => {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
  of: (path: string | null) => {
    const progress = path ? inProgress.get(path) : undefined;
    return progress?.length ? Math.min(100, Math.floor((100 * progress.got) / progress.length)) : null;
  },
};

type Download = { done: Promise<void>; stop: () => void };
const downloads = new Map<string, Download>();
/**
 * Downloads a model and hands its bytes to the loader of the scene (`useGLTF`), which would otherwise ask for them again.
 * A file is downloaded once in a visit; one that failed or was stopped is asked for again.
 */
function download(path: string): Promise<void> {
  const known = downloads.get(path);
  if (known) return known.done;
  const url = assetUrl(path);
  const control = new AbortController();
  const run = async () => {
    const progress: Progress = { start: performance.now(), got: 0, length: 0 };
    const tell = () => listeners.forEach((listener) => listener());
    inProgress.set(path, progress);
    tell();
    const response = await fetch(url, { signal: control.signal });
    if (!response.ok || !response.body) throw new Error(`${path}: ${response.status}`);
    // (a compressed answer tells its packed length, while the stream gives it unpacked)
    progress.length = response.headers.get("content-encoding") ? 0 : Number(response.headers.get("content-length"));
    const parts: Uint8Array[] = [];
    const reader = response.body.getReader();
    for (let read = await reader.read(); !read.done; read = await reader.read()) {
      parts.push(read.value);
      progress.got += read.value.length;
      tell();
    }
    const bytes = new Uint8Array(progress.got);
    let at = 0;
    for (const part of parts) {
      bytes.set(part, at);
      at += part.length;
    }
    // the loader takes a file from the cache of three.js at once, when there is one: it is there only for that call
    const kept = THREE.Cache.enabled;
    THREE.Cache.enabled = true;
    THREE.Cache.add(url, bytes.buffer);
    useGLTF.preload(url, false, true);
    THREE.Cache.remove(url);
    THREE.Cache.enabled = kept;
  };
  const own: Download = { done: run(), stop: () => control.abort() };
  downloads.set(path, own);
  own.done.catch(() => downloads.get(path) === own && downloads.delete(path));
  return own.done;
}
/** The connection is left to another file. */
function stop(path: string) {
  downloads.get(path)?.stop();
  downloads.delete(path);
}
/** Resolves if a download turns out to go on for long at the speed it has had so far. */
const long = (path: string, live: () => boolean) =>
  new Promise<"long">((resolve) => {
    const timer = window.setInterval(() => {
      const progress = inProgress.get(path);
      if (!live() || !progress) return window.clearInterval(timer);
      const spent = performance.now() - progress.start;
      const left = progress.got ? (spent * (progress.length - progress.got)) / progress.got : Infinity;
      if (spent < (progress.got ? LOOK_MS : PATIENCE_MS / 2) || left < PATIENCE_MS) return;
      window.clearInterval(timer);
      resolve("long");
    }, LOOK_MS / 4);
  });

/** Whether a file is kept from an earlier visit (public/sw.js). */
async function isKept(path: string) {
  try {
    return Boolean(await caches.match(assetUrl(path)));
  } catch {
    return false; // no such storage in this browser, or not for this page
  }
}
/** Whether the files of the page itself came slowly (they are 1 MB; from the browser's cache they tell nothing). */
function slowPage() {
  const files = (performance.getEntriesByType("resource") as PerformanceResourceTiming[])
    .filter((file) => file.transferSize > 20000 && file.responseEnd > file.responseStart)
    .sort((a, b) => a.responseStart - b.responseStart);
  let [busy, end] = [0, 0];
  for (const { responseStart, responseEnd } of files) {
    busy += Math.max(0, responseEnd - Math.max(end, responseStart));
    end = Math.max(end, responseEnd);
  }
  const bytes = files.reduce((sum, file) => sum + file.transferSize, 0);
  return bytes > 2e5 && bytes / busy < SLOW_PAGE;
}

/** Forgets a model that is no longer on the screen, and frees its place in the graphics memory. */
function drop(path: string, scene?: THREE.Object3D) {
  scene?.traverse((object) => (object as THREE.Mesh).geometry?.dispose());
  useGLTF.clear(assetUrl(path));
  downloads.delete(path);
}

export type ModelFile = {
  /** file on the screen, or about to be; null until it is known which */
  path: string | null;
  /** file whose download the screen waits for */
  waiting: string | null;
  /** the better model, which has arrived while another was shown: it takes its place at a quiet moment (`take`) */
  next: string | null;
  take: (old?: THREE.Object3D) => void;
  /** nothing could be downloaded */
  failed: boolean;
  /** starts again from nothing */
  retry: () => void;
};

/**
 * The model file to draw. Where the whole model would take long to arrive, the light one comes first and is shown in the
 * meantime. `whole`: null until the kind of device is known.
 */
export function useModelFile(whole: boolean | null): ModelFile {
  const [path, setPath] = useState<string | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [waiting, setWaiting] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const shown = useRef<string | null>(null);
  const cuts = useRef(0);
  const show = useCallback((file: string | null) => {
    shown.current = file;
    setPath(file);
    setNext(null);
  }, []);

  useEffect(() => {
    if (whole === null) return;
    const goal = whole ? wholeModel : lightModel;
    setFailed(false);
    setNext(null);
    if (shown.current === goal) return;
    let on = true;
    const live = () => on;
    let again = 0;
    /** brings a file and shows it, or keeps it ready while another is on the screen */
    const bring = async (file: string) => {
      setWaiting(file);
      await download(file);
      if (!live()) return;
      if (shown.current) setNext(file);
      else show(file);
    };
    const run = async () => {
      if (whole && !shown.current && !(await isKept(goal))) {
        if (!live()) return;
        setWaiting(goal);
        const slow = slowPage() || (await Promise.race([download(goal), long(goal, live)])) === "long";
        if (!live()) return;
        if (slow) {
          stop(goal);
          // (without it there is still the whole one)
          await bring(lightModel).catch(() => undefined);
        }
      }
      if (live()) await bring(goal);
    };
    run().catch(() => {
      if (!live()) return;
      if (!shown.current) setFailed(true);
      else if (cuts.current < AGAIN) again = window.setTimeout(() => setAttempt((value) => value + 1), AGAIN_MS * 2 ** cuts.current++);
    });
    return () => {
      on = false;
      window.clearTimeout(again);
    };
  }, [whole, attempt, show]);

  const take = useCallback(
    (old?: THREE.Object3D) => {
      const before = shown.current;
      if (!next) return;
      show(next);
      if (before && before !== next) window.setTimeout(() => shown.current !== before && drop(before, old), 3000);
    },
    [next, show],
  );
  const retry = useCallback(() => {
    [wholeModel, lightModel].forEach((file) => drop(file));
    show(null);
    setAttempt((value) => value + 1);
  }, [show]);
  return { path, waiting: path ? null : waiting, next, take, failed, retry };
}
