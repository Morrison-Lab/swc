"""requisites.py: Banner's rows to course links. The rows are real ones, copied
from data/raw/requisites.json into fixtures/requisites.json."""

import pytest
from conftest import make_course

import pages
from crosslist import link_courses
from requisites import add_requisites

NAMES = {
    "ANTH": "Anthropology", "ASTR": "Astronomy", "AHE": "Adult and Higher Ed",
    "CSCI": "Computer Science", "EECE": "Electrical & Computer Engineer",
    "HNRS": "Honors", "MATH": "Mathematics", "PHYS": "Physics",
}


def build(reqs, keys, descs=None):
    courses = {k: make_course(k, subj_desc=NAMES[k.split()[0]], desc=(descs or {}).get(k, ""))
               for k in keys}
    link_courses(courses)
    add_requisites(courses, reqs)
    return courses


def text(c):
    return pages.requisite_text(c["pre"], str)


@pytest.fixture
def reqs(fixture_json):
    return fixture_json("requisites.json")


# The catalog pairs MATH 346 and EECE 346 in their descriptions.
TWINS = {"MATH 346": "Also offered as EECE 346.", "EECE 346": "Also offered as MATH 346."}


def test_and_or_groups_tests_and_scores(reqs):
    c = build(reqs, ["CSCI 241", "CSCI 145", "MATH 124", "MATH 134", "MATH 157"])["CSCI 241"]
    assert text(c) == (
        "CSCI 145 and (MATH 124 or MATH 134 or MATH 157 or "
        "Calculus AB AP Exam (AP66), score 3 or Calculus BC AP Exam (AP68), score 3 or "
        "Calc AB Subscore AP Exm (AP69), score 3)")
    assert c["preTerm"] == "202620"


def test_only_unusual_minimum_grades_are_shown(reqs):
    courses = build(reqs, ["AHE 571", "AHE 501"])
    assert text(courses["AHE 571"]) == "AHE 501 (minimum grade C)"


def test_course_that_left_the_catalog_stays_as_text(reqs):
    c = build(reqs, ["ANTH 301", "ANTH 201", "HNRS 203"])["ANTH 301"]
    assert [t.get("id") or t["text"] for t in c["pre"]] == ["ANTH 201", "HNRS 203", "HNRS 253"]
    assert "id" not in c["pre"][2]
    assert text(c) == "ANTH 201 or (HNRS 203 or HNRS 253)"


def test_subject_name_shared_by_two_codes_stays_as_text(reqs):
    courses = {k: make_course(k, subj_desc="Astronomy") for k in ("ASTR 397", "ASTR 316", "AST 316")}
    link_courses(courses)
    add_requisites(courses, reqs)
    assert courses["ASTR 397"]["co"] == [{"text": "Astronomy 316"}]


def test_corequisites(reqs):
    courses = build(reqs, ["ASTR 397", "ASTR 316"])
    assert courses["ASTR 397"]["co"] == [{"id": "ASTR 316"}]
    assert courses["ASTR 397"]["pre"] == []
    assert courses["ASTR 316"]["requiredBy"] == []  # corequisites don't count


def test_pass_fail_clearance_has_no_score():
    row = ["", "", "Math Placement", "Y", "", "", "", "", ""]
    courses = build({"MATH 124": {"term": "202720", "pre": [row], "co": []}}, ["MATH 124"])
    assert text(courses["MATH 124"]) == "Math Placement"


def test_grouping_only_rows_keep_their_parentheses():
    rows = [["", "(", "", "", "", "", "", "", ""],
            ["", "", "", "", "Mathematics", "124", "", "C-", ""],
            ["Or", "", "", "", "Mathematics", "134", "", "C-", ""],
            ["", "", "", "", "", "", "", "", ")"]]
    courses = build({"MATH 125": {"term": "202720", "pre": rows, "co": []}},
                    ["MATH 124", "MATH 125", "MATH 134"])
    assert text(courses["MATH 125"]) == "(MATH 124 or MATH 134)"


def test_cross_listed_codes_share_required_by(reqs):
    """EECE 512 names only EECE 346; EECE 360 names both codes (#15)."""
    courses = build(reqs, ["MATH 346", "EECE 346", "EECE 360", "EECE 512"], TWINS)
    for key in ("MATH 346", "EECE 346"):
        assert set(courses[key]["twins"]) == {"MATH 346", "EECE 346"}
        assert courses[key]["requiredBy"] == ["EECE 360", "EECE 512"]
    assert courses["MATH 346"]["requiredAs"] == {"EECE 512": ["EECE 346"]}
    assert courses["EECE 346"]["requiredAs"] == {}


def test_codes_at_two_levels_keep_their_own_links(reqs):
    descs = {"MATH 442": "Also offered as MATH 542.", "MATH 542": "Also offered as MATH 442."}
    need = {"MATH 443": {"term": "202720", "co": [], "pre": [
        ["", "", "", "", "Mathematics", "442", "", "C-", ""]]}}
    courses = build(need, ["MATH 442", "MATH 542", "MATH 443"], descs)
    assert courses["MATH 542"]["same"] == ["MATH 442"]
    assert courses["MATH 542"]["requiredBy"] == []
    assert "twins" not in courses["MATH 442"]


def test_codes_that_require_each_other_are_not_twins():
    descs = {"CSCI 430": "Also offered as MATH 430.", "MATH 430": "Also offered as CSCI 430."}
    need = {"MATH 430": {"term": "202720", "co": [], "pre": [
        ["", "", "", "", "Computer Science", "430", "", "", ""]]}}
    courses = build(need, ["CSCI 430", "MATH 430"], descs)
    assert "twins" not in courses["CSCI 430"]
    assert courses["CSCI 430"]["requiredBy"] == ["MATH 430"]
