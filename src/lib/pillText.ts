/**
 * What the pill of a label says. A pill has little room on the picture: a long text is cut to its beginning, the name of
 * the structure, and read whole in the list of the panel. scripts/app/check_views.mjs checks that no pill ends in "…".
 */

/** widths of the letters of Geist SemiBold, the font of the pills, in thousandths of its size */
const LETTERS: Record<number, string> = {
  200: "'", 220: ",.·", 240: " !", 270: "`ií", 280: "|", 290: "IÍ", 300: "l", 310: "():;j", 380: '"[]', 400: "{}", 410: "r", 420: "*-ª°", 430: "1ft“”", 440: "º",
  450: "^", 480: "\\", 510: "/", 520: "~", 530: "×", 540: "7", 550: "#<=>s±", 560: "_", 570: "+yz", 580: "?TZacváàâãç", 590: "Leéê–", 600: "Fhnouóôõúü", 610: "Y",
  620: "69EJbdgpqÉÊ", 630: "kx", 640: "2348", 650: "…", 660: "$5PX", 670: "KS", 680: "&0", 690: "R", 700: "BUÚ", 710: "ADVÁÀÂÃ", 720: "CHÇ", 730: "G", 750: "N", 760: "OQÓÔÕ",
  800: "→", 820: "%", 840: "w", 890: "m", 900: "M", 910: "—", 940: "@", 990: "W",
};
const WIDTHS = new Map(Object.entries(LETTERS).flatMap(([width, letters]) => [...letters].map((letter) => [letter, Number(width)] as const)));
const OTHER = 650;

/** width of a text of a pill (px): 13 px letters, 12 on the phone (`compact`) */
export const pillTextWidth = (text: string, compact: boolean) => ([...text].reduce((sum, letter) => sum + (WIDTHS.get(letter) ?? OTHER), 0) * (compact ? 12 : 13)) / 1000;

/** px of text in a pill; on the phone a longer one would hide the model */
export const MAX_TEXT = 210;
export const MAX_COMPACT_TEXT = 168;

/** the whole text or, where it is too long, its beginning up to one of these ("Zona I: sobre o reto…"), but not up to one inside parentheses */
const pauses = /: | \(|; |, /g;
const closed = (part: string) => part.split("(").length === part.split(")").length;
export function pillText(text: string, compact: boolean, most = compact ? MAX_COMPACT_TEXT : MAX_TEXT) {
  const fits = (part: string) => pillTextWidth(part, compact) <= most;
  if (fits(text)) return text;
  const heads = [...text.matchAll(pauses)].map(({ index }) => text.slice(0, index)).filter((head) => head.length > 3 && closed(head));
  return heads.reverse().find(fits) ?? heads.pop() ?? text;
}
