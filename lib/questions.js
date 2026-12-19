/**
 * Bilingual (Bangla/English) question templates for engine attribute keys.
 *
 * v3: data is { real, fictional }; dictionary values in keys are
 * namespaced ("country:r12", "series:f34"). The `pool` argument
 * ("real" | "fictional" | "mixed") picks the right noun
 * (ব্যক্তি / চরিত্র, person / character).
 */

const bnDigits = (s) =>
  String(s).replace(/\d/g, (d) => "০১২৩৪৫৬৭৮৯"[Number(d)]);

function label(pair, lang) {
  if (!pair) return "";
  const [en, bn] = pair;
  return lang === "bn" ? bn || en : en;
}

// Common fictional tag labels with no Bangla label in the dataset:
// translate them here so Bangla questions read cleanly (v4).
const LABEL_BN = {
  "fictional ninja": "নিনজা",
  superhero: "সুপারহিরো",
  supervillain: "সুপারভিলেন",
  "player character": "গেমের খেলার চরিত্র",
  "non-player character": "গেমের পার্শ্বচরিত্র",
  "cameo appearance": "অতিথি চরিত্র",
  boss: "বস চরিত্র",
  "high school student": "স্কুলের ছাত্র/ছাত্রী",
  student: "ছাত্র/ছাত্রী",
  "police officer": "পুলিশ অফিসার",
  pirate: "জলদস্যু",
  magician: "জাদুকর",
  soldier: "সৈনিক",
  criminal: "অপরাধী",
  scientist: "বিজ্ঞানী",
  politician: "রাজনীতিবিদ",
  vigilante: "নিজে আইন হাতে নেওয়া যোদ্ধা",
  swordfighter: "তলোয়ারযোদ্ধা",
  murderer: "হত্যাকারী",
  teacher: "শিক্ষক",
  human: "মানুষ",
  humanoid: "মানবাকৃতির প্রাণী",
  mutant: "মিউট্যান্ট",
  alien: "ভিনগ্রহী",
  demon: "দানব",
  dog: "কুকুর",
  cat: "বিড়াল",
  deity: "দেবতা",
  robot: "রোবট",
  vampire: "ভ্যাম্পায়ার",
  wizard: "জাদুকর",
  witch: "ডাইনি/জাদুকরী",
  metahuman: "অতিমানব",
  "fantasy anime and manga": "ফ্যান্টাসি অ্যানিমে/মাঙ্গা",
  "action anime and manga": "অ্যাকশন অ্যানিমে/মাঙ্গা",
  "adventure anime and manga": "অ্যাডভেঞ্চার অ্যানিমে/মাঙ্গা",
  "drama television series": "টিভি নাটক",
  "soap opera": "সোপ অপেরা ধারাবাহিক",
  "comedy television series": "কমেডি টিভি ধারাবাহিক",
  "adventure film": "অ্যাডভেঞ্চার সিনেমা",
  fantasy: "ফ্যান্টাসি",
  "action film": "অ্যাকশন সিনেমা",
  "science fiction television series": "বিজ্ঞান কল্পকাহিনীর টিভি ধারাবাহিক",
  "comedy anime and manga": "কমেডি অ্যানিমে/মাঙ্গা",
  "comedy film": "কমেডি সিনেমা",
};

function tagLabel(v, d, lang) {
  // v = { pool: 'r'|'f', idx } ; tag rows are [typeIdx, en, bn]
  const dict = v.pool === "f" ? d.fictional : d.real;
  const row = dict?.tags?.[v.idx];
  if (!row) return "";
  if (lang === "bn") return row[2] || LABEL_BN[row[1]] || row[1];
  // English questions read better without the "fictional" prefix.
  return row[1] === "fictional ninja" ? "ninja" : row[1];
}

const ERA_TEXT = {
  ancientMedieval: ["before the year 1500", "১৫০০ সালের আগে"],
  earlyModern: ["between 1500 and 1799", "১৫০০ থেকে ১৭৯৯ সালের মধ্যে"],
  "1800s": ["in the 1800s", "১৮০০-এর শতকে"],
  "1900to1949": ["between 1900 and 1949", "১৯০০ থেকে ১৯৪৯ সালের মধ্যে"],
  "1950to1979": ["between 1950 and 1979", "১৯৫০ থেকে ১৯৭৯ সালের মধ্যে"],
  "1980to1999": ["between 1980 and 1999", "১৯৮০ থেকে ১৯৯৯ সালের মধ্যে"],
  "2000s": ["in 2000 or later", "২০০০ সাল বা তার পরে"],
};

