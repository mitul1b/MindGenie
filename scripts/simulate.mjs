#!/usr/bin/env node
/**
 * Simulation test: play truthful games against the engine.
 * Usage: node scripts/simulate.mjs [--random 100] [--seed 7]
 *
 * v3: real pool (100k), fictional pool (50k) and mixed pool are
 * simulated separately, mirroring the game's first question
 * ("real or fictional?").
 */
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { Game, prepareData, matchState, BIRTH_KINDS } from "../lib/engine.js";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const load = async (name) =>
  JSON.parse(await readFile(path.join(ROOT, "public/data", name), "utf8"));
const real = await load("real.json");
const fictional = await load("fictional.json");

const args = process.argv.slice(2);
const argVal = (flag, dflt) => {
  const i = args.indexOf(flag);
  return i >= 0 ? parseInt(args[i + 1], 10) : dflt;
};
const randomN = argVal("--random", 100);
let seed = argVal("--seed", 7);
const rand = () => {
  // mulberry32
  seed |= 0;
  seed = (seed + 0x6d2b79f5) | 0;
  let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};

const kindTotals = new Map();
let gamesPlayed = 0;
let birthTotal = 0;
let birthMax = 0;

function playGame(prepared, target) {
  const game = new Game(prepared, { maxQuestions: 30 });
  let guesses = 0;
  const kinds = [];
  while (game.questionCount < 30) {
    const guess = guesses < 3 ? game.shouldGuess() : null;
    if (guess && game.questionCount >= 4) {
      guesses++;
      if (guess.person.index === target.index) {
        recordKinds(kinds);
        return { found: true, questions: game.questionCount, guesses, rank: 1 };
      }
      game.markGuessWrong(guess.person.index);
      continue;
    }
    const q = game.nextQuestion();
    if (!q) break;
    kinds.push(q.kind);
    const state = matchState(target, q.key);
    game.answer(q.key, state === 1 ? "yes" : state === 0 ? "no" : "dontKnow");
  }
  recordKinds(kinds);
  const top = game.topCandidates(10);
  const rank = top.findIndex((c) => c.person.index === target.index) + 1;
  return {
    found: rank === 1,
    questions: game.questionCount,
    guesses,
    rank: rank || null,
    top: top.slice(0, 3),
  };
}

function recordKinds(kinds) {
  gamesPlayed++;
  let birth = 0;
  for (const k of kinds) {
    kindTotals.set(k, (kindTotals.get(k) || 0) + 1);
    if (BIRTH_KINDS.has(k)) birth++;
  }
  birthTotal += birth;
  birthMax = Math.max(birthMax, birth);
}

function sample(pool, n) {
  const picked = [];
  const used = new Set();
  while (picked.length < n && used.size < pool.length) {
    const i = Math.floor(rand() * pool.length);
    if (used.has(i)) continue;
    used.add(i);
    picked.push(pool[i]);
  }
  return picked;
}

function runNamed(prepared, names, label) {
  console.log(`--- ${label} ---`);
  let found = 0;
  let total = 0;
  let totalQ = 0;
  for (const name of names) {
    const target =
      prepared.people.find((p) => p.nameEn === name) ||
      prepared.people.find((p) =>
        p.nameEn.toLowerCase().includes(name.toLowerCase())
      );
    if (!target) {
      console.log(`${name}: NOT IN DATASET`);
      continue;
    }
    total++;
    const r = playGame(prepared, target);
    if (r.found) found++;
    totalQ += r.questions;
    console.log(
      `${target.nameEn}: ${r.found ? "FOUND" : "missed"} in ${r.questions} questions` +
        (r.rank ? ` (final rank ${r.rank})` : "") +
        (!r.found && r.top
          ? ` top: ${r.top.map((c) => c.person.nameEn).join(", ")}`
          : "")
    );
  }
  console.log(
    `${label}: ${found}/${total} found, avg ${(totalQ / Math.max(total, 1)).toFixed(1)} questions\n`
  );
  return { found, total };
}

