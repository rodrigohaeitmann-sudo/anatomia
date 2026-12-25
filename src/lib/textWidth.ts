/**
 * Room that a text of the interface takes, without a browser: what has little of it (the pill of a label, the titles at the
 * top and at the bottom of the viewer on a phone) is set by this, and scripts/app/check_views.mjs checks that it fits.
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

/** width (px) of a line of semibold text of this size (regular text is a little narrower) */
export const textWidth = (text: string, px: number) => ([...text].reduce((sum, letter) => sum + (WIDTHS.get(letter) ?? OTHER), 0) * px) / 1000;

/** room (px) of the titles of the viewer on a phone 360 px wide: the pack at the top (and from 390 px on), the view at the bottom */
export const PACK_ROOM = 116;
export const PACK_ROOM_390 = 138;
export const VIEW_ROOM = 206;
/** sizes (px) of each: the usual one, and the one of a long title (of a pack, up to 390 px); that of a view may take two lines */
export const PACK_SIZES = [14.5, 12.5];
export const VIEW_SIZES = [16, 14];
export const isLong = (text: string, sizes: number[], room: number) => textWidth(text, sizes[0]) > room;

/** lines that a text takes in a box this wide (px), broken at its spaces */
export function linesOf(text: string, px: number, room: number): number {
  let lines = 1;
  let line = "";
  for (const word of text.split(" ")) {
    const longer = line ? `${line} ${word}` : word;
    if (line && textWidth(longer, px) > room) {
      lines += 1;
      line = word;
    } else line = longer;
  }
  return lines;
}
