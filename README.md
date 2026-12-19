# MindGenie — মনের জিন 🧞

মনে মনে বিখ্যাত একজন বাস্তব ব্যক্তি বা কাল্পনিক চরিত্রের কথা ভাবো, জিন প্রশ্ন করে অনুমান করবে তিনি কে!
Think of a famous real person or fictional character — the genie asks questions and guesses who it is.

- বাংলা + English (উপরে toggle আছে)
- মোট **২,০০,০০০ character**-এর database: **১,২৫,০০০ বাস্তব ব্যক্তি**
  (তার মধ্যে **১০,০০০ বাংলাদেশি**) + **৭৫,০০০ কাল্পনিক চরিত্র**
  (anime/manga, movie/TV, cartoon, comics/superhero, game, বই)
- খেলা শুরুতেই জিনের **প্রথম প্রশ্ন**: "তোমার চরিত্র কি বাস্তব মানুষ, নাকি কাল্পনিক?"
  উত্তরের পর ওই pool-এই খেলা চলে; "জানি না" বললে দুটো মিলিয়ে খেলে
- সর্বোচ্চ ৩০টা প্রশ্ন, ৫টা উত্তর: হ্যাঁ / সম্ভবত হ্যাঁ / জানি না / সম্ভবত না / না
- ভুল অনুমান হলে খেলা চলতে থাকে; শেষে জিনকে নতুন বাস্তব/কাল্পনিক চরিত্র
  শেখানোও যায় (শেখা চরিত্র browser-এর localStorage-এ থাকে)

## v5-তে যা বদলাল — server-side

- **Data এখন server-এ, phone-এ নামে না।** আগে pool বাছলেই পুরো
  dataset (বাস্তব ~৩০ MB / কাল্পনিক ~১০ MB JSON) mobile-এ download
  হয়ে parse হতো — ধীর connection-এ loading screen-এ আটকে থাকত।
  এখন client শুধু প্রশ্ন দেখে আর উত্তর পাঠায়: প্রতি উত্তরে একটা
  ছোট্ট API call (`POST /api/game`, pool + উত্তরের history + reject
  করা guess), server engine replay করে পরের প্রশ্ন/guess/candidates
  ফেরত দেয়। Back button = history থেকে শেষ উত্তর বাদ দিয়ে আবার
  call। শেখা চরিত্র (localStorage) request-এর সঙ্গে যায় (সর্বোচ্চ
  ৫০টা), server merge করে নেয়।
- **Server নকশা:** shard file আগের জায়গাতেই (`public/data/`),
  server filesystem থেকে পড়ে (`lib/server-data.js`,
  `outputFileTracingIncludes` দিয়ে function-এ fileগুলো নিশ্চিত করা)।
  Prepared dataset warm instance-এ module cache-এ থাকে; replay
  state cache থাকায় warm request সাধারণত ~০.১ সেকেন্ডের মধ্যে
  উত্তর দেয়। Cold start-এ প্রথম call-এ dataset prepare হতে
  কয়েক সেকেন্ড লাগতে পারে — home screen খুললেই background-এ
  warm-up শুরু হয়ে যায়। প্রতি উত্তরে ১টা হালকা call বলে Vercel
  Hobby ফ্রী সীমার মধ্যে আরামে থাকে।
- **বাংলাদেশি তারকাদের overlay:** Mehazabien, Safa Kabir, Afran
  Nisho, Shakib Khan, Pori Moni-সহ ২৬ জন বিখ্যাত বাংলাদেশির জন্য
  হাতে-লেখা distinguishing attribute (মূলত টিভি নাটক/সিনেমা,
  playback/লোক/রক গান) + fame floor — Wikidata-র sparse data-তে
  একই branch-এর প্রতিদ্বন্দ্বীদের থেকে আলাদা করা সহজ হয়েছে।
- Dataset, branch lock, জন্ম/যুগ cap, alias, ছবি — সব আগের মতোই।
  Data shard অপরিবর্তিত, তাই push শুধু code file-এর।

