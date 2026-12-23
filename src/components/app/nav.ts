import type { Note } from "@/lib/store";
import type { Route } from "./router";

/** Navigation actions shared by the phone and desktop layouts. */
export type AppNav = {
  route: Route;
  go: (route: Route) => void;
  back: (fallback?: Route) => void;
  /** a pack from the library: its screen on phones, the viewer on desktop */
  openPack: (packId: string) => void;
  openView: (packId: string, index: number, state?: { breast: string | null; pose: string | null }, replace?: boolean) => void;
  openFree: (structure?: string | null) => void;
  /** the viewer of a pack with its self-assessment open */
  practice: (packId: string) => void;
  /** a view (null: the whole model) with the tool of the specialist review open */
  review: (packId: string | null, index?: number, state?: { breast: string | null; pose: string | null }) => void;
  continueLast: (present?: boolean) => void;
  openNote: (note: Note) => void;
  presenting: boolean;
  present: (on: boolean) => void;
};
