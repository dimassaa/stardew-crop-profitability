"""Merge the vanilla and SVE parsers into one schema-checked crop dataset.

The two parsers speak different raw formats but produce the same `Crop` type,
so this module is the only place that knows both source directories exist.
`write_dataset` is the hand-off to every later task: the JSON file is read back
by `load_crops`, and the CSV is a flat view for inspection. Both carry the same
columns in the same order.

Sequence fields (`seasons`, `phases`, `wiki_gpd`) are written to CSV as JSON
strings because `wiki_gpd` is a variable-length tuple of printed variants, not a
fixed pair; joining with a delimiter would lose the distinction between "no
printed value" and "empty". The JSON file is the lossless representation.

Schema checks are deliberately separate from parsing: a parser can be right
about its source and still produce a dataset that violates the cross-source
contract (duplicate ids, an availability label outside the allowlist, a mod
count drifting after a re-fetch).
"""

import csv
import json
from collections import Counter
from dataclasses import asdict, fields
from pathlib import Path

from scripts.parse_sve import parse_sve_crops
from scripts.parse_vanilla import parse_vanilla_crops
from scripts.raw import load_raw, load_raw_dir
from scripts.types import Crop

ROOT = Path(__file__).resolve().parent.parent
VANILLA_RAW = ROOT / "data" / "raw" / "vanilla"
SVE_RAW = ROOT / "data" / "raw" / "sve"
PROCESSED = ROOT / "data" / "processed"
CROPS_JSON = PROCESSED / "crops.json"
CROPS_CSV = PROCESSED / "crops.csv"

SEASONS = ("spring", "summer", "fall", "winter")
MODS = ("vanilla", "sve")
AVAILABILITY = ("shop", "festival", "rare", "special")
ARTISAN_PRODUCTS = ("wine", "juice", "beer", "ale", "coffee", "tea")
MIN_VANILLA_ROWS = 30
SVE_ROWS = 12

# Columns are the dataclass fields verbatim so a JSON key always has a CSV
# column of the same name.
COLUMNS = tuple(field.name for field in fields(Crop))
_SEQUENCE_COLUMNS = ("seasons", "phases", "wiki_gpd")


def build_crops() -> list[Crop]:
    """Parse both pinned sources and return one list sorted by `(mod, name)`.

    The vanilla metadata envelope wraps the per-name dict the parser expects
    (`{name: {"categories": [...], "lastrevid": N, "type": ...}}`); the extra
    `lastrevid` key is provenance the parser ignores. The page revision itself
    comes from the `crops` envelope so `Crop.source_version` stays pinned even
    if the metadata snapshot is refreshed separately.
    """
    crops_doc = load_raw(VANILLA_RAW / "crops.json")
    meta_doc = load_raw(VANILLA_RAW / "crop_meta.json")
    meta = json.loads(meta_doc.content)
    vanilla = parse_vanilla_crops(
        crops_doc.content, meta, source_version=crops_doc.source_version
    )
    sve = parse_sve_crops(load_raw_dir(SVE_RAW))
    return sorted(vanilla + sve, key=lambda crop: (crop.mod, crop.name))


def load_crops(path: Path = CROPS_JSON) -> list[Crop]:
    """Read a dataset written by `write_dataset` back into frozen `Crop` rows.

    JSON has no tuples, so `seasons`, `phases`, and `wiki_gpd` are restored to
    their tuple form; without that, the loaded rows would not compare equal to
    the parsed ones and the model's immutability contract would be weakened.
    """
    rows = json.loads(path.read_text(encoding="utf-8"))
    crops: list[Crop] = []
    for row in rows:
        data = dict(row)
        for column in ("seasons", "phases"):
            data[column] = tuple(data[column])
        if data["wiki_gpd"] is not None:
            data["wiki_gpd"] = tuple(data["wiki_gpd"])
        crops.append(Crop(**data))
    return crops


def _csv_value(value: object) -> object:
    if value is None:
        return ""
    if isinstance(value, tuple):
        return json.dumps(list(value), ensure_ascii=False)
    return value


