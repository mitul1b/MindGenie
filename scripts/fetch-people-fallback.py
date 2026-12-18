#!/usr/bin/env python3
"""
MindGenie dataset builder (fallback source).

Used when the Wikidata query service is unavailable. Builds
public/data/people.json from:
  - Pantheon 2.0 (2025) person dataset: fame ranking by number of
    Wikipedia language editions ("l"), occupation, gender, birth/death
    year, birth country. https://pantheon.world/data/datasets
    Please cite: Yu, A. Z., et al. (2016). Pantheon 1.0, a manually
    verified dataset of globally famous biographies. Scientific Data.
  - English Wikipedia API: thumbnail image, short description,
    Bangla article title, and categories (teams, awards, schools...)
    turned into game attributes.

Images are not downloaded; only the Wikimedia thumbnail URL is stored.
Each image keeps its own license on Wikimedia Commons.

Usage: python3 scripts/fetch-people-fallback.py [--limit 40000]
Responses are cached in scripts/.cache (delete to refetch).
"""
import argparse
import glob
import bz2
import csv
import io
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "scripts", ".cache")
UA = {"User-Agent": "MindGenieDataset/1.0 (educational guessing-game project)"}
PANTHEON_URL = "https://storage.googleapis.com/pantheon-public-data/person_2025_update.csv.bz2"
WIKI_API = "https://en.wikipedia.org/w/api.php"

CATEGORIES = [
    ("footballer", "ফুটবলার"), ("cricketer", "ক্রিকেটার"),
    ("athlete / sportsperson", "খেলোয়াড়"), ("actor / actress", "অভিনেতা / অভিনেত্রী"),
    ("singer", "গায়ক / গায়িকা"), ("musician", "সংগীতশিল্পী"),
    ("composer", "সুরকার"), ("film director", "চলচ্চিত্র পরিচালক"),
    ("writer / poet", "লেখক / কবি"), ("politician / leader", "রাজনীতিবিদ / নেতা"),
    ("religious figure", "ধর্মীয় ব্যক্তিত্ব"), ("scientist", "বিজ্ঞানী"),
    ("mathematician", "গণিতবিদ"), ("philosopher", "দার্শনিক"),
    ("painter / artist", "চিত্রশিল্পী / শিল্পী"), ("businessperson", "ব্যবসায়ী"),
    ("military person", "সামরিক ব্যক্তি"), ("explorer", "অভিযাত্রী"),
    ("inventor / engineer", "উদ্ভাবক / প্রকৌশলী"), ("physician / doctor", "চিকিৎসক"),
    ("architect", "স্থপতি"), ("journalist", "সাংবাদিক"),
    ("comedian", "কৌতুকশিল্পী"), ("model", "মডেল"),
    ("dancer", "নৃত্যশিল্পী"), ("astronaut", "নভোচারী"),
    ("royalty / noble", "রাজপরিবার / অভিজাত"), ("activist", "সমাজকর্মী / আন্দোলনকারী"),
    ("lawyer / judge", "আইনজীবী / বিচারক"), ("teacher / professor", "শিক্ষক / অধ্যাপক"),
    ("historian", "ইতিহাসবিদ"), ("economist", "অর্থনীতিবিদ"),
    ("photographer", "আলোকচিত্রী"), ("sculptor", "ভাস্কর"),
    ("producer / presenter", "প্রযোজক / উপস্থাপক"), ("internet personality", "ইন্টারনেট ব্যক্তিত্ব"),
    ("chef", "রাঁধুনি"), ("other notable person", "অন্যান্য বিখ্যাত ব্যক্তি"),
]

