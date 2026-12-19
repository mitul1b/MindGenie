#!/usr/bin/env python3
"""
MindGenie v4 real-people dataset expansion: 100,000 -> 125,000.

Base = the current public/data/real.json 100,000 rows, kept exactly
unchanged (images included); dictionaries are append-only so every
old dictionary index stays valid.  The new 25,000 are the next rows
of the Pantheon 2.0 (2025) fame ranking whose QID is not already in
the dataset (the v3 world segment took Pantheon positions
60,000-90,020, fame l 21->17; this segment continues at fame
l 17->15).  The Bangladeshi quota does not grow.

Enrichment for the new segment follows the v3 world pipeline
(reused by importing fetch-v3-real.py as a module -- that script is
NOT run, since it would rebuild v3 and drop image enrichment):
Wikidata claims (tag props P54/P641/P413/P39/P101/P136/P1303/P102/
P463/P135/P140/P166/P69/P108, occupation P106, citizenship P27,
image P18) plus P21 gender, P569/P570 birth/death and P19
birthplace as fallbacks where Pantheon lacks gender/years/country,
en/bn labels and descriptions, and en/bn skos:altLabel aliases.
Fame = Pantheon language-edition count ("l"), so the obscure tail
never swamps famous people.  Aliases for the new segment are
appended to descEn as "(also known as X)" when they fit the
120-char description budget; the row schema is unchanged (base
rows must stay byte-identical, so no new field is added here).

Network: sequential WDQS v2 (query-next.wikidata.org) requests with
a proper User-Agent, cached under scripts/.cache/v3-real/ (shared
with v3, chunk files are hash-keyed) so re-runs resume.  On HTTP
429 the v3 sparql() helper stops querying the provider and the
dataset is built from cache with partial enrichment flagged in
meta; re-running later resumes.

Usage: python3 scripts/fetch-v4-real.py
"""
import collections
import importlib.util
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(ROOT, "scripts", filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


v3 = _load("v3real", "fetch-v3-real.py")  # pipeline/helpers only
v3.UA = "MindGenieDataset/4.0 (educational guessing-game project)"
fb, v2 = v3.fb, v3.v2
TAG_PROPS = v3.TAG_PROPS
MAX_TAGS_PER_PERSON = v3.MAX_TAGS_PER_PERSON

NEW_COUNT = 25000
TOTAL = 125000


def fetch_aliases(qids):
    """{qid: [alias, ...]} en/bn skos:altLabel, chunks of 1000."""
    aliases = collections.defaultdict(list)
    chunk_list = v3.chunks_of(qids)
    for ci, chunk in enumerate(chunk_list):
        values = " ".join(f"wd:{q}" for q in chunk)
        query = (v3.PREFIXES +
                 "PREFIX skos: <http://www.w3.org/2004/02/skos/core#>\n"
                 "SELECT ?e ?alias WHERE {\n"
                 f" VALUES ?e {{ {values} }}\n"
                 " ?e skos:altLabel ?alias . "
                 "FILTER(LANG(?alias) IN ('en','bn')) }")
        rows = v3.sparql(query, f"aliases-v4world-{v3.chunk_key(chunk)}.json")
        if rows is None:
            print(f"aliases: stopping at chunk {ci}/{len(chunk_list)} "
                  "(provider unavailable); using partial aliases")
            break
        for row in rows:
            e = v3.qid_of(row["e"]["value"])
            lang = row["alias"].get("xml:lang", "")
            # English aliases first, then Bangla.
            aliases[e].append((0 if lang == "en" else 1,
                               row["alias"]["value"]))
        if (ci + 1) % 10 == 0 or ci + 1 == len(chunk_list):
            print(f"aliases chunks {ci + 1}/{len(chunk_list)}")
    return {q: [a for _l, a in sorted(v)] for q, v in aliases.items()}


def clean_aliases(raw, name_en, name_bn):
    """Up to 3 short, distinct aliases that are not just the name."""
    seen = {name_en.lower(), name_bn.lower()}
    out = []
    for alias in sorted(raw, key=len):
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


def main():
    os.makedirs(v3.CACHE, exist_ok=True)
    base_path = os.path.join(ROOT, "public/data/real.json")
    with open(base_path, encoding="utf-8") as f:
        base = json.load(f)
    base_people = base["people"]
    assert len(base_people) == 100000, len(base_people)
    base_qids = {p[0] for p in base_people}
    assert len(base_qids) == 100000, "base has duplicate QIDs"
    print(f"base rows: {len(base_people)}")

    # ---- 1. Selection: next Pantheon rows not already present ----
    pantheon = fb.load_pantheon()
    pos = {r["wd_id"]: i for i, r in enumerate(pantheon)}
    new_rows = []
    for row in pantheon:
        if row["wd_id"] in base_qids:
            continue
        new_rows.append(row)
        if len(new_rows) == NEW_COUNT:
            break
    assert len(new_rows) == NEW_COUNT, len(new_rows)
    new_qids = [r["wd_id"] for r in new_rows]
    fame_values = [v2.to_int(r["l"]) or 0 for r in new_rows]
    print(f"new segment: {len(new_rows)} "
          f"(Pantheon positions {pos[new_qids[0]]}..{pos[new_qids[-1]]}, "
          f"fame l {max(fame_values)}..{min(fame_values)})")

    # ---- 2. Enrichment claims + person text + aliases ----
    props = v2.CLAIM_PROPS + ["P21", "P569", "P570", "P19"]
    claims, claims_fetched = v3.fetch_claims(new_qids, props,
                                             "claims-v4world")
    person_text, text_fetched = v3.fetch_person_text(new_qids)
    aliases_raw = fetch_aliases(new_qids)

    places = {v for q in new_qids
              for v in claims.get(q, {}).get("P19", [])
              if re.fullmatch(r"Q\d+", v)}
    place_countries = v3.fetch_place_countries(places) if places else {}
    print(f"birthplaces: {len(places)}, "
          f"with country resolved: {len(place_countries)}")

    # ---- 3. Value frequencies + labels (same rules as v3) ----
    freq = collections.defaultdict(collections.Counter)
    for qid in new_qids:
        for prop, values in claims.get(qid, {}).items():
            for v in set(values):
                freq[prop][v] += 1

    label_qids = set()
    for prop, _t, _min, _cap in TAG_PROPS:
        label_qids.update(v for v, n in freq[prop].items()
                          if n >= 2 and re.fullmatch(r"Q\d+", v))
    label_qids.update(v for v in freq["P106"]
                      if re.fullmatch(r"Q\d+", v))
    label_qids.update(v for v in freq["P27"]
                      if re.fullmatch(r"Q\d+", v))
    for countries_ in place_countries.values():
        label_qids.update(countries_)
    print(f"labels needed for {len(label_qids)} values")
    labels = v3.fetch_labels(label_qids)

    def label_pair(qid):
        lab = labels.get(qid, {})
        en = lab.get("en", "")
        bn = lab.get("bn", "") or v2.BN_LABELS.get(en, "")
        return en, bn

    # ---- 4. Append-only dictionaries (old indexes never move) ----
    countries = [list(c) for c in base["countries"]]
    occupations = [list(o) for o in base["occupations"]]
    tags = [list(t) for t in base["tags"]]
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

    # ---- 5. Build new rows (v3 world-row logic + fallbacks) ----
    new_people = []
    alias_stats = {"withAlias": 0, "appendedToDesc": 0}
    for row in new_rows:
        qid = row["wd_id"]
        pc = claims.get(qid, {})
        text = person_text.get(qid, {})
        name_en = row["name"]
        name_bn = text.get("label_bn", "")
        desc_en = text.get("desc_en") or \
            f"{row['bplace_country']} {(row['occupation'] or '').title()}".strip()
        desc_bn = text.get("desc_bn", "")
        image = v2.image_filename(sorted(pc["P18"])[0]) if pc.get("P18") else ""

        gender = 1 if row["gender"] == "M" else 2 if row["gender"] == "F" else 0
        if gender == 0:
            for gv in pc.get("P21", []):
                gender = 1 if gv == "Q6581097" else 2 if gv == "Q6581072" else 3
                break

        birth = v2.to_int(row["birthyear"])
        if birth is None:
            birth = v3.parse_year(pc.get("P569", []))
        death = v2.to_int(row["deathyear"])
        if death is None:
            death = v3.parse_year(pc.get("P570", []))
        if row["alive"] == "TRUE":
            death = None
        elif death is None:
            death = (birth + 75) if birth else 1900
        if death is not None and birth is not None and death < birth:
            death = None

        birth_country_idx = country_idx(row["bplace_country"]) \
            if row["bplace_country"] else -1
        if birth_country_idx < 0:
            place_country_qids = []
            for place in pc.get("P19", []):
                place_country_qids.extend(place_countries.get(place, []))
            if place_country_qids:
                en, _bn = label_pair(sorted(place_country_qids)[0])
                birth_country_idx = country_idx(en) if en else -1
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

        aliases = clean_aliases(aliases_raw.get(qid, []), name_en, name_bn)
        if aliases:
            alias_stats["withAlias"] += 1
            suffix = f" (also known as {', '.join(aliases)})"
            if len(desc_en) + len(suffix) <= 120:
                desc_en = desc_en + suffix
                alias_stats["appendedToDesc"] += 1

        new_people.append([
            qid, name_en, name_bn, desc_en[:120], desc_bn[:120],
            gender, birth, death, v2.to_int(row["l"]) or 0, image,
            country_list,
            [birth_country_idx] if birth_country_idx >= 0 else [],
            occ_idxs, [occupations[pantheon_occ][2]], build_tags(pc),
        ])

    people = base_people + new_people

    # ---- 6. Validation ----
    assert len(people) == TOTAL, len(people)
    assert len({p[0] for p in people}) == TOTAL, "duplicate QIDs"
    assert people[:100000] == base_people, "base rows changed"
    assert countries[:len(base["countries"])] == base["countries"]
    assert occupations[:len(base["occupations"])] == base["occupations"]
    assert tags[:len(base["tags"])] == base["tags"]
    for p in people:
        assert len(p) == 15, p
        assert all(0 <= i < len(countries) for i in p[10] + p[11]), p
        assert all(0 <= i < len(occupations) for i in p[12]), p
        assert all(0 <= i < len(base["categories"]) for i in p[13]), p
        assert all(0 <= i < len(tags) for i in p[14]), p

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

    old_meta = base["meta"]
    data = {
        "meta": {
            "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "version": 4,
            "pool": "real",
            "source": (
                "v3 base 100,000 kept exactly unchanged (60,000 Pantheon "
                "2.0 2025 fame ranking + 10,000 Bangladeshis from "
                "Wikidata + 30,000 Pantheon world, with v3.2 image "
                "enrichment); v4 adds the next 25,000 Pantheon ranking "
                "rows not already present (positions "
                f"{pos[new_qids[0]]}-{pos[new_qids[-1]]}, fame = language "
                "editions l 17->15); new attributes/labels/descriptions/"
                "aliases from Wikidata (CC0) via WDQS v2; images hosted "
                "on Wikimedia Commons (each image keeps its own "
                "license); Pantheon cite Yu et al. (2016) Scientific Data"
            ),
            "count": len(people),
            "baseCount": 100000,
            "bangladeshiAdded": old_meta.get("bangladeshiAdded"),
            "worldAdded": old_meta.get("worldAdded"),
            "worldAddedV4": len(new_people),
            "v4PantheonPositions": [pos[new_qids[0]], pos[new_qids[-1]]],
            "v4FameRange": [min(fame_values), max(fame_values)],
            "v4Aliases": alias_stats,
            "enrichmentRateLimited": v3.STATE["rate_limited"],
            "coverage": coverage(people),
            "coverageBase100k": coverage(base_people),
            "coverageV4New": coverage(new_people),
            "schema": old_meta["schema"],
            "imageEnrichment": old_meta.get("imageEnrichment"),
        },
        "categories": base["categories"],
        "continents": base["continents"],
        "countries": countries,
        "occupations": occupations,
        "tagTypes": base["tagTypes"],
        "tags": tags,
        "people": people,
    }
    out_path = base_path
    tmp_path = out_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp_path, out_path)

    summary = {
        "count": len(people),
        "base": 100000,
        "worldAddedV4": len(new_people),
        "fileBytes": os.path.getsize(out_path),
        "dictionaries": {
            "countries": [len(base["countries"]), len(countries)],
            "occupations": [len(base["occupations"]), len(occupations)],
            "tags": [len(base["tags"]), len(tags)],
        },
        "coverage": data["meta"]["coverage"],
        "coverageV4New": data["meta"]["coverageV4New"],
        "v4FameRange": data["meta"]["v4FameRange"],
        "v4PantheonPositions": data["meta"]["v4PantheonPositions"],
        "v4Aliases": alias_stats,
        "baseRowsUnchanged": people[:100000] == base_people,
        "claimsFetchedQids": len(claims_fetched),
        "textFetchedQids": len(text_fetched),
        "rateLimited": v3.STATE["rate_limited"],
        "queries": v3.STATE["queries"],
        "cacheHits": v3.STATE["cache_hits"],
    }
    with open(os.path.join(v3.CACHE, "summary-v4.json"), "w",
              encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(f"Wrote {out_path} ({summary['fileBytes'] / 1e6:.1f} MB)")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
