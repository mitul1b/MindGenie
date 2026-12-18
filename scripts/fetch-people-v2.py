#!/usr/bin/env python3
"""
MindGenie v2 dataset builder.

Builds public/data/people.json with the world's most famous real people:
  - Pantheon 2.0 (2025): fame ranking by Wikipedia language editions,
    occupation, gender, birth/death year, birth country.
    https://pantheon.world/data/datasets
  - Wikidata via the WDQS v2 SPARQL endpoint (query-next.wikidata.org, QLever backend):
    specific occupations (P106), field (P101), genre (P136),
    instrument (P1303), team (P54), playing position (P413),
    sport (P641), award (P166), office (P39), party (P102),
    employer (P108), education (P69), member of (P463),
    movement (P135), religion (P140), citizenship (P27),
    image (P18), Bangla/English labels and descriptions.
    Wikidata content is CC0.
  - English Wikipedia API: thumbnail, short description, Bangla title
    for people not already in the v1 dataset.
  - v1 dataset (scripts/.cache/people-v1.json) is reused for
    images/descriptions/Bangla names where available.

Images are not downloaded; only the Wikimedia Commons filename is
stored and the browser loads it from Special:FilePath at guess time.
Each image keeps its own license on Wikimedia Commons.

All network responses are cached under scripts/.cache (qlever-v2/,
wiki-v2/) so the script can be re-run and resumes where it stopped.
Requests are sequential with a proper User-Agent and small delays;
on HTTP 429 the script stops and can be re-run later.

Usage: python3 scripts/fetch-people-v2.py [--limit 60000]
"""
import argparse
import collections
import importlib.util
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "scripts", ".cache")
UA = "MindGenieDataset/2.0 (educational guessing-game project)"
QLEVER = "https://query-next.wikidata.org/sparql"  # WDQS v2 (QLever backend)
WIKI_API = "https://en.wikipedia.org/w/api.php"

# Reuse constants/helpers from the v1 builder.
_spec = importlib.util.spec_from_file_location(
    "fallback", os.path.join(ROOT, "scripts", "fetch-people-fallback.py")
)
fb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fb)

TAG_TYPES = fb.TAG_TYPES + ["movement", "religion"]
# property -> (tag type index, min frequency in dataset, max per person)
TAG_PROPS = [
    ("P54", 0, 5, 4),    # team
    ("P641", 1, 5, 2),   # sport
    ("P413", 2, 10, 2),  # playing position
    ("P39", 3, 5, 3),    # office
    ("P101", 4, 10, 3),  # field of work
    ("P136", 5, 10, 3),  # genre
    ("P1303", 6, 5, 2),  # instrument
    ("P102", 8, 5, 2),   # party
    ("P463", 11, 10, 3), # member of
    ("P135", 12, 10, 2), # movement
    ("P140", 13, 20, 1), # religion
    ("P166", 7, 25, 3),  # award
    ("P69", 9, 10, 2),   # education
    ("P108", 10, 10, 2), # employer
]
CLAIM_PROPS = [p for p, *_ in TAG_PROPS] + ["P106", "P27", "P18"]
MAX_TAGS_PER_PERSON = 18

