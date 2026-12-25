#!/usr/bin/env python3
"""Build the explorer's search index from the files scrape.py downloads.

Reads data/raw/ (terms, sections, catalog, descriptions, attributes,
requisites, profiles) and
data/syllabi.csv, and writes site/data/courses.json: one record per course,
with its catalog details and every section in the downloaded terms, linked
to the other codes the same course is listed under (crosslist.py). It also
writes the smaller files the search page downloads (searchindex.py) and a
page per course and per instructor (pages.py).

Usage:
    python3 scraper/build.py
"""

from __future__ import annotations

import csv
import html
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

from crosslist import link_courses
from pages import write_pages
from requisites import add_requisites
from searchindex import write_index

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
SITE = ROOT / "site"
OUT = SITE / "data" / "courses.json"
SYLLABI_COLUMNS = ["course", "term", "instructor", "url", "label"]


def load(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def credits(low, high) -> str:
    def fmt(x):
        return f"{x:g}" if isinstance(x, (int, float)) else ""
    if high not in (None, low):
        return f"{fmt(low)}-{fmt(high)}"
    return fmt(low)


def term_name(code: str) -> str:
    """'202040' -> 'Fall 2020', for terms Banner's list no longer has."""
    season = {"10": "Winter", "20": "Spring", "30": "Summer", "40": "Fall"}
    if len(code) == 6 and code.isdigit() and code[4:] in season:
        return f"{season[code[4:]]} {code[:4]}"
    return code


def name_words(name: str) -> list[str]:
    """'Ćurgus, Branko' -> ['curgus', 'branko']: lower case, no accents or
    punctuation."""
    plain = unicodedata.normalize("NFKD", name.casefold())
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch))
    return re.findall(r"[a-z0-9]+", plain.replace("'", "").replace("\u2019", ""))


def profile_site(url: str) -> str:
    """The site a profile page belongs to: 'chss.wwu.edu/psychology' for
    chss.wwu.edu/psychology/people/x, 'cs.wwu.edu' for cs.wwu.edu/ahmeds."""
    p = urlsplit(url)
    segs = [s for s in p.path.split("/") if s]
    return f"{p.hostname}/{segs[0]}" if len(segs) > 1 else p.hostname or ""


def match_profiles(taught: dict[str, Counter], profiles: list[list[str]]) -> dict[str, str]:
    """Banner names ('Last, First Middle') -> a profile page (profiles.py).

    `taught` counts each instructor's sections by subject. A profile matches
    when its name starts with the instructor's first name and ends with their
    whole last name, ignoring middle names: 'Noguchi, Kimihiro' is 'Kimihiro
    Noguchi' (profiles.py has already dropped the ', PhD').

    Many people have pages on several sites: their department's, and a
    research center's or a college office's (Todd Morton is on eece.wwu.edu
    and energy.wwu.edu). The department's page wins. Which site is a
    subject's department comes from the data: the site where the most of the
    subject's instructors have pages (EECE's on eece.wwu.edu, PSY's on
    chss.wwu.edu/psychology). Each page scores by the instructor's sections
    in each subject times that subject's instructors on its site; ties go to
    the shorter address.
    """
    index = defaultdict(set)  # last word -> (words, url)
    for name, url in profiles:
        w = name_words(name)
        if len(w) >= 2:
            index[w[-1]].add((tuple(w), url))

    def candidates(name: str, same_first) -> set[tuple[tuple, str]]:
        last, _, rest = name.partition(",")
        first, last = name_words(rest)[:1], tuple(name_words(last))
        if not first or not last:
            return set()
        return {(w, url) for w, url in index[last[-1]]
                if w[-len(last):] == last and len(w) > len(last) and same_first(first[0], w[0])}

    hits = {}
    for name in taught:
        if urls := sorted({url for _, url in candidates(name, str.__eq__)}):
            hits[name] = urls
    votes = defaultdict(Counter)  # subject -> site -> instructors with a page there
    for name, urls in hits.items():
        for subj in taught[name]:
            votes[subj].update({profile_site(u) for u in urls})

    # Banner often shows a short first name where the department page has
    # the full one: 'Fitzpatrick, Tim' is 'Timothy Fitzpatrick' on
    # cfpa.wwu.edu. Accept one name starting with the other only on the site
    # of the instructor's own department (their most-taught subject's), and
    # only when one person there fits.
    def shortened(a: str, b: str) -> bool:
        return min(len(a), len(b)) >= 3 and (a.startswith(b) or b.startswith(a))
    for name in taught.keys() - hits.keys():
        subj = taught[name].most_common(1)[0][0]
        if not votes[subj]:
            continue
        home = votes[subj].most_common(1)[0][0]
        found = {(w, url) for w, url in candidates(name, shortened) if profile_site(url) == home}
        if len({w for w, _ in found}) == 1:
            hits[name] = sorted(url for _, url in found)
    out = {}
    for name, urls in hits.items():
        subjects = taught[name].items()
        out[name] = min(urls, key=lambda u: (
            -sum(n * votes[subj][profile_site(u)] for subj, n in subjects), len(u), u))
    return out


def level(num: str) -> int | None:
    digits = "".join(ch for ch in num if ch.isdigit())
    return int(digits[0]) * 100 if digits else None


