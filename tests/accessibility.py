#!/usr/bin/env python3
"""Check the site for accessibility violations with axe-core, in every theme.

Builds a small site from made-up courses that use every kind of page element
(requisite trees, past terms, cross-listed courses, syllabi, a full section),
opens each kind of page in Chromium, and fails if axe-core reports anything.

    pip install playwright && playwright install chromium
    python3 tests/accessibility.py

accessibility.yml runs it on each pull request. It is not a pytest test, so
that the suite needs no browser.
"""

import functools
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
import build  # noqa: E402

AXE_URL = "https://cdn.jsdelivr.net/npm/axe-core@4.14.1/axe.min.js"
RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"]
THEMES = ["light", "offwhite", "parchment", "dark"]
TERMS = {"202440": "Fall 2024", "202540": "Fall 2025", "202640": "Fall 2026",
         "299940": "Fall 2999"}  # the last is always an upcoming term


def section(subj, num, title, crn, instr, enr=10, attrs=(), xlist=None):
    return {"subj": subj, "num": num, "title": title, "seq": "0", "crn": crn, "cred": [4, None],
            "type": "Lecture", "method": "F", "methodDesc": "Face to Face", "campus": "Main",
            "instr": instr, "mtg": [["MWF", "0900", "0950", "BH", "105"]], "enr": enr, "max": 30,
            "attrs": list(attrs), "xlist": xlist}


def needs(*nums):
    """Banner's prerequisite rows for all of these MATH courses."""
    return {"term": "202640", "co": [], "pre": [
        ["And" if i else "", "", "", "", "Mathematics", n, "Undergraduate", "C-", ""]
        for i, n in enumerate(nums)]}


def build_site(folder: Path) -> Path:
    raw = folder / "data" / "raw"
    (raw / "sections").mkdir(parents=True)
    names = {"101": "Algebra", "204": "Linear Algebra", "304": "More Linear Algebra",
             "341": "Statistics", "346": "Regression"}
    files = {
        "terms.json": [{"code": c, "description": n} for c, n in TERMS.items()],
        "attributes.json": {"QSR": "GUR: Quantitative and Symbolic Reasoning", "WP3": "Writing Proficiency 3"},
        "catalog.json": [
            {"subj": "MATH", "num": n, "title": t, "college": "Science", "dept": "Mathematics",
             "subjDesc": "Mathematics", "cred": [4, None], "short": f"A course on {t.lower()}."}
            for n, t in names.items()],
        "requisites.json": {"MATH 101": needs(), "MATH 204": needs("101"), "MATH 304": needs("204"),
                            "MATH 341": needs("101"), "MATH 346": needs("304", "341")},
        "profiles.json": [["Al Day", "https://example.edu/al"]],
    }
    for code in TERMS:
        files[f"sections/{code}.json"] = [
            section("MATH", n, t, f"{code[2:]}{i}", ["Day, Al"] if i % 2 else ["Poe, Bo", "Day, Al"],
                    enr=30 if i == 1 else 10, attrs=["QSR"] if i < 2 else ["WP3"])
            for i, (n, t) in enumerate(names.items())]
        files[f"sections/{code}.json"].append(  # MATH 341 under a second code
            section("DATA", "341", "Statistics", f"{code[2:]}9", ["Poe, Bo", "Day, Al"],
                    attrs=["WP3"], xlist="A1"))
        files[f"sections/{code}.json"][3]["xlist"] = "A1"
    for name, data in files.items():
        (raw / name).write_text(json.dumps(data))
    (folder / "data" / "syllabi.csv").write_text(
        "course,term,instructor,url,label\nMATH 346,202640,Al Day,https://example.edu/346.pdf,\n")
    shutil.copytree(ROOT / "site", folder / "site",
                    ignore=shutil.ignore_patterns("data", "course", "instructor"))
    build.ROOT, build.RAW, build.SITE = folder, raw, folder / "site"
    build.OUT = build.SITE / "data" / "courses.json"
    build.main()
    return build.SITE


def open_folds(page):
    page.evaluate("document.querySelectorAll('details').forEach((d) => { d.open = true; })")


VIEWS = [  # name, address, what to wait for, what to do then
    ("search", "index.html", ".course", None),
    ("an open course", "index.html#q=MATH+346&open=MATH+346", ".detail table", open_folds),
    ("the subject filter", "index.html", ".course", lambda p: p.click("#f-subj .ms-btn")),
    ("the theme menu", "index.html", ".course", lambda p: p.click(".theme-button")),
    ("a course page", "course/MATH-346.html", ".req-tree", open_folds),
    ("a course page with a long 'leads to' tree", "course/MATH-101.html", ".req-tree", open_folds),
    ("an instructor page", "instructor/day-al.html", "#sections button", open_folds),
    ("the instructor list", "instructor/index.html", "main a", None),
]


GRAPHS = ("a course page", "a course page with a long 'leads to' tree")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def check(base: str) -> list[str]:
    found = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        for theme in THEMES:
            # Without the animations a colour could be measured mid-change.
            context = browser.new_context(viewport={"width": 1100, "height": 900}, reduced_motion="reduce")
            context.add_init_script(f"localStorage.setItem('mln-theme', '{theme}')")
            for _ in range(3):  # a CDN error should not fail the check
                axe = context.request.get(AXE_URL)
                if axe.ok:
                    break
            else:
                sys.exit(f"{AXE_URL}: HTTP {axe.status}")
            for name, path, ready, act in VIEWS:
                page = context.new_page()
                page.on("pageerror", lambda e, name=name: found.append(f"{name}: script error: {e}"))
                page.goto(f"{base}/{path}")
                page.wait_for_selector(ready, state="attached")
                if page.evaluate("document.documentElement.dataset.theme") != theme:
                    sys.exit(f"{name} did not open in the {theme} theme")
                if act:
                    act(page)
                if name in GRAPHS:  # the prerequisite graph's library loads late
                    page.wait_for_selector("canvas", state="attached")
                page.evaluate(axe.text())
                result = page.evaluate("(tags) => axe.run(document, { runOnly: tags })", RULES)
                if not result["passes"]:
                    sys.exit(f"axe-core checked nothing in {name}")
                for v in result["violations"]:
                    node = v["nodes"][0]
                    found.append(f"{name} ({theme}): {v['id']}: {v['help']}, {len(v['nodes'])} times, such as\n"
                                 f"    {node['html'][:200]}\n    {v['helpUrl']}")
                page.close()
            context.close()
        browser.close()
    return found


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        site = build_site(Path(tmp))
        server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Quiet, directory=str(site)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        found = check(f"http://127.0.0.1:{server.server_port}")
        server.shutdown()
    print("\n".join(found))
    if found:
        sys.exit(f"{len(found)} accessibility problems")
    print(f"no violations in {len(VIEWS)} views and {len(THEMES)} themes")


if __name__ == "__main__":
    main()
