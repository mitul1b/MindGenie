/**
 * MindGenie guessing engine (pure JS, no dependencies).
 *
 * Model: Bayesian candidate probabilities with a fame prior, dynamic
 * question selection by expected information gain (binary entropy of the
 * yes-mass), and soft likelihoods for the 5 answers so one wrong answer
 * or one missing data point does not kill the true character.
 *
 * v3/v4: two pools — real people (125,000 in v4) and fictional
 * characters (75,000 in v4). The first question ("real or fictional?") is asked by the
 * UI and selects the pool; "don't know" plays the mixed pool.
 * Dictionary-backed attribute values are namespaced by pool
 * ("country:r12", "series:f34") so both dictionaries can coexist.
 *
 * v3.1: category-tree branch locks. A definite "yes" keeps every later
 * question inside that branch (Naruto yes -> no DC/other series, USA
 * yes -> no Asia/Europe, anime yes -> only anime series); a definite
 * "no" removes the whole branch (sports no -> no footballer/team,
 * Asia no -> no Asian country, Naruto no -> no Shippuden/Boruto).
 * "Probably yes/no" and "don't know" stay soft and lock nothing.
 * Locks are derived from the answer history, so undo removes them.
 */

export const ANSWERS = ["yes", "probablyYes", "dontKnow", "probablyNo", "no"];

// Likelihood of each answer given the character truly matches / does not.
const LIKELIHOOD = {
  yes: [0.97, 0.03],
  probablyYes: [0.72, 0.42],
  dontKnow: [1, 1],
  probablyNo: [0.42, 0.72],
  no: [0.03, 0.97],
};

const KIND_WEIGHT = {
  gender: 1.08,
  alive: 1.08,
  // Birth/debut-year questions are deliberately down-weighted:
  // users rarely know exact years, and v1 asked them far too often.
  bornBefore: 0.42,
  era: 0.5,
  debutEra: 0.5,
  domain: 1.15,
  continent: 1.12,
  country: 1.12,
  category: 1.22,
  occupation: 1.05,
  team: 1.15,
  sport: 1.16,
  playingPosition: 1.0,
  office: 1.0,
  field: 1.06,
  genre: 1.06,
  instrument: 1.06,
  award: 0.58,
  party: 0.96,
  education: 0.42,
  employer: 0.42,
  memberOf: 0.6,
  movement: 0.92,
  religion: 0.9,
  // Fictional-character kinds
  medium: 1.3,
  series: 1.25,
  universe: 1.15,
  species: 1.08,
  role: 1.12,
  ability: 0.95,
  creator: 0.7,
  work: 1.05,
  combo: 1.0,
  eponymous: 1.25,
};

// Asking the same kind of question again and again feels repetitive,
// so each repeat of a kind is penalised (factor^timesAlreadyAsked).
const REPEAT_PENALTY = {
  bornBefore: 0.3,
  era: 0.3,
  debutEra: 0.3,
  continent: 0.72,
  country: 0.68,
  domain: 0.68,
  category: 0.9,
  occupation: 0.68,
  team: 0.6,
  sport: 0.6,
  playingPosition: 0.6,
  office: 0.65,
  field: 0.7,
  genre: 0.55,
  instrument: 0.65,
  award: 0.45,
  party: 0.6,
  education: 0.42,
  employer: 0.5,
  memberOf: 0.55,
  movement: 0.6,
  religion: 0.5,
  medium: 0.85,
  series: 0.78,
  universe: 0.72,
  species: 0.65,
  role: 0.5,
  ability: 0.65,
  creator: 0.55,
};

// Obscure kinds a human rarely knows: hard caps per game so the
// genie never asks university after university (Jaya Ahsan trace).
const KIND_MAX = {
  education: 1, employer: 1, memberOf: 1, party: 1, religion: 1,
  movement: 1, award: 2, creator: 2, instrument: 2, field: 2,
  genre: 3, occupation: 6, series: 6, work: 3, combo: 2,
};

// Birth/debut-family questions are capped per game and never asked
// back-to-back or among the opening questions.
export const BIRTH_KINDS = new Set(["bornBefore", "era", "decade", "debutEra"]);
const MAX_BIRTH_QUESTIONS = 2;
const NO_BIRTH_BEFORE_QUESTION = 5; // first 5 questions are never birth/debut

const BORN_BEFORE_YEARS = [1500, 1800, 1900, 1950, 1980];

// Broad domains derived from the real-pool category dictionary indices
// (see CATEGORIES in scripts/fetch-people-v2.py).
const CATEGORY_DOMAIN = {
  0: "sports", 1: "sports", 2: "sports",
  3: "entertainment", 4: "entertainment", 5: "entertainment",
  6: "entertainment", 7: "entertainment", 22: "entertainment",
  23: "entertainment", 24: "entertainment", 34: "entertainment",
  35: "entertainment",
  8: "arts", 14: "arts", 32: "arts", 33: "arts",
  9: "politics", 16: "politics", 26: "politics",
  10: "religion",
  11: "science", 12: "science", 18: "science", 25: "science",
  13: "humanities", 30: "humanities",
  15: "business",
  17: "exploration",
  19: "medicine",
  20: "arts",
  21: "media",
  27: "activism", 28: "activism",
  29: "education", 31: "education",
  36: "food",
};

