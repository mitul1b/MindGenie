#!/usr/bin/env python3
"""
MindGenie v4 fictional-character dataset builder.

Builds public/data/fictional.json with exactly 75,000 fictional
characters from Wikidata (CC0) via the WDQS v2 SPARQL endpoint
(query-next.wikidata.org, QLever backend). AniList/Jikan are not used.

Candidate pool: every item with P31/P279* = fictional character
(Q95074) (~123k). Selection is by fame (sitelinks desc, then
statements desc) within medium quotas:

    anime/manga 21,000 · movie/TV 21,000 · cartoon 7,500 ·
    comics 9,000 · game 9,000 · book 7,500   (v3 quotas x 1.5)

A medium whose pool is smaller than its quota (anime/manga: the
typed pool is only ~13.9k) leaves a deficit that is filled from the
remaining candidates of all mediums (including "other") by fame.

Medium classification (documented decisions):
  1. Manual overrides for a few ultra-famous characters whose
     Wikidata types point at an adaptation medium instead of their
     origin (Mario/Sonic/Lara Croft/Pikachu -> game, Mickey Mouse /
     Hello Kitty -> cartoon, Ramayana epic figures -> book).
  2. Direct P31 types. A direct type that IS a medium type
     (anime Q80447738, manga Q87576284, film Q15773347,
     television Q15773317, animated Q15711870, comics Q1114461,
     video game Q1569167, literary Q3658341) flags only its own
     medium -- subclass closure is NOT used for these, because
     manga character is a subclass of comics/literary character and
     anime character of animated character, which would steal the
     whole manga pool. A direct type that is not a medium type
     (e.g. "Mario franchise character", "mutant", "Middle-earth
     man") flags the medium types among its P279 ancestors.
     Priority when several mediums are flagged:
     comics > anime/manga > game > cartoon > book > movie/TV.
     (Comics first so Batman/Superman are comics despite anime /
     animated / film types; anime before game so Naruto/Luffy are
     anime despite video-game types; book before movie/TV so
     Harry Potter / Sherlock Holmes / James Bond are book; cartoon
     before movie/TV so Elsa / Homer Simpson are cartoon.
     Pikachu has no medium type at all and is overridden to game.)
  2b. Franchise-type overrides: a direct type naming a franchise
     with a known origin medium wins over the priority above
     (character from Star Wars -> movie/TV, Teenage Mutant Ninja
     Turtles / Scooby-Doo / Looney Tunes / Autobot / Decepticon ->
     cartoon, Mario franchise / Metal Gear / any Pokémon type ->
     game, any Digimon type -> anime, folklore / advertising
     character -> other).
  3. If no type flag and sitelinks >= 1: vote by the medium of the
     character's present-in-work (P1441) works (work P31 type ->
     medium, see WORK_TYPE_MEDIUM; one vote per work, most votes
     wins, ties broken by the priority above). This rescues e.g.
     Indiana Jones (typed only "fictional human") -> movie/TV.
  4. Otherwise medium 6 "other" (mythology/folklore/mascots/opera/
     theatre figures mostly); it stays small because it only
     enters through the fame fill.

Tags (dictionary + per-character index lists), thresholds:
  series (P1441 work) freq>=3, ability (P1552) freq>=20, all other
  kinds freq>=10; label <= 80 chars; max 14 tags per character.
  Kinds: series (present-in works, series/franchise works ranked
  before single films/games, duplicate labels merged, episodes
  excluded), universe (P1080), species (species-like P31 type
  cleaned up, e.g. fictional human -> human, anthropomorphic cat
  -> cat, electric-type Pokémon -> Pokémon; plus P172 fictional
  races, real-world ethnicities filtered out), role (superhero /
  supervillain from type ancestry or occupation, villain /
  protagonist types, P2868 player/NPC/boss/cameo), ability
  (P1552 restricted to a whitelist of actual abilities -- raw
  P1552 values are characteristics like "dark skin", and no real
  ability reaches freq>=20, so this kind may be empty), creator
  (P170/P50 author of present-in works matching the character's
  medium, so Harry Potter's creator is Rowling, not a film
  director),
  occupation (P106), genre (P136 of character and of
  medium-matching works).

Debut year: character P571 if present, else earliest P571/P577/
P580 among its present-in works (a series start can predate a
character who joined later; that is a known limitation).
Gender: P21 male=1 (incl. male organism / trans man), female=2
(incl. female organism / trans woman), anything else/unknown=0.
Image: P18 Wikimedia Commons filename only (never downloaded);
where a character has no P18, the image URL from the previous
fictional.json (v3.2 Wikipedia/Kitsu enrichment) is carried over
so enrichment is not lost in the rebuild; empty string when
neither exists so the UI shows an avatar.
Aliases: en/bn skos:altLabel nicknames (up to 3, shortest first,
excluding the name itself) in a new trailing row field
aliasesEn (index 11; schema change vs v3, all rows uniform).
Fame: min(220, 10 + sitelinks*6 + min(20, statements//10)).

All network responses are cached under scripts/.cache/v3-fiction/
(shared with v3; chunk files are keyed by a hash of their QID
list, so changing the selection never reuses a stale chunk).
Requests are sequential with a proper User-Agent and 2s delays;
on HTTP 429 the script stops querying the provider (no forced
retries), builds from cache with partial enrichment flagged in
meta, and can be re-run later to resume.

Usage: python3 scripts/fetch-v4-fictional.py [--limit 75000]
"""
import argparse
import collections
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "scripts", ".cache", "v3-fiction")
UA = "MindGenieDataset/4.0 (educational guessing-game project)"
QLEVER = "https://query-next.wikidata.org/sparql"  # WDQS v2 (QLever)

PREFIX = (
    "PREFIX wd: <http://www.wikidata.org/entity/>\n"
    "PREFIX wdt: <http://www.wikidata.org/prop/direct/>\n"
    "PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\n"
    "PREFIX schema: <http://schema.org/>\n"
    "PREFIX wikibase: <http://wikiba.se/ontology#>\n"
)

MEDIUMS = [
    ["Anime / Manga", "অ্যানিমে / মাঙ্গা"],
    ["Movie / TV", "সিনেমা / টিভি"],
    ["Cartoon / Animation", "কার্টুন / অ্যানিমেশন"],
    ["Comics / Superhero", "কমিকস / সুপারহিরো"],
    ["Video Game", "ভিডিও গেম"],
    ["Book / Literature", "বই / সাহিত্য"],
    ["Other", "অন্যান্য"],
]
QUOTA = {0: 21000, 1: 21000, 2: 7500, 3: 9000, 4: 9000, 5: 7500}
# Direct P31 medium type -> medium index.
MEDIUM_TYPE = {
    "Q80447738": 0,  # anime character
    "Q87576284": 0,  # manga character
    "Q15773347": 1,  # film character
    "Q15773317": 1,  # television character
    "Q15711870": 2,  # animated character
    "Q1114461": 3,   # comics character
    "Q1569167": 4,   # video game character
    "Q3658341": 5,   # literary character
}
PRIORITY = [3, 0, 4, 2, 5, 1]  # comics > anime > game > cartoon > book > movie/TV

