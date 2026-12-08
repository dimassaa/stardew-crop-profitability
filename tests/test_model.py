"""Tests for the economic model and the quality-table oracle.

Golden values use the real dataset (`load_crops`) so a parser regression cannot
hide behind a hand-built fixture. Boundary mechanics (pass cap, phase floor,
extra-harvest cap, level-scaled stacks) use synthetic crops because no real
crop exercises them.

Pinned production values assume none fertilizer, Farming 10, no profession
(EV = 1.18795). Quality is rolled for exactly one item per harvest (Crop.harvest),
so multi-stack crops get `EV + (units - 1)` per harvest, not `units * EV`.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from scripts.build_dataset import load_crops
from scripts.model import (
    QUALITY_MULT,
    Scenario,
    UnsupportedProcessing,
    artisan_rows,
    artisan_value,
    expected_units,
    growth_days_with_boost,
    harvest_revenue,
    price_per_unit,
    quality_distribution,
    quality_multiplier,
    scenario_grid,
    season_window,
    simulate,
    simulate_cycle,
)
from scripts.parse_quality import read_quality_csv
from scripts.types import Crop

CROPS = {crop.name: crop for crop in load_crops() if crop.mod == "vanilla"}


def parsnip() -> Crop:
    return CROPS["Parsnip"]


def potato() -> Crop:
    return CROPS["Potato"]


def blueberry() -> Crop:
    return CROPS["Blueberry"]


def corn() -> Crop:
    return CROPS["Corn"]


def ancient_fruit() -> Crop:
    return CROPS["Ancient Fruit"]


def starfruit() -> Crop:
    return CROPS["Starfruit"]


def tulip() -> Crop:
    return CROPS["Tulip"]


def make_crop(**overrides: object) -> Crop:
    """Synthetic crop; every field can be overridden per boundary test."""
    fields: dict = {
        "id": "test:crop",
        "name": "Test Crop",
        "mod": "vanilla",
        "seasons": ("spring",),
        "phases": (1, 1, 1, 1),
        "regrow_days": None,
        "seed_price": 10,
        "availability": "shop",
        "sell_price": 100,
        "harvest_min": 1,
        "harvest_max": 1,
        "harvest_max_increase_per_level": 0.0,
        "extra_harvest_chance": 0.0,
        "artisan_product": "juice",
        "icon": "Test.png",
        "source_url": "https://example.invalid",
        "source_version": "test",
    }
    fields.update(overrides)
    return Crop(**fields)


# --------------------------------------------------------------------------
# Golden production values
# --------------------------------------------------------------------------


def test_parsnip_season():
    result = simulate(parsnip(), "spring", Scenario())
    # 4 growth days -> first harvest day 5, then every 4 days: 5..25 (6 cycles).
    assert [h.day for h in result.harvests] == [5, 9, 13, 17, 21, 25]
    assert result.net == pytest.approx(129.4695, abs=1e-2)
    assert result.net_per_day == pytest.approx(4.62391, abs=1e-3)


def test_potato_extra_units():
    result = simulate(potato(), "spring", Scenario())
    assert len(result.harvests) == 4
    assert result.harvests[0].units == pytest.approx(1.25)
    assert result.net_per_day == pytest.approx(9.290857, abs=1e-3)


def test_blueberry_regrow():
    result = simulate(blueberry(), "summer", Scenario())
    assert [harvest.day for harvest in result.harvests] == [14, 18, 22, 26]
    # The 2% extra-blueberry loop (Crop.cs 582-587) applies to multi-stack
    # crops too, so expected units are 3 + 0.02/0.98, not 3.
    assert result.harvests[0].units == pytest.approx(3 + 0.02 / 0.98)
    assert result.net_per_day == pytest.approx(20.059701, abs=1e-3)
    # With the extra loop removed: 3 units, one quality item, two normal.
    no_extra = simulate(replace(blueberry(), extra_harvest_chance=0.0), "summer", Scenario())
    assert no_extra.net_per_day == pytest.approx(19.9139, abs=1e-3)


def test_corn_multi_season():
    result = simulate(corn(), "summer", Scenario())
    assert result.window_days == 56
    assert len(result.harvests) == 11
    assert result.net_per_day == pytest.approx(8.98879, abs=1e-3)


def test_ancient_fruit_window():
    crop = ancient_fruit()
    result = simulate(crop, "spring", Scenario())
    assert result.window_days == 84
    assert len(result.harvests) == 8
    # Ancient Fruit seeds are crafted: no gold price, so net is gross here.
    assert crop.seed_price is None
    assert result.seed_cost == 0
    assert result.net == pytest.approx(result.gross)
    # The pinned 68.8137/day assumes a 100 g seed; with that cost the rest of
    # the chain (window, harvest count, EV) reproduces exactly.
    with_seed = simulate(replace(crop, seed_price=100), "spring", Scenario())
    assert with_seed.net_per_day == pytest.approx(61.03548, abs=1e-2)


def test_tiller():
    result = simulate(parsnip(), "spring", Scenario(tiller=True))
    assert result.net_per_day == pytest.approx(5.51487, abs=1e-3)


def test_quality_ev_at_farming_10():
    assert quality_multiplier("none", 10) == pytest.approx(1.18795, abs=1e-9)


def test_cycle_matches_wiki_without_quality():
    assert simulate_cycle(parsnip(), "spring", 0, False) == (15.0, 4)
    assert simulate_cycle(potato(), "spring", 0, False) == (30.0, 6)
    assert simulate_cycle(potato(), "spring", 0, True) == (50.0, 6)
    assert simulate_cycle(corn(), "summer", 0, False) == (400.0, 54)
    assert simulate_cycle(corn(), "fall", 0, False) == (50.0, 26)


def test_season_window_boundaries():
    assert season_window(corn(), "summer") == 56
    assert season_window(ancient_fruit(), "fall") == 28
    assert season_window(ancient_fruit(), "winter") == 0
    assert season_window(parsnip(), "summer") == 0


def test_speed_gro_rounding():
    assert growth_days_with_boost(parsnip(), 0.25) == 3
    assert growth_days_with_boost(parsnip(), 0.35) == 2
    assert growth_days_with_boost(corn(), 0.0) == 14


def test_speed_gro_scenario_adds_cycles():
    result = simulate(parsnip(), "spring", Scenario(speed_gro=True))
    assert len(result.harvests) == 9  # 3-day growth, 28 // 3 cycles
    assert result.seed_cost == 180


def test_agriculturist_is_a_growth_bonus_not_a_price_bonus():
    plain = simulate(parsnip(), "spring", Scenario())
    agri = simulate(parsnip(), "spring", Scenario(agriculturist=True))
    assert len(agri.harvests) == 9  # boost 0.10 -> growth 3
    assert agri.harvests[0].revenue == pytest.approx(plain.harvests[0].revenue)


# --------------------------------------------------------------------------
# Quality oracle (wiki tables)
# --------------------------------------------------------------------------


def test_quality_tables_are_not_empty():
    table = read_quality_csv()
    assert set(table) == {"none", "basic", "quality", "deluxe"}
    for fertilizer, levels in table.items():
        assert len(levels) >= 11, fertilizer


def test_quality_matches_wiki_table():
    table = read_quality_csv()
    for fert in ("none", "quality", "deluxe"):
        for level in range(11):
            dist = quality_distribution(fert, level)
            assert sum(dist.values()) == pytest.approx(1.0, abs=1e-9)
            for quality in QUALITY_MULT:
                assert dist[quality] == pytest.approx(table[fert][level][quality], abs=0.011)
            ev = sum(dist[q] * QUALITY_MULT[q] for q in QUALITY_MULT)
            assert ev == pytest.approx(table[fert][level]["ev"], abs=0.011)


def test_quality_none_level_zero():
    table = read_quality_csv()
    assert quality_multiplier("none", 0) == pytest.approx(1.01, abs=0.011)
    assert table["none"][0]["ev"] == pytest.approx(1.01, abs=1e-9)


def test_deluxe_has_no_normal_quality():
    dist = quality_distribution("deluxe", 10)
    assert dist["normal"] == pytest.approx(0.0, abs=1e-12)
    assert dist["iridium"] > 0


def test_unknown_fertilizer_raises():
    with pytest.raises(ValueError):
        quality_distribution("hyper", 10)


# --------------------------------------------------------------------------
# Processing
# --------------------------------------------------------------------------


def test_starfruit_processing():
    assert artisan_value(starfruit(), "keg") == (2250, 7)
    assert artisan_value(starfruit(), "keg", artisan=True) == (3150, 7)
    assert artisan_value(starfruit(), "jar") == (1550, 3)


def test_aged_wine():
    assert artisan_value(starfruit(), "keg_aged") == (4500, 56)
    assert artisan_value(starfruit(), "keg", aging=True) == (4500, 56)


def test_aged_only_applies_to_wine():
    juice = CROPS["Cauliflower"]
    assert juice.artisan_product == "juice"
    assert artisan_value(juice, "keg_aged") == artisan_value(juice, "keg")


def test_unsupported_processing_raises():
    assert tulip().artisan_product is None
    with pytest.raises(UnsupportedProcessing):
        artisan_value(tulip(), "keg")
    with pytest.raises(UnsupportedProcessing):
        artisan_value(tulip(), "jar")
    with pytest.raises(UnsupportedProcessing):
        simulate(tulip(), "spring", Scenario(processing="keg"))


def test_price_per_unit_returns_none_for_unsupported():
    assert price_per_unit(tulip(), Scenario(processing="keg")) is None
    assert price_per_unit(starfruit(), Scenario(processing="keg")) == pytest.approx(2250)


def test_processing_ignores_quality_but_raw_does_not():
    keg_none = simulate(starfruit(), "summer", Scenario(processing="keg"))
    keg_deluxe = simulate(starfruit(), "summer", Scenario(fertilizer="deluxe", processing="keg"))
    assert keg_deluxe.net == pytest.approx(keg_none.net)
    raw_none = simulate(starfruit(), "summer", Scenario())
    raw_deluxe = simulate(starfruit(), "summer", Scenario(fertilizer="deluxe"))
    assert raw_deluxe.net > raw_none.net


def test_tiller_is_raw_only_and_artisan_is_processed_only():
    keg = Scenario(processing="keg")
    assert simulate(starfruit(), "summer", Scenario(processing="keg", tiller=True)).net == (
        pytest.approx(simulate(starfruit(), "summer", keg).net)
    )
    assert simulate(starfruit(), "summer", Scenario(processing="keg", artisan=True)).net > (
        simulate(starfruit(), "summer", keg).net
    )


def test_artisan_rows_cover_supported_crops_only():
    rows = artisan_rows([starfruit(), tulip()])
    modes = {row["processing"] for row in rows}
    assert modes == {"keg", "jar", "keg_aged"}
    assert all(row["crop_id"] == "vanilla:starfruit" for row in rows)
    keg = next(row for row in rows if row["processing"] == "keg")
    assert keg["raw_value"] == 750
    assert keg["processed_value"] == 2250
    assert keg["machine_days"] == 7
    assert keg["uplift_per_day"] == pytest.approx((2250 - 750) / 7)


# --------------------------------------------------------------------------
# Scenario grid
# --------------------------------------------------------------------------


def test_scenario_grid_shape():
    grid = scenario_grid()
    assert len(grid) == 3 * 2 * 4 * 4
    assert len(set(grid)) == len(grid)
    assert {s.fertilizer for s in grid} == {"none", "quality", "deluxe"}
    assert {s.processing for s in grid} == {"raw", "keg", "keg_aged", "jar"}
    assert len({(s.speed_gro, s.tiller, s.agriculturist) for s in grid}) == 8
    assert all(s.aging == (s.processing == "keg_aged") for s in grid)


def test_scenario_rejects_unknown_values():
    with pytest.raises(ValueError):
        Scenario(fertilizer="hyper")
    with pytest.raises(ValueError):
        Scenario(processing="cask")


# --------------------------------------------------------------------------
# Synthetic boundary cases
# --------------------------------------------------------------------------


def test_boost_is_capped_at_three_passes():
    # 20 growth days, boost 1.0 asks for 20 days removed, but 3 passes x 4
    # phases can only remove 12.
    assert growth_days_with_boost(make_crop(phases=(5, 5, 5, 5)), 1.0) == 8


def test_first_phase_never_drops_below_one():
    assert growth_days_with_boost(make_crop(phases=(1, 1, 1, 1)), 1.0) == 1


def test_zero_boost_keeps_total():
    assert growth_days_with_boost(make_crop(phases=(2, 3, 4)), 0.0) == 9


def test_extra_harvest_is_capped_at_90_percent():
    crop = make_crop(extra_harvest_chance=0.95)
    assert expected_units(crop, 0) == pytest.approx(1 + 0.9 / 0.1)


def test_stack_max_scales_with_level():
    crop = make_crop(
        harvest_min=2, harvest_max=4, harvest_max_increase_per_level=0.1
    )
    # maxStack += (int)(10 * 0.1) -> 5, mean of [2, 5] = 3.5
    assert expected_units(crop, 10) == pytest.approx(3.5)
    assert expected_units(crop, 0) == pytest.approx(3.0)


def test_single_harvest_pays_one_seed_per_cycle():
    crop = make_crop(phases=(5,), seed_price=10, sell_price=100)
    result = simulate(crop, "spring", Scenario())
    assert len(result.harvests) == 5  # first at day 6, then every 5 through day 26
    assert result.seed_cost == 50
    unit_price = 100 * quality_multiplier("none", 10)
    assert result.net == pytest.approx(5 * unit_price - 50)


def test_regrow_pays_one_seed():
    crop = make_crop(phases=(5,), regrow_days=4, seed_price=10, sell_price=100)
    result = simulate(crop, "spring", Scenario())
    assert [harvest.day for harvest in result.harvests] == [6, 10, 14, 18, 22, 26]
    assert result.seed_cost == 10


def test_crop_that_cannot_mature_is_infeasible():
    crop = make_crop(phases=(30,))
    result = simulate(crop, "spring", Scenario())
    assert result.feasible is False
    assert result.harvests == ()
    assert result.net == 0
    assert result.net_per_day == 0
    assert result.window_days == 28


def test_planting_out_of_season_is_infeasible():
    result = simulate(parsnip(), "summer", Scenario())
    assert result.feasible is False
    assert result.window_days == 0


def test_window_charges_the_tile_not_the_last_harvest():
    # Regrow crop: last harvest on day 25, but the tile is occupied 28 days.
    result = simulate(blueberry(), "summer", Scenario())
    assert result.harvests[-1].day == 26
    assert result.window_days == 28
    assert result.net_per_day == pytest.approx(result.net / 28)


def test_quality_applies_to_one_item_of_a_multi_stack():
    # Crop.harvest rolls quality once; the rest of the stack is normal quality.
    crop = replace(parsnip(), sell_price=100)
    assert harvest_revenue(crop, Scenario(), 10, 3.0) == pytest.approx(100 * (1.18795 + 2))
    assert harvest_revenue(crop, Scenario(), 10, 3.25) == pytest.approx(100 * (1.18795 + 2.25))
