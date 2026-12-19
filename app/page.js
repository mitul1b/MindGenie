"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Game, prepareData, ANSWERS } from "../lib/engine";
import { questionText, bnDigits } from "../lib/questions";

const MAX_QUESTIONS = 30;
// Dataset shards (see scripts/shard-data.mjs). The manifest lists the
// same files; these defaults are the fallback if it fails to load.
// Dictionaries live in the first shard of each pool. Fictional merge
// order is 1 → 3 → 2 (fictional-2 holds the last half of the pool;
// fictional-3 is the second quarter) — merging numerically would
// scramble the fame ranking the engine's prior relies on.
const DEFAULT_SHARDS = {
  real: [
    "real-1.json", "real-2.json", "real-3.json", "real-4.json",
    "real-5.json", "real-6.json", "real-7.json", "real-8.json",
  ],
  fictional: ["fictional-1.json", "fictional-3.json", "fictional-2.json"],
};
const SHARD_MERGE_ORDER = { fictional: DEFAULT_SHARDS.fictional };
const LEARNED_KEY = "mindgenie-learned-v3";
const OLD_LEARNED_KEY = "mindgenie-learned-people";
// Avatar colour/icon per fictional medium (anime, movie/TV, cartoon,
// comics, game, book, other).
const MEDIUM_LABELS = [
  ["Anime / Manga", "অ্যানিমে / মাঙ্গা"], ["Movie / TV", "সিনেমা / টিভি"],
  ["Cartoon / Animation", "কার্টুন / অ্যানিমেশন"], ["Comics / Superhero", "কমিকস / সুপারহিরো"],
  ["Video Game", "ভিডিও গেম"], ["Book / Literature", "বই / সাহিত্য"], ["Other", "অন্যান্য"],
];
const MEDIUM_AVATAR = [
  ["#f472b6", "🌸"], ["#38bdf8", "🎬"], ["#facc15", "🐰"],
  ["#ef4444", "🦸"], ["#22c55e", "🎮"], ["#a78bfa", "📖"], ["#94a3b8", "✨"],
];

// Small hint chip showing what kind of question is being asked.
const KIND_HINT = {
  gender: ["👤", "পরিচয়", "Identity"],
  alive: ["💫", "বেঁচে আছেন কিনা", "Alive?"],
  domain: ["🌍", "কোন জগতের", "Which world"],
  category: ["🎭", "মূল পরিচয়", "Main identity"],
  occupation: ["💼", "পেশা", "Profession"],
  continent: ["🗺️", "মহাদেশ", "Continent"],
  country: ["🏳️", "দেশ", "Country"],
  sport: ["🏆", "খেলা", "Sport"],
  team: ["👕", "দল", "Team"],
  playingPosition: ["📍", "পজিশন", "Position"],
  genre: ["🎵", "ধারা", "Genre"],
  instrument: ["🎸", "বাদ্যযন্ত্র", "Instrument"],
  field: ["🔬", "কাজের ক্ষেত্র", "Field"],
  office: ["🏛️", "পদ", "Office"],
  party: ["🗳️", "রাজনৈতিক দল", "Party"],
  award: ["🏅", "পুরস্কার", "Award"],
  education: ["🎓", "পড়াশোনা", "Education"],
  employer: ["🏢", "কর্মস্থল", "Workplace"],
  memberOf: ["🤝", "সদস্যপদ", "Membership"],
  movement: ["🌊", "আন্দোলন/ধারা", "Movement"],
  religion: ["🕊️", "ধর্ম", "Religion"],
  era: ["⏳", "কোন যুগের", "Which era"],
  bornBefore: ["⏳", "কোন যুগের", "Which era"],
  medium: ["🎬", "কোন মাধ্যমের", "Which medium"],
  series: ["📺", "কোন সিরিজের", "Which series"],
  universe: ["🌌", "কোন জগতের", "Which universe"],
  species: ["🧬", "কী ধরনের প্রাণী", "What species"],
  role: ["🦸", "ভূমিকা", "Role"],
  ability: ["⚡", "ক্ষমতা", "Power"],
  creator: ["✍️", "স্রষ্টা", "Creator"],
  eponymous: ["⭐", "নামের চরিত্র কিনা", "Title character?"],
  work: ["🎬", "পরিচিত কাজ", "Known work"],
  combo: ["🧩", "একাধিক পরিচয়", "Multiple roles"],
  debutEra: ["⏳", "কোন যুগে এসেছে", "Debut era"],
};

