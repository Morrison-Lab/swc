"""scrape.py without the network.

The HTML and JSON here are written by hand in the shape scrape.py expects from
Banner; they are not saved responses. The people in them are invented.
"""

import json
from types import SimpleNamespace

import pytest

import scrape


def banner(monkeypatch, replies):
    """A Banner whose _req() returns `replies` in turn."""
    b = scrape.Banner(delay=0)
    queue = list(replies)
    monkeypatch.setattr(b, "_req", lambda *a, **kw: queue.pop(0))
    return b


PRE = """<section aria-labelledby="preReqs"><table><thead><tr><th>And/Or</th></tr></thead><tbody>
<tr><td></td><td></td><td></td><td></td><td>Electrical &amp; Computer Engineer</td>
<td>346</td><td>Undergraduate</td><td>C-</td><td></td></tr>
<tr><td>And</td><td>(</td><td></td><td></td><td>Mathematics</td>
<td>204</td><td>Undergraduate</td><td>C-</td><td>)</td></tr></tbody></table></section>"""
NO_CO = '<section aria-labelledby="coReqs">No corequisite information available.</section>'


def test_requisites_rows(monkeypatch):
    got = banner(monkeypatch, [PRE, NO_CO]).requisites("202720", "EECE", "512")
    assert got == {"term": "202720", "co": [], "pre": [
        ["", "", "", "", "Electrical & Computer Engineer", "346", "Undergraduate", "C-", ""],
        ["And", "(", "", "", "Mathematics", "204", "Undergraduate", "C-", ")"]]}


@pytest.mark.parametrize("pre, why", [
    ("<html>Your session has expired</html>", "unexpected requisites page"),
    ('<section aria-labelledby="preReqs"><table><div>new markup</div></table></section>',
     "could not read the prerequisites table"),
])
def test_requisites_refuses_a_page_it_cannot_read(monkeypatch, pre, why):
    """Neither may be stored as "no prerequisites"."""
    with pytest.raises(RuntimeError, match=why):
        banner(monkeypatch, [pre, NO_CO]).requisites("202720", "EECE", "512")


def test_paged_joins_pages_and_drops_repeats(monkeypatch):
    b = banner(monkeypatch, [
        {"success": True, "totalCount": 3, "data": [{"id": 1}, {"id": 2}]},
        {"success": True, "totalCount": 3, "data": [{"id": 3}]}])
    assert [d["id"] for d in b.paged("x", "202720", "id")] == [1, 2, 3]


@pytest.mark.parametrize("reply", [
    {"success": False, "totalCount": 0, "data": None},
    {"success": True, "totalCount": 3, "data": [{"id": 1}, {"id": 1}, {"id": 2}]},
])
def test_paged_refuses_an_incomplete_answer(monkeypatch, reply):
    with pytest.raises(RuntimeError):
        banner(monkeypatch, [reply]).paged("x", "202720", "id")


def raw_section(crn="12345"):
    return {
        "courseReferenceNumber": crn, "subject": "CSCI", "courseNumber": "145",
        "sequenceNumber": "0", "courseTitle": "Computer Programming &amp; Linear Data",
        "creditHourLow": 4, "creditHourHigh": None, "scheduleTypeDescription": "Lecture",
        "instructionalMethod": "F", "instructionalMethodDescription": "Face to Face",
        "campusDescription": "Main", "enrollment": 30, "maximumEnrollment": 32, "crossList": None,
        "faculty": [
            {"displayName": "O&#39;Example, Ada", "primaryIndicator": True,
             "bannerId": "W00000001", "emailAddress": "ada@example.edu"},
            {"displayName": "Assistant, Teaching", "primaryIndicator": False,
             "bannerId": "W00000002", "emailAddress": "ta@example.edu"}],
        "meetingsFaculty": [{"meetingTime": {
            "monday": True, "tuesday": False, "wednesday": True, "thursday": True, "friday": False,
            "beginTime": "1000", "endTime": "1050", "building": "CF", "room": "115"}}],
        "sectionAttributes": [{"code": "QSR", "description": "GUR: Quantitative &amp; Symbolic"}],
    }


def test_trim_section_keeps_only_the_instructor_of_record():
    attrs = {}
    got = scrape.trim_section(raw_section(), attrs)
    assert got["instr"] == ["O'Example, Ada"]
    assert got["title"] == "Computer Programming & Linear Data"
    assert got["mtg"] == [["MWR", "1000", "1050", "CF", "115"]]
    assert attrs == {"QSR": "GUR: Quantitative & Symbolic"}
    stored = json.dumps(got)
    for private in ("Assistant", "W0000", "@example.edu"):
        assert private not in stored


@pytest.fixture
def term_run(monkeypatch, tmp_path):
    """Runs scrape_terms() for one term over `old` sections on disk."""
    monkeypatch.setattr(scrape, "RAW", tmp_path)
    monkeypatch.setattr(scrape, "SECTIONS", tmp_path / "sections")
    path = tmp_path / "sections" / "202720.json"

    def run(old, new, allow_shrink=False):
        scrape.dump_json(path, [{"crn": str(i)} for i in range(old)])
        monkeypatch.setattr(scrape.Banner, "terms",
                            lambda self: [{"code": "202720", "description": "Spring 2027"}])
        monkeypatch.setattr(scrape.Banner, "select_term", lambda *a: None)
        monkeypatch.setattr(scrape.Banner, "paged",
                            lambda *a, **kw: [raw_section(str(i)) for i in range(new)])
        args = SimpleNamespace(delay=0, terms=None, all_terms=False, since="202710",
                               allow_shrink=allow_shrink)
        scrape.scrape_terms(args)
        return len(json.loads(path.read_text())), args.kept_old
    return run


def test_shrink_guard(term_run):
    assert term_run(old=10, new=4) == (10, ["202720"])  # over half gone: keep the old file
    assert term_run(old=10, new=5) == (5, [])
    assert term_run(old=10, new=4, allow_shrink=True) == (4, [])
    assert term_run(old=0, new=4) == (4, [])
