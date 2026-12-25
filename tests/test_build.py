"""build.py: matching instructors to profile pages, and checking syllabi.csv."""

import json
from collections import Counter

import pytest

import build
from profiles import NAME, roots


def match(taught, profiles):
    return build.match_profiles({k: Counter(v) for k, v in taught.items()}, profiles)


MATH = "https://mathematics.wwu.edu/people/"


def test_name_order_and_accents():
    got = match({"Noguchi, Kimihiro": {"MATH": 9}, "Ćurgus, Branko": {"MATH": 9}},
                [["Kimihiro Noguchi", MATH + "noguchk"], ["Branko Curgus", MATH + "curgus"]])
    assert got == {"Noguchi, Kimihiro": MATH + "noguchk", "Ćurgus, Branko": MATH + "curgus"}


def test_middle_initial():
    got = match({"Doe, Jane Q": {"MATH": 1}}, [["Jane Doe", MATH + "a"], ["John Doe", MATH + "b"]])
    assert got == {"Doe, Jane Q": MATH + "a"}


def test_department_page_beats_a_research_center():
    """Todd Morton has a page on both eece.wwu.edu and energy.wwu.edu."""
    got = match(
        {"Morton, Todd": {"EECE": 20}, "Doe, Jane": {"EECE": 5}},
        [["Todd Morton", "https://energy.wwu.edu/m"], ["Todd Morton", "https://eece.wwu.edu/morton"],
         ["Jane Doe", "https://eece.wwu.edu/doe"]])
    assert got["Morton, Todd"] == "https://eece.wwu.edu/morton"


def test_short_first_name_only_on_the_home_site_and_only_when_unique():
    cfpa = "https://cfpa.wwu.edu/people/"
    taught = {"Doe, Jane": {"MUS": 5}, "Fitzpatrick, Tim": {"MUS": 5}}
    jane = ["Jane Doe", cfpa + "doe"]
    tim = ["Timothy Fitzpatrick", cfpa + "fitz"]
    assert match(taught, [jane, tim])["Fitzpatrick, Tim"] == cfpa + "fitz"
    elsewhere = ["Timothy Fitzpatrick", "https://cbe.wwu.edu/people/fitz"]
    assert "Fitzpatrick, Tim" not in match(taught, [jane, elsewhere])
    two = ["Timon Fitzpatrick", cfpa + "other"]
    assert "Fitzpatrick, Tim" not in match(taught, [jane, tim, two])


def test_two_word_last_name_must_match_whole():
    got = match({"Van Example, Jo": {"MATH": 1}}, [["Jo Example", MATH + "x"]])
    assert got == {}


def test_profile_name_pattern_and_department_roots():
    assert NAME.match("Amy Anderson, PhD").group(1) == "Amy Anderson"
    assert not NAME.match("Directory")
    page = ('<a href="https://chss.wwu.edu/sociology">Sociology</a>'
            '<a href="https://www.wwu.edu/">WWU</a><a href="https://example.com/x">x</a>')
    assert roots(page) == ["https://chss.wwu.edu/", "https://chss.wwu.edu/sociology/"]


@pytest.fixture
def run_build(monkeypatch, tmp_path):
    """Runs build.main() on one course and the given syllabi.csv."""
    raw = tmp_path / "data" / "raw"
    raw.mkdir(parents=True)
    (raw / "terms.json").write_text('[{"code": "202640", "description": "Fall 2026"}]')
    (raw / "catalog.json").write_text(json.dumps([{
        "subj": "BIOL", "num": "204", "title": "Biology", "college": "", "dept": "",
        "subjDesc": "Biology", "cred": [4, None], "short": ""}]))
    monkeypatch.setattr(build, "ROOT", tmp_path)
    monkeypatch.setattr(build, "RAW", raw)
    monkeypatch.setattr(build, "SITE", tmp_path / "site")
    monkeypatch.setattr(build, "OUT", tmp_path / "site" / "data" / "courses.json")

    def run(rows, header="course,term,instructor,url,label"):
        (tmp_path / "data" / "syllabi.csv").write_text(f"{header}\n{rows}\n")
        build.main()
        return json.loads(build.OUT.read_text())["courses"]
    return run


def test_syllabus_row(run_build):
    [course] = run_build("biol  204,202640,,https://example.edu/s.pdf,")
    assert course["syllabi"] == [{"term": "202640", "instructor": "", "label": "",
                                  "url": "https://example.edu/s.pdf", "termName": "Fall 2026"}]


@pytest.mark.parametrize("row, why", [
    ("BIOL 204,Fall 2026,,https://example.edu/s.pdf,", "term must be empty or a Banner term code"),
    ("BIOL 204,202650,,https://example.edu/s.pdf,", "term must be empty or a Banner term code"),
    ("BIOL 204,202640,,javascript:alert(1),", "url must start with"),
    ("# a note,,,,", "comment lines are not allowed"),
])
def test_bad_syllabus_row_stops_the_build(run_build, row, why):
    with pytest.raises(SystemExit, match=why):
        run_build(row)


def test_wrong_syllabus_header_stops_the_build(run_build):
    with pytest.raises(SystemExit, match="header must be"):
        run_build("BIOL 204,202640,,https://example.edu/s.pdf,", header="course,term,who,url,label")