# Present-in-work (P1441) work P31 type -> medium index. Verified
# labels; extended after inspecting frequent unmapped work types.
WORK_TYPE_MEDIUM = {
    # anime / manga
    "Q1107": 0,      # anime
    "Q8274": 0,      # manga
    "Q21198342": 0,  # manga series
    "Q63952888": 0,  # anime television series
    "Q747381": 0,    # light novel (known via anime adaptations)
    # movie / TV
    "Q11424": 1,     # film
    "Q5398426": 1,   # television series
    "Q15416": 1,     # television program
    "Q506240": 1,    # television film
    "Q1259759": 1,   # miniseries
    "Q24856": 1,     # film series
    "Q21191270": 1,  # television series episode
    "Q20650540": 0,  # anime film
    "Q104213567": 0,  # light novel series
    "Q100269041": 0,  # anime television series season
    "Q113687694": 0,  # original video animation series
    "Q220898": 0,    # original video animation
    "Q113671041": 0,  # original net animation series
    "Q3297186": 1,   # limited series
    "Q3464665": 1,   # television series season
    "Q61220733": 1,  # Star Trek episode
    "Q526877": 1,    # web series
    # cartoon / animation
    "Q117467246": 2,  # animated television series
    "Q202866": 2,    # animated film
    "Q17517379": 2,  # animated short film
    "Q116048824": 2,  # animated series episode
    "Q117467240": 2,  # animated web series
    "Q98807719": 2,  # animated television film
    "Q56884562": 2,  # animated film series
    "Q113791292": 2,  # animated short film series
    # comics
    "Q1004": 3,      # comic
    "Q838795": 3,    # comic strip
    "Q725377": 3,    # graphic novel
    "Q14406742": 3,  # comic book series
    "Q2831984": 3,   # comic book album
    "Q1760610": 3,   # comic book
    "Q56855534": 3,  # comic story
    "Q115378877": 3,  # comic book storyline
    "Q867242": 3,    # comics anthology
    "Q3496994": 3,   # Star Trek comic
    "Q213369": 3,    # webcomic
    # video game
    "Q7889": 4,      # video game
    "Q7058673": 4,   # video game series
    "Q209163": 4,    # expansion add-on
    "Q16070115": 4,  # video game compilation
    "Q90181054": 4,  # video game episode
    "Q1187635": 4,   # digital pet
    # book / literature
    "Q8261": 5,      # novel
    "Q571": 5,       # book
    "Q7725634": 5,   # literary work
    "Q49084": 5,     # short story
    "Q277759": 5,    # book series
    "Q1667921": 5,   # novel series
    "Q47068459": 5,  # children's book series
    "Q13593966": 5,  # literary trilogy
    "Q867335": 5,    # literary cycle
    "Q74262765": 0,  # manhwa series
    "Q137637896": 0,  # manhua series
    "Q29982285": 0,  # anime film series
    "Q117467261": 0,  # anime series
    "Q130371093": 1,  # film franchise
    "Q100707163": 1,  # television franchise
    "Q62573441": 1,  # Star Trek series
    "Q113480583": 2,  # Scooby-Doo television series
    "Q73505270": 2,  # Teenage Mutant Ninja Turtles television series
    "Q581714": 2,    # animated series
    "Q137723542": 2,  # Korean animated series
    "Q21191134": 3,  # comic strip series
    "Q21190961": 3,  # Italian comics series
    "Q111745047": 3,  # Star Trek Comic series
    "Q141546978": 4,  # video game franchise
    "Q15980953": 5,  # fiction series
    "Q106974458": 5,  # long-series books
}
# Work types that are a series/franchise (ranked first as series
# tags; their creators/genres are preferred).
SERIES_WORK_TYPES = {
    "Q196600",    # media franchise
    "Q7058673", "Q24856", "Q277759", "Q1667921", "Q21198342",
    "Q63952888", "Q5398426", "Q117467246", "Q14406742",
    "Q104213567", "Q47068459", "Q113791292", "Q56884562",
    "Q7093850",   # ongoing series
    "Q13593966", "Q867335", "Q526877", "Q117467240",
    "Q113687694", "Q113671041",
    "Q7725310",   # series of creative works
    "Q141546978", "Q130371093", "Q100707163",  # franchises
    "Q74262765", "Q137637896", "Q29982285", "Q21191134",
    "Q21190961", "Q111745047", "Q62573441", "Q113480583",
    "Q73505270", "Q15980953", "Q106974458", "Q117467261",
    "Q581714", "Q137723542",
}
# Episode/season works: never series tags, creators or genres.
EPISODE_WORK_TYPES = {
    "Q21191270", "Q116048824", "Q61220733", "Q3464665",
    "Q100269041", "Q29555881",  # segment of a television episode
}
WORK_PRIORITY = [0, 2, 3, 4, 5, 1]  # anime film -> anime, animated film -> cartoon

# Ultra-famous characters whose types point at an adaptation medium.
OVERRIDES = {
    "Q12379": 4,     # Mario -> game (also typed anime/manga)
    "Q191626": 4,    # Sonic the Hedgehog -> game (also comics)
    "Q223684": 4,    # Lara Croft -> game (also comics)
    "Q9351": 4,      # Pikachu -> game (no medium type)
    "Q11934": 2,     # Mickey Mouse -> cartoon (also comics/game)
    "Q191794": 2,    # Hello Kitty -> cartoon (mascot/doll types)
    "Q160213": 5,    # Rama -> book (Ramayana epic)
    "Q188618": 5,    # Hanuman -> book
    "Q188676": 5,    # Garuda -> book
    "Q917687": 5,    # Lakshmana -> book
    "Q223617": 5,    # Kubera -> book
    "Q6550": 2,      # Donald Duck -> cartoon (also comics)
    "Q11936": 2,     # Minnie Mouse -> cartoon
    "Q111135": 2,    # Goofy -> cartoon
    "Q108732": 2,    # Pluto -> cartoon
    "Q715763": 2,    # Daisy Duck -> cartoon
    "Q199796": 2,    # Popeye -> cartoon (comic-strip origin, cartoon fame)
    "Q122634": 5,    # Robin Hood -> book (also anime type)
    "Q3266236": 5,   # Count Dracula -> book (also game type)
    "Q6668": 5,      # Pippi Longstocking -> book
    "Q15007": 5,     # Gollum -> book
    "Q46302": 5,     # Smaug -> book
    "Q189169": 5,    # Conan the Barbarian -> book
    "Q12038": 5,     # Cthulhu -> book
    "Q1978615": 5,   # Bharata -> book (Ramayana)
    "Q214617": 5,    # Hagar -> book (biblical)
    "Q188044": 5,    # Merlin -> book (Arthurian legend)
    "Q216810": 1,    # King Kong -> movie/TV
    "Q210593": 4,    # Luigi -> game (also comics)
    "Q315796": 6,    # Santa Claus -> other (folklore)
    "Q49658": 6,     # Loch Ness Monster -> other
    "Q108636": 6,    # Easter Bunny -> other
    "Q184689": 6,    # Uncle Sam -> other
    "Q131200": 6,    # Tux -> other (Linux mascot)
}
# Direct franchise types with a known origin medium; these win
# over the type-flag priority (but not over OVERRIDES).
FRANCHISE_TYPE_MEDIUM = {
    "Q33125444": 1,  # character from Star Wars -> movie/TV
    "Q73502689": 2,  # Teenage Mutant Ninja Turtles character -> cartoon
    "Q111819966": 2,  # Scooby-Doo character -> cartoon
    "Q111847304": 2,  # Looney Tunes character -> cartoon
    "Q126351": 2,    # Autobot -> cartoon
    "Q1050840": 2,   # Decepticon -> cartoon
    "Q33093124": 4,  # Mario franchise character -> game
    "Q66312135": 4,  # Metal Gear characters -> game
    "Q25810847": 6,  # folklore character -> other
    "Q4686758": 6,   # advertising character -> other
}
# Must be present; force-included (swapping out the tail) if missing.
NAMED = {
    "Q931": "Naruto Uzumaki", "Q477948": "Monkey D. Luffy",
    "Q2142": "Goku", "Q79037": "Spider-Man", "Q2695156": "Batman",
    "Q3244512": "Harry Potter", "Q15620419": "Elsa",
    "Q9351": "Pikachu", "Q12379": "Mario", "Q4653": "Sherlock Holmes",
    "Q1186309": "Doraemon", "Q79015": "Superman",
    "Q718509": "Nagato", "Q843545": "Light Yagami",
    "Q719014": "Might Guy",
}

