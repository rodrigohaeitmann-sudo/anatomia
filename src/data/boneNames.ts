/** The bones of the model as the texts of the app call them, from the name every mesh has in its source ("Left sixth rib"). */
export type BoneName = {
  label: string;
  /** with its article, for a sentence: "a 6ª costela" */
  the: string;
  /** number of the rib, for ribs and costal cartilages */
  rib?: number;
};

const ORDINALS = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh", "twelfth"];
const REGIONS: Record<string, string> = { cervical: "C", thoracic: "T", lumbar: "L" };
const NAMES: Record<string, [string, "a" | "o"]> = {
  "body of sternum": ["corpo do esterno", "o"],
  manubrium: ["manúbrio do esterno", "o"],
  "xiphoid process": ["processo xifoide", "o"],
  scapula: ["escápula", "a"],
  clavicle: ["clavícula", "a"],
  humerus: ["úmero", "o"],
  radius: ["rádio", "o"],
  ulna: ["ulna", "a"],
  "hip bone": ["osso do quadril", "o"],
  sacrum: ["sacro", "o"],
  coccyx: ["cóccix", "o"],
};

export function boneName(sourceName: string): BoneName | null {
  const name = sourceName.toLowerCase().replace(/^(left|right) /, "");
  const known = NAMES[name];
  if (known) return { label: known[0], the: `${known[1]} ${known[0]}` };
  const [ordinal, ...rest] = name.split(" ");
  const number = ORDINALS.indexOf(ordinal) + 1;
  if (!number) return null;
  const kind = rest.join(" ");
  if (kind === "rib") return { label: `${number}ª costela`, the: `a ${number}ª costela`, rib: number };
  if (kind === "costal cartilage") return { label: `cartilagem da ${number}ª costela`, the: `a cartilagem da ${number}ª costela`, rib: number };
  const region = REGIONS[rest[0]];
  return region && rest[1] === "vertebra" ? { label: `vértebra ${region}${number}`, the: `a vértebra ${region}${number}` } : null;
}
