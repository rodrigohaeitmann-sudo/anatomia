"use client";

import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { AnatomyViewer, type AskedStructure, type DrawingRequest, type FocusRequest, type NotePin, type QuizTarget, type SectionReport, type SkinMode } from "@/components/AnatomyViewer";
import type { ArCopy } from "@/components/viewer/ArStage";
import type { StillModel } from "@/components/viewer/Beside";
import type { WayOnSkin } from "@/components/viewer/bodyNow";
import type { DrawingTold } from "@/components/viewer/useSkinTools";
import { cutPoint, mm, resolvePoint } from "@/components/viewer/shared";
import { allPacks, type PackView } from "@/data/packs";
import { surgicalSpaces } from "@/data/surgicalSpaces";
import { seenFrom } from "@/lib/landmarkCards";
import { attachmentsFor, landmarkById, layerLandmarks, loadLayerBuffers, partByMesh, regionByStructure, regionLookup, skinMarkings, type LayerAttachment } from "@/lib/anatomyLayers";
import { drawingReferences, type DrawingReference } from "@/lib/drawingReferences";
import { viewAnnotations, type AnnotationEntry, type LabelMode } from "@/lib/annotations";
import { planCaseOf } from "@/lib/breastAnatomy";
import { breastStateById } from "@/lib/breastStates";
import { captionOf, comparisonsOf, type Comparison, type Other } from "@/lib/comparisons";
import { isReconstruction, stepCaseOf, stepSkinIdsOf, stepStructuresOf, stepVesselIdsOf } from "@/lib/mammaplastySteps";
import { modelStructures, structureGroups, type Landmark } from "@/lib/modelConfig";
import { useModelFile } from "@/lib/modelFile";
import type { Palpation } from "@/lib/palpation";
import { FOUND_MM, landmarksOn, nextKind, nextQuestion, palpableLandmarks, type QuizKind, type QuizResult } from "@/lib/quiz";
import { isRight, questionIds, questionOf, type Question } from "@/lib/quizQuestions";
import { addFinding, deleteFinding, reviewLandmark, updateFinding, useReview, type Finding, type FindingAspect } from "@/lib/review";
import { axisComponent } from "@/lib/sectioning";
import { addNote, FREE_PACK, FREE_VIEW, readQuiz, recordAnswer, recordState, recordVisit, updateNote, useNotes, useSettings, type Note } from "@/lib/store";
import type { PinRoom } from "@/lib/pinLayout";
import { ARM_SKIN, showsArms, TRUNK_SKIN } from "@/lib/skinParts";
import { StepPlayer, StepTrack } from "@/lib/stepPlayer";
import { listedInSteps } from "@/lib/surgeryVisibility";
import { useLowPower } from "@/lib/useLowPower";
import { useAr } from "./useAr";
import { defaultCut, defaultDissection, defaultStudy, hiddenByLayer, skeleton, type CutState, type DissectionState, type PickInfo, type RulerEnd, type SkinAnchor, type StructureVisibility, type StudyState, type ViewMode } from "@/lib/viewerTypes";

export type StudyMode = "guided" | "free";
/** tools of the dock / toolbar, plus the panels reached from the "more" menu */
export type ToolId = "layers" | "cut" | "shape" | "arm" | "note" | "study" | "quiz" | "dissection" | "structures" | "compare" | "ar" | "review";

/** ms at every view while the whole operation plays: the time to read its labels */
const STAGE_REST_MS = 3200;

const neuroGroups = new Set(["Vasos", "Nervos"]);
const skeletonOnly = (): StructureVisibility => Object.fromEntries(modelStructures.map((item) => [item.id, skeleton.includes(item.id)]));
const skeletonLandmarks = landmarksOn((id) => skeleton.includes(id));

/** A question of the self-assessment on the screen, and the answers since it was started. */
export type QuizState = {
  kind: QuizKind;
  /** the kinds that take turns: one, or all those of the pack */
  kinds: QuizKind[];
  /** what is asked: a landmark, or the id of a question with options */
  id: string | null;
  /** a question with options, and those tapped, in the order they were tapped */
  question: Question | null;
  given: number[];
  /** where the bone was touched, or the skin */
  guess: Landmark | null;
  finger: SkinAnchor | null;
  result: QuizResult | null;
  session: QuizResult[];
};
/** the whole trunk in sight, from the front or from behind: where the finger is asked to find a landmark */
const WHOLE_TRUNK = { point: [resolvePoint("jugularNotch")?.[0] ?? 0, -40 * mm, 0] as Landmark, distance: 1.9 };

/** Structures of the whole model opened in the free mode: the anatomy of both sides without skin, fasciae, schematic layer or plans. */
const freeStructures = modelStructures.filter((item) => item.listed && !item.plan && !item.schematic && item.group !== "Superfície" && item.group !== "Fáscias").map((item) => item.id);

/** The free mode is a view of its own: the whole model, no labels, framed on the breast and the axilla. */
export const freeView: PackView = {
  id: FREE_VIEW,
  title: "Modelo completo",
  description: "O modelo inteiro aberto. Toque em qualquer estrutura para ver a ficha; use Camadas para escolher o que aparece, Forma para a ptose e Braço para a posição do membro superior.",
  structures: freeStructures,
  orientation: "anterolateral",
  anchor: "breastCenter",
  distance: 1.3,
  relations: [],
};

/** where the camera stands to have a line of the body in sight, from its side (its length and a margin, in heights of a view) */
function frameOfLine({ marking, from }: NonNullable<DrawingReference["line"]>, compact: boolean) {
  const points = skinMarkings.find((item) => item.id === marking)?.points ?? [];
  const middle = [0, 1, 2].map((c) => (Math.min(...points.map((p) => p[c])) + Math.max(...points.map((p) => p[c]))) / 2) as Landmark;
  const size = points.reduce((most, p) => Math.max(most, Math.hypot(p[0] - middle[0], p[1] - middle[1], p[2] - middle[2])), 0) * 2;
  return { point: middle, from, distance: Math.max(0.6, (1.4 * (size / mm) + 90) / 617) * (compact ? 1.35 : 1) };
}

/** Display name and members of each group of structures (tool Camadas). */
const groupNames: Record<string, string> = { Superfície: "Pele", Esqueleto: "Ossos" };
export const layerGroups = structureGroups
  .map((group) => ({ group, name: groupNames[group] ?? group, ids: modelStructures.filter((item) => item.group === group && item.listed && !item.plan).map((item) => item.id) }))
  .filter((entry) => entry.ids.length > 0);

export type LayerPreset = "all" | "breast" | "neuro";
const schematicIds = new Set(modelStructures.filter((item) => item.schematic).map((item) => item.id));
const presetGroups: Record<LayerPreset, string[]> = {
  all: ["Superfície", "Mama", "Músculos", "Vasos", "Nervos", "Linfáticos", "Esqueleto"],
  breast: ["Mama", "Esqueleto"],
  neuro: ["Vasos", "Nervos", "Linfáticos", "Esqueleto"],
};

function visibilityFor(view: PackView): StructureVisibility {
  const shown = new Set(view.structures);
  if (shown.has(TRUNK_SKIN) && showsArms(view, view.pose ?? null)) shown.add(ARM_SKIN);
  return Object.fromEntries(modelStructures.map((structure) => [structure.id, shown.has(structure.id)]));
}

