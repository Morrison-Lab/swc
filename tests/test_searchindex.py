"""searchindex.py: the smaller files the search page downloads."""

import json

import pytest

import build
from searchindex import runs, write_index


def section(term, instr, crn, attrs=(), method="F"):
    return {"term": term, "instr": instr, "attrs": list(attrs), "method": method, "crn": crn,
            "mtg": [["MWF", "0900", "0950", "BH", "105"]], "enr": 1, "max": 2}


def test_runs_keep_whole_combinations():
    """Filters must hold for one section, so an attribute of one section and
    the instructor of another must not end up together."""
    a = section("202640", ["A"], "1", attrs=["QSR"])
    b = section("202640", ["B"], "2", method="O")
    got = runs([a, b, {**a, "crn": "3"}])
    assert got == [{"term": "202640", "instr": ["A"], "attrs": ["QSR"], "method": "F"},
                   {"term": "202640", "instr": ["B"], "attrs": [], "method": "O"}]


@pytest.mark.parametrize("change", [
    {"term": "202710"}, {"instr": ["B"]}, {"attrs": ["WP3"]}, {"method": "O"}])
def test_sections_that_differ_in_any_filter_stay_apart(change):
    a = section("202640", ["A"], "1", attrs=["QSR"])
    assert len(runs([a, {**a, **change}])) == 2


def test_nothing_is_lost_between_the_two_files(tmp_path):
    course = {"id": "A/HI 201", "subj": "A/HI", "num": "201", "title": "Art",
              "sections": [section("202640", ["A"], "1")], "pre": [], "preTerm": "202640",
              "co": [], "requiredBy": []}
    other = {**course, "id": "A-HI 201", "subj": "A-HI"}  # the same file name but for the number
    (tmp_path / "detail").mkdir()
    (tmp_path / "detail" / "gone.json").write_text("{}")
    write_index({"terms": [], "profiles": {"A": "x"}, "courses": [course, other]}, tmp_path)
    index = json.loads((tmp_path / "search.json").read_text())
    assert "profiles" not in index
    assert len(list((tmp_path / "detail").iterdir())) == 2
    for want, light in zip([course, other], index["courses"]):
        assert "sections" not in light
        detail = json.loads((tmp_path / "detail" / f"{index['details'][want['subj']]}.json").read_text())
        assert light.pop("runs") == runs(want["sections"])
        assert {**light, **detail[want["id"]]} == want


def test_the_build_writes_them(run_build):
    run_build("BIOL 204,,,https://example.edu/s.pdf,")
    folder = build.OUT.parent
    index = json.loads((folder / "search.json").read_text())
    assert [c["id"] for c in index["courses"]] == ["BIOL 204"]
    assert (folder / "detail" / f"{index['details']['BIOL']}.json").exists()
