"""history.py: the section archive kept on the section-history release."""

import io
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