COUNTRY_NORMALIZE = {
    "United States of America": "United States",
    "United Kingdom of Great Britain and Northern Ireland": "United Kingdom",
    "Republic of Korea": "South Korea",
    "Democratic People's Republic of Korea": "North Korea",
    "People's Republic of China": "China",
    "Russian Federation": "Russia",
    "Czech Republic": "Czechia",
    "Iran": "Iran",
    "Islamic Republic of Iran": "Iran",
    "Republic of India": "India",
    "Federal Republic of Germany": "Germany",
    "Kingdom of Spain": "Spain",
    "Kingdom of the Netherlands": "Netherlands",
    "Kingdom of Belgium": "Belgium",
    "Kingdom of Sweden": "Sweden",
    "Kingdom of Denmark": "Denmark",
    "Kingdom of Norway": "Norway",
    "Republic of Poland": "Poland",
    "Republic of Turkey": "Türkiye",
    "Turkey": "Türkiye",
    "Republic of Indonesia": "Indonesia",
    "Federative Republic of Brazil": "Brazil",
    "Argentine Republic": "Argentina",
    "United Mexican States": "Mexico",
    "Commonwealth of Australia": "Australia",
    "Republic of South Africa": "South Africa",
    "Federal Republic of Nigeria": "Nigeria",
    "Arab Republic of Egypt": "Egypt",
    "Kingdom of Saudi Arabia": "Saudi Arabia",
    "State of Israel": "Israel",
    "Republic of Iraq": "Iraq",
    "Republic of Ireland": "Ireland",
    "Hellenic Republic": "Greece",
    "Portuguese Republic": "Portugal",
    "Republic of Finland": "Finland",
    "Republic of Austria": "Austria",
    "Swiss Confederation": "Switzerland",
    "Republic of Hungary": "Hungary",
    "Romania": "Romania",
    "Republic of Croatia": "Croatia",
    "Republic of Serbia": "Serbia",
    "Ukraine": "Ukraine",
    "Republic of Belarus": "Belarus",
    "Republic of Lithuania": "Lithuania",
    "Syrian Arab Republic": "Syria",
    "People's Democratic Republic of Algeria": "Algeria",
    "Kingdom of Morocco": "Morocco",
    "Islamic Republic of Afghanistan": "Afghanistan",
    "New Zealand": "New Zealand",
    "Federal Democratic Republic of Nepal": "Nepal",
    "Democratic Socialist Republic of Sri Lanka": "Sri Lanka",
    "Malaysia": "Malaysia",
    "Kingdom of Thailand": "Thailand",
    "Socialist Republic of Vietnam": "Vietnam",
    "Republic of the Philippines": "Philippines",
    "Republic of the Union of Myanmar": "Myanmar",
    "Kingdom of Bhutan": "Bhutan",
    "People's Republic of Bangladesh": "Bangladesh",
    "Islamic Republic of Pakistan": "Pakistan",
    "Japan": "Japan",
    "French Republic": "France",
    "Italian Republic": "Italy",
    "Canada": "Canada",
    "Republic of Colombia": "Colombia",
}