## v4-তে যা বদলাল

- **১,৫০,০০০ → ২,০০,০০০ character।** বাস্তব ব্যক্তি ১,০০,০০০ থেকে
  **১,২৫,০০০** (Pantheon ranking-এর পরের ২৫,০০০ জন, পূর্ণ
  enrichmentসহ), কাল্পনিক চরিত্র ৫০,০০০ থেকে **৭৫,০০০**
  (anime/manga ১৩,৮৫৫, movie/TV ২১,০০০, cartoon ৭,৫০০,
  comics/superhero ৮,৬২৬, game ৯,০০০, বই ৭,৫০০, অন্যান্য ৭,৫১৯)।
- **Guess আরও পরিষ্কার (গভীর quality pass):** fame prior tuning,
  junk প্রশ্ন (URL, "list of...", অতি লম্বা label) বাদ, বাংলা label
  পরিষ্কার ("fictional ninja" → "নিনজা")। মানুষের জানা প্রশ্ন আগে:
  medium/দেশ/series/universe/দল বারবার জিজ্ঞেস করা যায়, কিন্তু
  বিশ্ববিদ্যালয়/কর্মস্থল/পুরস্কারের মতো অখ্যাত প্রশ্নে hard cap;
  sub-work series (নির্দিষ্ট movie/game) প্রশ্ন পেছনে। নতুন প্রশ্ন:
  নামের চরিত্র কিনা (Doraemon/Shrek), পরিচিত কাজ (notable work),
  একাধিক পরিচয় (সিনেমা+টিভি, অভিনয়+প্রযোজনা)। ভুল category
  data থেকে ঠিক করা হয় (Rohit Sharma politician নয়, cricketer)।
  Guess এখন আপেক্ষিক ব্যবধান দেখে করে, তাই কাছাকাছি প্রতিদ্বন্দ্বী
  থাকলে অনুমান নষ্ট করে না। Branch lock আর জন্ম/যুগ প্রশ্নের cap
  আগের মতোই কঠোর (গড় ০.৮/খেলা, সর্বোচ্চ ২)।
- **বড় পরীক্ষা (simulation):** বিখ্যাত বাস্তব ১০০/১০০ (গড় ১২.০
  প্রশ্ন), বাংলাদেশি ৩৬/৫০ (গড় ১৬.৯), বিখ্যাত কাল্পনিক ৯৯/১০১
  (গড় ১১.৯)। "সম্ভবত/জানি না" মেশানো উত্তরে যথাক্রমে ৯৭%, ৬৬%,
  ৯৭%। আগের নমুনায়: বাস্তব ২০/২০ (১০.৩), বাংলাদেশি ১০/১০
  (১২.৮), কাল্পনিক ১৯/২০ (১১.০) — v3.2-এর চেয়ে সবই ভালো।
  অখ্যাত tail এখনও কঠিন, সেটা data-র সীমা।
- **ডাকনাম (alias):** কাল্পনিক চরিত্রদের ৩১%-এর alias data আছে,
  guess screen-এ দেখায় — যেমন **Nagato (Pain)**, Light Yagami (Kira)।
- **ছবি:** বাস্তব ব্যক্তিদের ৮১.০%, কাল্পনিকদের ১৯.৫%
  (top-১,০০০ কাল্পনিকের ৯৪.৬%, top-৫,০০০-এর ৮৩.৭%);
  বাংলাদেশিদের ৪৩.১%।
- **Share-ready:** Open Graph/Twitter preview ছবি code দিয়ে render হয়
  (`app/opengraph-image.js`, 1200×630; `app/twitter-image.js` একই ছবি
  ব্যবহার করে), favicon (`app/icon.svg`), আর data shard-এর এক দিনের
  browser cache — link share করলে সুন্দর preview দেখাবে, খেলা আবার
  খুললে data নতুন করে download করতে হবে না।
