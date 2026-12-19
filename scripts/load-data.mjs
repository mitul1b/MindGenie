/**
 * Node-side dataset loader for the test/simulation scripts.
 * Reads the sharded files in public/data/ and merges them back into
 * the original single-object shape ({ meta, dictionaries…, people })
 * that lib/engine.js prepareData() expects. The browser does the
 * same merge in app/page.js.
 */
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const DATA = path.join(ROOT, "public/data");

// Files are listed in MERGE order. Fictional is 1 → 3 → 2, not
// numeric: fictional-2 holds the last half of the pool and
// fictional-3 the second quarter (see scripts/shard-data.mjs).
const SHARDS = {
  real: {
    arrayKey: "people",
    files: [
      "real-1.json", "real-2.json", "real-3.json", "real-4.json",
      "real-5.json", "real-6.json", "real-7.json", "real-8.json",
    ],
  },
  fictional: {
    arrayKey: "characters",
    files: ["fictional-1.json", "fictional-3.json", "fictional-2.json"],
  },
};

export async function loadPool(name) {
  const { arrayKey, files } = SHARDS[name];
  const shards = await Promise.all(
    files.map(async (f) => JSON.parse(await readFile(path.join(DATA, f), "utf8")))
  );
  const merged = { ...shards[0] };
  merged[arrayKey] = shards.flatMap((s) => s[arrayKey]);
  merged.meta = { ...shards[0].meta, count: merged[arrayKey].length };
  delete merged.meta.shard;
  return merged;
}
