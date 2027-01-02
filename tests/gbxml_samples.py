"""The gbXML sample files for optional tests: loose files and those in .zip archives, each building once.

They come from `scripts/fetch_gbxml_samples.py`; `ZONAL_GBXML_TESTFILES` names another folder. Archives are read
where they are, a test gets a copy of the one file it needs (`Sample.place`).
"""

from __future__ import annotations

import os
import zipfile
import zlib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

FOLDER = Path(os.environ.get("ZONAL_GBXML_TESTFILES") or Path(__file__).parent / "data" / "gbxml_samples")


@dataclass(frozen=True)
class Sample:
    """A gbXML file, or one in an archive (`member`)."""

    path: Path
    member: str
    size: int

    @property
    def name(self) -> str:
        """Path below the folder, for the id of the test."""
        place = self.path.relative_to(FOLDER).as_posix()
        return f"{place}!{self.member}" if self.member else place

    def read(self) -> bytes:
        """The content of the file."""
        if not self.member:
            return self.path.read_bytes()
        with zipfile.ZipFile(self.path) as archive:
            return archive.read(self.member)

    def place(self, folder: Path) -> Path:
        """Path of the file on disk, unpacked into `folder` under a name of our own if it is in an archive."""
        if not self.member:
            return self.path
        target = folder / "sample.xml"
        target.write_bytes(self.read())
        return target


def samples() -> list[Sample]:
    """All sample files, small ones first. Of files with the same content only the first, loose ones before zipped."""
    loose, zipped = [], []  # (sample, checksum if known)
    for path in sorted(FOLDER.rglob("*")):
        if ".git" in path.parts or not path.is_file():
            continue
        if path.suffix.lower() == ".xml":
            loose.append((Sample(path, "", path.stat().st_size), None))
        elif path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as archive:
                zipped += [
                    (Sample(path, i.filename, i.file_size), i.CRC)
                    for i in archive.infolist()
                    if i.filename.lower().endswith(".xml")
                ]
    found = loose + zipped
    sizes = Counter(s.size for s, _ in found)
    out, seen = [], set()
    for sample, crc in found:
        if sizes[sample.size] > 1:  # only files of the same size have to be read to tell them apart
            key = (sample.size, zlib.crc32(sample.read()) if crc is None else crc)
            if key in seen:
                continue
            seen.add(key)
        out.append(sample)
    return sorted(out, key=lambda s: (s.size, s.name))