# Bangla labels for common tag/occupation values (Wikidata bn label
# is used first when available; this fills the gaps).
BN_LABELS = {
    # sports
    "association football": "ফুটবল", "cricket": "ক্রিকেট", "tennis": "টেনিস",
    "basketball": "বাস্কেটবল", "athletics": "অ্যাথলেটিকস", "swimming": "সাঁতার",
    "boxing": "বক্সিং", "golf": "গলফ", "chess": "দাবা", "baseball": "বেসবল",
    "ice hockey": "আইস হকি", "volleyball": "ভলিবল", "rugby union": "রাগবি",
    "Formula One": "ফর্মুলা ওয়ান", "badminton": "ব্যাডমিন্টন",
    "table tennis": "টেবিল টেনিস", "wrestling": "কুস্তি", "judo": "জুডো",
    "cycling": "সাইক্লিং", "gymnastics": "জিমন্যাস্টিকস", "skiing": "স্কিইং",
    "American football": "আমেরিকান ফুটবল", "mixed martial arts": "মিশ্র মার্শাল আর্ট",
    # positions
    "goalkeeper": "গোলকিপার", "defender": "ডিফেন্ডার", "midfielder": "মিডফিল্ডার",
    "forward": "ফরোয়ার্ড", "striker": "স্ট্রাইকার", "winger": "উইঙ্গার",
    "centre-back": "সেন্টার-ব্যাক", "full-back": "ফুল-ব্যাক",
    "attacking midfielder": "অ্যাটাকিং মিডফিল্ডার", "defensive midfielder": "ডিফেন্সিভ মিডফিল্ডার",
    # genres
    "pop music": "পপ গান", "rock music": "রক গান", "hip-hop": "হিপ-হপ",
    "jazz": "জ্যাজ", "classical music": "শাস্ত্রীয় সংগীত", "blues": "ব্লুজ",
    "country music": "কান্ট্রি গান", "electronic music": "ইলেকট্রনিক গান",
    "folk music": "লোকগান", "rhythm and blues": "রিদম অ্যান্ড ব্লুজ",
    "heavy metal": "হেভি মেটাল", "punk rock": "পাঙ্ক রক", "soul music": "সোল গান",
    "reggae": "রেগে", "opera": "অপেরা", "drama": "নাটক", "comedy": "কমেডি",
    "action film": "অ্যাকশন চলচ্চিত্র", "horror film": "ভৌতিক চলচ্চিত্র",
    # instruments
    "piano": "পিয়ানো", "guitar": "গিটার", "violin": "বেহালা", "voice": "কণ্ঠ",
    "drums": "ড্রামস", "saxophone": "স্যাক্সোফোন", "trumpet": "ট্রাম্পেট",
    "cello": "চেলো", "flute": "বাঁশি", "organ": "অর্গান", "harp": "হার্প",
    "clarinet": "ক্ল্যারিনেট", "bass guitar": "বেজ গিটার",
    # fields
    "physics": "পদার্থবিজ্ঞান", "chemistry": "রসায়ন", "biology": "জীববিজ্ঞান",
    "mathematics": "গণিত", "astronomy": "জ্যোতির্বিজ্ঞান", "medicine": "চিকিৎসাবিজ্ঞান",
    "philosophy": "দর্শন", "history": "ইতিহাস", "economics": "অর্থনীতি",
    "computer science": "কম্পিউটার বিজ্ঞান", "psychology": "মনোবিজ্ঞান",
    "literature": "সাহিত্য", "painting": "চিত্রকলা", "music": "সংগীত",
    "politics": "রাজনীতি", "law": "আইন", "engineering": "প্রকৌশল",
    "geology": "ভূতত্ত্ব", "botany": "উদ্ভিদবিজ্ঞান", "zoology": "প্রাণিবিজ্ঞান",
    "linguistics": "ভাষাবিজ্ঞান", "sociology": "সমাজবিজ্ঞান",
    "theology": "ধর্মতত্ত্ব", "architecture": "স্থাপত্য",
    # religions
    "Islam": "ইসলাম", "Christianity": "খ্রিস্টধর্ম", "Catholic Church": "ক্যাথলিক ধর্ম",
    "Hinduism": "হিন্দুধর্ম", "Buddhism": "বৌদ্ধধর্ম", "Judaism": "ইহুদিধর্ম",
    "atheism": "নাস্তিকতা", "Protestantism": "প্রোটেস্ট্যান্ট ধর্ম",
    "Eastern Orthodoxy": "পূর্ব অর্থোডক্স ধর্ম", "Anglicanism": "অ্যাংলিকান ধর্ম",
    "Lutheranism": "লুথেরান ধর্ম", "Sikhism": "শিখধর্ম",
    # occupations
    "association football player": "ফুটবল খেলোয়াড়", "footballer": "ফুটবলার",
    "soccer player": "ফুটবল খেলোয়াড়", "religious figure": "ধর্মীয় ব্যক্তিত্ব",
    "social activist": "সমাজকর্মী", "military personnel": "সামরিক ব্যক্তি",
    "nobleman": "অভিজাত ব্যক্তি", "politician": "রাজনীতিবিদ",
    "cricketer": "ক্রিকেটার", "actor": "অভিনেতা", "actress": "অভিনেত্রী",
    "film actor": "চলচ্চিত্র অভিনেতা", "television actor": "টেলিভিশন অভিনেতা",
    "singer": "গায়ক", "singer-songwriter": "গায়ক-গীতিকার", "songwriter": "গীতিকার",
    "composer": "সুরকার", "musician": "সংগীতশিল্পী", "writer": "লেখক",
    "poet": "কবি", "novelist": "ঔপন্যাসিক", "politician": "রাজনীতিবিদ",
    "painter": "চিত্রশিল্পী", "physicist": "পদার্থবিজ্ঞানী", "chemist": "রসায়নবিদ",
    "biologist": "জীববিজ্ঞানী", "mathematician": "গণিতবিদ", "philosopher": "দার্শনিক",
    "astronomer": "জ্যোতির্বিজ্ঞানী", "historian": "ইতিহাসবিদ", "economist": "অর্থনীতিবিদ",
    "engineer": "প্রকৌশলী", "inventor": "উদ্ভাবক", "physician": "চিকিৎসক",
    "architect": "স্থপতি", "journalist": "সাংবাদিক", "photographer": "আলোকচিত্রী",
    "sculptor": "ভাস্কর", "film director": "চলচ্চিত্র পরিচালক",
    "film producer": "চলচ্চিত্র প্রযোজক", "screenwriter": "চিত্রনাট্যকার",
    "tennis player": "টেনিস খেলোয়াড়", "basketball player": "বাস্কেটবল খেলোয়াড়",
    "athlete": "অ্যাথলেট", "boxer": "বক্সার", "chess player": "দাবাড়ু",
    "racing driver": "রেসিং চালক", "golfer": "গলফার", "swimmer": "সাঁতারু",
    "military officer": "সামরিক কর্মকর্তা", "diplomat": "কূটনীতিক",
    "businessperson": "ব্যবসায়ী", "entrepreneur": "উদ্যোক্তা",
    "university teacher": "বিশ্ববিদ্যালয়ের শিক্ষক", "professor": "অধ্যাপক",
    "lawyer": "আইনজীবী", "judge": "বিচারক", "priest": "পুরোহিত",
    "Catholic priest": "ক্যাথলিক পুরোহিত", "bishop": "বিশপ", "pope": "পোপ",
    "model": "মডেল", "dancer": "নৃত্যশিল্পী", "comedian": "কৌতুকশিল্পী",
    "YouTuber": "ইউটিউবার", "rapper": "র‍্যাপার", "DJ": "ডিজে",
    "computer scientist": "কম্পিউটার বিজ্ঞানী", "programmer": "প্রোগ্রামার",
    "psychologist": "মনোবিজ্ঞানী", "sociologist": "সমাজবিজ্ঞানী",
    "anthropologist": "নৃবিজ্ঞানী", "archaeologist": "প্রত্নতত্ত্ববিদ",
    "linguist": "ভাষাবিদ", "geologist": "ভূতত্ত্ববিদ", "botanist": "উদ্ভিদবিজ্ঞানী",
    "zoologist": "প্রাণিবিজ্ঞানী", "explorer": "অভিযাত্রী", "astronaut": "নভোচারী",
    "chef": "রাঁধুনি", "activist": "সমাজকর্মী", "human rights activist": "মানবাধিকার কর্মী",
    "playwright": "নাট্যকার", "translator": "অনুবাদক", "editor": "সম্পাদক",
    "conductor": "সংগীত পরিচালক", "pianist": "পিয়ানিস্ট", "guitarist": "গিটারিস্ট",
    "violinist": "বেহালাবাদক", "illustrator": "চিত্রকর", "designer": "নকশাকার",
    "animator": "অ্যানিমেটর", "voice actor": "কণ্ঠ অভিনেতা",
    # awards / offices
    "Nobel Prize in Physics": "পদার্থবিজ্ঞানে নোবেল পুরস্কার",
    "Nobel Prize in Chemistry": "রসায়নে নোবেল পুরস্কার",
    "Nobel Prize in Literature": "সাহিত্যে নোবেল পুরস্কার",
    "Nobel Peace Prize": "নোবেল শান্তি পুরস্কার",
    "Nobel Prize in Physiology or Medicine": "চিকিৎসাবিজ্ঞানে নোবেল পুরস্কার",
    "Academy Award for Best Actor": "সেরা অভিনেতার অস্কার",
    "Academy Award for Best Actress": "সেরা অভিনেত্রীর অস্কার",
    "president": "রাষ্ট্রপতি", "prime minister": "প্রধানমন্ত্রী",
    "member of parliament": "সংসদ সদস্য", "senator": "সিনেটর",
    "monarch": "রাজা/রানী", "king": "রাজা", "queen": "রানী",
    "FIFA World Cup": "ফিফা বিশ্বকাপ",
}


