"""Tests for the merged dataset: schema rules and the JSON round trip.

The real-dataset test parses the pinned `data/raw` snapshots, so it describes
what the two sources actually contain (46 vanilla crops plus 12 SVE crops). No
test touches the network.
"""

import csv
import json

from dataclasses import replace

from scripts.build_dataset import COLUMNS, build_crops, check_schema, load_crops, write_dataset
from scripts.types import Crop


def make_crop(**overrides) -> Crop:
    """A schema-valid row; tests replace only the field under test."""
    base = dict(
        id="vanilla:test",
        name="Test",
        mod="vanilla",
        seasons=("spring",),
        phases=(1, 2, 3),
        regrow_days=None,
        seed_price=20,
        availability="shop",
        sell_price=50,
        harvest_min=1,
        harvest_max=1,
        harvest_max_increase_per_level=0.0,
        extra_harvest_chance=0.0,
        artisan_product="juice",
        icon="Test.png",
        source_url="https://stardewvalleywiki.com/Crops",
        source_version="revid:1",
        notes="",
        wiki_gpd=(3.75,),
    )
    return Crop(**{**base, **overrides})


def test_schema_rejects_zero_seed_price():
    bad = replace(make_crop(), seed_price=0)
    assert any("seed_price" in issue for issue in check_schema([bad]))


def test_real_dataset_has_both_mods():
    crops = build_crops()
    assert {crop.mod for crop in crops} == {"vanilla", "sve"}
    assert check_schema(crops) == []


def test_write_dataset_round_trips_ids_and_key_fields(tmp_path):
    crops = build_crops()
    write_dataset(crops, tmp_path)

    loaded = load_crops(tmp_path / "crops.json")
    assert [crop.id for crop in loaded] == [crop.id for crop in crops]
    assert loaded == crops

    with (tmp_path / "crops.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert tuple(rows[0]) == COLUMNS
    assert len(rows) == len(crops) + 1
    # Variant tuples survive as JSON strings rather than a lossy join; SVE rows
    # print no gold/day on the wiki, so pick a vanilla row that has a value.
    index = next(i for i, crop in enumerate(crops) if crop.wiki_gpd)
    parsed = json.loads(rows[index + 1][COLUMNS.index("wiki_gpd")])
    assert tuple(parsed) == crops[index].wiki_gpd
