"""Tests for the vanilla `Crops` wikitext parser.

The fixture is the pinned raw snapshot, so these assertions are the contract
between the wiki page (revision 193979) and the canonical Crop rows.
"""

import json
from pathlib import Path

import pytest

from scripts.parse_vanilla import ParseError, parse_vanilla_crops

ENVELOPE = json.loads(Path("data/raw/vanilla/crops.json").read_text(encoding="utf-8"))
FIXTURE = ENVELOPE["content"]
CROPS = parse_vanilla_crops(FIXTURE, source_version=ENVELOPE["source_version"])

EXPECTED_NAMES = {
    "Amaranth",
    "Ancient Fruit",
    "Artichoke",
    "Beet",
    "Blue Jazz",
    "Blueberry",
    "Bok Choy",
    "Broccoli",
    "Cactus Fruit",
    "Carrot",
    "Cauliflower",
    "Coffee Bean",
    "Corn",
    "Cranberries",
    "Eggplant",
    "Fairy Rose",
    "Fiber",
    "Garlic",
    "Grape",
    "Green Bean",
    "Hops",
    "Hot Pepper",
    "Kale",
    "Melon",
    "Parsnip",
    "Pineapple",
    "Poppy",
    "Potato",
    "Powdermelon",
    "Pumpkin",
    "Radish",
    "Red Cabbage",
    "Rhubarb",
    "Starfruit",
    "Strawberry",
    "Summer Spangle",
    "Summer Squash",
    "Sunflower",
    "Sweet Gem Berry",
    "Taro Root",
    "Tea Leaves",
    "Tomato",
    "Tulip",
    "Unmilled Rice",
    "Wheat",
    "Yam",
}


def by_name(crops):
    return {crop.name: crop for crop in crops}


def test_pinned_crop_set():
    assert len(CROPS) == len(EXPECTED_NAMES) == 46
    assert {crop.name for crop in CROPS} == EXPECTED_NAMES
    assert len({crop.id for crop in CROPS}) == len(CROPS)


def test_parsnip():
    c = by_name(CROPS)["Parsnip"]
    assert (c.phases, c.seed_price, c.sell_price) == ((1, 1, 1, 1), 20, 35)
    assert c.wiki_gpd == (3.75,)


def test_potato_extra_units():
    c = by_name(CROPS)["Potato"]
    assert c.extra_harvest_chance == pytest.approx(0.2)
    assert c.growth_days() == 6 and c.harvest_min == 1 and c.harvest_max == 1
    assert c.wiki_gpd == pytest.approx((5.0, 8.33))


def test_blueberry_and_corn():
    crops = by_name(CROPS)
    assert (crops["Blueberry"].regrow_days, crops["Blueberry"].harvest_min) == (4, 3)
    assert crops["Corn"].seasons == ("summer", "fall")
    assert crops["Ancient Fruit"].growth_days() == 28


def test_every_row_is_sane():
    assert len(CROPS) >= 30
    for c in CROPS:
        assert c.growth_days() > 0 and c.sell_price > 0 and c.seasons
        assert 0 <= c.extra_harvest_chance < 1
        assert c.availability in {"shop", "festival", "rare", "special"}


def test_availability_labels():
    crops = by_name(CROPS)
    assert crops["Parsnip"].availability == "shop"
    assert crops["Strawberry"].availability == "festival"
    assert crops["Ancient Fruit"].availability == "special"


def test_provenance_is_pinned():
    for crop in CROPS:
        assert crop.mod == "vanilla"
        assert crop.source_url == "https://stardewvalleywiki.com/Crops"
        assert crop.source_version == ENVELOPE["source_version"]
        assert crop.id == "vanilla:" + crop.name.lower().replace(" ", "_")


def test_unversioned_call_is_marked():
    # Bare wikitext has no envelope, so the revision is explicitly unpinned.
    assert parse_vanilla_crops(FIXTURE)[0].source_version == "revid:unpinned"


def test_growth_matches_printed_total():
    crops = by_name(CROPS)
    assert crops["Corn"].phases == (2, 3, 3, 3, 3) and crops["Corn"].growth_days() == 14
    assert crops["Tea Leaves"].phases == (10, 10) and crops["Tea Leaves"].growth_days() == 20
    # Two printed variants (irrigated/unirrigated); the unirrigated column wins.
    assert crops["Unmilled Rice"].growth_days() == 8
    assert crops["Taro Root"].growth_days() == 10
    assert "irrigated" not in crops["Unmilled Rice"].notes


def test_multi_season_prose():
    crops = by_name(CROPS)
    assert crops["Wheat"].seasons == ("summer", "fall")
    assert crops["Sunflower"].seasons == ("summer", "fall")
    assert crops["Ancient Fruit"].seasons == ("spring", "summer", "fall")
    # Coffee Bean's section prints no season list; the intro does not either.
    assert crops["Coffee Bean"].seasons == ("spring",)
    assert "multi-season" in crops["Coffee Bean"].notes