const TEXT = {
  bn: {
    titleA: "মনের ",
    titleB: "জিন",
    subtitle: "মনে মনে বিখ্যাত একজন বাস্তব ব্যক্তি বা কাল্পনিক চরিত্রের কথা ভাবো — জিন প্রশ্ন করে অনুমান করবে তিনি কে!",
    how: [
      ["১", "বাস্তব ব্যক্তি বা কাল্পনিক চরিত্রের কথা ভাবো"],
      ["২", "জিনের প্রশ্নের সত্যি উত্তর দাও"],
      ["৩", "সর্বোচ্চ ৩০ প্রশ্নেই জিন ধরে ফেলবে!"],
    ],
    start: "খেলা শুরু করো ✨",
    loading: "জিন ঘুম থেকে উঠছে... তথ্য লোড হচ্ছে",
    peopleCount: (n) => `জিনের মাথায় এখন ${bnDigits(n.toLocaleString("en-IN"))} জন বিখ্যাত ব্যক্তি ও চরিত্রের তথ্য আছে`,
    firstQuestion: "তোমার চরিত্র কি বাস্তব মানুষ, নাকি কাল্পনিক?",
    firstReal: "🧑 বাস্তব মানুষ",
    firstFictional: "🦸 কাল্পনিক চরিত্র",
    firstDontKnow: "🤔 জানি না / দুটোই হতে পারে",
    loadingPool: "জিন তথ্য গুছিয়ে নিচ্ছে...",
    question: (n, max) => `প্রশ্ন ${bnDigits(n)} / ${bnDigits(max)}`,
    confidence: (p) => `জিনের আত্মবিশ্বাস ${bnDigits(p)}%`,
    answers: {
      yes: "হ্যাঁ",
      probablyYes: "সম্ভবত হ্যাঁ",
      dontKnow: "জানি না",
      probablyNo: "সম্ভবত না",
      no: "না",
    },
    back: "← পেছনে",
    restart: "↻ নতুন খেলা",
    guessIntro: "আমার মনে হয় তুমি যার কথা ভাবছ, তিনি হলেন...",
    guessAsk: "আমি কি ঠিক ধরেছি?",
    guessYes: "হ্যাঁ, ঠিক! 🎉",
    guessNo: "না, ভুল",
    correctTitle: "ধরে ফেলেছি! 🎉",
    correctText: (name, n) => `${name} — মাত্র ${bnDigits(n)}টা প্রশ্নেই জিন বুঝে গেছে!`,
    playAgain: "আবার খেলো",
    candidatesTitle: "জিন একটু দ্বিধায় আছে 🤔",
    candidatesText: "এদের মধ্যে কেউ কি তোমার চরিত্র? থাকলে তাকে বেছে নাও।",
    noneOfThem: "এদের কেউই না — জিনকে শেখাও",
    learnTitle: "জিনকে নতুন চরিত্র শেখাও 📚",
    learnText: "তুমি কার কথা ভেবেছিলে? তথ্য দিলে জিন তাকে মনে রাখবে, পরেরবার অনুমান করতে পারবে।",
    learnPool: "বাস্তব নাকি কাল্পনিক?",
    learnReal: "বাস্তব মানুষ",
    learnFictional: "কাল্পনিক চরিত্র",
    learnMedium: "কোন মাধ্যমের?",
    learnSeries: "কোন সিরিজ/গল্পের? (জানা থাকলে)",
    learnName: "নাম",
    learnGender: "লিঙ্গ",
    male: "পুরুষ",
    female: "নারী",
    learnAlive: "বেঁচে আছেন?",
    aliveYes: "হ্যাঁ",
    aliveNo: "না",
    learnBirth: "জন্মসাল (জানা থাকলে)",
    learnCountry: "দেশ",
    learnCategory: "মূল পরিচয়",
    choose: "বেছে নাও",
    learnSave: "জিনকে শেখাও",
    learnedTitle: "শিখে নিলাম! 🧞",
    learnedText: (name) => `${name}-কে জিন মনে রেখেছে। আবার খেললে এবার ধরে ফেলবে!`,
    footer:
      "তথ্য: Wikidata (CC0) • ছবি: Wikipedia/Wikimedia (কিছু ছবি fair-use thumbnail, অধিকার মূল মালিকের) • MindGenie একটি মৌলিক খেলা",
  },
  en: {
    titleA: "Mind",
    titleB: "Genie",
    subtitle: "Think of a famous real person or fictional character — the genie will ask questions and guess who it is!",
    how: [
      ["1", "Think of a real person or a fictional character"],
      ["2", "Answer the genie's questions honestly"],
      ["3", "The genie guesses within 30 questions!"],
    ],
    start: "Start playing ✨",
    loading: "The genie is waking up... loading data",
    peopleCount: (n) => `The genie knows ${n.toLocaleString()} famous people and characters`,
    firstQuestion: "Is your character a real person, or fictional?",
    firstReal: "🧑 A real person",
    firstFictional: "🦸 A fictional character",
    firstDontKnow: "🤔 Don't know / could be either",
    loadingPool: "The genie is gathering its thoughts...",
    question: (n, max) => `Question ${n} / ${max}`,
    confidence: (p) => `Genie confidence ${p}%`,
    answers: {
      yes: "Yes",
      probablyYes: "Probably yes",
      dontKnow: "Don't know",
      probablyNo: "Probably no",
      no: "No",
    },
    back: "← Back",
    restart: "↻ New game",
    guessIntro: "I think the person you are thinking of is...",
    guessAsk: "Am I right?",
    guessYes: "Yes, correct! 🎉",
    guessNo: "No, wrong",
    correctTitle: "Got it! 🎉",
    correctText: (name, n) => `${name} — the genie needed only ${n} questions!`,
    playAgain: "Play again",
    candidatesTitle: "The genie is a little unsure 🤔",
    candidatesText: "Is your character one of these? Pick them if so.",
    noneOfThem: "None of them — teach the genie",
    learnTitle: "Teach the genie a new character 📚",
    learnText: "Who were you thinking of? The genie will remember them for next time.",
    learnPool: "Real or fictional?",
    learnReal: "Real person",
    learnFictional: "Fictional character",
    learnMedium: "Which medium?",
    learnSeries: "Which series/story? (if known)",
    learnName: "Name",
    learnGender: "Gender",
    male: "Male",
    female: "Female",
    learnAlive: "Still alive?",
    aliveYes: "Yes",
    aliveNo: "No",
    learnBirth: "Birth year (if known)",
    learnCountry: "Country",
    learnCategory: "Main identity",
    choose: "Choose",
    learnSave: "Teach the genie",
    learnedTitle: "Learned it! 🧞",
    learnedText: (name) => `The genie will remember ${name}. Play again and it will guess them!`,
    footer:
      "Data: Wikidata (CC0) • Images: Wikipedia/Wikimedia (some are fair-use thumbnails, rights stay with their owners) • MindGenie is an original game",
  },
};

