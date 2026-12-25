#!/usr/bin/env python3
"""Download WWU course offerings and catalog data from Banner "Browse Classes".

WWU retired its TimeTable/ClassFinder on 2025-10-07; the public replacement is
the Ellucian Banner 9 Student Registration self-service app, which exposes
JSON endpoints that need no login. This script pulls:

* every section of each term from --since onward (Banner lists terms back
  to Fall 2002), trimmed to the fields the explorer uses, into
  data/raw/sections/<term>.json;
* the course catalog for the newest term into data/raw/catalog.json;
* full course descriptions into data/raw/descriptions.json;
* each course's catalog prerequisites and corequisites into
  data/raw/requisites.json, as of the newest term for courses in the catalog
  and of the last term offered for courses that have left it.

Banner's public search returns no student records beyond section-level
enrollment counts. Only each section's primary instructor (instructor of
record) is kept, by display name; secondary instructors (often graduate TAs),
e-mail addresses and Banner IDs are dropped. A graduate student who is the
instructor of record still appears, as on WWU's own Browse Classes.

Usage:
    python3 scraper/scrape.py                # the last 15 calendar years onward + catalog
    python3 scraper/scrape.py --since 200510 # Winter 2005 onward
    python3 scraper/scrape.py --all-terms    # every term back to 2002
    python3 scraper/scrape.py --terms 202640 202620

Term codes are YYYY plus 10 (Winter), 20 (Spring), 30 (Summer), 40 (Fall).
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
from datetime import date
from pathlib import Path

import requests

BASE = "https://registration.banner.wwu.edu/StudentRegistrationSsb/ssb"
ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
SECTIONS = RAW / "sections"
PAGE = 500
USER_AGENT = (
    "wwu-course-explorer/0.1 (+https://github.com/Morrison-Lab/swc; "
    "rate-limited)"
)
# Of the terms in range, the newest RECENT_TERMS are re-downloaded on every
# run (enrollment and instructors still change); older ones already on disk
# are treated as final.
RECENT_TERMS = 6
# By default the site covers this many calendar years before the current one,
# from Winter, plus every term since.
HISTORY_YEARS = 15


class Banner:
    """A Banner SSB session bound to one search mode and term."""

    def __init__(self, delay: float):
        self.delay = delay
        self.s = requests.Session()
        self.s.headers["User-Agent"] = USER_AGENT

    def _req(self, method: str, path: str, as_json: bool = False, **kw):
        """Send a request, retrying server errors and unparseable JSON."""
        for attempt in range(5):
            try:
                r = self.s.request(method, f"{BASE}/{path}", timeout=90, **kw)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise requests.HTTPError(f"HTTP {r.status_code}")
                if 400 <= r.status_code < 500:
                    # A client error won't fix itself; fail now, not after
                    # minutes of backoff.
                    raise RuntimeError(f"{path}: HTTP {r.status_code}")
                r.raise_for_status()
                body = r.json() if as_json else r.text
                time.sleep(self.delay)
                return body
            except (requests.RequestException, ValueError) as e:
                wait = 2 ** (attempt + 1)
                print(f"  retry {path} in {wait}s: {e}", file=sys.stderr)
                time.sleep(wait)
        raise RuntimeError(f"giving up on {path}")

    def terms(self) -> list[dict]:
        terms = self._req("GET", "classSearch/getTerms", as_json=True,
                          params={"searchTerm": "", "offset": 1, "max": 1000})
        return sorted(terms, key=lambda t: t["code"], reverse=True)

    def select_term(self, term: str, mode: str) -> None:
        self._req("POST", f"term/search?mode={mode}", data={"term": term})

    def paged(self, path: str, term: str, key: str) -> list[dict]:
        """Fetch every page of a search, de-duplicated on `key`.

        Raises if Banner reports failure or the rows don't add up to its
        totalCount, so a bad response never replaces good data on disk.
        """
        rows: dict[str, dict] = {}
        offset, total = 0, None
        while total is None or offset < total:
            r = self._req("GET", path, as_json=True, params={
                "txt_term": term, "pageOffset": offset, "pageMaxSize": PAGE,
                "sortColumn": "subjectDescription", "sortDirection": "asc",
            })
            if r.get("success") is False:
                raise RuntimeError(f"{path} {term}: Banner reported failure")
            total = r.get("totalCount") or 0
            data = r.get("data") or []
            if not data:
                break
            for d in data:
                rows[str(d.get(key))] = d
            offset += len(data)
        if len(rows) != total:
            raise RuntimeError(f"{path} {term}: got {len(rows)} unique rows, "
                               f"Banner reported {total}")
        return list(rows.values())

    def description(self, term: str, subj: str, num: str) -> str:
        text = self._req("POST", "courseSearchResults/getCourseDescription",
                         data={"term": term, "subjectCode": subj,
                               "courseNumber": num})
        return clean_html(text)

    def requisites(self, term: str, subj: str, num: str) -> dict:
        """A course's catalog prerequisite and corequisite rows.

        Prerequisite rows are [and/or, "(", test, score, subject, number,
        level, grade, ")"], in Banner's order; corequisite rows are
        [subject, number, title]. Subjects are Banner's names ("Computer
        Science"), not codes.
        """
        data = {"term": term, "subjectCode": subj, "courseNumber": num}
        pre = self._req("POST", "courseSearchResults/getPrerequisites", data=data)
        co = self._req("POST", "courseSearchResults/getCorequisites", data=data)
        # An unexpected page (a lost session, an error page) would otherwise
        # read as "no requisites".
        if 'aria-labelledby="preReqs"' not in pre or 'aria-labelledby="coReqs"' not in co:
            raise RuntimeError("unexpected requisites page")
        rows = {"pre": table_rows(pre), "co": table_rows(co)}
        # A table whose rows no longer parse (changed markup) must not be
        # stored as "none".
        for k, text in (("pre", pre), ("co", co)):
            if "<table" in text and not rows[k]:
                raise RuntimeError(f"could not read the {k}requisites table")
        return {"term": term, **rows}


def table_rows(text: str) -> list[list[str]]:
    """The <td> text of each body row of every table in `text`."""
    rows = []
    for body in re.findall(r"<tbody[^>]*>(.*?)</tbody>", text, re.S):
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S):
            cells = [clean_html(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
            if any(cells):
                rows.append(cells)
    return rows


def clean_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def days(mt: dict) -> str:
    names = [("monday", "M"), ("tuesday", "T"), ("wednesday", "W"),
             ("thursday", "R"), ("friday", "F"), ("saturday", "S"),
             ("sunday", "U")]
    return "".join(code for key, code in names if mt.get(key))


def trim_section(d: dict, attr_names: dict) -> dict:
    # Only the primary instructor (instructor of record) is kept. Banner also
    # lists secondary instructors, who are often graduate teaching
    # assistants, so they are dropped (see AGENTS.md).
    faculty = [f for f in d.get("faculty") or [] if f.get("primaryIndicator")]
    meetings = []
    for m in d.get("meetingsFaculty") or []:
        mt = m.get("meetingTime") or {}
        meetings.append([days(mt), mt.get("beginTime"), mt.get("endTime"),
                         mt.get("building"), mt.get("room")])
    attrs = []
    for a in d.get("sectionAttributes") or []:
        attr_names[a["code"]] = html.unescape(a.get("description") or "")
        attrs.append(a["code"])
    return {
        "crn": d.get("courseReferenceNumber"),
        "subj": d.get("subject"),
        "num": d.get("courseNumber"),
        "seq": d.get("sequenceNumber"),
        "title": html.unescape(d.get("courseTitle") or ""),
        "cred": [d.get("creditHourLow"), d.get("creditHourHigh")],
        "type": d.get("scheduleTypeDescription"),
        "method": d.get("instructionalMethod"),
        "methodDesc": d.get("instructionalMethodDescription"),
        "campus": d.get("campusDescription"),
        "enr": d.get("enrollment"),
        "max": d.get("maximumEnrollment"),
        "xlist": d.get("crossList"),
        "instr": [html.unescape(f["displayName"]) for f in faculty
                  if f.get("displayName")],
        "mtg": meetings,
        "attrs": attrs,
    }


def load_json(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def dump_json(path: Path, obj) -> None:
    """Write JSON atomically, so an interrupted run leaves the old file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"),
                              sort_keys=False) + "\n")
    tmp.replace(path)


