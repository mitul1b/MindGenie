#!/usr/bin/env python3
"""
MindGenie v3 real-people dataset builder.

Builds public/data/real.json with exactly 100,000 real people:
  - the existing v2 60,000 rows from public/data/people.json, kept
    byte-for-byte identical as rows (dictionaries only grow by
    appending, so every old dictionary index stays valid);
  - 10,000 new Bangladeshis from Wikidata: P31=Q5 (human) and
    (P27 citizenship = Q902 Bangladesh OR P19 birthplace whose
    P17 country = Q902), ordered by sitelinks descending, excluding
    anyone already in the v2 60,000.  No Bengali-ethnicity shortcut:
    West-Bengal-born Indian citizens are not included by ethnicity.
  - 30,000 new people from the Pantheon 2.0 (2025) fame ranking
    after the first 60,000, excluding duplicates with the two sets
    above.

Enrichment for the new 40,000 follows the v2 pipeline: WDQS v2
(query-next.wikidata.org, QLever backend) claims P106, P101, P136,
P1303, P54, P413, P641, P166, P39, P102, P463, P135, P140, P69,
P108, P27, P18 plus English/Bangla labels and descriptions.
Bangladeshis additionally get P21 gender, P569 birth, P570 death
(no Pantheon row) and P19 birthplace (resolved to a birth country
via P17).  Wikidata content is CC0; Pantheon please cite Yu et al.
(2016), Scientific Data.  Images are not downloaded; only the
Wikimedia Commons filename is stored, each image keeping its own
license on Commons.

Fame: world newcomers keep the Pantheon language-edition count
("l"); Bangladeshis get min(190, 25 + sitelinks * 4) so locally
famous people are guessable without the obscure tail swamping
the pool.

All network responses are cached under scripts/.cache/v3-real/ so
the script can be re-run and resumes where it stopped.  Requests
are sequential with a proper User-Agent and a delay between
chunks.  On HTTP 429 the script stops querying that provider (no
forced retries), builds the dataset from whatever is already
cached, and flags the partial enrichment in meta and on stdout;
re-running later resumes from cache.

Usage: python3 scripts/fetch-v3-real.py
"""
import collections
import hashlib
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
CACHE = os.path.join(ROOT, "scripts", ".cache", "v3-real")
UA = "MindGenieDataset/3.0 (educational guessing-game project)"
QLEVER = "https://query-next.wikidata.org/sparql"  # WDQS v2 (QLever)
BANGLADESH_QID = "Q902"
OTHER_CATEGORY = 37  # "other notable person" in fb.CATEGORIES

