import raw from "@/data/modelHistory.json";

/** Versions of the model, newest first, each with what the anatomy checks measure on it (scripts/hybrid/model_history.py). */
export type ModelVersion = {
  id: string;
  title: string;
  changes: string[];
  /** null: a version older than the checks */
  checks: { meshes: number; triangles: number; landmarksOk: number; landmarks: number; coursesM: number; coursesInsidePct: number } | null;
  /** measures that moved since the version before it, those that came into their range first */
  changed: { group: string; item: string; norm: string; before: string; after: string; okBefore: boolean; ok: boolean }[];
};

export const modelVersions = raw.versions as ModelVersion[];
/** The model the app shows. */
export const modelVersion = modelVersions[0];
/** "23/12/2026" */
export const versionDay = (id: string) => id.split("-").reverse().join("/");
