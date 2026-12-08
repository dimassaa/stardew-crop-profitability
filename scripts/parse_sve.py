"""Parse Stardew Valley Expanded crops from the pinned Content Patcher files.

SVE ships its game data as JSON5: a UTF-8 BOM and ``//`` comments mean plain
``json.load`` rejects the files, so `load_cp_json` strips comments outside
strings first. The three sources are merged here because no single file is
complete: ``Data/Crops`` carries growth and harvest fields, ``Data/Objects``
carries produce prices and fruit/vegetable categories, and the shop patches
carry the gold seed prices.

The mod writes ``HarvestMinStack``/``HarvestMaxStack`` as ``0/0`` for crops that
use the game's default single unit. Storing those zeros would make the model
compute a silent zero yield, so `parse_sve_crops` applies the exact game rule
from ``Crop.Harvest`` (1.6.x): the harvest count stays 1 unless
``HarvestMinStack > 1`` or ``max(HarvestMinStack, HarvestMaxStack) > 1``.

A missing seed price is ``None``, never ``0``. An unknown produce item or a
non-positive produce price raises one error that lists every unresolved id, so
a partial dataset cannot pass silently.
"""

from __future__ import annotations

import json
import re
from typing import Any

from scripts.raw import RawDoc
from scripts.types import Crop

SEASONS = ("spring", "summer", "fall", "winter")

# Object categories used by the game (Object.fruitCategory etc.). The produce
# type decides which machine consumes it: fruit -> keg wine, vegetable -> jar
# juice, flower -> no artisan product.
_CATEGORY_ARTISAN: dict[int, str | None] = {-79: "wine", -75: "juice", -80: None}
_TYPE_ARTISAN: dict[str, str | None] = {
    "Fruit": "wine",
    "Vegetable": "juice",
    "Flower": None,
}

# Seed display names end in one of these; the crop id and name drop it:
# "Ancient Ferns Seed" -> "Ancient Ferns", "Joja Veggie Seeds" -> "Joja Veggie".
_SEED_SUFFIXES = ("Seed", "Seeds", "Starter")

# Seasonal stalls are still shops in the data; they only change the availability
# label. None of the 12 SVE seeds is actually sold at one, but the rule keeps a
# future snapshot honest.
_FESTIVAL_MARKERS = ("Festival", "Fair", "Luau", "Feast", "Dance")


class SveParseError(ValueError):
    """Pinned SVE data is missing or malformed where the mod should be explicit."""


def load_cp_json(text: str) -> dict:
    """Parse a Content Patcher JSON5 document (BOM plus ``//`` / ``/* */``)."""
    body = text.lstrip("\ufeff")
    try:
        return json.loads(_strip_comments(body))
    except json.JSONDecodeError as error:
        raise SveParseError(f"invalid Content Patcher JSON: {error}") from error


def _strip_comments(text: str) -> str:
    """Remove comments while preserving every character inside string literals.

    A naive ``//`` regex breaks URLs such as ``http://x``; the scanner tracks
    string state (and backslash escapes) so those slashes stay untouched.
    Newlines inside block comments are re-emitted to keep JSON error line
    numbers meaningful.
    """
    out: list[str] = []
    index = 0
    length = len(text)
    quote: str | None = None
    while index < length:
        char = text[index]
        if quote is not None:
            out.append(char)
            if char == "\\" and index + 1 < length:
                out.append(text[index + 1])
                index += 2
                continue
            if char == quote:
                quote = None
            index += 1
            continue
        if char in "\"'":
            quote = char
            out.append(char)
            index += 1
            continue
        if char == "/" and index + 1 < length:
            following = text[index + 1]
            if following == "/":
                while index < length and text[index] not in "\r\n":
                    index += 1
                continue
            if following == "*":
                end = text.find("*/", index + 2)
                if end == -1:
                    raise SveParseError("unterminated block comment")
                out.append("\n" * text.count("\n", index, end + 2))
                index = end + 2
                continue
        out.append(char)
        index += 1
    if quote is not None:
        raise SveParseError("unterminated string literal")
    return "".join(out)


def _entries(doc: RawDoc, target: str) -> dict[str, Any]:
    """Merge every ``EditData`` entry block for one game asset, in file order."""
    payload = load_cp_json(doc.content)
    if not isinstance(payload, dict) or "Changes" not in payload:
        raise SveParseError(f"{doc.name}: not a Content Patcher file")
    merged: dict[str, Any] = {}
    for change in payload["Changes"]:
        if change.get("Target") != target:
            continue
        entries = change.get("Entries")
        if entries is None:
            continue
        if not isinstance(entries, dict):
            raise SveParseError(f"{doc.name}: {target} Entries is not an object")
        merged.update(entries)
    return merged


