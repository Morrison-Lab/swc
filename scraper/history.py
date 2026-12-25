#!/usr/bin/env python3
"""Pack and unpack what the daily run downloads: the section history
(data/raw/sections) and the requisites (data/raw/requisites.json).

The Actions cache that carries downloaded terms between runs is dropped after
7 days without use, so course-explorer.yml also keeps them in one archive on
the "section-history" GitHub release. Before a run downloads anything, it
unpacks the newest archive over the cache, and afterwards it packs a new one.

Unpacking adds only the terms that are missing: a term already on disk came
from the cache, which is normally at least as new as the archive, and
scrape.py downloads the newest terms again either way.

requisites.json is committed as a seed, and each run looks some courses up
again. Unpacking takes, course by course, whichever of the two copies Banner
gave more recently, so neither the refreshed entries nor a newer seed is lost.

Usage:
    python3 scraper/history.py unpack sections.tar.gz
    python3 scraper/history.py pack sections.tar.gz
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import re
import sys
import tarfile
from datetime import date, timedelta
from pathlib import Path

SECTIONS = Path(__file__).resolve().parent.parent / "data" / "raw" / "sections"
REQUISITES = "requisites.json"  # beside the sections folder
TERM_FILE = re.compile(r"\d{4}[1-4]0\.json")


def pack(archive: Path, sections: Path = SECTIONS) -> list[str]:
    """Write every term to `archive`; returns the term codes.

    Names, order, times and owners are fixed, so the same terms always give
    the same bytes.
    """
    terms = sorted(p for p in sections.glob("*.json") if TERM_FILE.fullmatch(p.name))
    if not terms:
        sys.exit(f"no terms in {sections}; not writing an empty archive")
    reqs = sections.parent / REQUISITES
    files = terms + ([reqs] if reqs.exists() else [])
    with (archive.open("wb") as raw,
          gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz,
          tarfile.open(fileobj=gz, mode="w") as tar):
        for p in files:
            data = p.read_bytes()
            info = tarfile.TarInfo(p.name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return [p.stem for p in terms]


def is_requisites(r) -> bool:
    """Whether `r` has the shape scrape_requisites() writes."""
    return (isinstance(r, dict) and TERM_FILE.fullmatch(f"{r.get('term')}.json") is not None
            and all(isinstance(r.get(k), list) and
                    all(isinstance(row, list) and all(isinstance(c, str) for c in row) for row in r[k])
                    for k in ("pre", "co"))
            and all(is_past_day(r[k]) for k in ("fetched", "tried") if k in r))


def is_past_day(value) -> bool:
    """A day after tomorrow would beat every later refresh. (Tomorrow is
    allowed, for a computer in another time zone.)"""
    try:
        return date.fromisoformat(value) <= date.today() + timedelta(days=1)
    except (TypeError, ValueError):
        return False


def merge_requisites(data: bytes, path: Path, source: str) -> int:
    """Put the entries of `data` that are newer than those in `path`, or
    missing from it, into `path`; returns how many."""
    saved = json.loads(data)
    if not (isinstance(saved, dict) and all(map(is_requisites, saved.values()))):
        sys.exit(f"{source}: {REQUISITES} does not hold requisites")
    here = json.loads(path.read_text()) if path.exists() else {}

    def checked(r: dict) -> tuple[str, str]:
        return r.get("fetched", ""), r.get("tried", "")

    newer = {k: r for k, r in saved.items() if k not in here or checked(r) > checked(here[k])}
    if newer:
        write(path, (json.dumps(dict(sorted({**here, **newer}.items())), ensure_ascii=False,
                                separators=(",", ":")) + "\n").encode())
    return len(newer)


def write(path: Path, data: bytes) -> None:
    """Write atomically, so an interrupted run leaves the old file."""
    tmp = path.with_suffix(".json.tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def unpack(archive: Path, sections: Path = SECTIONS) -> list[str]:
    """Add the terms in `archive` that `sections` lacks, and its newer
    requisites; returns the terms' codes."""
    sections.mkdir(parents=True, exist_ok=True)
    added = []
    with tarfile.open(archive, "r:gz") as tar:
        for info in tar:
            # Only plain files with these names, so an archive can write
            # nowhere else.
            if not info.isreg() or not (info.name == REQUISITES or TERM_FILE.fullmatch(info.name)):
                sys.exit(f"{archive.name}: unexpected entry {info.name!r}")
            if info.name == REQUISITES:
                n = merge_requisites(tar.extractfile(info).read(),
                                     sections.parent / REQUISITES, archive.name)
                print(f"took {n} newer course requisites from {archive.name}")
                continue
            path = sections / info.name
            if path.exists():
                continue
            data = tar.extractfile(info).read()
            if not isinstance(json.loads(data), list):
                sys.exit(f"{archive.name}: {info.name} is not a list of sections")
            write(path, data)
            added.append(path.stem)
    return added


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=["pack", "unpack"])
    p.add_argument("archive", type=Path)
    args = p.parse_args()
    if args.action == "pack":
        terms = pack(args.archive)
        print(f"packed {len(terms)} terms, {terms[0]} to {terms[-1]} "
              f"({args.archive.stat().st_size / 1e6:.1f} MB)")
    else:
        terms = unpack(args.archive)
        print(f"added {len(terms)} terms the cache lacked"
              + (f": {', '.join(terms)}" if terms else ""))


if __name__ == "__main__":
    main()