// --- v3.1 branch locks -------------------------------------------------
// Structural kinds partition the pool: a definite answer is a hard
// branch decision, so contradictory candidates are almost eliminated
// (small epsilon remains for data errors / missing tags).
const STRUCTURAL_KINDS = new Set([
  "gender", "alive", "bornBefore", "era", "debutEra", "continent",
  "country", "medium", "series", "universe", "domain", "category",
  "species",
]);
// Kinds where a definite "yes" locks out every other value of the kind.
const SINGLE_VALUE_LOCK_KINDS = new Set([
  "gender", "alive", "era", "debutEra", "continent", "country",
  "medium", "universe", "domain", "category", "species",
  "sport", "playingPosition", "team", "office", "party", "education",
  "employer", "memberOf", "award", "instrument", "field", "genre",
  "movement", "religion", "creator", "role", "ability",
]);
// Tag kinds that belong (almost) exclusively to one real-pool domain.
// A domain/category "yes" blocks tag questions from other domains, and
// a domain "no" blocks its own tag kinds entirely.
const DOMAIN_EXCLUSIVE_TAG_KINDS = {
  sports: ["team", "sport", "playingPosition"],
  entertainment: ["instrument"],
  politics: ["office", "party"],
  religion: ["religion"],
};
const TAG_KIND_DOMAINS = {
  team: ["sports"], sport: ["sports"], playingPosition: ["sports"],
  office: ["politics"], party: ["politics", "activism"],
  instrument: ["entertainment"], religion: ["religion"],
  genre: ["entertainment", "arts"],
  field: ["science", "humanities", "arts", "medicine", "education"],
  movement: ["arts", "humanities", "activism", "politics"],
};
// Kinds that are implied by a confirmed branch when (almost) every
// member of the branch has them: asking them again is redundant
// (Naruto yes -> creator Kishimoto / genre / universe / medium).
const IMPLIED_KINDS = new Set([
  "medium", "universe", "continent", "domain", "category", "country",
  "creator", "genre", "species", "occupation", "role", "field",
  "sport", "series",
]);
// Parent kinds are never "children" of a denied branch: USA no must
// not block the North America question, Naruto no must not block the
// anime-medium question, footballer no must not block sports domain.
// Category hierarchy inside the flat category dictionary: a parent
// category "yes" still allows its child categories (athlete ->
// footballer/cricketer), a parent "no" removes the children too.
const CATEGORY_CHILDREN = {
  2: [0, 1], // athlete / sportsperson -> footballer, cricketer
  5: [4, 6], // musician -> singer, composer
  11: [12, 19], // scientist -> mathematician, physician
  14: [32, 33], // painter / artist -> photographer, sculptor
};
// Cross-cutting attributes a person can hold inside any branch
// (a cricketer can be an MP, an actor can win awards / study
// somewhere). The generic outside-branch check must not block these;
// the child-of-denied check still applies (USA no -> no US senator).
const CROSS_CUTTING_KINDS = new Set([
  "office", "party", "education", "employer", "memberOf", "award",
  "religion", "movement", "ability",
]);
const PARENT_KINDS = {
  country: ["continent"],
  category: ["domain"],
  occupation: ["category", "domain"],
  series: ["medium", "universe"],
  team: ["sport", "domain"],
  sport: ["domain"],
  playingPosition: ["sport", "domain"],
};

function eraOf(birth) {
  return birth < 1500 ? "ancientMedieval"
    : birth < 1800 ? "earlyModern"
    : birth < 1900 ? "1800s"
    : birth < 1950 ? "1900to1949"
    : birth < 1980 ? "1950to1979"
    : birth < 2000 ? "1980to1999"
    : "2000s";
}

function debutEraOf(year) {
  return year < 1900 ? "before1900"
    : year < 1950 ? "1900to1949"
    : year < 1980 ? "1950to1979"
    : year < 2000 ? "1980to1999"
    : year < 2010 ? "2000s"
    : year < 2020 ? "2010s"
    : "2020s";
}


// v5 hand-written overlay for famous Bangladeshis whose Wikidata
// attributes are too sparse to separate them from same-branch rivals
// (Mehazabien vs other TV actresses). Broad, well-known facts only:
// main medium (TV drama / film) and singer type, plus a fame floor so
// the prior does not bury locally-famous names under obscure ones.
const BD_OVERLAY = {
  "Mehazabien Chowdhury": ["tvDrama"],
  "Safa Kabir": ["tvDrama"],
  "Tanjin Tisha": ["tvDrama"],
  "Afran Nisho": ["tvDrama", "webSeries"],
  "Mosharraf Karim": ["tvDrama"],
  "Chanchal Chowdhury": ["tvDrama", "filmMain"],
  "Ziaul Faruq Apurba": ["tvDrama"],
  "Nusrat Imrose Tisha": ["filmMain", "tvDrama"],
  "Bidya Sinha Saha Mim": ["filmMain", "tvDrama"],
  "Pori Moni": ["filmMain"],
  "Apu Biswas": ["filmMain"],
  "Mahiya Mahi": ["filmMain"],
  "Shakib Khan": ["filmMain"],
  "Arifin Shuvoo": ["filmMain"],
  "Siam Ahmed": ["filmMain", "tvDrama"],
  "Ferdous Ahmed": ["filmMain"],
  "Riaz": ["filmMain"],
  "Shabnur": ["filmMain"],
  "Moushumi": ["filmMain"],
  "Mamnun Hasan Emon": ["filmMain", "tvDrama"],
  "Jaya Ahsan": ["filmMain"],
  "Sabina Yasmin": ["playback"],
  "Runa Laila": ["playback"],
  "Momtaz Begum": ["folk"],
  "James": ["rock"],
  "Ayub Bachchu": ["rock"],
};

function countOccupations(rows) {
  const occupationCounts = new Map();
  for (const row of rows) {
    for (const o of row[12] || []) {
      occupationCounts.set(o, (occupationCounts.get(o) || 0) + 1);
    }
  }
  return occupationCounts;
}

