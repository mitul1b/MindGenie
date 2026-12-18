#!/usr/bin/env node
/**
 * MindGenie dataset builder.
 *
 * Builds public/data/people.json: the world's most famous real people,
 * ranked by Wikidata sitelinks (number of Wikipedia language editions),
 * enriched with gender, birth/death year, citizenship, occupations,
 * teams, awards, image filename, English/Bangla names and descriptions.
 *
 * Sources:
 *  - Wikidata Query Service v2 (https://query-next.wikidata.org/sparql), CC0
 *  - Wikidata API (labels/descriptions), CC0
 *  - Images are NOT downloaded; only the Wikimedia Commons filename is
 *    stored and the app loads the image from Commons at guess time.
 *    Each image keeps its own license on Commons.
 *
 * Usage:
 *   node scripts/fetch-people.mjs [--limit 40000] [--out public/data/people.json]
 *
 * Responses are cached in scripts/.cache so re-runs resume instead of
 * re-downloading. Delete that folder to force a fresh fetch.
 */
import { mkdir, readFile, writeFile, access } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const args = process.argv.slice(2);
const getArg = (name, def) => {
  const i = args.indexOf(name);
  return i >= 0 ? args[i + 1] : def;
};
const LIMIT = parseInt(getArg("--limit", "40000"), 10);
const OUT = path.resolve(ROOT, getArg("--out", "public/data/people.json"));
const CACHE = path.join(ROOT, "scripts", ".cache");
const UA = "MindGenieDataset/1.0 (educational guessing-game project; Node fetch script)";
const SPARQL = "https://query-next.wikidata.org/sparql";
const API = "https://www.wikidata.org/w/api.php";
const PREFIX =
  "PREFIX wdt: <http://www.wikidata.org/prop/direct/> " +
  "PREFIX wd: <http://www.wikidata.org/entity/> " +
  "PREFIX wikibase: <http://wikiba.se/ontology#> ";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function cached(name, producer) {
  const file = path.join(CACHE, name);
  try {
    await access(file);
    return JSON.parse(await readFile(file, "utf8"));
  } catch {
    /* not cached */
  }
  const data = await producer();
  await writeFile(file, JSON.stringify(data));
  return data;
}

async function fetchWithRetry(url, options = {}, tries = 3, timeoutMs = 45000) {
  let lastErr;
  for (let attempt = 1; attempt <= tries; attempt++) {
    try {
      const res = await fetch(url, {
        ...options,
        signal: AbortSignal.timeout(timeoutMs),
        headers: { "User-Agent": UA, ...(options.headers || {}) },
      });
      if (res.status === 429) {
        throw new Error(`429 rate limited by ${new URL(url).host} - stopping, try again later`);
      }
      if (res.status >= 500) throw new Error(`HTTP ${res.status}`);
      if (!res.ok) throw new Error(`HTTP ${res.status} for ${url.slice(0, 120)}`);
      return res;
    } catch (err) {
      lastErr = err;
      if (String(err.message).startsWith("429")) throw err;
      if (attempt < tries) await sleep(2000 * attempt);
    }
  }
  throw lastErr;
}

/** Run a SPARQL query, return array of TSV rows (arrays of strings). */
async function sparqlTsv(query) {
  const url = SPARQL + "?" + new URLSearchParams({ query }).toString();
  const res = await fetchWithRetry(
    url,
    { headers: { Accept: "text/tab-separated-values" } },
    2,
    35000
  );
  const text = await res.text();
  return text
    .trim()
    .split("\n")
    .slice(1)
    .filter(Boolean)
    .map((line) => line.split("\t"));
}

