"use client";

import { useEffect, useMemo } from "react";
import { useThree } from "@react-three/fiber";
import * as THREE from "three";
import { meshColor, type Tissue } from "@/lib/modelConfig";
import { filledTissues, fromSection, shapesFor, type SectionLoop, type SectionResult } from "@/lib/sectioning";
import { applyAponeurosisToCut, restAttributes, withAponeurosis } from "@/lib/skinShader";
import { mm } from "./shared";

/** how far they lie over the plane */
const LIFT_MM = 0.35;
const NOT_MOVED = new THREE.Matrix4();

/** Filled cross-section caps (volumes) and contour lines (all loops), drawn on the section plane. */
export function SectionCaps({ section, planeNormal, selected, tint }: { section: SectionResult | null; planeNormal: THREE.Vector3 | null; selected: string | null; tint?: Map<string, string> }) {
  const invalidate = useThree((state) => state.invalidate);
  const group = useMemo(() => {
    const root = new THREE.Group();
    if (!section || !planeNormal) return root;
    const to3 = fromSection(section, planeNormal, LIFT_MM * mm);

    const byMesh = new Map<string, SectionLoop[]>();
    section.loops.forEach((loop) => byMesh.set(loop.meshName, [...(byMesh.get(loop.meshName) ?? []), loop]));
    const ranked = [...byMesh.values()].sort((a, b) => Math.max(...b.map((l) => l.area)) - Math.max(...a.map((l) => l.area)));

    ranked.forEach((loops, rank) => {
      const tissue = loops[0].tissue as Tissue;
      const { structure, meshName } = loops[0];
      // (what the model has in a colour of its own, the wall of a space or what is asked for, has it on the cut too)
      const told = structure === selected ? "#fde68a" : tint?.get(meshName) ?? tint?.get(structure);
      const color = new THREE.Color(told ?? meshColor(meshName, tissue) ?? "#cbd5e1");
      const sheet = !told && withAponeurosis(meshName);
      if (filledTissues.has(tissue)) {
        const material = new THREE.MeshBasicMaterial({ color: color.clone().multiplyScalar(0.92), side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1 - rank });
        if (sheet) applyAponeurosisToCut(material, 0.92);
        for (const { outer, holes } of shapesFor(loops)) {
          const shape = new THREE.Shape(Array.from({ length: outer.points.length / 2 }, (_, i) => new THREE.Vector2(outer.points[i * 2], outer.points[i * 2 + 1])));
          holes.forEach((hole) => shape.holes.push(new THREE.Path(Array.from({ length: hole.points.length / 2 }, (_, i) => new THREE.Vector2(hole.points[i * 2], hole.points[i * 2 + 1])))));
          const geometry = new THREE.ShapeGeometry(shape);
          const pos = geometry.attributes.position;
          const p = new THREE.Vector3();
          for (let i = 0; i < pos.count; i++) {
            to3(pos.getX(i), pos.getY(i), p);
            pos.setXYZ(i, p.x, p.y, p.z);
          }
          geometry.computeBoundingSphere();
          if (sheet) restAttributes(geometry, NOT_MOVED, mm, null);
          const mesh = new THREE.Mesh(geometry, material);
          mesh.renderOrder = 5 + rank;
          root.add(mesh);
        }
      }
      const lineMaterial = new THREE.LineBasicMaterial({ color: color.clone().multiplyScalar(tissue === "skin" ? 1 : 0.6), transparent: true, opacity: 0.95 });
      if (sheet) applyAponeurosisToCut(lineMaterial, 0.6);
      for (const loop of loops) {
        const pts: THREE.Vector3[] = [];
        for (let i = 0; i < loop.points.length / 2; i++) pts.push(to3(loop.points[i * 2], loop.points[i * 2 + 1], new THREE.Vector3()));
        const geometry = new THREE.BufferGeometry().setFromPoints(pts);
        if (sheet) restAttributes(geometry, NOT_MOVED, mm, null);
        const line = loop.closed ? new THREE.LineLoop(geometry, lineMaterial) : new THREE.Line(geometry, lineMaterial);
        line.renderOrder = 6 + rank;
        root.add(line);
      }
    });
    return root;
  }, [section, planeNormal, selected, tint]);

  useEffect(() => {
    invalidate();
    return () => {
      group.traverse((object) => {
        const item = object as THREE.Mesh;
        item.geometry?.dispose();
        (item.material as THREE.Material | undefined)?.dispose?.();
      });
    };
  }, [group, invalidate]);

  return <primitive object={group} />;
}
