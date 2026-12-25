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


@pytest.fixture
def requisite_run(monkeypatch, tmp_path):
    """Runs scrape_requisites() over a catalog of MATH 1 to 4 plus MATH 9,
    last offered in 202640; returns the courses looked up, in order, and what
    is stored afterwards."""
    monkeypatch.setattr(scrape, "RAW", tmp_path)
    monkeypatch.setattr(scrape, "SECTIONS", tmp_path / "sections")
    scrape.dump_json(tmp_path / "sections" / "202640.json", [{"subj": "MATH", "num": "9"}])
    scrape.dump_json(tmp_path / "catalog.json", [{"subj": "MATH", "num": str(n)} for n in range(1, 5)])

    def run(reqs, failing=(), **kw):
        scrape.dump_json(tmp_path / "requisites.json", reqs)
        looked_up = []

        def requisites(self, term, subj, num):
            looked_up.append(f"{subj} {num} {term}")
            if num in failing:
                raise RuntimeError("no answer")
            return {"term": term, "pre": [["new"]], "co": []}
        monkeypatch.setattr(scrape.Banner, "requisites", requisites)
        monkeypatch.setattr(scrape.Banner, "select_term", lambda *a: None)
        args = SimpleNamespace(**{"delay": 0, "refresh_requisites": False,
                                  "max_requisites": None, "refresh_oldest": 0, **kw})
        scrape.scrape_requisites(args, [{"code": "202720"}])
        return looked_up, json.loads((tmp_path / "requisites.json").read_text())
    return run


def entry(term="202720", **days):
    return {"term": term, "pre": [["old"]], "co": [], **days}


def test_refresh_looks_up_missing_courses_then_the_oldest(requisite_run):
    looked_up, stored = requisite_run({
        "MATH 1": entry(fetched="2026-12-20"), "MATH 2": entry(fetched="2026-11-01"),
        "MATH 3": entry(), "MATH 9": entry("202640")}, refresh_oldest=2)
    # MATH 4 is missing. MATH 9 left the catalog, so its answer is final.
    assert looked_up == ["MATH 4 202720", "MATH 3 202720", "MATH 2 202720"]
    today = scrape.date.today().isoformat()
    assert stored["MATH 3"] == {"term": "202720", "pre": [["new"]], "co": [], "fetched": today}
    assert stored["MATH 1"] == entry(fetched="2026-12-20")


def test_a_failed_refresh_keeps_the_answer_and_waits_its_turn(requisite_run):
    first = {f"MATH {n}": entry() for n in (1, 2, 3, 4, 9)}
    looked_up, stored = requisite_run(first, failing={"1"}, refresh_oldest=1)
    assert looked_up == ["MATH 1 202720"]
    assert stored["MATH 1"] == entry(tried=scrape.date.today().isoformat())
    looked_up, _ = requisite_run(stored, failing={"1"}, refresh_oldest=1)
    assert looked_up == ["MATH 2 202720"]


def test_a_course_that_left_the_catalog_since_is_looked_up_once_more(requisite_run):
    done = {f"MATH {n}": entry(fetched="2026-12-20") for n in range(1, 5)}
    looked_up, stored = requisite_run({**done, "MATH 9": entry("202620")}, refresh_oldest=1)
    assert looked_up == ["MATH 9 202640"]
    looked_up, _ = requisite_run(stored, refresh_oldest=5)
    assert "MATH 9 202640" not in looked_up


def test_no_refresh_without_the_flag(requisite_run):
    looked_up, _ = requisite_run({f"MATH {n}": entry() for n in (1, 2, 3, 4, 9)})
    assert looked_up == []


def test_refreshing_stops_when_banner_is_down(requisite_run, monkeypatch):
    monkeypatch.setattr(scrape, "MAX_FAILURES", 2)
    first = {f"MATH {n}": entry() for n in (1, 2, 3, 4, 9)}
    looked_up, stored = requisite_run(first, failing={"1", "2", "3", "4"}, refresh_oldest=4)
    assert looked_up == ["MATH 1 202720", "MATH 2 202720"]
    assert stored["MATH 3"] == entry()


@pytest.mark.parametrize("emptied, kept", [(5, False), (6, True)])
def test_a_refresh_that_empties_most_courses_is_discarded(monkeypatch, tmp_path, emptied, kept):
    monkeypatch.setattr(scrape, "RAW", tmp_path)
    monkeypatch.setattr(scrape, "SECTIONS", tmp_path / "sections")
    scrape.dump_json(tmp_path / "catalog.json", [{"subj": "MATH", "num": str(n)} for n in range(10)])
    scrape.dump_json(tmp_path / "requisites.json", {f"MATH {n}": entry() for n in range(10)})
    monkeypatch.setattr(scrape.Banner, "select_term", lambda *a: None)
    monkeypatch.setattr(scrape.Banner, "requisites", lambda self, term, subj, num: {
        "term": term, "pre": [] if int(num) < emptied else [["new"]], "co": []})
    scrape.scrape_requisites(SimpleNamespace(delay=0, refresh_requisites=False, max_requisites=None,
                                             refresh_oldest=10), [{"code": "202720"}])
    stored = json.loads((tmp_path / "requisites.json").read_text())
    today = scrape.date.today().isoformat()
    if kept:
        assert all(r == entry(tried=today) for r in stored.values())
    else:
        assert [r["pre"] for r in stored.values()] == [[]] * 5 + [[["new"]]] * 5
