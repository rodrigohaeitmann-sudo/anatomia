import * as THREE from "three";

/** 1 for the vertices on the open border of an indexed triangle mesh (edges that belong to one triangle only). */
export function openBorder(index: ArrayLike<number>, count: number): Uint8Array {
  const edges = new Map<number, number>();
  for (let f = 0; f < index.length; f += 3) {
    for (let k = 0; k < 3; k++) {
      const a = index[f + k], b = index[f + ((k + 1) % 3)];
      const key = a < b ? a * count + b : b * count + a;
      edges.set(key, (edges.get(key) ?? 0) + 1);
    }
  }
  const border = new Uint8Array(count);
  edges.forEach((n, key) => {
    if (n !== 1) return;
    border[Math.floor(key / count)] = 1;
    border[key % count] = 1;
  });
  return border;
}

const turned = new WeakSet<THREE.BufferGeometry>();
/**
 * Turns a closed mesh whose triangles face inwards (some muscles and bones of Z-Anatomy) the right way out, once per
 * geometry: the section tool fills a cut by painting the inner faces, and would paint the outside of such a mesh and
 * leave its cut hollow.
 */
export function faceOutwards(geometry: THREE.BufferGeometry) {
  if (turned.has(geometry) || !geometry.index) return;
  turned.add(geometry);
  const { index } = geometry;
  const position = geometry.attributes.position;
  const o = new THREE.Vector3().fromBufferAttribute(position, 0);
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
  let volume = 0;
  for (let f = 0; f < index.count; f += 3) {
    a.fromBufferAttribute(position, index.getX(f)).sub(o);
    b.fromBufferAttribute(position, index.getX(f + 1)).sub(o);
    c.fromBufferAttribute(position, index.getX(f + 2)).sub(o);
    volume += a.dot(b.cross(c));
  }
  if (volume >= 0) return;
  for (let f = 0; f < index.count; f += 3) {
    const second = index.getX(f + 1);
    index.setX(f + 1, index.getX(f + 2));
    index.setX(f + 2, second);
  }
  for (const normals of [geometry.attributes.normal, ...(geometry.morphAttributes.normal ?? [])]) {
    if (!normals) continue;
    for (let i = 0; i < normals.count; i++) normals.setXYZ(i, -normals.getX(i), -normals.getY(i), -normals.getZ(i));
  }
  // everything is sent to the graphics card again (the morph targets are not watched for changes)
  geometry.dispose();
  index.needsUpdate = true;
  if (geometry.attributes.normal) geometry.attributes.normal.needsUpdate = true;
}
