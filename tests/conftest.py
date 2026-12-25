"""Shared helpers: the scraper modules on the path, and small course records."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))


def make_course(key, title="A Course", subj_desc="", sections=(), desc="", level=None):
    """A course record in the shape build.py gives link_courses()."""
    subj, num = key.rsplit(" ", 1)
    return {
        "id": key, "subj": subj, "num": num, "title": title,
        "level": int(num[0]) * 100 if level is None else level,
        "subjDesc": subj_desc, "dept": "", "college": "", "cred": "4", "desc": desc,
        "attrs": [], "offered": sorted({s["term"] for s in sections}),
        "sections": list(sections), "syllabi": [],
    }


def make_section(term, instr=(), mtg=(), xlist=None, title=""):
    return {"term": term, "seq": "0", "crn": "1", "title": title, "type": "Lecture",
            "method": "", "campus": "", "instr": list(instr), "mtg": [list(m) for m in mtg],
            "enr": 10, "max": 20, "attrs": [], "xlist": xlist}


@pytest.fixture
def fixture_json():
    return lambda name: json.loads((ROOT / "tests" / "fixtures" / name).read_text())
