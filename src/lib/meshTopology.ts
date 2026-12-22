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
