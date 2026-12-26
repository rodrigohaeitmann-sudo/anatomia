"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import type * as THREE from "three";
import { layerLandmarks } from "@/lib/anatomyLayers";
import { posedLandmark } from "@/lib/armPoses";
import type { Landmark, ModelMeshRecord } from "@/lib/modelConfig";
import { feltCategories, sternalLineMm, type Palpation } from "@/lib/palpation";
import { compareDrawing, lineLength, type DrawingResult, type ReferenceLine } from "@/lib/skinDrawing";
import type { Vec3 } from "@/lib/surfaceMesh";
import type { RulerEnd, SkinAnchor } from "@/lib/viewerTypes";
import { BodyNow, type Presence, type WayOnSkin } from "./bodyNow";
import { mm } from "./shared";

/** a landmark that is an end of the tape, or is looked for on the skin, may lie this deep under it (mm) */
const LANDMARK_DEPTH = 60;
/** nearer to the midline than this (mm) a landmark has no fellow on the other side */
const ON_MIDLINE = 8;
/** the same landmark on the other side of the body, whose bones are the mirror image (and whose arm keeps still) */
const fellowOf = (point: Landmark): Vec3 | null => (Math.abs(point[0] / mm - sternalLineMm) < ON_MIDLINE ? null : [2 * sternalLineMm - point[0] / mm, point[1] / mm, point[2] / mm]);

type Input = {
  /** the model, or null while it is moving (or not there yet) */
  root: THREE.Object3D | null;
  /** a tool works on the skin, or only needs places in space */
  wanted: "skin" | "points" | null;
  /** changes whenever the model changes its shape */
  shape: string;
  /** what is part of the body now */
  present: (record: ModelMeshRecord) => Presence;
  pose: string | null;
  mats: THREE.Matrix4[];
  /** corrected positions of landmarks (the specialist's review) */
  review: Record<string, { point?: Landmark } | undefined>;
  finger: SkinAnchor | null;
  ends: RulerEnd[];
  rulerOnSkin: boolean;
  /** "Palpe e confirme": where the finger went and the landmark that was asked for */
  exam: { finger: SkinAnchor; landmark: string } | null;
  /** "Desenhar na pele": the lines, and what they are compared with once the user asks for it */
  drawing: DrawnInput | null;
  onPalpation?: (found: Palpation | null) => void;
  onRuler?: (way: WayOnSkin | null) => void;
  onExam?: (way: WayOnSkin | null) => void;
  onDrawing?: (told: DrawingTold | null) => void;
};

/** `lines`: places in mm; `meshes`: the tubes of a marking, whose centre lines are taken where they are now */
export type DrawnInput = { strokes: SkinAnchor[][]; reference: { lines?: ReferenceLine[]; meshes?: { name: string; label: string }[] } | null };
export type DrawingTold = { lengthMm: number; result: DrawingResult | null };

/**
 * The tools that work on the skin (docs/plano-revisao-modelos.md, 4.1 to 4.3): what lies under the finger, the tape, the
 * exercise and the pen. Everything is measured on the body as it is (bodyNow.ts) and again whenever its shape changes: the
 * finger, the ends of the tape and the lines are kept on their spots of the tissue.
 */
export function useSkinTools({ root, wanted, shape, present, pose, mats, review, finger, ends, rulerOnSkin, exam, drawing, onPalpation, onRuler, onExam, onDrawing }: Input) {
  // (made again with `shape`: the meshes are the same objects, their vertices are elsewhere)
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const body = useMemo(() => (root && wanted ? new BodyNow(root, present) : null), [root, wanted, shape, present]);
  // the skin is put together as soon as a tool is taken up: the first tap does not wait for it
  useEffect(() => {
    if (!body || wanted !== "skin") return;
    const timer = window.setTimeout(() => body.skin(), 80);
    return () => window.clearTimeout(timer);
  }, [body, wanted]);

  const placeOf = useCallback(
    (id: string): Vec3 | null => {
      const item = layerLandmarks.find((entry) => entry.id === id);
      if (!item) return null;
      const at = posedLandmark(id, review[id]?.point ?? item.point, mats, pose);
      return [at[0] / mm, at[1] / mm, at[2] / mm];
    },
    [review, mats, pose],
  );
  const landmarks = useMemo(
    () =>
      layerLandmarks
        .filter((item) => feltCategories.has(item.category))
        .flatMap(({ id, name, palpable, point }) => [placeOf(id)!, fellowOf(point)].filter((at): at is Vec3 => at !== null).map((at) => ({ id, name, palpable, point: at }))),
    [placeOf],
  );

  const [found, setFound] = useState<Palpation | null>(null);
  useEffect(() => setFound(body && finger ? body.palpate(finger, landmarks) : null), [body, finger, landmarks]);
  useEffect(() => onPalpation?.(found), [found, onPalpation]);

  const [tape, setTape] = useState<{ ends: Vec3[]; way: WayOnSkin | null } | null>(null);
  useEffect(() => {
    if (!body || !ends.length) {
      setTape(null);
      return;
    }
    const at = ends.map((end): Vec3 => (end.landmark && placeOf(end.landmark)) || (end.anchor && body.pointOf(end.anchor)) || [end.point[0] / mm, end.point[1] / mm, end.point[2] / mm]);
    setTape({ ends: at, way: at.length === 2 ? body.way(at[0], at[1], rulerOnSkin, LANDMARK_DEPTH) : null });
  }, [body, ends, rulerOnSkin, placeOf]);
  useEffect(() => onRuler?.(tape?.way ?? null), [tape, onRuler]);

  const [answer, setAnswer] = useState<{ finger: Vec3; landmark: Vec3; way: WayOnSkin } | null>(null);
  useEffect(() => {
    const from = exam && body?.pointOf(exam.finger);
    if (!body || !exam || !from) {
      setAnswer(null);
      return;
    }
    // either side of the body will do: the one the finger went to
    const away = (at: Vec3) => Math.hypot(at[0] - from[0], at[1] - from[1], at[2] - from[2]);
    const [to] = landmarks.filter((item) => item.id === exam.landmark).sort((a, b) => away(a.point) - away(b.point));
    setAnswer(to ? { finger: from, landmark: to.point, way: body.way(from, to.point, true, LANDMARK_DEPTH) } : null);
  }, [body, exam, landmarks]);
  useEffect(() => onExam?.(answer?.way ?? null), [answer, onExam]);

  const [drawn, setDrawn] = useState<{ strokes: Vec3[][]; reference: ReferenceLine[]; told: DrawingTold } | null>(null);
  useEffect(() => {
    if (!body || !drawing) {
      setDrawn(null);
      return;
    }
    const strokes = drawing.strokes.map((stroke) => stroke.map((anchor) => body.pointOf(anchor)).filter((at): at is Vec3 => at !== null));
    const { lines = [], meshes = [] } = drawing.reference ?? {};
    const tubes = meshes.flatMap(({ name, label }) => {
      const parts = body.tubeLines(name);
      const names = label.split(" e ");
      return parts.map((points, i) => ({ id: `${name}:${i}`, label: names.length === parts.length ? names[i] : label, points }));
    });
    const result = compareDrawing(strokes, [...lines, ...tubes]);
    // (the tubes of a marking show themselves)
    setDrawn({ strokes, reference: result ? lines : [], told: { lengthMm: strokes.reduce((sum, stroke) => sum + lineLength(stroke), 0), result } });
  }, [body, drawing]);
  useEffect(() => onDrawing?.(drawn?.told ?? null), [drawn, onDrawing]);

  return { body, found, tape, answer, drawn };
}
