"""One-shot ingestion of pinned raw sources.

Network access lives here only (AGENTS.md). Tests never import this module's
fetch functions, but may import `wiki_api_url` for URL construction checks.
"""

import json
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import httpx

from scripts.raw import (
    META_FILENAME,
    RawDoc,
    load_raw,
    save_raw,
    sha256_text,
)

WIKI_BASE = "https://stardewvalleywiki.com"
WIKI_API = f"{WIKI_BASE}/mediawiki/api.php"
# The wiki's Cloudflare layer rejects plain urllib/requests user agents with 403.
WIKI_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 "
    "StardewCropResearch/1.0 (offline research; dimon.kharkevich@gmail.com)"
)
SVE_UA = "StardewCropResearch/1.0 (offline research; dimon.kharkevich@gmail.com)"
SVE_REPO = "FlashShifter/StardewValleyExpanded"
SVE_BRANCH = "master"
SVE_VERSION_EXPECTED = "1.15.11"
# Everything below lives in the content-pack folder of the mod repository.
SVE_MOD_ROOT = "Stardew Valley Expanded/[CP] Stardew Valley Expanded"
SVE_RAW = "https://raw.githubusercontent.com/" + SVE_REPO + "/{commit}/{path}"
SVE_COMMITS_API = f"https://api.github.com/repos/{SVE_REPO}/commits/{SVE_BRANCH}"
SVE_TREE_API = f"https://api.github.com/repos/{SVE_REPO}/git/trees/{{commit}}?recursive=1"

VANILLA_PAGES = {
    "crops": "Crops",
    "fertilizer": "Fertilizer",
    "farm_maps": "Farm_Maps",
}
VANILLA_DIR = Path("data/raw/vanilla")
SVE_DIR = Path("data/raw/sve")


def wiki_api_url(page: str, prop: str = "wikitext") -> str:
    query = urllib.parse.urlencode(
        {
            "action": "parse",
            "page": page,
            "prop": prop,
            "format": "json",
            "formatversion": "2",
        }
    )
    return f"{WIKI_API}?{query}"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _http_get(url: str, user_agent: str, retries: int = 1) -> bytes:
    """GET `url` over HTTP/2, retrying once on 5xx. Other errors propagate.

    stardewvalleywiki.com's Cloudflare layer rejects HTTP/1.1 requests (403)
    regardless of user agent, so a plain urllib/requests client cannot fetch it.
    """
    headers = {"User-Agent": user_agent}
    attempt = 0
    while True:
        with httpx.Client(http2=True, timeout=60.0, follow_redirects=True) as client:
            response = client.get(url, headers=headers)
        if response.status_code >= 500 and attempt < retries:
            attempt += 1
            time.sleep(1)
            continue
        if response.status_code >= 400:
            raise RuntimeError(f"GET {url} failed: HTTP {response.status_code}")
        return response.content


def fetch_wiki_page(page: str) -> RawDoc:
    """Fetch a page's wikitext, pinned to the revision id the API reports."""
    # This wiki's action=parse omits revid unless it is requested explicitly.
    data = json.loads(
        _http_get(wiki_api_url(page, prop="wikitext|revid"), WIKI_UA).decode("utf-8")
    )
    if "error" in data:
        raise RuntimeError(f"wiki API error for {page}: {data['error']}")
    parsed = data.get("parse")
    if not parsed:
        raise RuntimeError(f"wiki API returned no parse object for {page}")
    revid = parsed.get("revid")
    if not revid:
        raise RuntimeError(f"wiki response for {page} has no parse.revid; refusing unpinned data")
    content = parsed.get("wikitext")
    if not isinstance(content, str) or not content:
        raise RuntimeError(f"wiki response for {page} has no wikitext string")
    source_url = f"{WIKI_BASE}/{page}"
    return RawDoc(
        name=page,
        content=content,
        source_url=source_url,
        source_version=f"revid:{revid}",
        fetched_at=_utc_now(),
        sha256=sha256_text(content),
    )


def _github_json(url: str) -> dict:
    return json.loads(_http_get(url, SVE_UA).decode("utf-8"))


def _sve_shop_name(rel_path: str) -> str:
    # rel_path is relative to SVE_MOD_ROOT, e.g. "code/Shops/SVE/BearVendor.json".
    stem = rel_path.removeprefix("code/Shops/").removesuffix(".json")
    return f"shop:{stem}"


def _sve_file_layout(name: str) -> str:
    """Map a doc name to its flat file name under data/raw/sve."""
    return name.replace(":", "_").replace("/", "_") + ".json"


