import raw from "@/data/landmarkCards.json";
import { landmarkDetails, landmarkReferences, type LandmarkDetail } from "@/data/landmarkDetails";

/** A row of the anatomy check (scripts/hybrid/check_landmarks.py) that is about a landmark. */
export type LandmarkCheck = { item: string; measured: string; norm: string; ok: boolean; note?: string; refs: string[] };
/** What is measured on the model at a landmark (scripts/hybrid/build_landmark_cards.py). */
export type LandmarkMeasure = {
  /** straight to the skin */
  depthMm: number;
  /** vertebral body at its height */
  level: string;
  /** nearest spinous process and how far above it (mm), for the landmarks of the trunk */
  spinous?: string;
  spinousOffMm?: number;
  sternalLineMm?: number;
  /** direction (model space) from which it is seen on the bare skeleton */
  seenFrom: Direction;
  checks?: LandmarkCheck[];
};
type Direction = [number, number, number];

type Reference = { label: string; url?: string };
const file = raw as unknown as { references: Record<string, Reference>; landmarks: Record<string, LandmarkMeasure>; structures: Record<string, Direction> };

export const landmarkMeasure = (id: string): LandmarkMeasure | undefined => file.landmarks[id];
export const landmarkDetail = (id: string): LandmarkDetail | undefined => landmarkDetails[id];
/** Sources cited in the cards of the landmarks: those of the text and those of the checks. */
export const landmarkReference = (id: string): Reference | undefined => (landmarkReferences as Record<string, Reference>)[id] ?? file.references[id];
/** All of them, for the page of sources. */
export const landmarkReferenceList: Reference[] = [...new Map([...Object.values(file.references), ...(Object.values(landmarkReferences) as Reference[])].map((item) => [item.url ?? item.label, item])).values()].sort((a, b) => a.label.localeCompare(b.label, "pt-BR"));

/** From where a structure is best seen with the whole model shown, or a landmark on the skeleton (scripts/hybrid/sight.py). */
export const seenFrom = (id: string): Direction | undefined => file.landmarks[id]?.seenFrom ?? file.structures[id];

const cm = (value: number) => (Math.abs(value) / 10).toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

/** The measures of a landmark in words, for its card. */
export function landmarkFacts(id: string): { label: string; value: string }[] {
  const at = landmarkMeasure(id);
  if (!at) return [];
  const facts = [{ label: "Profundidade", value: at.depthMm < 1 ? "na pele" : `${at.depthMm.toLocaleString("pt-BR", { maximumFractionDigits: 0 })} mm sob a pele` }];
  if (at.spinous !== undefined && at.spinousOffMm !== undefined) {
    const off = at.spinousOffMm;
    facts.push({ label: "Altura", value: `corpo de ${at.level}; ${Math.abs(off) < 5 ? `processo espinhoso de ${at.spinous}` : `${cm(off)} cm ${off > 0 ? "acima" : "abaixo"} do processo espinhoso de ${at.spinous}`}` });
  }
  if (at.sternalLineMm !== undefined) facts.push({ label: "Linha mediana", value: at.sternalLineMm < 5 ? "sobre ela" : `a ${cm(at.sternalLineMm)} cm` });
  return facts;
}