def http_post(url, data, timeout=90):
    req = urllib.request.Request(
        url, data=data,
        headers={"User-Agent": UA, "Accept": "application/sparql-results+json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def sparql(query, cache_path):
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            return json.load(f)
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    last = None
    for attempt in range(4):
        try:
            raw = http_post(QLEVER, urllib.parse.urlencode({"query": query, "format": "json"}).encode())
            rows = json.loads(raw)["results"]["bindings"]
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(rows, f, ensure_ascii=False)
            time.sleep(2)  # be polite: stay well under WDQS rate limits
            return rows
        except urllib.error.HTTPError as e:
            if e.code == 429:
                print("HTTP 429 from WDQS: stopping; re-run later to resume "
                      "from cache.", file=sys.stderr)
                sys.exit(2)
            last = e
            time.sleep(5 * (attempt + 1))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(5 * (attempt + 1))
    raise last


def qid_of(uri):
    return uri.rsplit("/", 1)[-1]


def fetch_claims(qids):
    """Return {qid: {prop: [value, ...]}} via WDQS in chunks of 1000."""
    claims = collections.defaultdict(lambda: collections.defaultdict(list))
    chunks = [qids[i:i + 1000] for i in range(0, len(qids), 1000)]
    for ci, chunk in enumerate(chunks):
        cache_path = os.path.join(CACHE, "qlever-v2", f"claims1k-{ci:04d}.json")
        values = " ".join(f"wd:{q}" for q in chunk)
        # Direct-predicate UNION is far faster than a variable predicate.
        union = " UNION ".join(
            "{ ?person wdt:%s ?value . BIND(wdt:%s AS ?prop) }" % (p, p)
            for p in CLAIM_PROPS
        )
        query = (
            "PREFIX wd: <http://www.wikidata.org/entity/>\n"
            "PREFIX wdt: <http://www.wikidata.org/prop/direct/>\n"
            "SELECT ?person ?prop ?value WHERE {\n"
            f" VALUES ?person {{ {values} }}\n"
            f" {union} }}"
        )
        rows = sparql(query, cache_path)
        for row in rows:
            person = qid_of(row["person"]["value"])
            prop = qid_of(row["prop"]["value"])
            value = row["value"]["value"]
            if "/entity/" in value:
                value = qid_of(value)
            if value not in claims[person][prop]:
                claims[person][prop].append(value)
        if (ci + 1) % 20 == 0 or ci + 1 == len(chunks):
            print(f"claims chunks {ci + 1}/{len(chunks)}")
    return claims


def fetch_labels(qids, cache_prefix):
    """Return {qid: {'en': label, 'bn': label}} via QLever."""
    labels = {}
    chunks = [qids[i:i + 1000] for i in range(0, len(qids), 1000)]
    for ci, chunk in enumerate(chunks):
        cache_path = os.path.join(CACHE, "qlever-v2", f"{cache_prefix}1k-{ci:04d}.json")
        values = " ".join(f"wd:{q}" for q in chunk)
        query = (
            "PREFIX wd: <http://www.wikidata.org/entity/>\n"
            "PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\n"
            "SELECT ?e ?label WHERE {\n"
            f" VALUES ?e {{ {values} }}\n"
            " ?e rdfs:label ?label . FILTER(LANG(?label) IN ('en','bn')) }"
        )
        for row in sparql(query, cache_path):
            e = qid_of(row["e"]["value"])
            lang = row["label"].get("xml:lang", "")
            if lang in ("en", "bn"):
                labels.setdefault(e, {})[lang] = row["label"]["value"]
    return labels


def fetch_person_text(qids):
    """Bangla/English labels + descriptions for the people themselves."""
    text = {}
    chunks = [qids[i:i + 1000] for i in range(0, len(qids), 1000)]
    for ci, chunk in enumerate(chunks):
        cache_path = os.path.join(CACHE, "qlever-v2", f"persontext1k-{ci:04d}.json")
        values = " ".join(f"wd:{q}" for q in chunk)
        query = (
            "PREFIX wd: <http://www.wikidata.org/entity/>\n"
            "PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\n"
            "PREFIX schema: <http://schema.org/>\n"
            "SELECT ?e ?kind ?text WHERE {\n"
            f" VALUES ?e {{ {values} }}\n"
            " { ?e rdfs:label ?text . BIND('label' AS ?kind) }\n"
            " UNION { ?e schema:description ?text . BIND('desc' AS ?kind) }\n"
            " FILTER(LANG(?text) IN ('en','bn')) }"
        )
        for row in sparql(query, cache_path):
            e = qid_of(row["e"]["value"])
            lang = row["text"].get("xml:lang", "")
            kind = row["kind"]["value"]
            if lang in ("en", "bn"):
                text.setdefault(e, {})[f"{kind}_{lang}"] = row["text"]["value"]
        if (ci + 1) % 20 == 0 or ci + 1 == len(chunks):
            print(f"person text chunks {ci + 1}/{len(chunks)}")
    return text


def fetch_wiki(rows):
    """Wikipedia thumbnail/description/Bangla title for given Pantheon rows."""
    wiki = {}
    batches = [rows[i:i + 50] for i in range(0, len(rows), 50)]
    for bi, batch in enumerate(batches):
        cache_path = os.path.join(CACHE, "wiki-v2", f"batch-{bi:04d}.json")
        if os.path.exists(cache_path):
            with open(cache_path, encoding="utf-8") as f:
                data = json.load(f)
        else:
            os.makedirs(os.path.dirname(cache_path), exist_ok=True)
            params = {
                "action": "query", "format": "json", "redirects": "1",
                "prop": "pageimages|description|langlinks",
                "titles": "|".join(r["slug"] for r in batch),
                "piprop": "thumbnail", "pithumbsize": "440",
                "lllang": "bn", "lllimit": "max", "maxlag": "5",
            }
            url = WIKI_API + "?" + urllib.parse.urlencode(params)
            data = None
            for attempt in range(4):
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": UA})
                    with urllib.request.urlopen(req, timeout=45) as r:
                        data = json.loads(r.read())
                    break
                except urllib.error.HTTPError as e:
                    if e.code == 429:
                        print("HTTP 429 from Wikipedia: stopping; re-run later "
                              "to resume from cache.", file=sys.stderr)
                        sys.exit(2)
                    time.sleep(5 * (attempt + 1))
                except Exception:  # noqa: BLE001
                    time.sleep(5 * (attempt + 1))
            if data is None:
                print(f"wiki batch {bi} failed, continuing without it")
                data = {"query": {"pages": {}}}
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            time.sleep(0.4)
        query = data.get("query", {})
        title_map = {}
        for item in query.get("normalized", []) + query.get("redirects", []):
            title_map[item["from"]] = item["to"]
        pages = {p.get("title", ""): p for p in query.get("pages", {}).values()}
        for row in batch:
            requested = row["slug"].replace("_", " ")
            final = title_map.get(title_map.get(requested, requested), requested)
            page = pages.get(final) or pages.get(requested)
            if page:
                wiki[row["wd_id"]] = page
        if (bi + 1) % 100 == 0 or bi + 1 == len(batches):
            print(f"wikipedia batches {bi + 1}/{len(batches)}")
    return wiki


def image_filename(value):
    """Normalise any image reference to a Commons filename (or '')."""
    if not value:
        return ""
    value = value.split("?")[0]
    if "Special:FilePath/" in value:
        return urllib.parse.unquote(value.split("Special:FilePath/")[1])
    m = re.search(r"/thumb/[^/]+/[^/]+/([^/]+)/\d+px-", value)
    if m:
        return urllib.parse.unquote(m.group(1))
    if value.startswith("http"):
        return urllib.parse.unquote(value.rsplit("/", 1)[-1])
    return value


def to_int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=60000)
    parser.add_argument("--out", default=os.path.join(ROOT, "public/data/people.json"))
    args = parser.parse_args()
    os.makedirs(CACHE, exist_ok=True)

    rows = fb.load_pantheon()[: args.limit]
    qids = [r["wd_id"] for r in rows]
    print(f"people: {len(rows)} (fame l {rows[0]['l']}..{rows[-1]['l']})")

    # Reuse v1 rows (image/description/Bangla name) when available.
    reuse = {}
    for candidate in (os.path.join(CACHE, "people-v1.json"),
                      os.path.join(ROOT, "public/data/people.json")):
        if os.path.exists(candidate):
            with open(candidate, encoding="utf-8") as f:
                old = json.load(f)
            if old.get("meta", {}).get("count", 0) <= 40000:
                reuse = {p[0]: p for p in old["people"]}
                print(f"reusing {len(reuse)} v1 rows")
                break

    claims = fetch_claims(qids)
    person_text = fetch_person_text(qids)
    new_rows = [r for r in rows if r["wd_id"] not in reuse]
    print(f"wikipedia enrichment for {len(new_rows)} new people")
    wiki = fetch_wiki(new_rows)

    # Value frequencies decide which tags are worth asking about.
    freq = collections.defaultdict(collections.Counter)
    for qid in qids:
        for prop, values in claims.get(qid, {}).items():
            for v in set(values):
                freq[prop][v] += 1

    selected = {}  # (prop, value) -> True
    for prop, _type, min_freq, _cap in TAG_PROPS:
        for value, n in freq[prop].items():
            if n >= min_freq and re.fullmatch(r"Q\d+", value):
                selected[(prop, value)] = True
    occ_values = [v for v, n in freq["P106"].items()
                  if n >= 30 and re.fullmatch(r"Q\d+", v)]
    country_values = [v for v in freq["P27"] if re.fullmatch(r"Q\d+", v)]
    label_qids = sorted({v for _p, v in selected} | set(occ_values)
                        | set(country_values))
    print(f"labels needed for {len(label_qids)} values")
    labels = fetch_labels(label_qids, "labels")

    def label_pair(qid):
        lab = labels.get(qid, {})
        en = lab.get("en", "")
        bn = lab.get("bn", "") or BN_LABELS.get(en, "")
        return en, bn

    # Dictionaries
    country_dict, country_index = [], {}

    def country_idx(name):
        name = COUNTRY_NORMALIZE.get(name, name)
        if not name:
            return -1
        if name not in country_index:
            country_index[name] = len(country_dict)
            country_dict.append([name, fb.COUNTRY_BN.get(name, ""),
                                 fb.COUNTRY_CONTINENT.get(name, -1)])
        return country_index[name]

    occupation_dict, occupation_index = [], {}

    def pantheon_occupation_idx(occ):
        key = ("pantheon", occ)
        if key not in occupation_index:
            occupation_index[key] = len(occupation_dict)
            en = occ.title()
            occupation_dict.append([en, BN_LABELS.get(en) or BN_LABELS.get(en.lower(), ""),
                                    fb.category_of(occ)])
        return occupation_index[key]

    def wikidata_occupation_idx(qid):
        key = ("wikidata", qid)
        if key not in occupation_index:
            en, bn = label_pair(qid)
            if not en:
                return -1
            occupation_index[key] = len(occupation_dict)
            occupation_dict.append([en, bn, fb.category_of(en.upper())])
        return occupation_index[key]

    tag_dict, tag_index = [], {}

    def tag_idx(type_idx, qid):
        key = (type_idx, qid)
        if key not in tag_index:
            en, bn = label_pair(qid)
            if not en or len(en) > 80:
                return -1
            tag_index[key] = len(tag_dict)
            tag_dict.append([type_idx, en, bn])
        return tag_index[key]

    people = []
    for row in rows:
        qid = row["wd_id"]
        old = reuse.get(qid)
        page = wiki.get(qid, {})
        text = person_text.get(qid, {})
        person_claims = claims.get(qid, {})

        name_bn = (old[2] if old else "") or text.get("label_bn", "")
        if not name_bn:
            for link in page.get("langlinks", []):
                if link.get("lang") == "bn":
                    name_bn = link.get("*", "")
        desc_en = (old[3] if old else "") or page.get("description") \
            or text.get("desc_en") \
            or f"{row['bplace_country']} {(row['occupation'] or '').title()}".strip()
        desc_bn = text.get("desc_bn", "")

        image = image_filename(old[9]) if old else ""
        if not image and person_claims.get("P18"):
            image = image_filename(person_claims["P18"][0])
        if not image:
            thumb = (page.get("thumbnail") or {}).get("source", "")
            image = image_filename(thumb)

        birth = to_int(row["birthyear"])
        death = to_int(row["deathyear"])
        if row["alive"] == "TRUE":
            death = None
        elif death is None:
            death = (birth + 75) if birth else 1900

        countries = []
        birth_country = country_idx(row["bplace_country"]) \
            if row["bplace_country"] else -1
        if birth_country >= 0:
            countries.append(birth_country)
        for cq in person_claims.get("P27", []):
            en, _bn = label_pair(cq)
            ci = country_idx(en) if en else -1
            if ci >= 0 and ci not in countries and len(countries) < 4:
                countries.append(ci)

        pantheon_occ = pantheon_occupation_idx(row["occupation"] or "OTHER")
        occupations = [pantheon_occ]
        specific = [v for v in person_claims.get("P106", [])
                    if freq["P106"][v] >= 30]
        specific.sort(key=lambda v: freq["P106"][v])
        for v in specific[:4]:
            oi = wikidata_occupation_idx(v)
            if oi >= 0 and oi not in occupations:
                occupations.append(oi)

        tags = []
        for prop, type_idx, min_freq, cap in TAG_PROPS:
            values = [v for v in person_claims.get(prop, [])
                      if (prop, v) in selected]
            # Awards: keep the most widely held (major) ones; other
            # kinds: keep the rarest (most discriminating) ones.
            values.sort(key=lambda v: freq[prop][v],
                        reverse=(prop == "P166"))
            for v in values[:cap]:
                if len(tags) >= MAX_TAGS_PER_PERSON:
                    break
                ti = tag_idx(type_idx, v)
                if ti >= 0 and ti not in tags:
                    tags.append(ti)

        people.append([
            qid, row["name"], name_bn,
            desc_en[:120], desc_bn[:120],
            1 if row["gender"] == "M" else 2 if row["gender"] == "F" else 0,
            birth, death, to_int(row["l"]) or 0, image,
            countries,
            [birth_country] if birth_country >= 0 else [],
            occupations, [occupation_dict[pantheon_occ][2]], tags,
        ])

    def pct(n):
        return round(n / len(people) * 1000) / 10 if people else 0

    coverage = {
        "total": len(people),
        "withImage": pct(sum(1 for p in people if p[9])),
        "withBanglaName": pct(sum(1 for p in people if p[2])),
        "withBanglaDesc": pct(sum(1 for p in people if p[4])),
        "withGender": pct(sum(1 for p in people if p[5] > 0)),
        "withBirthYear": pct(sum(1 for p in people if p[6] is not None)),
        "withCountry": pct(sum(1 for p in people if p[10])),
        "withOccupation": pct(sum(1 for p in people if p[12])),
        "withTags": pct(sum(1 for p in people if p[14])),
        "avgTags": round(sum(len(p[14]) for p in people) / len(people), 2),
        "alive": pct(sum(1 for p in people if p[7] is None)),
    }
    data = {
        "meta": {
            "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "version": 2,
            "source": (
                "Pantheon 2.0 (2025) fame ranking by Wikipedia language editions; "
                "attributes/labels/descriptions from Wikidata (CC0) via WDQS; "
                "thumbnails/descriptions/Bangla titles via English Wikipedia API; "
                "images hosted on Wikimedia Commons (each image keeps its own license)"
            ),
            "count": len(people),
            "coverage": coverage,
            "schema": (
                "[qid, nameEn, nameBn, descEn, descBn, gender(0=?,1=male,2=female,3=other), "
                "birthYear, deathYear, fame(language editions), imageFilename, countryIdx[], "
                "birthCountryIdx[], occupationIdx[], categoryIdx[], tagIdx[]]"
            ),
        },
        "categories": fb.CATEGORIES,
        "continents": fb.CONTINENTS,
        "countries": country_dict,
        "occupations": occupation_dict,
        "tagTypes": TAG_TYPES,
        "tags": tag_dict,
        "people": people,
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Wrote {args.out} ({os.path.getsize(args.out) / 1e6:.1f} MB)")
    print(json.dumps(coverage, indent=2))
    print(f"dictionaries: countries={len(country_dict)} "
          f"occupations={len(occupation_dict)} tags={len(tag_dict)}")
    tag_by_type = collections.Counter(TAG_TYPES[t[0]] for t in tag_dict)
    print("tags by type:", dict(tag_by_type))


if __name__ == "__main__":
    main()
