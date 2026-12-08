"""Fetch per-crop wiki categories, type, and revision: the vanilla classification.

The `Crops` page names one season per section and never prints whether a crop
is a fruit, vegetable, or flower; Coffee Bean's section even omits its Summer
season. Individual crop pages carry the seasons as MediaWiki categories
(``Category:Summer crops``), but *not* the crop type: the wiki has no
``Category:Fruits`` or ``Category:Flowers`` on crop pages. The type is printed
only in the lead sentence (``is a [[Fruits|fruit]] crop``), so this module reads
that sentence from the same pinned revision and records the link target.

One query per batch of titles returns categories, revision id, and page text;
the result is stored in a raw envelope that tests and the parser read offline.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Iterator

from scripts.fetch import VANILLA_DIR, WIKI_API, WIKI_UA, _http_get, _utc_now
from scripts.parse_vanilla import parse_vanilla_crops
from scripts.raw import RawDoc, load_raw, save_raw, sha256_text

CROP_META_NAME = "crop_meta"
CROP_META_PATH = VANILLA_DIR / f"{CROP_META_NAME}.json"
# MediaWiki caps action=query titles at 50 for anonymous clients.
BATCH_SIZE = 50

# The lead sentence's copular predicate, e.g. "The '''Melon''' is a ...".
_LEAD_SENTENCE = re.compile(r"'''[^']*'''(.*?)\.(?=\s|$)", re.S)
_TYPE_LINK = re.compile(r"\[\[(Fruits|Vegetables|Flowers)(?=[|\]])", re.I)
_TYPE_LABELS = {"fruits": "Fruits", "vegetables": "Vegetables", "flowers": "Flowers"}


def crop_meta_url(
    titles: list[str], continue_params: dict[str, str] | None = None
) -> str:
    """Build the categories+info+content query URL for one batch of titles."""
    params = {
        "action": "query",
        "titles": "|".join(titles),
        "prop": "categories|info|revisions",
        "cllimit": "max",
        "rvprop": "content",
        "rvslots": "main",
        "format": "json",
        "formatversion": "2",
    }
    if continue_params:
        params.update(continue_params)
    return f"{WIKI_API}?{urllib.parse.urlencode(params)}"


def _batches(names: list[str], size: int = BATCH_SIZE) -> Iterator[list[str]]:
    for start in range(0, len(names), size):
        yield names[start : start + size]


def _resolve(title: str, aliases: dict[str, str]) -> str:
    """Follow MediaWiki's normalization/redirect chain to the stored page title."""
    seen: set[str] = set()
    while title in aliases and title not in seen:
        seen.add(title)
        title = aliases[title]
    return title


def _page_text(page: dict) -> str:
    revisions = page.get("revisions")
    if not revisions:
        raise RuntimeError(f"wiki page {page['title']!r} has no revision content")
    return revisions[0]["slots"]["main"]["content"]


def page_type(text: str, title: str) -> str | None:
    """Return the type named by the page's lead sentence, if it names one.

    Only the first sentence counts: Sweet Gem Berry's *second* sentence says it
    is not a fruit or vegetable, so scanning the whole page would invert its
    type. A crop whose lead prints no type link stays ``None`` rather than
    borrowing a type from a neighbouring page.
    """
    lead = _LEAD_SENTENCE.search(text)
    if lead is None:
        return None
    labels = {_TYPE_LABELS[link.lower()] for link in _TYPE_LINK.findall(lead.group(1))}
    if len(labels) > 1:
        raise RuntimeError(f"{title}: lead sentence names several types: {sorted(labels)}")
    return labels.pop() if labels else None


def _fetch_batch(titles: list[str]) -> dict[str, dict]:
    """Return ``{title: {"categories": [...], "lastrevid": N, "type": ...}}``."""
    pages: dict[str, dict] = {}
    aliases: dict[str, str] = {}
    continue_params: dict[str, str] | None = None
    while True:
        raw = _http_get(crop_meta_url(titles, continue_params), WIKI_UA)
        data = json.loads(raw.decode("utf-8"))
        if "error" in data:
            raise RuntimeError(f"wiki API error for {titles}: {data['error']}")
        query = data.get("query")
        if not query:
            raise RuntimeError(f"wiki API returned no query object for {titles}")
        for item in query.get("normalized", []) + query.get("redirects", []):
            aliases[item["from"]] = item["to"]
        for page in query["pages"]:
            if "missing" in page or "invalid" in page:
                raise RuntimeError(f"wiki page {page['title']!r} does not exist")
            entry = pages.setdefault(page["title"], {"categories": [], "lastrevid": None})
            if page.get("lastrevid") is not None:
                entry["lastrevid"] = page["lastrevid"]
            if "revisions" in page:
                entry["type"] = page_type(_page_text(page), page["title"])
            # cllimit=max splits categories across responses; merge each chunk.
            for category in page.get("categories", []):
                label = category["title"].removeprefix("Category:")
                if label not in entry["categories"]:
                    entry["categories"].append(label)
        if "continue" not in data:
            break
        continue_params = data["continue"]

    resolved: dict[str, dict] = {}
    for title in titles:
        target = _resolve(title, aliases)
        entry = pages.get(target)
        if entry is None:
            raise RuntimeError(f"wiki query omitted requested page {title!r}")
        if entry["lastrevid"] is None:
            raise RuntimeError(f"wiki page {title!r} has no lastrevid; refusing unpinned data")
        if "type" not in entry:
            raise RuntimeError(f"wiki page {title!r} has no revision content")
        entry["categories"].sort()
        resolved[title] = entry
    return resolved


def fetch_crop_meta(names: list[str]) -> RawDoc:
    """Query categories, type, and revision ids for every named crop page.

    A page with no categories means the title resolved to the wrong page or the
    wiki layout changed; both are raised rather than recorded as "no data".
    """
    wanted = list(dict.fromkeys(names))
    if not wanted:
        raise ValueError("fetch_crop_meta needs at least one crop name")
    entries: dict[str, dict] = {}
    for batch in _batches(wanted):
        for title, entry in _fetch_batch(batch).items():
            if not entry["categories"]:
                raise RuntimeError(f"wiki page {title!r} has no categories")
            entries[title] = entry

    missing = [name for name in wanted if name not in entries]
    if missing:
        raise RuntimeError(f"no metadata fetched for crops: {missing}")

    content = json.dumps(entries, ensure_ascii=False, indent=1, sort_keys=True)
    max_revid = max(entry["lastrevid"] for entry in entries.values())
    return RawDoc(
        name=CROP_META_NAME,
        content=content,
        source_url=WIKI_API,
        source_version=f"meta:{max_revid}",
        fetched_at=_utc_now(),
        sha256=sha256_text(content),
    )


def main() -> None:
    crops_doc = load_raw(VANILLA_DIR / "crops.json")
    names = [
        crop.name
        for crop in parse_vanilla_crops(
            crops_doc.content, source_version=crops_doc.source_version
        )
    ]
    doc = fetch_crop_meta(names)
    save_raw(CROP_META_PATH, doc)
    print(
        f"{CROP_META_NAME}: {doc.source_version} -> {CROP_META_PATH} "
        f"({len(names)} crop pages)"
    )


if __name__ == "__main__":
    main()