OCC_CATEGORY_RULES = [
    (0, r"SOCCER|FOOTBALL"), (1, r"CRICKET"),
    (2, r"PLAYER|ATHLETE|BOXER|WRESTLER|SWIMMER|RUNNER|GYMNAST|SKIER|SKATER|CYCLIST|GOLFER|DRIVER|CHESS|COACH|REFEREE|MARTIAL|JUDOKA|FENCER|ROWER|WEIGHTLIFTER"),
    (3, r"ACTOR|ACTRESS"), (4, r"SINGER|RAPPER"), (6, r"COMPOSER"),
    (5, r"MUSICIAN|GUITARIST|PIANIST|VIOLINIST|DRUMMER|CONDUCTOR|DJ"),
    (7, r"DIRECTOR|FILMMAKER"), (8, r"WRITER|POET|NOVELIST|AUTHOR|PLAYWRIGHT|COMIC|MANGAKA"),
    (9, r"POLITICIAN|DIPLOMAT|REVOLUTIONARY"), (10, r"RELIGIOUS|PRIEST|BISHOP|POPE|IMAM|RABBI|MONK|SAINT|THEOLOGIAN"),
    (12, r"MATHEMATICIAN|STATISTICIAN"),
    (11, r"PHYSICIST|CHEMIST|BIOLOGIST|ASTRONOMER|SCIENTIST|GEOLOGIST|BOTANIST|ZOOLOGIST|GENETICIST|ANTHROPOLOGIST|ARCHAEOLOGIST|LINGUIST|SOCIOLOGIST|PSYCHOLOGIST|COMPUTER"),
    (13, r"PHILOSOPHER"), (14, r"PAINTER|ARTIST|ILLUSTRATOR|DESIGNER|ANIMATOR|CARTOONIST"),
    (15, r"BUSINESS|ENTREPRENEUR|BANKER|MERCHANT|INDUSTRIALIST"),
    (16, r"MILITARY|SOLDIER|OFFICER|GENERAL|ADMIRAL|WARRIOR|KNIGHT"),
    (17, r"EXPLORER|TRAVELER|NAVIGATOR|MOUNTAINEER"),
    (18, r"INVENTOR|ENGINEER|PROGRAMMER|AVIATOR|PILOT"),
    (19, r"PHYSICIAN|DOCTOR|SURGEON|NURSE|PSYCHIATRIST|DENTIST"),
    (20, r"ARCHITECT"), (21, r"JOURNALIST|REPORTER|EDITOR|BROADCASTER"),
    (22, r"COMEDIAN"), (23, r"MODEL"), (24, r"DANCER|CHOREOGRAPHER"),
    (25, r"ASTRONAUT|COSMONAUT"), (26, r"NOBLE|KING|QUEEN|PRINCE|PRINCESS|EMPEROR|MONARCH|COMPANION"),
    (27, r"ACTIVIST|HUMANITARIAN|PHILANTHROPIST"), (28, r"LAWYER|JUDGE|JURIST"),
    (29, r"TEACHER|PROFESSOR|EDUCATOR|ACADEMIC|SCHOLAR"), (30, r"HISTORIAN"),
    (31, r"ECONOMIST"), (32, r"PHOTOGRAPHER"), (33, r"SCULPTOR"),
    (34, r"PRODUCER|PRESENTER|HOST"), (35, r"YOUTUBER|STREAMER|INTERNET|BLOGGER"),
    (36, r"CHEF|COOK"),
]