const DEBUT_ERA_TEXT = {
  before1900: ["before 1900", "১৯০০ সালের আগে"],
  "1900to1949": ["between 1900 and 1949", "১৯০০ থেকে ১৯৪৯ সালের মধ্যে"],
  "1950to1979": ["between 1950 and 1979", "১৯৫০ থেকে ১৯৭৯ সালের মধ্যে"],
  "1980to1999": ["between 1980 and 1999", "১৯৮০ থেকে ১৯৯৯ সালের মধ্যে"],
  "2000s": ["in the 2000s", "২০০০-এর দশকে"],
  "2010s": ["in the 2010s", "২০১০-এর দশকে"],
  "2020s": ["in the 2020s", "২০২০-এর দশকে"],
};

const DOMAIN_TEXT = {
  sports: ["the world of sports", "খেলাধুলার জগতের"],
  entertainment: ["film, music or entertainment", "সিনেমা, গান বা বিনোদনের"],
  arts: ["art or literature", "শিল্প বা সাহিত্যের"],
  politics: ["politics, royalty or the military", "রাজনীতি, রাজপরিবার বা সামরিক ক্ষেত্রের"],
  religion: ["religion", "ধর্মের"],
  science: ["science or technology", "বিজ্ঞান বা প্রযুক্তির"],
  humanities: ["philosophy or history", "দর্শন বা ইতিহাসের"],
  business: ["business", "ব্যবসার"],
  exploration: ["exploration", "অভিযানের"],
  medicine: ["medicine", "চিকিৎসা ক্ষেত্রের"],
  media: ["journalism or media", "সাংবাদিকতা বা মিডিয়ার"],
  activism: ["activism, law or social work", "আন্দোলন, আইন বা সমাজসেবার"],
  education: ["education or economics", "শিক্ষা বা অর্থনীতির"],
  food: ["cooking or food", "রান্না বা খাবারের"],
};

