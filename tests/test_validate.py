"""Tests for the wiki gold/day validator and the primary-scenario summary.

The real-dataset test is the acceptance gate: the first printed wiki value
(base scenario) must match a computed cycle; footnoted alternatives are WARNs.
A synthetic crop with a deliberately wrong printed value proves the comparison
can fail; a seed-price-less crop proves the missing-price path is a skip rather
than a failure.
"""

from __future__ import annotations

from dataclasses import replace

from scripts.build_dataset import load_crops
from scripts.types import Crop
from scripts.validate import FAIL, SKIP, load_summary, validate


def make_crop(**overrides: object) -> Crop:
    base = dict(
        id="vanilla:fake",
        name="Fake",
        mod="vanilla",
        seasons=("spring",),
        phases=(1, 1, 1, 1),
        regrow_days=None,
        seed_price=10,
        availability="shop",
        sell_price=1,
        harvest_min=1,
        harvest_max=1,
        harvest_max_increase_per_level=0.0,
        extra_harvest_chance=0.0,
        artisan_product="juice",
        icon="Fake.png",
        source_url="https://stardewvalleywiki.com/Crops",
        source_version="revid:0",
        notes="",
        wiki_gpd=(99.0,),
    )
    return Crop(**{**base, **overrides})


def test_validator_flags_wrong_value():
    crop = replace(make_crop(name="Fake", wiki_gpd=(99.0,)), sell_price=1)
    issues = validate([crop])
    failures = [
        issue
        for issue in issues
        if issue.check == "wiki_gpd" and issue.status == FAIL
    ]
    assert failures, issues
    assert "no match" in failures[0].matched


def test_crop_that_never_matures_fails_instead_of_crashing():
    crop = make_crop(phases=(30,), wiki_gpd=(1.0,))
    issues = validate([crop])
    failed = [
        issue
        for issue in issues
        if issue.check == "wiki_gpd" and issue.status == FAIL
    ]
    assert failed
    assert "no computable cycle" in failed[0].matched


def test_missing_seed_price_is_skipped():
    crop = replace(make_crop(), seed_price=None, wiki_gpd=(3.75,))
    issues = validate([crop])
    skipped = [
        issue
        for issue in issues
        if issue.check == "wiki_gpd" and issue.status == SKIP
    ]
    assert len(skipped) == 1
    assert skipped[0].actual == "no_seed_price"


def test_real_dataset_passes():
    issues = validate(load_crops())
    failures = [issue for issue in issues if issue.status == FAIL]
    assert failures == [], failures


def test_summary_has_both_mods_and_vanilla_coverage():
    rows = load_summary()
    assert {row["mod"] for row in rows} == {"vanilla", "sve"}
    assert sum(1 for row in rows if row["mod"] == "vanilla") >= 30
    # Year-round crops are flagged and start from every season they allow.
    year_round = [row for row in rows if row["year_round"]]
    assert year_round
    assert all("year_round" in row["flags"] for row in year_round)


def test_summary_groups_year_round_crops_once():
    rows = load_summary()
    seasons = [row["season"] for row in rows if row["crop_id"] == "vanilla:cactus_fruit"]
    assert seasons == ["year_round"]
