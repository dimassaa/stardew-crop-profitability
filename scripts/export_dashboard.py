"""Build the offline dashboard data pack from the validated crop dataset.

The pack exists so the browser never reimplements the model: harvest
schedules, seed-cost timing, quality EV, Tiller, Artisan, and aging are all
computed by `scripts.model` at export time. The page only multiplies units by
unit price, adds the one-item quality bonus, and subtracts seed costs.

`metrics_sample.json` is the parity oracle: twenty rows computed with
`simulate` here are recomputed in JavaScript from the pack by
`tests/test_dashboard_math.mjs`, so any drift between exporter and UI fails a
test instead of silently changing a number on screen.

Real shapes from the dataset drive the keys:

* `sims` uses `<cropId>|<season>|<growthVariant>`; a crop whose four seasons
  are all plantable is simulated once from spring over 112 days and filed
  under `year_round`.
* `prices` uses `<cropId>|<fertilizer>|<tiller>|<processing>|<artisan>`.
  Unsupported machine products are omitted rather than exported as zero.
* A seed with no gold price exports `seedPrice: null` and no seed costs; the
  UI keeps such crops out of net rankings and shows them only in gross mode.
"""

from __future__ import annotations

import json
import re
import sys
from hashlib import sha256
from pathlib import Path

from scripts.build_dataset import load_crops
from scripts.model import (
    PROCESSING_MODES,
    QUALITY_MULT,
    Scenario,
    UnsupportedProcessing,
    _base_units,
    artisan_rows,
    artisan_value,
    expected_units,
    quality_distribution,
    quality_multiplier,
    simulate,
)
from scripts.types import Crop

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"
DASHBOARD = ROOT / "dashboard"
DATA_JS = DASHBOARD / "data.js"
SAMPLE_JSON = PROCESSED / "metrics_sample.json"
ECHARTS = DASHBOARD / "vendor" / "echarts.min.js"
ICONS_JSON = PROCESSED / "icons.json"
REPORT_MD = PROCESSED / "validation_report.md"
VANILLA_META = ROOT / "data" / "raw" / "vanilla" / "meta.json"
SVE_META = ROOT / "data" / "raw" / "sve" / "meta.json"
SVE_MANIFEST = ROOT / "data" / "raw" / "sve" / "manifest.json"

SEASON_KEYS = ("spring", "summer", "fall", "year_round")
TILLABLE_TILES = 3427
CROP_ICON_PREFIX = "assets/icons/"
GROWTH_VARIANTS = {
    "plain": Scenario(),
    "speed": Scenario(speed_gro=True),
    "agri": Scenario(agriculturist=True),
    "speed+agri": Scenario(speed_gro=True, agriculturist=True),
}
FERTILIZERS = ("none", "quality", "deluxe")
DATA_JS_PREFIX = "window.CROP_DATA = "
MAX_DATA_BYTES = 2_000_000

# Twenty parity rows covering the axes the UI can combine: single- and
# multi-harvest, multi-season, processed, year-round, gross-only, SVE, and
# every callable profession toggle. Seasons are the pack's season keys.
SAMPLE_SCENARIOS = (
    ("vanilla:potato", "spring", Scenario(fertilizer="deluxe")),
    ("vanilla:blueberry", "summer", Scenario(fertilizer="deluxe", tiller=True)),
    ("vanilla:cranberries", "fall", Scenario(fertilizer="deluxe", tiller=True)),
    ("vanilla:corn", "summer", Scenario(fertilizer="quality")),
    (
        "vanilla:corn",
        "fall",
        Scenario(fertilizer="quality", speed_gro=True, agriculturist=True),
    ),
    ("vanilla:starfruit", "summer", Scenario(fertilizer="deluxe", processing="keg", artisan=True)),
    ("vanilla:melon", "summer", Scenario(fertilizer="quality", processing="keg_aged", artisan=True, aging=True)),
    ("vanilla:ancient_fruit", "spring", Scenario(fertilizer="deluxe")),
    ("vanilla:tea_leaves", "year_round", Scenario()),
    ("vanilla:fiber", "year_round", Scenario()),
    ("vanilla:hops", "summer", Scenario(fertilizer="deluxe", processing="keg", artisan=True)),
    ("vanilla:wheat", "summer", Scenario(fertilizer="quality", processing="keg", artisan=True)),
    ("vanilla:pumpkin", "fall", Scenario(fertilizer="deluxe", processing="jar", artisan=True)),
    ("vanilla:tomato", "summer", Scenario(fertilizer="quality", agriculturist=True)),
    ("vanilla:grape", "fall", Scenario(fertilizer="deluxe", processing="keg_aged", artisan=True, aging=True)),
    ("vanilla:sweet_gem_berry", "fall", Scenario(fertilizer="quality")),
    ("vanilla:pineapple", "summer", Scenario(fertilizer="deluxe", tiller=True)),
    ("sve:joja_berry", "summer", Scenario(fertilizer="deluxe", processing="keg", artisan=True)),
    ("sve:butternut_squash", "summer", Scenario(fertilizer="deluxe", processing="jar", artisan=True)),
    ("sve:cucumber", "spring", Scenario(fertilizer="quality", agriculturist=True)),
)