def write_dataset(crops: list[Crop], out_dir: Path = PROCESSED) -> None:
    """Write `crops.json` and `crops.csv` with identical columns and row order.

    The caller owns the order; no sorting happens here, so a test can prove
    `write_dataset` → `load_crops` round-trips the exact list it was given.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = [asdict(crop) for crop in crops]
    (out_dir / "crops.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    with (out_dir / "crops.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(COLUMNS)
        for row in rows:
            writer.writerow(
                _csv_value(row[column]) if column in _SEQUENCE_COLUMNS else row[column]
                for column in COLUMNS
            )


def check_schema(crops: list[Crop]) -> list[str]:
    """Return human-readable schema issues; an empty list means the dataset is valid.

    Dataset-level checks (row counts per mod) only run on the full merged
    dataset, so a unit test passing a single synthetic crop still exercises the
    per-row rules without tripping "vanilla >= 30".
    """
    issues: list[str] = []
    ids: Counter[str] = Counter()
    names: Counter[tuple[str, str]] = Counter()
    mods: Counter[str] = Counter()

    for crop in crops:
        ids[crop.id] += 1
        names[(crop.mod, crop.name)] += 1
        mods[crop.mod] += 1

        if crop.mod not in MODS:
            issues.append(f"{crop.id}: unknown mod {crop.mod!r}")
        if not crop.seasons:
            issues.append(f"{crop.id}: seasons is empty")
        elif not set(crop.seasons) <= set(SEASONS):
            issues.append(f"{crop.id}: invalid seasons {crop.seasons!r}")
        if not crop.phases or any(phase <= 0 for phase in crop.phases):
            issues.append(f"{crop.id}: phases must be positive integers, got {crop.phases!r}")
        if crop.sell_price <= 0:
            issues.append(f"{crop.id}: sell_price must be positive, got {crop.sell_price}")
        if crop.seed_price is not None and crop.seed_price <= 0:
            issues.append(
                f"{crop.id}: seed_price must be positive or None, got {crop.seed_price}"
            )
        if not 1 <= crop.harvest_min <= crop.harvest_max:
            issues.append(
                f"{crop.id}: harvest range must satisfy 1 <= min <= max, got "
                f"{crop.harvest_min}/{crop.harvest_max}"
            )
        if not 0.0 <= crop.extra_harvest_chance < 1.0:
            issues.append(
                f"{crop.id}: extra_harvest_chance outside [0, 1), got "
                f"{crop.extra_harvest_chance}"
            )
        if crop.availability not in AVAILABILITY:
            issues.append(f"{crop.id}: unknown availability {crop.availability!r}")
        if crop.artisan_product is not None and crop.artisan_product not in ARTISAN_PRODUCTS:
            issues.append(f"{crop.id}: unknown artisan_product {crop.artisan_product!r}")
        if not crop.source_url or not crop.source_version:
            issues.append(f"{crop.id}: provenance is incomplete")

    for crop_id, count in ids.items():
        if count > 1:
            issues.append(f"{crop_id}: duplicate id ({count} rows)")
    for (mod, name), count in names.items():
        if count > 1:
            issues.append(f"{mod}:{name}: duplicate (mod, name) ({count} rows)")

    if mods["vanilla"] < MIN_VANILLA_ROWS:
        issues.append(f"vanilla: expected >= {MIN_VANILLA_ROWS} rows, got {mods['vanilla']}")
    if mods["sve"] != SVE_ROWS:
        issues.append(f"sve: expected exactly {SVE_ROWS} rows, got {mods['sve']}")
    return issues


def main() -> None:
    crops = build_crops()
    issues = check_schema(crops)
    mods = Counter(crop.mod for crop in crops)
    artisan = Counter(crop.artisan_product for crop in crops)

    print(f"total rows: {len(crops)}")
    print(f"vanilla: {mods['vanilla']}  sve: {mods['sve']}")
    print(f"seed_price None: {sum(1 for crop in crops if crop.seed_price is None)}")
    print(
        "artisan_product: "
        + "  ".join(
            f"{product or 'none'}={count}"
            for product, count in sorted(artisan.items(), key=lambda item: item[0] or "")
        )
    )
    if issues:
        print(f"schema issues: {len(issues)}")
        for issue in issues:
            print(f"  {issue}")
        # Writing a dataset that already failed the cross-source contract would
        # make every downstream task build on known-bad input.
        raise SystemExit(1)

    print("schema issues: none")
    write_dataset(crops)
    print(f"wrote {CROPS_JSON.relative_to(ROOT)} and {CROPS_CSV.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