CONTINENTS = [
    ("Asia", "এশিয়া"), ("Europe", "ইউরোপ"), ("Africa", "আফ্রিকা"),
    ("North America", "উত্তর আমেরিকা"), ("South America", "দক্ষিণ আমেরিকা"),
    ("Oceania", "ওশেনিয়া"),
]
CONTINENT_COUNTRIES = {
    0: "Afghanistan Armenia Azerbaijan Bahrain Bangladesh Bhutan Brunei Cambodia China Cyprus Georgia India Indonesia Iran Iraq Israel Japan Jordan Kazakhstan Kuwait Kyrgyzstan Laos Lebanon Malaysia Maldives Mongolia Myanmar Nepal North Korea Oman Pakistan Palestine Philippines Qatar Saudi Arabia Singapore South Korea Sri Lanka Syria Taiwan Tajikistan Thailand Timor-Leste Türkiye Turkey Turkmenistan United Arab Emirates Uzbekistan Vietnam Yemen Hong Kong Macau British Raj Ottoman Empire Safavid Empire Mughal Empire",
    1: "Albania Andorra Austria Belarus Belgium Bosnia and Herzegovina Bulgaria Croatia Czechia Czechoslovakia Denmark Estonia Finland France Germany Greece Hungary Iceland Ireland Italy Kosovo Latvia Liechtenstein Lithuania Luxembourg Malta Moldova Monaco Montenegro Netherlands North Macedonia Norway Poland Portugal Romania Russia San Marino Serbia Slovakia Slovenia Spain Sweden Switzerland Ukraine United Kingdom Vatican City Yugoslavia Soviet Union Byzantine Empire Roman Empire Holy Roman Empire Kingdom of England Scotland Wales England",
    2: "Algeria Angola Benin Botswana Burkina Faso Burundi Cameroon Cape Verde Central African Republic Chad Comoros Congo DR Congo Djibouti Egypt Equatorial Guinea Eritrea Eswatini Ethiopia Gabon Gambia Ghana Guinea Guinea-Bissau Ivory Coast Kenya Lesotho Liberia Libya Madagascar Malawi Mali Mauritania Mauritius Morocco Mozambique Namibia Niger Nigeria Rwanda Sao Tome and Principe Senegal Seychelles Sierra Leone Somalia South Africa South Sudan Sudan Tanzania Togo Tunisia Uganda Zambia Zimbabwe",
    3: "Antigua and Barbuda Bahamas Barbados Belize Canada Costa Rica Cuba Dominica Dominican Republic El Salvador Grenada Guatemala Haiti Honduras Jamaica Mexico Nicaragua Panama Saint Kitts and Nevis Saint Lucia Saint Vincent and the Grenadines Trinidad and Tobago United States Puerto Rico Greenland",
    4: "Argentina Bolivia Brazil Chile Colombia Ecuador Guyana Paraguay Peru Suriname Uruguay Venezuela",
    5: "Australia Fiji Kiribati Marshall Islands Micronesia Nauru New Zealand Palau Papua New Guinea Samoa Solomon Islands Tonga Tuvalu Vanuatu",
}
COUNTRY_CONTINENT = {}
for idx, names in CONTINENT_COUNTRIES.items():
    # multi-word country names are handled by explicit list below
    pass
_EXPLICIT = {
    "United States": 3, "United Kingdom": 1, "South Korea": 0, "North Korea": 0,
    "Saudi Arabia": 0, "Czechia": 1, "Bosnia and Herzegovina": 1, "New Zealand": 5,
    "South Africa": 2, "Sri Lanka": 0, "United Arab Emirates": 0, "Costa Rica": 3,
    "Dominican Republic": 3, "Trinidad and Tobago": 3, "Papua New Guinea": 5,
    "Burkina Faso": 2, "Ivory Coast": 2, "DR Congo": 2, "Sierra Leone": 2,
    "North Macedonia": 1, "Soviet Union": 1, "British Raj": 0, "Ottoman Empire": 0,
    "Byzantine Empire": 1, "Roman Empire": 1, "Holy Roman Empire": 1,
    "Kingdom of England": 1, "Czechoslovakia": 1, "Yugoslavia": 1,
    "Central African Republic": 2, "Equatorial Guinea": 2, "South Sudan": 2,
    "Cape Verde": 2, "Sao Tome and Principe": 2, "Guinea-Bissau": 2,
    "Antigua and Barbuda": 3, "Saint Kitts and Nevis": 3, "Saint Lucia": 3,
    "Saint Vincent and the Grenadines": 3, "El Salvador": 3, "Puerto Rico": 3,
    "Marshall Islands": 5, "Solomon Islands": 5, "Timor-Leste": 0, "Hong Kong": 0,
    "Safavid Empire": 0, "Mughal Empire": 0,
}
for idx, blob in CONTINENT_COUNTRIES.items():
    for name in blob.split():
        COUNTRY_CONTINENT.setdefault(name, idx)
COUNTRY_CONTINENT.update(_EXPLICIT)

