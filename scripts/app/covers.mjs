#!/usr/bin/env node
/**
 * Covers of the library (public/covers): each is the picture of a view as the app frames it, without the interface. What
 * is studied on the skin itself (degrees of ptosis, markings) keeps its labels.
 *
 *   npm run build && npm run covers -- [regex of the views, "pack/view"] [--jobs N]
 *
 * It takes them from the exported app (out/, or another folder in COVERS_SITE) and needs Playwright with Chromium, which is
 * not a dependency of the project. Run it again when the model, an operation or the framing of a view changes, and commit
 * the pictures; `npm run check:views` tells when one is missing or left over.
 */
import { createReadStream, existsSync, mkdirSync, statSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { createRequire, register } from "node:module";
import { extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

register("./ts-hook.mjs", import.meta.url);
const { coverFiles } = await import("@/lib/catalog");
const { chromium } = createRequire(import.meta.url)("playwright");

const SIZE = [480, 415];
/** pixels of the page: a canvas a little larger than the cover, whose labels can be read */
const PAGE = { width: 1392, height: 860 };
const QUALITY = 0.82;
/** what is drawn (on the skin, what is labelled) fills the cover but for a rim, 1.08 being 4% on each side, without going
 *  nearer than this share of the view */
const EDGE = 1.08;
const CLOSEST = 0.6;

const root = fileURLToPath(new URL("../../", import.meta.url));
const site = resolve(process.env.COVERS_SITE ?? join(root, "out"));
const args = process.argv.slice(2);
const at = args.indexOf("--jobs");
const jobs = at < 0 ? 2 : Number(args.splice(at, 2)[1]);
const only = new RegExp(args[0] ?? ".");
const wanted = coverFiles().filter(({ packId, view }) => only.test(`${packId}/${view.id}`));

const types = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".webp": "image/webp", ".woff2": "font/woff2", ".wasm": "application/wasm" };
const server = createServer((request, response) => {
  let file = join(site, decodeURIComponent(new URL(request.url, "http://x").pathname));
  if (existsSync(file) && statSync(file).isDirectory()) file = join(file, "index.html");
  if (!file.startsWith(site) || !existsSync(file)) return response.writeHead(404).end();
  response.writeHead(200, { "content-type": types[extname(file)] ?? "application/octet-stream" });
  createReadStream(file).pipe(response);
});
await new Promise((ready) => server.listen(0, ready));
const base = `http://localhost:${server.address().port}/?inspect`;

/** labels say what is studied on a skin that hides everything else */
const keepsLabels = (view) => !view.cut && (view.solid ?? []).includes("skin");
/** in a mammaplasty the see-through body fills the view: the cover is about the parts that are named, and goes round them */
const ROUND = 1.6;
const roundParts = (packId) => /^mamoplastia-.+-passo-a-passo$/.test(packId);
/** (drawn without a graphics card a view may take a minute) */
const PATIENCE = 180_000;
const still = (page) => page.waitForFunction(() => window.__viewer?.ready(), null, { timeout: PATIENCE, polling: 200 });

mkdirSync(join(root, "public/covers"), { recursive: true });
const queue = [...wanted];
const work = async () => {
  const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
  const context = await browser.newContext({ viewport: PAGE, serviceWorkers: "block" });
  for (let next = queue.shift(); next; next = queue.shift()) {
    const { packId, view, file } = next;
    const page = await context.newPage();
    await page.goto(`${base}#${packId}/${view.id}`);
    await still(page);
    const [box, labels] = await page.evaluate(([labelled, parts, round]) => {
      const { x, y, width, height } = document.querySelector(".viewer-shell canvas").getBoundingClientRect();
      const tools = document.querySelector("nav[aria-label=Ferramentas]").getBoundingClientRect();
      const pins = labelled ? [...document.querySelectorAll("[data-pins] button")].map((pin) => pin.getBoundingClientRect()) : [];
      const reach = (side, most) => most(...pins.map((pin) => pin[side]));
      const spread = (values) => {
        const [from, to] = [Math.min(...values), Math.max(...values)];
        return [-1, 1].map((side) => (from + to + side * round * (to - from)) / 2);
      };
      const points = parts ? window.__viewer.pins().filter((pin) => pin.visible) : [];
      return [
        { x, y, width, height: Math.min(height, tools.top - y) },
        pins.length
          ? [reach("left", Math.min) - x, reach("right", Math.max) - x, reach("top", Math.min) - y, reach("bottom", Math.max) - y]
          : points.length
            ? [...spread(points.map((pin) => pin.x)), ...spread(points.map((pin) => pin.y))]
            : null,
      ];
    }, [keepsLabels(view), roundParts(packId), ROUND]);
    // only what is drawn, on nothing: the cover is cut round it and laid on the colours of the stage
    await page.addStyleTag({ content: `html,body{background:none!important}body *{visibility:hidden!important}.viewer-shell canvas${keepsLabels(view) ? ",[data-pins],[data-pins] *" : ""}{visibility:visible!important}` });
    await page.waitForTimeout(250);
    const png = await page.screenshot({ clip: box, omitBackground: true, timeout: PATIENCE });
    const webp = await page.evaluate(
      async ([data, w, h, quality, edge, closest, labels]) => {
        const image = new Image();
        image.src = `data:image/png;base64,${data}`;
        await image.decode();
        const { width, height } = image;
        const whole = Object.assign(document.createElement("canvas"), { width, height }).getContext("2d");
        whole.drawImage(image, 0, 0);
        const { data: pixels } = whole.getImageData(0, 0, width, height);
        const [across, down] = [new Float64Array(width), new Float64Array(height)];
        for (let y = 0, at = 3; y < height; y++) for (let x = 0; x < width; x++, at += 4) (across[x] += pixels[at]), (down[y] += pixels[at]);
        // from where to where it goes, leaving out the last crumbs of each side
        const span = (mass) => {
          const total = mass.reduce((sum, value) => sum + value, 0);
          let [from, to, sum] = [0, mass.length - 1, 0];
          while ((sum += mass[from]) < total * 0.002) from++;
          sum = 0;
          while ((sum += mass[to]) < total * 0.002) to--;
          return [from, to];
        };
        const [left, right, top, bottom] = labels ?? [...span(across), ...span(down)];
        const full = Math.min(width / w, height / h);
        const scale = Math.min(full, Math.max(((right - left) / w) * edge, ((bottom - top) / h) * edge, full * closest));
        const place = (from, to, side, limit) => Math.min(Math.max((from + to) / 2 - side / 2, 0), limit - side);
        const [cw, ch] = [w * scale, h * scale];
        const canvas = Object.assign(document.createElement("canvas"), { width: w, height: h });
        const pen = canvas.getContext("2d");
        const light = pen.createRadialGradient(w / 2, h * 0.42, 0, w / 2, h * 0.42, w);
        light.addColorStop(0, "#FFFFFF"), light.addColorStop(0.55, "#FBF6EE"), light.addColorStop(1, "#F4E9DB"); // .stage-bg
        pen.fillStyle = light;
        pen.fillRect(0, 0, w, h);
        pen.imageSmoothingQuality = "high";
        pen.drawImage(image, place(left, right, cw, width), place(top, bottom, ch, height), cw, ch, 0, 0, w, h);
        return canvas.toDataURL("image/webp", quality).split(",")[1];
      },
      [png.toString("base64"), ...SIZE, QUALITY, EDGE, CLOSEST, labels],
    );
    const bytes = Buffer.from(webp, "base64");
    writeFileSync(join(root, "public", file), bytes);
    console.log(`${file.slice(7)} ${(bytes.length / 1000).toFixed(0)} kB`);
    await page.close();
  }
  await browser.close();
};
await Promise.all(Array.from({ length: Math.min(jobs, wanted.length) }, work));
server.close();
console.log(`${wanted.length} covers`);