def test_seed_sources_and_prices():
    crops = by_name(CROPS)
    assert (crops["Parsnip"].seed_price, crops["Parsnip"].availability) == (20, "shop")
    assert (crops["Starfruit"].seed_price, crops["Starfruit"].availability) == (400, "shop")
    assert (crops["Sunflower"].seed_price, crops["Sunflower"].availability) == (200, "shop")
    assert (crops["Strawberry"].seed_price, crops["Strawberry"].availability) == (100, "festival")
    assert (crops["Sweet Gem Berry"].seed_price, crops["Sweet Gem Berry"].availability) == (
        1000,
        "rare",
    )
    assert (crops["Coffee Bean"].seed_price, crops["Coffee Bean"].availability) == (2500, "rare")


def test_unprinted_seed_source_is_not_a_zero_or_a_shop():
    # Not sold anywhere the page prints: the price must stay None, and the row
    # must not be relabelled as a shop crop just because shops exist.
    for name in ("Carrot", "Summer Squash", "Broccoli", "Powdermelon"):
        crop = by_name(CROPS)[name]
        assert crop.seed_price is None, name
        assert crop.availability != "shop", name
        assert "seed source not printed" in crop.notes, name


def test_barter_and_crafted_seeds_have_no_price():
    crops = by_name(CROPS)
    for name in ("Pineapple", "Taro Root"):
        assert crops[name].seed_price is None and crops[name].availability == "rare"
        assert "Island Trader barter" in crops[name].notes
    for name in ("Ancient Fruit", "Fiber", "Tea Leaves"):
        assert crops[name].seed_price is None and crops[name].availability == "special"


def test_harvest_units_and_extra_chance():
    crops = by_name(CROPS)
    assert (crops["Cranberries"].harvest_min, crops["Cranberries"].harvest_max) == (2, 2)
    assert crops["Cranberries"].extra_harvest_chance == pytest.approx(0.10)
    assert (crops["Coffee Bean"].harvest_min, crops["Coffee Bean"].harvest_max) == (4, 4)
    assert (crops["Fiber"].harvest_min, crops["Fiber"].harvest_max) == (4, 7)
    assert crops["Fiber"].extra_harvest_chance == pytest.approx(0.01)
    assert crops["Eggplant"].extra_harvest_chance == pytest.approx(0.002)
    # The sunflower prose prints 0-2 *seeds*; that is a by-product, not the crop.
    assert (crops["Sunflower"].harvest_min, crops["Sunflower"].harvest_max) == (1, 1)


def test_wiki_gpd_values():
    crops = by_name(CROPS)
    assert crops["Corn"].wiki_gpd == (1.92, 7.41)
    assert crops["Unmilled Rice"].wiki_gpd == (-1.25, -1.67)
    assert crops["Strawberry"].wiki_gpd == (20.83, 11.67)
    # Fiber and Tea Leaves print no gold-per-day cell.
    assert crops["Fiber"].wiki_gpd is None and crops["Tea Leaves"].wiki_gpd is None
    # Coffee Bean prints three variants; every printed value is kept.
    assert crops["Coffee Bean"].wiki_gpd == pytest.approx((-20.74, 20.77, 25.56))
    assert "3 gold/day values" in crops["Coffee Bean"].notes


def test_keg_products_come_from_the_page():
    crops = by_name(CROPS)
    assert crops["Wheat"].artisan_product == "beer"
    assert crops["Hops"].artisan_product == "ale"
    assert crops["Coffee Bean"].artisan_product == "coffee"
    assert crops["Tea Leaves"].artisan_product == "tea"
    # Wine/juice need the game's fruit/vegetable category, which this page
    # never prints: unset, not guessed.
    assert crops["Parsnip"].artisan_product is None
    assert crops["Starfruit"].artisan_product is None


def test_missing_growth_raises():
    broken = FIXTURE.replace("|Total: 4 days\n|{{Price|3.75}}/d", "|{{Price|3.75}}/d", 1)
    with pytest.raises(ParseError, match="Parsnip: growth time"):
        parse_vanilla_crops(broken)


def test_unknown_seed_vendor_raises():
    broken = FIXTURE.replace(
        "[[Pierre's General Store|Pierre's]]: {{Price|20}}<br />"
        "[[File:Morris Icon.png|24px|link=]] [[JojaMart]]: {{Price|25}}",
        "[[File:Karg Icon.png|24px|link=]] [[Karg]]: {{Price|20}}",
        1,
    )
    with pytest.raises(ParseError, match="Parsnip"):
        parse_vanilla_crops(broken)


def test_duplicate_season_sections_merge():
    # Corn is listed only under Summer in this revision, so duplicate a section
    # verbatim under Fall and confirm the merge unions seasons without duplicates.
    summer = FIXTURE[FIXTURE.index("===[[File:Corn.png]]") : FIXTURE.index("===[[File:Hops.png]]")]
    fall_marker = "==Fall Crops=="
    duplicated = FIXTURE.replace(fall_marker, fall_marker + "\n" + summer, 1)
    corn = [crop for crop in parse_vanilla_crops(duplicated) if crop.name == "Corn"]
    assert len(corn) == 1
    assert corn[0].seasons == ("summer", "fall")