def _shop_offers(raw: dict[str, RawDoc]) -> dict[str, list[dict[str, Any]]]:
    """Index every shop item by its unqualified item id.

    Shop patches come in two shapes: ``Entries`` keyed by shop id whose value
    holds an ``Items`` list (SVE vendors), or ``Entries`` keyed by item id whose
    value is the item itself (vanilla shop edits).
    """
    offers: dict[str, list[dict[str, Any]]] = {}
    for name, doc in raw.items():
        if not name.startswith("shop:"):
            continue
        payload = load_cp_json(doc.content)
        if not isinstance(payload, dict):
            raise SveParseError(f"{name}: not a Content Patcher file")
        for change in payload.get("Changes", []):
            if change.get("Target") != "Data/Shops":
                continue
            for key, value in (change.get("Entries") or {}).items():
                if not isinstance(value, dict):
                    continue
                items = value.get("Items")
                if isinstance(items, list):
                    pairs = [
                        (str(item.get("ItemId") or item.get("ItemID") or ""), item)
                        for item in items
                        if isinstance(item, dict)
                    ]
                else:
                    # Flat vanilla edits key the entry by item id; prefer the
                    # explicit ItemId/ItemID field when the patch has one.
                    item_id = value.get("ItemId") or value.get("ItemID") or key
                    pairs = [(str(item_id), value)]
                for raw_id, item in pairs:
                    item_id = _unqualified(raw_id)
                    if not item_id:
                        continue
                    offers.setdefault(item_id, []).append(
                        {
                            "shop": name,
                            "price": _gold_price(name, item),
                            "trade": item.get("TradeItemId"),
                        }
                    )
    return offers


def _gold_price(shop: str, item: dict[str, Any]) -> int | None:
    """Return the positive gold price, or None for barter/free entries.

    A present but unreadable ``Price`` is an error: guessing it would fabricate
    a cost the snapshot does not contain.
    """
    if "Price" not in item:
        return None
    value = item["Price"]
    if isinstance(value, bool):
        raise SveParseError(f"{shop}: boolean Price {value!r}")
    if isinstance(value, int):
        price = value
    elif isinstance(value, str) and value.strip().lstrip("-").isdigit():
        price = int(value.strip())
    else:
        raise SveParseError(f"{shop}: unreadable Price {value!r}")
    return price if price > 0 else None


def _unqualified(item_id: str) -> str:
    """Strip a type qualifier such as ``(O)`` from an item id."""
    return item_id[3:] if item_id.startswith("(") and ")" in item_id[:4] else item_id


def _is_festival(shop: str) -> bool:
    return any(marker in shop for marker in _FESTIVAL_MARKERS)


def _slug(name: str) -> str:
    return "sve:" + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _crop_name(seed_name: str) -> str:
    for suffix in _SEED_SUFFIXES:
        if seed_name.endswith(" " + suffix):
            return seed_name[: -len(suffix) - 1]
    return seed_name


def _require(entry: dict[str, Any], field: str, seed_id: str) -> Any:
    if field not in entry:
        raise SveParseError(f"{seed_id}: missing {field}")
    return entry[field]


def _int_field(entry: dict[str, Any], field: str, seed_id: str) -> int:
    value = _require(entry, field, seed_id)
    if not isinstance(value, int) or isinstance(value, bool):
        raise SveParseError(f"{seed_id}: {field} is not an integer: {value!r}")
    return value


def _effective_stacks(raw_min: int, raw_max: int) -> tuple[int, int]:
    """Apply the game's harvest-quantity rule to the mod's stack fields.

    ``Crop.Harvest`` starts at one unit and only rolls a range when
    ``HarvestMinStack > 1`` or ``max(HarvestMinStack, HarvestMaxStack) > 1``, so
    the explicit ``0/0`` SVE writes means "one unit", not zero.
    """
    if raw_min < 0 or raw_max < 0:
        raise SveParseError(f"negative harvest stack {raw_min}/{raw_max}")
    maximum = max(raw_min, raw_max)
    if raw_min > 1 or maximum > 1:
        return raw_min, maximum
    return 1, 1