- **Data shard:** বড় dataset এক file-এ না রেখে ছোট ছোট shard-এ
  ভাগ করা — `public/data/real-1.json` … `real-8.json` (প্রতিটা
  ~৩.৮ MB) আর `fictional-1.json` (~৩.৪ MB), `fictional-3.json`
  (~২.৪ MB), `fictional-2.json` (~৪.৬ MB)। খেলায় pool বেছে নিলে ওই
  pool-এর shardগুলো parallel load হয়ে merge হয় (fictional-এর merge
  ক্রম ১ → ৩ → ২, কারণ `fictional-2`-তে pool-এর শেষ অর্ধেক আছে);
  dictionary (tags/countries ইত্যাদি) থাকে শুধু প্রথম shard-এ।
  Shard এত ছোট রাখা হয়েছে কারণ GitHub push-এ বড় file (৫.৭৬ MB)
  HTTP 413 দিয়ে reject হয়েছিল; binary file-ও চলবে না বলেই preview
  ছবি code দিয়ে বানানো।
- **Live update / push পদ্ধতি:** এই version GitHub repo-তে push করলেই
  Vercel নিজে থেকে live site (mindgenie-lime.vercel.app) update করে
  দেবে। প্রতিটা shard আলাদা push-এ, আর code/config/README/manifest
  এক batch-এ। Repo-তে পুরনো `public/data/real.json` আর
  `public/data/fictional.json` থেকে গেলে সেগুলো delete করে দিতে
  হবে (নতুন code আর ওগুলো ব্যবহার করে না)।
- Data আবার বানাতে: `npm run fetch-data`
  (`fetch-v4-real.py` + `fetch-v4-fictional.py` + `enrich-images.py` +
  `shard-data.mjs`, সব cache/resumeসহ)।

## v3.2-তে যা বদলাল

- **ছবি অনেক বেড়েছে।** কাল্পনিক চরিত্রের ছবি ৭.৪% থেকে **২৪.০%**
  (১১,৯৯৩/৫০,০০০); সবচেয়ে বিখ্যাত **top-১,০০০ কাল্পনিকের ৯৪.৬%**,
  top-৫,০০০-এর ৮৩.৩%-এর ছবি আছে — Naruto, Light Yagami, Nagato,
  Might Guy, Doraemonসহ প্রিয় চরিত্রদের ছবি এখন guess screen-এ দেখাবে।
- বাংলাদেশি বাস্তব ব্যক্তিদের ছবি ২৫.৩% থেকে **৪৩.১%** হয়েছে
  (Tamim, Mashrafe, Shakib Khan-দের ছবি আগেই ছিল, যাচাই করা)।
- ছবি ZIP-এ bundle নয়, শুধু URL: Wikipedia-র lead image
  (English/Bangla ও অন্য ভাষা), anime চরিত্রের জন্য Kitsu।
  Dataset একই ১,৫০,০০০ character, engine/branch lock আগের মতোই।
- ছবি আবার বাড়াতে চাইলে: `python3 scripts/enrich-images.py`
  (cache/resumeসহ; শুধু anime ধাপের জন্য `--anime-fallback-only`)।

## v3.1-তে যা বদলাল

- **Category-tree branch lock:** কোনো প্রশ্নের উত্তর সরাসরি **হ্যাঁ** বা
  **না** বললে জিন আর ওই branch-এর বাইরে যাবে না। যেমন Naruto হ্যাঁ
  বললে DC/অন্য series-এর প্রশ্ন নয় (Shippūden-এর মতো একই
  franchise-এর sub-series চলবে), আমেরিকা হ্যাঁ বললে এশিয়া/ইউরোপের
  প্রশ্ন নয়, এশিয়া হ্যাঁ বললে শুধু এশিয়ার দেশের প্রশ্ন।
- **না বললেও একই কঠোর নিয়ম:** খেলাধুলা না বললে
  footballer/team/sport প্রশ্ন নয়, anime না বললে anime series-এর
  প্রশ্ন নয়, এশিয়া না বললে এশিয়ার কোনো দেশের প্রশ্ন নয়, Naruto না
  বললে Shippūden/Boruto-ধরনের ভেতরের প্রশ্ন নয়।
