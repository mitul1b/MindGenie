#!/usr/bin/env python3
"""
MindGenie image enrichment (v3.2, extended for v4).

Fills missing character/person images with *URLs only* (nothing is
downloaded or bundled):

1. English/Bangla Wikipedia lead images via the MediaWiki API
   (`prop=pageimages&pilicense=any`, so fair-use thumbnails of
   fictional characters are included). Article titles come from
   Wikidata sitelinks (WDQS v2 SPARQL, chunked by QID).
   Redirects to list/other articles are rejected, so a character
   without its own article never inherits a group photo.
2. For still-missing famous fictional characters, other-language
   Wikipedia lead images (preferred language order below).
3. For still-missing anime/manga characters, MyAnimeList character
   images via the Jikan API (top-characters pages matched by name,
   plus targeted searches for well-known names), an AniList GraphQL
   attempt (stops immediately if AniList blocks us), Kitsu character
   search (exact-name match), and a Fandom wiki lead image for
   must-have characters with no article of their own (Might Guy).

Targets, in fame order: fictional characters without an image,
Bangladeshi real people without an image, and famous fictional
characters whose Commons image is obviously a statue/figure/cosplay
photo (replaced only when a better lead image is found).

All responses are cached under scripts/.cache/image-enrich/ keyed by
a hash of the request, so re-running resumes. Requests are
sequential with a proper User-Agent and polite delays; on HTTP 429
(or 403 from AniList) that provider is stopped for the run and the
script applies whatever it already gathered.

Licence note: many fictional-character thumbnails are non-free
(fair-use) Wikipedia images. Only their URLs are stored; the rights
stay with the original owners. See README.

Usage: python3 scripts/enrich-images.py [--jikan-pages 80] [--no-jikan]
"""
import argparse
import collections
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "scripts", ".cache", "image-enrich")
UA = "MindGenieDataset/4.0 (educational guessing-game project)"
SPARQL = "https://query-next.wikidata.org/sparql"  # WDQS v2 (QLever)
PREFIX = (
    "PREFIX wd: <http://www.wikidata.org/entity/>\n"
    "PREFIX schema: <http://schema.org/>\n"
)
# Preferred Wikipedia languages for fictional lead images.
WIKI_PREF = ["en", "bn", "fr", "de", "es", "it", "pt", "ru", "ja",
             "ko", "zh", "nl", "pl", "tr", "ar", "hi", "id", "vi",
             "th", "uk", "sv", "fa", "he", "cs", "fi", "da", "no"]
POOR_IMAGE = re.compile(
    r"statue|figure|figura|cosplay|parade|lego|tussauds|wax|toy|plush|"
    r"costume|mascot suit|action figure", re.I)
MUST_HAVE_ANIME = ["Might Guy", "Maito Gai", "Naruto Uzumaki",
                   "Light Yagami", "Nagato", "Doraemon"]

stopped_providers = set()


def cache_path(name):
    return os.path.join(CACHE, name)