function Genie({ mood = "normal", size = 230 }) {
  const eyes =
    mood === "happy" ? (
      <>
        <path d="M78 108 q10 -12 20 0" stroke="#3b1470" strokeWidth="5" fill="none" strokeLinecap="round" />
        <path d="M142 108 q10 -12 20 0" stroke="#3b1470" strokeWidth="5" fill="none" strokeLinecap="round" />
      </>
    ) : mood === "surprised" ? (
      <>
        <circle cx="88" cy="106" r="9" fill="#fff" />
        <circle cx="152" cy="106" r="9" fill="#fff" />
        <circle cx="88" cy="107" r="4.5" fill="#3b1470" />
        <circle cx="152" cy="107" r="4.5" fill="#3b1470" />
      </>
    ) : (
      <>
        <ellipse cx="88" cy="106" rx="9" ry="11" fill="#fff" />
        <ellipse cx="152" cy="106" rx="9" ry="11" fill="#fff" />
        <circle cx={mood === "thinking" ? 92 : 88} cy="108" r="4.5" fill="#3b1470" />
        <circle cx={mood === "thinking" ? 156 : 152} cy="108" r="4.5" fill="#3b1470" />
      </>
    );
  const mouth =
    mood === "happy" ? (
      <path d="M96 140 q24 22 48 0" stroke="#3b1470" strokeWidth="5" fill="none" strokeLinecap="round" />
    ) : mood === "surprised" ? (
      <ellipse cx="120" cy="146" rx="10" ry="13" fill="#3b1470" />
    ) : mood === "thinking" ? (
      <path d="M104 148 q16 -6 32 0" stroke="#3b1470" strokeWidth="5" fill="none" strokeLinecap="round" />
    ) : (
      <path d="M100 142 q20 14 40 0" stroke="#3b1470" strokeWidth="5" fill="none" strokeLinecap="round" />
    );
  return (
    <svg width={size} height={size} viewBox="0 0 240 240" role="img" aria-label="MindGenie">
      <defs>
        <linearGradient id="smoke" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#a78bfa" />
          <stop offset="100%" stopColor="#7c3aed" stopOpacity="0.15" />
        </linearGradient>
        <linearGradient id="skin" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#8be9d8" />
          <stop offset="100%" stopColor="#2dd4bf" />
        </linearGradient>
        <linearGradient id="goldg" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#ffe29a" />
          <stop offset="100%" stopColor="#f0a832" />
        </linearGradient>
      </defs>
      {/* smoke tail */}
      <path d="M86 196 C70 214 96 222 112 214 C126 207 118 196 132 202 C150 210 168 198 154 188 L140 172 L100 172 Z" fill="url(#smoke)" />
      {/* body */}
      <path d="M74 176 C74 138 92 124 120 124 C148 124 166 138 166 176 C166 190 150 196 120 196 C90 196 74 190 74 176Z" fill="url(#skin)" />
      {/* vest */}
      <path d="M88 132 L120 168 L152 132 L158 176 C158 188 140 194 120 194 C100 194 82 188 82 176Z" fill="#5b21b6" opacity="0.9" />
      <path d="M88 132 L120 168 L152 132" stroke="url(#goldg)" strokeWidth="6" fill="none" strokeLinecap="round" />
      {/* arms */}
      <path d="M78 142 C52 150 40 132 46 114" stroke="#2dd4bf" strokeWidth="17" fill="none" strokeLinecap="round" />
      <path d="M162 142 C188 150 200 132 194 114" stroke="#2dd4bf" strokeWidth="17" fill="none" strokeLinecap="round" />
      <circle cx="46" cy="110" r="11" fill="#8be9d8" />
      <circle cx="194" cy="110" r="11" fill="#8be9d8" />
      {/* bracelets */}
      <circle cx="58" cy="140" r="9" fill="none" stroke="url(#goldg)" strokeWidth="5" />
      <circle cx="182" cy="140" r="9" fill="none" stroke="url(#goldg)" strokeWidth="5" />
      {/* head */}
      <ellipse cx="120" cy="104" rx="52" ry="50" fill="url(#skin)" />
      {/* ears */}
      <path d="M68 104 L44 92 L62 122Z" fill="#2dd4bf" />
      <path d="M172 104 L196 92 L178 122Z" fill="#2dd4bf" />
      {/* beard */}
      <path d="M92 138 C100 162 112 170 120 182 C128 170 140 162 148 138 C138 150 102 150 92 138Z" fill="#134e4a" opacity="0.85" />
      {/* cheeks */}
      <ellipse cx="82" cy="128" rx="10" ry="6" fill="#f9a8d4" opacity="0.65" />
      <ellipse cx="158" cy="128" rx="10" ry="6" fill="#f9a8d4" opacity="0.65" />
      {eyes}
      {/* brows */}
      <path d="M76 90 q12 -8 24 -2" stroke="#134e4a" strokeWidth="5" fill="none" strokeLinecap="round" />
      <path d="M140 88 q12 -6 24 2" stroke="#134e4a" strokeWidth="5" fill="none" strokeLinecap="round" />
      {mouth}
      {/* turban */}
      <path d="M64 74 C64 34 92 20 120 20 C148 20 176 34 176 74 C176 86 150 92 120 92 C90 92 64 86 64 74Z" fill="#7c3aed" />
      <path d="M64 74 C90 60 150 60 176 74 C176 86 150 92 120 92 C90 92 64 86 64 74Z" fill="#5b21b6" />
      <path d="M84 34 C104 24 136 24 156 34" stroke="#a78bfa" strokeWidth="6" fill="none" strokeLinecap="round" />
      {/* turban jewel */}
      <circle cx="120" cy="66" r="13" fill="url(#goldg)" />
      <path d="M120 56 L128 66 L120 78 L112 66Z" fill="#e11d48" />
      {/* feather */}
      <path d="M150 30 C168 6 190 4 198 10 C190 26 172 36 154 40Z" fill="#2dd4bf" />
      {/* lamp */}
      <g transform="translate(88 206)">
        <ellipse cx="32" cy="16" rx="34" ry="10" fill="url(#goldg)" />
        <path d="M62 12 L84 4 L66 20Z" fill="#f0a832" />
        <path d="M2 12 C-10 6 -12 -4 -4 -8" stroke="#f0a832" strokeWidth="5" fill="none" strokeLinecap="round" />
        <rect x="24" y="2" width="16" height="7" rx="3" fill="#b45309" />
      </g>
      {/* sparkles */}
      <path d="M36 52 l3 8 8 3 -8 3 -3 8 -3 -8 -8 -3 8 -3Z" fill="#f5c542" />
      <path d="M204 70 l2.5 7 7 2.5 -7 2.5 -2.5 7 -2.5 -7 -7 -2.5 7 -2.5Z" fill="#ffe29a" />
      <path d="M196 160 l2 6 6 2 -6 2 -2 6 -2 -6 -6 -2 6 -2Z" fill="#f5c542" />
    </svg>
  );
}