- "সম্ভবত হ্যাঁ/না" আর "জানি না"-তে lock হয় না — সেগুলো আগের মতোই
  নরমভাবে কাজ করে। Back বোতামে ফিরে গেলে lock-ও ফিরে যায়।
- Dataset একই ১,৫০,০০০ character; বদল শুধু প্রশ্ন বাছাইয়ের engine-এ।
  যাচাই: `node scripts/test-locks.mjs` (branch-lock scenario test) আর
  `npm run simulate`।

## v3-তে যা বদলাল

- **এক লাফে ৬০,০০০ → ১,৫০,০০০ character।** বাস্তব ব্যক্তি ৬০,০০০ থেকে
  ১,০০,০০০ (নতুন ৩০,০০০ বিশ্বের বিখ্যাত + **১০,০০০ বাংলাদেশি** —
  Tamim Iqbal, Shakib Al Hasan, Mashrafe, Shakib Khan, Jaya Ahsan-সহ;
  v2-তে অনেক পরিচিত বাংলাদেশি ছিলেন না)।
- **৫০,০০০ কাল্পনিক চরিত্র** যোগ হলো: anime/manga ১৩,৮৫৫, movie/TV ১৪,০০০, cartoon ৫,০০০, comics/superhero ৬,০০০, game ৬,০০০, বই ৫,০০০, অন্যান্য ১৪৫।
- **প্রথম প্রশ্ন** বাস্তব/কাল্পনিক; কাল্পনিকদের প্রশ্ন আসে মাধ্যম, সিরিজ,
  জগৎ (universe), প্রজাতি, ভূমিকা (hero/villain), ক্ষমতা, স্রষ্টা থেকে।
- জন্ম/আবির্ভাবের যুগের প্রশ্ন আগের মতোই কম: এক খেলায় সর্বোচ্চ ২টা,
  প্রথম ৫ প্রশ্নে নয় (simulation-এ গড়ে ১.১৫টা/খেলা, সর্বোচ্চ ২টা)।
- Data আলাদা file-এ ভাগ করা (`real.json` / `fictional.json`), তাই
  ১,৫০,০০০ হলেও load দ্রুত থাকে। ZIP-এর আকার ৮.৯ MB।
- ছবি: বাস্তব ব্যক্তিদের ৭৯.৭%, কাল্পনিক চরিত্রের ৭.৪%
  (copyright-এর কারণে বেশিরভাগ কাল্পনিক চরিত্রের ছবি দেওয়া যায়নি,
  তাদের জন্য মাধ্যম অনুযায়ী রঙিন avatar দেখায়)।

## আগের version থেকে যা রয়ে গেল

- জন্মসালের প্রশ্ন কম রাখার নিয়ম, একই ধরনের প্রশ্ন বারবার না আসার repeat penalty
- প্রশ্নের উপরে hint chip (পেশা/দেশ/দল/সিরিজ...)
- বাংলা + English toggle, back বোতাম, confidence meter, শেখার form

## চালানোর উপায় (laptop-এ)