function cutFor(view: PackView): CutState {
  if (!view.cut) return defaultCut;
  const point = cutPoint(view);
  const absolute = point ? point[axisComponent(view.cut.axis)] + (view.cut.offsetMm ?? 0) * mm : null;
  return { axis: view.cut.axis, position: 0.5, flip: view.cut.flip ?? false, scope: view.cut.scope ?? "all", absolute };
}

function dissectionFor(view: PackView): DissectionState {
  return { ...defaultDissection, skinWindow: view.skinWindow ?? "none", manipulations: { ...view.manipulations }, retracted: {}, space: view.space ?? null };
}

export type NoteDraft = { id: string | null; text: string; point: Landmark | null; structure: string | null; awaitingPoint: boolean };
/** a finding of the review being written; it needs no point */
export type FindingDraft = NoteDraft & { about: FindingAspect };
/** the user's choices in the steps of an operation (structures shown or hidden, the skin) */
type StepPrefs = { technique: string; overrides: Record<string, boolean>; skin: SkinMode };
/** what the user has changed in a view, to find it again as it was */
type Kept = { visibility: StructureVisibility; cut: CutState; dissection: DissectionState; translucent: string[]; neuro: boolean; prefs: StepPrefs | null };
type Restore = { key: string; breast: string | null; pose: string | null; kept?: Kept };
/** a view of a pack or the free mode; with its state, as it was left */
type Place = { packId: string; index: number; state?: Omit<Restore, "key"> };
/** Two sides seen together: one keeps a still copy of the model, the other goes on as the viewer. */
type Comparing = {
  id: number;
  still: { title: string; detail: string; place: Place };
  model: StillModel | null;
  /** key of the view of the still side, while it opens */
  opening: string | null;
  /** the still side is to be taken from the screen */
  take: boolean;
  /** what the live side shows then */
  next: Place | null;
  /** where it all started, when views were opened for it */
  from: Place | null;
};
const viewAt = ({ packId, index }: Place) => (packId === FREE_PACK ? freeView : allPacks.find((entry) => entry.pack.id === packId)?.pack.views[index]);
const keyOf = (place: Place) => (place.packId === FREE_PACK ? FREE_PACK : `${place.packId}/${viewAt(place)?.id}`);
/** the other side of a comparison: a view, or the one that stays with another shape or arm */
function otherOf(other: Other, stays: Place): Place {
  if ("packId" in other) return other;
  const view = viewAt(stays) ?? freeView;
  const state = { breast: view.breast ?? null, pose: view.pose ?? null, ...stays.state, ...other };
  // (the skin of the arms goes with the arm: choosePose)
  const visibility = state.kept?.visibility;
  return { ...stays, state: { ...state, kept: state.kept && visibility && { ...state.kept, visibility: { ...visibility, [ARM_SKIN]: visibility[TRUNK_SKIN] && showsArms(view, state.pose) } } } };
}

/**
 * State and actions of the 3D viewer, shared by the phone and desktop layouts: the pack and view (guided mode) or the
 * whole model (free mode), what is shown, cut, dissection, study layers, arm position, breast shape, selection and the
 * personal notes of the view. The 3D engine itself (AnatomyViewer) is unchanged.
 */