function PersonPhoto({ person, className, fallbackClassName }) {
  const [failedFor, setFailedFor] = useState(null);
  const failed = failedFor === person.qid;
  const initial = (person.nameEn || "?").trim().charAt(0).toUpperCase();
  if (!person.image || failed) {
    const avatar =
      person.pool === "fictional" ? MEDIUM_AVATAR[person.medium ?? 6] : null;
    return (
      <div
        className={fallbackClassName}
        style={avatar ? { background: avatar[0] } : undefined}
        title={person.nameEn}
      >
        {avatar ? avatar[1] : initial}
      </div>
    );
  }
  const src = person.image.startsWith("http")
    ? person.image
    : `https://commons.wikimedia.org/wiki/Special:FilePath/${encodeURIComponent(
        person.image
      )}?width=440`;
  return (
    // Plain <img>: images come from Wikimedia Commons at runtime.
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={src}
      alt={person.nameEn}
      className={className}
      onError={() => setFailedFor(person.qid)}
      loading="lazy"
      referrerPolicy="no-referrer"
    />
  );
}

export default function Home() {
  const [lang, setLang] = useState("bn");
  const t = TEXT[lang];
  const [manifest, setManifest] = useState(null);
  const [pool, setPool] = useState("mixed"); // real|fictional|mixed
  const [prepared, setPrepared] = useState(null);
  const [screen, setScreen] = useState("loading"); // loading|home|first|loadingPool|playing|guess|correct|candidates|learn|learned
  const [question, setQuestion] = useState(null);
  const [guess, setGuess] = useState(null);
  const [candidates, setCandidates] = useState([]);
  const [finalPerson, setFinalPerson] = useState(null);
  const [questionsUsed, setQuestionsUsed] = useState(0);
  const [confidence, setConfidence] = useState(0);
  const [learnForm, setLearnForm] = useState({
    name: "",
    pool: "real",
    gender: "1",
    alive: "yes",
    birth: "",
    country: "",
    category: "",
    medium: "0",
    series: "",
  });
  const gameRef = useRef(null);
  const guessesMadeRef = useRef(0);
  const poolCacheRef = useRef({}); // poolChoice -> prepared
  const rawCacheRef = useRef({}); // 'real'|'fictional' -> merged raw json
  const manifestRef = useRef(null);

  useEffect(() => {
    let cancelled = false;
    fetch("/data/manifest.json")
      .then((r) => r.json())
      .then((json) => {
        if (cancelled) return;
        manifestRef.current = json;
        setManifest(json);
        setScreen("home");
      })
      .catch(() => {
        if (!cancelled) {
          setManifest({ total: 200000, real: 125000, fictional: 75000 });
          setScreen("home");
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Characters the genie learned on this device (v3 format, with
  // migration of v1/v2 learned real people).
  const loadLearned = useCallback(() => {
    try {
      const v3 = JSON.parse(localStorage.getItem(LEARNED_KEY) || "[]");
      if (Array.isArray(v3) && v3.length) return v3;
      const old = JSON.parse(localStorage.getItem(OLD_LEARNED_KEY) || "[]");
      if (Array.isArray(old)) return old.map((row) => ({ pool: "real", row }));
    } catch {
      /* ignore */
    }
    return [];
  }, []);

  const fetchPool = useCallback(
    async (choice) => {
      if (poolCacheRef.current[choice]) return poolCacheRef.current[choice];
      const load = async (name) => {
        if (!rawCacheRef.current[name]) {
          // Fetch this pool's shards in parallel and merge them back
          // into the single-object shape prepareData() expects.
          let files =
            manifestRef.current?.shards?.[name] || DEFAULT_SHARDS[name];
          // The manifest lists shards numerically; merge in pool order
          // (fictional: 1 → 3 → 2) so the fame ranking stays intact.
          const order = SHARD_MERGE_ORDER[name];
          if (order) {
            files = [...files].sort(
              (a, b) => order.indexOf(a) - order.indexOf(b)
            );
          }
          const arrayKey = name === "real" ? "people" : "characters";
          const shards = await Promise.all(
            files.map(async (file) => {
              const r = await fetch(`/data/${file}`);
              if (!r.ok) throw new Error(`data shard ${file}: ${r.status}`);
              return r.json();
            })
          );
          const merged = { ...shards[0] };
          merged[arrayKey] = shards.flatMap((s) => s[arrayKey]);
          rawCacheRef.current[name] = merged;
        }
        return rawCacheRef.current[name];
      };
      const learned = loadLearned();
      let real = null;
      let fictional = null;
      if (choice === "real" || choice === "mixed") {
        const raw = await load("real");
        const rows = learned.filter((l) => l.pool === "real").map((l) => l.row);
        real = rows.length ? { ...raw, people: [...rows, ...raw.people] } : raw;
      }
      if (choice === "fictional" || choice === "mixed") {
        const raw = await load("fictional");
        const rows = learned
          .filter((l) => l.pool === "fictional")
          .map((l) => l.row);
        fictional = rows.length
          ? { ...raw, characters: [...rows, ...raw.characters] }
          : raw;
      }
      const prep = prepareData({ real, fictional });
      poolCacheRef.current[choice] = prep;
      return prep;
    },
    [loadLearned]
  );

  const advance = useCallback(() => {
    const game = gameRef.current;
    if (!game) return;
    const top = game.topCandidates(1)[0];
    setConfidence(top ? Math.round(top.probability * 100) : 0);
    setQuestionsUsed(game.questionCount);
    const guessCandidate =
      guessesMadeRef.current < 3 ? game.shouldGuess() : null;
    if (guessCandidate && game.questionCount >= 4) {
      setGuess(guessCandidate);
      setScreen("guess");
      return;
    }
    if (game.questionCount >= MAX_QUESTIONS) {
      setCandidates(game.topCandidates(8));
      setScreen("candidates");
      return;
    }
    const next = game.nextQuestion();
    if (!next) {
      // No branch-consistent question left: guess the leader before
      // falling back to the candidates screen.
      if (guessesMadeRef.current < 3 && top && game.questionCount >= 4) {
        setGuess(top);
        setScreen("guess");
        return;
      }
      setCandidates(game.topCandidates(8));
      setScreen("candidates");
      return;
    }
    setQuestion(next);
    setScreen("playing");
  }, []);

  // The genie's very first question: real or fictional?
  const startGame = useCallback(() => {
    setGuess(null);
    setFinalPerson(null);
    setScreen("first");
  }, []);

  const choosePool = useCallback(
    async (choice) => {
      setPool(choice);
      setScreen("loadingPool");
      try {
        const prep = await fetchPool(choice);
        setPrepared(prep);
        gameRef.current = new Game(prep, { maxQuestions: MAX_QUESTIONS });
        guessesMadeRef.current = 0;
        setGuess(null);
        setFinalPerson(null);
        advance();
      } catch {
        setScreen("home");
      }
    },
    [fetchPool, advance]
  );

  const answer = (ans) => {
    const game = gameRef.current;
    if (!game || !question) return;
    game.answer(question.key, ans);
    advance();
  };

  const goBack = () => {
    const game = gameRef.current;
    if (!game) return;
    if (game.undo()) {
      const next = game.nextQuestion();
      setQuestion(next);
      setQuestionsUsed(game.questionCount);
      const top = game.topCandidates(1)[0];
      setConfidence(top ? Math.round(top.probability * 100) : 0);
      setScreen("playing");
    }
  };

  const guessRight = () => {
    setFinalPerson(guess.person);
    setQuestionsUsed(gameRef.current.questionCount);
    setScreen("correct");
  };

  const guessWrong = () => {
    const game = gameRef.current;
    guessesMadeRef.current++;
    game.markGuessWrong(guess.person.index);
    setGuess(null);
    if (game.questionCount >= MAX_QUESTIONS || guessesMadeRef.current >= 3) {
      setCandidates(game.topCandidates(8));
      setScreen("candidates");
    } else {
      advance();
    }
  };

  const pickCandidate = (person) => {
    setFinalPerson(person);
    setQuestionsUsed(gameRef.current.questionCount);
    setScreen("correct");
  };

  const saveLearned = (e) => {
    e.preventDefault();
    if (!learnForm.name.trim()) return;
    const birth = learnForm.birth ? parseInt(learnForm.birth, 10) : null;
    const isFictional = learnForm.pool === "fictional";
    const row = isFictional
      ? [
          `local-${Date.now()}`,
          learnForm.name.trim(),
          "",
          learnForm.series.trim()
            ? lang === "bn"
              ? `${learnForm.series.trim()}-এর চরিত্র`
              : `Character from ${learnForm.series.trim()}`
            : lang === "bn"
              ? "জিনের শেখা নতুন চরিত্র"
              : "A character the genie learned",
          "",
          Number(learnForm.gender),
          Number.isFinite(birth) ? birth : null,
          170, // fame boost so the genie can find them again
          "",
          Number(learnForm.medium),
          [],
        ]
      : [
          `local-${Date.now()}`,
          learnForm.name.trim(),
          "",
          lang === "bn" ? "জিনের শেখা নতুন ব্যক্তি" : "A person the genie learned",
          "",
          Number(learnForm.gender),
          Number.isFinite(birth) ? birth : null,
          learnForm.alive === "yes" ? null : birth ? birth + 60 : 2000,
          170,
          "",
          learnForm.country !== "" ? [Number(learnForm.country)] : [],
          [],
          [],
          learnForm.category !== "" ? [Number(learnForm.category)] : [],
          [],
        ];
    try {
      const learned = loadLearned();
      learned.unshift({ pool: learnForm.pool, row });
      localStorage.setItem(LEARNED_KEY, JSON.stringify(learned.slice(0, 200)));
    } catch {
      /* ignore */
    }
    poolCacheRef.current = {}; // re-prepare with the learned character
    setFinalPerson({ nameEn: learnForm.name.trim(), nameBn: "" });
    setScreen("learned");
  };

  const displayName = (person) => {
    const base = lang === "bn" ? person.nameBn || person.nameEn : person.nameEn;
    const alias = Array.isArray(person.alias) ? person.alias[0] : person.alias;
    // Well-known alias (Nagato -> Pain) helps the user recognise the guess.
    if (alias && !base.toLowerCase().includes(String(alias).toLowerCase())) {
      return `${base} (${alias})`;
    }
    return base;
  };
  const displayDesc = (person) =>
    lang === "bn" ? person.descBn || person.descEn : person.descEn;

  const mood =
    screen === "correct" || screen === "learned"
      ? "happy"
      : screen === "guess"
        ? "surprised"
        : screen === "playing" && questionsUsed > 12
          ? "thinking"
          : "normal";

  return (
    <main className="wrap">
      <div className="stars" />
      <div className="topbar">
        <div className="logo">
          Mind<span className="gold">Genie</span> 🧞
        </div>
        <div className="lang-toggle">
          <button
            className={lang === "bn" ? "active" : ""}
            onClick={() => setLang("bn")}
          >
            বাংলা
          </button>
          <button
            className={lang === "en" ? "active" : ""}
            onClick={() => setLang("en")}
          >
            English
          </button>
        </div>
      </div>

      {screen === "loading" && (
        <div className="hero">
          <div className="genie-stage">
            <div className="genie-float">
              <Genie mood="thinking" />
            </div>
          </div>
          <p>
            <span className="loading-lamp">🪔</span>
            <br />
            {t.loading}
          </p>
        </div>
      )}

      {screen === "home" && (
        <>
          <div className="hero">
            <h1>
              {t.titleA}
              <span className="gold">{t.titleB}</span>
            </h1>
            <p>{t.subtitle}</p>
          </div>
          <div className="genie-stage">
            <div className="genie-float">
              <Genie mood="happy" size={260} />
            </div>
          </div>
          {manifest && <p className="center" style={{ color: "var(--gold-soft)", fontWeight: 700 }}>{t.peopleCount(manifest.total)}</p>}
          <div className="howto">
            {t.how.map(([n, text]) => (
              <div key={n}>
                <b>{n}</b>
                {text}
              </div>
            ))}
          </div>
          <div className="center mt">
            <button className="btn btn-gold" onClick={startGame}>
              {t.start}
            </button>
          </div>
        </>
      )}

      {(screen === "first" || screen === "loadingPool") && (
        <>
          <div className="genie-stage">
            <div className="genie-float">
              <Genie mood="thinking" size={210} />
            </div>
          </div>
          <div className="card center">
            <div className="kind-hint">🧞 {lang === "bn" ? "প্রথম প্রশ্ন" : "First question"}</div>
            <div className="question">{t.firstQuestion}</div>
            {screen === "loadingPool" ? (
              <p>
                <span className="loading-lamp">🪔</span>
                <br />
                {t.loadingPool}
              </p>
            ) : (
              <div className="answers">
                <button className="answer-btn a-yes" onClick={() => choosePool("real")}>
                  {t.firstReal}
                </button>
                <button className="answer-btn a-probablyYes" onClick={() => choosePool("fictional")}>
                  {t.firstFictional}
                </button>
                <button className="answer-btn a-dontKnow" onClick={() => choosePool("mixed")}>
                  {t.firstDontKnow}
                </button>
              </div>
            )}
          </div>
        </>
      )}

      {screen === "playing" && question && (
        <>
          <div className="genie-stage">
            <div className="genie-float">
              <Genie mood={mood} size={190} />
            </div>
          </div>
          <div className="card">
            <div className="progress-row">
              <span>{t.question(questionsUsed + 1, MAX_QUESTIONS)}</span>
              <span className="confidence">{t.confidence(confidence)}</span>
            </div>
            <div className="progress">
              <div style={{ width: `${(questionsUsed / MAX_QUESTIONS) * 100}%` }} />
            </div>
            {KIND_HINT[question.kind] && (
              <div className="kind-hint">
                {KIND_HINT[question.kind][0]}{" "}
                {KIND_HINT[question.kind][lang === "bn" ? 1 : 2]}
              </div>
            )}
            <div className="question" key={question.key + questionsUsed}>
              {questionText(question.key, prepared?.data, lang, pool)}
            </div>
            <div className="answers">
              {ANSWERS.map((ans) => (
                <button
                  key={ans}
                  className={`answer-btn a-${ans}`}
                  onClick={() => answer(ans)}
                >
                  {t.answers[ans]}
                </button>
              ))}
            </div>
            <div className="controls">
              <button className="btn btn-ghost" onClick={goBack} disabled={questionsUsed === 0}>
                {t.back}
              </button>
              <button className="btn btn-ghost" onClick={startGame}>
                {t.restart}
              </button>
            </div>
          </div>
        </>
      )}

      {screen === "guess" && guess && (
        <>
          <div className="genie-stage">
            <div className="genie-float">
              <Genie mood="surprised" size={180} />
            </div>
          </div>
          <div className="card center">
            <p style={{ color: "var(--muted)", fontSize: 18 }}>{t.guessIntro}</p>
            <div className="mt">
              <PersonPhoto
                person={guess.person}
                className="guess-photo"
                fallbackClassName="avatar-fallback"
              />
            </div>
            <div className="guess-name">{displayName(guess.person)}</div>
            {lang === "bn" && guess.person.nameBn && (
              <div style={{ color: "var(--muted)" }}>{guess.person.nameEn}</div>
            )}
            {guess.person.pool === "fictional" && (
              <div className="kind-hint">
                {MEDIUM_AVATAR[guess.person.medium ?? 6][1]}{" "}
                {MEDIUM_LABELS[guess.person.medium ?? 6][lang === "bn" ? 1 : 0]}
              </div>
            )}
            <div className="guess-desc">{displayDesc(guess.person)}</div>
            <p className="mt" style={{ fontSize: 20, fontWeight: 700 }}>{t.guessAsk}</p>
            <div className="yesno">
              <button className="btn btn-gold" onClick={guessRight}>{t.guessYes}</button>
              <button className="btn btn-ghost" onClick={guessWrong}>{t.guessNo}</button>
            </div>
          </div>
        </>
      )}

      {(screen === "correct" || screen === "learned") && finalPerson && (
        <>
          <div className="genie-stage">
            <div className="genie-float">
              <Genie mood="happy" size={230} />
            </div>
          </div>
          <div className="card center">
            <div className="confetti">✨🎉✨</div>
            <h2 className="guess-name">
              {screen === "correct" ? t.correctTitle : t.learnedTitle}
            </h2>
            {screen === "correct" && finalPerson.image !== undefined && (
              <div className="mt">
                <PersonPhoto
                  person={finalPerson}
                  className="guess-photo"
                  fallbackClassName="avatar-fallback"
                />
              </div>
            )}
            <p className="guess-desc mt">
              {screen === "correct"
                ? t.correctText(displayName(finalPerson), questionsUsed)
                : t.learnedText(finalPerson.nameEn)}
            </p>
            <div className="mt">
              <button className="btn btn-gold" onClick={startGame}>{t.playAgain}</button>
            </div>
          </div>
        </>
      )}

      {screen === "candidates" && (
        <>
          <div className="genie-stage">
            <div className="genie-float">
              <Genie mood="thinking" size={180} />
            </div>
          </div>
          <div className="card">
            <h2 className="center" style={{ fontSize: 28 }}>{t.candidatesTitle}</h2>
            <p className="center" style={{ color: "var(--muted)" }}>{t.candidatesText}</p>
            <div className="candidates">
              {candidates.map(({ person, probability }) => (
                <button
                  key={person.qid}
                  className="candidate"
                  onClick={() => pickCandidate(person)}
                >
                  <PersonPhoto
                    person={person}
                    className=""
                    fallbackClassName="mini-avatar"
                  />
                  <div className="cname">{displayName(person)}</div>
                  <div className="cprob">{Math.round(probability * 100)}%</div>
                </button>
              ))}
            </div>
            <div className="center mt">
              <button
                className="btn btn-gold"
                onClick={() => {
                  setLearnForm((f) => ({
                    ...f,
                    pool: pool === "fictional" ? "fictional" : "real",
                  }));
                  setScreen("learn");
                }}
              >
                {t.noneOfThem}
              </button>
            </div>
          </div>
        </>
      )}

      {screen === "learn" && (
        <div className="card">
          <h2 className="center" style={{ fontSize: 28 }}>{t.learnTitle}</h2>
          <p className="center" style={{ color: "var(--muted)" }}>{t.learnText}</p>
          <form className="learn-form" onSubmit={saveLearned}>
            <label>
              {t.learnName}
              <input
                required
                value={learnForm.name}
                onChange={(e) => setLearnForm({ ...learnForm, name: e.target.value })}
                placeholder={lang === "bn" ? "যেমন: সাকিব আল হাসান" : "e.g. Shakib Al Hasan"}
              />
            </label>
            <label>
              {t.learnPool}
              <select
                value={learnForm.pool}
                onChange={(e) => setLearnForm({ ...learnForm, pool: e.target.value })}
              >
                <option value="real">{t.learnReal}</option>
                <option value="fictional">{t.learnFictional}</option>
              </select>
            </label>
            <div className="form-grid">
              <label>
                {t.learnGender}
                <select
                  value={learnForm.gender}
                  onChange={(e) => setLearnForm({ ...learnForm, gender: e.target.value })}
                >
                  <option value="1">{t.male}</option>
                  <option value="2">{t.female}</option>
                </select>
              </label>
              {learnForm.pool === "real" && (
              <label>
                {t.learnAlive}
                <select
                  value={learnForm.alive}
                  onChange={(e) => setLearnForm({ ...learnForm, alive: e.target.value })}
                >
                  <option value="yes">{t.aliveYes}</option>
                  <option value="no">{t.aliveNo}</option>
                </select>
              </label>
              )}
              <label>
                {t.learnBirth}
                <input
                  type="number"
                  min="0"
                  max="2026"
                  value={learnForm.birth}
                  onChange={(e) => setLearnForm({ ...learnForm, birth: e.target.value })}
                  placeholder="1990"
                />
              </label>
              {learnForm.pool === "real" && prepared?.data?.real && (
              <label>
                {t.learnCountry}
                <select
                  value={learnForm.country}
                  onChange={(e) => setLearnForm({ ...learnForm, country: e.target.value })}
                >
                  <option value="">{t.choose}</option>
                  {prepared.data.real.countries
                    .map((c, i) => ({ label: lang === "bn" ? c[1] || c[0] : c[0], i }))
                    .sort((a, b) => a.label.localeCompare(b.label))
                    .map(({ label, i }) => (
                      <option key={i} value={i}>{label}</option>
                    ))}
                </select>
              </label>
              )}
            </div>
            {learnForm.pool === "real" && prepared?.data?.real && (
              <label>
                {t.learnCategory}
                <select
                  value={learnForm.category}
                  onChange={(e) => setLearnForm({ ...learnForm, category: e.target.value })}
                >
                  <option value="">{t.choose}</option>
                  {prepared.data.real.categories.map((c, i) => (
                    <option key={i} value={i}>{lang === "bn" ? c[1] : c[0]}</option>
                  ))}
                </select>
              </label>
            )}
            {learnForm.pool === "fictional" && (
              <>
                <label>
                  {t.learnMedium}
                  <select
                    value={learnForm.medium}
                    onChange={(e) => setLearnForm({ ...learnForm, medium: e.target.value })}
                  >
                    {MEDIUM_LABELS.map((c, i) => (
                      <option key={i} value={i}>{lang === "bn" ? c[1] : c[0]}</option>
                    ))}
                  </select>
                </label>
                <label>
                  {t.learnSeries}
                  <input
                    value={learnForm.series}
                    onChange={(e) => setLearnForm({ ...learnForm, series: e.target.value })}
                    placeholder={lang === "bn" ? "যেমন: Naruto" : "e.g. Naruto"}
                  />
                </label>
              </>
            )}
            <div className="center">
              <button className="btn btn-gold" type="submit">{t.learnSave}</button>
            </div>
          </form>
        </div>
      )}

      <div className="footer">{t.footer}</div>
    </main>
  );
}