COUNTRY_BN = {
    "Bangladesh": "বাংলাদেশ", "India": "ভারত", "Pakistan": "পাকিস্তান",
    "United States": "যুক্তরাষ্ট্র", "United Kingdom": "যুক্তরাজ্য", "France": "ফ্রান্স",
    "Germany": "জার্মানি", "Italy": "ইতালি", "Japan": "জাপান", "Russia": "রাশিয়া",
    "Spain": "স্পেন", "Brazil": "ব্রাজিল", "Türkiye": "তুরস্ক", "Poland": "পোল্যান্ড",
    "Sweden": "সুইডেন", "Netherlands": "নেদারল্যান্ডস", "China": "চীন", "Austria": "অস্ট্রিয়া",
    "Ukraine": "ইউক্রেন", "Canada": "কানাডা", "Greece": "গ্রিস", "Argentina": "আর্জেন্টিনা",
    "Belgium": "বেলজিয়াম", "Australia": "অস্ট্রেলিয়া", "Denmark": "ডেনমার্ক",
    "Switzerland": "সুইজারল্যান্ড", "Hungary": "হাঙ্গেরি", "South Korea": "দক্ষিণ কোরিয়া",
    "Egypt": "মিসর", "Iran": "ইরান", "Norway": "নরওয়ে", "Portugal": "পর্তুগাল",
    "Ireland": "আয়ারল্যান্ড", "Romania": "রোমানিয়া", "Croatia": "ক্রোয়েশিয়া",
    "Serbia": "সার্বিয়া", "Mexico": "মেক্সিকো", "Israel": "ইসরায়েল", "Iraq": "ইরাক",
    "Finland": "ফিনল্যান্ড", "Saudi Arabia": "সৌদি আরব", "South Africa": "দক্ষিণ আফ্রিকা",
    "Nigeria": "নাইজেরিয়া", "Colombia": "কলম্বিয়া", "Belarus": "বেলারুশ",
    "Lithuania": "লিথুয়ানিয়া", "Syria": "সিরিয়া", "Algeria": "আলজেরিয়া",
    "Morocco": "মরক্কো", "Afghanistan": "আফগানিস্তান", "New Zealand": "নিউজিল্যান্ড",
    "Nepal": "নেপাল", "Sri Lanka": "শ্রীলঙ্কা", "Indonesia": "ইন্দোনেশিয়া",
    "Malaysia": "মালয়েশিয়া", "Thailand": "থাইল্যান্ড", "Vietnam": "ভিয়েতনাম",
    "Philippines": "ফিলিপাইন", "Myanmar": "মিয়ানমার", "Bhutan": "ভুটান",
}

TAG_TYPES = [
    "team", "sport", "playingPosition", "office", "field", "genre",
    "instrument", "award", "party", "education", "employer", "memberOf",
]
TAG_PATTERNS = [
    (0, re.compile(r"^(.+) players$")),
    (7, re.compile(r"^(.+ (?:laureates|winners|recipients|medalists|medallists))$")),
    (7, re.compile(r"^(.+ Hall of Fame inductees)$")),
    (9, re.compile(r"^(.+) alumni$")),
    (11, re.compile(r"^Members of (?:the )?(.+)$")),
    (3, re.compile(r"^(.+ (?:presidents|prime ministers|monarchs))$")),
]
TAG_EXCLUDE = re.compile(
    r"births|deaths|living people|wikipedia|articles|century|male|female|men|women|"
    r"footballers$|cricketers$|actors$|singers$|politicians$|writers$|people|"
    r"national football team|olympic (?:gold|silver|bronze) medalists for",
    re.I,
)


def http_get(url, timeout=40):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def cached_json(name, producer):
    path = os.path.join(CACHE, name)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    data = producer()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return data