export function useViewerController({ compact, active }: { compact: boolean; active: boolean }) {
  const settings = useSettings();
  const notes = useNotes();
  const [mode, setModeState] = useState<StudyMode>("guided");
  const [packId, setPackId] = useState(allPacks[0].pack.id);
  const [viewIndex, setViewIndexState] = useState(0);
  const [visibility, setVisibility] = useState<StructureVisibility>(() => visibilityFor(allPacks[0].pack.views[0]));
  const [viewMode, setViewMode] = useState<ViewMode>("anatomical");
  const [frameSignal, setFrameSignal] = useState(0);
  const [cut, setCut] = useState<CutState>(defaultCut);
  const [dissection, setDissection] = useState<DissectionState>(defaultDissection);
  const [selected, setSelected] = useState<string | null>(null);
  const [focus, setFocus] = useState<FocusRequest>(null);
  const [section, setSection] = useState<SectionReport>(null);
  const [labelsHidden, setLabelsHidden] = useState(false);
  const [activePin, setActivePin] = useState<string | null>(null);
  const [neuro, setNeuro] = useState(false);
  const [armPose, setArmPose] = useState<string | null>(null);
  const [poseSettled, setPoseSettled] = useState<string | null>(null);
  const [breast, setBreast] = useState<string | null>(null);
  const [breastSettled, setBreastSettled] = useState<string | null>(null);
  const [study, setStudy] = useState<StudyState>(defaultStudy);
  const [selectedPart, setSelectedPart] = useState<string | null>(null);
  const [selectedLandmark, setSelectedLandmark] = useState<string | null>(null);
  const [attachmentFocus, setAttachmentFocus] = useState<string | null>(null);
  const [finger, setFinger] = useState<SkinAnchor | null>(null);
  const [palpation, setPalpation] = useState<Palpation | null>(null);
  const [rulerEnds, setRulerEnds] = useState<RulerEnd[]>([]);
  const [rulerWay, setRulerWay] = useState<WayOnSkin | null>(null);
  const [quiz, setQuiz] = useState<QuizState | null>(null);
  /** the lines go by gesture: one that went over an edge of the body has several */
  const [drawing, setDrawing] = useState<{ reference: string | null; strokes: SkinAnchor[][][]; compared: boolean } | null>(null);
  const [drawn, setDrawn] = useState<DrawingTold | null>(null);
  const [adjusting, setAdjusting] = useState<string | null>(null);
  const [tool, setTool] = useState<ToolId | null>(null);
  const [userTranslucent, setUserTranslucent] = useState<string[]>([]);
  const [lastPick, setLastPick] = useState<Landmark | null>(null);
  const [draft, setDraft] = useState<NoteDraft | null>(null);
  const [finding, setFinding] = useState<FindingDraft | null>(null);
  const restore = useRef<Restore | null>(null);
  const pendingSelect = useRef<string | null>(null);
  const pendingPin = useRef<string | null>(null);
  /** the view about to open is the one of the marking to be drawn */
  const drawingOpens = useRef(false);
  /** the shape and the arm of before a line of the body was drawn, which is drawn at rest */
  const beforeDrawing = useRef<{ breast: string | null; pose: string | null } | null>(null);
  // the choices in the steps of a surgery hold for every step of the technique, until they are undone or another
  // technique is opened
  const [stepPrefs, setStepPrefs] = useState<StepPrefs | null>(null);
  const stepPrefsRef = useRef<StepPrefs | null>(null);
  const rememberStep = (overrides: Record<string, boolean>, skin?: SkinMode) => {
    const current = stepPrefsRef.current;
    if (!current) return;
    const next = { ...current, overrides: { ...current.overrides, ...overrides }, skin: skin ?? current.skin };
    stepPrefsRef.current = next;
    setStepPrefs(next);
  };
  const review = useReview();
  const detectedLowPower = useLowPower();
  const lowPower = detectedLowPower === null ? null : settings.quality === "auto" ? detectedLowPower : settings.quality === "low";

  const { group, pack } = useMemo(() => allPacks.find((entry) => entry.pack.id === packId) ?? allPacks[0], [packId]);
  const free = mode === "free";
  const view = free ? freeView : pack.views[viewIndex] ?? pack.views[0];
  const viewKey = free ? FREE_PACK : `${pack.id}/${view.id}`;
  const labelMode: LabelMode = labelsHidden ? "hidden" : settings.labelNames ? "names" : "pins";
  // the step-by-step sequences are drawn on the breast they were planned on
  const breastLock = view.surgery
    ? isReconstruction(view.surgery.technique) && stepCaseOf(view.surgery.technique) === "repouso"
      ? "Nos passos da mastectomia e da reconstrução a mama é a do modelo como escaneada (sem ptose, 427 mL), a forma que a reconstrução refaz."
      : `Nos passos da cirurgia a mama fica na forma em que a técnica foi planejada (${breastStateById.get(view.breast ?? "")?.label ?? "ptose grau II com hipertrofia moderada"}).`
    : undefined;
  // the timeline of the operation on screen (StepTimeline.tsx)
  const player = useMemo(() => new StepPlayer(), []);
  const technique = view.surgery?.technique ?? null;
  const track = useMemo(() => (technique ? new StepTrack(technique, pack.views) : null), [technique, pack]);
  /** the whole operation plays, with a stop at every view */
  const [touring, setTouring] = useState(false);
  // the pieces, vessels and sutures of the technique on screen can be shown or hidden like any structure
  const stepStructures = useMemo(() => (view.surgery ? stepStructuresOf(view.surgery.technique) : []), [view.surgery]);
  // (who asks the browser to save data gets the light model, unless the whole one was chosen in the settings)
  const saving = settings.quality === "auto" && typeof navigator !== "undefined" && Boolean((navigator as { connection?: { saveData?: boolean } }).connection?.saveData);
  const modelFile = useModelFile(lowPower === null ? null : !lowPower && !saving);
  const space = useMemo(() => surgicalSpaces.find((item) => item.id === dissection.space) ?? null, [dissection.space]);
  const entries = useMemo(() => viewAnnotations(view, space), [view, space]);
  const noteScope = free ? { packId: FREE_PACK, viewId: FREE_VIEW } : { packId: pack.id, viewId: view.id };
  const viewNotes = useMemo(() => notes.filter((note) => note.packId === noteScope.packId && note.viewId === noteScope.viewId), [notes, noteScope.packId, noteScope.viewId]);
  const viewFindings = useMemo(() => review.findings.filter((item) => item.packId === noteScope.packId && item.viewId === noteScope.viewId), [review.findings, noteScope.packId, noteScope.viewId]);

  /** what the search or an address asks for in the free mode: a structure, or a landmark on the bare skeleton (the id of a
   * landmark opens its card), selected and framed */
  const showWanted = useCallback((id: string) => {
    const landmark = landmarkById.get(id);
    setSelectedPart(null);
    setActivePin(null);
    if (landmark) {
      setVisibility(Object.fromEntries(modelStructures.map((item) => [item.id, skeleton.includes(item.id) || item.id === landmark.structure])));
      setDissection((current) => ({ ...current, layer: 0 }));
      setSelected(null);
      setSelectedLandmark(id);
      setFocus({ structure: landmark.structure, nonce: Date.now(), point: landmark.point, from: seenFrom(id) });
      return;
    }
    setVisibility((current) => ({ ...current, [id]: true }));
    setSelectedLandmark(null);
    setSelected(id);
    setFocus({ structure: id, nonce: Date.now(), from: seenFrom(id) });
  }, []);

  /** the complete state of a view (in the steps of a surgery, with the user's choices for the technique) */
  const applyView = useCallback((view: PackView, viewKey: string) => {
    const technique = view.surgery?.technique ?? null;
    const pending = restore.current?.key === viewKey ? restore.current : null;
    restore.current = null;
    const kept = pending?.kept;
    const prefs = technique ? (kept?.prefs ?? (stepPrefsRef.current?.technique === technique ? stepPrefsRef.current : { technique, overrides: {}, skin: "auto" as SkinMode })) : null;
    stepPrefsRef.current = prefs;
    setStepPrefs(prefs);
    setVisibility(kept?.visibility ?? { ...visibilityFor(view), ...(prefs?.overrides ?? {}) });
    setCut(kept?.cut ?? cutFor(view));
    setDissection(kept?.dissection ?? dissectionFor(view));
    setFocus(null);
    setSelected(null);
    setSelectedPart(null);
    setSelectedLandmark(null);
    setAttachmentFocus(null);
    setActivePin(null);
    setNeuro(kept?.neuro ?? false);
    setUserTranslucent(kept?.translucent ?? []);
    setStudy((current) => ({ ...current, proximity: null }));
    setFinger(null);
    setRulerEnds([]);
    setDraft(null);
    setFinding(null);
    if (!drawingOpens.current) setDrawing(null);
    drawingOpens.current = false;
    beforeDrawing.current = null;
    setArmPose(pending && !view.surgery ? pending.pose : view.pose ?? null);
    setBreast(pending && !view.surgery ? pending.breast : view.breast ?? null);
    // a note opened from the list: its pin is shown open
    if (pendingPin.current) setActivePin(pendingPin.current);
    pendingPin.current = null;
    const wanted = pendingSelect.current;
    pendingSelect.current = null;
    if (wanted) showWanted(wanted);
  }, [showWanted]);
  useEffect(() => applyView(view, viewKey), [view, viewKey, applyView]);

  // "continue where I left off": the last guided view, with its shape and arm
  useEffect(() => {
    if (active && !free) recordVisit(pack.id, view.id, view.breast ?? null, view.pose ?? null);
  }, [active, free, pack.id, view.id, view.breast, view.pose]);
  useEffect(() => {
    if (active && !free) recordState(breast, armPose);
  }, [active, free, breast, armPose]);

  // a distance-map target is always shown
  useEffect(() => {
    const targets = study.proximity;
    if (targets?.length) setVisibility((current) => ({ ...current, ...Object.fromEntries(targets.map((id) => [id, true])) }));
  }, [study.proximity]);

  // ---- navigation ------------------------------------------------------------------------------------
  const openGuided = useCallback((id: string, index = 0, state?: { breast: string | null; pose: string | null }) => {
    const entry = allPacks.find((item) => item.pack.id === id);
    if (!entry) return;
    const safeIndex = Math.max(0, Math.min(entry.pack.views.length - 1, index));
    if (state) restore.current = { key: `${id}/${entry.pack.views[safeIndex].id}`, ...state };
    setModeState("guided");
    setPackId(id);
    setViewIndexState(safeIndex);
    setTouring(false);
    setTool(null);
  }, []);
  const openFree = useCallback(
    (structure?: string | null) => {
      setTool(null);
      if (mode === "free") {
        if (structure) showWanted(structure);
        return;
      }
      pendingSelect.current = structure ?? null;
      setModeState("free");
    },
    [mode, showWanted],
  );
  const setMode = useCallback(
    (next: StudyMode) => {
      if (next === "free") openFree();
      else openGuided(packId, viewIndex);
    },
    [openFree, openGuided, packId, viewIndex],
  );
  const openView = useCallback((index: number) => setViewIndexState(Math.max(0, Math.min(pack.views.length - 1, index))), [pack.views.length]);
  const setViewIndex = useCallback(
    (index: number) => {
      setTouring(false);
      openView(index);
    },
    [openView],
  );
  const nextView = () => setViewIndex(viewIndex + 1);
  const prevView = () => setViewIndex(viewIndex - 1);

  // ---- the operation as a film: played, stopped, dragged ------------------------------------------------
  const frame = view.surgery?.frame ?? 0;
  const following = view.surgery && pack.views[viewIndex + 1]?.surgery?.technique === technique ? viewIndex + 1 : null;
  /** the tissue is at the stage of the view, and stays */
  const resting = useSyncExternalStore(
    player.subscribe,
    () => !player.moment.moving && player.moment.technique === technique && player.moment.level === frame,
    () => false,
  );
  const busy = Boolean(quiz) || Boolean(drawing) || study.palpate || study.ruler || !active || !track;
  useEffect(() => {
    if (busy) setTouring(false);
  }, [busy]);
  useEffect(() => {
    if (!touring || !resting) return;
    if (following === null) {
      setTouring(false);
      return;
    }
    const timer = window.setTimeout(() => openView(following), STAGE_REST_MS);
    return () => window.clearTimeout(timer);
  }, [touring, resting, following, viewKey, openView]);
  /** an operation goes to a stage at once, not played up to it */
  const jumpTo = (view: PackView) => {
    if (!view.surgery || player.moment.technique !== view.surgery.technique) return;
    const { frame } = view.surgery;
    player.remote?.seek(frame, frame, frame);
    player.remote?.settle();
  };
  const playSteps = () => {
    if (!track) return;
    if (touring || player.moment.moving) {
      setTouring(false);
      player.remote?.pause();
      return;
    }
    setTouring(true);
    player.remote?.resume();
    if (!resting) return;
    // from the beginning again
    const first = track.stages[0].index;
    if (following !== null) openView(following);
    else if (first === viewIndex) player.remote?.replay();
    else {
      jumpTo(pack.views[first]);
      openView(first);
    }
  };
  /** the finger on the timeline: the view of the stage it lies in opens with the tissue already there */
  const seekStep = (level: number) => {
    if (!track) return;
    setTouring(false);
    const stage = track.stageAt(level);
    // (the beginning of a view that shows a whole movement is on the way to where the view has it)
    const to = stage.index === viewIndex ? frame : stage.frame;
    player.remote?.seek(level, track.before(stage).frame, to);
    if (to !== frame) openView(stage.index);
  };
  const steps = track && {
    player,
    track,
    frame,
    touring,
    /** nothing comes after this view: playing starts again */
    ended: following === null && resting,
    replayable: frame > 0 && view.surgery?.replayFrom !== null,
    play: playSteps,
    replay: () => {
      setTouring(false);
      player.remote?.replay();
    },
    seek: seekStep,
    settle: () => player.remote?.settle(),
  };

  // ---- comparison side by side ---------------------------------------------------------------------------
  const [comparing, setComparing] = useState<Comparing | null>(null);
  const comparisonId = useRef(0);
  useEffect(() => () => comparing?.model?.dispose(), [comparing?.model]);
  const hereNow = (): Place => ({ packId: free ? FREE_PACK : pack.id, index: viewIndex, state: { breast, pose: armPose, kept: { visibility, cut, dissection, translucent: userTranslucent, neuro, prefs: stepPrefsRef.current } } });
  const openPlace = (place: Place) => {
    const target = viewAt(place);
    if (!target) return;
    const key = keyOf(place);
    jumpTo(target);
    restore.current = place.state ? { key, ...place.state } : null;
    if (key === viewKey) {
      applyView(view, viewKey);
      return;
    }
    if (place.packId !== FREE_PACK) {
      setPackId(place.packId);
      setViewIndexState(place.index);
    }
    setModeState(place.packId === FREE_PACK ? "free" : "guided");
  };
  /** what the comparison starts from: the view that stays, or the one on the screen */
  const compared = comparing?.still.place ?? null;
  const comparisons = useMemo(() => {
    if (compared) return comparisonsOf(compared.packId === FREE_PACK ? null : compared.packId, compared.index, compared.state?.breast ?? null, compared.state?.pose ?? null);
    return comparisonsOf(free ? null : pack.id, viewIndex, breast, armPose);
  }, [compared, free, pack.id, viewIndex, breast, armPose]);
  /** puts what is on the screen (or the view `item` begins with) on the still side, and the rest of the comparison on the live one */
  const compareWith = (item: Comparison | null) => {
    leaveTools();
    setTouring(false);
    setAdjusting(null);
    setDraft(null);
    deselect();
    uncover();
    // another side for the one that stays
    if (comparing?.model && item && !item.left) {
      setComparing({ ...comparing, from: comparing.from ?? comparing.still.place });
      openPlace(otherOf(item.right, comparing.still.place));
      return;
    }
    const here = hereNow();
    const left: Place = item?.left && keyOf(item.left) !== viewKey ? item.left : here;
    const leftView = viewAt(left)!;
    const opens = left !== here;
    const still = opens ? captionOf(allPacks.find((entry) => entry.pack.id === left.packId)!.pack, leftView, leftView.breast ?? null, leftView.pose ?? null) : captionNow();
    setComparing({ id: ++comparisonId.current, still: { ...still, place: left }, model: null, opening: opens ? keyOf(left) : null, take: !opens, next: item && otherOf(item.right, left), from: comparing?.from ?? (item ? here : null) });
    if (opens) openPlace(left);
  };
  const captionNow = () => captionOf(free ? null : pack, view, breast, armPose);
  // the view of the still side is on the screen with its own state (applyView ran just before)
  useEffect(() => {
    if (comparing?.opening) setComparing(comparing.opening === viewKey ? { ...comparing, opening: null, take: true } : null);
  }, [comparing, viewKey]);
  const takeStill = (id: number, model: StillModel) => {
    if (comparing?.id !== id) {
      model.dispose();
      return;
    }
    setComparing({ ...comparing, model, take: false, next: null });
    if (comparing.next) openPlace(comparing.next);
  };
  const swapSides = () => {
    if (!comparing?.model || comparing.take) return;
    setTouring(false);
    setComparing({ ...comparing, id: ++comparisonId.current, still: { ...captionNow(), place: hereNow() }, take: true, next: comparing.still.place, from: comparing.from ?? comparing.still.place });
  };
  /** `stay`: on the live side, instead of going back to where the comparison started */
  const stopComparing = (stay = false) => {
    if (!comparing) return;
    setComparing(null);
    if (!stay && comparing.from) openPlace(comparing.from);
  };
  useEffect(() => {
    if (!active) setComparing(null);
  }, [active]);

  // ---- tools that take the taps on the model: only one at a time ----------------------------------------
  /** closes the panel that lies over the body to be touched (in the free mode of the desktop it has its own column) */
  const uncover = () => {
    if (compact || !free) setTool(null);
  };
  const chooseStudy = (next: StudyState) => {
    const started = next.palpate && !study.palpate ? "palpate" : next.ruler && !study.ruler ? "ruler" : null;
    setStudy(started ? { ...next, palpate: started === "palpate", ruler: started === "ruler" } : next);
    if (started || !next.palpate) setFinger(null);
    if (started || !next.ruler) setRulerEnds([]);
    if (!started) return;
    stopComparing(true);
    setQuiz(null);
    stopDrawing();
    setAdjusting(null);
    setDraft(null);
    deselect();
    uncover();
  };
  /** leaves the tool or the exercise that is waiting for taps; false when there is none */
  const leaveTools = () => {
    if (!quiz && !study.palpate && !study.ruler && !drawing) return false;
    stopQuiz();
    stopDrawing();
    setStudy((current) => ({ ...current, palpate: false, ruler: false }));
    setFinger(null);
    setRulerEnds([]);
    return true;
  };

  // ---- drawing on the skin ------------------------------------------------------------------------------
  const drawable = useMemo(() => drawingReferences(free ? null : pack), [free, pack]);
  const reference = drawable.find((item) => item.id === drawing?.reference) ?? null;
  /** takes up the pen for a line of the body or a marking; null: to draw at will and read the length */
  const startDrawing = (id: string | null) => {
    const next = drawable.find((item) => item.id === id) ?? null;
    stopComparing(true);
    leaveTools();
    setAdjusting(null);
    setDraft(null);
    deselect();
    setDrawing({ reference: next?.id ?? null, strokes: [], compared: false });
    if (next?.marking) {
      // drawn where it is planned: in its view, with the breast of that operation
      if (next.marking.view !== viewIndex) {
        drawingOpens.current = true;
        setViewIndexState(next.marking.view);
      } else {
        setBreast(view.breast ?? null);
        setArmPose(view.pose ?? null);
        setFocus(null);
      }
      setFrameSignal((value) => value + 1);
    }
    if (next?.line) {
      if (breast || armPose) beforeDrawing.current = { breast, pose: armPose };
      setBreast(null);
      setArmPose(null);
      setFocus({ structure: TRUNK_SKIN, nonce: Date.now(), ...frameOfLine(next.line, compact) });
    }
    uncover();
  };
  const stopDrawing = () => {
    if (!drawing) return;
    if (reference?.line) setFocus(null);
    if (beforeDrawing.current) {
      setBreast(beforeDrawing.current.breast);
      setArmPose(beforeDrawing.current.pose);
    }
    beforeDrawing.current = null;
    setDrawing(null);
  };
  const addStrokes = useCallback((strokes: SkinAnchor[][]) => setDrawing((current) => current && !current.compared ? { ...current, strokes: [...current.strokes, strokes] } : current), []);
  const undoStroke = () => setDrawing((current) => current && !current.compared ? { ...current, strokes: current.strokes.slice(0, -1) } : current);
  const clearDrawing = () => setDrawing((current) => current && { ...current, strokes: [], compared: false });
  const compareDrawn = () => setDrawing((current) => (current?.reference && current.strokes.length ? { ...current, compared: true } : current));
  const nextDrawing = () => startDrawing(nextQuestion("draw", drawable.map((item) => item.id), readQuiz(), drawing?.reference ?? null));
  const drawingRequest = useMemo((): DrawingRequest | null => drawing && { strokes: drawing.strokes.flat(), compared: drawing.compared, reference }, [drawing, reference]);
  // one answer for each drawing that is compared
  const judged = useRef<SkinAnchor[][][] | null>(null);
  useEffect(() => {
    const result = drawn?.result;
    if (!drawing?.compared || !drawing.reference || !result || judged.current === drawing.strokes) return;
    judged.current = drawing.strokes;
    recordAnswer("draw", drawing.reference, { ok: result.ok, errorMm: result.meanMm });
  }, [drawing, drawn]);

  // ---- quiz -----------------------------------------------------------------------------------------
  const hidden = useMemo(() => hiddenByLayer(dissection.layer), [dissection.layer]);
  /** landmarks of the bones on the screen; with none there, the exercise brings the skeleton itself */
  const shownLandmarks = useMemo(() => landmarksOn((id) => visibility[id] && !hidden.has(id)), [visibility, hidden]);
  // the questions with options are those of the pack, or of the whole model in the free mode
  const quizPack = free ? null : pack;
  const optionIds = useMemo(() => questionIds(quizPack), [quizPack]);
  const quizIds = useMemo((): Record<QuizKind, string[]> => ({ landmark: shownLandmarks.length ? shownLandmarks : skeletonLandmarks, palpate: palpableLandmarks, draw: drawable.map((item) => item.id), ...optionIds }), [shownLandmarks, drawable, optionIds]);
  const beforeQuiz = useRef<{ viewKey: string; visibility: StructureVisibility; dissection: DissectionState; cut: CutState } | null>(null);
  /** the view of a question, as the pack draws it and from its own camera, whatever was changed in it */
  const showQuestionView = (question: Question | null) => {
    if (!question?.at) return;
    if (question.at.view !== viewIndex) setViewIndexState(question.at.view);
    else applyView(view, viewKey);
    setFrameSignal((value) => value + 1);
  };
  const ask = (kinds: QuizKind[], session: QuizResult[], last: string | null) => {
    const kind = nextKind(kinds, quizIds, readQuiz()) ?? kinds[0];
    const id = nextQuestion(kind, quizIds[kind], readQuiz(), last);
    const question = id ? questionOf(kind, id, quizPack, viewIndex) : null;
    setQuiz({ kind, kinds, id, question, given: [], guess: null, finger: null, result: null, session });
    deselect();
    // the finger starts from the whole trunk, seen from the side on which the landmark is felt
    if (kind === "palpate" && id) setFocus({ structure: TRUNK_SKIN, nonce: Date.now(), ...WHOLE_TRUNK, from: [0, 0, (seenFrom(id)?.[2] ?? 1) < 0 ? -1 : 1] });
    if (kind !== "identify" || !id) return;
    showQuestionView(question);
    // in the free mode the structure stands alone on the bones, from the side on which it is seen
    if (free) {
      setVisibility({ ...skeletonOnly(), [id]: true });
      setDissection(defaultDissection);
      setCut(defaultCut);
      setFocus({ structure: id, nonce: Date.now(), from: seenFrom(id), distance: 1 });
    }
  };
  const startQuiz = (kinds: QuizKind[]) => {
    if (kinds[0] === "draw") {
      nextDrawing();
      return;
    }
    stopComparing(true);
    leaveTools();
    setAdjusting(null);
    setDraft(null);
    const bones = kinds[0] === "landmark" && !shownLandmarks.length;
    if (bones || (free && kinds.includes("identify"))) beforeQuiz.current = { viewKey, visibility, dissection, cut };
    if (bones) {
      setVisibility(skeletonOnly());
      setDissection((current) => ({ ...current, layer: 0 }));
    }
    ask(kinds, [], null);
    uncover();
  };
  const nextQuiz = () => quiz && ask(quiz.kinds, quiz.session, quiz.id);
  const stopQuiz = () => {
    if (quiz?.kind === "palpate" || beforeQuiz.current) setFocus(null);
    if (beforeQuiz.current?.viewKey === viewKey) {
      setVisibility(beforeQuiz.current.visibility);
      setDissection(beforeQuiz.current.dissection);
      setCut(beforeQuiz.current.cut);
    }
    beforeQuiz.current = null;
    setQuiz(null);
  };
  // the questions are left with the pack they belong to
  useEffect(() => {
    beforeQuiz.current = null;
    setQuiz(null);
  }, [quizPack]);
  /** the first answer counts */
  const answerQuiz = useCallback((given: Partial<Pick<QuizState, "guess" | "given">>, resultOf: (current: QuizState) => QuizResult) => {
    setQuiz((current) => {
      if (!current?.id || current.result) return current;
      const result = resultOf(current);
      return { ...current, ...given, result, session: [...current.session, result] };
    });
  }, []);
  /** an option tapped: the answer, or the next place in the order (tapped again, it gives its place back) */
  const chooseOption = (index: number) => {
    if (!quiz?.question || quiz.result || index >= quiz.question.options.length) return;
    if (quiz.question.kind !== "order") {
      answerQuiz({ given: [index] }, ({ question }) => ({ ok: isRight(question!, [index]) }));
      return;
    }
    setQuiz((current) => {
      if (!current?.question || current.result) return current;
      if (current.given.includes(index)) return { ...current, given: current.given.filter((item) => item !== index) };
      const given = [...current.given, index];
      // the last one has only one place left
      const left = current.question.options.map((_, i) => i).filter((i) => !given.includes(i));
      return { ...current, given: left.length === 1 ? [...given, ...left] : given };
    });
  };
  const checkOrder = () => {
    if (quiz?.question?.kind === "order" && quiz.given.length === quiz.question.options.length) answerQuiz({}, ({ question, given }) => ({ ok: isRight(question!, given) }));
  };
  // (kept once per answer, not inside the state update, which React may run twice)
  const answered = quiz?.result ? quiz : null;
  useEffect(() => {
    if (answered?.id && answered.result) recordAnswer(answered.kind, answered.id, answered.result);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [answered?.result]);
  /** "palpe e confirme": how far along the skin the finger was from the landmark. The camera goes there when it was elsewhere */
  const handleExam = useCallback(
    (way: WayOnSkin | null) => {
      if (!way) return;
      const errorMm = way.skinMm ?? way.lineMm;
      answerQuiz({}, () => ({ ok: errorMm <= FOUND_MM.palpate, errorMm }));
    },
    [answerQuiz],
  );

  // ---- taps on the model ------------------------------------------------------------------------------
  const measureTo = (end: RulerEnd) => setRulerEnds((ends) => (ends.length >= 2 ? [end] : [...ends, end]));
  const handlePick = (structure: string | null, info?: PickInfo) => {
    if (quiz) {
      const target = quiz.id && !quiz.question && !quiz.result ? landmarkById.get(quiz.id) : undefined;
      if (!target || !info) return;
      if (quiz.kind === "palpate") {
        const { anchor } = info;
        if (anchor) setQuiz((current) => current && { ...current, finger: anchor });
        return;
      }
      // measured where the bones were drawn: in an arm position the point goes back to the rest one
      const at = info.restPoint ?? info.point;
      const point = review.landmarks[target.id]?.point ?? target.point;
      const errorMm = Math.hypot(at[0] - point[0], at[1] - point[1], at[2] - point[2]) / mm;
      answerQuiz({ guess: info.point }, () => ({ ok: errorMm <= FOUND_MM.landmark, errorMm }));
      return;
    }
    // (the pen takes the skin itself)
    if (drawing) return;
    if (draft?.awaitingPoint) {
      if (info) setDraft({ ...draft, point: info.point, structure: structure ?? draft.structure, awaitingPoint: false });
      return;
    }
    if (finding?.awaitingPoint) {
      if (info) setFinding({ ...finding, point: info.point, structure: structure ?? finding.structure, awaitingPoint: false });
      return;
    }
    if (study.palpate) {
      if (info?.anchor) setFinger(info.anchor);
      return;
    }
    if (study.ruler) {
      if (info) measureTo({ point: info.point, anchor: info.anchor });
      return;
    }
    if (adjusting) {
      if (info) reviewLandmark(adjusting, { status: "ajustado", point: info.restPoint ?? info.point });
      setAdjusting(null);
      return;
    }
    setSelectedLandmark(null);
    if (!structure) {
      setSelected(null);
      setSelectedPart(null);
      return;
    }
    setLastPick(info?.point ?? null);
    const meshPart = info ? partByMesh.get(info.meshName) : undefined;
    setSelectedPart(meshPart?.id ?? null);
    setSelected(structure);
    setActivePin(null);
    if (attachmentFocus && attachmentsFor(structure).length) setAttachmentFocus(structure);
    if (!meshPart && info && regionByStructure.has(structure)) {
      loadLayerBuffers()
        .then((buffers) => {
          const lookup = regionLookup(structure, buffers);
          const label = lookup?.labelAt(...(info.restPoint ?? info.point));
          const part = lookup?.parts.find((item) => item.labelIndex === label);
          if (part) setSelectedPart(part.id);
        })
        .catch(() => undefined);
    }
  };
  const pickLandmark = (id: string, info?: PickInfo) => {
    if (quiz) return;
    if (adjusting) {
      if (info) reviewLandmark(adjusting, { status: "ajustado", point: info.restPoint ?? info.point });
      setAdjusting(null);
      return;
    }
    const landmark = landmarkById.get(id);
    if (study.ruler && landmark) {
      measureTo({ point: review.landmarks[id]?.point ?? landmark.point, landmark: id });
      return;
    }
    setSelectedLandmark(id);
    setSelected(null);
    setSelectedPart(null);
    setActivePin(null);
  };
  const focusLandmark = (id: string) => {
    const landmark = landmarkById.get(id);
    if (landmark) setFocus({ structure: landmark.structure, nonce: Date.now(), point: review.landmarks[id]?.point ?? landmark.point, from: seenFrom(id) });
  };
  /** the card of a landmark, chosen by name: its bone is shown and framed */
  const openLandmark = (id: string) => {
    const landmark = landmarkById.get(id);
    if (!landmark) return;
    leaveTools();
    setVisibility((current) => ({ ...current, [landmark.structure]: true }));
    setSelected(null);
    setSelectedPart(null);
    setActivePin(null);
    setSelectedLandmark(id);
    focusLandmark(id);
    if (compact) setTool(null);
  };
  const pickAttachment = (item: LayerAttachment) => {
    setSelectedLandmark(null);
    setSelected(item.muscle);
    setSelectedPart(item.part);
  };
  const showAttachments = (structure: string | null) => {
    setAttachmentFocus(structure);
    if (!structure) return;
    const bones = new Set(attachmentsFor(structure).map((item) => item.boneStructure));
    setVisibility((current) => ({ ...current, ...Object.fromEntries([...bones].map((id) => [id, true])), [structure]: true }));
    setFocus({ structure, nonce: Date.now() });
  };
  const showSkeleton = () => {
    setVisibility(skeletonOnly());
    setStudy((current) => ({ ...current, landmarks: true }));
    setDissection((current) => ({ ...current, layer: 0 }));
  };
  const handlePoseSettled = useCallback((settled: string | null) => {
    setPoseSettled(settled);
    // a position that could not be loaded (offline before its first download) leaves the arm at rest
    if (!settled) setArmPose(null);
  }, []);
  /** arm position: the skin, when shown, goes with the arm (of which the views from the side leave it out at rest) */
  const choosePose = (id: string | null) => {
    setArmPose(id);
    setVisibility((current) => ({ ...current, [ARM_SKIN]: current[TRUNK_SKIN] && showsArms(view, id) }));
  };
  const handleBreastSettled = useCallback((settled: string | null) => {
    setBreastSettled(settled);
    // a state that could not be computed (chart not downloaded yet, offline) leaves the breast as scanned
    if (!settled) setBreast(null);
  }, []);
  /** breast shape: skin and breast structures are deformed together, so nothing has to be hidden */
  const chooseBreast = (id: string | null) => {
    if (breastLock) return;
    setBreast(id);
  };
  const openDetails = useCallback((structure: string) => {
    setSelectedLandmark(null);
    setSelected(structure);
    setActivePin(null);
  }, []);
  const handleSection = useCallback((report: SectionReport) => setSection(report), []);
  const toggleStructure = (id: string) => {
    // in the steps of a surgery the skin is the skin of the trunk and that of the steps together
    const ids = view.surgery && id === TRUNK_SKIN ? [TRUNK_SKIN, ...stepSkinIdsOf(view.surgery.technique)] : [id];
    const next = !visibility[id];
    const changes = Object.fromEntries(ids.map((item) => [item, next]));
    // the arms come and go with the trunk (and can be shown or hidden on their own)
    if (id === TRUNK_SKIN) changes[ARM_SKIN] = next && showsArms(view, armPose);
    if (view.surgery) rememberStep(changes);
    setVisibility((current) => ({ ...current, ...changes }));
  };
  const chooseSkinMode = (skin: SkinMode) => rememberStep({}, skin);
  const isolate = (structure: string) => setVisibility(Object.fromEntries(modelStructures.map((item) => [item.id, item.id === structure])));
  const hideStructure = (structure: string) => {
    setVisibility((current) => ({ ...current, [structure]: false }));
    setSelected((current) => (current === structure ? null : current));
  };
  const toggleTranslucent = (structure: string) => setUserTranslucent((current) => (current.includes(structure) ? current.filter((id) => id !== structure) : [...current, structure]));
  const focusStructure = (structure: string) => setFocus({ structure, nonce: Date.now() });
  const showViewStructures = () => setVisibility(visibilityFor(view));
  const toggleNeuro = () => {
    // in the steps of a surgery, the vessels and nerves are those that follow the operation
    if (view.surgery) {
      const ids = stepVesselIdsOf(view.surgery.technique).filter((id) => modelStructures.some((item) => item.id === id));
      const next = !ids.every((id) => visibility[id]);
      const changes = Object.fromEntries(ids.map((id) => [id, next]));
      rememberStep(changes);
      setVisibility((current) => ({ ...current, ...changes }));
      setNeuro(next);
      return;
    }
    setNeuro((on) => {
      const next = !on;
      const shown = new Set(view.structures);
      setVisibility((current) => ({
        ...current,
        ...Object.fromEntries(modelStructures.filter((structure) => neuroGroups.has(structure.group)).map((structure) => [structure.id, next || shown.has(structure.id)])),
      }));
      return next;
    });
  };
  const startCut = () => {
    if (!cut.axis) setCut((current) => ({ ...current, axis: "transverse", absolute: null, position: 0.62 }));
  };
  const pickLegend = (entry: AnnotationEntry) => {
    if (labelsHidden) setLabelsHidden(false);
    setActivePin((current) => (current === entry.key ? null : entry.key));
  };
  const deselect = () => {
    setSelected(null);
    setSelectedPart(null);
    setSelectedLandmark(null);
  };

  // ---- layers (tool Camadas) -----------------------------------------------------------------------------
  // the structures of the surgical plans are listed only for the case of the view (none outside the plans)
  const viewCases = useMemo(() => new Set(view.structures.map(planCaseOf).filter((index) => index !== undefined)), [view.structures]);
  const allowed = useCallback(
    (id: string) => {
      if (view.surgery) return listedInSteps(id, view.surgery.technique);
      const plan = planCaseOf(id);
      return plan === undefined || viewCases.has(plan);
    },
    [view.surgery, viewCases],
  );
  const setGroupShown = (groupName: string, on: boolean) => {
    const entry = layerGroups.find((item) => item.group === groupName);
    if (!entry) return;
    const ids = entry.ids.filter(allowed);
    const changes = Object.fromEntries(ids.map((id) => [id, on && (id !== ARM_SKIN || showsArms(view, armPose))]));
    if (view.surgery) rememberStep(changes);
    setVisibility((current) => ({ ...current, ...changes }));
  };
  /** presets of the tool Camadas (the schematic layer stays as it is: it is shown by its own views) */
  const applyPreset = (preset: LayerPreset) => {
    const groups = new Set(presetGroups[preset]);
    const changes: Record<string, boolean> = {};
    for (const entry of layerGroups) {
      for (const id of entry.ids.filter(allowed)) {
        if (!schematicIds.has(id)) changes[id] = groups.has(entry.group) && (id !== ARM_SKIN || showsArms(view, armPose));
      }
    }
    if (view.surgery) rememberStep(changes);
    setVisibility((current) => ({ ...current, ...changes }));
    setDissection((current) => ({ ...current, layer: 0 }));
  };
  const visibleCount = modelStructures.filter((item) => item.listed && !item.plan && visibility[item.id] && !hidden.has(item.id)).length;
  const listedCount = modelStructures.filter((item) => item.listed && !item.plan).length;

  // ---- notes -------------------------------------------------------------------------------------------
  const startNote = (options?: { onStructure?: boolean; note?: Note }) => {
    if (options?.note) {
      setDraft({ id: options.note.id, text: options.note.text, point: options.note.point, structure: options.note.structure, awaitingPoint: false });
    } else if (options?.onStructure && selected) {
      setDraft({ id: null, text: "", point: lastPick, structure: selected, awaitingPoint: !lastPick });
    } else {
      setDraft({ id: null, text: "", point: null, structure: null, awaitingPoint: true });
    }
    setTool("note");
  };
  const saveNote = () => {
    if (!draft || !draft.text.trim()) return;
    if (draft.id) updateNote(draft.id, { text: draft.text.trim(), point: draft.point });
    else addNote({ packId: noteScope.packId, viewId: noteScope.viewId, text: draft.text.trim(), point: draft.point, structure: draft.structure });
    setDraft(null);
    setTool(null);
  };
  const cancelNote = () => {
    setDraft(null);
    if (tool === "note") setTool(null);
  };
  const notePins: NotePin[] = useMemo(() => {
    const pins = viewNotes.filter((note) => note.point && note.id !== draft?.id).map((note) => ({ key: `note:${note.id}`, point: note.point!, text: note.text }));
    if (draft?.point) pins.push({ key: "note:draft", point: draft.point, text: draft.text.trim() || "Nova anotação" });
    // the findings of the review, while it is open
    if (tool === "review") {
      for (const item of viewFindings) if (item.point && item.id !== finding?.id) pins.push({ key: `finding:${item.id}`, point: item.point, text: item.text });
      if (finding?.point) pins.push({ key: "note:draft", point: finding.point, text: finding.text.trim() || "Novo achado" });
    }
    return pins;
  }, [viewNotes, draft, tool, viewFindings, finding]);

  // ---- specialist review ---------------------------------------------------------------------------------
  const startFinding = (item?: Finding) =>
    setFinding(
      item
        ? { id: item.id, about: item.about, text: item.text, point: item.point, structure: item.structure, awaitingPoint: false }
        : { id: null, about: "forma", text: "", point: selected ? lastPick : null, structure: selected, awaitingPoint: false },
    );
  const saveFinding = () => {
    if (!finding?.text.trim()) return;
    const { id, about, point, structure } = finding;
    const text = finding.text.trim();
    if (id) updateFinding(id, { about, text, point, structure });
    else addFinding({ packId: noteScope.packId, viewId: noteScope.viewId, about, text, point, structure, breast, pose: armPose });
    setFinding(null);
  };
  const removeFinding = (id: string) => {
    deleteFinding(id);
    setFinding(null);
  };

  // ---- tools -------------------------------------------------------------------------------------------
  const openTool = (id: ToolId | null) => {
    const next = tool === id ? null : id;
    // a note waits for its own tap; a cut shows the inside, which the finger only guesses
    if (next === "note" || next === "review" || (next === "cut" && (study.palpate || drawing))) leaveTools();
    if (tool === "note" && next !== "note") setDraft(null);
    if (tool === "review") setFinding(null);
    if (next === "note" && tool !== "note") {
      startNote();
      return;
    }
    if (next === "cut") startCut();
    setTool(next);
  };
  const toggleLabels = () => setLabelsHidden((value) => !value);
  /** opens the pin of a note (after the view it belongs to has been applied, when it changes) */
  const showNote = (key: string) => {
    pendingPin.current = key;
    setActivePin(key);
  };
  const resetCamera = () => setFrameSignal((value) => value + 1);
  // the skin is felt closed: neither cut nor dissected, whatever the user had open, which comes back afterwards
  const palpating = study.palpate || quiz?.kind === "palpate";
  // the tape lies on the skin that is on the screen, of the trunk or of the step
  const skinShown = !hidden.has(TRUNK_SKIN) && [TRUNK_SKIN, ...(view.surgery ? stepSkinIdsOf(view.surgery.technique) : [])].some((id) => visibility[id]);
  const rulerAlongSkin = study.rulerOnSkin && skinShown;
  const closedSkin = palpating || drawing !== null;
  const shownStudy: StudyState = quiz ? { ...study, landmarks: false } : drawing ? { ...study, landmarks: false, attachments: "selected", fibres: "off", proximity: null, markings: false, zones: [] } : study.palpate ? { ...study, landmarks: false, attachments: "selected", fibres: "off", proximity: null } : { ...study, rulerOnSkin: rulerAlongSkin };

  /** what a question with options shows on the model: what it asks for, or what its answer was about */
  const asked = useMemo((): AskedStructure | null => {
    if (!quiz?.question) return null;
    const { question, result } = quiz;
    if (question.kind === "identify") {
      // (nothing while another view of the pack is looked at)
      if (question.at && question.at.view !== viewIndex) return null;
      return { about: question.about, pin: question.at?.pin ?? null, name: result ? question.options[question.right[0]] : null };
    }
    const about = result ? question.about.filter((id) => visibility[id] && !hidden.has(id)) : [];
    return about.length ? { about, pin: null, name: null } : null;
  }, [quiz?.question, quiz?.result, viewIndex, visibility, hidden]); // eslint-disable-line react-hooks/exhaustive-deps
  const quizTarget = useMemo((): QuizTarget | null => {
    if (!quiz?.id || (quiz.kind !== "landmark" && quiz.kind !== "palpate")) return null;
    return { kind: quiz.kind, id: quiz.id, name: landmarkById.get(quiz.id)?.name ?? quiz.id, guess: quiz.guess, finger: quiz.finger };
  }, [quiz?.kind, quiz?.id, quiz?.guess, quiz?.finger]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- augmented reality ----------------------------------------------------------------------------------
  const grab = useRef<(() => ArCopy | null) | null>(null);
  const ar = useAr({
    before: () => {
      stopComparing(true);
      leaveTools();
      setDraft(null);
      deselect();
      setTool(null);
    },
    grab,
    scene: JSON.stringify([viewKey, breastSettled, poseSettled, cut, dissection, shownStudy.proximity, selected, userTranslucent, stepPrefs?.skin, player.now().level, Object.keys(visibility).filter((id) => visibility[id])]),
  });

  const renderViewer = (layout: "mobile" | "desktop", insets?: PinRoom["insets"], options?: { notes?: boolean; labels?: boolean }) =>
    lowPower === null ? null : (
      <AnatomyViewer
        view={view}
        viewKey={viewKey}
        caption={free ? "Modelo completo" : `${pack.title} · ${view.title}`}
        visibility={visibility}
        viewMode={viewMode}
        frameSignal={frameSignal}
        file={modelFile}
        lowPower={lowPower}
        cut={closedSkin ? defaultCut : cut}
        dissection={closedSkin ? defaultDissection : dissection}
        selected={selected}
        focus={focus}
        onSelect={handlePick}
        onOpenDetails={openDetails}
        onSection={handleSection}
        layout={layout}
        labelMode={options?.labels === false || closedSkin || quiz ? "hidden" : labelMode}
        activePin={activePin}
        onPin={setActivePin}
        insets={insets}
        study={shownStudy}
        selectedPart={selectedPart}
        selectedLandmark={selectedLandmark}
        attachmentFocus={attachmentFocus}
        review={review.landmarks}
        finger={finger}
        onPalpation={setPalpation}
        rulerEnds={rulerEnds}
        onRuler={setRulerWay}
        quiz={quizTarget}
        asked={asked}
        onExam={handleExam}
        drawing={drawingRequest}
        onStrokes={addStrokes}
        onDrawing={setDrawn}
        onPickLandmark={pickLandmark}
        onPickAttachment={pickAttachment}
        pose={armPose}
        onPoseSettled={handlePoseSettled}
        breast={breast}
        onBreastSettled={handleBreastSettled}
        player={player}
        beside={comparing && { id: comparing.id, title: comparing.still.title, detail: comparing.still.detail, model: comparing.model, take: comparing.take }}
        onStill={takeStill}
        onSwapSides={swapSides}
        onEndComparison={() => stopComparing()}
        detail={captionNow().detail}
        ar={ar.run}
        grab={grab}
        skinMode={view.surgery && quiz?.kind !== "identify" ? stepPrefs?.skin ?? "auto" : "auto"}
        onSkinMode={view.surgery ? chooseSkinMode : undefined}
        userTranslucent={userTranslucent}
        notePins={options?.notes === false || quiz || drawing ? [] : notePins}
        onOpenNote={(key) => {
          const note = viewNotes.find((item) => `note:${item.id}` === key);
          if (note) startNote({ note });
          const found = viewFindings.find((item) => `finding:${item.id}` === key);
          if (found) startFinding(found);
        }}
      />
    );

  return {
    // where
    mode,
    free,
    setMode,
    openGuided,
    openFree,
    group,
    pack,
    view,
    viewIndex,
    viewKey,
    setViewIndex,
    nextView,
    prevView,
    entries,
    space,
    // state
    lowPower,
    visibility,
    viewMode,
    setViewMode,
    cut,
    setCut,
    section,
    dissection,
    setDissection,
    selected,
    selectedPart,
    setSelectedPart,
    selectedLandmark,
    setSelectedLandmark,
    attachmentFocus,
    study,
    chooseStudy,
    leaveTools,
    labelMode,
    labelsHidden,
    activePin,
    setActivePin,
    neuro,
    armPose,
    poseSettled,
    breast,
    breastSettled,
    breastLock,
    palpation,
    rulerEnds,
    rulerWay,
    rulerAlongSkin,
    /** the layout of the phone and the tablet */
    compact,
    drawing,
    drawn,
    drawable,
    reference,
    quiz,
    quizIds,
    asked,
    adjusting,
    setAdjusting,
    review,
    stepStructures,
    steps,
    comparing,
    comparisons,
    liveCaption: captionNow(),
    /** the model on a table, through the camera of the phone */
    ar,
    tool,
    userTranslucent,
    draft,
    setDraft,
    viewNotes,
    finding,
    setFinding,
    /** where notes and findings of the view on screen are kept */
    noteScope,
    viewFindings,
    visibleCount,
    listedCount,
    // actions
    openTool,
    setTool,
    toggleLabels,
    showNote,
    resetCamera,
    toggleStructure,
    toggleNeuro,
    isolate,
    hideStructure,
    toggleTranslucent,
    focusStructure,
    showViewStructures,
    showAttachments,
    openLandmark,
    showSkeleton,
    choosePose,
    chooseBreast,
    clearFinger: () => setFinger(null),
    clearRuler: () => setRulerEnds([]),
    startDrawing,
    undoStroke,
    clearDrawing,
    compareDrawn,
    nextDrawing,
    startQuiz,
    nextQuiz,
    stopQuiz,
    chooseOption,
    checkOrder,
    showQuestionView,
    compareWith,
    swapSides,
    stopComparing,
    openDetails,
    pickLegend,
    deselect,
    allowed,
    setGroupShown,
    applyPreset,
    startNote,
    saveNote,
    cancelNote,
    startFinding,
    saveFinding,
    removeFinding,
    focusLandmark,
    renderViewer,
  };
}

export type ViewerController = ReturnType<typeof useViewerController>;
