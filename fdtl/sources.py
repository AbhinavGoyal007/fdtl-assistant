"""The list of source documents (corpus/sources.yaml) and fetching them."""

from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import dataclass
from pathlib import Path

import httpx
import yaml

from . import config

LIBRARIES = {
    "dgca-car": "DGCA Civil Aviation Requirements",
    "dgca-order": "DGCA orders and letters",
    "parliament": "Parliament questions and answers",
    "government": "Government statements",
}


@dataclass(frozen=True)
class Source:
    id: str
    library: str
    title: str
    short_title: str
    issuer: str
    url: str
    file: str
    sha256: str
    version_label: str | None = None
    issued_on: dt.date | None = None
    in_force_from: dt.date | None = None
    in_force_to: dt.date | None = None
    superseded_by: str | None = None
    notes: str | None = None
    # For web pages: import only the text from the first `text_start` up to the next `text_end`.
    text_start: str | None = None
    text_end: str | None = None

    @property
    def path(self) -> Path:
        return config.FILES_DIR / self.file


def load_sources(path: Path = config.SOURCES_FILE) -> list[Source]:
    entries = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    sources = [Source(**entry) for entry in entries]
    ids = [s.id for s in sources]
    if len(ids) != len(set(ids)):
        raise ValueError("sources.yaml has a repeated id")
    for s in sources:
        if s.library not in LIBRARIES:
            raise ValueError(f"{s.id}: unknown library {s.library!r}")
    return sources


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch(source: Source) -> str:
    """Download a source if it is missing. Returns 'present', 'downloaded' or raises on a hash mismatch."""
    if source.path.exists():
        status = "present"
    else:
        source.path.parent.mkdir(parents=True, exist_ok=True)
        response = httpx.get(
            source.url,
            follow_redirects=True,
            timeout=60,
            headers={"User-Agent": "Mozilla/5.0 (fdtl-assistant document fetcher)"},
        )
        response.raise_for_status()
        partial = source.path.with_suffix(source.path.suffix + ".part")
        partial.write_bytes(response.content)
        partial.rename(source.path)
        status = "downloaded"
    actual = sha256_of(source.path)
    if actual != source.sha256:
        raise ValueError(
            f"{source.id}: file hash {actual[:12]} does not match sources.yaml ({source.sha256[:12]}). "
            "The publisher may have replaced the file; check it before updating the hash."
        )
    return status