def growth_variant(scenario: Scenario) -> str:
    """Map a scenario to the packed growth-schedule key."""
    if scenario.speed_gro and scenario.agriculturist:
        return "speed+agri"
    if scenario.speed_gro:
        return "speed"
    if scenario.agriculturist:
        return "agri"
    return "plain"


def price_key(
    crop_id: str, fertilizer: str, tiller: bool, processing: str, artisan: bool
) -> str:
    """Canonical price key shared with the JS lookup."""
    return f"{crop_id}|{fertilizer}|{str(tiller).lower()}|{processing}|{str(artisan).lower()}"


def sim_key(crop_id: str, season: str, variant: str) -> str:
    return f"{crop_id}|{season}|{variant}"


def _r(value: float, digits: int = 4) -> float:
    return round(float(value), digits)


def _load_pack(path: Path = DATA_JS) -> dict:
    """Parse `window.CROP_DATA = {...};` back into a dict."""
    text = path.read_text(encoding="utf-8").strip()
    if not text.startswith(DATA_JS_PREFIX):
        raise ValueError(f"{path} does not start with {DATA_JS_PREFIX!r}")
    body = text[len(DATA_JS_PREFIX) :].rstrip().rstrip(";")
    return json.loads(body)


def load_data_js(path: Path | str = DATA_JS) -> dict:
    """Public helper used by tests and parity tooling."""
    return _load_pack(Path(path))


def _sim_seasons(crop: Crop) -> list[tuple[str, str]]:
    """Return `(pack season key, model start season)` pairs for one crop.

    Four-season crops are year-round: one 112-day simulation from spring filed
    under `year_round`. Winter-only crops have no pack season because the
    dashboard models the standard farm outdoors; they are listed as gaps.
    """
    if len(crop.seasons) == 4:
        return [("year_round", "spring")]
    return [
        (season, season)
        for season in crop.seasons
        if season in ("spring", "summer", "fall")
    ]


def _seed_costs(crop: Crop, harvest_days: list[int]) -> list[dict]:
    """When each seed is paid: day 1, then on the harvest that frees the tile.

    A single-harvest crop is replanted the same day it is harvested, so seed 2
    is paid on harvest 1's day. A regrow crop pays one seed for the whole
    window. Unknown seed prices produce an empty list, never a zero cost.
    """
    if crop.seed_price is None or not harvest_days:
        return []
    price = float(crop.seed_price)
    if crop.regrow_days:
        return [{"day": 1, "amount": price}]
    costs = [{"day": 1, "amount": price}]
    costs += [{"day": day, "amount": price} for day in harvest_days[:-1]]
    return costs


def _variant_prices(crop: Crop) -> dict[str, dict]:
    """Every supported price entry for one crop, at Farming 10."""
    rows: dict[str, dict] = {}
    for fertilizer in FERTILIZERS:
        ev = quality_multiplier(fertilizer, 10)
        for tiller in (False, True):
            multiplier = 1.10 if tiller else 1.0
            rows[price_key(crop.id, fertilizer, tiller, "raw", False)] = {
                "unitPrice": _r(crop.sell_price * multiplier),
                "stackBonus": _r(crop.sell_price * (ev - 1.0) * multiplier),
                "product": "raw",
                "machineDays": 0,
            }
            for processing in PROCESSING_MODES:
                if processing == "raw":
                    continue
                # A cask ages wine only; exporting `keg_aged` for juice would
                # invent a mechanic the model does not represent.
                if processing == "keg_aged" and crop.artisan_product != "wine":
                    continue
                for artisan in (False, True):
                    try:
                        value, days = artisan_value(
                            crop,
                            processing,
                            artisan=artisan,
                            aging=processing == "keg_aged",
                        )
                    except UnsupportedProcessing:
                        continue
                    product = (
                        crop.artisan_product
                        if processing != "jar"
                        else "jelly/pickles"
                    )
                    rows[price_key(crop.id, fertilizer, tiller, processing, artisan)] = {
                        "unitPrice": _r(value),
                        "stackBonus": 0.0,
                        "product": product,
                        "machineDays": days,
                    }
    return rows