def load_pantheon():
    path = os.path.join(CACHE, "pantheon-person-2025.csv.bz2")
    if not os.path.exists(path):
        print("downloading Pantheon dataset...")
        data = http_get(PANTHEON_URL, timeout=180)
        with open(path, "wb") as f:
            f.write(data)
    with bz2.open(path, "rt", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    rows = [r for r in rows if r["is_group"] != "TRUE" and r["wd_id"].startswith("Q")]
    rows.sort(key=lambda r: (-(float(r["l"] or 0)), -(float(r["hpi"] or 0))))
    return rows


def wiki_batch(titles):
    def produce():
        params = {
            "action": "query", "format": "json", "redirects": "1",
            "prop": "pageimages|description|langlinks|categories",
            "titles": "|".join(titles),
            "piprop": "thumbnail", "pithumbsize": "440",
            "lllang": "bn", "lllimit": "max",
            "cllimit": "max", "clshow": "!hidden",
        }
        url = WIKI_API + "?" + urllib.parse.urlencode(params)
        last = None
        for attempt in range(5):
            try:
                data = json.loads(http_get(url, timeout=45))
                time.sleep(2.5)
                return data
            except Exception as e:  # noqa: BLE001
                last = e
                time.sleep(5 * (attempt + 1))
        raise last

    key = re.sub(r"[^A-Za-z0-9]+", "_", titles[0])[:60]
    cache_name = f"wiki-{key}-{len(titles)}.json"
    if CACHE_ONLY and not os.path.exists(os.path.join(CACHE, cache_name)):
        return {"query": {"pages": {}}}
    return cached_json(cache_name, produce)


def category_of(occupation):
    for cat, pattern in OCC_CATEGORY_RULES:
        if re.search(pattern, occupation):
            return cat
    return len(CATEGORIES) - 1


CACHE_ONLY = False


def main():
    global CACHE_ONLY
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=40000)
    parser.add_argument("--out", default=os.path.join(ROOT, "public/data/people.json"))
    parser.add_argument("--cache-only", action="store_true",
                        help="only use cached Wikipedia batches, no network")
    args = parser.parse_args()
    CACHE_ONLY = args.cache_only
    os.makedirs(CACHE, exist_ok=True)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)

    rows = load_pantheon()
    candidates = rows[: args.limit + 3000]
    print(f"candidates: {len(candidates)} (fame l {candidates[0]['l']}..{candidates[-1]['l']})")

    # Wikipedia enrichment in batches of 50 titles.
    batches = [candidates[i:i + 50] for i in range(0, len(candidates), 50)]
    wiki = {}

    def fetch_batch(batch):
        titles = [r["slug"] for r in batch]
        data = wiki_batch(titles)
        query = data.get("query", {})
        # Map requested title -> final title through normalization/redirects.
        title_map = {}
        for item in query.get("normalized", []):
            title_map[item["from"]] = item["to"]
        for item in query.get("redirects", []):
            title_map[item["from"]] = item["to"]
        pages = {}
        for page in query.get("pages", {}).values():
            pages[page.get("title", "")] = page
        out = {}
        for row in batch:
            requested = row["slug"].replace("_", " ")
            final = title_map.get(requested, requested)
            final = title_map.get(final, final)
            page = pages.get(final) or pages.get(requested)
            if page:
                out[row["wd_id"]] = page
        return out

    done = 0
    with ThreadPoolExecutor(max_workers=1) as pool:
        for result in pool.map(fetch_batch, batches):
            wiki.update(result)
            done += 1
            if done % 100 == 0:
                print(f"wikipedia batches {done}/{len(batches)}")
    print(f"wikipedia pages matched: {len(wiki)}")

    # First pass: collect candidate tags and count frequency.
    person_tags = {}
    tag_counter = Counter()
    for row in candidates:
        page = wiki.get(row["wd_id"], {})
        tags = []
        for cat in page.get("categories", []):
            title = cat.get("title", "").removeprefix("Category:")
            if TAG_EXCLUDE.search(title):
                continue
            for type_idx, pattern in TAG_PATTERNS:
                m = pattern.match(title)
                if m:
                    label = m.group(1).strip()
                    if 2 < len(label) < 70:
                        tags.append((type_idx, label))
                    break
        person_tags[row["wd_id"]] = tags
        for tag in set(tags):
            tag_counter[tag] += 1

    # Dictionaries
    country_dict, country_index = [], {}

    def country_idx(name):
        if name not in country_index:
            country_index[name] = len(country_dict)
            country_dict.append([
                name, COUNTRY_BN.get(name, ""),
                COUNTRY_CONTINENT.get(name, -1),
            ])
        return country_index[name]

    occupation_dict, occupation_index = [], {}

    def occupation_idx(occ):
        if occ not in occupation_index:
            occupation_index[occ] = len(occupation_dict)
            occupation_dict.append([occ.title(), "", category_of(occ)])
        return occupation_index[occ]

    tag_dict, tag_index = [], {}

    def tag_idx(tag):
        if tag_counter[tag] < 10:
            return -1
        if tag not in tag_index:
            tag_index[tag] = len(tag_dict)
            tag_dict.append([tag[0], tag[1], ""])
        return tag_index[tag]

    def to_int(value):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return None

    people = []
    seen = set()
    for row in candidates:
        if len(people) >= args.limit:
            break
        qid = row["wd_id"]
        if qid in seen or not row["name"]:
            continue
        seen.add(qid)
        page = wiki.get(qid, {})
        thumb = (page.get("thumbnail") or {}).get("source", "")
        image = thumb.split("?")[0] if thumb else ""
        name_bn = ""
        for link in page.get("langlinks", []):
            if link.get("lang") == "bn":
                name_bn = link.get("*", "")
        birth = to_int(row["birthyear"])
        death = to_int(row["deathyear"])
        if row["alive"] == "TRUE":
            death = None
        elif death is None:
            death = (birth + 75) if birth else 1900
        occ = occupation_idx(row["occupation"] or "OTHER")
        tags = []
        for tag in person_tags.get(qid, []):
            i = tag_idx(tag)
            if i >= 0 and i not in tags:
                tags.append(i)
        people.append([
            qid, row["name"], name_bn,
            ((page.get("description") or
              f"{row['bplace_country']} {(row['occupation'] or '').title()}".strip())[:140]), "",
            1 if row["gender"] == "M" else 2 if row["gender"] == "F" else 0,
            birth, death, to_int(row["l"]) or 0, image,
            [country_idx(row["bplace_country"])] if row["bplace_country"] else [],
            [country_idx(row["bplace_country"])] if row["bplace_country"] else [],
            [occ], [occupation_dict[occ][2]], tags[:14],
        ])

    # Fill missing images from any cached Wikidata claim chunks
    # (scripts/fetch-people.mjs cache): P18 image filename per QID.
    claim_images = {}
    for cache_file in glob.glob(os.path.join(CACHE, "claims-*.json")):
        try:
            with open(cache_file, encoding="utf-8") as f:
                rows = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        for row in rows:
            if len(row) >= 3 and row[1] == "18":
                m = re.search(r"Q\d+", row[0])
                url = row[2].strip('"')
                if m and "/Special:FilePath/" in url:
                    claim_images[m.group(0)] = urllib.parse.unquote(
                        url.split("/Special:FilePath/")[1]
                    )
    filled = 0
    for person in people:
        if not person[9] and person[0] in claim_images:
            person[9] = claim_images[person[0]]
            filled += 1
    if filled:
        print(f"filled {filled} images from cached Wikidata claims")

    def pct(n):
        return round(n / len(people) * 1000) / 10 if people else 0

    coverage = {
        "total": len(people),
        "withImage": pct(sum(1 for p in people if p[9])),
        "withBanglaName": pct(sum(1 for p in people if p[2])),
        "withGender": pct(sum(1 for p in people if p[5] > 0)),
        "withBirthYear": pct(sum(1 for p in people if p[6] is not None)),
        "withCountry": pct(sum(1 for p in people if p[10])),
        "withOccupation": pct(sum(1 for p in people if p[12])),
        "alive": pct(sum(1 for p in people if p[7] is None)),
    }
    data = {
        "meta": {
            "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "source": (
                "Pantheon 2.0 (2025) fame ranking by Wikipedia language editions; "
                "images/descriptions/Bangla names via English Wikipedia API; "
                "images hosted on Wikimedia Commons (each image keeps its own license)"
            ),
            "count": len(people),
            "coverage": coverage,
            "schema": (
                "[qid, nameEn, nameBn, descEn, descBn, gender(0=?,1=male,2=female,3=other), "
                "birthYear, deathYear, fame(language editions), imageUrl, countryIdx[], "
                "birthCountryIdx[], occupationIdx[], categoryIdx[], tagIdx[]]"
            ),
        },
        "categories": CATEGORIES,
        "continents": CONTINENTS,
        "countries": country_dict,
        "occupations": occupation_dict,
        "tagTypes": TAG_TYPES,
        "tags": tag_dict,
        "people": people,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Wrote {args.out}")
    print(json.dumps(coverage, indent=2))
    print(f"dictionaries: countries={len(country_dict)} occupations={len(occupation_dict)} tags={len(tag_dict)}")


if __name__ == "__main__":
    main()
