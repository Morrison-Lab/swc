"""pages.py: the requisite links on a built course page."""

import json
import re

import pytest
from test_requisites import TWINS, build

from pages import write_pages


@pytest.fixture
def site(fixture_json, tmp_path):
    keys = ["MATH 204", "MATH 224", "MATH 225", "EECE 310", "EECE 346", "MATH 346",
            "EECE 360", "EECE 512", "EECE 501", "PHYS 163", "EECE 311"]
    courses = build(fixture_json("requisites.json"), keys, TWINS)
    write_pages({"terms": [{"code": "202720", "name": "Spring 2027"}], "methods": {},
                 "courses": list(courses.values())}, tmp_path)
    return tmp_path


def plain(html):
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def section(page, start, end):
    return plain(page.split(start, 1)[1].split(end, 1)[0])


def test_required_by_names_the_code_the_other_course_uses(site):
    page = (site / "course" / "MATH-346.html").read_text()
    assert section(page, "<h2>Required by (2)</h2>", "</p>") == "EECE 360 , EECE 512 (as EECE 346)"
    page = (site / "course" / "EECE-346.html").read_text()
    assert section(page, "<h2>Required by (2)</h2>", "</p>") == "EECE 360 , EECE 512"


def test_prerequisite_tree_shows_cross_listed_codes_once(site):
    page = (site / "course" / "EECE-360.html").read_text()
    tree = page.split("Prerequisite tree</summary>", 1)[1].split("</details>\n", 1)[0]
    assert tree.count('id="pre-EECE-346"') + tree.count('id="pre-MATH-346"') == 1
    assert "listed in full" not in tree.split("</small></p>", 1)[1]
    # The line above the tree still says what Banner says, both codes.
    assert "MATH 346 or EECE 346 or EECE 397E)" in section(page, "<h2>Prerequisites</h2>", "</p>")


def test_graph_carries_twins(site):
    graph = json.loads((site / "data" / "graph.json").read_text())
    title, slug, pre, post, twins = graph["MATH 346"]
    assert slug == "MATH-346" and set(twins) == {"MATH 346", "EECE 346"}
    assert post == ["EECE 360", "EECE 512"]
    assert len(graph["EECE 360"]) == 4