def scrape_terms(args) -> list[dict]:
    terms = Banner(args.delay).terms()
    for t in terms:
        t["description"] = html.unescape(t["description"])
    dump_json(RAW / "terms.json", terms)
    codes = [t["code"] for t in terms]
    if args.terms:
        wanted = args.terms
    else:
        in_range = [c for c in codes if args.all_terms or c >= args.since]
        have = {p.stem for p in SECTIONS.glob("*.json")}
        wanted = in_range[:RECENT_TERMS] + [c for c in in_range if c not in have]
    attr_path = RAW / "attributes.json"
    attr_names = load_json(attr_path, {})
    kept_old = []
    for code in dict.fromkeys(wanted):
        b = Banner(args.delay)
        b.select_term(code, "search")
        rows = b.paged("searchResults/searchResults", code,
                       key="courseReferenceNumber")
        sections = [trim_section(d, attr_names) for d in rows]
        sections.sort(key=lambda s: (s["subj"], s["num"], s["seq"] or ""))
        path = SECTIONS / f"{code}.json"
        old = len(load_json(path, []))
        if old and len(sections) < old // 2 and not args.allow_shrink:
            # Sections get cancelled, but losing over half of a term at once
            # more likely means a bad response than a schedule change.
            print(f"{code}: {len(sections)} sections, down from {old}; "
                  "keeping the old file", file=sys.stderr)
            kept_old.append(code)
            continue
        dump_json(path, sections)
        print(f"{code}: {len(sections)} sections", file=sys.stderr)
    dump_json(attr_path, dict(sorted(attr_names.items())))
    args.kept_old = kept_old
    return terms