# People who must be present; QIDs verified against the v2 dataset,
# the Pantheon file, and Wikidata entity search (2026-12-18).
# Mashrafe's Wikidata English label is "Mashrafe Bin Mortaza".
FORCE_INCLUDE = {
    "Tamim Iqbal": "Q3345580",
    "Mashrafe Mortaza": "Q3350076",
    "Mushfiqur Rahim": "Q3348174",
    "Shakib Al Hasan": "Q266104",
    "Shakib Khan": "Q7462919",
    "Jaya Ahsan": "Q6297352",
    "Sheikh Mujibur Rahman": "Q191375",
    "Lionel Messi": "Q615",
}


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(ROOT, "scripts", filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


fb = _load("fallback", "fetch-people-fallback.py")   # v1 constants/helpers
v2 = _load("v2", "fetch-people-v2.py")               # v2 constants/helpers
TAG_PROPS = v2.TAG_PROPS
MAX_TAGS_PER_PERSON = v2.MAX_TAGS_PER_PERSON

STATE = {"rate_limited": False, "queries": 0, "cache_hits": 0}


def sparql(query, cache_name):
    """Run one SPARQL query with caching.

    Returns the bindings list, or None when the provider is
    unavailable (HTTP 429 -> stop querying it entirely, per spec;
    other failures after a few polite retries -> partial data).
    """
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
            req = urllib.request.Request(
                QLEVER,
                data=urllib.parse.urlencode(
                    {"query": query, "format": "json"}).encode(),
                headers={"User-Agent": UA,
                         "Accept": "application/sparql-results+json"},
            )
            with urllib.request.urlopen(req, timeout=120) as r:
                raw = r.read()
            rows = json.loads(raw)["results"]["bindings"]
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(rows, f, ensure_ascii=False)
            STATE["queries"] += 1
            time.sleep(2)  # polite delay between chunks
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


def chunk_key(qids):
    return hashlib.sha1(" ".join(qids).encode()).hexdigest()[:12]


def chunks_of(items, size=1000):
    return [items[i:i + size] for i in range(0, len(items), size)]


PREFIXES = (
    "PREFIX wd: <http://www.wikidata.org/entity/>\n"
    "PREFIX wdt: <http://www.wikidata.org/prop/direct/>\n"
    "PREFIX wikibase: <http://wikiba.se/ontology#>\n"
    "PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\n"
    "PREFIX schema: <http://schema.org/>\n"
)


def fetch_bd_candidates():
    """{qid: sitelinks} for every Bangladeshi by the stated criteria."""
    queries = {
        "bd-citizenship.json": (
            PREFIXES +
            "SELECT DISTINCT ?person ?sitelinks WHERE {\n"
            f" ?person wdt:P27 wd:{BANGLADESH_QID} .\n"
            " ?person wdt:P31 wd:Q5 .\n"
            " OPTIONAL { ?person wikibase:sitelinks ?sitelinks } }"
        ),
        "bd-birthplace.json": (
            PREFIXES +
            "SELECT DISTINCT ?person ?sitelinks WHERE {\n"
            " ?person wdt:P19 ?place .\n"
            f" ?place wdt:P17 wd:{BANGLADESH_QID} .\n"
            " ?person wdt:P31 wd:Q5 .\n"
            " OPTIONAL { ?person wikibase:sitelinks ?sitelinks } }"
        ),
    }
    candidates = {}
    counts = {}
    for cache_name, query in queries.items():
        rows = sparql(query, cache_name)
        if rows is None:
            print(f"Bangladeshi selection query {cache_name} unavailable "
                  "and not cached; cannot build the BD set. Re-run later.",
                  file=sys.stderr)
            sys.exit(2)
        seen = set()
        for row in rows:
            qid = qid_of(row["person"]["value"])
            sitelinks = int(float(row["sitelinks"]["value"])) \
                if "sitelinks" in row else 0
            seen.add(qid)
            candidates[qid] = max(candidates.get(qid, 0), sitelinks)
        counts[cache_name] = len(seen)
    print(f"BD candidates: citizenship={counts['bd-citizenship.json']} "
          f"birthplace={counts['bd-birthplace.json']} "
          f"union={len(candidates)} "
          f"union_sitelinks>=1={sum(1 for s in candidates.values() if s >= 1)}")
    return candidates


def fetch_sitelinks(qids):
    values = " ".join(f"wd:{q}" for q in qids)
    query = (PREFIXES +
             "SELECT ?person ?sitelinks WHERE {\n"
             f" VALUES ?person {{ {values} }}\n"
             " OPTIONAL { ?person wikibase:sitelinks ?sitelinks } }")
    rows = sparql(query, f"sitelinks-{chunk_key(qids)}.json") or []
    out = {}
    for row in rows:
        out[qid_of(row["person"]["value"])] = \
            int(float(row["sitelinks"]["value"])) if "sitelinks" in row else 0
    return out


def fetch_claims(qids, props, prefix):
    """{qid: {prop: [value, ...]}} via WDQS in chunks of 1000."""
    claims = collections.defaultdict(lambda: collections.defaultdict(list))
    fetched = set()
    chunk_list = chunks_of(qids)
    for ci, chunk in enumerate(chunk_list):
        values = " ".join(f"wd:{q}" for q in chunk)
        union = " UNION ".join(
            "{ ?person wdt:%s ?value . BIND(wdt:%s AS ?prop) }" % (p, p)
            for p in props)
        query = (PREFIXES +
                 "SELECT ?person ?prop ?value WHERE {\n"
                 f" VALUES ?person {{ {values} }}\n"
                 f" {union} }}")
        rows = sparql(query, f"{prefix}-{chunk_key(chunk)}.json")
        if rows is None:
            print(f"{prefix}: stopping at chunk {ci}/{len(chunk_list)} "
                  "(provider unavailable); using partial claims")
            break
        fetched.update(chunk)
        for row in rows:
            person = qid_of(row["person"]["value"])
            prop = qid_of(row["prop"]["value"])
            value = row["value"]["value"]
            if "/entity/" in value:
                value = qid_of(value)
            if value not in claims[person][prop]:
                claims[person][prop].append(value)
        if (ci + 1) % 10 == 0 or ci + 1 == len(chunk_list):
            print(f"{prefix} chunks {ci + 1}/{len(chunk_list)}")
    return claims, fetched


def fetch_person_text(qids):
    """({qid: {label_en, label_bn, desc_en, desc_bn}}, fetched_qids)."""
    text = {}
    fetched = set()
    chunk_list = chunks_of(qids)
    for ci, chunk in enumerate(chunk_list):
        values = " ".join(f"wd:{q}" for q in chunk)
        query = (PREFIXES +
                 "SELECT ?e ?kind ?text WHERE {\n"
                 f" VALUES ?e {{ {values} }}\n"
                 " { ?e rdfs:label ?text . BIND('label' AS ?kind) }\n"
                 " UNION { ?e schema:description ?text . "
                 "BIND('desc' AS ?kind) }\n"
                 " FILTER(LANG(?text) IN ('en','bn')) }")
        rows = sparql(query, f"persontext-{chunk_key(chunk)}.json")
        if rows is None:
            print(f"persontext: stopping at chunk {ci}/{len(chunk_list)} "
                  "(provider unavailable); using partial text")
            break
        fetched.update(chunk)
        for row in rows:
            e = qid_of(row["e"]["value"])
            lang = row["text"].get("xml:lang", "")
            if lang in ("en", "bn"):
                text.setdefault(e, {})[f"{row['kind']['value']}_{lang}"] = \
                    row["text"]["value"]
        if (ci + 1) % 10 == 0 or ci + 1 == len(chunk_list):
            print(f"persontext chunks {ci + 1}/{len(chunk_list)}")
    return text, fetched


def fetch_labels(qids):
    """{qid: {'en': label, 'bn': label}} for dictionary values."""
    labels = {}
    chunk_list = chunks_of(sorted(qids))
    for ci, chunk in enumerate(chunk_list):
        values = " ".join(f"wd:{q}" for q in chunk)
        query = (PREFIXES +
                 "SELECT ?e ?label WHERE {\n"
                 f" VALUES ?e {{ {values} }}\n"
                 " ?e rdfs:label ?label . "
                 "FILTER(LANG(?label) IN ('en','bn')) }")
        rows = sparql(query, f"labels-{chunk_key(chunk)}.json")
        if rows is None:
            print(f"labels: stopping at chunk {ci}/{len(chunk_list)} "
                  "(provider unavailable); using partial labels")
            break
        for row in rows:
            e = qid_of(row["e"]["value"])
            lang = row["label"].get("xml:lang", "")
            if lang in ("en", "bn"):
                labels.setdefault(e, {})[lang] = row["label"]["value"]
        if (ci + 1) % 10 == 0 or ci + 1 == len(chunk_list):
            print(f"labels chunks {ci + 1}/{len(chunk_list)}")
    return labels


def fetch_place_countries(places):
    """{place_qid: [country_qid, ...]} via P17."""
    out = collections.defaultdict(list)
    for chunk in chunks_of(sorted(places)):
        values = " ".join(f"wd:{q}" for q in chunk)
        query = (PREFIXES +
                 "SELECT ?place ?country WHERE {\n"
                 f" VALUES ?place {{ {values} }}\n"
                 " ?place wdt:P17 ?country }")
        rows = sparql(query, f"placecountry-{chunk_key(chunk)}.json")
        if rows is None:
            print("placecountry: provider unavailable; "
                  "birth countries will be partial")
            break
        for row in rows:
            place = qid_of(row["place"]["value"])
            country = qid_of(row["country"]["value"])
            if country not in out[place]:
                out[place].append(country)
    return out


def parse_year(values):
    """Median year from Wikidata date strings like '1971-03-26T00:00:00Z'."""
    years = []
    for v in values:
        m = re.match(r"([+-]?\d{1,6})-", str(v))
        if m:
            years.append(int(m.group(1)))
    if not years:
        return None
    years.sort()
    return years[len(years) // 2]


def main():
    os.makedirs(CACHE, exist_ok=True)
    old_path = os.path.join(ROOT, "public/data/people.json")
    base_already_calibrated = False
    if os.path.exists(old_path):
        with open(old_path, encoding="utf-8") as f:
            old = json.load(f)
    else:
        # Rebuild from the shipped v3 file: the first 60,000 rows are
        # the v2 base and dictionaries are append-only, so trimming
        # them to their v2 sizes (countries 1202, occupations 633,
        # tags 8090) restores the exact v2 dictionaries. Base fame
        # was already calibrated when real.json was first built.
        with open(os.path.join(ROOT, "public/data/real.json"),
                  encoding="utf-8") as f:
            shipped = json.load(f)
        old = {
            "people": shipped["people"][:60000],
            "categories": shipped["categories"],
            "continents": shipped["continents"],
            "countries": shipped["countries"][:1202],
            "occupations": shipped["occupations"][:633],
            "tagTypes": shipped["tagTypes"],
            "tags": shipped["tags"][:8090],
            "meta": shipped["meta"],
        }
        base_already_calibrated = True
        print("people.json not found; v2 base reconstructed from real.json")
    old_people = old["people"]
    assert len(old_people) == 60000, len(old_people)
    old_qids = {p[0] for p in old_people}
    print(f"v2 base rows: {len(old_people)}")

    # ---- 1. Bangladeshi selection (sitelinks desc, exclude v2) ----
    candidates = fetch_bd_candidates()
    ranked = sorted(
        ((qid, s) for qid, s in candidates.items() if qid not in old_qids),
        key=lambda x: (-x[1], int(x[0][1:])))
    print(f"BD candidates not in v2: {len(ranked)}")

    # Prefetch labels/descriptions for a margin beyond 10,000 so that
    # candidates with no English or Bangla label at all (unusable in
    # the game) can be skipped in favour of the next in ranking.
    # Candidates whose text chunk could not be fetched (429) are kept.
    person_text, text_fetched = {}, set()
    bd_selected = []
    cursor = 0
    while len(bd_selected) < 10000 and cursor < len(ranked):
        take = 10500 if cursor == 0 else 1000
        batch = [q for q, _s in ranked[cursor:cursor + take]]
        cursor += len(batch)
        text, fetched = fetch_person_text(batch)
        person_text.update(text)
        text_fetched.update(fetched)
        for qid, sitelinks in ranked[cursor - len(batch):cursor]:
            if len(bd_selected) >= 10000:
                break
            t = person_text.get(qid, {})
            if qid in text_fetched and not t.get("label_en") \
                    and not t.get("label_bn"):
                continue  # no usable name in either language
            bd_selected.append((qid, sitelinks))
    if len(bd_selected) < 10000:
        print(f"only {len(bd_selected)} usable Bangladeshi candidates; "
              "cannot reach 10,000 without inventing people",
              file=sys.stderr)
        sys.exit(2)
    print(f"BD selected: {len(bd_selected)} "
          f"(labels prefetched for the top {cursor} ranked candidates; "
          "candidates with no en/bn label were skipped for the next "
          "in ranking)")

    # Force-include check (swap out the BD tail if needed).
    force_included = []
    selected_qids = old_qids | {q for q, _s in bd_selected}
    for name, qid in FORCE_INCLUDE.items():
        if qid in selected_qids:
            continue
        sitelinks = candidates.get(qid)
        if sitelinks is None:
            sitelinks = fetch_sitelinks([qid]).get(qid, 0)
        dropped = bd_selected.pop()
        selected_qids.discard(dropped[0])
        bd_selected.append((qid, sitelinks))
        selected_qids.add(qid)
        force_included.append({"name": name, "qid": qid,
                               "sitelinks": sitelinks,
                               "droppedTailQid": dropped[0],
                               "droppedTailSitelinks": dropped[1]})
        print(f"force-included {name} ({qid}, sitelinks={sitelinks}); "
              f"dropped tail {dropped}")
    bd_qids = [q for q, _s in bd_selected]
    bd_sitelinks = dict(bd_selected)

    # ---- 2. World selection: Pantheon ranks after the first 60,000 ----
    pantheon = fb.load_pantheon()
    assert [r["wd_id"] for r in pantheon[:60000]] == \
        [p[0] for p in old_people], "v2 rows are not Pantheon top 60k"
    world_rows = []
    for row in pantheon[60000:]:
        if row["wd_id"] in selected_qids:
            continue
        world_rows.append(row)
        selected_qids.add(row["wd_id"])
        if len(world_rows) == 30000:
            break
    assert len(world_rows) == 30000, len(world_rows)
    world_qids = [r["wd_id"] for r in world_rows]
    print(f"world selected: {len(world_rows)} "
          f"(fame l {world_rows[0]['l']}..{world_rows[-1]['l']})")

    # ---- 3. Enrichment claims + person text ----
    bd_props = v2.CLAIM_PROPS + ["P21", "P569", "P570", "P19"]
    bd_claims, _ = fetch_claims(bd_qids, bd_props, "claims-bd")
    world_claims, _ = fetch_claims(world_qids, v2.CLAIM_PROPS,
                                   "claims-world")
    claims = {}
    claims.update(world_claims)
    claims.update(bd_claims)

    missing_text = [q for q in bd_qids + world_qids if q not in text_fetched]
    if missing_text:
        text, fetched = fetch_person_text(missing_text)
        person_text.update(text)
        text_fetched.update(fetched)

    # Birth-country resolution for Bangladeshis (P19 place -> P17).
    bd_places = {v for q in bd_qids
                 for v in claims.get(q, {}).get("P19", [])
                 if re.fullmatch(r"Q\d+", v)}
    place_countries = fetch_place_countries(bd_places) if bd_places else {}
    print(f"BD birthplaces: {len(bd_places)}, "
          f"with country resolved: {len(place_countries)}")

    # ---- 4. Value frequencies + labels ----
    new_qids = bd_qids + world_qids
    freq = collections.defaultdict(collections.Counter)
    for qid in new_qids:
        for prop, values in claims.get(qid, {}).items():
            for v in set(values):
                freq[prop][v] += 1

    label_qids = set()
    for prop, _t, _min, _cap in TAG_PROPS:
        # freq>=2: enough to reuse an existing dictionary tag or to
        # pass a min-frequency threshold (>=5) for a new one.
        label_qids.update(v for v, n in freq[prop].items()
                          if n >= 2 and re.fullmatch(r"Q\d+", v))
    label_qids.update(v for v in freq["P106"]
                      if re.fullmatch(r"Q\d+", v))
    label_qids.update(v for v in freq["P27"]
                      if re.fullmatch(r"Q\d+", v))
    for countries in place_countries.values():
        label_qids.update(countries)
    print(f"labels needed for {len(label_qids)} values")
    labels = fetch_labels(label_qids)

    def label_pair(qid):
        lab = labels.get(qid, {})
        en = lab.get("en", "")
        bn = lab.get("bn", "") or v2.BN_LABELS.get(en, "")
        return en, bn

    # ---- 5. Append-only dictionaries (old indexes never move) ----
    countries = [list(c) for c in old["countries"]]
    occupations = [list(o) for o in old["occupations"]]
    tags = [list(t) for t in old["tags"]]
    country_by_name = {}
    for i, c in enumerate(countries):
        country_by_name.setdefault(c[0].lower(), i)
    occupation_by_en = {}
    for i, o in enumerate(occupations):
        occupation_by_en.setdefault(o[0].lower(), i)
    tag_by_key = {}
    for i, t in enumerate(tags):
        tag_by_key.setdefault((t[0], t[1].lower()), i)

    def country_idx(name):
        name = v2.COUNTRY_NORMALIZE.get(name, name)
        if not name:
            return -1
        idx = country_by_name.get(name.lower())
        if idx is None:
            idx = len(countries)
            countries.append([name, fb.COUNTRY_BN.get(name, ""),
                              fb.COUNTRY_CONTINENT.get(name, -1)])
            country_by_name[name.lower()] = idx
        return idx

    bd_country_idx = country_idx("Bangladesh")
    assert bd_country_idx >= 0

    def occupation_idx(en, bn, category):
        idx = occupation_by_en.get(en.lower())
        if idx is None:
            idx = len(occupations)
            occupations.append([en, bn, category])
            occupation_by_en[en.lower()] = idx
        return idx

    def pantheon_occupation_idx(occ):
        en = (occ or "OTHER").title()
        bn = v2.BN_LABELS.get(en) or v2.BN_LABELS.get(en.lower(), "")
        return occupation_idx(en, bn, fb.category_of(occ or "OTHER"))

    def wikidata_occupation_idx(qid):
        en, bn = label_pair(qid)
        if not en:
            return -1
        return occupation_idx(en, bn, fb.category_of(en.upper()))

    def tag_idx(type_idx, qid):
        en, bn = label_pair(qid)
        if not en or len(en) > 80:
            return -1
        idx = tag_by_key.get((type_idx, en.lower()))
        if idx is None:
            idx = len(tags)
            tags.append([type_idx, en, bn])
            tag_by_key[(type_idx, en.lower())] = idx
        return idx

    def build_tags(person_claims):
        out = []
        for prop, type_idx, min_freq, cap in TAG_PROPS:
            eligible = []
            for v in person_claims.get(prop, []):
                en, _bn = label_pair(v)
                if not en or len(en) > 80:
                    continue
                # Reuse an existing dictionary tag at any frequency;
                # a brand-new tag must pass the v2 min frequency.
                if (type_idx, en.lower()) in tag_by_key \
                        or freq[prop][v] >= min_freq:
                    eligible.append(v)
            eligible.sort(key=lambda v: (freq[prop][v], label_pair(v)[0]),
                          reverse=(prop == "P166"))
            for v in eligible[:cap]:
                if len(out) >= MAX_TAGS_PER_PERSON:
                    break
                ti = tag_idx(type_idx, v)
                if ti >= 0 and ti not in out:
                    out.append(ti)
        return out

    def citizenship_country_idxs(person_claims):
        names = []
        for cq in person_claims.get("P27", []):
            en, _bn = label_pair(cq)
            if en:
                names.append(v2.COUNTRY_NORMALIZE.get(en, en))
        return [country_idx(n) for n in sorted(set(names))]

    # ---- 6. Build new rows ----
    bd_people = []
    for qid in bd_qids:
        pc = claims.get(qid, {})
        text = person_text.get(qid, {})
        name_en = text.get("label_en") or text.get("label_bn") or qid
        name_bn = text.get("label_bn", "")

        occ_values = [v for v in pc.get("P106", []) if label_pair(v)[0]]
        occ_values.sort(key=lambda v: (-freq["P106"][v], label_pair(v)[0]))
        occ_idxs = []
        for v in occ_values:
            en, _bn = label_pair(v)
            if en.lower() in occupation_by_en or freq["P106"][v] >= 10:
                oi = wikidata_occupation_idx(v)
                if oi >= 0 and oi not in occ_idxs:
                    occ_idxs.append(oi)
            if len(occ_idxs) >= 5:
                break
        if not occ_idxs and occ_values:
            oi = wikidata_occupation_idx(occ_values[0])
            if oi >= 0:
                occ_idxs.append(oi)

        # Category from the specific occupation labels (v1 mapping);
        # up to 3 distinct non-"other" categories, most common first.
        cat_idxs = []
        for v in occ_values:
            cat = fb.category_of(label_pair(v)[0].upper())
            if cat != OTHER_CATEGORY and cat not in cat_idxs:
                cat_idxs.append(cat)
            if len(cat_idxs) >= 3:
                break
        if not cat_idxs:
            cat_idxs = [OTHER_CATEGORY]

        desc_en = text.get("desc_en") or (
            f"Bangladeshi {label_pair(occ_values[0])[0]}"
            if occ_values else "Bangladeshi notable person")
        desc_bn = text.get("desc_bn", "")

        gender = 0
        for gv in pc.get("P21", []):
            gender = 1 if gv == "Q6581097" else 2 if gv == "Q6581072" else 3
            break
        birth = parse_year(pc.get("P569", []))
        death = parse_year(pc.get("P570", []))
        if death is None and birth is not None and birth < 1920:
            death = birth + 75  # certainly deceased; v2-style estimate
        if death is not None and birth is not None and death < birth:
            death = None

        image = ""
        if pc.get("P18"):
            image = v2.image_filename(sorted(pc["P18"])[0])

        country_list = [bd_country_idx]
        for ci in citizenship_country_idxs(pc):
            if ci >= 0 and ci not in country_list and len(country_list) < 4:
                country_list.append(ci)

        birth_country = []
        place_country_qids = []
        for place in pc.get("P19", []):
            if place == BANGLADESH_QID:
                place_country_qids.append(BANGLADESH_QID)
            place_country_qids.extend(place_countries.get(place, []))
        if BANGLADESH_QID in place_country_qids:
            birth_country = [bd_country_idx]
        elif place_country_qids:
            en, _bn = label_pair(sorted(place_country_qids)[0])
            ci = country_idx(en) if en else -1
            if ci >= 0:
                birth_country = [ci]

        fame = min(190, 25 + bd_sitelinks[qid] * 4)
        bd_people.append([
            qid, name_en, name_bn, desc_en[:120], desc_bn[:120],
            gender, birth, death, fame, image,
            country_list, birth_country, occ_idxs, cat_idxs,
            build_tags(pc),
        ])

    world_people = []
    for row in world_rows:
        qid = row["wd_id"]
        pc = claims.get(qid, {})
        text = person_text.get(qid, {})
        name_bn = text.get("label_bn", "")
        desc_en = text.get("desc_en") or \
            f"{row['bplace_country']} {(row['occupation'] or '').title()}".strip()
        desc_bn = text.get("desc_bn", "")
        image = v2.image_filename(sorted(pc["P18"])[0]) if pc.get("P18") else ""

        birth = v2.to_int(row["birthyear"])
        death = v2.to_int(row["deathyear"])
        if row["alive"] == "TRUE":
            death = None
        elif death is None:
            death = (birth + 75) if birth else 1900

        birth_country_idx = country_idx(row["bplace_country"]) \
            if row["bplace_country"] else -1
        country_list = [birth_country_idx] if birth_country_idx >= 0 else []
        for ci in citizenship_country_idxs(pc):
            if ci >= 0 and ci not in country_list and len(country_list) < 4:
                country_list.append(ci)

        pantheon_occ = pantheon_occupation_idx(row["occupation"])
        occ_idxs = [pantheon_occ]
        specific = [v for v in pc.get("P106", [])
                    if label_pair(v)[0]
                    and (label_pair(v)[0].lower() in occupation_by_en
                         or freq["P106"][v] >= 30)]
        specific.sort(key=lambda v: (freq["P106"][v], label_pair(v)[0]))
        for v in specific[:4]:
            oi = wikidata_occupation_idx(v)
            if oi >= 0 and oi not in occ_idxs:
                occ_idxs.append(oi)

        world_people.append([
            qid, row["name"], name_bn, desc_en[:120], desc_bn[:120],
            1 if row["gender"] == "M" else 2 if row["gender"] == "F" else 0,
            birth, death, v2.to_int(row["l"]) or 0, image,
            country_list,
            [birth_country_idx] if birth_country_idx >= 0 else [],
            occ_idxs, [occupations[pantheon_occ][2]], build_tags(pc),
        ])

    # Fame calibration: v2-base Bangladeshis keep Pantheon fame (e.g.
    # Shakib Al Hasan 22), far below the new Bangladeshi additions
    # (25-177), which would bury well-known Bangladeshis under obscure
    # ones. Boost base rows whose country includes Bangladesh; every
    # other field of the v2 rows stays untouched.
    base_people = [list(p) for p in old_people]
    boosted = 0
    for p in base_people:
        if not base_already_calibrated and bd_country_idx in p[10]:
            new_fame = max(p[8], min(175, round(50 + p[8] * 1.2)))
            if new_fame != p[8]:
                p[8] = new_fame
                boosted += 1
    print(f"fame-calibrated {boosted} v2-base Bangladeshi rows")

    people = base_people + bd_people + world_people

    # ---- 7. Validation ----
    assert len(people) == 100000, len(people)
    assert len({p[0] for p in people}) == 100000, "duplicate QIDs"
    for new_row, old_row in zip(people[:60000], old_people):
        assert new_row[:8] == old_row[:8] and new_row[9:] == old_row[9:], \
            "v2 rows changed beyond fame calibration"
    assert countries[:len(old["countries"])] == old["countries"]
    assert occupations[:len(old["occupations"])] == old["occupations"]
    assert tags[:len(old["tags"])] == old["tags"]
    for p in people:
        assert len(p) == 15, p
        assert all(0 <= i < len(countries) for i in p[10] + p[11]), p
        assert all(0 <= i < len(occupations) for i in p[12]), p
        assert all(0 <= i < len(old["categories"]) for i in p[13]), p
        assert all(0 <= i < len(tags) for i in p[14]), p
    assert all(bd_country_idx in p[10] for p in bd_people)

    def pct(rows, pred):
        return round(sum(1 for p in rows if pred(p)) / len(rows) * 1000) / 10 \
            if rows else 0

    def coverage(rows):
        return {
            "total": len(rows),
            "withImage": pct(rows, lambda p: p[9]),
            "withBanglaName": pct(rows, lambda p: p[2]),
            "withBanglaDesc": pct(rows, lambda p: p[4]),
            "withGender": pct(rows, lambda p: p[5] > 0),
            "withBirthYear": pct(rows, lambda p: p[6] is not None),
            "withCountry": pct(rows, lambda p: p[10]),
            "withOccupation": pct(rows, lambda p: p[12]),
            "withTags": pct(rows, lambda p: p[14]),
            "avgTags": round(sum(len(p[14]) for p in rows) / len(rows), 2),
            "alive": pct(rows, lambda p: p[7] is None),
        }

    sitelinks_values = [bd_sitelinks[q] for q in bd_qids]
    sitelinks_dist = {
        "gte10": sum(1 for s in sitelinks_values if s >= 10),
        "gte5": sum(1 for s in sitelinks_values if s >= 5),
        "gte2": sum(1 for s in sitelinks_values if s >= 2),
        "eq1": sum(1 for s in sitelinks_values if s == 1),
        "eq0": sum(1 for s in sitelinks_values if s == 0),
        "max": max(sitelinks_values),
        "median": sorted(sitelinks_values)[len(sitelinks_values) // 2],
    }

    by_qid = {p[0]: p for p in people}
    by_name = {}
    for p in people:
        by_name.setdefault(p[1], p)
    name_check = {}
    for name, qid in FORCE_INCLUDE.items():
        person = by_qid.get(qid)
        name_check[name] = {
            "qid": qid,
            "present": person is not None,
            "nameEnInDataset": person[1] if person else None,
            "exactNameMatch": name in by_name,
            "fame": person[8] if person else None,
            "segment": ("v2-base" if qid in old_qids else
                        "bangladeshi" if qid in bd_sitelinks else "world")
                       if person else None,
        }

    data = {
        "meta": {
            "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "version": 3,
            "pool": "real",
            "source": (
                "v2 base 60,000 (Pantheon 2.0 2025 fame ranking; Wikidata "
                "CC0 attributes via WDQS; English Wikipedia API) kept "
                "unchanged; +10,000 Bangladeshis from Wikidata "
                "(P31=Q5 and (P27=Q902 Bangladesh citizenship or P19 "
                "birthplace in Bangladesh), sitelinks descending, fame = "
                "min(190, 25 + sitelinks*4)); +30,000 from Pantheon "
                "ranking after the first 60,000 (fame = language "
                "editions); new attributes/labels/descriptions from "
                "Wikidata (CC0) via WDQS v2; images hosted on Wikimedia "
                "Commons (each image keeps its own license); Pantheon "
                "cite Yu et al. (2016) Scientific Data"
            ),
            "count": len(people),
            "baseCount": 60000,
            "bangladeshiAdded": len(bd_people),
            "worldAdded": len(world_people),
            "bangladeshiSitelinks": sitelinks_dist,
            "forceIncluded": force_included,
            "enrichmentRateLimited": STATE["rate_limited"],
            "coverage": coverage(people),
            "coverageBangladeshi": coverage(bd_people),
            "coverageWorldNew": coverage(world_people),
            "schema": old["meta"]["schema"],
        },
        "categories": old["categories"],
        "continents": old["continents"],
        "countries": countries,
        "occupations": occupations,
        "tagTypes": old["tagTypes"],
        "tags": tags,
        "people": people,
    }
    out_path = os.path.join(ROOT, "public/data/real.json")
    tmp_path = out_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp_path, out_path)

    summary = {
        "count": len(people),
        "base": 60000,
        "bangladeshiAdded": len(bd_people),
        "worldAdded": len(world_people),
        "fileBytes": os.path.getsize(out_path),
        "dictionaries": {
            "countries": [len(old["countries"]), len(countries)],
            "occupations": [len(old["occupations"]), len(occupations)],
            "tags": [len(old["tags"]), len(tags)],
        },
        "coverage": data["meta"]["coverage"],
        "coverageBangladeshi": data["meta"]["coverageBangladeshi"],
        "coverageWorldNew": data["meta"]["coverageWorldNew"],
        "bangladeshiSitelinks": sitelinks_dist,
        "nameCheck": name_check,
        "forceIncluded": force_included,
        "rateLimited": STATE["rate_limited"],
        "queries": STATE["queries"],
        "cacheHits": STATE["cache_hits"],
    }
    with open(os.path.join(CACHE, "summary.json"), "w",
              encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(f"Wrote {out_path} ({summary['fileBytes'] / 1e6:.1f} MB)")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
