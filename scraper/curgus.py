#!/usr/bin/env python3
"""Find Branko Ćurgus's past-course pages that data/syllabi.csv lacks.

https://faculty.curgus.wwu.edu/PastCourses.html lists one link per course and
term ("Fall 2025: Math 312"). This script reads that page, maps each link to a
Banner course and term code, and prints the rows that data/syllabi.csv does not
have yet. With --write it appends them to the CSV.

    python3 scraper/curgus.py            # list missing rows
    python3 scraper/curgus.py --write    # append them to data/syllabi.csv
    python3 scraper/curgus.py --file page.html   # read a saved copy of the page

A cloud session cannot verify the faculty site's TLS chain; see CLAUDE.md for
the CA-bundle fix (set REQUESTS_CA_BUNDLE). Never turn verification off.
"""
import argparse
import csv
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

import requests

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "data" / "syllabi.csv"
PAGE = "https://faculty.curgus.wwu.edu/PastCourses.html"
INSTRUCTOR = "Ćurgus, Branko"
SEASON_CODE = {"winter": "10", "spring": "20", "summer": "30", "fall": "40"}
TERM_RE = re.compile(r"\b(Winter|Spring|Summer|Fall)\s+(\d{4})\b", re.I)
COURSE_RE = re.compile(r"\b(?:Math|MATH)\s+(\d{3})(?:\s*/\s*\d{3})?")


class Links(HTMLParser):
    """Collect (term code, link text, absolute url) for each course link."""

    def __init__(self, base):
        super().__init__()
        self.base, self.term, self.href, self.text, self.out = base, None, None, [], []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href, self.text = dict(attrs).get("href"), []

    def handle_data(self, data):
        if self.href is not None:
            self.text.append(data)
            return
        m = TERM_RE.search(data)
        if m:
            self.term = f"{m[2]}{SEASON_CODE[m[1].lower()]}"

    def handle_endtag(self, tag):
        if tag == "a" and self.href is not None:
            text = " ".join("".join(self.text).split())
            if self.term and COURSE_RE.search(text):
                self.out.append((self.term, text, urljoin(self.base, self.href)))
            self.href = None


def parse(html, base=PAGE):
    """Rows (course, term, instructor, url, label) for every course link."""
    p = Links(base)
    p.feed(html)
    rows = []
    for term, text, url in p.out:
        m = COURSE_RE.search(text)
        # "Math 430/530" is one page for two levels; the build's cross-listing
        # ("Also offered as") already joins them, so keep the first number.
        rows.append((f"MATH {m[1]}", term, INSTRUCTOR, url, "Course website"))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--file", help="read this saved copy of the page instead of fetching it")
    ap.add_argument("--write", action="store_true", help="append missing rows to data/syllabi.csv")
    args = ap.parse_args()

    html = Path(args.file).read_text(encoding="utf-8") if args.file else \
        requests.get(PAGE, timeout=60).text
    found = parse(html)
    if not found:
        sys.exit("no course links found; has the page layout changed?")

    with CSV_PATH.open(newline="", encoding="utf-8-sig") as f:
        have = {(r["course"], r["url"]) for r in csv.DictReader(f)}
    missing = [r for r in found if (r[0], r[3]) not in have]
    print(f"{len(found)} links on the page, {len(missing)} missing from {CSV_PATH.name}")
    csv.writer(sys.stdout, lineterminator="\n").writerows(missing)
    if args.write and missing:
        with CSV_PATH.open("a", newline="", encoding="utf-8") as f:
            csv.writer(f, lineterminator="\n").writerows(missing)


if __name__ == "__main__":
    main()