def scrape_catalog(args, terms: list[dict]) -> None:
    term = terms[0]["code"]
    b = Banner(args.delay)
    b.select_term(term, "courseSearch")
    rows = b.paged("courseSearchResults/courseSearchResults", term, key="id")
    catalog = [{
        "subj": d["subject"],
        "num": d["courseNumber"],
        "title": html.unescape(d.get("courseTitle") or ""),
        "college": d.get("college"),
        "dept": d.get("department"),
        "subjDesc": html.unescape(d.get("subjectDescription") or ""),
        "cred": [d.get("creditHourLow"), d.get("creditHourHigh")],
        "termStart": d.get("termStart"),
        "termEnd": d.get("termEnd"),
        "short": html.unescape(d.get("courseDescription") or ""),
    } for d in rows]
    catalog.sort(key=lambda c: (c["subj"], c["num"]))
    old = len(load_json(RAW / "catalog.json", []))
    if old and len(catalog) < old // 2 and not args.allow_shrink:
        sys.exit(f"catalog: {len(catalog)} courses, down from {old}; keeping "
                 "the old file (rerun with --allow-shrink if it is real)")
    dump_json(RAW / "catalog.json", catalog)
    print(f"catalog {term}: {len(catalog)} courses", file=sys.stderr)

    desc_path = RAW / "descriptions.json"
    descs = load_json(desc_path, {})
    todo = [c for c in catalog
            if args.refresh_descriptions or f"{c['subj']} {c['num']}" not in descs]
    if args.max_descriptions is not None:
        todo = todo[:args.max_descriptions]
    for i, c in enumerate(todo, 1):
        key = f"{c['subj']} {c['num']}"
        try:
            descs[key] = b.description(term, c["subj"], c["num"])
        except RuntimeError as e:
            print(f"  {key}: {e}", file=sys.stderr)
        if i % 200 == 0:
            dump_json(desc_path, dict(sorted(descs.items())))
            print(f"  descriptions {i}/{len(todo)}", file=sys.stderr)
    dump_json(desc_path, dict(sorted(descs.items())))


MAX_FAILURES = 5  # in a row, before scrape_requisites() stops looking up courses again


