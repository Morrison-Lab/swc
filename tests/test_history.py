"""history.py: the section archive kept on the section-history release."""

import io
import json
import tarfile

import pytest

import history


def write_terms(folder, **terms):
    folder.mkdir(parents=True, exist_ok=True)
    for code, text in terms.items():
        (folder / f"{code[1:]}.json").write_text(text)
    return folder


def test_round_trip_restores_every_term(tmp_path):
    """An evicted cache (an empty folder) gets every term back."""
    old = write_terms(tmp_path / "old", t200510='[{"crn":"1"}]', t202640='[{"crn":"2"}]')
    archive = tmp_path / "sections.tar.gz"
    assert history.pack(archive, old) == ["200510", "202640"]
    new = tmp_path / "new"
    assert history.unpack(archive, new) == ["200510", "202640"]
    assert (new / "200510.json").read_text() == '[{"crn":"1"}]'


def test_unpack_keeps_what_the_cache_has(tmp_path):
    old = write_terms(tmp_path / "old", t202620="[1]", t202640="[1]")
    history.pack(tmp_path / "a.tar.gz", old)
    cache = write_terms(tmp_path / "cache", t202640="[1,2]")
    assert history.unpack(tmp_path / "a.tar.gz", cache) == ["202620"]
    assert (cache / "202640.json").read_text() == "[1,2]"


def test_same_terms_give_the_same_bytes(tmp_path, monkeypatch):
    terms = write_terms(tmp_path / "s", t202640="[]")
    history.pack(tmp_path / "a", terms)
    monkeypatch.setattr("time.time", lambda: 2_000_000_000)
    history.pack(tmp_path / "b", terms)
    assert (tmp_path / "a").read_bytes() == (tmp_path / "b").read_bytes()


def test_no_empty_archive(tmp_path):
    with pytest.raises(SystemExit, match="no terms"):
        history.pack(tmp_path / "a", tmp_path)


@pytest.mark.parametrize("name", ["../202640.json", "/tmp/202640.json", "notes.txt"])
def test_unpack_writes_only_term_files(tmp_path, name):
    archive = tmp_path / "a.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        info = tarfile.TarInfo(name)
        info.size = 2
        tar.addfile(info, io.BytesIO(b"[]"))
    with pytest.raises(SystemExit, match="unexpected entry"):
        history.unpack(archive, tmp_path / "out")
    assert not list((tmp_path / "out").iterdir())


@pytest.mark.parametrize("kind", [tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.DIRTYPE])
def test_unpack_refuses_a_link_or_folder_named_like_a_term(tmp_path, kind):
    archive = tmp_path / "a.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        info = tarfile.TarInfo("202640.json")
        info.type = kind
        info.linkname = "/etc/hostname" if kind != tarfile.DIRTYPE else ""
        tar.addfile(info)
    with pytest.raises(SystemExit, match="unexpected entry"):
        history.unpack(archive, tmp_path / "out")
    assert not list((tmp_path / "out").iterdir())


def test_unpack_refuses_a_term_that_is_not_a_list(tmp_path):
    history.pack(tmp_path / "a.tar.gz", write_terms(tmp_path / "s", t202640="{}"))
    with pytest.raises(SystemExit, match="not a list of sections"):
        history.unpack(tmp_path / "a.tar.gz", tmp_path / "out")
    assert not list((tmp_path / "out").iterdir())


def reqs(folder, **entries):
    """Write folder/requisites.json; each entry is given by the day it was fetched."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "requisites.json"
    path.write_text(json.dumps({k.replace("_", " "): {"term": "202720", "pre": [], "co": [], **v}
                                for k, v in entries.items()}))
    return path


def test_requisites_take_the_newer_copy_course_by_course(tmp_path):
    write_terms(tmp_path / "old" / "sections", t202640="[]")
    reqs(tmp_path / "old", MATH_1={"fetched": "2026-12-20"}, MATH_2={"fetched": "2026-12-01"},
         MATH_3={"fetched": "2026-12-01", "tried": "2026-12-22"}, MATH_4={}, MATH_5={"note": "saved"})
    history.pack(tmp_path / "a.tar.gz", tmp_path / "old" / "sections")
    seed = reqs(tmp_path / "new", MATH_1={}, MATH_2={"fetched": "2026-12-24"},
                MATH_3={"fetched": "2026-12-01"}, MATH_5={"note": "seed"})
    history.unpack(tmp_path / "a.tar.gz", tmp_path / "new" / "sections")
    got = json.loads(seed.read_text())
    assert got["MATH 1"]["fetched"] == "2026-12-20"  # the archive's: the seed has no date
    assert got["MATH 2"]["fetched"] == "2026-12-24"  # the seed's, refreshed by hand since
    assert got["MATH 3"]["tried"] == "2026-12-22"
    assert "MATH 4" in got  # only the archive has it
    assert got["MATH 5"]["note"] == "seed"  # neither has a date: git wins


@pytest.mark.parametrize("bad", [
    '[]', '{"pre": [], "co": []}', '{"term": "202720", "pre": []}',
    '{"term": "202720", "pre": ["x"], "co": []}',
    '{"term": "202720", "pre": [], "co": [], "fetched": "2999-01-01"}',
    '{"term": "202720", "pre": [], "co": [], "fetched": "soon"}',
])
def test_requisites_that_are_not_requisites_are_refused(tmp_path, bad):
    write_terms(tmp_path / "old" / "sections", t202640="[]")
    (tmp_path / "old" / "requisites.json").write_text(f'{{"MATH 1": {bad}}}')
    history.pack(tmp_path / "a.tar.gz", tmp_path / "old" / "sections")
    seed = reqs(tmp_path / "new", MATH_1={})
    before = seed.read_text()
    with pytest.raises(SystemExit, match="does not hold requisites"):
        history.unpack(tmp_path / "a.tar.gz", tmp_path / "new" / "sections")
    assert seed.read_text() == before


def test_an_archive_without_requisites_leaves_the_seed(tmp_path):
    history.pack(tmp_path / "a.tar.gz", write_terms(tmp_path / "old" / "sections", t202640="[]"))
    seed = reqs(tmp_path / "new", MATH_1={})
    before = seed.read_text()
    assert history.unpack(tmp_path / "a.tar.gz", tmp_path / "new" / "sections") == ["202640"]
    assert seed.read_text() == before