def build_pack(crops: list[Crop], icons: dict[str, str]) -> dict:
    """Assemble the full `window.CROP_DATA` object."""
    quality = {}
    for fertilizer in FERTILIZERS:
        distribution = quality_distribution(fertilizer, 10)
        entry = {name: _r(probability, 6) for name, probability in distribution.items()}
        entry["ev"] = _r(
            sum(distribution[name] * QUALITY_MULT[name] for name in QUALITY_MULT), 6
        )
        quality[fertilizer] = entry

    sims: dict[str, dict] = {}
    prices: dict[str, dict] = {}
    crop_rows: list[dict] = []
    for crop in crops:
        icon_name = icons.get("crops", {}).get(crop.id)
        icon_path = f"{CROP_ICON_PREFIX}{Path(icon_name).name}" if icon_name else ""
        extra_units = expected_units(crop, 10) - _base_units(crop, 10)
        row = {
            "id": crop.id,
            "name": crop.name,
            "mod": crop.mod,
            "icon": icon_path,
            "seasons": list(crop.seasons),
            "growthDays": crop.growth_days(),
            "regrowDays": crop.regrow_days,
            "seedPrice": crop.seed_price,
            "availability": crop.availability,
            "sellPrice": crop.sell_price,
            "baseUnits": _r(expected_units(crop, 10) - extra_units),
            "extraUnits": _r(extra_units),
            "notes": crop.notes,
            "sourceUrl": crop.source_url,
            "sourceVersion": crop.source_version,
        }
        if len(crop.seasons) == 4:
            row["yearRound"] = True
        crop_rows.append(row)

        for season_key, start_season in _sim_seasons(crop):
            for variant, scenario in GROWTH_VARIANTS.items():
                result = simulate(crop, start_season, scenario)
                harvest_days = [harvest.day for harvest in result.harvests]
                sims[sim_key(crop.id, season_key, variant)] = {
                    "windowDays": result.window_days,
                    "feasible": result.feasible,
                    "seedCosts": _seed_costs(crop, harvest_days),
                    "harvests": [
                        {"day": harvest.day, "units": _r(harvest.units, 8)}
                        for harvest in result.harvests
                    ],
                }
        prices.update(_variant_prices(crop))

    artisan = [
        {
            "cropId": row["crop_id"],
            "name": row["name"],
            "product": row["product"],
            "processing": row["processing"],
            "rawValue": _r(row["raw_value"]),
            "processedValue": _r(row["processed_value"]),
            "machineDays": row["machine_days"],
            "upliftPerDay": _r(row["uplift_per_day"]),
        }
        for row in artisan_rows(crops)
    ]

    vanilla_meta = json.loads(VANILLA_META.read_text(encoding="utf-8"))
    sve_meta = json.loads(SVE_META.read_text(encoding="utf-8"))
    manifest = json.loads(
        json.loads(SVE_MANIFEST.read_text(encoding="utf-8"))["content"]
    )
    sources = [
        {
            "name": f"Stardew Valley Wiki — {page['title']}",
            "url": page["source_url"],
            "version": f"revid:{page['revid']}",
        }
        for page in (
            vanilla_meta["pages"]["crops"],
            vanilla_meta["pages"]["fertilizer"],
            vanilla_meta["pages"]["farm_maps"],
        )
    ]
    sources.append(
        {
            "name": f"Stardew Valley Expanded {sve_meta['version']}",
            "url": f"https://github.com/{sve_meta['repo']}/tree/{sve_meta['commit']}",
            "version": sve_meta["commit"],
        }
    )

    report = REPORT_MD.read_text(encoding="utf-8") if REPORT_MD.exists() else ""
    validation = {
        "checked": _report_count(report, "Checked crops"),
        "passed": _report_count(report, "Passed"),
        "skipped": _report_count(report, "Skipped"),
        "failed": _report_count(report, "Failed"),
    }
    winter_only = [crop.id for crop in crops if set(crop.seasons) == {"winter"}]
    echarts_sha = sha256(ECHARTS.read_bytes()).hexdigest() if ECHARTS.exists() else ""
    # Pin the timestamp to the raw snapshot so re-exporting an unchanged
    # dataset produces byte-identical output (no daily git churn).
    generated_at = json.loads(
        (ROOT / "data/raw/sve/meta.json").read_text(encoding="utf-8")
    )["fetched_at"]
    meta = {
        "gameVersion": "1.6.x",
        "sveVersion": manifest.get("Version", ""),
        "generatedAt": generated_at,
        "echartsSha256": echarts_sha,
        "tillableTiles": TILLABLE_TILES,
        "sources": sources,
        "validation": validation,
        "gaps": {
            "outOfWindow": winter_only,
            "missingSeedPrice": [crop.id for crop in crops if crop.seed_price is None],
            "missingIcon": [row["id"] for row in crop_rows if not row["icon"]],
        },
    }

    return {
        "meta": meta,
        "seasons": list(SEASON_KEYS),
        "crops": crop_rows,
        "quality": quality,
        "prices": prices,
        "sims": sims,
        "artisan": artisan,
    }


