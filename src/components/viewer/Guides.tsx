"use client";

import { useEffect, useMemo } from "react";
import { Html, Line } from "@react-three/drei";
import * as THREE from "three";
import type { AnchoredPoint, PackLabel, PackView } from "@/data/packs";
import type { SpaceWall, SurgicalSpace } from "@/data/surgicalSpaces";
import { inkOn, type AnnotationEntry, type LabelMode } from "@/lib/annotations";
import type { Landmark } from "@/lib/modelConfig";
import type { CutFace } from "@/lib/sectionPlaces";
import { usePinState, type PinStore } from "@/lib/pinStore";
import { isLine, mm, resolvePoint, structureById, v3, type Snapper } from "./shared";

// Overlays anchored to real anatomy: annotation pins/labels and zone polygons whose vertices are
// snapped to the nearest vertex of the referenced structures. No anatomical structure is drawn here.

export type AnnotationProps = {
  entries: Map<string, AnnotationEntry>;
  mode: LabelMode;
};

/** Desktop-style name tag (used in "names" mode and for the selection on desktop). */
export function GuideLabel({ position, children, stack = 0 }: { position: Landmark; children: React.ReactNode; stack?: number }) {
  return (
    <Html position={position} className="pointer-events-none" zIndexRange={[20, 0]}>
      <div style={{ transform: `translate(${stack % 2 ? 12 : -12 - 8 * stack}px, ${-100 - stack * 70}%)` }} className="whitespace-nowrap rounded-full border border-[#E3D8CB] bg-white px-2.5 py-1 text-[11px] font-semibold leading-tight text-[#221C20] shadow-[0_4px_14px_-6px_rgba(34,28,32,.25)]">
        {children}
      </div>
    </Html>
  );
}

/** Name tag for one annotation ("names" mode). Pins are drawn by the DOM PinOverlay, decluttered in screen space. */
function Annotation({ position, entry, stack, annotations }: { position: Landmark; entry: AnnotationEntry; stack: number; annotations: AnnotationProps }) {
  if (annotations.mode !== "names") return null;
  return (
    <GuideLabel position={position} stack={stack}>
      <span className="mr-1 inline-grid h-4 w-4 place-items-center rounded-full text-[9px] font-bold" style={{ backgroundColor: entry.color, color: inkOn(entry.color) }}>
        {entry.number}
      </span>
      {entry.text}
    </GuideLabel>
  );
}

/** The guides are drawn over the model: pale where their point is behind another structure, absent on the other side of the body. */
const PALE = 0.35;

function GuideLine({ points, color = "#a855f7", dashed = false, width = 3, pale = false }: { points: Landmark[]; color?: string; dashed?: boolean; width?: number; pale?: boolean }) {
  return <Line points={points} color={color} lineWidth={width} dashed={dashed} dashSize={0.04} gapSize={0.025} depthTest={false} transparent opacity={pale ? PALE : 0.95} renderOrder={10} />;
}

export function Marker({ position, color = "#221C20", pale = false }: { position: Landmark; color?: string; pale?: boolean }) {
  return (
    <mesh position={position} renderOrder={11}>
      <sphereGeometry args={[4 * mm, 16, 12]} />
      <meshBasicMaterial color={color} depthTest={false} transparent={pale} opacity={pale ? PALE : 1} />
    </mesh>
  );
}

/** What covers a point the pins do not have (title of a zone): measured with them. */
export function useProbe(store: PinStore | null, key: string, point: Landmark) {
  const [x, y, z] = point;
  useEffect(() => store?.addProbe(key, [x, y, z]), [store, key, x, y, z]);
  return usePinState(store, key);
}

function WallMark({ index, centre, nearest, entry, annotations, store }: { index: number; centre: Landmark; nearest: Landmark; entry: AnnotationEntry; annotations: AnnotationProps; store: PinStore }) {
  const label = usePinState(store, `wall:${index}`);
  const mark = useProbe(store, `wall:${index}:mark`, nearest);
  if (label === "far") return null;
  // where something covers the point, the label goes to another place where the wall is seen, and the mark would be left
  // alone over what covers it
  const drawn = mark === "front" || (mark === "covered" && label === "covered");
  return (
    <group>
      {drawn && <GuideLine points={[centre, nearest]} color={entry.color} width={2} dashed pale={mark === "covered"} />}
      {drawn && <Marker position={nearest} color={entry.color} pale={mark === "covered"} />}
      <Annotation position={nearest} entry={entry} stack={index} annotations={annotations} />
    </group>
  );
}

