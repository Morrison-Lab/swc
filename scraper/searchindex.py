"""Split the explorer's data into what a search needs and what an open course shows.

courses.json holds everything, and most of it is section details that the
search page shows only for a course someone opens. So the page (site/app.js)
downloads search.json first, and one file from detail/ per subject opened.
courses.json is still published, for anyone who wants all the data at once.
"""

from __future__ import annotations

import json
import shutil
from collections import defaultdict
from pathlib import Path

from pages import unique_slugs

# Shown only in an open course.
DETAIL = ("sections", "pre", "preTerm", "co", "requiredBy", "requiredAs")


def runs(sections: list[dict]) -> list[dict]:
    """Each distinct combination of what the search page filters by and shows
    in a closed course, in the sections' order. Combinations stay whole
    because the filters must all hold for the same section."""
    out = {}
    for s in sections:
        key = (s["term"], tuple(s["instr"]), tuple(s["attrs"]), s["method"])
        out.setdefault(key, {k: s[k] for k in ("term", "instr", "attrs", "method")})
    return list(out.values())


def write_index(data: dict, folder: Path) -> None:
    """Write folder/search.json and folder/detail/<subject>.json from the data
    build.py writes to courses.json."""
    by_subject = defaultdict(dict)
    courses = []
    for c in data["courses"]:
        by_subject[c["subj"]][c["id"]] = {k: c[k] for k in DETAIL if k in c}
        courses.append({**{k: v for k, v in c.items() if k not in DETAIL},
                        "runs": runs(c["sections"])})
    files = unique_slugs(by_subject, lower=True)
    shutil.rmtree(folder / "detail", ignore_errors=True)  # no files for subjects now gone
    (folder / "detail").mkdir(parents=True)
    for subj, details in by_subject.items():
        dump(details, folder / "detail" / f"{files[subj]}.json")
    index = {k: v for k, v in data.items() if k != "profiles"}  # only pages.py uses profiles
    dump({**index, "courses": courses, "details": files}, folder / "search.json")


def dump(data, path: Path) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
