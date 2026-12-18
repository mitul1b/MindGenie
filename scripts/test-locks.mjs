#!/usr/bin/env node
/**
 * v3.1 branch-lock scenario tests.
 *
 * A definite "yes" must keep every later question inside that branch;
 * a definite "no" must remove the whole branch. Each scenario forces
 * one definite answer, then plays truthfully for a target character
 * and asserts that no later question leaves / re-enters the branch.
 *
 * Usage: node scripts/test-locks.mjs   (exit 1 on any failure)
 */
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  Game,
  prepareData,
  matchState,
  franchiseRelated,
  isBlockedQuestion,
  overlapCount,
} from "../lib/engine.js";
import { questionText } from "../lib/questions.js";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const load = async (name) =>
  JSON.parse(await readFile(path.join(ROOT, "public/data", name), "utf8"));
const real = await load("real.json");
const fictional = await load("fictional.json");
const realPrep = prepareData({ real });
const ficPrep = prepareData({ fictional });

let failures = 0;
function check(label, ok, detail = "") {
  console.log(`${ok ? "PASS" : "FAIL"}  ${label}${detail ? ` — ${detail}` : ""}`);
  if (!ok) failures++;
}

// --- key finders -------------------------------------------------------
function realTagKey(type, label) {
  const i = real.tags.findIndex(
    (t) => real.tagTypes[t[0]] === type && t[1] === label
  );
  if (i < 0) throw new Error(`real tag not found: ${type}/${label}`);
  return `${type}:r${i}`;
}
function ficTagKey(type, label) {
  const i = fictional.tags.findIndex(
    (t) => fictional.tagTypes[t[0]] === type && t[1] === label
  );
  if (i < 0) throw new Error(`fictional tag not found: ${type}/${label}`);
  return `${type}:f${i}`;
}
function countryKey(label) {
  const i = real.countries.findIndex((c) => c[0] === label);
  if (i < 0) throw new Error(`country not found: ${label}`);
  return `country:r${i}`;
}
function categoryKey(label) {
  const i = real.categories.findIndex((c) => c[0] === label);
  if (i < 0) throw new Error(`category not found: ${label}`);
  return `category:r${i}`;
}
const continentKey = (label) =>
  `continent:${real.continents.findIndex((c) => c[0] === label)}`;
const mediumKey = (label) =>
  `medium:${fictional.mediums.findIndex((m) => m[0] === label)}`;

const kindOf = (key) => key.slice(0, key.indexOf(":"));
const valueOf = (key) => key.slice(key.indexOf(":") + 1);

/**
 * Force one definite answer, then play truthfully for `targetName`.
 * `isViolation(key)` decides whether a later question breaks the lock.
 */
function scenario({ label, prepared, pool, targetName, forcedKey, forcedAnswer, isViolation }) {
  const target = prepared.people.find((p) => p.nameEn === targetName);
  if (!target) {
    check(label, false, `target ${targetName} not in dataset`);
    return;
  }
  const game = new Game(prepared, { maxQuestions: 30 });
  game.answer(forcedKey, forcedAnswer);
  const asked = [];
  const violations = [];
  let guesses = 0;
  while (game.questionCount < 30) {
    const guess = guesses < 3 ? game.shouldGuess() : null;
    if (guess && game.questionCount >= 4) {
      guesses++;
      if (guess.person.index === target.index) break;
      game.markGuessWrong(guess.person.index);
      continue;
    }
    const q = game.nextQuestion();
    if (!q) break;
    asked.push(q.key);
    if (isViolation(q.key)) violations.push(q.key);
    const state = matchState(target, q.key);
    game.answer(q.key, state === 1 ? "yes" : state === 0 ? "no" : "dontKnow");
  }
  const describe = (key) => questionText(key, prepared.data, "en", pool);
  check(
    label,
    violations.length === 0,
    violations.length
      ? `violations: ${violations.map(describe).join(" | ")}`
      : `${asked.length} later questions, 0 outside the branch`
  );
  console.log(
    `      forced: ${describe(forcedKey)} -> ${forcedAnswer}; later: ` +
      asked.map(describe).join(" / ")
  );
}