def cached(name, producer):
    path = cache_path(name)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    data = producer()
    os.makedirs(CACHE, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return data


def digest(items):
    return hashlib.sha1("\n".join(items).encode()).hexdigest()[:12]


def http_json(url, data=None, headers=None, timeout=60):
    h = {"User-Agent": UA, "Accept": "application/json"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


class ProviderStopped(Exception):
    pass


def sparql_sitelinks(qids, wikis, label):
    """{qid: {lang: title}} for the given Wikipedia languages."""
    out = collections.defaultdict(dict)
    wiki_filter = ""
    if wikis:
        iris = ", ".join(f"<https://{w}.wikipedia.org/>" for w in wikis)
        wiki_filter = f"FILTER(?wiki IN ({iris}))"
    chunks = [qids[i:i + 1000] for i in range(0, len(qids), 1000)]
    for ci, chunk in enumerate(chunks):
        if "sparql" in stopped_providers:
            break
        values = " ".join(f"wd:{q}" for q in chunk)
        query = (PREFIX + "SELECT ?e ?article ?wiki WHERE {\n"
                 f" VALUES ?e {{ {values} }}\n"
                 " ?article schema:about ?e ; schema:isPartOf ?wiki .\n"
                 f" {wiki_filter} }}")
        name = f"sitelinks-{label}-{digest(chunk + (wikis or ['all']))}.json"

        def produce(query=query):
            try:
                data = http_json(
                    SPARQL,
                    data=urllib.parse.urlencode(
                        {"query": query, "format": "json"}).encode(),
                    headers={"Accept": "application/sparql-results+json"},
                    timeout=180)
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    stopped_providers.add("sparql")
                    raise ProviderStopped("SPARQL 429")
                raise
            time.sleep(2)  # polite: well under WDQS rate limits
            return data["results"]["bindings"]

        try:
            rows = cached(name, produce)
        except ProviderStopped:
            print("HTTP 429 from SPARQL: stopping that provider; "
                  "re-run later to resume from cache.", file=sys.stderr)
            break
        for row in rows:
            qid = row["e"]["value"].rsplit("/", 1)[-1]
            wiki = row["wiki"]["value"]
            m = re.match(r"https://([a-z-]+)\.wikipedia\.org/", wiki)
            if not m:
                continue
            title = urllib.parse.unquote(
                row["article"]["value"].split("/wiki/", 1)[-1]
            ).replace("_", " ")
            out[qid][m.group(1)] = title
        if (ci + 1) % 10 == 0 or ci + 1 == len(chunks):
            print(f"sitelinks {label}: chunks {ci + 1}/{len(chunks)}",
                  flush=True)
    return out


def wiki_pageimages(lang, titles):
    """{requested_title: thumbnail_url} for one Wikipedia language.

    Titles that redirect to a different article are skipped (a list
    article's group photo is not the character's image).
    """
    result = {}
    chunks = [titles[i:i + 50] for i in range(0, len(titles), 50)]
    for ci, chunk in enumerate(chunks):
        if f"wiki-{lang}" in stopped_providers:
            break
        name = f"pageimages-{lang}-{digest(chunk)}.json"

        def produce(chunk=chunk, lang=lang):
            params = {
                "action": "query", "format": "json", "formatversion": 2,
                "prop": "pageimages", "piprop": "thumbnail",
                "pithumbsize": 440, "pilicense": "any",
                "titles": "|".join(chunk), "redirects": 1, "maxlag": 5,
            }
            # POST: 50 Bangla titles URL-encoded exceed GET limits.
            url = f"https://{lang}.wikipedia.org/w/api.php"
            body = urllib.parse.urlencode(params).encode()
            for attempt in range(4):
                try:
                    data = http_json(url, data=body)
                    time.sleep(0.25)
                    return data
                except urllib.error.HTTPError as e:
                    if e.code == 429:
                        stopped_providers.add(f"wiki-{lang}")
                        raise ProviderStopped(f"{lang}wiki 429")
                    if attempt == 3:
                        raise
                    time.sleep(5 * (attempt + 1))
                except Exception:
                    if attempt == 3:
                        raise
                    time.sleep(5 * (attempt + 1))

        try:
            data = cached(name, produce)
        except ProviderStopped:
            print(f"HTTP 429 from {lang}.wikipedia.org: stopping that "
                  "provider; re-run later to resume.", file=sys.stderr)
            break
        query = data.get("query", {})
        redirected = {r["from"] for r in query.get("redirects", [])}
        normalized = {n["from"]: n["to"]
                      for n in query.get("normalized", [])}
        pages = {p.get("title"): p for p in query.get("pages", [])}
        for title in chunk:
            if title in redirected:
                continue
            page = pages.get(normalized.get(title, title))
            thumb = (page or {}).get("thumbnail", {}).get("source", "")
            if thumb:
                result[title] = thumb.split("?")[0]
        if (ci + 1) % 100 == 0 or ci + 1 == len(chunks):
            print(f"pageimages {lang}: batches {ci + 1}/{len(chunks)}",
                  flush=True)
    return result


def norm_name(name):
    name = unicodedata.normalize("NFKD", name or "")
    name = "".join(c for c in name if not unicodedata.combining(c))
    name = name.lower()
    if "," in name:  # "Uzumaki, Naruto" -> "naruto uzumaki"
        last, first = [p.strip() for p in name.split(",", 1)]
        name = f"{first} {last}"
    name = re.sub(r"\(.*?\)", " ", name)
    name = re.sub(r"[^a-z0-9 ]+", " ", name)
    return re.sub(r"\s+", " ", name).strip()


def jikan_character_images(pages):
    """{normalized_name: image_url} from Jikan top-characters pages."""
    out = {}
    failures = 0
    for page in range(1, pages + 1):
        if "jikan" in stopped_providers:
            break
        name = f"jikan-top-{page}.json"

        def produce(page=page):
            url = f"https://api.jikan.moe/v4/top/characters?page={page}"
            for attempt in range(3):
                try:
                    data = http_json(url, timeout=25)
                    time.sleep(1.1)  # Jikan: 60 req/min, 3 req/s
                    return data
                except urllib.error.HTTPError as e:
                    if e.code == 429:
                        stopped_providers.add("jikan")
                        raise ProviderStopped("Jikan 429")
                    if attempt == 2:
                        raise
                    time.sleep(5 * (attempt + 1))
                except Exception:
                    if attempt == 2:
                        raise
                    time.sleep(5 * (attempt + 1))

        try:
            data = cached(name, produce)
            failures = 0
        except ProviderStopped:
            print("HTTP 429 from Jikan: stopping that provider.",
                  file=sys.stderr)
            break
        except Exception as e:  # Jikan is flaky; don't stall the run
            failures += 1
            print(f"Jikan page {page} failed ({e}); "
                  f"consecutive failures {failures}", file=sys.stderr)
            if failures >= 3:
                stopped_providers.add("jikan")
                print("Jikan unreachable: stopping that provider.",
                      file=sys.stderr)
                break
            continue
        rows = data.get("data", [])
        if not rows:
            break
        for c in rows:
            img = ((c.get("images") or {}).get("jpg") or {}).get("image_url")
            if not img:
                continue
            for nm in [c.get("name")] + (c.get("nicknames") or []):
                key = norm_name(nm or "")
                if key and key not in out:
                    out[key] = img
        if page % 20 == 0:
            print(f"jikan top characters: page {page}", flush=True)
    return out


def jikan_search_image(name):
    """Targeted Jikan character search; exact normalized-name match."""
    cache_name = f"jikan-search-{digest([name])}.json"

    def produce():
        url = ("https://api.jikan.moe/v4/characters?limit=10&q="
               + urllib.parse.quote(name))
        for attempt in range(3):
            try:
                data = http_json(url, timeout=25)
                time.sleep(1.1)
                return data
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    stopped_providers.add("jikan")
                    raise ProviderStopped("Jikan 429")
                if attempt == 2:
                    raise
                time.sleep(5 * (attempt + 1))
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(5 * (attempt + 1))

    try:
        data = cached(cache_name, produce)
    except ProviderStopped:
        return ""
    except Exception as e:
        print(f"Jikan search {name!r} failed ({e})", file=sys.stderr)
        return ""
    want = norm_name(name)
    for c in data.get("data", []):
        names = [c.get("name")] + (c.get("nicknames") or [])
        if want in {norm_name(n or "") for n in names}:
            return ((c.get("images") or {}).get("jpg") or {}).get(
                "image_url", "")
    return ""


def anilist_character_images(pages=20):
    """{normalized_name: image_url} from AniList top characters.

    AniList currently answers 403 to this client; stop at once then.
    """
    out = {}
    query = ("query($page:Int){Page(page:$page,perPage:50){"
             "characters(sort:FAVOURITES_DESC){name{full alternative}"
             " image{large}}}}")
    for page in range(1, pages + 1):
        if "anilist" in stopped_providers:
            break
        name = f"anilist-top-{page}.json"

        def produce(page=page):
            body = json.dumps({"query": query,
                               "variables": {"page": page}}).encode()
            try:
                data = http_json(
                    "https://graphql.anilist.co", data=body,
                    headers={"Content-Type": "application/json"},
                    timeout=45)
                time.sleep(1)
                return data
            except urllib.error.HTTPError as e:
                if e.code in (403, 429):
                    stopped_providers.add("anilist")
                    raise ProviderStopped(f"AniList {e.code}")
                raise

        try:
            data = cached(name, produce)
        except ProviderStopped:
            print("AniList blocked/rate-limited: stopping that provider.",
                  file=sys.stderr)
            break
        rows = ((data.get("data") or {}).get("Page") or {}).get(
            "characters", [])
        if not rows:
            break
        for c in rows:
            img = (c.get("image") or {}).get("large") or ""
            if not img:
                continue
            names = [c["name"].get("full")] + (
                c["name"].get("alternative") or [])
            for nm in names:
                key = norm_name(nm or "")
                if key and key not in out:
                    out[key] = img
    return out


def kitsu_search_image(name):
    """Kitsu character search; exact normalized-name match only."""
    cache_name = f"kitsu-search-{digest([name])}.json"

    def produce():
        url = ("https://kitsu.io/api/edge/characters?"
               + urllib.parse.urlencode(
                   {"filter[name]": name, "page[limit]": 10}))
        for attempt in range(3):
            try:
                data = http_json(
                    url, headers={"Accept": "application/vnd.api+json"},
                    timeout=30)
                time.sleep(0.5)
                return data
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    stopped_providers.add("kitsu")
                    raise ProviderStopped("Kitsu 429")
                if attempt == 2:
                    raise
                time.sleep(5 * (attempt + 1))
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(5 * (attempt + 1))

    try:
        data = cached(cache_name, produce)
    except ProviderStopped:
        return ""
    except Exception as e:
        print(f"Kitsu search {name!r} failed ({e})", file=sys.stderr)
        return ""
    want = norm_name(name)
    want_tokens = sorted(want.split())
    for c in data.get("data", []):
        attrs = c.get("attributes", {})
        names = [attrs.get("canonicalName")]
        names += list((attrs.get("names") or {}).values())
        names += attrs.get("otherNames") or []
        normalized = {norm_name(n or "") for n in names}
        # Kitsu sometimes reverses name order ("Guy Might").
        reversed_match = len(want_tokens) >= 2 and any(
            sorted(n.split()) == want_tokens for n in normalized)
        if want in normalized or reversed_match:
            image = attrs.get("image") or {}
            return image.get("large") or image.get("medium") or ""
    return ""


# Must-have characters with no Wikipedia article of their own:
# name -> (Fandom wiki subdomain, article title)
FANDOM_MUST_HAVE = {"Might Guy": ("naruto", "Might Guy")}


def fandom_image(wiki, title):
    cache_name = f"fandom-{wiki}-{digest([title])}.json"

    def produce():
        params = {
            "action": "query", "format": "json", "formatversion": 2,
            "prop": "pageimages", "piprop": "thumbnail",
            "pithumbsize": 440, "titles": title,
        }
        url = (f"https://{wiki}.fandom.com/api.php?"
               + urllib.parse.urlencode(params))
        data = http_json(url, timeout=30)
        time.sleep(0.5)
        return data

    try:
        data = cached(cache_name, produce)
    except Exception as e:
        print(f"Fandom {wiki}/{title} failed ({e})", file=sys.stderr)
        return ""
    for page in data.get("query", {}).get("pages", []):
        thumb = (page.get("thumbnail") or {}).get("source", "")
        if thumb:
            return thumb
    return ""


def anime_fallback(chars, found, min_fame=48):
    """Kitsu + Fandom images for famous anime characters still missing."""
    def missing():
        # Fandom static URLs are hotlink-blocked outside fandom.com,
        # so treat them as missing and try to replace them.
        return [r for r in chars
                if (not r[8] or "static.wikia.nocookie.net" in r[8])
                and r[0] not in found and r[9] == 0
                and r[7] >= min_fame]

    for r in missing():
        if "kitsu" in stopped_providers:
            break
        url = kitsu_search_image(r[1])
        if url:
            found[r[0]] = (url, "kitsu")
    print(f"after Kitsu: found {len(found)}", flush=True)
    by_name = {r[1]: r for r in chars if not r[8] and r[0] not in found}
    for name, (wiki, title) in FANDOM_MUST_HAVE.items():
        row = by_name.get(name)
        if row is None:
            continue
        url = fandom_image(wiki, title)
        if url:
            found[row[0]] = (url, "fandom")
    print(f"after Fandom must-have: found {len(found)}", flush=True)


def coverage(rows, img_idx, fame_idx=None):
    total = len(rows)
    with_img = sum(1 for r in rows if r[img_idx])
    out = {"total": total, "withImage": with_img,
           "pct": round(with_img / total * 100, 1) if total else 0}
    if fame_idx is not None:
        by_fame = sorted(rows, key=lambda r: -r[fame_idx])
        for n in (1000, 5000, 10000):
            sub = by_fame[:n]
            c = sum(1 for r in sub if r[img_idx])
            out[f"top{n}"] = {"withImage": c,
                              "pct": round(c / n * 100, 1)}
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jikan-pages", type=int, default=80)
    parser.add_argument("--no-jikan", action="store_true")
    parser.add_argument("--no-anilist", action="store_true")
    parser.add_argument("--anime-fallback-only", action="store_true",
                        help="only run the Kitsu/Fandom anime phase "
                             "on the current data files")
    args = parser.parse_args()
    os.makedirs(CACHE, exist_ok=True)

    real_path = os.path.join(ROOT, "public/data/real.json")
    fic_path = os.path.join(ROOT, "public/data/fictional.json")
    real = json.load(open(real_path, encoding="utf-8"))
    fic = json.load(open(fic_path, encoding="utf-8"))
    people, chars = real["people"], fic["characters"]
    bd_idx = next(i for i, c in enumerate(real["countries"])
                  if c[0] == "Bangladesh")
    bd_rows = [r for r in people if bd_idx in (r[10] or [])]

    before = {
        "fictional": coverage(chars, 8, 7),
        "bangladeshi": coverage(bd_rows, 9),
        "real": coverage(people, 9),
    }
    print("before:", json.dumps(before), flush=True)

    if args.anime_fallback_only:
        found = {}
        anime_fallback(chars, found)
        applied = collections.Counter()
        for r in chars:
            if r[0] in found and (
                    not r[8] or "static.wikia.nocookie.net" in r[8]):
                r[8] = found[r[0]][0]
                applied[found[r[0]][1]] += 1
        print("applied:", dict(applied), flush=True)
        after = coverage(chars, 8, 7)
        print("after fictional:", json.dumps(after), flush=True)
        fic["meta"]["coverage"]["withImage"] = after["pct"]
        if "imageEnrichment" in fic["meta"]:
            fic["meta"]["imageEnrichment"]["coverage"] = after
        with open(fic_path, "w", encoding="utf-8") as f:
            json.dump(fic, f, ensure_ascii=False, separators=(",", ":"))
        print("wrote", fic_path)
        return

    # Targets in fame order.
    fic_missing = sorted((r for r in chars if not r[8]),
                         key=lambda r: -r[7])
    fic_poor = sorted(
        (r for r in chars if r[8] and r[7] >= 29
         and POOR_IMAGE.search(r[8])),
        key=lambda r: -r[7])
    bd_missing = sorted((r for r in bd_rows if not r[9]),
                        key=lambda r: -r[8])
    # v4: the newly added real segment (rows past the v3 100,000)
    # also gets Wikipedia lead images where P18 was missing.
    real_new_missing = sorted(
        (r for r in people[100000:] if not r[9]), key=lambda r: -r[8])
    print(f"targets: fictional missing {len(fic_missing)}, "
          f"fictional poor-image {len(fic_poor)}, "
          f"Bangladeshi missing {len(bd_missing)}, "
          f"v4 real missing {len(real_new_missing)}", flush=True)

    found = {}  # qid -> (url, source)

    # Phase 1: en/bn Wikipedia lead images.
    target_qids = [r[0] for r in fic_missing + fic_poor + bd_missing + real_new_missing]
    sitelinks = sparql_sitelinks(target_qids, ["en", "bn"], "enbn")
    for lang_order, rows, img_idx in (
            (["en", "bn"], fic_missing + fic_poor, 8),
            (["en", "bn"], bd_missing + real_new_missing, 9)):
        remaining = [r for r in rows if r[0] not in found]
        for lang in lang_order:
            titles = {}
            for r in remaining:
                title = sitelinks.get(r[0], {}).get(lang)
                if title:
                    titles.setdefault(title, []).append(r[0])
            if not titles:
                continue
            images = wiki_pageimages(lang, sorted(titles))
            for title, url in images.items():
                for qid in titles[title]:
                    found.setdefault(qid, (url, f"{lang}wiki"))
            remaining = [r for r in rows if r[0] not in found]
            print(f"after {lang}wiki: found {len(found)}", flush=True)

    # Phase 2: other-language Wikipedia for famous fictional still missing.
    still = [r for r in fic_missing + fic_poor
             if r[0] not in found and r[7] >= 29]
    if still:
        all_links = sparql_sitelinks([r[0] for r in still], None, "all")
        by_lang = collections.defaultdict(dict)
        for r in still:
            links = all_links.get(r[0], {})
            for lang in WIKI_PREF:
                if lang in ("en", "bn"):
                    continue
                if lang in links:
                    by_lang[lang].setdefault(links[lang], []).append(r[0])
                    break
        for lang in WIKI_PREF:
            titles = by_lang.get(lang)
            if not titles:
                continue
            images = wiki_pageimages(lang, sorted(titles))
            for title, url in images.items():
                for qid in titles[title]:
                    found.setdefault(qid, (url, f"{lang}wiki"))
        print(f"after other-language wiki: found {len(found)}",
              flush=True)

    # Phase 3: anime character images (AniList attempt, then Jikan).
    def anime_missing():
        return [r for r in fic_missing + fic_poor
                if r[0] not in found and r[9] == 0]

    if anime_missing() and not args.no_anilist:
        images = anilist_character_images()
        for r in anime_missing():
            url = images.get(norm_name(r[1]))
            if url:
                found[r[0]] = (url, "anilist")
        print(f"after AniList: found {len(found)}", flush=True)

    if anime_missing() and not args.no_jikan:
        images = jikan_character_images(args.jikan_pages)
        for r in anime_missing():
            url = images.get(norm_name(r[1]))
            if url:
                found[r[0]] = (url, "jikan-top")
        print(f"after Jikan top: found {len(found)}", flush=True)
        # Targeted searches for famous still-missing anime characters.
        famous_missing = [r for r in anime_missing() if r[7] >= 98]
        search_names = list(dict.fromkeys(
            MUST_HAVE_ANIME + [r[1] for r in famous_missing[:60]]))
        by_name = {norm_name(r[1]): r for r in anime_missing()}
        for name in search_names:
            if "jikan" in stopped_providers:
                break
            row = by_name.get(norm_name(name))
            if row is None or row[0] in found:
                continue
            url = jikan_search_image(name)
            if url:
                found[row[0]] = (url, "jikan-search")
        print(f"after Jikan search: found {len(found)}", flush=True)

    anime_fallback(chars, found)

    # Apply.
    applied = collections.Counter()
    for r in chars:
        if r[0] in found and (not r[8] or POOR_IMAGE.search(r[8])
                              or "static.wikia.nocookie.net" in r[8]):
            r[8] = found[r[0]][0]
            applied[f"fictional:{found[r[0]][1]}"] += 1
    for r in people:
        if r[0] in found and not r[9]:
            r[9] = found[r[0]][0]
            applied[f"real:{found[r[0]][1]}"] += 1
    print("applied:", dict(applied), flush=True)
    if stopped_providers:
        print("stopped providers:", sorted(stopped_providers),
              file=sys.stderr)

    after = {
        "fictional": coverage(chars, 8, 7),
        "bangladeshi": coverage(bd_rows, 9),
        "real": coverage(people, 9),
    }
    print("after:", json.dumps(after), flush=True)

    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    fic["meta"]["coverage"]["withImage"] = after["fictional"]["pct"]
    fic["meta"]["imageEnrichment"] = {
        "at": now, "version": "4.0",
        "note": ("Lead-image URLs from Wikipedia (pilicense=any; many "
                 "are non-free fair-use thumbnails, rights stay with "
                 "the original owners) and MyAnimeList via Jikan; "
                 "URLs only, nothing bundled."),
        "coverage": after["fictional"],
    }
    real["meta"]["coverage"]["withImage"] = after["real"]["pct"]
    if "coverageBangladeshi" in real["meta"]:
        real["meta"]["coverageBangladeshi"]["withImage"] = (
            after["bangladeshi"]["pct"])
    real["meta"]["imageEnrichment"] = {
        "at": now, "version": "4.0",
        "note": ("Lead-image URLs from English/Bangla Wikipedia "
                 "(pilicense=any); URLs only, nothing bundled."),
        "bangladeshiCoverage": after["bangladeshi"],
    }
    for path, data in ((fic_path, fic), (real_path, real)):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print("wrote", fic_path, "and", real_path)


if __name__ == "__main__":
    main()