def _artisan_product(
    category: Any, obj_type: Any, notes: list[str]
) -> str | None:
    """Map the produce object to its artisan product without guessing.

    The game category is authoritative; the ``Type`` string covers objects that
    omit it. A disagreement is reported and left unset rather than resolved by
    picking a side.
    """
    if isinstance(category, str) and category.strip().lstrip("-").isdigit():
        category = int(category)
    has_category = isinstance(category, int) and category in _CATEGORY_ARTISAN
    has_type = isinstance(obj_type, str) and obj_type in _TYPE_ARTISAN
    if has_category and has_type:
        from_category = _CATEGORY_ARTISAN[category]
        from_type = _TYPE_ARTISAN[obj_type]
        if from_category != from_type:
            notes.append(
                f"object Category {category} and Type {obj_type!r} disagree; "
                "artisan product left unset"
            )
            return None
    if has_category:
        return _CATEGORY_ARTISAN[category]
    if has_type:
        return _TYPE_ARTISAN[obj_type]
    notes.append(
        f"object Category {category!r}/Type {obj_type!r} is not fruit, "
        "vegetable, or flower; artisan product left unset"
    )
    return None


def _produce_price(produce_id: str, entry: dict[str, Any]) -> int:
    if "Price" not in entry:
        raise SveParseError(f"{produce_id}: missing Price")
    value = entry["Price"]
    if isinstance(value, bool):
        raise SveParseError(f"{produce_id}: boolean Price {value!r}")
    if isinstance(value, int):
        price = value
    elif isinstance(value, str) and value.strip().isdigit():
        price = int(value.strip())
    else:
        raise SveParseError(f"{produce_id}: unreadable Price {value!r}")
    if price <= 0:
        raise SveParseError(f"{produce_id}: non-positive Price {price}")
    return price


def _seed_note(
    seed_id: str, offers: list[dict[str, Any]], notes: list[str]
) -> None:
    note = f"seed {seed_id} has no gold price"
    if offers:
        shops = ", ".join(sorted({offer["shop"] for offer in offers}))
        trades = sorted(
            f"{offer['shop']}: {offer['trade']}"
            for offer in offers
            if offer["trade"]
        )
        note += f"; non-gold offers at {shops}"
        if trades:
            note += f" ({'; '.join(trades)})"
    else:
        note += " and no fetched shop sells it"
    notes.append(note)


