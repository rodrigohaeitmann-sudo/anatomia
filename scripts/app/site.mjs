/**
 * The exported app, for the scripts that open it in a browser: out/ (`npm run build`), or another folder in APP_SITE. They
 * need Playwright with Chromium, which is not a dependency of the project.
 */
import { createReadStream, existsSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export const root = fileURLToPath(new URL("../../", import.meta.url));
/** (drawn without a graphics card a view may take a minute) */
export const PATIENCE = 180_000;

const types = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".webp": "image/webp", ".woff2": "font/woff2", ".wasm": "application/wasm" };

/** `base`: the address, with the handle of src/components/viewer/Inspector.tsx; a view is `${base}#pack/view`. */
export async function serveApp() {
  const site = resolve(process.env.APP_SITE ?? join(root, "out"));
  if (!existsSync(join(site, "index.html"))) throw new Error(`${site}: no app there (npm run build)`);
  const { chromium } = createRequire(import.meta.url)("playwright");
  const server = createServer((request, response) => {
    let file = join(site, decodeURIComponent(new URL(request.url, "http://x").pathname));
    if (existsSync(file) && statSync(file).isDirectory()) file = join(file, "index.html");
    if (!file.startsWith(site) || !existsSync(file)) return response.writeHead(404).end();
    response.writeHead(200, { "content-type": types[extname(file)] ?? "application/octet-stream" });
    createReadStream(file).pipe(response);
  });
  await new Promise((ready) => server.listen(0, ready));
  return {
    base: `http://localhost:${server.address().port}/?inspect`,
    launch: () => chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] }),
    close: () => server.close(),
  };
}