/** The middle of a space: the lines to its walls start there. */
function CentreMark({ centre, store }: { centre: Landmark; store: PinStore }) {
  return <Marker position={centre} color="#221C20" pale={useProbe(store, "space:centre", centre) !== "front"} />;
}

/** the middle of a space that lies on one of its walls is not marked beside the mark of the wall */
const APART_MM = 15;

/** Marks each wall of the active surgical space at the wall structure's point nearest the space centre. */
export function SpaceOverlay({ space, snap, sight, annotations, store }: { space: SurgicalSpace; snap: Snapper | null; sight: Sight; annotations: AnnotationProps; store: PinStore }) {
  const centre = resolvePoint(space.centre);
  if (!centre) return null;
  const walls = space.walls.map((wall) => wallPoint(wall, centre, snap, sight));
  return (
    <group>
      {walls.every((point) => !point || v3(point).distanceTo(v3(centre)) > APART_MM * mm) && <CentreMark centre={centre} store={store} />}
      {space.walls.map((wall, index) => {
        const entry = annotations.entries.get(`wall:${index}`);
        const nearest = walls[index];
        if (!nearest || !entry) return null;
        return <WallMark key={wall.label} index={index} centre={centre} nearest={nearest} entry={entry} annotations={annotations} store={store} />;
      })}
    </group>
  );
}

export function SelectionMarker({ structure, snap, showName }: { structure: string; snap: Snapper | null; showName: boolean }) {
  const info = structureById.get(structure);
  if (!info) return null;
  const point = (snap ? snap(structure, info.labelAnchor) : undefined) ?? info.labelAnchor;
  return (
    <group>
      <Marker position={point} color="#fde68a" />
      {showName && <GuideLabel position={point}>{info.label}</GuideLabel>}
    </group>
  );
}

/** What is there to point at: the structures that are drawn, and what a cut or the window in the skin has left of them. */
export type Sight = {
  visible: (structure: string) => boolean;
  /** whether a plane took this place of a structure away */
  away: (structure: string, point: Landmark) => boolean;
  /** the faces the plane of the cut opens; null without a cut */
  face: CutFace | null;
};

/** a point of the skin is a place: its label does not leave it */
const SKIN_ROAM_MM = 10;
/** how far from its point a label may go and still tell the truth */
const roamOf = ({ structure, roamMm }: PackLabel) => roamMm ?? (!structure.endsWith("skin") ? Infinity : SKIN_ROAM_MM);

/** The point of a label. The name of a face of the cut is on that face; a point the cut took away goes to what it left of the same mesh. */
function labelPoint(label: PackLabel, snap: Snapper | null, sight: Sight): Landmark | undefined {
  const { structure } = label;
  const near = nearOf(label);
  if (!near || !sight.visible(structure)) return undefined;
  if (label.onCut) return facePlaces(label, snap, sight, 1)[0];
  const own = resolveAnchored(label, snap);
  if (!own || !sight.away(structure, own)) return own;
  const [left] = sight.face?.(structure, own, 1, { mesh: snap?.owner(structure, near) }) ?? [];
  return left && v3(left).distanceTo(v3(own)) <= roamOf(label) * mm ? left : undefined;
}

function facePlaces(label: PackLabel, snap: Snapper | null, sight: Sight, count: number): Landmark[] {
  const near = nearOf(label);
  if (!near || !sight.face) return [];
  const mesh = label.part && snap?.owner(label.structure, near);
  return sight.face(label.structure, snap?.follow(near) ?? near, count, { mesh, withinMm: label.roamMm });
}

/** Where the name of an edge of a zone may stand: in its middle or, when something covers that, further along it. */
const ALONG_EDGE = [0.5, ...Array.from({ length: 9 }, (_, i) => [0.46 - 0.04 * i, 0.54 + 0.04 * i]).flat()];