const narutoKey = ficTagKey("series", "Naruto");
const narutoUniverseKey = ficTagKey("universe", "Naruto universe");
const kishimotoKey = ficTagKey("creator", "Masashi Kishimoto");
const usaKey = countryKey("United States");
const asiaKey = continentKey("Asia");

// (a) Naruto yes -> nothing outside the Naruto franchise
scenario({
  label: "Naruto YES keeps questions inside the franchise",
  prepared: ficPrep,
  pool: "fictional",
  targetName: "Nagato",
  forcedKey: narutoKey,
  forcedAnswer: "yes",
  isViolation: (key) => {
    const kind = kindOf(key);
    if (kind === "series") return !franchiseRelated(ficPrep, narutoKey, key);
    if (kind === "universe") return key !== narutoUniverseKey;
    if (kind === "medium") return valueOf(key) !== "0"; // anime only
    if (kind === "creator") return key === kishimotoKey; // implied
    return false;
  },
});

// (b) USA yes -> no continent, no other country
scenario({
  label: "USA YES blocks continent and other-country questions",
  prepared: realPrep,
  pool: "real",
  targetName: "Barack Obama",
  forcedKey: usaKey,
  forcedAnswer: "yes",
  isViolation: (key) =>
    kindOf(key) === "continent" ||
    (kindOf(key) === "country" && key !== usaKey),
});

// (c) Asia yes -> no other continent, no non-Asian country
scenario({
  label: "Asia YES blocks other continents and non-Asian countries",
  prepared: realPrep,
  pool: "real",
  targetName: "Sachin Tendulkar",
  forcedKey: asiaKey,
  forcedAnswer: "yes",
  isViolation: (key) => {
    if (kindOf(key) === "continent") return key !== asiaKey;
    if (kindOf(key) === "country") {
      const idx = Number(valueOf(key).slice(1));
      return real.countries[idx][2] !== 0;
    }
    return false;
  },
});

// (d1) Medium lock: anime yes -> no other medium, only anime series
scenario({
  label: "Anime YES blocks other mediums and non-anime series",
  prepared: ficPrep,
  pool: "fictional",
  targetName: "Naruto Uzumaki",
  forcedKey: mediumKey("Anime / Manga"),
  forcedAnswer: "yes",
  isViolation: (key) => {
    if (kindOf(key) === "medium") return valueOf(key) !== "0";
    if (kindOf(key) === "series") {
      return ficPrep.meta.seriesInfo.get(key)?.dominantMedium !== 0;
    }
    return false;
  },
});

// (d2) Universe lock: DC Universe yes -> only DC series/universe
const dcKey = ficTagKey("universe", "DC Universe");
scenario({
  label: "DC Universe YES blocks non-DC series and other universes",
  prepared: ficPrep,
  pool: "fictional",
  targetName: "Batman",
  forcedKey: dcKey,
  forcedAnswer: "yes",
  isViolation: (key) => {
    if (kindOf(key) === "universe") return key !== dcKey;
    if (kindOf(key) === "series") {
      const info = ficPrep.meta.seriesInfo.get(key);
      return !info || (info.universeCounts.get(dcKey) || 0) / info.size < 0.4;
    }
    return false;
  },
});

// (d3) Gender + era locks (direct lock-checker assertions)
check(
  "Gender YES blocks the other gender question",
  isBlockedQuestion(realPrep, [{ key: "gender:male", answer: "yes" }], "gender:female") &&
    isBlockedQuestion(realPrep, [{ key: "gender:male", answer: "no" }], "gender:female")
);
check(
  "Era YES/NO blocks other era and born-before questions",
  isBlockedQuestion(realPrep, [{ key: "era:1980to1999", answer: "yes" }], "era:1950to1979") &&
    isBlockedQuestion(realPrep, [{ key: "era:1980to1999", answer: "no" }], "bornBefore:1950") &&
    isBlockedQuestion(ficPrep, [{ key: "debutEra:2000s", answer: "yes" }], "debutEra:1990s".replace("1990s", "1980to1999"))
);
check(
  "Category hierarchy: athlete YES allows footballer, athlete NO blocks it",
  !isBlockedQuestion(
    realPrep,
    [{ key: categoryKey("athlete / sportsperson"), answer: "yes" }],
    categoryKey("footballer")
  ) &&
    isBlockedQuestion(
      realPrep,
      [{ key: categoryKey("athlete / sportsperson"), answer: "yes" }],
      categoryKey("actor / actress")
    ) &&
    isBlockedQuestion(
      realPrep,
      [{ key: categoryKey("athlete / sportsperson"), answer: "no" }],
      categoryKey("cricketer")
    )
);
check(
  "Probably / don't-know answers lock nothing",
  !isBlockedQuestion(ficPrep, [{ key: narutoKey, answer: "probablyYes" }], ficTagKey("series", "Batman")) &&
    !isBlockedQuestion(realPrep, [{ key: usaKey, answer: "dontKnow" }], asiaKey)
);

