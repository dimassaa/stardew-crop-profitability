"""Fetch vanilla wiki icons and slice SVE produce sprites into one icon set.

Two sources feed the dashboard:

* Vanilla produce icons come from the wiki's own files (`File:<Crop>.png`).
  The API is queried with the original upload URL, not a thumbnail, so the PNG
  keeps its alpha channel and source resolution.
* SVE produce icons are 16x16 tiles inside the object texture sheets shipped in
  the mod repository. The object entry's `Texture` names the sheet and
  `SpriteIndex` selects the tile; `Data/Crops` cannot be used because those
  textures are growth-stage sprites, not produce.

The manifest is written only after every crop is either resolved or explicitly
listed in `missing`/`out_of_window`, so an absent icon can never be mistaken for
a successful fetch. Quality markers are fixed files:
`quality_coin.png` (the gold coin), `quality_silver.png`, `quality_gold.png`,
and `quality_iridium.png`. Normal quality has no star sprite by design.
"""

from __future__ import annotations

import io
import json
import re
import urllib.parse
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from PIL import Image, ImageDraw, ImageFont

from scripts.build_dataset import load_crops
from scripts.fetch import (
    SVE_MOD_ROOT,
    SVE_RAW,
    SVE_UA,
    WIKI_API,
    WIKI_UA,
    _http_get,
)
from scripts.parse_sve import _entries
from scripts.raw import load_raw, load_raw_dir
from scripts.types import Crop

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD = ROOT / "dashboard"
SVE_RAW_DIR = ROOT / "data" / "raw" / "sve"
ICON_DIR = DASHBOARD / "assets" / "icons"
MANIFEST_PATH = ROOT / "data" / "processed" / "icons.json"
CONTACT_SHEET = ROOT / "docs" / "review" / "icons-contact-sheet.png"

TILE = 16
QUALITY_FILES = {
    "coin": ("File:Gold.png", "quality_coin.png"),
    "silver": ("File:Silver Quality.png", "quality_silver.png"),
    "gold": ("File:Gold Quality.png", "quality_gold.png"),
    "iridium": ("File:Iridium Quality.png", "quality_iridium.png"),
}
# The dashboard's season view covers spring/summer/fall; winter-only crops have
# no simulated window there and are excluded from the ranking, not hidden.
DASHBOARD_SEASONS = ("spring", "summer", "fall")
SVE_OBJECT_PREFIX = "Mods\\FlashShifter.StardewValleyExpandedCP\\"


class IconSourceError(ValueError):
    """An icon cannot be resolved from the pinned sources."""


def _slug(text: str) -> str:
    """Same convention as the crop ids: lowercase, non-alphanumerics to `_`."""
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def icon_relpath(crop: Crop) -> str:
    """Dashboard-relative path for a crop icon; filename mirrors the crop id."""
    mod, _, slug = crop.id.partition(":")
    if not mod or not slug:
        raise IconSourceError(f"{crop.id}: id must look like '<mod>:<slug>'")
    return f"assets/icons/{mod}_{slug}.png"


def _wikimedia_titles(names: Iterable[str]) -> list[str]:
    return [f"File:{name}.png" for name in names]


def _imageinfo(titles: list[str]) -> dict[str, dict[str, Any]]:
    """Batch `imageinfo` query keyed by the requested title.

    MediaWiki normalizes titles (spaces/underscores, first-letter case) and
    resolves redirects; both mappings are applied so a caller's title always
    finds its entry. Missing files are returned as an entry with no imageinfo.
    """
    by_title: dict[str, dict[str, Any]] = {}
    # The API caps anonymous batch queries at 50 titles; icons are fetched in
    # small groups anyway, but the cap is enforced here so a larger icon set
    # cannot silently receive a truncated response.
    for start in range(0, len(titles), 50):
        chunk = titles[start : start + 50]
        query = urllib.parse.urlencode(
            {
                "action": "query",
                "titles": "|".join(chunk),
                "prop": "imageinfo",
                "iiprop": "url|size|mime",
                "format": "json",
                "formatversion": "2",
            }
        )
        payload = json.loads(_http_get(f"{WIKI_API}?{query}", WIKI_UA).decode("utf-8"))
        if "error" in payload:
            raise RuntimeError(f"wiki imageinfo error: {payload['error']}")
        returned = payload.get("query", {})

        normalized = {
            row["from"]: row["to"] for row in returned.get("normalized", [])
        }
        redirected = {
            row["from"]: row["to"] for row in returned.get("redirects", [])
        }
        pages = {page["title"]: page for page in returned.get("pages", [])}
        for title in chunk:
            key = normalized.get(title, title)
            key = redirected.get(key, key)
            page = pages.get(key)
            if page is None:
                raise RuntimeError(f"wiki imageinfo returned no page for {title!r}")
            by_title[title] = page
    return by_title


