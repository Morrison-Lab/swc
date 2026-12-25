"""profiles.py: reading a department site's people pages.

The pages are written by hand in the shape the department sites use; they are
not saved copies. The people in them are invented.
"""

import json
import sys

import pytest

import profiles

PAGES = {
    profiles.DIRECTORY: """
        <a href="https://math.wwu.edu/">Mathematics</a>
        <a href="https://old.wwu.edu/electrical">Electrical Engineering</a>""",
    "https://math.wwu.edu/": """
        <a href="/people">Faculty &amp; Staff</a>
        <a href="/faculty-awards">Faculty Awards</a>
        <a href="https://elsewhere.wwu.edu/people">People elsewhere</a>""",
    "https://math.wwu.edu/people": """
        <a href="/people/doe"><b>Jane Doe, PhD</b></a>
        <a href="/people/roe?from=list">Richard Q. Roe</a>
        <a href="/people">Directory</a>
        <a href="mailto:doe@example.edu">Jane Doe</a>
        <a href="https://example.com/x">Other Person</a>""",
    "https://math.wwu.edu/faculty-awards": '<a href="/people/not-listed">Award Winner</a>',
    "https://eece.wwu.edu/": '<a href="/people">People</a>',
    "https://eece.wwu.edu/people": '<a href="/morton">Sam Example</a>',
}
MOVED = {"https://old.wwu.edu/electrical/": "https://eece.wwu.edu/"}


@pytest.fixture
def run(monkeypatch, tmp_path):
    out = tmp_path / "profiles.json"

    def get(self, url):
        url = MOVED.get(url, url)
        return (url, PAGES[url]) if url in PAGES else ("", "")
    monkeypatch.setattr(profiles.Site, "get", get)
    monkeypatch.setattr(profiles, "OUT", out)
    monkeypatch.setattr(sys, "argv", ["profiles.py"])

    def go():
        profiles.main()
        return json.loads(out.read_text())
    go.out = out
    return go


def test_names_and_links_from_people_pages(run):
    """Follows people pages on the department's own host, and a department that
    moved to a new site; skips award pages, mail links and other hosts."""
    assert run() == [
        ["Jane Doe", "https://math.wwu.edu/people/doe"],
        ["Richard Q. Roe", "https://math.wwu.edu/people/roe"],
        ["Sam Example", "https://eece.wwu.edu/morton"]]


def test_a_large_drop_keeps_the_old_file(run):
    old = [[f"Person {i}", f"https://math.wwu.edu/{i}"] for i in range(8)]
    run.out.write_text(json.dumps(old))
    with pytest.raises(SystemExit, match="keeping the old file"):
        run()
    assert json.loads(run.out.read_text()) == old