// (e) Naruto NO -> no franchise sub-series, no Naruto universe/creator
scenario({
  label: "Naruto NO removes the whole Naruto branch",
  prepared: ficPrep,
  pool: "fictional",
  targetName: "Monkey D. Luffy",
  forcedKey: narutoKey,
  forcedAnswer: "no",
  isViolation: (key) => {
    if (kindOf(key) === "series") return franchiseRelated(ficPrep, narutoKey, key);
    if (key === narutoUniverseKey || key === kishimotoKey) return true;
    return false;
  },
});

// (f) Asia NO -> no Asian country question
scenario({
  label: "Asia NO blocks every Asian country question",
  prepared: realPrep,
  pool: "real",
  targetName: "Lionel Messi",
  forcedKey: asiaKey,
  forcedAnswer: "no",
  isViolation: (key) => {
    if (kindOf(key) !== "country") return false;
    const idx = Number(valueOf(key).slice(1));
    return real.countries[idx][2] === 0;
  },
});

// (g) Sports NO -> no sports category / team / sport / position
scenario({
  label: "Sports NO blocks footballer/team/sport questions",
  prepared: realPrep,
  pool: "real",
  targetName: "Albert Einstein",
  forcedKey: "domain:sports",
  forcedAnswer: "no",
  isViolation: (key) => {
    const kind = kindOf(key);
    if (["team", "sport", "playingPosition"].includes(kind)) return true;
    if (kind === "category") {
      return realPrep.meta.categoryDomain[Number(valueOf(key).slice(1))] === "sports";
    }
    if (kind === "occupation" && valueOf(key).startsWith("r")) {
      const cat = realPrep.meta.occupationCategory[Number(valueOf(key).slice(1))];
      return realPrep.meta.categoryDomain[cat] === "sports";
    }
    return false;
  },
});

// (h) USA NO -> no USA-specific child questions (office/team/party...)
// A question is USA-specific when >=75% of its members are USA people.
scenario({
  label: "USA NO blocks USA-specific child questions",
  prepared: realPrep,
  pool: "real",
  targetName: "Lionel Messi",
  forcedKey: usaKey,
  forcedAnswer: "no",
  isViolation: (key) => {
    const kind = kindOf(key);
    if (["gender", "alive", "continent", "domain", "category"].includes(kind)) {
      return false;
    }
    const size = realPrep.index.get(key)?.length || 0;
    if (size < 3) return false;
    return overlapCount(realPrep, key, usaKey) / size >= 0.75;
  },
});

// (i) Anime NO -> no anime series question
scenario({
  label: "Anime NO blocks anime series questions",
  prepared: ficPrep,
  pool: "fictional",
  targetName: "Batman",
  forcedKey: mediumKey("Anime / Manga"),
  forcedAnswer: "no",
  isViolation: (key) =>
    kindOf(key) === "series" &&
    ficPrep.meta.seriesInfo.get(key)?.dominantMedium === 0,
});

// (j) Undo removes the lock
{
  const game = new Game(ficPrep, { maxQuestions: 30 });
  game.answer(narutoKey, "yes");
  const batmanKey = ficTagKey("series", "Batman");
  const blockedWhileLocked = isBlockedQuestion(ficPrep, game.history, batmanKey);
  game.undo();
  const blockedAfterUndo = isBlockedQuestion(ficPrep, game.history, batmanKey);
  check(
    "Undo removes the branch lock",
    blockedWhileLocked && !blockedAfterUndo
  );
}

console.log(
  failures === 0
    ? "\nAll branch-lock scenarios passed."
    : `\n${failures} scenario(s) FAILED.`
);
process.exit(failures === 0 ? 0 : 1);