def parse_sve_crops(raw: dict[str, RawDoc]) -> list[Crop]:
    """Build one `Crop` per SVE seed entry from the pinned raw envelopes.

    `raw` is `load_raw_dir(Path("data/raw/sve"))`: ``crops`` and ``objects`` are
    Content Patcher patches, ``manifest`` pins the version, and every
    ``shop:...`` document supplies gold seed prices. Provenance comes from the
    envelopes, so a re-fetch without code changes is auditable.
    """
    for key in ("crops", "objects", "manifest"):
        if key not in raw:
            raise SveParseError(f"missing raw document {key!r}")

    crops_doc = raw["crops"]
    objects = _entries(raw["objects"], "Data/Objects")
    seed_entries = _entries(crops_doc, "Data/Crops")
    if not seed_entries:
        raise SveParseError(f"{crops_doc.name}: no Data/Crops entries")

    manifest = load_cp_json(raw["manifest"].content)
    version = manifest.get("Version")
    source_version = raw["manifest"].source_version
    if not isinstance(version, str) or not source_version.startswith(version + "@"):
        raise SveParseError(
            f"manifest version {version!r} does not match {source_version!r}"
        )

    missing_seed_objects = sorted(
        seed_id for seed_id in seed_entries if not isinstance(objects.get(seed_id), dict)
    )
    if missing_seed_objects:
        raise SveParseError(
            "seed items missing from Data/Objects: " + ", ".join(missing_seed_objects)
        )

    # Resolve every produce item before building rows: one error lists all gaps.
    produce_errors: list[str] = []
    produce: dict[str, dict[str, Any]] = {}
    for seed_id, entry in seed_entries.items():
        produce_id = _unqualified(str(_require(entry, "HarvestItemId", seed_id)))
        item = objects.get(produce_id)
        if not isinstance(item, dict):
            produce_errors.append(f"{seed_id}: unknown produce item {produce_id}")
            continue
        try:
            _produce_price(produce_id, item)
        except SveParseError as error:
            produce_errors.append(str(error))
            continue
        produce[seed_id] = item
    if produce_errors:
        raise SveParseError(
            "unresolved SVE produce prices: " + "; ".join(produce_errors)
        )

    offers = _shop_offers(raw)
    crops: list[Crop] = []
    seen: set[str] = set()
    for seed_id, entry in seed_entries.items():
        seed_name = _crop_name(objects[seed_id]["Name"])
        crop_id = _slug(seed_name)
        if crop_id in seen:
            raise SveParseError(f"duplicate crop id {crop_id} from {seed_id}")
        seen.add(crop_id)

        produce_item = produce[seed_id]
        produce_id = _unqualified(str(entry["HarvestItemId"]))
        produce_name = produce_item.get("Name")
        if not isinstance(produce_name, str) or not produce_name:
            raise SveParseError(f"{produce_id}: missing object Name")

        notes: list[str] = []
        crop_offers = offers.get(seed_id, [])
        prices = [
            offer["price"] for offer in crop_offers if offer["price"] is not None
        ]
        if prices:
            seed_price: int | None = min(prices)
            festival = all(_is_festival(offer["shop"]) for offer in crop_offers)
            availability = "festival" if festival else "shop"
            cheapest = min(
                (offer for offer in crop_offers if offer["price"] is not None),
                key=lambda offer: offer["price"],
            )
            notes.append(
                f"seed {seed_id} sold at {cheapest['shop']} for {seed_price}"
            )
        else:
            seed_price = None
            availability = "festival" if crop_offers and all(
                _is_festival(offer["shop"]) for offer in crop_offers
            ) else "rare"
            _seed_note(seed_id, crop_offers, notes)

        seasons_raw = _require(entry, "Seasons", seed_id)
        if not isinstance(seasons_raw, list) or not seasons_raw:
            raise SveParseError(f"{seed_id}: empty Seasons")
        seasons = tuple(str(season).lower() for season in seasons_raw)
        unknown = [season for season in seasons if season not in SEASONS]
        if unknown:
            raise SveParseError(f"{seed_id}: unknown seasons {unknown}")

        phases_raw = _require(entry, "DaysInPhase", seed_id)
        if not isinstance(phases_raw, list) or not phases_raw:
            raise SveParseError(f"{seed_id}: empty DaysInPhase")
        if not all(isinstance(day, int) and day > 0 for day in phases_raw):
            raise SveParseError(f"{seed_id}: non-positive DaysInPhase {phases_raw}")
        phases = tuple(phases_raw)

        regrow_raw = _require(entry, "RegrowDays", seed_id)
        if not isinstance(regrow_raw, int) or regrow_raw < -1:
            raise SveParseError(f"{seed_id}: invalid RegrowDays {regrow_raw!r}")
        regrow_days = regrow_raw if regrow_raw > 0 else None

        raw_min = _int_field(entry, "HarvestMinStack", seed_id)
        raw_max = _int_field(entry, "HarvestMaxStack", seed_id)
        harvest_min, harvest_max = _effective_stacks(raw_min, raw_max)
        if (raw_min, raw_max) != (harvest_min, harvest_max):
            notes.append(
                f"mod data HarvestMinStack/HarvestMaxStack={raw_min}/{raw_max}; "
                "Crop.Harvest yields one unit, stored 1/1"
            )

        artisan = _artisan_product(
            produce_item.get("Category"), produce_item.get("Type"), notes
        )

        crops.append(
            Crop(
                id=crop_id,
                name=seed_name,
                mod="sve",
                seasons=seasons,
                phases=phases,
                regrow_days=regrow_days,
                seed_price=seed_price,
                availability=availability,
                sell_price=_produce_price(produce_id, produce_item),
                harvest_min=harvest_min,
                harvest_max=harvest_max,
                harvest_max_increase_per_level=float(
                    _require(entry, "HarvestMaxIncreasePerFarmingLevel", seed_id)
                ),
                extra_harvest_chance=float(
                    _require(entry, "ExtraHarvestChance", seed_id)
                ),
                artisan_product=artisan,
                # SVE ships one PNG per object at assets/Items/Objects/<Name>.png;
                # the icon task resolves the concrete path.
                icon=f"{produce_name}.png",
                source_url=crops_doc.source_url,
                source_version=source_version,
                notes="; ".join(notes),
            )
        )
    return crops


__all__ = ["SveParseError", "load_cp_json", "parse_sve_crops"]


if __name__ == "__main__":  # pragma: no cover - manual inspection only
    from pathlib import Path

    from scripts.raw import load_raw_dir

    for crop in parse_sve_crops(load_raw_dir(Path("data/raw/sve"))):
        print(crop.id, crop.seed_price, crop.sell_price, crop.artisan_product, crop.notes)
