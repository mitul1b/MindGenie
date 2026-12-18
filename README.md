# MindGenie — মনের জিন 🧞

মনে মনে বিখ্যাত একজন বাস্তব ব্যক্তি বা কাল্পনিক চরিত্রের কথা ভাবো, জিন প্রশ্ন করে অনুমান করবে তিনি কে!
Think of a famous real person or fictional character — the genie asks questions and guesses who it is.

- বাংলা + English (উপরে toggle আছে)
- মোট **১,৫০,০০০ character**-এর database: **১,০০,০০০ বাস্তব ব্যক্তি**
  (তার মধ্যে **১০,০০০ বাংলাদেশি**) + **৫০,০০০ কাল্পনিক চরিত্র**
  (anime/manga, movie/TV, cartoon, comics/superhero, game, বই)
- খেলা শুরুতেই জিনের **প্রথম প্রশ্ন**: "তোমার চরিত্র কি বাস্তব মানুষ, নাকি কাল্পনিক?"
  উত্তরের পর শুধু ওই pool-এর data load হয়; "জানি না" বললে দুটো মিলিয়ে খেলে
- সর্বোচ্চ ৩০টা প্রশ্ন, ৫টা উত্তর: হ্যাঁ / সম্ভবত হ্যাঁ / জানি না / সম্ভবত না / না
- ভুল অনুমান হলে খেলা চলতে থাকে; শেষে জিনকে নতুন বাস্তব/কাল্পনিক চরিত্র
  শেখানোও যায় (শেখা চরিত্র browser-এর localStorage-এ থাকে)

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
- Data file: `public/data/real.json`, `public/data/fictional.json`,
  `public/data/manifest.json` (compact schema প্রতিটা file-এর
  `meta.schema`-তে লেখা আছে); internet ছাড়াও খেলা যায়, শুধু ছবির জন্য
  internet লাগবে।
- সতর্কতা: ১০,০০০ বাংলাদেশি ও ৫০,০০০ কাল্পনিক চরিত্রের নিচের দিকে
  স্থানীয়/নিজ নিজ fan-দের কাছে পরিচিত চরিত্র আছেন — সবারই বিশ্বজোড়া
  খ্যাতি নেই, তাই অখ্যাতদের guess করা কঠিন হতে পারে।

## পরে data বাড়াতে/হালনাগাদ করতে চাইলে

```bash
python3 scripts/fetch-v3-real.py        # ১,০০,০০০ বাস্তব ব্যক্তি
python3 scripts/fetch-v3-fictional.py   # ৫০,০০০ কাল্পনিক চরিত্র
python3 scripts/enrich-images.py        # ছবির URL বাড়ানো (v3.2)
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
app/              Next.js page, layout, styles (জিনের SVG-ও page-এর ভেতরে)
lib/engine.js     Bayesian guessing engine (fame prior + information gain, দুই pool)
lib/questions.js  বাংলা/English প্রশ্নের template
public/data/      manifest.json, real.json, fictional.json dataset
scripts/          fetch-v3-*.py (v3 data), enrich-images.py (ছবি),
                  simulate.mjs + test-locks.mjs (পরীক্ষা)
```

MindGenie একটি মৌলিক খেলা — কোনো অন্য খেলার নাম, ছবি বা database ব্যবহার করা হয়নি।