def _validated_icon(data: bytes, label: str) -> Image.Image:
    """Open and validate a fetched PNG; icons must be square with alpha."""
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except Exception as error:  # PIL raises OSError/ValueError depending on the bytes
        raise IconSourceError(f"{label}: not a readable image: {error}") from error
    if image.format != "PNG":
        raise IconSourceError(f"{label}: expected PNG, got {image.format}")
    if image.width != image.height:
        raise IconSourceError(
            f"{label}: expected a square icon, got {image.width}x{image.height}"
        )
    if image.mode not in ("RGBA", "P"):
        raise IconSourceError(f"{label}: expected alpha, got mode {image.mode}")
    return image


def fetch_vanilla_icon(name: str, out_dir: Path = ICON_DIR) -> Path:
    """Download `File:<name>.png` at its original size into `vanilla_<slug>.png`."""
    page = _imageinfo([f"File:{name}.png"])[f"File:{name}.png"]
    info = (page.get("imageinfo") or [None])[0]
    if not info or not info.get("url"):
        raise IconSourceError(f"File:{name}.png does not exist on the wiki")
    data = _http_get(info["url"], WIKI_UA)
    _validated_icon(data, f"File:{name}.png")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"vanilla_{_slug(name)}.png"
    path.write_bytes(data)
    return path


def fetch_quality_icons(out_dir: Path = ICON_DIR) -> dict[str, Path]:
    """Download the coin and the three quality star markers."""
    pages = _imageinfo([title for title, _ in QUALITY_FILES.values()])
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for key, (title, filename) in QUALITY_FILES.items():
        info = (pages[title].get("imageinfo") or [None])[0]
        if not info or not info.get("url"):
            raise IconSourceError(f"{title} does not exist on the wiki")
        data = _http_get(info["url"], WIKI_UA)
        _validated_icon(data, title)
        path = out_dir / filename
        path.write_bytes(data)
        paths[key] = path
    return paths


def _sve_tree_entries() -> dict[str, dict[str, Any]]:
    tree = json.loads(load_raw(SVE_RAW_DIR / "tree.json").content)
    if tree.get("truncated"):
        raise IconSourceError("SVE tree listing is truncated; cannot resolve textures")
    return {entry["path"]: entry for entry in tree["tree"]}


def _sve_object_index() -> dict[str, dict[str, Any]]:
    """Map produce display name to its `Data/Objects` entry.

    The crop rows carry the produce name as `Crop.icon`; the object entry is the
    authority for the texture and sprite index, so the name is the join key.
    Duplicate names would make that join ambiguous and are rejected.
    """
    objects = _entries(load_raw_dir(SVE_RAW_DIR)["objects"], "Data/Objects")
    index: dict[str, dict[str, Any]] = {}
    for entry in objects.values():
        name = entry.get("Name")
        if not isinstance(name, str) or not name:
            continue
        if name in index:
            raise IconSourceError(f"SVE Objects has duplicate display name {name!r}")
        index[name] = entry
    return index


def _sve_texture_path(texture: str, tree: dict[str, dict[str, Any]]) -> str:
    """Resolve an SVE object texture name to its PNG path in the repository.

    The pinned mod uses `Mods\\...\\<Name>` for every custom object texture and
    ships the PNG at `assets/Items/Objects/<Name>.png`. A texture outside that
    prefix is a vanilla game asset: the SVE repository does not mirror those, so
    it is reported instead of guessed.
    """
    if not texture.startswith(SVE_OBJECT_PREFIX):
        raise IconSourceError(
            f"texture {texture!r} is not an SVE asset; vanilla sheets are not mirrored"
        )
    stem = texture[len(SVE_OBJECT_PREFIX) :].removesuffix(".png").split("\\")[-1]
    derived = f"{SVE_MOD_ROOT}/assets/Items/Objects/{stem}.png"
    if derived in tree:
        return derived
    # Fallback: match by PNG stem in case the object folder moves. Ambiguous
    # stems are an error, not a coin flip.
    candidates = [
        path
        for path in tree
        if path.lower().endswith(f"/{stem.lower()}.png")
        and "/assets/Items/Objects/" in path
    ]
    if len(candidates) == 1:
        return candidates[0]
    raise IconSourceError(
        f"texture {texture!r} resolves to no unique SVE object PNG "
        f"(tried {derived!r}, {len(candidates)} stem matches)"
    )


