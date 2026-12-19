/**
 * Stateless game API (v5 server-side).
 *
 * The client sends the pool choice plus the full answer history on
 * every request; the server replays it against the cached dataset
 * and returns the next question, a guess, or the candidate list.
 * The phone downloads no dataset at all — each answer is one small
 * request/response, which keeps the game playable on slow mobile
 * connections and well inside free hosting limits.
 *
 * POST { pool, history: [{key, answer}], rejected: [qid], learned }
 *   -> { type: "question", question: {key, kind, textBn, textEn}, ... }
 *   -> { type: "guess", person, ... }
 *   -> { type: "candidates", candidates: [person, ...], ... }
 * GET  -> metadata (counts + learn-form dictionaries), also warms cache
 */
import { Game, ANSWERS } from "../../../lib/engine.js";
import { questionText } from "../../../lib/questions.js";
import { getPrepared, getMeta } from "../../../lib/server-data.js";

export const runtime = "nodejs";
export const maxDuration = 30;

const MAX_QUESTIONS = 30;
const MAX_HISTORY = 40;
const MAX_REJECTED = 10;
const MAX_LEARNED = 50;

function serializePerson(person, probability = null) {
  return {
    qid: person.qid,
    nameEn: person.nameEn,
    nameBn: person.nameBn,
    descEn: person.descEn,
    descBn: person.descBn,
    image: person.image || "",
    alias: person.alias || "",
    pool: person.pool,
    medium: person.medium,
    probability,
  };
}

function sanitizeLearned(learned) {
  if (!Array.isArray(learned)) return [];
  return learned
    .filter(
      (l) =>
        l &&
        (l.pool === "real" || l.pool === "fictional") &&
        Array.isArray(l.row) &&
        typeof l.row[1] === "string" &&
        l.row[1].length <= 120
    )
    .slice(0, MAX_LEARNED)
    .map((l) => ({ pool: l.pool, row: l.row.slice(0, 16) }));
}


// Replay-state cache: the protocol is stateless (full history every
// request), but a warm instance can resume from the previous step of
// the same game instead of replaying every answer over 200k people.
// Keyed by pool + learned + rejected + history; LRU-capped.
const stateCache = new Map();
const MAX_STATES = 24;

function stateKey(pool, history, rejected, learned) {
  return `${pool}|${JSON.stringify(learned)}|${rejected.join(",")}|${history
    .map((h) => `${h.key}=${h.answer}`)
    .join(";")}`;
}

function snapshot(game) {
  return {
    logProb: Float64Array.from(game.logProb),
    asked: new Set(game.asked),
    history: game.history.map((h) => ({ key: h.key, answer: h.answer })),
    guessedWrong: new Set(game.guessedWrong),
    questionCount: game.questionCount,
  };
}

function restore(game, snap) {
  game.logProb = Float64Array.from(snap.logProb);
  game.asked = new Set(snap.asked);
  game.history = snap.history.map((h) => ({ ...h, logProbBefore: null }));
  game.guessedWrong = new Set(snap.guessedWrong);
  game.questionCount = snap.questionCount;
  game._topCache = null;
  game.normalize();
}

function replayGame(prepared, byQid, pool, history, rejected, learned) {
  const game = new Game(prepared, {
    maxQuestions: MAX_QUESTIONS,
    storeUndo: false,
  });
  // Try resuming from the previous step: one fewer answer, or one
  // fewer rejected guess (the guess-wrong step keeps the history).
  let resumed = false;
  if (history.length) {
    const prev = stateCache.get(
      stateKey(pool, history.slice(0, -1), rejected, learned)
    );
    if (prev) {
      restore(game, prev);
      const last = history[history.length - 1];
      game.answer(last.key, last.answer);
      resumed = true;
    }
  }
  if (!resumed && rejected.length) {
    const prev = stateCache.get(
      stateKey(pool, history, rejected.slice(0, -1), learned)
    );
    if (prev) {
      restore(game, prev);
      const idx = byQid.get(rejected[rejected.length - 1]);
      if (idx != null) game.markGuessWrong(idx);
      resumed = true;
    }
  }
  if (!resumed) {
    for (const qid of rejected) {
      const idx = byQid.get(qid);
      if (idx != null) game.markGuessWrong(idx);
    }
    for (const h of history) game.answer(h.key, h.answer);
  }
  const key = stateKey(pool, history, rejected, learned);
  stateCache.delete(key);
  stateCache.set(key, snapshot(game));
  while (stateCache.size > MAX_STATES) {
    stateCache.delete(stateCache.keys().next().value);
  }
  return game;
}

export async function GET() {
  const meta = await getMeta();
  // Warm the two single-pool caches in the background so the first
  // game request after a cold start is already fast.
  getPrepared("fictional")
    .then(() => getPrepared("real"))
    .catch(() => {});
  return Response.json(meta, {
    headers: { "Cache-Control": "public, max-age=3600" },
  });
}

export async function POST(request) {
  let body;
  try {
    body = await request.json();
  } catch {
    return Response.json({ error: "bad json" }, { status: 400 });
  }
  const pool = ["real", "fictional", "mixed"].includes(body.pool)
    ? body.pool
    : "mixed";
  const history = (Array.isArray(body.history) ? body.history : [])
    .filter(
      (h) =>
        h &&
        typeof h.key === "string" &&
        h.key.length <= 80 &&
        ANSWERS.includes(h.answer)
    )
    .slice(0, MAX_HISTORY);
  const rejected = (Array.isArray(body.rejected) ? body.rejected : [])
    .filter((q) => typeof q === "string" && q.length <= 40)
    .slice(0, MAX_REJECTED);
  const learned = sanitizeLearned(body.learned);

  const { prepared, byQid } = await getPrepared(pool, learned);
  const game = replayGame(prepared, byQid, pool, history, rejected, learned);

  const top = game.topCandidates(1)[0];
  const base = {
    questionsUsed: game.questionCount,
    confidence: top ? Math.round(top.probability * 100) : 0,
  };

  const guessCandidate =
    rejected.length < 3 ? game.shouldGuess() : null;
  if (guessCandidate && game.questionCount >= 4) {
    return Response.json({
      ...base,
      type: "guess",
      person: serializePerson(guessCandidate.person, guessCandidate.probability),
    });
  }
  if (game.questionCount >= MAX_QUESTIONS) {
    return Response.json({
      ...base,
      type: "candidates",
      candidates: game
        .topCandidates(8)
        .map((c) => serializePerson(c.person, c.probability)),
    });
  }
  const next = game.nextQuestion();
  if (!next) {
    if (rejected.length < 3 && top && game.questionCount >= 4) {
      return Response.json({
        ...base,
        type: "guess",
        person: serializePerson(top.person, top.probability),
      });
    }
    return Response.json({
      ...base,
      type: "candidates",
      candidates: game
        .topCandidates(8)
        .map((c) => serializePerson(c.person, c.probability)),
    });
  }
  return Response.json({
    ...base,
    type: "question",
    question: {
      key: next.key,
      kind: next.kind,
      textBn: questionText(next.key, prepared.data, "bn", pool),
      textEn: questionText(next.key, prepared.data, "en", pool),
    },
  });
}
