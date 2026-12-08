from dataclasses import FrozenInstanceError

import pytest

from scripts.types import Crop


def make_crop(**overrides):
    fields = dict(
        id="vanilla:test",
        name="Test",
        mod="vanilla",
        seasons=("spring",),
        phases=(1, 1, 1, 1),
        regrow_days=None,
        seed_price=20,
        availability="shop",
        sell_price=35,
        harvest_min=1,
        harvest_max=1,
        harvest_max_increase_per_level=0.0,
        extra_harvest_chance=0.0,
        artisan_product="juice",
        icon="assets/icons/test.png",
        source_url="https://stardewvalleywiki.com/Crops",
        source_version="revid:1",
    )
    fields.update(overrides)
    return Crop(**fields)


def test_growth_days_sums_phases():
    crop = make_crop(phases=(1, 2, 1, 2))
    assert crop.growth_days() == 6


def test_optional_validation_fields_default_to_none():
    crop = make_crop()
    assert crop.notes == ""
    assert crop.wiki_gpd is None


def test_crop_is_immutable():
    crop = make_crop()
    with pytest.raises(FrozenInstanceError):
        crop.sell_price = 1
