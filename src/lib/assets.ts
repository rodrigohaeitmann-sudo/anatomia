import versions from "@/data/assetVersions.json";

const known = versions as Record<string, string>;

/** Address of a model file or of a cover with its hash (scripts/asset-versions.mjs), so that a copy kept from an earlier model is never used. */
export const assetUrl = (path: string) => (known[path] ? `${path}?v=${known[path]}` : path);
