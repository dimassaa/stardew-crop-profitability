"""Tests for the vanilla crop metadata: seasons, types, and gold/day variants.

The fixtures are the pinned `Crops` page and the pinned per-crop metadata
snapshot, so these assertions describe what the wiki said at those revisions.
No test touches the network; `scripts.fetch_crop_meta` refreshes the snapshot.
"""

import json
from pathlib import Path

import pytest

from scripts.parse_vanilla import ParseError, parse_vanilla_crops

CROPS_ENVELOPE = json.loads(
    Path("data/raw/vanilla/crops.json").read_text(encoding="utf-8")
)
META_ENVELOPE = json.loads(
    Path("data/raw/vanilla/crop_meta.json").read_text(encoding="utf-8")
)
FIXTURE = CROPS_ENVELOPE["content"]
META = json.loads(META_ENVELOPE["content"])
CROPS = parse_vanilla_crops(
    FIXTURE, META, source_version=CROPS_ENVELOPE["source_version"]
)

# Products the crop pages name explicitly; they bypass the type mapping.
OVERRIDES = {"Wheat": "beer", "Hops": "ale", "Coffee Bean": "coffee", "Tea Leaves": "tea"}


def by_name(crops):
    return {crop.name: crop for crop in crops}


def test_coffee_bean_seasons():
    crops = by_name(CROPS)
    assert crops["Coffee Bean"].seasons == ("spring", "summer")
    # The page section and the categories agree for the other multi-season crops.
    assert crops["Corn"].seasons == ("summer", "fall")
    assert crops["Ancient Fruit"].seasons == ("spring", "summer", "fall")


def test_types_feed_artisan_block():
    crops = by_name(CROPS)
    assert crops["Blueberry"].artisan_product == "wine"
    assert crops["Cauliflower"].artisan_product == "juice"
    assert crops["Tulip"].artisan_product is None
    assert crops["Wheat"].artisan_product == "beer"
    assert crops["Hops"].artisan_product == "ale"
    assert crops["Coffee Bean"].artisan_product == "coffee"
    assert crops["Tea Leaves"].artisan_product == "tea"


def test_gpd_variants_kept_in_order():
    crops = by_name(CROPS)
    assert crops["Corn"].wiki_gpd == pytest.approx((1.92, 7.41))
    assert crops["Potato"].wiki_gpd == pytest.approx((5.0, 8.33))
    assert crops["Parsnip"].wiki_gpd == (3.75,)
    # Three printed variants: bought seed, free seed, and free seed + extra yield.
    assert crops["Coffee Bean"].wiki_gpd == pytest.approx((-20.74, 20.77, 25.56))


def test_every_crop_has_a_metadata_entry():
    assert set(META) == {crop.name for crop in CROPS}
    for name, entry in META.items():
        assert entry["categories"], name
        assert entry["lastrevid"] > 0, name
        assert entry["type"] in {"Fruits", "Vegetables", "Flowers", None}, name
    assert META_ENVELOPE["source_version"] == (
        f"meta:{max(entry['lastrevid'] for entry in META.values())}"
    )


def test_only_known_specials_have_no_type():
    # Coffee Bean is a seed, Fiber a resource, Cactus Fruit is only described as
    # forage, and Sweet Gem Berry's page states it is not a fruit or vegetable.
    untyped = {name for name, entry in META.items() if entry["type"] is None}
    assert untyped == {"Cactus Fruit", "Coffee Bean", "Fiber", "Sweet Gem Berry"}


def test_type_drives_every_artisan_product():
    crops = by_name(CROPS)
    by_type = {"Fruits": "wine", "Vegetables": "juice", "Flowers": None, None: None}
    for name, entry in META.items():
        if name in OVERRIDES:
            assert crops[name].artisan_product == OVERRIDES[name], name
        else:
            assert crops[name].artisan_product == by_type[entry["type"]], name


def test_missing_type_is_flagged_in_notes():
    crops = by_name(CROPS)
    for name in ("Cactus Fruit", "Fiber", "Sweet Gem Berry"):
        assert "no fruit/vegetable/flower type" in crops[name].notes, name


def test_provenance_survives_metadata():
    for crop in CROPS:
        assert crop.source_version == CROPS_ENVELOPE["source_version"]


def test_metadata_entry_is_required_when_meta_is_given():
    broken = dict(META)
    del broken["Parsnip"]
    with pytest.raises(ParseError, match="Parsnip: no crop_meta entry"):
        parse_vanilla_crops(FIXTURE, broken)


def test_unknown_type_raises():
    broken = {name: dict(entry) for name, entry in META.items()}
    broken["Parsnip"]["type"] = "Fruit"
    with pytest.raises(ParseError, match="Parsnip: unknown crop type"):
        parse_vanilla_crops(FIXTURE, broken)
