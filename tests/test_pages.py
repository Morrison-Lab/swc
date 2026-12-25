"""pages.py: the requisite links on a built course page."""

import json
import re

import pytest
from conftest import make_course
from test_requisites import TWINS, build

from crosslist import link_courses
from pages import write_pages
from requisites import add_requisites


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


@pytest.fixture
def uneven(tmp_path):
    """Twins with different prerequisites: ENRG 380 and ESCI 380 are one course,
    but ENRG 380, the code the pair is shown under, requires MATH 114 and
    ESCI 380 requires MATH 124. ESCI 482 requires ESCI 380 and MATH 499
    requires ENRG 380; ESCI 490 requires both of those."""
    def row(op, subject, num):
        return [op, "", "", "", subject, num, "", "C-", ""]

    def needs(*rows):
        return {"term": "202720", "co": [], "pre": [
            row("And" if i else "", *r) for i, r in enumerate(rows)]}
    reqs = {
        "ENRG 380": needs(("Mathematics", "114")),
        "ESCI 380": needs(("Mathematics", "124")),
        "ESCI 482": needs(("Environmental Sciences", "380")),
        "MATH 499": needs(("Energy", "380")),
        "ESCI 490": needs(("Environmental Sciences", "482"), ("Mathematics", "499")),
    }
    names = {"ENRG": "Energy", "ESCI": "Environmental Sciences", "MATH": "Mathematics"}
    descs = {"ENRG 380": "Also offered as ESCI 380.", "ESCI 380": "Also offered as ENRG 380."}
    keys = ["MATH 114", "MATH 124", "ENRG 380", "ESCI 380", "ESCI 482", "MATH 499", "ESCI 490"]
    courses = {k: make_course(k, title=k, subj_desc=names[k.split()[0]], desc=descs.get(k, ""))
               for k in keys}
    link_courses(courses)
    add_requisites(courses, reqs)
    write_pages({"terms": [], "methods": {}, "courses": list(courses.values())}, tmp_path)
    return tmp_path


def tree_of(site, slug, name):
    page = (site / "course" / f"{slug}.html").read_text()
    return page.split(f"<summary>{name}</summary>", 1)[1].split("<h2>", 1)[0]


def test_a_merged_entry_has_every_codes_prerequisites(uneven):
    """The merged entry unfolds to both codes' prerequisites and says whose
    each one is."""
    tree = tree_of(uneven, "ESCI-482", "Prerequisite tree")
    assert 'id="pre-MATH-114"' in tree and 'id="pre-MATH-124"' in tree
    assert "ENRG 380 requires MATH 114" in plain(tree)
    assert "ESCI 380 requires MATH 124" in plain(tree)


@pytest.mark.parametrize("slug, own, other", [
    ("ENRG-380", "MATH-114", "MATH-124"), ("ESCI-380", "MATH-124", "MATH-114")])
def test_a_courses_own_tree_has_only_its_own_prerequisites(uneven, slug, own, other):
    tree = tree_of(uneven, slug, "Prerequisite tree")
    assert f'id="pre-{own}"' in tree
    assert other not in tree


def test_what_it_leads_to_converges_across_codes(uneven):
    """Both branches from MATH 124 pass through one entry for the course."""
    tree = tree_of(uneven, "MATH-124", "What it leads to")
    assert tree.count('id="post-ENRG-380"') == 1
    assert "post-ESCI-380" not in tree
    assert "What MATH 124 leads to" not in plain(tree)  # the page's own course
    assert "What ENRG 380 leads to (2)" in plain(tree)


def test_no_link_sits_inside_a_summary(site):
    """A screen reader may not offer a link inside a summary, and a click on
    it would compete with the fold."""
    for path in (site / "course").glob("*.html"):
        for summary in re.findall(r"<summary>(.*?)</summary>", path.read_text(), re.S):
            assert "<a " not in summary, f"{path.name}: {summary}"


def test_graph_keeps_a_twin_with_no_links_of_its_own(tmp_path):
    """MATH 380 has no prerequisites and nothing requires it, but its twin
    does have one, so a graph that reaches the pair needs its entry."""
    courses = {k: make_course(k, title=k, subj_desc=k.split()[0], desc=d) for k, d in {
        "ENRG 124": "", "ENRG 380": "Also offered as MATH 380.",
        "MATH 380": "Also offered as ENRG 380."}.items()}
    link_courses(courses)
    add_requisites(courses, {"ENRG 380": {"term": "202720", "co": [], "pre": [
        ["", "", "", "", "ENRG", "124", "", "C-", ""]]}})
    write_pages({"terms": [], "methods": {}, "courses": list(courses.values())}, tmp_path)
    graph = json.loads((tmp_path / "data" / "graph.json").read_text())
    assert graph["MATH 380"][2:] == [[], [], ["ENRG 380", "MATH 380"]]


def test_a_course_page_says_when_its_requisites_were_checked(tmp_path):
    courses = {k: make_course(k, title=k, subj_desc="Mathematics") for k in ("MATH 1", "MATH 2")}
    link_courses(courses)
    add_requisites(courses, {"MATH 1": {"term": "202720", "pre": [], "co": [], "fetched": "2026-12-04"},
                             "MATH 2": {"term": "202720", "pre": [], "co": []}})
    write_pages({"terms": [{"code": "202720", "name": "Spring 2027"}], "methods": {},
                 "courses": list(courses.values())}, tmp_path)
    one, two = (plain((tmp_path / "course" / f"MATH-{n}.html").read_text()) for n in (1, 2))
    assert "From Banner's catalog for Spring 2027, checked December 4, 2026. Banner" in one
    assert "From Banner's catalog for Spring 2027. Banner" in two
