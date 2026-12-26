/**
 * Lets plain Node import the data and library modules of the app (src/**, TypeScript without JSX): "@/x" is src/x, the
 * extension may be left out and JSON needs no import attribute. Registered by the check scripts of this folder.
 */
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";

const src = fileURLToPath(new URL("../../src/", import.meta.url));

export async function resolve(specifier, context, next) {
  let path = null;
  if (specifier.startsWith("@/")) path = src + specifier.slice(2);
  else if (specifier.startsWith(".") && context.parentURL?.startsWith(pathToFileURL(src).href)) path = fileURLToPath(new URL(specifier, context.parentURL));
  if (path) {
    const found = /\.(ts|json)$/.test(path) ? path : [".ts", "/index.ts"].map((end) => path + end).find(existsSync);
    if (found) return { url: pathToFileURL(found).href, shortCircuit: true };
  }
  return next(specifier, context);
}

export async function load(url, context, next) {
  if (url.startsWith("file:") && url.endsWith(".json")) return { format: "module", source: `export default ${readFileSync(fileURLToPath(url), "utf8")}`, shortCircuit: true };
  return next(url, context);
}