def _report_count(report: str, label: str) -> int:
    match = re.search(rf"^- {re.escape(label)}: (\d+)", report, re.MULTILINE)
    return int(match.group(1)) if match else 0


def build_sample(crops: list[Crop]) -> list[dict]:
    """Twenty scenario rows computed exactly as the UI combines sims + prices."""
    by_id = {crop.id: crop for crop in crops}
    rows: list[dict] = []
    for crop_id, season, scenario in SAMPLE_SCENARIOS:
        crop = by_id[crop_id]
        result = simulate(crop, season if season != "year_round" else "spring", scenario)
        rows.append(
            {
                "cropId": crop_id,
                "season": season,
                "scenario": {
                    "fertilizer": scenario.fertilizer,
                    "speedGro": scenario.speed_gro,
                    "tiller": scenario.tiller,
                    "agriculturist": scenario.agriculturist,
                    "processing": scenario.processing,
                    "artisan": scenario.artisan,
                    "aging": scenario.aging,
                },
                "net": _r(result.net),
                "netPerDay": _r(result.net_per_day),
            }
        )
    return rows


def export_dashboard(
    crops: list[Crop] | None = None,
    icons: dict | None = None,
    out_path: Path = DATA_JS,
    sample_path: Path = SAMPLE_JSON,
) -> dict:
    """Write the data pack and parity sample; return the pack for inspection."""
    crops = crops if crops is not None else load_crops()
    icons = icons or json.loads(ICONS_JSON.read_text(encoding="utf-8"))
    pack = build_pack(crops, icons)
    payload = json.dumps(pack, ensure_ascii=False, separators=(",", ":"))
    if len(payload.encode("utf-8")) >= MAX_DATA_BYTES:
        raise ValueError(
            f"data pack is {len(payload.encode('utf-8'))} bytes, over the "
            f"{MAX_DATA_BYTES} byte cap"
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(f"{DATA_JS_PREFIX}{payload};", encoding="utf-8")
    sample_path.write_text(
        json.dumps(build_sample(crops), ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
    )
    return pack


def main() -> None:
    pack = export_dashboard()
    size = DATA_JS.stat().st_size
    total = sum(
        path.stat().st_size for path in DASHBOARD.rglob("*") if path.is_file()
    )
    print(
        f"wrote {DATA_JS.relative_to(ROOT)} ({size / 1024:.0f} KiB) and "
        f"{SAMPLE_JSON.relative_to(ROOT)}"
    )
    print(
        f"crops={len(pack['crops'])} sims={len(pack['sims'])} "
        f"prices={len(pack['prices'])} artisan={len(pack['artisan'])}"
    )
    print(f"dashboard total {total / 1024:.0f} KiB; echarts sha256 {pack['meta']['echartsSha256'][:12]}…")
    if pack["meta"]["validation"]["failed"]:
        sys.exit(f"validation has {pack['meta']['validation']['failed']} failures")


if __name__ == "__main__":
    main()