def main() -> None:
    terms = load(RAW / "terms.json", [])
    term_names = {t["code"]: t["description"].replace(" (View Only)", "")
                  for t in terms}
    attrs = load(RAW / "attributes.json", {})
    catalog = load(RAW / "catalog.json", [])
    descs = load(RAW / "descriptions.json", {})

    courses: dict[str, dict] = {}

    def course(subj: str, num: str) -> dict:
        key = f"{subj} {num}"
        if key not in courses:
            courses[key] = {"id": key, "subj": subj, "num": num,
                            "level": level(num), "title": "", "subjDesc": "",
                            "dept": "", "college": "", "cred": "", "desc": "",
                            "attrs": [], "offered": [], "sections": [],
                            "syllabi": []}
        return courses[key]

    for c in catalog:
        rec = course(c["subj"], c["num"])
        rec.update(title=c["title"], subjDesc=c["subjDesc"],
                   dept=c["dept"] or "", college=c["college"] or "",
                   cred=credits(*c["cred"]),
                   desc=descs.get(rec["id"]) or c["short"] or "")

    term_files = sorted((RAW / "sections").glob("*.json"))
    loaded_terms = [p.stem for p in term_files]
    course_attrs = defaultdict(set)
    methods: dict[str, str] = {}
    for path in term_files:
        term = path.stem
        for s in load(path, []):
            if s.get("method"):
                methods[s["method"]] = s.get("methodDesc") or s["method"]
            rec = course(s["subj"], s["num"])
            rec["title"] = rec["title"] or s["title"]
            rec["cred"] = rec["cred"] or credits(*s["cred"])
            rec["desc"] = rec["desc"] or descs.get(rec["id"], "")
            if term not in rec["offered"]:
                rec["offered"].append(term)
            course_attrs[rec["id"]].update(s["attrs"])
            rec["sections"].append({
                "term": term, "seq": s["seq"], "crn": s["crn"],
                "title": s["title"] if s["title"] != rec["title"] else "",
                "type": s["type"], "method": s["method"],
                "campus": s["campus"],
                # Banner sends names HTML-escaped (O&#39;Neil), and files
                # downloaded before scrape.py unescaped them still are.
                "instr": [html.unescape(i) for i in s["instr"]], "mtg": s["mtg"],
                "enr": s["enr"], "max": s["max"], "attrs": s["attrs"],
                "xlist": s.get("xlist"),  # crosslist.py reads and drops it
            })

    for key, codes in course_attrs.items():
        courses[key]["attrs"] = sorted(codes)

    syllabi_path = ROOT / "data" / "syllabi.csv"
    if syllabi_path.exists():
        # A plain CSV (no comment lines), so GitHub can render it as a table.
        # utf-8-sig drops the byte-order mark spreadsheet apps may add, and
        # each row records the file line it ends on for error messages.
        with syllabi_path.open(newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != SYLLABI_COLUMNS:
                sys.exit(f"syllabi.csv line 1: header must be "
                         f"{','.join(SYLLABI_COLUMNS)} (got "
                         f"{','.join(reader.fieldnames or [])!r})")
            rows = [(reader.line_num, r) for r in reader]
        for n, r in rows:
            if (r.get("course") or "").lstrip().startswith("#"):
                sys.exit(f"syllabi.csv line {n}: comment lines are not allowed; "
                         "put notes in README.md")
            key = " ".join((r.get("course") or "").split()).upper()
            url = (r.get("url") or "").strip()
            if not re.match(r"https?://", url, re.I):
                sys.exit(f"syllabi.csv line {n}: url must start with "
                         f"http:// or https:// (got {url!r})")
            term = (r.get("term") or "").strip()
            if term and not re.fullmatch(r"\d{4}[1-4]0", term):
                sys.exit(f"syllabi.csv line {n}: term must be empty or a Banner "
                         f"term code such as 202640 for Fall 2026 (got {term!r})")
            if key not in courses:
                print(f"warning: syllabi.csv line {n}: no course {key!r}",
                      file=sys.stderr)
                continue
            syl = {k: (r.get(k) or "").strip() for k in
                   ("term", "instructor", "url", "label")}
            syl["termName"] = term_names.get(syl["term"]) or term_name(syl["term"])
            courses[key]["syllabi"].append(syl)

    for c in courses.values():  # newest term first; undated links last
        c["syllabi"].sort(key=lambda s: s["term"] or "0", reverse=True)

    groups = link_courses(courses)
    add_requisites(courses, load(RAW / "requisites.json", {}))

    ordered = sorted(courses.values(), key=lambda c: (c["subj"], c["num"]))
    taught = defaultdict(Counter)  # instructor -> sections by subject
    for c in ordered:
        for s in c["sections"]:
            for i in s["instr"]:
                taught[i][c["subj"]] += 1
    profiles = match_profiles(taught, load(RAW / "profiles.json", []))
    out = {
        "terms": [{"code": c, "name": term_names.get(c, c)}
                  for c in loaded_terms],
        "attributes": attrs,
        "methods": dict(sorted(methods.items())),
        "catalogTerm": terms[0]["code"] if terms else "",
        "courses": ordered,
        "profiles": dict(sorted(profiles.items())),
    }
    course_pages, instr_pages = write_pages(out, SITE)
    out["pages"] = {"courses": course_pages, "instructors": instr_pages}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    tmp.replace(OUT)
    write_index(out, OUT.parent)
    n_sections = sum(len(c["sections"]) for c in ordered)
    print(f"{len(ordered)} courses, {n_sections} sections, "
          f"{len(loaded_terms)} terms -> {OUT.relative_to(ROOT)} "
          f"({OUT.stat().st_size / 1e6:.1f} MB), {len(course_pages)} course and "
          f"{len(instr_pages)} instructor pages; {len(groups)} courses "
          f"listed under more than one code ({sum(map(len, groups))} codes)")


if __name__ == "__main__":
    main()
