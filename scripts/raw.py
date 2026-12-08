"""Raw snapshot envelopes: one immutable record per fetched source document.

Every envelope stores the source text verbatim plus provenance and a sha256 of
that text, so a parser can be re-run and audited without network access.
"""

import hashlib
import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

ENVELOPE_KEYS = (
    "name",
    "content",
    "source_url",
    "source_version",
    "fetched_at",
    "sha256",
)
META_FILENAME = "meta.json"


@dataclass(frozen=True)
class RawDoc:
    name: str
    content: str
    source_url: str
    source_version: str
    fetched_at: str
    sha256: str


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def save_raw(path: Path, doc: RawDoc) -> None:
    """Write a JSON envelope atomically (temp file + os.replace)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(asdict(doc), ensure_ascii=False, indent=1)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.write("\n")
        os.replace(tmp_name, path)
    except BaseException:
        os.unlink(tmp_name)
        raise


def load_raw(path: Path) -> RawDoc:
    # utf-8-sig tolerates a BOM: SVE CP files may carry one even inside an envelope.
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    # RawDoc(**data) raises on unknown or missing keys instead of silently dropping data.
    return RawDoc(**data)


def load_raw_dir(directory: Path) -> dict[str, RawDoc]:
    """Load every envelope in `directory`, keyed by `doc.name`.

    `meta.json` is a plain fetch summary, not an envelope, so it is skipped.
    """
    docs: dict[str, RawDoc] = {}
    for path in sorted(directory.glob("*.json")):
        if path.name == META_FILENAME:
            continue
        doc = load_raw(path)
        if doc.name in docs:
            raise ValueError(f"duplicate raw doc name {doc.name!r} in {directory}")
        docs[doc.name] = doc
    return docs
