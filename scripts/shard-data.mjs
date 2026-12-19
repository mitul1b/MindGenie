#!/usr/bin/env node
/**
 * Split the big dataset files into small push-friendly shards.
 *
 *   public/data/real.json       -> real-1.json … real-8.json (each ≤ ~4 MB)
 *   public/data/fictional.json  -> fictional-1.json + fictional-3.json
 *                                  + fictional-2.json (each ≤ ~3.5 MB,
 *                                  fictional-2 ≤ ~4.7 MB)
 *
 * Why so small: GitHub pushes through the connector reject larger
 * files (a 5.76 MB file got HTTP 413; 4.62 MB went through), so every
 * shard stays well under that. Each shard keeps the exact same JSON
 * format (meta + dictionaries + people/characters slice); the shared
 * dictionaries (tags, countries, …) live only in the first shard of
 * each pool, the other shards carry empty arrays for those keys.
 *
 * Fictional naming is historical: fictional-2.json (the LAST half of
 * the pool) was already pushed to GitHub and must stay byte-identical,
 * so when fictional-1 (the first half) was split in two, its second
 * quarter became fictional-3.json. Merge order is therefore
 * fictional-1 → fictional-3 → fictional-2, NOT numeric order; the
 * loaders (app/page.js, scripts/load-data.mjs) hard-code that order.
 * The manifest lists the files numerically ([1, 2, 3]).
 *
 * Real shards are byte-balanced rather than equal-row: the first
 * shard also carries the dictionaries, so it gets fewer rows and
 * every file lands at roughly the same size (≤ 4 MB).
 *
 * Input: the single-file dataset if present (after `npm run
 * fetch-data`), otherwise the existing shards are merged back and
 * re-sharded. The original single files are removed once sharded
 * (pass --keep to retain them locally; do not push them).
 */
import { readFile, writeFile, rm, access } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const DATA = path.join(ROOT, "public/data");
const keep = process.argv.includes("--keep");

// Merge order per pool (see header note for fictional).
const MERGE_ORDER = {
  real: [1, 2, 3, 4, 5, 6, 7, 8].map((i) => `real-${i}.json`),
  fictional: ["fictional-1.json", "fictional-3.json", "fictional-2.json"],
};

const POOLS = [
  { name: "real", arrayKey: "people", shards: 8 },
  {
    name: "fictional",
    arrayKey: "characters",
    // Segments in merge order: first quarter, second quarter, last half.
    segments: [
      { file: "fictional-1.json", fraction: 0.25, shardMeta: { index: 1, total: 3 } },
      { file: "fictional-3.json", fraction: 0.25, shardMeta: { index: 3, total: 3 } },
      // Legacy meta kept so this already-pushed file stays identical.
      { file: "fictional-2.json", fraction: 0.5, shardMeta: { index: 2, total: 2 } },
    ],
  },
];

async function exists(file) {
  try {
    await access(path.join(DATA, file));
    return true;
  } catch {
    return false;
  }
}

/** Load a pool either from its single file or by merging its shards. */
async function loadRaw(pool) {
  const single = `${pool.name}.json`;
  if (await exists(single)) {
    return {
      raw: JSON.parse(await readFile(path.join(DATA, single), "utf8")),
      fromSingle: true,
    };
  }
  const files = [];
  for (const f of MERGE_ORDER[pool.name]) {
    if (await exists(f)) files.push(f);
  }
  if (!files.length) throw new Error(`no data found for pool ${pool.name}`);
  const shards = await Promise.all(
    files.map(async (f) => JSON.parse(await readFile(path.join(DATA, f), "utf8")))
  );
  const raw = { ...shards[0] };
  raw[pool.arrayKey] = shards.flatMap((s) => s[pool.arrayKey]);
  return { raw, fromSingle: false };
}

/**
 * Byte-balanced boundaries for `count` shards: returns row-index
 * cut points so each shard's serialized size (dictionaries counted
 * in the first shard) is as equal as possible.
 */