const qidOf = (iri) => {
  const m = /Q\d+/.exec(iri || "");
  return m ? m[0] : null;
};
const unquote = (s) => {
  if (!s) return "";
  let v = s.trim();
  if (v.startsWith('"')) {
    const end = v.lastIndexOf('"');
    v = v.slice(1, end > 0 ? end : undefined);
  }
  return v.replace(/\\"/g, '"').replace(/\\n/g, " ").replace(/\\\\/g, "\\");
};

/* ------------------------------------------------------------------ */
/* Occupation -> broad category mapping (our own taxonomy)             */
/* ------------------------------------------------------------------ */
const CATEGORIES = [
  ["footballer", "ফুটবলার"],
  ["cricketer", "ক্রিকেটার"],
  ["athlete / sportsperson", "খেলোয়াড়"],
  ["actor / actress", "অভিনেতা / অভিনেত্রী"],
  ["singer", "গায়ক / গায়িকা"],
  ["musician", "সংগীতশিল্পী"],
  ["composer", "সুরকার"],
  ["film director", "চলচ্চিত্র পরিচালক"],
  ["writer / poet", "লেখক / কবি"],
  ["politician / leader", "রাজনীতিবিদ / নেতা"],
  ["religious figure", "ধর্মীয় ব্যক্তিত্ব"],
  ["scientist", "বিজ্ঞানী"],
  ["mathematician", "গণিতবিদ"],
  ["philosopher", "দার্শনিক"],
  ["painter / artist", "চিত্রশিল্পী / শিল্পী"],
  ["businessperson", "ব্যবসায়ী"],
  ["military person", "সামরিক ব্যক্তি"],
  ["explorer", "অভিযাত্রী"],
  ["inventor / engineer", "উদ্ভাবক / প্রকৌশলী"],
  ["physician / doctor", "চিকিৎসক"],
  ["architect", "স্থপতি"],
  ["journalist", "সাংবাদিক"],
  ["comedian", "কৌতুকশিল্পী"],
  ["model", "মডেল"],
  ["dancer", "নৃত্যশিল্পী"],
  ["astronaut", "নভোচারী"],
  ["royalty / noble", "রাজপরিবার / অভিজাত"],
  ["activist", "সমাজকর্মী / আন্দোলনকারী"],
  ["lawyer / judge", "আইনজীবী / বিচারক"],
  ["teacher / professor", "শিক্ষক / অধ্যাপক"],
  ["historian", "ইতিহাসবিদ"],
  ["economist", "অর্থনীতিবিদ"],
  ["photographer", "আলোকচিত্রী"],
  ["sculptor", "ভাস্কর"],
  ["producer / presenter", "প্রযোজক / উপস্থাপক"],
  ["internet personality", "ইন্টারনেট ব্যক্তিত্ব"],
  ["chef", "রাঁধুনি"],
  ["other notable person", "অন্যান্য বিখ্যাত ব্যক্তি"],
];
const CAT_RULES = [
  [0, /association football|football player|footballer|soccer/i],
  [1, /cricket/i],
  [2, /player|athlete|boxer|wrestler|swimmer|runner|sprinter|gymnast|skier|skater|cyclist|golfer|tennis|basketball|baseball|rugby|hockey|volleyball|badminton|table tennis|weightlifter|judoka|fencer|rower|driver|racing|martial|chess|coach|referee|sport/i],
  [3, /actor|actress|film actor|television actor|voice actor|child actor/i],
  [4, /singer|vocalist|rapper|singer-songwriter/i],
  [6, /composer|songwriter|lyricist/i],
  [5, /musician|guitarist|pianist|violinist|drummer|bassist|cellist|flutist|trumpeter|saxophonist|conductor|disc jockey|record producer|organist|harpist|clarinetist/i],
  [7, /film director|television director|director|filmmaker|screenwriter/i],
  [8, /writer|poet|novelist|author|playwright|essayist|dramatist|screenwriter|biographer|translator|comic|mangaka|librettist/i],
  [9, /politician|president|prime minister|minister|senator|governor|mayor|diplomat|statesman|chancellor|member of parliament|deputy|ambassador|revolutionary/i],
  [10, /priest|bishop|pope|imam|rabbi|monk|nun|theologian|missionary|saint|pastor|religious|cleric|cardinal|archbishop|prophet|guru|lama|ayatollah/i],
  [12, /mathematician|statistician/i],
  [11, /physicist|chemist|biologist|astronomer|scientist|geologist|botanist|zoologist|ecologist|geneticist|biochemist|astrophysicist|paleontologist|anthropologist|archaeologist|linguist|sociologist|psychologist|computer scientist|neuroscientist|microbiologist|ornithologist|entomologist|meteorologist|oceanographer|geographer/i],
  [13, /philosopher|thinker/i],
  [14, /painter|artist|illustrator|printmaker|draftsperson|cartoonist|animator|graphic designer|fashion designer|designer/i],
  [15, /business|entrepreneur|industrialist|banker|merchant|investor|financier|chief executive/i],
  [16, /military|officer|soldier|general|admiral|warrior|knight|samurai|mercenary|commander/i],
  [17, /explorer|traveler|traveller|navigator|mountaineer|adventurer/i],
  [18, /inventor|engineer|programmer|developer|technician|aviator|pilot/i],
  [19, /physician|doctor|surgeon|nurse|psychiatrist|dentist|pharmacist|veterinarian/i],
  [20, /architect|urban planner/i],
  [21, /journalist|reporter|editor|columnist|broadcaster|news presenter/i],
  [22, /comedian|humorist|satirist/i],
  [23, /model|beauty pageant/i],
  [24, /dancer|choreographer|ballerina/i],
  [25, /astronaut|cosmonaut/i],
  [26, /king|queen|prince|princess|emperor|empress|monarch|noble|aristocrat|duke|duchess|count|baron|tsar|sultan|pharaoh|consort|heir/i],
  [27, /activist|humanitarian|philanthropist|feminist|abolitionist|suffragist/i],
  [28, /lawyer|judge|jurist|prosecutor|attorney/i],
  [29, /teacher|professor|educator|academic|scholar|lecturer|schoolteacher/i],
  [30, /historian/i],
  [31, /economist/i],
  [32, /photographer/i],
  [33, /sculptor/i],
  [34, /producer|presenter|television host|radio host|talk show/i],
  [35, /youtuber|streamer|internet personality|influencer|blogger|vlogger|tiktoker/i],
  [36, /chef|cook/i],
];
function categoryOf(occupationLabelEn) {
  for (const [cat, re] of CAT_RULES) if (re.test(occupationLabelEn)) return cat;
  return CATEGORIES.length - 1;
}

/* ------------------------------------------------------------------ */
/* Fetch steps                                                         */
/* ------------------------------------------------------------------ */

// Entity-valued properties we keep. Key = short tag type used in output.
const ENTITY_PROPS = {
  P27: "citizenship",
  P106: "occupation",
  P54: "team",
  P641: "sport",
  P413: "playingPosition",
  P39: "office",
  P101: "field",
  P136: "genre",
  P1303: "instrument",
  P166: "award",
  P102: "party",
  P69: "education",
  P108: "employer",
  P463: "memberOf",
  P19: "birthplace",
  P21: "gender",
};
const SCALAR_PROPS = ["P569", "P570", "P18"]; // birth, death, image

async function fetchTopPeople() {
  return cached(`top-${LIMIT}.json`, async () => {
    const rows = await sparqlTsv(
      PREFIX +
        `SELECT ?p ?s WHERE { ?p wdt:P31 wd:Q5; wikibase:sitelinks ?s. ` +
        `FILTER(?s >= 25) } ORDER BY DESC(?s) ?p LIMIT ${LIMIT + 3000}`
    );
    return rows.map(([p, s]) => ({ qid: qidOf(p), fame: parseInt(s, 10) }));
  });
}

async function fetchClaims(qids) {
  const chunks = [];
  for (let i = 0; i < qids.length; i += 100) chunks.push(qids.slice(i, i + 100));
  const all = [];
  let doneChunks = 0;
  const CONCURRENCY = 1;
  for (let start = 0; start < chunks.length; start += CONCURRENCY) {
    const batch = chunks.slice(start, start + CONCURRENCY);
    const batchRows = await Promise.all(batch.map(async (chunk) => {
    const rows = await cached(`claims-${chunk[0]}-${chunk.length}-${LIMIT}.json`, async () => {
      const values = chunk.map((q) => `e:${q}`).join(" ");
      const unions = [
        ...Object.keys(ENTITY_PROPS),
        ...SCALAR_PROPS,
      ]
        .map((p) => `{ ?p w:${p} ?v. BIND(${p.slice(1)} AS ?prop) }`)
        .join(" UNION ");
      const runQuery = (qids) => {
        const vals = qids.map((q) => `e:${q}`).join(" ");
        return sparqlTsv(
          "PREFIX w: <http://www.wikidata.org/prop/direct/> PREFIX e: <http://www.wikidata.org/entity/> " +
            `SELECT ?p ?prop ?v WHERE { VALUES ?p { ${vals} } ${unions} }`
        );
      };
      const runSplit = async (qids) => {
        try {
          return await runQuery(qids);
        } catch (err) {
          if (qids.length <= 10) throw err;
          console.log(`  chunk of ${qids.length} failed (${err.message}), splitting...`);
          await sleep(3000);
          const mid = Math.floor(qids.length / 2);
          const a = await runSplit(qids.slice(0, mid));
          const b = await runSplit(qids.slice(mid));
          return [...a, ...b];
        }
      };
      return runSplit(chunk);
    });
    return rows;
    }));
    for (const rows of batchRows) all.push(...rows);
    doneChunks += batch.length;
    if (doneChunks % 30 < CONCURRENCY) console.log(`claims chunk ${doneChunks}/${chunks.length}`);
    await sleep(2000);
  }
  return all;
}

/** Labels + descriptions (en/bn) for many QIDs via the Wikidata API. */
async function fetchLabels(qids, tag) {
  const out = {};
  const chunks = [];
  for (let i = 0; i < qids.length; i += 50) chunks.push(qids.slice(i, i + 50));
  let done = 0;
  const CONCURRENCY = 1;
  for (let i = 0; i < chunks.length; i += CONCURRENCY) {
    const batch = chunks.slice(i, i + CONCURRENCY);
    const results = await Promise.all(
      batch.map((chunk) =>
        cached(`labels-${tag}-${chunk[0]}-${chunk.length}.json`, async () => {
          const params = new URLSearchParams({
            action: "wbgetentities",
            ids: chunk.join("|"),
            props: "labels|descriptions",
            languages: "en|bn",
            format: "json",
          });
          const res = await fetchWithRetry(`${API}?${params}`);
          const data = await res.json();
          const slim = {};
          for (const [qid, e] of Object.entries(data.entities || {})) {
            slim[qid] = {
              en: e.labels?.en?.value || "",
              bn: e.labels?.bn?.value || "",
              descEn: e.descriptions?.en?.value || "",
              descBn: e.descriptions?.bn?.value || "",
            };
          }
          return slim;
        })
      )
    );
    for (const r of results) Object.assign(out, r);
    done += batch.length;
    if (done % 60 === 0) console.log(`labels ${tag}: ${done}/${chunks.length} batches`);
    await sleep(800);
  }
  return out;
}

/** For country/birthplace QIDs: continent (P30) and country (P17). */
async function fetchPlaceInfo(qids) {
  const info = {};
  const chunks = [];
  for (let i = 0; i < qids.length; i += 100) chunks.push(qids.slice(i, i + 100));
  for (const chunk of chunks) {
    const rows = await cached(`place-${chunk[0]}-${chunk.length}.json`, async () => {
      const values = chunk.map((q) => `e:${q}`).join(" ");
      return sparqlTsv(
        "PREFIX w: <http://www.wikidata.org/prop/direct/> PREFIX e: <http://www.wikidata.org/entity/> " +
          `SELECT ?e ?prop ?v WHERE { VALUES ?e { ${values} } ` +
          `{ ?e w:P30 ?v. BIND(30 AS ?prop) } UNION { ?e w:P17 ?v. BIND(17 AS ?prop) } }`
      );
    });
    for (const [e, prop, v] of rows) {
      const qid = qidOf(e);
      info[qid] = info[qid] || {};
      const key = unquote(prop).replace(/^P/, "") === "30" ? "continent" : "country";
      if (!info[qid][key]) info[qid][key] = qidOf(v);
    }
    await sleep(250);
  }
  return info;
}

const yearOf = (dateStr) => {
  const m = /^(-?\d{1,6})-/.exec(unquote(dateStr));
  return m ? parseInt(m[1], 10) : null;
};

async function main() {
  await mkdir(CACHE, { recursive: true });
  await mkdir(path.dirname(OUT), { recursive: true });

  console.log("1/5 top people by sitelinks...");
  const top = await fetchTopPeople();
  console.log(`   candidates: ${top.length}, fame range ${top[0].fame}..${top[top.length - 1].fame}`);
  const qids = top.map((t) => t.qid);

  console.log("2/5 claims...");
  const claimRows = await fetchClaims(qids);
  console.log(`   claim rows: ${claimRows.length}`);

  const people = new Map();
  for (const t of top) {
    people.set(t.qid, {
      qid: t.qid,
      fame: t.fame,
      gender: 0,
      birth: null,
      death: null,
      image: "",
      citizenship: new Set(),
      occupation: new Set(),
      birthplace: new Set(),
      tags: {}, // type -> Set of QIDs
    });
  }
  const valueQids = new Set();
  for (const [p, propRaw, v] of claimRows) {
    const person = people.get(qidOf(p));
    if (!person) continue;
    const prop = "P" + unquote(propRaw).replace(/^P/, "");
    if (prop === "P569") person.birth = person.birth ?? yearOf(v);
    else if (prop === "P570") person.death = person.death ?? yearOf(v);
    else if (prop === "P18") {
      if (!person.image) {
        const url = unquote(v);
        person.image = decodeURIComponent(url.split("/Special:FilePath/")[1] || "");
      }
    } else {
      const vq = qidOf(v);
      if (!vq) continue;
      const type = ENTITY_PROPS[prop];
      if (!type) continue;
      if (type === "gender") {
        person.gender = vq === "Q6581097" ? 1 : vq === "Q6581072" ? 2 : 3;
      } else if (type === "citizenship") {
        person.citizenship.add(vq);
        valueQids.add(vq);
      } else if (type === "occupation") {
        person.occupation.add(vq);
        valueQids.add(vq);
      } else if (type === "birthplace") {
        person.birthplace.add(vq);
        valueQids.add(vq);
      } else {
        (person.tags[type] = person.tags[type] || new Set()).add(vq);
        valueQids.add(vq);
      }
    }
  }

  console.log("3/5 place info (continent / birth country)...");
  const placeQids = new Set();
  for (const person of people.values()) {
    for (const q of person.citizenship) placeQids.add(q);
    for (const q of person.birthplace) placeQids.add(q);
  }
  const placeInfo = await fetchPlaceInfo([...placeQids]);
  const extraLabelQids = new Set();
  for (const info of Object.values(placeInfo)) {
    if (info.continent) extraLabelQids.add(info.continent);
    if (info.country) {
      extraLabelQids.add(info.country);
      valueQids.add(info.country);
    }
  }
  // Birth countries may themselves need continent info.
  const birthCountries = new Set(
    [...people.values()].flatMap((p) =>
      [...p.birthplace].map((b) => placeInfo[b]?.country).filter(Boolean)
    )
  );
  const missingContinent = [...birthCountries].filter((c) => !placeInfo[c]?.continent);
  if (missingContinent.length) {
    Object.assign(placeInfo, await fetchPlaceInfo(missingContinent));
    for (const c of missingContinent)
      if (placeInfo[c]?.continent) extraLabelQids.add(placeInfo[c].continent);
  }

  console.log("4/5 labels (people + values)...");
  const peopleLabels = await fetchLabels(qids, "people");
  const valueLabels = await fetchLabels([...valueQids, ...extraLabelQids], "values");

  console.log("5/5 assembling...");
  // Dictionaries
  const continentDict = [];
  const continentIndex = new Map();
  const continentIdx = (qid) => {
    if (!qid) return -1;
    if (!continentIndex.has(qid)) {
      const l = valueLabels[qid] || {};
      continentIndex.set(qid, continentDict.length);
      continentDict.push([l.en || qid, l.bn || ""]);
    }
    return continentIndex.get(qid);
  };
  const countryDict = [];
  const countryIndex = new Map();
  const countryIdx = (qid) => {
    if (!countryIndex.has(qid)) {
      const l = valueLabels[qid] || {};
      countryIndex.set(qid, countryDict.length);
      countryDict.push([l.en || qid, l.bn || "", continentIdx(placeInfo[qid]?.continent)]);
    }
    return countryIndex.get(qid);
  };
  const occupationDict = [];
  const occupationIndex = new Map();
  const occupationIdx = (qid) => {
    if (!occupationIndex.has(qid)) {
      const l = valueLabels[qid] || {};
      occupationIndex.set(qid, occupationDict.length);
      occupationDict.push([l.en || qid, l.bn || "", categoryOf(l.en || "")]);
    }
    return occupationIndex.get(qid);
  };
  const TAG_TYPES = [
    "team", "sport", "playingPosition", "office", "field", "genre",
    "instrument", "award", "party", "education", "employer", "memberOf",
  ];
  const tagDict = [];
  const tagIndex = new Map();
  const tagIdx = (type, qid) => {
    const key = `${type}:${qid}`;
    if (!tagIndex.has(key)) {
      const l = valueLabels[qid] || {};
      if (!l.en) return -1;
      tagIndex.set(key, tagDict.length);
      tagDict.push([TAG_TYPES.indexOf(type), l.en, l.bn || ""]);
    }
    return tagIndex.get(key);
  };

  const truncate = (s, n) => (s && s.length > n ? s.slice(0, n - 1) + "…" : s || "");
  const outPeople = [];
  const seen = new Set();
  for (const t of top) {
    if (outPeople.length >= LIMIT) break;
    if (seen.has(t.qid)) continue;
    const person = people.get(t.qid);
    const labels = peopleLabels[t.qid] || {};
    if (!labels.en) continue; // need an English name
    if (person.occupation.size === 0 && !labels.descEn) continue; // too thin
    seen.add(t.qid);

    const occupations = [...person.occupation].map(occupationIdx);
    const categories = [...new Set(occupations.map((i) => occupationDict[i][2]))];
    const countries = [...person.citizenship].map(countryIdx);
    const birthCountriesIdx = [
      ...new Set(
        [...person.birthplace]
          .map((b) => placeInfo[b]?.country)
          .filter(Boolean)
          .map(countryIdx)
      ),
    ];
    const tags = [];
    for (const [type, set] of Object.entries(person.tags)) {
      for (const q of set) {
        const i = tagIdx(type, q);
        if (i >= 0) tags.push(i);
      }
    }
    outPeople.push([
      t.qid,
      labels.en,
      labels.bn || "",
      truncate(labels.descEn, 140),
      truncate(labels.descBn, 140),
      person.gender,
      person.birth,
      person.death,
      person.fame,
      person.image,
      countries,
      birthCountriesIdx,
      occupations,
      categories,
      tags,
    ]);
  }

  const pct = (n) => Math.round((n / outPeople.length) * 1000) / 10;
  const coverage = {
    total: outPeople.length,
    withImage: pct(outPeople.filter((p) => p[9]).length),
    withBanglaName: pct(outPeople.filter((p) => p[2]).length),
    withGender: pct(outPeople.filter((p) => p[5] > 0).length),
    withBirthYear: pct(outPeople.filter((p) => p[6] != null).length),
    withCountry: pct(outPeople.filter((p) => p[10].length || p[11].length).length),
    withOccupation: pct(outPeople.filter((p) => p[12].length).length),
    alive: pct(outPeople.filter((p) => p[7] == null).length),
  };

  const data = {
    meta: {
      generatedAt: new Date().toISOString(),
      source:
        "Wikidata (CC0), ranked by sitelinks; images via Wikimedia Commons (each image keeps its own license)",
      count: outPeople.length,
      coverage,
      // people row schema:
      schema:
        "[qid, nameEn, nameBn, descEn, descBn, gender(0=?,1=male,2=female,3=other), birthYear, deathYear, fame(sitelinks), imageFilename, countryIdx[], birthCountryIdx[], occupationIdx[], categoryIdx[], tagIdx[]]",
    },
    categories: CATEGORIES,
    continents: continentDict,
    countries: countryDict,
    occupations: occupationDict,
    tagTypes: TAG_TYPES,
    tags: tagDict,
    people: outPeople,
  };
  await writeFile(OUT, JSON.stringify(data));
  console.log(`Wrote ${OUT}`);
  console.log(JSON.stringify(coverage, null, 2));
  console.log(
    `dictionaries: countries=${countryDict.length} occupations=${occupationDict.length} tags=${tagDict.length} continents=${continentDict.length}`
  );
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