def _sprite_sheet(texture_path: str, commit: str) -> Image.Image:
    url = SVE_RAW.format(
        commit=commit, path=urllib.parse.quote(texture_path, safe="/")
    )
    data = _http_get(url, SVE_UA)
    try:
        sheet = Image.open(io.BytesIO(data))
        sheet.load()
    except Exception as error:
        raise IconSourceError(f"{texture_path}: unreadable texture: {error}") from error
    if sheet.format != "PNG":
        raise IconSourceError(f"{texture_path}: expected PNG, got {sheet.format}")
    if sheet.width % TILE or sheet.height % TILE:
        raise IconSourceError(
            f"{texture_path}: {sheet.width}x{sheet.height} is not a {TILE}px tile grid"
        )
    return sheet.convert("RGBA")


def slice_sve_icon(
    object_entry: dict[str, Any],
    out_dir: Path,
    slug: str,
    *,
    tree: dict[str, dict[str, Any]],
    commit: str,
    sheet_cache: dict[str, Image.Image] | None = None,
) -> Path:
    """Crop one 16x16 tile from the object's texture sheet and save it."""
    texture = object_entry.get("Texture")
    if not isinstance(texture, str) or not texture:
        raise IconSourceError(f"{slug}: object entry has no Texture")
    index = object_entry.get("SpriteIndex", 0)
    if not isinstance(index, int) or isinstance(index, bool) or index < 0:
        raise IconSourceError(f"{slug}: invalid SpriteIndex {index!r}")
    path = _sve_texture_path(texture, tree)

    cache = sheet_cache if sheet_cache is not None else {}
    if path not in cache:
        cache[path] = _sprite_sheet(path, commit)
    sheet = cache[path]
    cols = sheet.width // TILE
    rows = sheet.height // TILE
    if index >= rows * cols:
        raise IconSourceError(
            f"{slug}: SpriteIndex {index} outside {path!r} ({cols}x{rows} tiles)"
        )

    left = (index % cols) * TILE
    top = (index // cols) * TILE
    tile = sheet.crop((left, top, left + TILE, top + TILE))
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"sve_{slug}.png"
    tile.save(out_path, format="PNG")
    return out_path


def _sve_commit() -> str:
    meta = json.loads((SVE_RAW_DIR / "meta.json").read_text(encoding="utf-8"))
    commit = meta.get("commit")
    if not isinstance(commit, str) or len(commit) != 40:
        raise IconSourceError(f"SVE meta has no pinned commit: {commit!r}")
    return commit


def out_of_window_reason(crop: Crop) -> str | None:
    """Return a reason when no dashboard season intersects the crop's seasons."""
    if set(crop.seasons) & set(DASHBOARD_SEASONS):
        return None
    if set(crop.seasons) == {"winter"}:
        return (
            "winter-only: the dashboard season view covers spring/summer/fall, "
            "so there is no simulated planting window"
        )
    raise IconSourceError(f"{crop.id}: no dashboard season but seasons {crop.seasons!r}")


def build_icon_manifest(
    crops: list[Crop], out_dir: Path = ICON_DIR
) -> dict[str, Any]:
    """Fetch every icon and return the manifest of resolved and excluded crops."""
    commit = _sve_commit()
    tree = _sve_tree_entries()
    objects = _sve_object_index()
    sheet_cache: dict[str, Image.Image] = {}

    resolved: dict[str, str] = {}
    missing: list[str] = []
    out_of_window: list[dict[str, str]] = []

    for crop in crops:
        expected = icon_relpath(crop)
        try:
            if crop.mod == "vanilla":
                path = fetch_vanilla_icon(crop.icon.removesuffix(".png"), out_dir)
            elif crop.mod == "sve":
                produce_name = crop.icon.removesuffix(".png")
                entry = objects.get(produce_name)
                if entry is None:
                    raise IconSourceError(
                        f"no Data/Objects entry named {produce_name!r}"
                    )
                path = slice_sve_icon(
                    entry,
                    out_dir,
                    crop.id.partition(":")[2],
                    tree=tree,
                    commit=commit,
                    sheet_cache=sheet_cache,
                )
            else:
                raise IconSourceError(f"unknown mod {crop.mod!r}")
        except IconSourceError as error:
            print(f"missing icon {crop.id}: {error}")
            missing.append(crop.id)
        else:
            if path.name != Path(expected).name:
                raise IconSourceError(
                    f"{crop.id}: fetched {path.name!r}, manifest expects {expected!r}"
                )
            resolved[crop.id] = expected

        reason = out_of_window_reason(crop)
        if reason:
            out_of_window.append({"crop_id": crop.id, "reason": reason})

    manifest = {
        "crops": dict(sorted(resolved.items())),
        "missing": sorted(missing),
        "out_of_window": sorted(out_of_window, key=lambda row: row["crop_id"]),
    }
    if len(manifest["crops"]) + len(manifest["missing"]) != len(crops):
        raise IconSourceError("every crop must be resolved or missing, not both/neither")
    return manifest


def write_manifest(manifest: dict[str, Any], path: Path = MANIFEST_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )


def load_icon_manifest(path: Path = MANIFEST_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _checkerboard(size: int, cell: int = 8) -> Image.Image:
    """Neutral checker so transparent icon edges are visible on the sheet."""
    board = Image.new("RGB", (size, size), (250, 249, 245))
    draw = ImageDraw.Draw(board)
    for y in range(0, size, cell):
        for x in range(0, size, cell):
            if (x // cell + y // cell) % 2:
                draw.rectangle((x, y, x + cell - 1, y + cell - 1), fill=(226, 221, 210))
    return board


def write_contact_sheet(
    manifest: dict[str, Any],
    out_path: Path = CONTACT_SHEET,
    *,
    sample_size: int = 20,
    seed: int = 20261208,
) -> Path:
    """Draw a labelled grid of sampled crops plus the four quality markers."""
    import random

    crop_ids = sorted(manifest["crops"])
    sample = random.Random(seed).sample(crop_ids, min(sample_size, len(crop_ids)))
    quality = list(QUALITY_FILES)

    icon_px = 96
    cell_w, cell_h, label_h = 152, 152, 40
    cols = 6
    rows = (len(sample) + len(quality) + cols - 1) // cols
    header = 46
    width = cols * cell_w
    height = header + rows * (cell_h + label_h)
    sheet = Image.new("RGB", (width, height), (255, 253, 247))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=14)
    small = ImageFont.load_default(size=12)
    draw.text(
        (16, 14),
        f"Crop icons - {sample_size} random crops + 4 quality markers",
        fill=(36, 26, 16),
        font=font,
    )

    def place(position: int, image_path: Path, label: str) -> None:
        col = position % cols
        row = position // cols
        x = col * cell_w + (cell_w - icon_px) // 2
        y = header + row * (cell_h + label_h)
        board = _checkerboard(icon_px)
        with Image.open(image_path) as icon:
            rgba = icon.convert("RGBA").resize(
                (icon_px, icon_px), Image.Resampling.NEAREST
            )
        board.paste(rgba, (0, 0), rgba)
        sheet.paste(board, (x, y))
        draw.text((col * cell_w + 10, y + icon_px + 4), label, fill=(36, 26, 16), font=small)
        if position < len(sample):
            mod = label.partition(":")[0]
            draw.text((col * cell_w + 10, y + icon_px + 20), mod, fill=(107, 91, 71), font=small)

    position = 0
    for crop_id in sample:
        place(position, DASHBOARD / manifest["crops"][crop_id], crop_id)
        position += 1
    for key in quality:
        filename = QUALITY_FILES[key][1]
        place(position, ICON_DIR / filename, f"quality:{key}")
        position += 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG")
    return out_path


def main() -> None:
    crops = load_crops()
    # Quality markers first: the contact sheet needs them, and writing the
    # manifest before every asset exists would advertise an incomplete set.
    fetch_quality_icons()
    manifest = build_icon_manifest(crops)
    write_manifest(manifest)
    write_contact_sheet(manifest)

    counts = Counter(crop.mod for crop in crops if crop.id in manifest["crops"])
    print(f"icons by mod: vanilla={counts['vanilla']} sve={counts['sve']} "
          f"(total {sum(counts.values())})")
    print(f"missing: {manifest['missing'] or 'none'}")
    print(
        "out_of_window: "
        + (
            ", ".join(
                f"{row['crop_id']} ({row['reason']})"
                for row in manifest["out_of_window"]
            )
            or "none"
        )
    )
    print(
        f"wrote {MANIFEST_PATH.relative_to(ROOT)}, "
        f"{ICON_DIR.relative_to(ROOT)}, {CONTACT_SHEET.relative_to(ROOT)}"
    )


if __name__ == "__main__":
    main()