function balancedCuts(rows, dictBytes, count) {
  const rowBytes = rows.map((r) => Buffer.byteLength(JSON.stringify(r)) + 1);
  const prefix = [0];
  for (const b of rowBytes) prefix.push(prefix[prefix.length - 1] + b);
  const total = dictBytes + prefix[rows.length];
  const target = total / count;
  const cuts = [0];
  for (let i = 1; i < count; i++) {
    const want = target * i - dictBytes; // row bytes wanted by this cut
    let lo = cuts[i - 1] + 1;
    let hi = rows.length - (count - i);
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (prefix[mid] < want) lo = mid + 1;
      else hi = mid;
    }
    // Pick whichever side of the crossing is closer to the target.
    const cand =
      lo > cuts[i - 1] + 1 &&
      Math.abs(prefix[lo - 1] - want) < Math.abs(prefix[lo] - want)
        ? lo - 1
        : lo;
    cuts.push(cand);
  }
  cuts.push(rows.length);
  return cuts;
}

const manifest = { total: 0, version: 4, shards: {}, shardCounts: {} };

for (const pool of POOLS) {
  const { raw, fromSingle } = await loadRaw(pool);
  const rows = raw[pool.arrayKey];
  const dictKeys = Object.keys(raw).filter(
    (k) => k !== "meta" && k !== pool.arrayKey
  );
  const dictBytes = dictKeys.reduce(
    (n, k) => n + Buffer.byteLength(JSON.stringify(raw[k])) + k.length + 4,
    0
  );

  // Segment plan in merge order: { file, start, end, shardMeta }.
  let segments;
  if (pool.segments) {
    let start = 0;
    segments = pool.segments.map((seg, i) => {
      const end =
        i === pool.segments.length - 1
          ? rows.length
          : start + Math.round(rows.length * seg.fraction);
      const plan = { file: seg.file, start, end, shardMeta: seg.shardMeta };
      start = end;
      return plan;
    });
  } else {
    const cuts = balancedCuts(rows, dictBytes, pool.shards);
    segments = cuts.slice(0, -1).map((start, i) => ({
      file: `${pool.name}-${i + 1}.json`,
      start,
      end: cuts[i + 1],
      shardMeta: { index: i + 1, total: pool.shards },
    }));
  }

  const written = [];
  for (const [i, seg] of segments.entries()) {
    const slice = rows.slice(seg.start, seg.end);
    // Preserve the source meta key order; only count changes in place,
    // totalCount/shard/dictionariesIn are appended at the end.
    const meta = {};
    for (const k of Object.keys(raw.meta)) {
      if (k === "totalCount" || k === "shard" || k === "dictionariesIn") continue;
      meta[k] = k === "count" ? slice.length : raw.meta[k];
    }
    if (!("count" in meta)) meta.count = slice.length;
    meta.totalCount = rows.length;
    meta.shard = seg.shardMeta;
    if (i > 0) meta.dictionariesIn = `${pool.name}-1.json`;

    const shard = { meta };
    for (const k of dictKeys) shard[k] = i === 0 ? raw[k] : [];
    shard[pool.arrayKey] = slice;
    const text = JSON.stringify(shard);

    // Never rewrite a file whose content is already exactly right
    // (keeps the already-pushed fictional-2.json untouched).
    let current = null;
    try {
      current = await readFile(path.join(DATA, seg.file), "utf8");
    } catch {}
    if (current === text) {
      console.log(seg.file, slice.length, "rows — unchanged, skipped");
    } else {
      await writeFile(path.join(DATA, seg.file), text);
      console.log(seg.file, slice.length, "rows,", Buffer.byteLength(text), "bytes");
    }
    written.push({ file: seg.file, count: slice.length });
  }

  // Manifest lists files in numeric order; merge order lives in loaders.
  const numeric = [...written].sort((a, b) =>
    a.file.localeCompare(b.file, undefined, { numeric: true })
  );
  manifest[pool.name] = rows.length;
  manifest.total += rows.length;
  manifest.shards[pool.name] = numeric.map((w) => w.file);
  manifest.shardCounts[pool.name] = numeric.map((w) => w.count);
  if (fromSingle && !keep) await rm(path.join(DATA, `${pool.name}.json`));
}

// Keep a stable key order: total, real, fictional, version, shards…
const ordered = {
  total: manifest.total,
  real: manifest.real,
  fictional: manifest.fictional,
  version: manifest.version,
  shards: manifest.shards,
  shardCounts: manifest.shardCounts,
};
await writeFile(
  path.join(DATA, "manifest.json"),
  JSON.stringify(ordered) + "\n"
);
console.log("manifest.json", JSON.stringify(ordered));
