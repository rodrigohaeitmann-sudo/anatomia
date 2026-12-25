/**
 * Writes src/data/assetVersions.json: a short hash of every model file under public/models and of every cover of
 * public/covers, which the app adds to its address (src/lib/assets.ts). Browsers and the service worker keep these files
 * for good; with the hash, a new model is never drawn with the old copy of one of its files, nor shown under an old
 * picture. Runs before every build (npm "prebuild").
 */
import { createHash } from "node:crypto";
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const publicDir = join(root, "public");
const files = ["covers", "models"]
  .flatMap((folder) => readdirSync(join(publicDir, folder), { recursive: true, withFileTypes: true }))
  .filter((entry) => entry.isFile() && /\.(glb|bin|webp)$/.test(entry.name))
  .map((entry) => join(entry.parentPath ?? entry.path, entry.name))
  .sort();
const versions = Object.fromEntries(files.map((file) => [relative(publicDir, file).replaceAll("\\", "/"), createHash("sha1").update(readFileSync(file)).digest("hex").slice(0, 10)]));
writeFileSync(join(root, "src/data/assetVersions.json"), `${JSON.stringify(versions, null, 1)}\n`);
console.log(`asset versions: ${files.length} files`);