function prepareReal(data, offset, rows = data.people, start = 0, occupationCounts = null) {
  occupationCounts = occupationCounts || countOccupations(data.people);
  return rows.map((row, j) => {
    const i = start + j;
    const [
      qid, nameEn, nameBn, descEn, descBn, gender, birth, death, fame,
      image, countries, birthCountries, occupations, categories, tags,
      alias,
    ] = row;
    const attrs = new Set();
    const kindsPresent = new Set();
    const add = (kind, value) => {
      attrs.add(`${kind}:${value}`);
      kindsPresent.add(kind);
    };

    if (gender === 1) add("gender", "male");
    else if (gender === 2) add("gender", "female");
    if (death != null) add("alive", "no");
    else if (birth != null && birth > 1900) add("alive", "yes");
    // Very old birth + no death date: almost certainly not alive.
    else if (birth != null && birth <= 1900) add("alive", "no");

    if (birth != null) {
      for (const y of BORN_BEFORE_YEARS) {
        if (birth < y) add("bornBefore", y);
      }
      kindsPresent.add("bornBefore");
      add("era", eraOf(birth));
    }

    const allCountries = [...new Set([...(countries || []), ...(birthCountries || [])])];
    for (const c of allCountries) {
      add("country", `r${c}`);
      const continent = data.countries[c]?.[2];
      if (continent != null && continent >= 0) add("continent", continent);
    }
    for (const c of categories || []) {
      add("category", `r${c}`);
      const domain = CATEGORY_DOMAIN[c];
      if (domain) add("domain", domain);
    }
    for (const o of occupations || []) {
      // Very common occupations duplicate the category question.
      if ((occupationCounts.get(o) || 0) <= 2500) add("occupation", `r${o}`);
      else kindsPresent.add("occupation");
    }
    for (const t of tags || []) {
      const type = data.tagTypes[data.tags[t][0]];
      add(type, `r${t}`);
    }
    // v4 data repair: some rows carry a wrong/flat category while the
    // occupation, sport tag or description says otherwise (Rohit
    // Sharma filed as politician, Minar Rahman with no singer
    // occupation). Derive the obvious category so branch locks and
    // category questions point the right way.
    const occLabels = (occupations || []).map((o) =>
      (data.occupations[o]?.[0] || "").toLowerCase()
    );
    const tagLabels = (tags || []).map((t) =>
      (data.tags[t]?.[1] || "").toLowerCase()
    );
    const desc = (descEn || "").toLowerCase();
    const derived = [];
    if (occLabels.some((o) => o.includes("cricketer")) || tagLabels.includes("cricket")) derived.push(1);
    if (occLabels.some((o) => o.includes("footballer") || o.includes("soccer"))) derived.push(0);
    if (occLabels.some((o) => o === "singer" || o.includes("singer-songwriter")) || /\bsinger\b/.test(desc)) derived.push(4);
    if (occLabels.some((o) => o.includes("actor") || o.includes("actress"))) derived.push(3);
    if (occLabels.some((o) => o.includes("composer"))) derived.push(6);
    if (occLabels.some((o) => o.includes("writer") || o.includes("poet") || o.includes("novelist"))) derived.push(8);
    // Occupation combinations distinguish same-branch rivals
    // (Jaya Ahsan: film+TV+producer vs Pori Moni: film only).
    const has = (frag) => occLabels.some((o) => o.includes(frag));
    if (has("film actor") && has("television actor")) add("combo", "filmTv");
    if ((has("actor") || has("actress")) && has("producer")) add("combo", "actorProducer");
    if ((has("actor") || has("actress")) && has("model")) add("combo", "actorModel");
    if ((has("actor") || has("actress")) && has("singer")) add("combo", "actorSinger");
    if (has("singer") && has("composer")) add("combo", "singerComposer");
    if (has("writer") && has("director")) add("combo", "writerDirector");
    kindsPresent.add("combo");
    for (const c of derived) {
      if (!attrs.has(`category:r${c}`)) {
        add("category", `r${c}`);
        const domain = CATEGORY_DOMAIN[c];
        if (domain) add("domain", domain);
      }
    }

    const overlay = BD_OVERLAY[nameEn];
    if (overlay) {
      for (const v of overlay) add("combo", v);
    }
    return {
      index: offset + i, qid, nameEn, nameBn, descEn, descBn, gender,
      birth, death, fame: overlay ? Math.max(fame || 0, 85) : fame,
      image, alias: alias || "", pool: "real", medium: null,
      countries: allCountries, occupations, categories, tags,
      attrs, kindsPresent,
    };
  });
}