/** Places of the names of the edges of the zones of a view, by key; the first is the middle of the edge. */
function edgePlaces(view: PackView, snap: Snapper | null): Map<string, Landmark[]> {
  const places = new Map<string, Landmark[]>();
  view.zones?.forEach((zone, zoneIndex) => {
    const corners = zone.corners.map((corner) => resolveAnchored(corner, snap)).filter((c): c is Landmark => Boolean(c));
    zone.edgeLabels?.forEach((text, index) => {
      const [a, b] = [corners[index], corners[(index + 1) % corners.length]];
      if (text && a && b) places.set(`zone:${zoneIndex}:${index}`, ALONG_EDGE.map((t) => v3(a).lerp(v3(b), t).toArray()));
    });
  });
  return places;
}

/** Model-space anchor of every annotation key (labels, zone edges, space walls). */
export function annotationAnchors(view: PackView, space: SurgicalSpace | null, snap: Snapper | null, sight: Sight): Map<string, Landmark> {
  const anchors = new Map<string, Landmark>();
  view.labels?.forEach((label, index) => {
    const position = labelPoint(label, snap, sight);
    if (position) anchors.set(`label:${index}`, position);
  });
  edgePlaces(view, snap).forEach(([middle], key) => anchors.set(key, middle));
  const centre = space ? resolvePoint(space.centre) : undefined;
  if (space && centre) {
    space.walls.forEach((wall, index) => {
      const nearest = wallPoint(wall, centre, snap, sight);
      if (nearest) anchors.set(`wall:${index}`, nearest);
    });
  }
  return anchors;
}

/** how many points tell the way of a line */
const COURSE = 48;

/** The lines the labels of a view name (scars, cuts, stitches, marks of the pen), point by point: the pill of a label keeps off its own. */
export function labelCourses(view: PackView, snap: Snapper, sight: Sight): Map<string, Landmark[]> {
  const courses = new Map<string, Landmark[]>();
  view.labels?.forEach((label, index) => {
    const near = nearOf(label);
    if (near && isLine(label.structure) && labelPoint(label, snap, sight)) courses.set(`label:${index}`, snap.around(label.structure, near, COURSE));
  });
  return courses;
}

/** For each label, where else on its mesh (or along its edge of a zone) it could point at (viewer/PinSeeker.tsx); the first is its own point. */
export function labelPlaces(view: PackView, space: SurgicalSpace | null, snap: Snapper, sight: Sight): Map<string, (count: number) => Landmark[]> {
  const places = new Map<string, (count: number) => Landmark[]>();
  const left = (structure: string, point: Landmark) => !sight.away(structure, point);
  view.labels?.forEach((label, index) => {
    const own = labelPoint(label, snap, sight);
    const near = nearOf(label);
    if (!own || !near || label.behind || label.offsetMm) return;
    const { structure } = label;
    places.set(`label:${index}`, (count) => (label.onCut ? facePlaces(label, snap, sight, count) : [own, ...snap.around(structure, near, count, roamOf(label)).slice(1).filter((point) => left(structure, point))]));
  });
  edgePlaces(view, snap).forEach((along, key) => places.set(key, (count) => along.slice(0, count)));
  const centre = space ? resolvePoint(space.centre) : undefined;
  if (space && centre) {
    space.walls.forEach((wall, index) => {
      places.set(`wall:${index}`, (count) => {
        const own = wallPoint(wall, centre, snap, sight);
        return own ? snap.over(wall.structures.filter(sight.visible), own, count, left, wall.parts) : [];
      });
    });
  }
  return places;
}

/** The point a question of the self-assessment is about: a label of the view ("label:2") or one of its points to ask ("ask:0"). */
export function askedPoint(view: PackView, pin: string, snap: Snapper | null, sight: Sight): Landmark | undefined {
  const [list, index] = pin.split(":");
  const point: PackLabel | AnchoredPoint | undefined = (list === "ask" ? view.ask : view.labels)?.[Number(index)];
  return point && labelPoint({ text: "", ...point }, snap, sight);
}

function wallPoint({ structures, parts }: SpaceWall, centre: Landmark, snap: Snapper | null, sight: Sight) {
  const points = structures
    .filter(sight.visible)
    .map((id) => {
      const own = snap ? snap(id, centre, parts) : structureById.get(id)?.labelAnchor;
      return own && sight.away(id, own) ? sight.face?.(id, centre, 1)[0] : own;
    })
    .filter((p): p is Landmark => Boolean(p));
  return points.sort((a, b) => v3(a).distanceTo(v3(centre)) - v3(b).distanceTo(v3(centre)))[0];
}