function runRandom(prepared, pool, label, n = randomN) {
  const targets = sample(pool, n);
  let found = 0;
  let top5 = 0;
  let totalQ = 0;
  const t0 = Date.now();
  for (const target of targets) {
    const r = playGame(prepared, target);
    if (r.found) found++;
    if (r.rank && r.rank <= 5) top5++;
    totalQ += r.questions;
  }
  console.log(
    `Random ${label}: found ${found}/${targets.length} (${Math.round(
      (found / targets.length) * 100
    )}%), top-5 ${top5}/${targets.length}, avg questions ${(
      totalQ / targets.length
    ).toFixed(1)}, ${((Date.now() - t0) / targets.length).toFixed(0)}ms/game`
  );
}

const FAMOUS_REAL = [
  "Lionel Messi", "Cristiano Ronaldo", "Albert Einstein", "Marie Curie",
  "Shakira", "Shah Rukh Khan", "Taylor Swift", "Barack Obama",
  "Leonardo da Vinci", "Isaac Newton", "William Shakespeare", "Elon Musk",
  "Beyoncé", "Sachin Tendulkar", "Virat Kohli", "Muhammad Ali",
  "Nelson Mandela", "Cleopatra", "Mahatma Gandhi", "Frida Kahlo",
];
const BANGLADESHI = [
  "Tamim Iqbal", "Shakib Al Hasan", "Mashrafe Bin Mortaza", "Mushfiqur Rahim",
  "Shakib Khan", "Jaya Ahsan", "Sheikh Mujibur Rahman", "Sheikh Hasina",
  "Muhammad Yunus", "Begum Rokeya",
];
const FAMOUS_FICTIONAL = [
  "Naruto Uzumaki", "Monkey D. Luffy", "Goku", "Spider-Man", "Batman",
  "Harry Potter", "Elsa", "Pikachu", "Mario", "Sherlock Holmes",
  "Doraemon", "Superman", "Wonder Woman", "Iron Man", "Hermione Granger",
  "Darth Vader", "Mickey Mouse", "Sonic the Hedgehog", "Link", "Barbie",
];

console.log(
  `Dataset: real ${real.people.length}, fictional ${fictional.characters.length}, ` +
    `total ${real.people.length + fictional.characters.length}\n`
);

const realPrep = prepareData({ real });
runNamed(realPrep, FAMOUS_REAL, "Famous real");
runNamed(realPrep, BANGLADESHI, "Bangladeshi sample");
runRandom(realPrep, realPrep.people.slice(0, 1000), "real top 1,000");
runRandom(realPrep, realPrep.people.slice(0, 10000), "real top 10,000");
runRandom(realPrep, realPrep.people, "real all 100,000");
// Bangladeshi additions: rows past the v2 60,000 whose country is Bangladesh
const bdIdx = real.countries.findIndex((c) => c[0] === "Bangladesh");
const bdPool = realPrep.people.filter(
  (p) => p.index >= 60000 && p.countries.includes(bdIdx)
);
console.log(`Bangladeshi additions pool: ${bdPool.length}`);
runRandom(realPrep, bdPool, "Bangladeshi additions");

const ficPrep = prepareData({ fictional });
runNamed(ficPrep, FAMOUS_FICTIONAL, "Famous fictional");
runRandom(ficPrep, ficPrep.people.slice(0, 1000), "fictional top 1,000");
runRandom(ficPrep, ficPrep.people, "fictional all 50,000");

const mixedPrep = prepareData({ real, fictional });
runRandom(mixedPrep, mixedPrep.people, "mixed all 150,000");

console.log(`\n--- Question kinds (${gamesPlayed} games) ---`);
const sorted = [...kindTotals.entries()].sort((a, b) => b[1] - a[1]);
for (const [kind, n] of sorted) {
  console.log(`${kind}: ${(n / gamesPlayed).toFixed(2)}/game`);
}
console.log(
  `Birth/debut family: avg ${(birthTotal / gamesPlayed).toFixed(2)}/game, max ${birthMax}`
);
