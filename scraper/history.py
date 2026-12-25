#!/usr/bin/env python3
"""Pack and unpack the downloaded section history (data/raw/sections).

The Actions cache that carries downloaded terms between runs is dropped after
7 days without use, so course-explorer.yml also keeps them in one archive on
the "section-history" GitHub release. Before a run downloads anything, it
unpacks the newest archive over the cache, and afterwards it packs a new one.

Unpacking adds only the terms that are missing: a term already on disk came
from the cache, which is normally at least as new as the archive, and
scrape.py downloads the newest terms again either way.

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
from pathlib import Path

SECTIONS = Path(__file__).resolve().parent.parent / "data" / "raw" / "sections"
TERM_FILE = re.compile(r"\d{4}[1-4]0\.json")


def pack(archive: Path, sections: Path = SECTIONS) -> list[str]:
    """Write every term to `archive`; returns the term codes.

    Names, order, times and owners are fixed, so the same terms always give
    the same bytes.
    """
    files = sorted(p for p in sections.glob("*.json") if TERM_FILE.fullmatch(p.name))
    if not files:
        sys.exit(f"no terms in {sections}; not writing an empty archive")
    with (archive.open("wb") as raw,
          gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz,
          tarfile.open(fileobj=gz, mode="w") as tar):
        for p in files:
            data = p.read_bytes()
            info = tarfile.TarInfo(p.name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return [p.stem for p in files]


def unpack(archive: Path, sections: Path = SECTIONS) -> list[str]:
    """Add the terms in `archive` that `sections` lacks; returns their codes."""
    sections.mkdir(parents=True, exist_ok=True)
    added = []
    with tarfile.open(archive, "r:gz") as tar:
        for info in tar:
            # Only plain files named like a term, so an archive can write
            # nowhere else.
            if not info.isreg() or not TERM_FILE.fullmatch(info.name):
                sys.exit(f"{archive.name}: unexpected entry {info.name!r}")
            path = sections / info.name
            if path.exists():
                continue
            data = tar.extractfile(info).read()
            if not isinstance(json.loads(data), list):
                sys.exit(f"{archive.name}: {info.name} is not a list of sections")
            tmp = path.with_suffix(".json.tmp")
            tmp.write_bytes(data)
            tmp.replace(path)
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
