#!/usr/bin/env node
/**
 * Opens every view of the app, on a phone and on a computer, and looks at each of its labels where the app put it. Tells
 * those that are not there, whose structure is covered by another one although the view does not say that it is behind, or
 * whose structure is out of the picture or under a bar; and the errors of the page.
 *
 *   npm run build && npm run audit:labels -- [regex of the views, "pack/view"] [--phone | --computer] [--size WxH] [--jobs N]
 *
 * It opens the exported app (site.mjs). `npm run check:views` tells in seconds, without a browser, if a label is on its
 * structure; what stands in front of it and where it falls on the screen is only seen here. Without a graphics card a
 * view takes from 10 s on the phone to half a minute on the computer: all of them, more than an hour for each two jobs.
 */
import { register } from "node:module";
import { PATIENCE, serveApp } from "./site.mjs";

register("./ts-hook.mjs", import.meta.url);
const { allPacks } = await import("@/data/packs");
const { surgicalSpaces } = await import("@/data/surgicalSpaces");
const { viewAnnotations } = await import("@/lib/annotations");

const DEVICES = {
  phone: { name: "celular", context: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } },
  computer: { name: "computador", context: { viewport: { width: 1360, height: 800 } } },
};
/** a page goes from view to view as a reader does, and a new one takes its place after so many */
const VIEWS_PER_PAGE = 25;

const args = process.argv.slice(2);
const option = (name, values = 0) => {
  const at = args.indexOf(name);
  return at < 0 ? null : args.splice(at, 1 + values).slice(1);
};
const jobs = Number(option("--jobs", 1)?.[0] ?? 2);
const size = option("--size", 1)?.[0].split("x").map(Number);
const asked = Object.keys(DEVICES).filter((id) => option(`--${id}`));
const only = new RegExp(args[0] ?? ".");
const spaces = new Map(surgicalSpaces.map((space) => [space.id, space]));
const views = allPacks.flatMap(({ pack }) =>
  pack.views.map((view) => ({ route: `${pack.id}/${view.id}`, entries: viewAnnotations(view, spaces.get(view.space) ?? null) })).filter(({ route }) => only.test(route)),
);
const queue = (asked.length ? asked : Object.keys(DEVICES)).flatMap((device) => views.map((view) => ({ ...view, device })));
const total = queue.length;

const app = await serveApp();
const problems = [];
let [done, labels] = [0, 0];

/** the view of the address is on the model and still, twice in a row */
async function shown(page, route) {
  const there = (wanted) => window.__viewer?.view() === wanted && window.__viewer.ready();
  for (;;) {
    await page.waitForFunction(there, route, { timeout: PATIENCE, polling: 200 });
    await page.waitForTimeout(700);
    if (await page.evaluate(there, route)) return;
  }
}

/** what is wrong with the labels of the view */
async function look(page, entries) {
  const pins = new Map(await page.evaluate(() => [...document.querySelectorAll("[data-pin]")].map((pin) => [pin.dataset.pin, { covered: "covered" in pin.dataset, outside: "outside" in pin.dataset }])));
  return entries.flatMap(({ key, text, behind }) => {
    const pin = pins.get(key);
    if (!pin) return `"${text}" não aparece`;
    if (pin.outside) return `"${text}": a estrutura fica fora da área visível`;
    return pin.covered && !behind ? `"${text}": outra estrutura cobre a que ele aponta` : [];
  });
}

/** ... that still is after a while: without a graphics card the labels take some time to follow the view */
async function wrong(page, entries) {
  for (let tries = 10; ; tries--) {
    const found = await look(page, entries);
    if (!found.length || !tries) return found;
    await page.waitForTimeout(1000);
  }
}

const work = async () => {
  const browser = await app.launch();
  let page = null, device = null, used = 0, errors = [];
  for (let next = queue.shift(); next; next = queue.shift()) {
    const { route, entries } = next;
    const { name, context } = DEVICES[next.device];
    const viewport = size ? { width: size[0], height: size[1] } : context.viewport;
    const say = (text) => problems.push(`${route} (${name}): ${text}`) && console.log(problems.at(-1));
    try {
      if (page && next.device === device && used++ < VIEWS_PER_PAGE) await page.evaluate((to) => void (location.hash = to), route);
      else {
        await page?.context().close();
        page = await (await browser.newContext({ ...context, viewport, serviceWorkers: "block" })).newPage();
        errors = [];
        page.on("pageerror", (error) => errors.push(String(error)));
        page.on("console", (message) => message.type() === "error" && errors.push(message.text()));
        [device, used] = [next.device, 1];
        await page.goto(`${app.base}#${route}`);
      }
      await shown(page, route);
      labels += entries.length;
      (await wrong(page, entries)).forEach(say);
    } catch (error) {
      say(`não abriu (${String(error).slice(0, 120)})`);
      await page?.context().close().catch(() => null);
      page = null;
    }
    errors.splice(0).forEach((text) => say(`erro da página: ${text.slice(0, 200)}`));
    if (++done % 25 === 0) console.log(`${done} de ${total}`);
  }
  await browser.close();
};
await Promise.all(Array.from({ length: Math.min(jobs, total) }, work));
app.close();
console.log(`${done} vistas abertas, ${labels} rótulos, ${problems.length ? `${problems.length} a corrigir` : "todos à vista"}`);
process.exitCode = problems.length ? 1 : 0;