TAG_TYPES = ["series", "universe", "species", "role", "ability",
             "creator", "occupation", "genre"]
CLAIM_PROPS = ["P21", "P1441", "P1080", "P172", "P2868", "P1552",
               "P106", "P136", "P18", "P571"]
WORK_CLAIM_PROPS = ["P31", "P170", "P50", "P571", "P577", "P580", "P136"]
MAX_TAGS = 14

MALE = {"Q6581097", "Q44148", "Q2449503"}      # male, male organism, trans man
FEMALE = {"Q6581072", "Q43445", "Q1052281"}    # female, female organism, trans woman

# Bangla labels for common tag values (Wikidata bn label wins first).
BN_LABELS = {
    "human": "মানুষ", "humanoid": "মানবাকৃতি", "robot": "রোবট",
    "vampire": "ভ্যাম্পায়ার", "elf": "এলফ", "dwarf": "বামন",
    "alien": "ভিনগ্রহী", "extraterrestrial": "ভিনগ্রহী",
    "demon": "দানব", "angel": "ফেরেশতা", "dragon": "ড্রাগন",
    "ghost": "ভূত", "zombie": "জম্বি", "werewolf": "ওয়্যারউলফ",
    "witch": "ডাইনি", "wizard": "জাদুকর", "fairy": "পরী",
    "mermaid": "জলপরী", "deity": "দেবতা", "god": "দেবতা",
    "goddess": "দেবী", "mutant": "মিউট্যান্ট", "cat": "বিড়াল",
    "dog": "কুকুর", "mouse": "ইঁদুর", "lion": "সিংহ",
    "Pokémon": "পোকেমন", "Digimon": "ডিজিমন", "hobbit": "হবিট",
    "orc": "অর্ক", "giant": "দৈত্য", "monster": "দানব",
    "superhero": "সুপারহিরো", "supervillain": "সুপারভিলেন",
    "villain": "খলনায়ক", "protagonist": "প্রধান চরিত্র",
    "antagonist": "প্রতিপক্ষ", "main character": "প্রধান চরিত্র",
    "sidekick": "সহযোগী", "antihero": "অ্যান্টিহিরো",
    "hero": "নায়ক", "heroine": "নায়িকা",
    "flight": "উড়তে পারে", "telepathy": "টেলিপ্যাথি",
    "superhuman strength": "অতিমানবীয় শক্তি",
    "superhuman speed": "অতিমানবীয় গতি",
    "invisibility": "অদৃশ্য হওয়া", "shapeshifting": "রূপ বদল",
    "time travel": "সময় ভ্রমণ", "teleportation": "টেলিপোর্টেশন",
    "magic": "জাদু", "immortality": "অমরত্ব",
    "healing factor": "দ্রুত সেরে ওঠা", "electrokinesis": "বিদ্যুৎ নিয়ন্ত্রণ",
    "pyrokinesis": "আগুন নিয়ন্ত্রণ", "cryokinesis": "বরফ নিয়ন্ত্রণ",
    "detective": "গোয়েন্দা", "pirate": "জলদস্যু", "king": "রাজা",
    "queen": "রানী", "princess": "রাজকন্যা", "prince": "রাজপুত্র",
    "ninja": "নিনজা", "samurai": "সামুরাই", "knight": "নাইট",
    "soldier": "সৈনিক", "spy": "গুপ্তচর", "thief": "চোর",
    "scientist": "বিজ্ঞানী", "inventor": "উদ্ভাবক", "teacher": "শিক্ষক",
    "student": "ছাত্র", "farmer": "কৃষক", "cook": "রাঁধুনি",
    "singer": "গায়ক", "actor": "অভিনেতা", "writer": "লেখক",
    "poet": "কবি", "artist": "শিল্পী", "doctor": "ডাক্তার",
    "police officer": "পুলিশ অফিসার", "sailor": "নাবিক",
    "captain": "ক্যাপ্টেন", "emperor": "সম্রাট", "priest": "পুরোহিত",
    "monk": "সন্ন্যাসী", "hunter": "শিকারি", "warrior": "যোদ্ধা",
    "fantasy": "ফ্যান্টাসি", "science fiction": "বিজ্ঞান কল্পকাহিনি",
    "horror": "ভৌতিক", "comedy": "কমেডি", "drama": "নাটক",
    "action": "অ্যাকশন", "adventure": "অভিযান", "romance": "রোমান্স",
    "mystery": "রহস্য", "thriller": "থ্রিলার",
    "superhero film": "সুপারহিরো চলচ্চিত্র",
    "fantasy film": "ফ্যান্টাসি চলচ্চিত্র",
    "science fiction film": "বিজ্ঞান কল্পকাহিনি চলচ্চিত্র",
    "animated film": "অ্যানিমেশন চলচ্চিত্র",
    "children's literature": "শিশু সাহিত্য",
    "fairy tale": "রূপকথা", "mythology": "পৌরাণিক কাহিনি",
    "Marvel Universe": "মার্ভেল ইউনিভার্স",
    "DC Universe": "ডিসি ইউনিভার্স",
    "alien": "ভিনগ্রহী", "anthropomorphic animal": "মানবাকৃতি প্রাণী",
    "player character": "খেলোয়াড় চরিত্র",
    "non-player character": "এনপিসি", "boss": "বস",
    "final boss": "শেষ বস", "cameo appearance": "ক্যামিও",
    "shapeshifter": "রূপ বদলকারী", "cyborg": "সাইবর্গ",
    "metahuman": "মেটাহিউম্যান", "android": "অ্যান্ড্রয়েড",
    "gynoid": "গাইনয়েড", "yōkai": "ইয়োকাই", "clone": "ক্লোন",
    "supernatural being": "অতিপ্রাকৃত সত্তা", "cosmic entity": "মহাজাগতিক সত্তা",
}


