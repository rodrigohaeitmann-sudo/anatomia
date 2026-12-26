"use client";

import { useEffect, useMemo, useRef, useState, type MutableRefObject } from "react";
import type { ArCopy } from "@/components/viewer/ArStage";
import { AR_SCALE, arSizes, askSession, findArWay, type ArControl, type ArPhase, type ArRun, type ArWay } from "@/lib/ar";
import { drawnBy } from "@/lib/frames";

/** The view on the screen as a file for Quick Look, with a picture of it; `key`: the scene and the size it was made of. */
export type ArFile = { url: string; picture: string; key: string };

const refused: Record<string, string> = {
  NotAllowedError: "O navegador não deixou usar a câmera. Libere a câmera e a realidade aumentada para este site e tente de novo.",
  NotSupportedError: "Este aparelho não abriu a realidade aumentada. No Android ela depende do Google Play Services para RA.",
};

/**
 * The model on a table. `before`: what has to be left before the camera opens; `grab`: a still copy of the model on the
 * screen; `scene`: what tells one picture of it from another (the file of the iPhone is then made anew).
 */
export function useAr({ before, grab, scene }: { before: () => void; grab: MutableRefObject<(() => ArCopy | null) | null>; scene: string }) {
  const [way, setWay] = useState<ArWay | null>(null);
  const [session, setSession] = useState<XRSession | null>(null);
  const [phase, setPhase] = useState<ArPhase>("seeking");
  const [scale, setScaleNow] = useState(arSizes[0].scale);
  const [problem, setProblem] = useState<string | null>(null);
  const [making, setMaking] = useState(false);
  const [file, setFile] = useState<ArFile | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const control = useRef<ArControl | null>(null);
  useEffect(() => {
    let live = true;
    findArWay().then((found) => live && setWay(found));
    return () => {
      live = false;
    };
  }, []);
  // the camera is let go with the page
  useEffect(
    () => () => {
      session?.end().catch(() => undefined);
    },
    [session],
  );
  const asking = useRef(false);
  const start = async () => {
    if (!root.current || asking.current || session) return;
    asking.current = true;
    setProblem(null);
    try {
      const next = await askSession(root.current);
      before();
      setPhase("seeking");
      drawnBy(next);
      next.addEventListener("end", () => {
        drawnBy(null);
        setSession(null);
      });
      setSession(next);
    } catch (error) {
      setProblem(refused[(error as Error).name] ?? "A câmera não abriu. Tente de novo.");
    } finally {
      asking.current = false;
    }
  };
  const setScale = (next: number) => setScaleNow(Math.min(AR_SCALE.max, Math.max(AR_SCALE.min, next)));

  const key = `${scene}|${scale}`;
  useEffect(() => {
    if (file && file.key !== key) setFile(null);
  }, [file, key]);
  // (Quick Look may still be reading it when the page lets it go)
  useEffect(
    () => () => {
      if (file) window.setTimeout(() => URL.revokeObjectURL(file.url), 60000);
    },
    [file],
  );
  const prepare = async () => {
    setProblem(null);
    setMaking(true);
    // (the button shows that it works before the page is busy)
    await new Promise((resolve) => window.setTimeout(resolve, 60));
    const still = grab.current?.() ?? null;
    try {
      if (!still) throw new Error("nothing to copy");
      const { quickLookFile } = await import("@/lib/quickLook");
      setFile({ url: URL.createObjectURL(await quickLookFile(still, still.yaw, scale)), picture: still.picture, key });
    } catch {
      setProblem("Não foi possível preparar o modelo. Espere a vista terminar de carregar e tente de novo.");
    } finally {
      still?.dispose();
      setMaking(false);
    }
  };

  const run = useMemo((): ArRun | null => (session && root.current ? { session, root: root.current, phase, scale, control, onPhase: setPhase } : null), [session, phase, scale]);
  return { way, run, phase, scale, setScale, start, stop: () => session?.end().catch(() => undefined), problem, root, control, prepare, making, file };
}
