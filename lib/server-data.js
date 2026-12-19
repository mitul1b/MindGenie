/**
 * Server-side dataset access (v5).
 *
 * The 200,000-character dataset stays on the server: shard files are
 * read from public/data/ on the filesystem (they are still served as
 * static files too, but the game client no longer downloads them),
 * merged and prepared once per warm server instance, then cached in
 * module scope. Every game request replays the player's answer
 * history against the cached prepared dataset.
 */
import { readFile } from "node:fs/promises";
import path from "node:path";
import { prepareData } from "./engine.js";

const SHARDS = {
  real: [
    "real-1.json", "real-2.json", "real-3.json", "real-4.json",
    "real-5.json", "real-6.json", "real-7.json", "real-8.json",
  ],
  // Merge order 1 → 3 → 2 keeps the fame ranking intact
  // (fictional-2 holds the last half of the pool).
  fictional: ["fictional-1.json", "fictional-3.json", "fictional-2.json"],
};

const rawCache = new Map(); // pool name -> merged raw json
const preparedCache = new Map(); // cache key -> {prepared, byQid}
const preparedInFlight = new Map(); // cache key -> Promise (dedupe cold builds)
const MAX_PREPARED = 6;

async function loadRaw(name) {
  if (!rawCache.has(name)) {
    const arrayKey = name === "real" ? "people" : "characters";
    const shards = await Promise.all(
      SHARDS[name].map(async (file) => {
        const text = await readFile(
          path.join(process.cwd(), "public", "data", file),
          "utf8"
        );
        return JSON.parse(text);
      })
    );
    const merged = { ...shards[0] };
    merged[arrayKey] = shards.flatMap((s) => s[arrayKey]);
    rawCache.set(name, merged);
  }
  return rawCache.get(name);
}

function learnedKey(learned) {
  // Learned rows are small and capped by the API route; a plain string
  // key is enough to share a prepared variant between requests.
  return JSON.stringify(learned);
}

/**
 * Prepared dataset for a pool choice ("real" | "fictional" | "mixed"),
 * with the player's locally-learned characters merged in.
 * Returns { prepared, byQid }.
 */
export async function getPrepared(choice, learned = []) {
  const key = `${choice}|${learnedKey(learned)}`;
  const hit = preparedCache.get(key);
  if (hit) return hit;
  if (preparedInFlight.has(key)) return preparedInFlight.get(key);
  const promise = buildPrepared(choice, learned, key);
  preparedInFlight.set(key, promise);
  try {
    return await promise;
  } finally {
    preparedInFlight.delete(key);
  }
}

async function buildPrepared(choice, learned, key) {

  let real = null;
  let fictional = null;
  if (choice === "real" || choice === "mixed") {
    const raw = await loadRaw("real");
    const rows = learned.filter((l) => l.pool === "real").map((l) => l.row);
    real = rows.length ? { ...raw, people: [...rows, ...raw.people] } : raw;
  }
  if (choice === "fictional" || choice === "mixed") {
    const raw = await loadRaw("fictional");
    const rows = learned
      .filter((l) => l.pool === "fictional")
      .map((l) => l.row);
    fictional = rows.length
      ? { ...raw, characters: [...rows, ...raw.characters] }
      : raw;
  }
  const prepared = prepareData({ real, fictional });
  const byQid = new Map(prepared.people.map((p) => [p.qid, p.index]));
  const entry = { prepared, byQid };
  if (preparedCache.size >= MAX_PREPARED) {
    // Evict the oldest variant (never the plain pools if avoidable).
    for (const k of preparedCache.keys()) {
      if (k.includes("|[]")) continue;
      preparedCache.delete(k);
      break;
    }
  }
  preparedCache.set(key, entry);
  return entry;
}

/** Small metadata for the home / learn screens (counts, dictionaries).
 *  Reads only the manifest + first real shard, so a cold instance
 *  answers fast; the full dataset warms up in the background. */
export async function getMeta() {
  const dir = path.join(process.cwd(), "public", "data");
  const [manifestText, firstShardText] = await Promise.all([
    readFile(path.join(dir, "manifest.json"), "utf8"),
    readFile(path.join(dir, "real-1.json"), "utf8"),
  ]);
  const manifest = JSON.parse(manifestText);
  const first = JSON.parse(firstShardText);
  return {
    total: manifest.total,
    real: manifest.real,
    fictional: manifest.fictional,
    countries: first.countries.map((c) => [c[0], c[1]]),
    categories: first.categories,
  };
}