// Each template: (value, data, lang, noun) => text
// noun = { en: "person"|"character", bn: "ব্যক্তি"|"চরিত্র" }
const TEMPLATES = {
  gender: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn} কি ${v === "male" ? "পুরুষ" : "নারী"}?`
      : `Is your ${noun.en} ${v === "male" ? "male" : "female"}?`,
  alive: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn} কি এখনো বেঁচে আছেন?`
      : `Is your ${noun.en} still alive?`,
  bornBefore: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn}র জন্ম কি ${bnDigits(v)} সালের আগে?`
      : `Was your ${noun.en} born before ${v}?`,
  era: (v, d, lang, noun) => {
    const [en, bn] = ERA_TEXT[v] || ["long ago", "অনেক আগে"];
    return lang === "bn"
      ? `তোমার ${noun.bn}র জন্ম কি ${bn}?`
      : `Was your ${noun.en} born ${en}?`;
  },
  debutEra: (v, d, lang, noun) => {
    const [en, bn] = DEBUT_ERA_TEXT[v] || ["long ago", "অনেক আগে"];
    return lang === "bn"
      ? `তোমার চরিত্রটি কি প্রথম এসেছিল ${bn}?`
      : `Did your character first appear ${en}?`;
  },
  domain: (v, d, lang, noun) => {
    const [en, bn] = DOMAIN_TEXT[v] || ["a particular field", "কোনো বিশেষ ক্ষেত্রের"];
    return lang === "bn"
      ? `তোমার ${noun.bn} কি মূলত ${bn} জন্য পরিচিত?`
      : `Is your ${noun.en} mainly known from ${en}?`;
  },
  continent: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn} কি ${label(d.real?.continents?.[v], "bn")} মহাদেশের?`
      : `Is your ${noun.en} from ${label(d.real?.continents?.[v], "en")}?`,
  country: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn} কি ${label(d.real?.countries?.[v.idx], "bn")} দেশের?`
      : `Is your ${noun.en} from ${label(d.real?.countries?.[v.idx], "en")}?`,
  category: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn} কি মূলত ${label(d.real?.categories?.[v.idx], "bn")} হিসেবে পরিচিত?`
      : `Is your ${noun.en} mainly known as a ${label(d.real?.categories?.[v.idx], "en")}?`,
  occupation: (v, d, lang, noun) => {
    const dict = v.pool === "f" ? d.fictional : d.real;
    const en = dict?.tags?.[v.idx]?.[1];
    const pair = v.pool === "f"
      ? [
          en === "fictional ninja" ? "ninja" : en,
          dict?.tags?.[v.idx]?.[2] || LABEL_BN[en],
        ]
      : dict?.occupations?.[v.idx];
    return lang === "bn"
      ? `তোমার ${noun.bn} কি একজন ${label(pair, "bn")}?`
      : `Is your ${noun.en} a ${label(pair, "en")}?`;
  },
  team: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn} কি ${tagLabel(v, d, lang)} দলে খেলেছেন/খেলেন?`
      : `Did/does your ${noun.en} play for ${tagLabel(v, d, lang)}?`,
  sport: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn}র খেলা কি ${tagLabel(v, d, lang)}?`
      : `Is your ${noun.en}'s sport ${tagLabel(v, d, lang)}?`,
  playingPosition: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn} কি ${tagLabel(v, d, lang)} পজিশনে খেলেন/খেলতেন?`
      : `Does/did your ${noun.en} play as a ${tagLabel(v, d, lang)}?`,
  office: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn} কি ${tagLabel(v, d, lang)} পদে ছিলেন/আছেন?`
      : `Did/does your ${noun.en} hold the position of ${tagLabel(v, d, lang)}?`,
  field: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn}র কাজের ক্ষেত্র কি ${tagLabel(v, d, lang)}?`
      : `Is your ${noun.en}'s field ${tagLabel(v, d, lang)}?`,
  genre: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn} কি ${tagLabel(v, d, lang)} ধারার জন্য পরিচিত?`
      : `Is your ${noun.en} known for the ${tagLabel(v, d, lang)} genre?`,
  instrument: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn} কি ${tagLabel(v, d, lang)} বাজান/বাজাতেন?`
      : `Does/did your ${noun.en} play the ${tagLabel(v, d, lang)}?`,
  award: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn} কি ${tagLabel(v, d, lang)} পেয়েছেন?`
      : `Did your ${noun.en} receive the ${tagLabel(v, d, lang)}?`,
  party: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn} কি ${tagLabel(v, d, lang)} দলের সদস্য ছিলেন/আছেন?`
      : `Is/was your ${noun.en} a member of ${tagLabel(v, d, lang)}?`,
  education: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn} কি ${tagLabel(v, d, lang)}-এ পড়াশোনা করেছেন?`
      : `Did your ${noun.en} study at ${tagLabel(v, d, lang)}?`,
  employer: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn} কি ${tagLabel(v, d, lang)}-এ কাজ করেছেন/করেন?`
      : `Did/does your ${noun.en} work at ${tagLabel(v, d, lang)}?`,
  memberOf: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn} কি ${tagLabel(v, d, lang)}-এর সদস্য ছিলেন/আছেন?`
      : `Is/was your ${noun.en} a member of ${tagLabel(v, d, lang)}?`,
  movement: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn} কি ${tagLabel(v, d, lang)} আন্দোলন/ধারার সঙ্গে যুক্ত?`
      : `Is your ${noun.en} associated with the ${tagLabel(v, d, lang)} movement?`,
  religion: (v, d, lang, noun) =>
    lang === "bn"
      ? `তোমার ${noun.bn}র ধর্ম কি ${tagLabel(v, d, lang)}?`
      : `Is/was your ${noun.en}'s religion ${tagLabel(v, d, lang)}?`,
  // Fictional-character kinds
  medium: (v, d, lang) =>
    lang === "bn"
      ? `তোমার চরিত্র কি মূলত ${label(d.fictional?.mediums?.[v], "bn")} মাধ্যমের?`
      : `Is your character mainly from ${label(d.fictional?.mediums?.[v], "en")}?`,
  series: (v, d, lang) =>
    lang === "bn"
      ? `তোমার চরিত্র কি ${tagLabel(v, d, lang)}-এর চরিত্র?`
      : `Is your character from ${tagLabel(v, d, lang)}?`,
  universe: (v, d, lang) =>
    lang === "bn"
      ? `তোমার চরিত্র কি ${tagLabel(v, d, lang)} জগতের?`
      : `Is your character part of ${tagLabel(v, d, lang)}?`,
  species: (v, d, lang) =>
    lang === "bn"
      ? `তোমার চরিত্র কি ${tagLabel(v, d, lang)}?`
      : `Is your character a ${tagLabel(v, d, lang)}?`,
  role: (v, d, lang) =>
    lang === "bn"
      ? `তোমার চরিত্র কি ${tagLabel(v, d, lang)}?`
      : `Is your character a ${tagLabel(v, d, lang)}?`,
  ability: (v, d, lang) =>
    lang === "bn"
      ? `তোমার চরিত্রের কি ${tagLabel(v, d, lang)} ক্ষমতা/বৈশিষ্ট্য আছে?`
      : `Does your character have ${tagLabel(v, d, lang)}?`,
  work: (v, d, lang) =>
    lang === "bn"
      ? `তিনি কি “${tagLabel(v, d, lang)}” কাজটির জন্য পরিচিত?`
      : `Is your person known for “${tagLabel(v, d, lang)}”?`,
  combo: (v, d, lang) => {
    const bn = {
      filmTv: "তিনি কি সিনেমা ও টিভি — দুটোতেই অভিনয় করেন?",
      actorProducer: "তিনি কি অভিনয়ের পাশাপাশি প্রযোজনাও করেন?",
      actorModel: "তিনি কি অভিনয়ের পাশাপাশি মডেলিংও করেন?",
      actorSinger: "তিনি কি অভিনয়ের পাশাপাশি গানও করেন?",
      singerComposer: "তিনি কি গাওয়ার পাশাপাশি সুরও করেন?",
      writerDirector: "তিনি কি লেখার পাশাপাশি পরিচালনাও করেন?",
      tvDrama: "তিনি কি মূলত টিভি নাটকে অভিনয় করেন?",
      filmMain: "তিনি কি মূলত সিনেমায় অভিনয় করেন?",
      webSeries: "তিনি কি ওয়েব সিরিজেও অভিনয় করেন?",
      playback: "তিনি কি সিনেমার গানে কণ্ঠ দেন?",
      folk: "তিনি কি লোকগান/বাউল গান করেন?",
      rock: "তিনি কি ব্যান্ড/রক গান করেন?",
    };
    const en = {
      filmTv: "Does your person act in both film and television?",
      actorProducer: "Does your person also produce, besides acting?",
      actorModel: "Does your person also model, besides acting?",
      actorSinger: "Does your person also sing, besides acting?",
      singerComposer: "Does your person also compose, besides singing?",
      writerDirector: "Does your person also direct, besides writing?",
      tvDrama: "Does your person mainly act in TV dramas?",
      filmMain: "Does your person mainly act in films?",
      webSeries: "Does your person also act in web series?",
      playback: "Does your person sing playback songs for films?",
      folk: "Does your person sing folk songs?",
      rock: "Does your person sing band/rock music?",
    };
    return (lang === "bn" ? bn : en)[v] || "";
  },
  eponymous: (v, d, lang) =>
    lang === "bn"
      ? `তোমার চরিত্রের নামেই কি তার series/movie-এর নাম?`
      : `Is the series/movie named after your character?`,
  creator: (v, d, lang) =>
    lang === "bn"
      ? `তোমার চরিত্রের স্রষ্টা কি ${tagLabel(v, d, lang)}?`
      : `Was your character created by ${tagLabel(v, d, lang)}?`,
};

export function questionText(key, data, lang, pool = "mixed") {
  const d = data?.real || data?.fictional ? data : { real: data, fictional: null };
  const sep = key.indexOf(":");
  const kind = key.slice(0, sep);
  const rawValue = key.slice(sep + 1);
  let value = rawValue;
  const ns = /^([rf])(\d+)$/.exec(rawValue);
  if (ns) value = { pool: ns[1], idx: Number(ns[2]) };
  else if (/^\d+$/.test(rawValue)) value = Number(rawValue);
  const noun =
    pool === "real"
      ? { en: "person", bn: "ব্যক্তি" }
      : { en: "character", bn: "চরিত্র" };
  const template = TEMPLATES[kind];
  if (!template) return lang === "bn" ? "আরেকটা প্রশ্ন..." : "Another question...";
  return template(value, d, lang === "bn" ? "bn" : "en", noun);
}

export { bnDigits };