def fetch_sve_sources() -> tuple[list[RawDoc], dict]:
    """Fetch the SVE content pack at a pinned commit.

    Uses the GitHub API twice (commit lookup + one recursive tree), then only
    raw.githubusercontent.com for file bodies to avoid the 60 req/h API limit.
    """
    commit = _github_json(SVE_COMMITS_API)["sha"]
    tree = _github_json(SVE_TREE_API.format(commit=commit))
    if tree.get("truncated"):
        raise RuntimeError("SVE tree listing is truncated; refusing an incomplete source set")

    tree_entries = {entry["path"]: entry for entry in tree["tree"]}
    manifest_path = f"{SVE_MOD_ROOT}/manifest.json"
    crops_path = f"{SVE_MOD_ROOT}/code/Items/Crops.json"
    objects_path = f"{SVE_MOD_ROOT}/code/Items/Objects.json"
    shop_prefix = f"{SVE_MOD_ROOT}/code/Shops/"
    shop_paths = sorted(
        path
        for path, entry in tree_entries.items()
        if path.startswith(shop_prefix) and path.endswith(".json") and entry["type"] == "blob"
    )
    required = [manifest_path, crops_path, objects_path]
    missing = [path for path in required if path not in tree_entries]
    if missing:
        raise RuntimeError(f"SVE tree is missing required files: {missing}")

    fetched_at = _utc_now()
    docs: list[RawDoc] = []
    file_meta: dict[str, dict] = {}

    def add_doc(name: str, path: str, source_version: str) -> RawDoc:
        # Slashes stay literal; spaces and brackets must be percent-encoded.
        raw_url = SVE_RAW.format(
            commit=commit, path=urllib.parse.quote(path, safe="/")
        )
        content = _http_get(raw_url, SVE_UA).decode("utf-8-sig")
        doc = RawDoc(
            name=name,
            content=content,
            source_url=raw_url,
            source_version=source_version,
            fetched_at=fetched_at,
            sha256=sha256_text(content),
        )
        docs.append(doc)
        file_meta[name] = {
            "path": path,
            "file": _sve_file_layout(name),
            "blob_sha": tree_entries[path]["sha"],
            "size": tree_entries[path].get("size"),
            "sha256": doc.sha256,
        }
        return doc

    # The manifest is fetched first because its version is part of every pin.
    manifest_doc = add_doc("manifest", manifest_path, "pending")
    manifest = json.loads(manifest_doc.content)
    version = manifest.get("Version")
    if version != SVE_VERSION_EXPECTED:
        raise RuntimeError(
            f"SVE manifest version is {version!r}, expected {SVE_VERSION_EXPECTED!r}; "
            "update the pin deliberately instead of silently recording a different version"
        )
    source_version = f"{version}@{commit}"
    docs[0] = RawDoc(
        name="manifest",
        content=manifest_doc.content,
        source_url=manifest_doc.source_url,
        source_version=source_version,
        fetched_at=manifest_doc.fetched_at,
        sha256=manifest_doc.sha256,
    )

    add_doc("crops", crops_path, source_version)
    add_doc("objects", objects_path, source_version)
    for path in shop_paths:
        name = _sve_shop_name(path.removeprefix(SVE_MOD_ROOT + "/"))
        add_doc(name, path, source_version)

    names = [doc.name for doc in docs]
    if len(names) != len(set(names)):
        raise RuntimeError(f"duplicate SVE raw doc names: {sorted(names)}")

    tree_doc = RawDoc(
        name="tree",
        content=json.dumps(tree, ensure_ascii=False, indent=1),
        source_url=SVE_TREE_API.format(commit=commit),
        source_version=source_version,
        fetched_at=fetched_at,
        sha256=sha256_text(json.dumps(tree, ensure_ascii=False, indent=1)),
    )
    docs.append(tree_doc)
    file_meta["tree"] = {
        "path": "(recursive tree listing)",
        "file": "tree.json",
        "blob_sha": tree.get("sha"),
        "size": None,
        "sha256": tree_doc.sha256,
    }

    meta = {
        "fetched_at": fetched_at,
        "repo": SVE_REPO,
        "branch": SVE_BRANCH,
        "commit": commit,
        "version": version,
        "source_version": source_version,
        "tree_truncated": False,
        "file_count": len(docs),
        "files": file_meta,
    }
    return docs, meta


def _write_meta(path: Path, meta: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(META_FILENAME + ".tmp")
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


def main() -> None:
    vanilla_meta: dict = {
        "fetched_at": _utc_now(),
        "source": WIKI_BASE,
        "api": WIKI_API,
        "pages": {},
    }
    for name, title in VANILLA_PAGES.items():
        doc = fetch_wiki_page(title)
        save_raw(VANILLA_DIR / f"{name}.json", doc)
        vanilla_meta["pages"][name] = {
            "title": title,
            "source_url": doc.source_url,
            "source_version": doc.source_version,
            "revid": int(doc.source_version.split(":", 1)[1]),
            "file": f"{name}.json",
            "sha256": doc.sha256,
        }
        print(f"vanilla {name}: {doc.source_version} ({len(doc.content)} chars)")
    _write_meta(VANILLA_DIR / META_FILENAME, vanilla_meta)

    docs, sve_meta = fetch_sve_sources()
    for doc in docs:
        save_raw(SVE_DIR / _sve_file_layout(doc.name), doc)
    _write_meta(SVE_DIR / META_FILENAME, sve_meta)
    print(
        f"sve: {sve_meta['source_version']} -> {len(docs)} files "
        f"(+{META_FILENAME})"
    )

    # Fail loudly if a saved envelope cannot be read back.
    for directory in (VANILLA_DIR, SVE_DIR):
        count = len(list(directory.glob("*.json")))
        for path in sorted(directory.glob("*.json")):
            if path.name != META_FILENAME:
                load_raw(path)
        print(f"{directory}: {count} json files")


if __name__ == "__main__":
    main()