আগে [Node.js](https://nodejs.org) install থাকতে হবে (LTS version)। তারপর এই folder-এ
terminal / command prompt খুলে:

```bash
npm install
npm run dev
```

তারপর browser-এ খোলো: **http://localhost:3000**

বন্ধ করতে terminal-এ `Ctrl + C` চাপো।

## Production build

```bash
npm run build
npm start
```

## Data কোথা থেকে এলো

- বাস্তব ব্যক্তিদের তালিকা ও fame ranking: **Pantheon 2.0 (2025)** dataset
  (কতগুলো Wikipedia ভাষায় পাতা আছে, সেই সংখ্যা অনুযায়ী ranking;
  Pantheon ব্যবহারে cite: Yu, A. Z., et al. (2016), Scientific Data)
- বাংলাদেশি ১০,০০০ ও কাল্পনিক ৫০,০০০ চরিত্রের তালিকা, attribute, label
  ও বর্ণনা: **Wikidata (CC0)** (WDQS v2 SPARQL endpoint দিয়ে)
- ছবি: **Wikipedia/Wikimedia** ও **Kitsu** থেকে URL দিয়ে সরাসরি load হয়
  (ZIP-এ ছবি নেই, শুধু link)। কিছু ছবি Wikimedia Commons-এর মুক্ত ছবি
  (প্রতিটির নিজস্ব license), আবার অনেক কাল্পনিক চরিত্রের ছবি
  Wikipedia-র **fair-use thumbnail** — সেগুলোর অধিকার মূল মালিকের
  (studio/publisher-এর) কাছেই থাকে। এই game ব্যক্তিগত/শিক্ষামূলক
  ব্যবহারের জন্য; প্রকাশ্যে বা বাণিজ্যিকভাবে ব্যবহারের আগে প্রতিটি
  ছবির অধিকার যাচাই করে নিও।
- Data file: `public/data/real-1.json` … `real-8.json`,
  `fictional-1.json`, `fictional-2.json`, `fictional-3.json` আর `manifest.json` (shard
  তালিকা ও সংখ্যা; compact schema প্রতিটা shard-এর `meta.schema`-তে
  লেখা আছে); internet ছাড়াও খেলা যায়, শুধু ছবির জন্য internet লাগবে।
- সতর্কতা: ১০,০০০ বাংলাদেশি ও ৫০,০০০ কাল্পনিক চরিত্রের নিচের দিকে
  স্থানীয়/নিজ নিজ fan-দের কাছে পরিচিত চরিত্র আছেন — সবারই বিশ্বজোড়া
  খ্যাতি নেই, তাই অখ্যাতদের guess করা কঠিন হতে পারে।

## পরে data বাড়াতে/হালনাগাদ করতে চাইলে

```bash
python3 scripts/fetch-v4-real.py        # ১,২৫,০০০ বাস্তব ব্যক্তি
python3 scripts/fetch-v4-fictional.py   # ৭৫,০০০ কাল্পনিক চরিত্র
python3 scripts/enrich-images.py        # ছবির URL বাড়ানো (v3.2)
node scripts/shard-data.mjs             # বড় file-কে shard-এ ভাগ করা
```

সব network response `scripts/.cache`-এ cache থাকে, তাই মাঝপথে থামলে আবার
চালালেই resume হবে (`scripts/.cache` মুছে দিলে পুরোপুরি fresh fetch হবে)।
পুরনো script-ও আছে: `fetch-people-v2.py`, `fetch-people-fallback.py`,
`fetch-people.mjs`।

## Engine পরীক্ষা

```bash
npm run simulate
```

বাস্তব, কাল্পনিক ও mixed pool-এ পরিচিত ও random চরিত্র নিয়ে সত্যি উত্তর
দিয়ে খেলে দেখে জিন কত প্রশ্নে ধরতে পারে, আর কোন ধরনের প্রশ্ন কতবার
আসে (জন্ম/আবির্ভাবের প্রশ্নসহ) সেই distribution-ও দেখায়।
`node scripts/simulate.mjs --random 100 --seed 7` এভাবে sample/seed বদলানো যায়।

## Project structure

```
app/              Next.js page, layout, styles (জিনের SVG-ও page-এর ভেতরে),
                  opengraph-image.js / twitter-image.js (share preview),
                  icon.svg (favicon)
lib/engine.js     Bayesian guessing engine (fame prior + information gain, দুই pool)
lib/questions.js  বাংলা/English প্রশ্নের template
public/data/      manifest.json + dataset shard (real-1…8, fictional-1…3)
scripts/          fetch-v4-*.py (v4 data), enrich-images.py (ছবি),
                  shard-data.mjs + load-data.mjs (shard বানানো/পড়া),
                  simulate.mjs + simulate-famous.mjs + test-locks.mjs (পরীক্ষা)
```

MindGenie একটি মৌলিক খেলা — কোনো অন্য খেলার নাম, ছবি বা database ব্যবহার করা হয়নি।