function nearOf(point: AnchoredPoint): Landmark | undefined {
  const base = resolvePoint(point.near);
  const shift = point.nearOffsetMm ?? [0, 0, 0];
  return base && [base[0] + shift[0] * mm, base[1] + shift[1] * mm, base[2] + shift[2] * mm];
}

function resolveAnchored(point: AnchoredPoint, snap: Snapper | null): Landmark | undefined {
  const near = nearOf(point);
  if (!near) return undefined;
  const base = (snap ? snap(point.structure, near) : undefined) ?? structureById.get(point.structure)?.labelAnchor;
  if (!base) return undefined;
  const offset = point.offsetMm ?? [0, 0, 0];
  return [base[0] + offset[0] * mm, base[1] + offset[1] * mm, base[2] + offset[2] * mm];
}

/** A zone of the view and the pins of its limits; its name is at the top of the viewer (AnatomyViewer.tsx). */
function ZonePolygon({ corners, color, zoneIndex, edgeCount, annotations, store }: { corners: Landmark[]; color: string; zoneIndex: number; edgeCount: number; annotations: AnnotationProps; store: PinStore }) {
  const geometry = useMemo(() => {
    const g = new THREE.BufferGeometry();
    const flat: number[] = [];
    for (let i = 1; i < corners.length - 1; i++) flat.push(...corners[0], ...corners[i], ...corners[i + 1]);
    g.setAttribute("position", new THREE.Float32BufferAttribute(flat, 3));
    return g;
  }, [corners]);
  const centre = corners.reduce((acc, c) => [acc[0] + c[0] / corners.length, acc[1] + c[1] / corners.length, acc[2] + c[2] / corners.length], [0, 0, 0] as Landmark);
  // the zone is seen when one of its corners or its middle is
  const states = [useProbe(store, `zone:${zoneIndex}:centre`, centre), useProbe(store, `zone:${zoneIndex}:first`, corners[0]), useProbe(store, `zone:${zoneIndex}:last`, corners[corners.length - 1])];
  if (states.every((state) => state === "far")) return null;
  const pale = states.every((state) => state !== "front");
  return (
    <group>
      <mesh geometry={geometry} renderOrder={12}>
        <meshBasicMaterial color={color} transparent opacity={pale ? 0.08 : 0.22} side={THREE.DoubleSide} depthTest={false} depthWrite={false} />
      </mesh>
      <GuideLine points={[...corners, corners[0]]} color={color} width={4} pale={pale} />
      {corners.map((corner, index) => <Marker key={index} position={corner} color={color} pale={pale} />)}
      {Array.from({ length: edgeCount }, (_, index) => {
        const entry = annotations.entries.get(`zone:${zoneIndex}:${index}`);
        const a = corners[index];
        const b = corners[(index + 1) % corners.length];
        if (!a || !b || !entry) return null;
        return <Annotation key={entry.key} position={[(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2]} entry={entry} stack={0} annotations={annotations} />;
      })}
    </group>
  );
}

/** Labels and zones of the active pack view (the pins draw the dots of the labels themselves). */
export function PackOverlay({ view, snap, annotations, store }: { view: PackView; snap: Snapper | null; annotations: AnnotationProps; store: PinStore }) {
  const zones = useMemo(
    () => (view.zones ?? []).map((zone) => ({ zone, corners: zone.corners.map((corner) => resolveAnchored(corner, snap)).filter((c): c is Landmark => Boolean(c)) })),
    [view.zones, snap],
  );
  return (
    <group>
      {zones.map(({ zone, corners }, zoneIndex) =>
        corners.length >= 3 ? <ZonePolygon key={zone.label} corners={corners} color={zone.color} zoneIndex={zoneIndex} edgeCount={zone.edgeLabels?.length ?? 0} annotations={annotations} store={store} /> : null,
      )}
      {annotations.mode === "names" &&
        view.labels?.map((label, index) => {
          const position = resolveAnchored(label, snap);
          const entry = annotations.entries.get(`label:${index}`);
          return position && entry ? <Annotation key={entry.key} position={position} entry={entry} stack={index % 3} annotations={annotations} /> : null;
        })}
    </group>
  );
}