function prepareFictional(data, offset, rows = data.characters, start = 0) {
  return rows.map((row, j) => {
    const i = start + j;
    const [
      qid, nameEn, nameBn, descEn, descBn, gender, debut, fame,
      image, medium, tags, alias,
    ] = row;
    const attrs = new Set();
    const kindsPresent = new Set();
    const add = (kind, value) => {
      attrs.add(`${kind}:${value}`);
      kindsPresent.add(kind);
    };

    if (gender === 1) add("gender", "male");
    else if (gender === 2) add("gender", "female");
    if (medium != null && medium >= 0) add("medium", medium);
    if (debut != null) add("debutEra", debutEraOf(debut));
    for (const t of tags || []) {
      const type = data.tagTypes[data.tags[t][0]];
      add(type, `f${t}`);
    }
    // v4: eponymous characters (Doraemon, Shrek, Barbie...) — a very
    // human-knowable, highly discriminating question.
    const norm = (x) =>
      String(x || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
    const myName = norm(nameEn).replace(/^the /, "");
    for (const t of tags || []) {
      if (data.tagTypes[data.tags[t][0]] !== "series") continue;
      const series = norm(data.tags[t][1]);
      if (series === myName || series.startsWith(myName + " ")) {
        add("eponymous", "yes");
        break;
      }
    }
    kindsPresent.add("eponymous");

    return {
      index: offset + i, qid, nameEn, nameBn, descEn, descBn, gender,
      birth: debut, death: null, fame, image, alias: alias || "", pool: "fictional",
      medium, countries: [], occupations: [], categories: [], tags,
      attrs, kindsPresent,
    };
  });
}

/**
 * Expand the compact dataset(s) into person objects with attribute sets.
 * Accepts { real, fictional } (either may be null) or a single v2-style
 * real dataset for backwards compatibility.
 */
export function prepareData(input) {
  const real = input?.people ? input : input?.real || null;
  const fictional = input?.characters ? input : input?.fictional || null;
  let people = [];
  if (real) people = people.concat(prepareReal(real, 0));
  if (fictional) {
    people = people.concat(prepareFictional(fictional, people.length));
  }
  // Inverted index: attribute key -> person indices
  const index = new Map();
  for (const person of people) {
    for (const key of person.attrs) {
      let list = index.get(key);
      if (!list) index.set(key, (list = []));
      list.push(person.index);
    }
  }

  const meta = createMeta(real, fictional);
  if (fictional) {
    for (const person of people) addSeriesInfo(meta, fictional, person);
    finalizeSeriesInfo(meta);
  }
  return { data: { real, fictional }, people, index, meta };
}

function createMeta(real, fictional) {
  // Metadata for v3.1 branch locks / cross-kind implications.
  return {
    countryContinent: real ? real.countries.map((c) => c[2]) : [],
    categoryDomain: real
      ? real.categories.map((_, i) => CATEGORY_DOMAIN[i] || null)
      : [],
    occupationCategory: real ? real.occupations.map((o) => o[2]) : [],
    seriesInfo: new Map(),
    overlapCache: new Map(),
    franchiseCache: new Map(),
  };
}

function addSeriesInfo(meta, fictional, person) {
  if (person.pool !== "fictional") return;
  const seriesKeys = [];
  const universeKeys = [];
  for (const key of person.attrs) {
    if (key.startsWith("series:")) seriesKeys.push(key);
    else if (key.startsWith("universe:")) universeKeys.push(key);
  }
  for (const key of seriesKeys) {
    let info = meta.seriesInfo.get(key);
    if (!info) {
      const idx = Number(key.slice("series:f".length));
      const label = fictional.tags[idx]?.[1] || "";
      info = {
        label,
        tokens: seriesTokens(label),
        size: 0,
        mediumCounts: new Map(),
        universeCounts: new Map(),
        dominantMedium: null,
      };
      meta.seriesInfo.set(key, info);
    }
    info.size++;
    if (person.medium != null && person.medium >= 0) {
      info.mediumCounts.set(
        person.medium,
        (info.mediumCounts.get(person.medium) || 0) + 1
      );
    }
    for (const u of universeKeys) {
      info.universeCounts.set(u, (info.universeCounts.get(u) || 0) + 1);
    }
  }
}

function finalizeSeriesInfo(meta) {
  for (const info of meta.seriesInfo.values()) {
    let best = null;
    let bestCount = -1;
    for (const [medium, count] of info.mediumCounts) {
      if (count > bestCount) {
        best = medium;
        bestCount = count;
      }
    }
    info.dominantMedium = best;
  }
}

const yieldToUI = () =>
  new Promise((resolve) => {
    if (typeof globalThis.scheduler?.yield === "function") {
      globalThis.scheduler.yield().then(resolve, resolve);
    } else {
      setTimeout(resolve, 0);
    }
  });

/**
 * prepareData() without freezing a phone: row expansion, the inverted
 * index and series metadata are built in chunks, yielding to the UI
 * between chunks. onProgress(fraction 0..1) is called as work advances.
 * The result is identical to prepareData() on the same input.
 */
export async function prepareDataAsync(input, onProgress = null) {
  const real = input?.people ? input : input?.real || null;
  const fictional = input?.characters ? input : input?.fictional || null;
  const CHUNK = 6000;
  const totalRows =
    (real?.people.length || 0) + (fictional?.characters.length || 0);
  let doneRows = 0;
  const report = (frac) => onProgress && onProgress(Math.min(1, frac));
  const people = [];

  if (real) {
    const occupationCounts = countOccupations(real.people);
    for (let start = 0; start < real.people.length; start += CHUNK) {
      const rows = real.people.slice(start, start + CHUNK);
      people.push(
        ...prepareReal(real, 0, rows, start, occupationCounts)
      );
      doneRows += rows.length;
      report(totalRows ? (doneRows / totalRows) * 0.7 : 0.7);
      await yieldToUI();
    }
  }
  if (fictional) {
    const offset = people.length;
    for (let start = 0; start < fictional.characters.length; start += CHUNK) {
      const rows = fictional.characters.slice(start, start + CHUNK);
      people.push(...prepareFictional(fictional, offset, rows, start));
      doneRows += rows.length;
      report(totalRows ? (doneRows / totalRows) * 0.7 : 0.7);
      await yieldToUI();
    }
  }

  const index = new Map();
  for (let start = 0; start < people.length; start += CHUNK) {
    for (const person of people.slice(start, start + CHUNK)) {
      for (const key of person.attrs) {
        let list = index.get(key);
        if (!list) index.set(key, (list = []));
        list.push(person.index);
      }
    }
    report(0.7 + (people.length ? ((start + CHUNK) / people.length) * 0.2 : 0.2));
    await yieldToUI();
  }

  const meta = createMeta(real, fictional);
  if (fictional) {
    for (let start = 0; start < people.length; start += CHUNK) {
      for (const person of people.slice(start, start + CHUNK)) {
        addSeriesInfo(meta, fictional, person);
      }
      report(0.9 + (people.length ? ((start + CHUNK) / people.length) * 0.1 : 0.1));
      await yieldToUI();
    }
    finalizeSeriesInfo(meta);
  }
  report(1);
  return { data: { real, fictional }, people, index, meta };
}

const SERIES_STOPWORDS = new Set([
  "the", "of", "and", "a", "an", "film", "movie", "series", "season",
]);

function seriesTokens(label) {
  return String(label || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim()
    .split(/\s+/)
    .filter((t) => t && !SERIES_STOPWORDS.has(t));
}

function parseKey(key) {
  const sep = key.indexOf(":");
  return { kind: key.slice(0, sep), value: key.slice(sep + 1) };
}

/** |members(a) ∩ members(b)|, cached per prepared dataset. */
export function overlapCount(prepared, a, b) {
  if (a === b) return prepared.index.get(a)?.length || 0;
  const cacheKey = a < b ? `${a}|${b}` : `${b}|${a}`;
  const cached = prepared.meta.overlapCache.get(cacheKey);
  if (cached != null) return cached;
  const listA = prepared.index.get(a) || [];
  const listB = prepared.index.get(b) || [];
  const [small, other] = listA.length <= listB.length ? [listA, b] : [listB, a];
  let count = 0;
  for (const i of small) {
    if (prepared.people[i].attrs.has(other)) count++;
  }
  prepared.meta.overlapCache.set(cacheKey, count);
  return count;
}

/**
 * Are two series in the same franchise? (Naruto / Naruto: Shippuden /
 * Boruto / Akatsuki Hiden yes; Naruto / DC series no.) Signals: label
 * token prefix/subset, or high member overlap containment.
 */
export function franchiseRelated(prepared, a, b) {
  if (a === b) return true;
  const cacheKey = a < b ? `${a}|${b}` : `${b}|${a}`;
  const cached = prepared.meta.franchiseCache.get(cacheKey);
  if (cached != null) return cached;
  const infoA = prepared.meta.seriesInfo.get(a);
  const infoB = prepared.meta.seriesInfo.get(b);
  let related = false;
  if (infoA && infoB) {
    const ta = infoA.tokens;
    const tb = infoB.tokens;
    const [short, long] = ta.length <= tb.length ? [ta, tb] : [tb, ta];
    const isPrefix =
      short.length > 0 && short.every((t, i) => long[i] === t);
    const longSet = new Set(long);
    const isSubset =
      short.length > 0 &&
      short.every((t) => longSet.has(t)) &&
      (short.length >= 2 || short[0].length >= 4);
    if (isPrefix || isSubset) related = true;
    else {
      const overlap = overlapCount(prepared, a, b);
      const minSize = Math.min(infoA.size, infoB.size);
      if (overlap >= 3 && minSize > 0 && overlap / minSize >= 0.35) {
        related = true;
      }
    }
  }
  prepared.meta.franchiseCache.set(cacheKey, related);
  return related;
}

/** Is this series (mostly) inside the given universe? */
function seriesInUniverse(prepared, seriesKey, universeKey) {
  const info = prepared.meta.seriesInfo.get(seriesKey);
  if (!info || info.size === 0) return false;
  return (info.universeCounts.get(universeKey) || 0) / info.size >= 0.4;
}

/**
 * Explicit branch-lock check: would asking `key` contradict a definite
 * yes/no answer already in `history`? Exported for scenario tests.
 * Generic subset/implied checks live in genericBranchBlock below.
 */
export function isBlockedQuestion(prepared, history, key) {
  const { kind, value } = parseKey(key);
  const meta = prepared.meta;
  for (const h of history) {
    if (h.answer !== "yes" && h.answer !== "no") continue;
    const hk = parseKey(h.key);
    const yes = h.answer === "yes";

    // Gender / alive: any definite answer settles the kind.
    if ((kind === "gender" || kind === "alive") && hk.kind === kind) {
      return true;
    }
    // Birth/debut family: one definite answer settles the family.
    if (BIRTH_KINDS.has(kind) && BIRTH_KINDS.has(hk.kind)) return true;

    // Same-kind single-value lock on "yes" (series handled below:
    // same-franchise sub-series stay allowed).
    if (yes && hk.kind === kind && SINGLE_VALUE_LOCK_KINDS.has(kind)) {
      if (h.key === key) continue;
      // Parent category yes -> child categories stay allowed.
      if (
        kind === "category" &&
        (CATEGORY_CHILDREN[Number(hk.value.slice(1))] || []).includes(
          Number(value.slice(1))
        )
      ) {
        continue;
      }
      return true;
    }

    if (hk.kind === "country" && yes) {
      // USA yes -> no continent question, no other country question.
      if (kind === "continent") return true;
      if (kind === "country" && h.key !== key) return true;
    }
    if (hk.kind === "continent") {
      const continent = Number(hk.value);
      if (yes) {
        if (kind === "continent" && h.key !== key) return true;
        if (kind === "country") {
          const idx = Number(value.slice(1));
          if (meta.countryContinent[idx] !== continent) return true;
        }
      } else if (kind === "country") {
        // Asia no -> no Asian country question.
        const idx = Number(value.slice(1));
        if (meta.countryContinent[idx] === continent) return true;
      }
    }

    if (hk.kind === "medium") {
      const medium = Number(hk.value);
      if (kind === "series") {
        const info = meta.seriesInfo.get(key);
        if (yes && info && info.dominantMedium !== medium) return true;
        if (!yes && info && info.dominantMedium === medium) return true;
      }
    }
    if (hk.kind === "universe") {
      if (kind === "series") {
        const inside = seriesInUniverse(prepared, key, h.key);
        if (yes && !inside) return true;
        if (!yes && inside) return true;
      }
    }
    if (hk.kind === "series") {
      if (kind === "series" && h.key !== key) {
        const related = franchiseRelated(prepared, h.key, key);
        if (yes && !related) return true; // Naruto yes -> no DC series
        if (!yes && related) return true; // Naruto no -> no Shippuden
      }
      if (yes && kind === "universe" && !seriesInUniverse(prepared, h.key, key)) {
        return true;
      }
      if (!yes && kind === "universe" && seriesInUniverse(prepared, h.key, key)) {
        return true; // Naruto no -> no Naruto universe question
      }
      if (yes && kind === "medium") {
        const info = meta.seriesInfo.get(h.key);
        if (info && info.dominantMedium !== Number(value)) return true;
      }
    }

    if (hk.kind === "domain") {
      if (kind === "category") {
        const idx = Number(value.slice(1));
        const domain = meta.categoryDomain[idx];
        if (yes && domain !== hk.value) return true;
        if (!yes && domain === hk.value) return true;
      }
      if (kind === "occupation" && value.startsWith("r")) {
        const cat = meta.occupationCategory[Number(value.slice(1))];
        const domain = meta.categoryDomain[cat];
        if (yes && domain !== hk.value) return true;
        if (!yes && domain === hk.value) return true;
      }
      const exclusive = DOMAIN_EXCLUSIVE_TAG_KINDS[hk.value] || [];
      if (!yes && exclusive.includes(kind)) return true; // sports no -> no team
      if (yes && TAG_KIND_DOMAINS[kind] && !TAG_KIND_DOMAINS[kind].includes(hk.value)) {
        return true; // entertainment yes -> no team/office/religion
      }
    }
    if (hk.kind === "category") {
      const catIdx = Number(hk.value.slice(1));
      const domain = meta.categoryDomain[catIdx];
      const children = CATEGORY_CHILDREN[catIdx] || [];
      if (yes && kind === "domain" && value !== domain) return true;
      if (!yes && kind === "category" && children.includes(Number(value.slice(1)))) {
        return true; // athlete no -> no footballer/cricketer
      }
      if (kind === "occupation" && value.startsWith("r")) {
        const occCat = meta.occupationCategory[Number(value.slice(1))];
        // Same-domain occupations stay inside the branch (actor yes ->
        // film producer is fine, cricketer is not).
        if (yes && meta.categoryDomain[occCat] !== domain) return true;
        if (!yes && (occCat === catIdx || children.includes(occCat))) return true;
      }
      if (
        yes &&
        domain &&
        TAG_KIND_DOMAINS[kind] &&
        !TAG_KIND_DOMAINS[kind].includes(domain)
      ) {
        return true; // footballer yes -> no genre/office/religion
      }
    }
    if (hk.kind === "occupation" && yes && hk.value.startsWith("r")) {
      const catIdx = meta.occupationCategory[Number(hk.value.slice(1))];
      const domain = meta.categoryDomain[catIdx];
      if (kind === "category" && Number(value.slice(1)) !== catIdx) return true;
      if (kind === "domain" && value !== domain) return true;
      if (kind === "occupation" && value.startsWith("r")) {
        const occCat = meta.occupationCategory[Number(value.slice(1))];
        if (meta.categoryDomain[occCat] !== domain) return true; // actor -> no cricketer
      }
    }
  }
  return false;
}

/**
 * Generic branch consistency, using member overlap:
 * - implied: almost every member of a confirmed-yes branch has the
 *   candidate attribute -> asking it is redundant (Naruto -> Kishimoto)
 * - outside: almost no member of the candidate branch is inside a
 *   confirmed-yes branch -> asking it leaves the branch (USA -> Barca)
 * - child of denied: almost every member of the candidate branch is
 *   inside a confirmed-no branch -> the branch was already removed
 *   (sports no -> Barcelona team, anime no -> Naruto series)
 */
function genericBranchBlock(prepared, history, key) {
  const { kind } = parseKey(key);
  if (kind === "gender" || kind === "alive" || BIRTH_KINDS.has(kind)) {
    return false;
  }
  const sizeQ = prepared.index.get(key)?.length || 0;
  if (sizeQ === 0) return false;
  for (const h of history) {
    if (h.answer !== "yes" && h.answer !== "no") continue;
    const hk = parseKey(h.key);
    // Alive is exempt as a branch: fictional characters can be alive
    // in their story even though they carry no alive attribute.
    if (hk.kind === "alive") continue;
    if (h.key === key) continue;
    const sizeK = prepared.index.get(h.key)?.length || 0;
    if (sizeK === 0) continue;
    // Explicit rules already cover huge-vs-huge structural pairs.
    if (Math.min(sizeQ, sizeK) > 8000) continue;
    const overlap = overlapCount(prepared, key, h.key);
    if (h.answer === "yes") {
      if (
        IMPLIED_KINDS.has(kind) &&
        sizeK >= 5 &&
        overlap / sizeK >= 0.92
      ) {
        return true;
      }
      if (
        !CROSS_CUTTING_KINDS.has(kind) &&
        sizeQ >= 5 &&
        overlap < 5 &&
        overlap / sizeQ < 0.01
      ) {
        return true;
      }
    } else {
      const parents = PARENT_KINDS[hk.kind] || [];
      if (parents.includes(kind)) continue;
      if (sizeQ >= 3 && overlap / sizeQ >= 0.75) return true;
    }
  }
  return false;
}

const TAG_KINDS = new Set([
  "team", "sport", "playingPosition", "office", "field", "genre",
  "instrument", "award", "party", "education", "employer", "memberOf",
  "movement", "religion",
  "series", "universe", "species", "role", "ability", "creator",
]);

/** match: 1 = yes, 0 = no, -1 = unknown (no data of that kind) */
export function matchState(person, key) {
  if (person.attrs.has(key)) return 1;
  const kind = key.slice(0, key.indexOf(":"));
  // Sparse tag data: absence usually means "no" (softened likelihoods
  // in answer() protect characters whose tag data is simply missing).
  if (TAG_KINDS.has(kind)) return 0;
  if (kind === "bornBefore") {
    // Threshold attributes are only stored for years after birth; absence
    // with a known birth year means "born in/after that year".
    return person.pool === "real" && person.birth != null ? 0 : -1;
  }
  return person.kindsPresent.has(kind) ? 0 : -1;
}

/**
 * v4: some dictionary labels make terrible questions (URLs, "list of
 * ..." pages, 60+ character award/office names, genid blanks). Never
 * ask them; the attribute still counts for probability updates.
 */
export function isJunkQuestion(prepared, key) {
  const { kind, value } = parseKey(key);
  const ns = /^([rf])(\d+)$/.exec(value);
  if (!ns) return false;
  const dict = ns[1] === "f" ? prepared.data.fictional : prepared.data.real;
  const idx = Number(ns[2]);
  let label = "";
  if (kind === "country") label = dict?.countries?.[idx]?.[0] || "";
  else if (kind === "category") label = dict?.categories?.[idx]?.[0] || "";
  else if (kind === "occupation" && ns[1] === "r")
    label = dict?.occupations?.[idx]?.[0] || "";
  else label = dict?.tags?.[idx]?.[1] || "";
  if (!label) return true;
  if (label.length > 60) return true;
  return /https?:|www\.|\.well-known|genid|^(list of|category:|template:)|disambiguation/i.test(
    label
  );
}

export class Game {
  constructor(prepared, { maxQuestions = 30, storeUndo = true } = {}) {
    this.prepared = prepared;
    this.maxQuestions = maxQuestions;
    // Server replay passes storeUndo:false — copying a 200k Float64Array
    // per answer is the single biggest replay cost and undo is handled
    // by replaying a shorter history.
    this.storeUndo = storeUndo;
    this.reset();
  }

  reset() {
    const { people } = this.prepared;
    // Fame prior: famous characters are far more likely to be thought
    // of. v4 tuning (200k pool, parameter sweep on famous/Bangladeshi/
    // fictional samples + random top pools): exponent 2.5 guesses
    // famous characters ~1 question sooner than 2.0 without losing
    // found rate; 3.0 starts missing mid-fame characters.
    this.logProb = new Float64Array(people.length);
    const poolRank = { real: 0, fictional: 0 };
    for (let i = 0; i < people.length; i++) {
      const rank = poolRank[people[i].pool]++;
      this.logProb[i] =
        2.5 * Math.log((people[i].fame || 10) + 10) -
        0.35 * Math.log1p(rank / 1000);
    }
    this.normalize();
    this.asked = new Set();
    this.history = []; // {key, answer, logProbBefore, complement}
    this.guessedWrong = new Set();
    this.questionCount = 0;
    this._topCache = null;
  }

  normalize() {
    let max = -Infinity;
    for (const v of this.logProb) if (v > max) max = v;
    let sum = 0;
    for (const v of this.logProb) {
      if (v - max > -40) sum += Math.exp(v - max);
    }
    const logSum = max + Math.log(sum);
    for (let i = 0; i < this.logProb.length; i++) this.logProb[i] -= logSum;
    this._maxLogProb = max - logSum;
  }

  prob(i) {
    return Math.exp(this.logProb[i]);
  }

  topCandidates(n = 5) {
    const want = Math.max(n, 400);
    if (!this._topCache || this._topCache.length < want) {
      // Single scan keeping the top `want` (full sort of 150k indices
      // after every answer is needlessly slow in the browser).
      const lp = this.logProb;
      const top = [];
      let minVal = -Infinity;
      for (let i = 0; i < lp.length; i++) {
        const v = lp[i];
        if (top.length < want) {
          top.push(i);
          if (v < minVal || top.length === 1) minVal = v;
          if (top.length === want) {
            top.sort((a, b) => lp[b] - lp[a]);
            minVal = lp[top[top.length - 1]];
          }
        } else if (v > minVal) {
          // insert into sorted top, drop the last
          let lo = 0;
          let hi = top.length - 1;
          while (lo < hi) {
            const mid = (lo + hi) >> 1;
            if (lp[top[mid]] > v) lo = mid + 1;
            else hi = mid;
          }
          top.splice(lo, 0, i);
          top.pop();
          minVal = lp[top[top.length - 1]];
        }
      }
      if (top.length < want) top.sort((a, b) => lp[b] - lp[a]);
      this._topCache = top.map((i) => ({
        person: this.prepared.people[i],
        probability: this.prob(i),
      }));
    }
    return this._topCache.slice(0, n);
  }

  /** How many questions of each kind have been asked (incl. birth family). */
  askedKindCounts() {
    const counts = new Map();
    let birth = 0;
    for (const h of this.history) {
      const kind = h.key.slice(0, h.key.indexOf(":"));
      counts.set(kind, (counts.get(kind) || 0) + 1);
      if (BIRTH_KINDS.has(kind)) birth++;
    }
    const last = this.history[this.history.length - 1];
    const lastKind = last ? last.key.slice(0, last.key.indexOf(":")) : null;
    return { counts, birth, lastKind };
  }

  /** Pick the most informative next question, or null if none is useful. */
  nextQuestion() {
    const { index } = this.prepared;
    const { counts: kindCounts, birth: birthAsked, lastKind } =
      this.askedKindCounts();
    const birthAllowed =
      birthAsked < MAX_BIRTH_QUESTIONS &&
      !BIRTH_KINDS.has(lastKind) &&
      this.questionCount >= NO_BIRTH_BEFORE_QUESTION;
    const top = this.topCandidates(400);
    // In the mixed pool, also consider questions from each pool's own
    // leaders so fictional characters are not crowded out by real ones.
    let questionSources = top;
    const pools = new Set(top.map((c) => c.person.pool));
    if (pools.size > 1 || this.prepared.data.fictional && this.prepared.data.real) {
      const wider = this.topCandidates(3000);
      const perPool = { real: 0, fictional: 0 };
      const extra = [];
      for (const c of wider) {
        if (perPool[c.person.pool] < 150) {
          perPool[c.person.pool]++;
          extra.push(c);
        }
      }
      questionSources = [...top, ...extra];
    }
    const candidateKeys = new Set();
    for (const { person } of questionSources) {
      for (const key of person.attrs) {
        // alive:no would read identically to alive:yes; never ask it.
        if (key === "alive:no") continue;
        const kind = key.slice(0, key.indexOf(":"));
        if (BIRTH_KINDS.has(kind) && !birthAllowed) continue;
        if (this.asked.has(key)) continue;
        // v3.1: never ask a question that contradicts a definite
        // yes/no branch decision already made.
        if (isBlockedQuestion(this.prepared, this.history, key)) continue;
        if (isJunkQuestion(this.prepared, key)) continue;
        candidateKeys.add(key);
      }
    }
    // Always consider the structural questions.
    for (const key of ["gender:male", "alive:yes"]) {
      if (
        !this.asked.has(key) &&
        !isBlockedQuestion(this.prepared, this.history, key)
      ) {
        candidateKeys.add(key);
      }
    }
    if (birthAllowed) {
      for (const y of BORN_BEFORE_YEARS) {
        const key = `bornBefore:${y}`;
        if (
          !this.asked.has(key) &&
          !isBlockedQuestion(this.prepared, this.history, key)
        ) {
          candidateKeys.add(key);
        }
      }
    }

    // Unknown-mass per kind: top candidates with no data of that kind.
    const unknownByKind = new Map();
    for (const { person, probability } of top) {
      for (const kind of Object.keys(KIND_WEIGHT)) {
        if (TAG_KINDS.has(kind)) continue;
        if (!person.kindsPresent.has(kind)) {
          unknownByKind.set(kind, (unknownByKind.get(kind) || 0) + probability);
        }
      }
    }

    const collect = (minP, maxP) => {
      const scored = [];
      for (const key of candidateKeys) {
        const members = index.get(key) || [];
        if (members.length < 2) continue;
        const kind0 = key.slice(0, key.indexOf(":"));
        if ((kindCounts.get(kind0) || 0) >= (KIND_MAX[kind0] ?? 99)) continue;
        let yesMass = 0;
        for (const i of members) yesMass += this.prob(i);
        const kind = key.slice(0, key.indexOf(":"));
        const unknownMass = unknownByKind.get(kind) || 0;
        const pYes = yesMass + 0.5 * unknownMass;
        // Series/universe/team questions are easy for humans even
        // when the branch is small (Doraemon's own series), so let
        // them through at a lower probability mass.
        const kindMinP =
          kind === "series" || kind === "universe" || kind === "team"
            ? Math.min(minP, 0.004)
            : minP;
        if (pYes < kindMinP || pYes > maxP) continue;
        const entropy =
          -pYes * Math.log2(pYes) - (1 - pYes) * Math.log2(1 - pYes);
        const specificity =
          0.72 + 0.28 * Math.min(1, Math.log10(members.length + 1) / 3.5);
        const repeats = BIRTH_KINDS.has(kind) ? birthAsked : kindCounts.get(kind) || 0;
        const repeatFactor = Math.pow(REPEAT_PENALTY[kind] ?? 0.7, repeats);
        let score =
          entropy *
          (1 - 0.55 * Math.min(unknownMass, 1)) *
          (KIND_WEIGHT[kind] ?? 0.85) *
          specificity *
          repeatFactor;
        // Sub-work series questions (a specific Naruto movie/game)
        // are obscure and rarely decisive; main series stay strong.
        if (kind === "series") {
          if (members.length < 15) score *= 0.45;
          const label =
            this.prepared.data.fictional?.tags?.[
              Number(key.slice("series:f".length))
            ]?.[1] || "";
          if (label.length > 35) score *= 0.6;
          if (/movie|ultimate|storm|blazing|generations|episode/i.test(label))
            score *= 0.5;
        }
        scored.push({ key, kind, score, pYes, unknownMass });
      }
      scored.sort((a, b) => b.score - a.score);
      return scored;
    };
    // v3.1 generic branch consistency: implied / outside-branch /
    // child-of-denied questions never reach the user, even when their
    // raw information gain is highest. If branch locks leave only
    // very specific distinguishing questions (pYes below the normal
    // threshold), relax the threshold instead of ending the game.
    for (const [minP, maxP] of [[0.015, 0.985], [0.002, 0.998]]) {
      for (const candidate of collect(minP, maxP)) {
        if (!genericBranchBlock(this.prepared, this.history, candidate.key)) {
          return candidate;
        }
      }
    }
    return null;
  }

  answer(key, answer) {
    this.history.push({
      key,
      answer,
      logProbBefore: this.storeUndo ? Float64Array.from(this.logProb) : null,
    });
    this.asked.add(key);
    // Complementary questions carry no new information.
    const COMPLEMENTS = {
      "gender:male": "gender:female",
      "gender:female": "gender:male",
      "alive:yes": "alive:no",
      "alive:no": "alive:yes",
    };
    if (COMPLEMENTS[key]) {
      this.asked.add(COMPLEMENTS[key]);
      this.history[this.history.length - 1].complement = COMPLEMENTS[key];
    }
    this.questionCount++;
    if (answer === "dontKnow") return;
    const kind = key.slice(0, key.indexOf(":"));
    const SOFT_LIKELIHOOD = {
      yes: [0.92, 0.28],
      probablyYes: [0.7, 0.48],
      probablyNo: [0.48, 0.7],
      no: [0.28, 0.92],
    };
    // v3.1: a definite yes/no is a branch decision. Structural kinds
    // get a near-hard filter (epsilon 0.005 keeps a character whose
    // data is simply missing recoverable); branch tags get a strong
    // filter too. "Probably" answers stay soft, exactly as before.
    const DEFINITE_LIKELIHOOD = STRUCTURAL_KINDS.has(kind)
      ? { yes: [0.995, 0.005], no: [0.005, 0.995] }
      : { yes: [0.98, 0.02], no: [0.02, 0.98] };
    const [likeMatch, likeNo] =
      answer === "yes" || answer === "no"
        ? DEFINITE_LIKELIHOOD[answer]
        : TAG_KINDS.has(kind)
          ? SOFT_LIKELIHOOD[answer]
          : LIKELIHOOD[answer];
    // Missing data is not a contradiction: keep unknown candidates
    // recoverable instead of treating them like a mismatch.
    const likeUnknown =
      (answer === "yes" || answer === "no") && STRUCTURAL_KINDS.has(kind)
        ? 0.55
        : Math.sqrt(likeMatch * likeNo);
    const logMatch = Math.log(likeMatch);
    const logNo = Math.log(likeNo);
    const logUnknown = Math.log(likeUnknown);
    const isTag = TAG_KINDS.has(kind);
    const isBornBefore = kind === "bornBefore";
    const { people } = this.prepared;
    // Candidates this far behind can never recover within the
    // remaining questions; skip their updates (pruning).
    const pruneBelow = (this._maxLogProb ?? 0) - 40;
    for (let i = 0; i < people.length; i++) {
      if (this.logProb[i] < pruneBelow) continue;
      const person = people[i];
      let add;
      if (person.attrs.has(key)) add = logMatch;
      else if (isTag) add = logNo;
      else if (isBornBefore)
        add = person.pool === "real" && person.birth != null ? logNo : logUnknown;
      else add = person.kindsPresent.has(kind) ? logNo : logUnknown;
      this.logProb[i] += add;
    }
    this.normalize();
    this._topCache = null;
  }

  undo() {
    const last = this.history.pop();
    if (!last) return false;
    this.logProb = last.logProbBefore;
    this.asked.delete(last.key);
    if (last.complement) this.asked.delete(last.complement);
    this.questionCount--;
    this._topCache = null;
    return true;
  }

  /** Should the genie make a guess now? Returns candidate or null. */
  shouldGuess() {
    const [top, second] = this.topCandidates(2);
    if (!top) return null;
    if (this.guessedWrong.has(top.person.index)) return null;
    if (this.questionCount >= this.maxQuestions) return top;
    // v4: do not waste a guess when a rival is close behind — one
    // more question separates them better than a coin-flip guess
    // (Might Guy was lost this way, rank 2 after 3 wrong guesses).
    const margin =
      top.probability / Math.max(second?.probability || 0, 1e-9);
    if (margin < 1.6 && top.probability < 0.7) {
      // Absolute probability stays tiny in a 200k pool even when the
      // leader is clear (Naruto 48% vs Jiraiya 33% after 26 questions
      // was still not guessed). A clear relative lead is enough.
      if (this.questionCount >= 12 && margin >= 1.8 && top.probability >= 0.06)
        return top;
      if (this.questionCount >= 18 && margin >= 1.45 && top.probability >= 0.03)
        return top;
      if (this.questionCount >= 24 && margin >= 1.2) return top;
      return null;
    }
    if (top.probability >= 0.6 && this.questionCount >= 8) return top;
    if (top.probability >= 0.42 && this.questionCount >= 14) return top;
    if (top.probability >= 0.25 && this.questionCount >= 22) return top;
    if (this.questionCount >= 12 && margin >= 1.8 && top.probability >= 0.06)
      return top;
    return null;
  }

  markGuessWrong(personIndex) {
    this.guessedWrong.add(personIndex);
    this.logProb[personIndex] += Math.log(0.0005);
    this.normalize();
    this._topCache = null;
  }
}