def scrape_requisites(args, terms: list[dict]) -> None:
    """Fetch prerequisites and corequisites for courses that lack them, then
    look up again the `--refresh-oldest` courses checked longest ago.

    Courses in the catalog are looked up in the newest term, as the catalog
    is; courses that have left it, in the last term they were offered, since
    Banner may list none for them now. That term's answer no longer changes,
    so only catalog courses, and any whose term moved on, are looked up again.

    Each entry's "fetched" is the day Banner gave it. A lookup that fails
    keeps the old entry and records the day as "tried", so a course that
    always fails cannot hold up the others. The second lookups stop after
    MAX_FAILURES failures in a row, because Banner is then likely down and
    each failure takes a minute of retries. They are discarded if over half of
    the courses that had requisites now have none, since that more likely
    means a changed page than a changed catalog.
    """
    when = {}  # course -> term to look it up in
    for path in sorted(SECTIONS.glob("*.json")):  # oldest first
        for s in load_json(path, []):
            when[f"{s['subj']} {s['num']}"] = path.stem
    newest = terms[0]["code"]
    for c in load_json(RAW / "catalog.json", []):
        when[f"{c['subj']} {c['num']}"] = newest
    req_path = RAW / "requisites.json"
    reqs = load_json(req_path, {})
    # Newest term first, so new catalog courses come before old ones that
    # keep failing, within --max-requisites.
    todo = sorted(((t, k) for k, t in when.items()
                   if args.refresh_requisites or k not in reqs), reverse=True)
    if args.max_requisites is not None:
        todo = todo[:args.max_requisites]
    if args.refresh_oldest and not args.refresh_requisites:
        again = [k for k, t in when.items()
                 if k in reqs and (t == newest or t != reqs[k].get("term"))]
        again.sort(key=lambda k: (max(reqs[k].get("fetched", ""), reqs[k].get("tried", "")), k))
        todo += [(when[k], k) for k in again[:args.refresh_oldest]]
    old = {}  # the entries looked up again, as they were
    failures = 0
    today = date.today().isoformat()
    b, selected = Banner(args.delay), None
    for i, (term, key) in enumerate(todo, 1):
        subj, num = key.rsplit(" ", 1)  # some subjects have spaces ("I T")
        if key in reqs and failures >= MAX_FAILURES:
            print(f"::warning::{failures} requisite lookups failed in a row; "
                  f"left {len(todo) - i + 1} for another run")
            break
        try:
            if term != selected:
                b.select_term(term, "courseSearch")
                selected = term
            new = {**b.requisites(term, subj, num), "fetched": today}
            if key in reqs:
                old[key] = reqs[key]
            reqs[key] = new
            failures = 0
        except RuntimeError as e:
            failures += 1
            print(f"  {key}: {e}", file=sys.stderr)
            if key in reqs:
                reqs[key]["tried"] = today
            selected = None  # in case the session was lost; select again
        if i % 200 == 0:
            dump_json(req_path, dict(sorted(reqs.items())))
            print(f"  requisites {i}/{len(todo)}", file=sys.stderr)
    had = [k for k, r in old.items() if r["pre"] or r["co"]]
    lost = [k for k in had if not (reqs[k]["pre"] or reqs[k]["co"])]
    if len(had) >= 10 and len(lost) > len(had) / 2:
        print(f"::warning::{len(lost)} of {len(had)} courses with requisites came back with none; "
              "kept the old ones. Check that the scraper still reads Banner's page.")
        reqs.update({k: {**r, "tried": today} for k, r in old.items()})
    dump_json(req_path, dict(sorted(reqs.items())))


def term_code(value: str) -> str:
    if not re.fullmatch(r"\d{4}[1-4]0", value):
        raise argparse.ArgumentTypeError(
            f"{value!r} is not a term code like 202640")
    return value


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--terms", nargs="+", type=term_code, help="term codes to (re)download")
    p.add_argument("--since", type=term_code,
                   default=f"{date.today().year - HISTORY_YEARS}10",
                   help=f"first term code to download (default: Winter "
                        f"{HISTORY_YEARS} years before this calendar year)")
    p.add_argument("--all-terms", action="store_true",
                   help="download every term Banner lists, ignoring --since")
    p.add_argument("--allow-shrink", action="store_true",
                   help="accept a term losing over half its sections")
    p.add_argument("--skip-sections", action="store_true")
    p.add_argument("--skip-catalog", action="store_true")
    p.add_argument("--refresh-descriptions", action="store_true")
    p.add_argument("--max-descriptions", type=int)
    p.add_argument("--refresh-requisites", action="store_true",
                   help="re-download every course's prerequisites and corequisites")
    p.add_argument("--max-requisites", type=int,
                   help="look up at most this many courses that have none yet")
    p.add_argument("--refresh-oldest", type=int, default=0, metavar="N",
                   help="also look up again the N courses whose requisites were checked longest ago")
    p.add_argument("--delay", type=float, default=0.3,
                   help="seconds to wait between requests (default 0.3)")
    args = p.parse_args()
    if args.skip_sections:
        terms = Banner(args.delay).terms()
    else:
        terms = scrape_terms(args)
    if not args.skip_catalog:
        scrape_catalog(args, terms)
        scrape_requisites(args, terms)
    # Fail only after everything else is saved, so one suspicious term doesn't
    # block the rest of the refresh.
    if getattr(args, "kept_old", None):
        sys.exit(f"kept old data for {', '.join(args.kept_old)} after a large "
                 "drop in sections; rerun with --allow-shrink if it is real")


if __name__ == "__main__":
    main()
