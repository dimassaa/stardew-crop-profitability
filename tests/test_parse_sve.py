"""Tests for the SVE Content Patcher parser.

The fixtures are the pinned ``data/raw/sve`` envelopes (manifest 1.15.11 at the
commit recorded in ``data/raw/sve/meta.json``), so every assertion describes
what the mod source said, not what a wiki remembered.
"""

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

from scripts.parse_sve import SveParseError, load_cp_json, parse_sve_crops
from scripts.raw import load_raw_dir

RAW = load_raw_dir(Path("data/raw/sve"))
CROPS = parse_sve_crops(RAW)

# ``code/Items/Crops.json`` -> Changes[0] -> Entries keys, one per seed.
SVE_IDS = {
    "sve:ancient_ferns",
    "sve:butternut_squash",
    "sve:cucumber",
    "sve:fungus",
    "sve:gold_carrot",
    "sve:joja_berry",
    "sve:joja_veggie",
    "sve:shrub",
    "sve:slime",
    "sve:stalk",
    "sve:sweet_potato",
    "sve:void",
}

# Seeds sold for gold in the pinned shop patches. The other seven seeds have no
# gold price (barter or no known source) and must stay None, never 0.
EXPECTED_SEED_PRICES = {
    "sve:butternut_squash": 30,  # shop:vanilla/Pierre
    "sve:cucumber": 75,  # shop:vanilla/Pierre
    "sve:joja_berry": 6500,  # shop:SVE/ZoeyVendor
    "sve:joja_veggie": 600,  # shop:SVE/ZoeyVendor
    "sve:sweet_potato": 45,  # shop:vanilla/Pierre
}

# Entries whose Data/Crops harvest stacks are 0/0. The game's Crop.Harvest only
# rolls a quantity when a stack exceeds 1, so these yield exactly one unit.
RAW_ZERO_STACK_IDS = {
    "sve:butternut_squash",
    "sve:fungus",
    "sve:gold_carrot",
    "sve:stalk",
    "sve:sweet_potato",
    "sve:void",
}


def by_id(crops):
    return {crop.id: crop for crop in crops}


def test_ancient_ferns_matches_source():
    crop = by_id(CROPS)["sve:ancient_ferns"]
    assert crop.seasons == ("summer",)
    assert crop.phases == (2, 2, 2, 3, 3)
    assert crop.growth_days() == 12
    assert (crop.harvest_min, crop.harvest_max) == (2, 4)
    assert crop.extra_harvest_chance == pytest.approx(0.05)
    assert crop.regrow_days is None
    assert crop.sell_price == 145
    assert crop.seed_price is None
    assert crop.source_version == RAW["manifest"].source_version
    assert crop.source_url == RAW["crops"].source_url


def test_exact_crop_set():
    crops = parse_sve_crops(RAW)
    assert len(crops) == 12
    assert {crop.id for crop in crops} == SVE_IDS
    assert len({crop.name for crop in crops}) == 12
    for crop in crops:
        assert crop.mod == "sve"
        assert crop.seasons and set(crop.seasons) <= {
            "spring",
            "summer",
            "fall",
            "winter",
        }
        assert crop.growth_days() > 0
        assert crop.sell_price > 0
        assert crop.availability in {"shop", "festival", "rare", "special"}


def test_joja_berry_and_cucumber_match_source():
    # code/Items/Crops.json -> Entries["..._Joja_Berry_Starter"] and
    # Entries["..._Cucumber_Seed"]; prices from Data/Objects and the shops.
    crops = by_id(CROPS)
    berry = crops["sve:joja_berry"]
    assert berry.seasons == ("spring", "summer", "fall")
    assert berry.growth_days() == 25
    assert berry.regrow_days == 4
    assert (berry.harvest_min, berry.harvest_max) == (1, 1)
    assert berry.extra_harvest_chance == pytest.approx(0.15)
    assert berry.seed_price == 6500
    assert berry.sell_price == 650
    assert berry.artisan_product == "wine"

    cucumber = crops["sve:cucumber"]
    assert cucumber.seasons == ("spring",)
    assert cucumber.phases == (1, 2, 3, 3, 3)
    assert cucumber.regrow_days == 2
    assert (cucumber.harvest_min, cucumber.harvest_max) == (2, 3)
    assert cucumber.extra_harvest_chance == pytest.approx(0.2)
    assert cucumber.seed_price == 75
    assert cucumber.sell_price == 35
    assert cucumber.artisan_product == "juice"


def test_zero_stack_entries_are_modeled_as_one_unit():
    # The plan expected HarvestMaxStack == 0 to mean "zero-yield". The pinned
    # file writes 0/0 for six crops, and Crop.Harvest (1.6.x) keeps the count at
    # 1 unless a stack exceeds 1, so the effective counts are 1/1 for all six.
    crops = by_id(CROPS)
    for crop_id in RAW_ZERO_STACK_IDS:
        crop = crops[crop_id]
        assert (crop.harvest_min, crop.harvest_max) == (1, 1)
        assert "0/0" in crop.notes
    assert {crop.id for crop in CROPS if crop.harvest_max == 0} == set()


def test_seed_price_coverage():
    crops = by_id(CROPS)
    priced = {
        crop_id: crop.seed_price
        for crop_id, crop in crops.items()
        if crop.seed_price is not None
    }
    assert priced == EXPECTED_SEED_PRICES
    assert sum(1 for crop in CROPS if crop.seed_price is not None) == 5
    assert sum(1 for crop in CROPS if crop.seed_price is None) == 7
    for crop in CROPS:
        assert crop.seed_price is None or crop.seed_price > 0
        assert crop.seed_price != 0


def test_artisan_products_follow_produce_category():
    counts = Counter(crop.artisan_product for crop in CROPS)
    assert dict(counts) == {"wine": 4, "juice": 8}


def test_gold_carrot_barter_stays_rare():
    crop = by_id(CROPS)["sve:gold_carrot"]
    assert crop.seed_price is None
    assert crop.availability == "rare"
    # The only source in the snapshot is DesertTrader's barter entry.
    assert "DesertTrader" in crop.notes
    assert "no gold price" in crop.notes


def test_cp_json_handles_comments_and_bom():
    text = '\ufeff{"a": "http://x", // comment\n "b": 2 /* block */}'
    assert load_cp_json(text) == {"a": "http://x", "b": 2}


def test_cp_json_keeps_escaped_quotes_and_backslashes():
    text = '{"a": "say \\"//\\" twice", "b": "c:\\\\path"}'
    assert load_cp_json(text) == {"a": 'say "//" twice', "b": "c:\\path"}


def test_missing_seed_price_is_not_zero():
    raw = {name: doc for name, doc in RAW.items() if not name.startswith("shop:")}
    crops = parse_sve_crops(raw)
    assert crops[0].seed_price is None
    assert "seed" in crops[0].notes.lower()
    assert all(crop.seed_price is None for crop in crops)


def test_unresolved_produce_prices_raise_one_error_listing_ids():
    payload = load_cp_json(RAW["objects"].content)
    entries = next(
        change["Entries"]
        for change in payload["Changes"]
        if change.get("Target") == "Data/Objects"
    )
    del entries["FlashShifter.StardewValleyExpandedCP_Ancient_Fiber"]
    entries["FlashShifter.StardewValleyExpandedCP_Cucumber"]["Price"] = 0
    raw = dict(RAW)
    raw["objects"] = replace(RAW["objects"], content=json.dumps(payload))

    with pytest.raises(SveParseError) as error:
        parse_sve_crops(raw)
    message = str(error.value)
    assert "Ancient_Fiber" in message
    assert "Cucumber" in message