def http_post(url, data, timeout=180):
    req = urllib.request.Request(
        url, data=data,
        headers={"User-Agent": UA, "Accept": "application/sparql-results+json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


STATE = {"rate_limited": False, "queries": 0, "cache_hits": 0}


def sparql(query, cache_name):
    """Bindings list, or None when the provider is unavailable
    (HTTP 429 -> stop querying it entirely; other failures after a
    few polite retries -> partial data from cache)."""
    cache_path = os.path.join(CACHE, cache_name)
    if os.path.exists(cache_path):
        STATE["cache_hits"] += 1
        with open(cache_path, encoding="utf-8") as f:
            return json.load(f)
    if STATE["rate_limited"]:
        return None
    os.makedirs(CACHE, exist_ok=True)
    last = None
    for attempt in range(4):
        try:
            raw = http_post(QLEVER, urllib.parse.urlencode(
                {"query": query, "format": "json"}).encode())
            rows = json.loads(raw)["results"]["bindings"]
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(rows, f, ensure_ascii=False)
            STATE["queries"] += 1
            time.sleep(2)  # be polite: stay well under WDQS rate limits
            return rows
        except urllib.error.HTTPError as e:
            if e.code == 429:
                STATE["rate_limited"] = True
                print("HTTP 429 from WDQS: stopping queries to this "
                      "provider; continuing with cached data only. "
                      "Re-run later to resume.", file=sys.stderr)
                return None
            last = e
            time.sleep(5 * (attempt + 1))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(5 * (attempt + 1))
    print(f"query {cache_name} failed ({last}); continuing without it",
          file=sys.stderr)
    return None


def qid_of(uri):
    return uri.rsplit("/", 1)[-1]


def chunked(qids, size=1000):
    return [qids[i:i + size] for i in range(0, len(qids), size)]


def chunk_cache(prefix, chunk):
    digest = hashlib.sha1(" ".join(chunk).encode()).hexdigest()[:12]
    return f"{prefix}-{digest}.json"


def fetch_values_claims(qids, props, prefix, label):
    """{qid: {prop: [value, ...]}} for the given direct properties."""
    claims = collections.defaultdict(lambda: collections.defaultdict(list))
    chunks = chunked(qids)
    for ci, chunk in enumerate(chunks):
        values = " ".join(f"wd:{q}" for q in chunk)
        union = " UNION ".join(
            "{ ?e wdt:%s ?value . BIND(wdt:%s AS ?prop) }" % (p, p)
            for p in props
        )
        query = (PREFIX + "SELECT ?e ?prop ?value WHERE {\n"
                 f" VALUES ?e {{ {values} }}\n {union} }}")
        for row in sparql(query, chunk_cache(prefix, chunk)) or []:
            e = qid_of(row["e"]["value"])
            prop = qid_of(row["prop"]["value"])
            value = row["value"]["value"]
            if "/entity/" in value:
                value = qid_of(value)
            if value not in claims[e][prop]:
                claims[e][prop].append(value)
        if (ci + 1) % 10 == 0 or ci + 1 == len(chunks):
            print(f"{label} chunks {ci + 1}/{len(chunks)}", flush=True)
    return claims


def fetch_labels(qids, prefix, label):
    """{qid: {'en': label, 'bn': label}}."""
    labels = {}
    chunks = chunked(sorted(qids))
    for ci, chunk in enumerate(chunks):
        values = " ".join(f"wd:{q}" for q in chunk)
        query = (PREFIX + "SELECT ?e ?label WHERE {\n"
                 f" VALUES ?e {{ {values} }}\n"
                 " ?e rdfs:label ?label . FILTER(LANG(?label) IN ('en','bn')) }")
        for row in sparql(query, chunk_cache(prefix, chunk)) or []:
            e = qid_of(row["e"]["value"])
            lang = row["label"].get("xml:lang", "")
            if lang in ("en", "bn"):
                labels.setdefault(e, {})[lang] = row["label"]["value"]
        if (ci + 1) % 10 == 0 or ci + 1 == len(chunks):
            print(f"{label} chunks {ci + 1}/{len(chunks)}", flush=True)
    return labels


def image_filename(value):
    if not value:
        return ""
    value = value.split("?")[0]
    if "Special:FilePath/" in value:
        return urllib.parse.unquote(value.split("Special:FilePath/")[1])
    if value.startswith("http"):
        return urllib.parse.unquote(value.rsplit("/", 1)[-1])
    return value


def year_of(value):
    m = re.match(r"^(-?\d+)-", value or "")
    if not m:
        return None
    year = int(m.group(1))
    return year if -10000 <= year <= 2027 else None


def clean_aliases(raw, name_en, name_bn):
    """Up to 3 short, distinct aliases that are not just the name.
    raw is [(lang_rank, alias), ...] with English ranked first."""
    seen = {name_en.lower(), name_bn.lower()}
    out = []
    for _rank, alias in sorted(raw, key=lambda x: (x[0], len(x[1]))):
        alias = alias.strip()
        low = alias.lower()
        if not alias or low in seen or len(alias) > 40:
            continue
        if any(ch in alias for ch in "[]{}<>|"):
            continue
        seen.add(low)
        out.append(alias)
        if len(out) >= 3:
            break
    return out


# --- species / role derivation from P31 type labels ---------------------

ROLE_TYPE_LABELS = {
    "superhero": "superhero", "supervillain": "supervillain",
    "fictional villain": "villain", "villain": "villain",
    "protagonist": "protagonist", "antagonist": "antagonist",
    "antihero": "antihero", "sidekick": "sidekick",
}
SPECIES_EXCLUDE = {
    "fictional character", "mascot character", "mascot", "character",
    "fictional child", "persona in a work of fiction",
    "fictional creature", "supernatural being in a work of fiction",
    "legendary figure", "mythical entity", "class of fictional entities",
    "persona in a work of fiction", "collective pseudonym",
    "human whose existence is disputed",
    "fictional human formerly considered to be historical",
    "thought experiment", "paradox", "internet meme", "doll",
    "position", "individual animal", "cultural icon", "artistic theme",
    "group of fictional characters", "fictional group",
    "several fictional characters who share the same name and are "
    "often treated as a singular character",
    "Wikimedia article covering multiple topics",
    "queer-coded character", "nameable character", "playable character",
    "non-player character", "boss (video gaming)", "final boss",
}


# P1552 values are mostly characteristics, not abilities; only
# these labels count as abilities (freq>=20 still applies).
ABILITY_LABELS = {
    "flight", "telepathy", "superhuman strength", "superhuman speed",
    "invisibility", "shapeshifting", "time travel", "teleportation",
    "magic", "immortality", "healing factor", "electrokinesis",
    "pyrokinesis", "cryokinesis", "longevity", "celerity",
    "superhuman agility", "superhuman durability", "regeneration",
    "telekinesis", "precognition", "clairvoyance", "necromancy",
}
# P2868 values worth asking about (gacha rarity stars are not).
ROLE_CLAIM_LABELS = {
    "player character", "non-player character", "boss", "final boss",
    "cameo appearance", "heroine", "folk hero", "narrator",
    "sidekick", "love interest", "trickster", "protagonist",
    "antagonist", "main character", "villain", "hero",
}
# P172 real-world ethnicities are not species; fictional races
# (Noldor, Klingon, Vulcan, Fire Nation, ...) are kept.
ETHNICITY_EXCLUDE = {
    "Japanese people", "African Americans", "Caucasian",
    "English people", "Americans", "White Americans",
    "Jewish people", "French", "white people", "Italian Americans",
    "Italians", "Han Chinese people", "Scottish people",
    "African people", "European people", "Arabs", "Asian Americans",
    "Black people", "Chinese Americans", "Romani people", "Germans",
    "Chinese people", "Mexican Americans", "Irish Americans",
    "Greeks", "Polish Americans", "Hispanics", "Egyptians",
    "Indians", "Mexicans", "Russians", "Irish people", "Japanese",
    "British", "Latino", "Native Hawaiians", "Australians", "Inuit",
    "Quechua people", "Korean Americans", "Japanese Americans",
    "American Jews", "Japanese Americans",
}


def species_of_type(label):
    """Cleaned species label for a P31 type label, or None."""
    if not label:
        return None
    low = label.strip()
    if low in SPECIES_EXCLUDE or low in ROLE_TYPE_LABELS:
        return None
    if low == "anthropomorphic character":
        return "anthropomorphic animal"
    if low == "fictional animal character":
        return "animal"
    if "Pokémon" in low:
        return "Pokémon"
    if "Digimon" in low:
        return "Digimon"
    if low.endswith(" character") or low.startswith("character "):
        return None  # franchise / medium / origin types
    if low.startswith("Characters in") or "fictional characters" in low:
        return None
    m = re.match(r"^(\w+) in the .+ universe$", low)
    if m:
        return m.group(1)  # "wizard in the Harry Potter universe" -> wizard
    if " universe" in low or " in a work of fiction" in low:
        low = re.sub(r"\s+in a work of fiction$", "", low)
        if " universe" in low:
            return None
    low = re.sub(r"^fictional\s+", "", low)
    low = re.sub(r"^anthropomorphic\s+", "", low)
    low = re.sub(r"\s+in fiction$", "", low)
    if low in ("mutate",):
        low = "mutant"
    if low.endswith(" deity"):
        low = "deity"
    low = {
        "Middle-earth man": "human", "Middle-earth elf": "elf",
        "human from Star Trek": "human", "evolved human": "human",
        "humanoid extraterrestrial": "alien",
        "extraterrestrials": "alien", "extraterrestrial": "alien",
        "Uma Musume trainee": "Uma Musume",
    }.get(low, low)
    if not low or len(low) > 40:
        return None
    return low


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=75000)
    parser.add_argument("--out", default=os.path.join(
        ROOT, "public/data/fictional.json"))
    args = parser.parse_args()
    os.makedirs(CACHE, exist_ok=True)

    # Previous dataset: preserve its (enriched) image URLs for
    # characters without a P18 image, and know which QIDs are new.
    old_images, old_qids = {}, set()
    if os.path.exists(args.out):
        with open(args.out, encoding="utf-8") as f:
            old_data = json.load(f)
        for p in old_data.get("characters", []):
            old_qids.add(p[0])
            if p[8]:
                old_images[p[0]] = p[8]
        print(f"previous dataset: {len(old_qids)} characters, "
              f"{len(old_images)} with images to preserve", flush=True)

    # 1. Candidate pool -------------------------------------------------
    rows = sparql(PREFIX +
                  "SELECT DISTINCT ?c ?sl ?st WHERE {"
                  " ?c wdt:P31/wdt:P279* wd:Q95074 ;"
                  " wikibase:sitelinks ?sl ; wikibase:statements ?st }",
                  "candidates.json")
    if rows is None:
        print("candidate pool unavailable and not cached; cannot "
              "build. Re-run later.", file=sys.stderr)
        sys.exit(2)
    cand = {}
    for r in rows:
        cand[qid_of(r["c"]["value"])] = (int(r["sl"]["value"]),
                                         int(r["st"]["value"]))
    # v4: never duplicate a QID that is already in the real pool
    # (a few mythological/historical figures are typed both ways),
    # so the combined 200,000 are all unique characters.
    real_path = os.path.join(ROOT, "public/data/real.json")
    if os.path.exists(real_path):
        with open(real_path, encoding="utf-8") as f:
            real_qids = {p[0] for p in json.load(f).get("people", [])}
        before = len(cand)
        cand = {q: v for q, v in cand.items() if q not in real_qids}
        print(f"excluded {before - len(cand)} candidates already in "
              f"the real pool", flush=True)
    print(f"candidates: {len(cand)}", flush=True)

    rows = sparql(PREFIX +
                  "SELECT DISTINCT ?c ?t WHERE {"
                  " ?c wdt:P31/wdt:P279* wd:Q95074 ; wdt:P31 ?t }",
                  "char-types.json")
    if rows is None:
        print("character types unavailable and not cached; cannot "
              "build. Re-run later.", file=sys.stderr)
        sys.exit(2)
    char_types = collections.defaultdict(set)
    for r in rows:
        char_types[qid_of(r["c"]["value"])].add(qid_of(r["t"]["value"]))
    print(f"direct type rows: {len(rows)}", flush=True)

    rows = sparql(PREFIX +
                  "SELECT DISTINCT ?c WHERE {"
                  " ?c wdt:P31/wdt:P279* wd:Q95074 ; rdfs:label ?l"
                  " FILTER(LANG(?l)='en') }",
                  "en-labels.json")
    if rows is None:
        print("en-label set unavailable and not cached; cannot "
              "build. Re-run later.", file=sys.stderr)
        sys.exit(2)
    has_en = {qid_of(r["c"]["value"]) for r in rows}
    print(f"with en label: {len(has_en)}", flush=True)

    distinct_types = sorted({t for v in char_types.values() for t in v})
    print(f"distinct direct types: {len(distinct_types)}", flush=True)

    # Medium ancestors of non-medium types (franchise/species types).
    anc_targets = " ".join("wd:" + q for q in list(MEDIUM_TYPE) + ["Q188784"])
    type_ancestors = collections.defaultdict(set)
    for chunk in chunked(distinct_types):
        values = " ".join(f"wd:{q}" for q in chunk)
        query = (PREFIX + "SELECT DISTINCT ?t ?anc WHERE {"
                 f" VALUES ?t {{ {values} }} VALUES ?anc {{ {anc_targets} }}"
                 " ?t wdt:P279* ?anc }")
        for r in sparql(query, chunk_cache("type-ancestors", chunk)) or []:
            type_ancestors[qid_of(r["t"]["value"])].add(
                qid_of(r["anc"]["value"]))
    type_labels = fetch_labels(distinct_types, "type-labels", "type labels")

    def type_flags(qid):
        flags = set()
        for t in char_types.get(qid, ()):
            if t in MEDIUM_TYPE:
                flags.add(MEDIUM_TYPE[t])
            else:
                for a in type_ancestors.get(t, ()):
                    if a in MEDIUM_TYPE:
                        flags.add(MEDIUM_TYPE[a])
        return flags

    # 2. Present-in-work for sitelinks>=1 (classification + series) -----
    famous = sorted((q for q, (sl, _st) in cand.items() if sl >= 1),
                    key=lambda q: (-cand[q][0], -cand[q][1], q))
    print(f"sitelinks>=1: {len(famous)}", flush=True)
    p1441 = fetch_values_claims(famous, ["P1441"], "p1441", "p1441")

    # Work types for works of unflagged famous characters.
    unflagged = [q for q in famous
                 if q not in OVERRIDES and not type_flags(q)]
    works_needed = sorted({w for q in unflagged
                           for w in p1441.get(q, {}).get("P1441", [])
                           if re.fullmatch(r"Q\d+", w)})
    print(f"unflagged famous: {len(unflagged)}, works to type: "
          f"{len(works_needed)}", flush=True)
    work_type_claims = fetch_values_claims(works_needed, ["P31"],
                                           "work-types", "work types")
    # Ancestors of those work types among WORK_TYPE_MEDIUM keys.
    distinct_work_types = sorted(
        {t for c in work_type_claims.values() for t in c.get("P31", [])})
    wt_targets = " ".join("wd:" + q for q in WORK_TYPE_MEDIUM)
    work_type_ancestors = collections.defaultdict(set)
    for chunk in chunked(distinct_work_types):
        values = " ".join(f"wd:{q}" for q in chunk)
        query = (PREFIX + "SELECT DISTINCT ?t ?anc WHERE {"
                 f" VALUES ?t {{ {values} }} VALUES ?anc {{ {wt_targets} }}"
                 " ?t wdt:P279* ?anc }")
        for r in sparql(query, chunk_cache("work-type-ancestors", chunk)) or []:
            work_type_ancestors[qid_of(r["t"]["value"])].add(
                qid_of(r["anc"]["value"]))
    print(f"distinct work types: {len(distinct_work_types)}", flush=True)

    def work_medium(work_qid):
        types = work_type_claims.get(work_qid, {}).get("P31", [])
        direct = {WORK_TYPE_MEDIUM[t] for t in types if t in WORK_TYPE_MEDIUM}
        if direct:
            return next(m for m in WORK_PRIORITY if m in direct)
        via_anc = {WORK_TYPE_MEDIUM[a] for t in types
                   for a in work_type_ancestors.get(t, ())
                   if a in WORK_TYPE_MEDIUM}
        if via_anc:
            return next(m for m in WORK_PRIORITY if m in via_anc)
        return None

    # 3. Classify + select ----------------------------------------------
    medium_of = {}
    for qid, (sl, _st) in cand.items():
        if qid in OVERRIDES:
            medium_of[qid] = OVERRIDES[qid]
            continue
        franchise = None
        for t in char_types.get(qid, ()):
            if t in FRANCHISE_TYPE_MEDIUM:
                franchise = FRANCHISE_TYPE_MEDIUM[t]
                break
            label = type_labels.get(t, {}).get("en", "")
            if "Pokémon" in label:
                franchise = 4
                break
            if "Digimon" in label:
                franchise = 0
                break
        if franchise is not None:
            medium_of[qid] = franchise
            continue
        flags = type_flags(qid)
        if flags:
            medium_of[qid] = next(m for m in PRIORITY if m in flags)
            continue
        if sl >= 1:
            votes = collections.Counter()
            for w in p1441.get(qid, {}).get("P1441", []):
                m = work_medium(w)
                if m is not None:
                    votes[m] += 1
            if votes:
                best = max(votes.values())
                medium_of[qid] = next(m for m in PRIORITY
                                      if votes.get(m, 0) == best)
                continue
        medium_of[qid] = 6

    def fame_key(qid):
        sl, st = cand[qid]
        return (-sl, -int(qid in has_en), -st, qid)

    pools = collections.defaultdict(list)
    for qid in cand:
        pools[medium_of[qid]].append(qid)
    for m in pools:
        pools[m].sort(key=fame_key)
    print("pools:", {MEDIUMS[m][0]: len(pools[m]) for m in sorted(pools)},
          flush=True)

    selected, selected_set = [], set()
    for m, quota in QUOTA.items():
        for qid in pools[m][:quota]:
            selected.append(qid)
            selected_set.add(qid)
    deficit = args.limit - len(selected)
    if deficit > 0:
        rest = sorted((q for q in cand if q not in selected_set),
                      key=fame_key)
        for qid in rest[:deficit]:
            selected.append(qid)
            selected_set.add(qid)
    forced = []
    for qid, name in NAMED.items():
        if qid not in selected_set:
            # Swap out the least famous selected character of the
            # same medium (or overall) that is not itself named.
            tail = sorted((q for q in selected if q not in NAMED),
                          key=fame_key, reverse=True)
            same = [q for q in tail if medium_of[q] == medium_of[qid]]
            drop = (same or tail)[0]
            selected.remove(drop)
            selected_set.discard(drop)
            selected.append(qid)
            selected_set.add(qid)
            forced.append(f"{name} ({qid}) in, {drop} out")
    assert len(selected) == args.limit and len(selected_set) == args.limit
    selected.sort(key=fame_key)
    medium_counts = collections.Counter(medium_of[q] for q in selected)
    print("selected medium counts:",
          {MEDIUMS[m][0]: medium_counts[m] for m in sorted(medium_counts)},
          flush=True)
    if forced:
        print("force-included:", forced, flush=True)

    # 4. Claims for selected + their works -------------------------------
    claims = fetch_values_claims(selected, CLAIM_PROPS, "claims", "claims")
    works = sorted({w for q in selected
                    for w in claims.get(q, {}).get("P1441", [])
                    if re.fullmatch(r"Q\d+", w)})
    print(f"distinct present-in works: {len(works)}", flush=True)
    work_claims = fetch_values_claims(works, WORK_CLAIM_PROPS,
                                      "work-claims3", "work claims")
    # Medium of every present-in work (for creator/genre filtering):
    # direct work type, else its ancestors among WORK_TYPE_MEDIUM.
    all_work_types = sorted({t for c in work_claims.values()
                             for t in c.get("P31", [])})
    wt_targets = " ".join("wd:" + q for q in WORK_TYPE_MEDIUM)
    all_work_type_ancestors = collections.defaultdict(set)
    for chunk in chunked(all_work_types):
        values = " ".join(f"wd:{q}" for q in chunk)
        query = (PREFIX + "SELECT DISTINCT ?t ?anc WHERE {"
                 f" VALUES ?t {{ {values} }} VALUES ?anc {{ {wt_targets} }}"
                 " ?t wdt:P279* ?anc }")
        for r in sparql(query, chunk_cache("all-work-type-ancestors", chunk)) or []:
            all_work_type_ancestors[qid_of(r["t"]["value"])].add(
                qid_of(r["anc"]["value"]))

    def present_work_medium(work_qid):
        types = work_claims.get(work_qid, {}).get("P31", [])
        direct = {WORK_TYPE_MEDIUM[t] for t in types if t in WORK_TYPE_MEDIUM}
        if direct:
            return next(m for m in WORK_PRIORITY if m in direct)
        via = {WORK_TYPE_MEDIUM[a] for t in types
               for a in all_work_type_ancestors.get(t, ())
               if a in WORK_TYPE_MEDIUM}
        if via:
            return next(m for m in WORK_PRIORITY if m in via)
        return None

    def is_series_work(work_qid):
        return any(t in SERIES_WORK_TYPES
                   for t in work_claims.get(work_qid, {}).get("P31", []))

    def is_episode_work(work_qid):
        return any(t in EPISODE_WORK_TYPES
                   for t in work_claims.get(work_qid, {}).get("P31", []))

    # Character labels/descriptions (en/bn, fallback label languages).
    text = {}
    chunks = chunked(selected)
    for ci, chunk in enumerate(chunks):
        values = " ".join(f"wd:{q}" for q in chunk)
        query = (PREFIX + "SELECT ?e ?kind ?text WHERE {\n"
                 f" VALUES ?e {{ {values} }}\n"
                 " { ?e rdfs:label ?text . BIND('label' AS ?kind)"
                 "   FILTER(LANG(?text) IN ('en','bn','mul','ja','ko')) }\n"
                 " UNION { ?e schema:description ?text ."
                 "   BIND('desc' AS ?kind)"
                 "   FILTER(LANG(?text) IN ('en','bn')) } }")
        for r in sparql(query, chunk_cache("char-text", chunk)) or []:
            e = qid_of(r["e"]["value"])
            lang = r["text"].get("xml:lang", "")
            text.setdefault(e, {})[f"{r['kind']['value']}_{lang}"] = \
                r["text"]["value"]
        if (ci + 1) % 10 == 0 or ci + 1 == len(chunks):
            print(f"char text chunks {ci + 1}/{len(chunks)}", flush=True)

    # Aliases (skos:altLabel en/bn) for the selected characters.
    aliases_raw = collections.defaultdict(list)
    chunks = chunked(selected)
    for ci, chunk in enumerate(chunks):
        values = " ".join(f"wd:{q}" for q in chunk)
        query = (PREFIX +
                 "PREFIX skos: <http://www.w3.org/2004/02/skos/core#>\n"
                 "SELECT ?e ?alias WHERE {\n"
                 f" VALUES ?e {{ {values} }}\n"
                 " ?e skos:altLabel ?alias . "
                 "FILTER(LANG(?alias) IN ('en','bn')) }")
        for r in sparql(query, chunk_cache("aliases", chunk)) or []:
            e = qid_of(r["e"]["value"])
            lang = r["alias"].get("xml:lang", "")
            aliases_raw[e].append((0 if lang == "en" else 1,
                                   r["alias"]["value"]))
        if (ci + 1) % 10 == 0 or ci + 1 == len(chunks):
            print(f"alias chunks {ci + 1}/{len(chunks)}", flush=True)

    # 5. Tag candidates + frequencies ------------------------------------
    def char_species(qid):
        out = []
        for t in char_types.get(qid, ()):
            if t in MEDIUM_TYPE:
                continue
            label = type_labels.get(t, {}).get("en", "")
            sp = species_of_type(label)
            if sp and sp not in out:
                out.append(sp)
        return out

    def char_roles(qid):
        out = []
        for t in char_types.get(qid, ()):
            if t == "Q188784" or "Q188784" in type_ancestors.get(t, ()):
                if "superhero" not in out:
                    out.append("superhero")
                continue
            label = type_labels.get(t, {}).get("en", "")
            role = ROLE_TYPE_LABELS.get(label)
            if role and role not in out:
                out.append(role)
        return out

    # Per-character raw tag values per kind: list of keys (QID or label).
    raw = {}
    freq = {kind: collections.Counter() for kind in TAG_TYPES}
    for qid in selected:
        c = claims.get(qid, {})
        works_q = [w for w in c.get("P1441", []) if re.fullmatch(r"Q\d+", w)]
        # Creators/genres only from works matching the character's
        # medium (or franchise works with no medium), never episodes:
        # otherwise Harry Potter's creator is a film director and
        # Goku's genre is "vampire film".
        preferred = [w for w in works_q if not is_episode_work(w) and
                     present_work_medium(w) in (medium_of[qid], None)]
        creators, genres = [], list(c.get("P136", []))
        for w in preferred:
            wc = work_claims.get(w, {})
            for cr in wc.get("P170", []) + wc.get("P50", []):
                if cr not in creators:
                    creators.append(cr)
            for g in wc.get("P136", []):
                if g not in genres:
                    genres.append(g)
        if not creators:  # fall back to any non-episode work
            for w in works_q:
                if is_episode_work(w):
                    continue
                wc = work_claims.get(w, {})
                for cr in wc.get("P170", []) + wc.get("P50", []):
                    if cr not in creators:
                        creators.append(cr)
        species = char_species(qid)
        entry = {
            "series": [w for w in works_q if not is_episode_work(w)],
            "universe": [v for v in c.get("P1080", [])
                         if re.fullmatch(r"Q\d+", v)],
            "species": species,  # labels; P172 QIDs added below
            "species_qids": [v for v in c.get("P172", [])
                             if re.fullmatch(r"Q\d+", v)],
            "role": char_roles(qid),
            "role_qids": [v for v in c.get("P2868", [])
                          if re.fullmatch(r"Q\d+", v)],
            "ability": [v for v in c.get("P1552", [])
                        if re.fullmatch(r"Q\d+", v)],
            "creator": creators,
            "occupation": [v for v in c.get("P106", [])
                           if re.fullmatch(r"Q\d+", v)],
            "genre": [v for v in genres if re.fullmatch(r"Q\d+", v)],
        }
        raw[qid] = entry
        for kind in TAG_TYPES:
            for key in set(entry[kind]):
                freq[kind][key] += 1
        for key in set(entry["species_qids"]):
            freq["species"][("qid", key)] += 1
        for key in set(entry["role_qids"]):
            freq["role"][("qid", key)] += 1

    MIN_FREQ = {"series": 3, "ability": 20}
    def min_freq(kind):
        return MIN_FREQ.get(kind, 10)

    # Labels for every QID-valued tag candidate passing its threshold.
    label_qids = set()
    for kind in TAG_TYPES:
        for key, n in freq[kind].items():
            if n < min_freq(kind):
                continue
            if isinstance(key, tuple):
                label_qids.add(key[1])
            elif re.fullmatch(r"Q\d+", str(key)):
                label_qids.add(key)
    print(f"tag value labels needed: {len(label_qids)}", flush=True)
    tag_labels = fetch_labels(label_qids, "tag-labels", "tag labels")

    def label_pair(qid):
        lab = tag_labels.get(qid, {})
        en = lab.get("en", "")
        bn = lab.get("bn", "") or BN_LABELS.get(en, "")
        return en, bn

    # Merge P172 species / P2868 role QIDs into label space, recount.
    # Ability QIDs become labels only for whitelisted abilities;
    # occupation superhero/supervillain also becomes a role.
    for qid in selected:
        entry = raw[qid]
        for v in entry.pop("species_qids"):
            en, _bn = label_pair(v)
            if not en or en in ETHNICITY_EXCLUDE or en.endswith(" people"):
                continue
            sp = species_of_type(en)
            if sp and sp not in entry["species"]:
                entry["species"].append(sp)
        for v in entry.pop("role_qids"):
            en, _bn = label_pair(v)
            if en in ROLE_CLAIM_LABELS and en not in entry["role"]:
                entry["role"].append(en)
        abilities = []
        for v in entry["ability"]:
            en, _bn = label_pair(v)
            if en in ABILITY_LABELS and en not in abilities:
                abilities.append(en)
        entry["ability"] = abilities
        kept_occupations = []
        for v in entry["occupation"]:
            en, _bn = label_pair(v)
            if en in ("superhero", "supervillain"):
                if en not in entry["role"]:
                    entry["role"].append(en)
            else:
                kept_occupations.append(v)
        entry["occupation"] = kept_occupations
    for kind in ("species", "role", "ability"):
        freq[kind] = collections.Counter()
        for qid in selected:
            for key in set(raw[qid][kind]):
                freq[kind][key] += 1

    # 6. Build tag dictionary + character rows ----------------------------
    tag_dict, tag_index = [], {}

    def tag_idx(type_idx, key, en, bn):
        if not en or len(en) > 80:
            return -1
        k = (type_idx, key)
        if k not in tag_index:
            tag_index[k] = len(tag_dict)
            tag_dict.append([type_idx, en, bn or BN_LABELS.get(en, "")])
        return tag_index[k]

    # kind -> (type idx, cap, sort by freq descending?)
    KIND_RULES = [
        ("series", 0, 3, True),
        ("species", 2, 3, False),
        ("universe", 1, 2, True),
        ("role", 3, 2, False),
        ("ability", 4, 3, False),
        ("occupation", 6, 3, False),
        ("creator", 5, 2, True),
        ("genre", 7, 3, True),
    ]

    # Description fallback: labels of present-in works for
    # characters with neither a Wikidata description nor a series
    # tag, so the guess screen can say "Character from X" instead
    # of a generic medium label.
    desc_work_qids = set()
    for qid in selected:
        if text.get(qid, {}).get("desc_en"):
            continue
        if any(freq["series"][w] >= min_freq("series")
               and 0 < len(label_pair(w)[0]) <= 80
               for w in raw[qid]["series"]):
            continue
        desc_work_qids.update(raw[qid]["series"])
    print(f"desc fallback work labels needed: {len(desc_work_qids)}",
          flush=True)
    desc_work_labels = fetch_labels(desc_work_qids, "desc-work-labels",
                                    "desc work labels") \
        if desc_work_qids else {}

    characters = []
    image_stats = {"p18": 0, "preservedFromPrevious": 0, "none": 0}
    alias_stats = {"withAlias": 0}
    for qid in selected:
        c = claims.get(qid, {})
        t = text.get(qid, {})
        sl, st = cand[qid]
        name_en = (t.get("label_en") or t.get("label_mul")
                   or t.get("label_ja") or t.get("label_ko")
                   or t.get("label_bn") or qid)
        name_bn = t.get("label_bn", "")
        desc_en = t.get("desc_en", "")
        desc_bn = t.get("desc_bn", "")

        tags = []
        series_en = ""
        for kind, type_idx, cap, freq_desc in KIND_RULES:
            values = [v for v in raw[qid][kind]
                      if freq[kind][v] >= min_freq(kind)]
            if kind == "series":
                # Own-medium series/franchise works first (Naruto,
                # Mario), then most-shared works; crossover games
                # (Smash Bros / Kingdom Hearts) must not outrank
                # the character's own series.
                values.sort(
                    key=lambda v: (
                        present_work_medium(v) == medium_of[qid],
                        is_series_work(v), freq[kind][v]),
                    reverse=True)
            else:
                values.sort(key=lambda v: freq[kind][v],
                            reverse=freq_desc)
            kept, seen_labels = 0, set()
            for v in values:
                if kept >= cap or len(tags) >= MAX_TAGS:
                    break
                if re.fullmatch(r"Q\d+", str(v)):
                    en, bn = label_pair(v)
                    key = v
                else:
                    en, bn, key = v, BN_LABELS.get(v, ""), ("label", v)
                if en in seen_labels:
                    continue  # e.g. Naruto manga + anime, same label
                ti = tag_idx(type_idx, key, en, bn)
                if ti >= 0 and ti not in tags:
                    tags.append(ti)
                    seen_labels.add(en)
                    kept += 1
                    if kind == "series" and not series_en:
                        series_en = en
        if not desc_en and not series_en:
            works_sorted = sorted(
                raw[qid]["series"],
                key=lambda w: (is_series_work(w), freq["series"][w]),
                reverse=True)
            for w in works_sorted:
                lab = desc_work_labels.get(w, {}).get("en", "")
                if lab:
                    series_en = lab
                    break
        if not desc_en and series_en:
            desc_en = f"Character from {series_en}"
        elif not desc_en:
            desc_en = f"{MEDIUMS[medium_of[qid]][0]} character"

        genders = set(c.get("P21", []))
        gender = 0
        if genders & MALE and not genders & FEMALE:
            gender = 1
        elif genders & FEMALE and not genders & MALE:
            gender = 2

        years = [y for y in (year_of(v) for v in c.get("P571", []))
                 if y is not None]
        if not years:
            for w in raw[qid]["series"]:
                wc = work_claims.get(w, {})
                for prop in ("P571", "P577", "P580"):
                    for v in wc.get(prop, []):
                        y = year_of(v)
                        if y is not None:
                            years.append(y)
        debut = min(years) if years else None

        fame = min(220, 10 + sl * 6 + min(20, st // 10))
        if c.get("P18"):
            image = image_filename(c["P18"][0])
            image_stats["p18"] += 1
        elif old_images.get(qid):
            # No P18: carry over the previous enriched image URL
            # (Wikipedia/Kitsu) so the rebuild does not lose it.
            image = old_images[qid]
            image_stats["preservedFromPrevious"] += 1
        else:
            image = ""
            image_stats["none"] += 1
        aliases = clean_aliases(aliases_raw.get(qid, []), name_en, name_bn)
        if aliases:
            alias_stats["withAlias"] += 1
        characters.append([
            qid, name_en, name_bn, desc_en[:120], desc_bn[:120],
            gender, debut, fame, image, medium_of[qid], tags,
            ", ".join(aliases),
        ])

    # 7. Coverage + write --------------------------------------------------
    def pct(n):
        return round(n / len(characters) * 1000) / 10 if characters else 0

    series_type = TAG_TYPES.index("series")

    def coverage_of(rows):
        def rpct(n):
            return round(n / len(rows) * 1000) / 10 if rows else 0
        sl_dist = collections.Counter()
        for p in rows:
            sl = cand[p[0]][0]
            sl_dist[">=10" if sl >= 10 else ">=5" if sl >= 5 else
                    ">=2" if sl >= 2 else "1" if sl == 1 else "0"] += 1
        return {
            "total": len(rows),
            "withImage": rpct(sum(1 for p in rows if p[8])),
            "withBanglaName": rpct(sum(1 for p in rows if p[2])),
            "withBanglaDesc": rpct(sum(1 for p in rows if p[4])),
            "withGender": rpct(sum(1 for p in rows if p[5] > 0)),
            "withDebutYear": rpct(sum(1 for p in rows
                                      if p[6] is not None)),
            "withSeriesTag": rpct(sum(
                1 for p in rows
                if any(tag_dict[ti][0] == series_type for ti in p[10]))),
            "withTags": rpct(sum(1 for p in rows if p[10])),
            "withAlias": rpct(sum(1 for p in rows if p[11])),
            "avgTags": round(sum(len(p[10]) for p in rows) / len(rows), 2)
                       if rows else 0,
            "sitelinks": {k: sl_dist.get(k, 0)
                          for k in (">=10", ">=5", ">=2", "1", "0")},
        }

    coverage = coverage_of(characters)
    new_characters = [p for p in characters if p[0] not in old_qids]
    coverage_new = coverage_of(new_characters)
    fame_values = [p[7] for p in characters]
    fame_new = [p[7] for p in new_characters]
    data = {
        "meta": {
            "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "version": 4,
            "pool": "fictional",
            "count": len(characters),
            "previousCount": len(old_qids),
            "newCount": len(new_characters),
            "mediumCounts": {MEDIUMS[m][0]: medium_counts[m]
                             for m in sorted(medium_counts)},
            "coverage": coverage,
            "coverageNew": coverage_new,
            "fameRange": [min(fame_values), max(fame_values)],
            "fameRangeNew": [min(fame_new), max(fame_new)]
                            if fame_new else None,
            "imageStats": image_stats,
            "aliasStats": alias_stats,
            "enrichmentRateLimited": STATE["rate_limited"],
            "source": (
                "Wikidata (CC0) via WDQS v2 SPARQL "
                "(query-next.wikidata.org): fictional characters "
                "(P31/P279* Q95074) ranked by sitelinks/statements, "
                "medium quotas (v3 x1.5) with fame fill; claims "
                "P21/P31/P1441/P1080/P172/P2868/P1552/P106/P136/P18/"
                "P571, work P170/P571/P136, skos:altLabel aliases; "
                "images are Wikimedia Commons P18 filenames, or the "
                "previous dataset's enriched image URL where no P18 "
                "exists (each image keeps its own license)"
            ),
            "schema": ("[qid, nameEn, nameBn, descEn, descBn, "
                       "gender(0=?,1=male,2=female), debutYear, fame, "
                       "imageFilenameOrUrl, mediumIdx, tagIdx[], "
                       "aliasesEn]"),
        },
        "mediums": MEDIUMS,
        "tagTypes": TAG_TYPES,
        "tags": tag_dict,
        "characters": characters,
    }
    # Validation
    assert len({p[0] for p in characters}) == len(characters) == args.limit
    for p in characters:
        assert len(p) == 12, p
        assert 0 <= p[9] < len(MEDIUMS)
        assert all(0 <= ti < len(tag_dict) for ti in p[10])
        assert len(p[10]) <= MAX_TAGS
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Wrote {args.out} ({os.path.getsize(args.out) / 1e6:.1f} MB)")
    print(json.dumps(coverage, indent=2, ensure_ascii=False))
    print("medium counts:", data["meta"]["mediumCounts"])
    tag_by_type = collections.Counter(TAG_TYPES[t[0]] for t in tag_dict)
    print("tags by type:", dict(tag_by_type), "total tags", len(tag_dict))
    by_qid = {p[0]: p for p in characters}
    for qid, name in NAMED.items():
        p = by_qid.get(qid)
        print(f"named {name}:",
              f"{p[1]} medium={MEDIUMS[p[9]][0]} fame={p[7]} "
              f"image={'yes' if p[8] else 'no'} aliases={p[11]!r}"
              if p else "MISSING")
    print("coverageNew:", json.dumps(coverage_new, ensure_ascii=False))
    print("imageStats:", image_stats, "aliasStats:", alias_stats,
          "rateLimited:", STATE["rate_limited"],
          "queries:", STATE["queries"], "cacheHits:", STATE["cache_hits"])


if __name__ == "__main__":
    main()
