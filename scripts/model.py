"""Deterministic economic model for Stardew Valley 1.6 crop profitability.

Every rule here is a replica of a specific 1.6 code path (see
`docs/references/game-code.md` for the pinned decompiled source and line
ranges): quality rolls from `Crop.harvest`, growth acceleration from
`HoeDirt.applySpeedIncreases`, and harvest quantity from `Crop.harvest`'s stack
and extra-harvest loop. Outputs are expected values, never RNG draws.

Two metric families live here on purpose:

* `simulate` is the production metric: a full 28-day-per-season window, quality
  EV at the scenario's Farming level, professions, processing.
* `simulate_cycle` is the validation metric: one planting only, no quality and
  no professions, because the wiki's printed gold/day is pre-quality.

The simulator never invents a number: a crop with no artisan product raises
`UnsupportedProcessing` instead of returning a zero-valued product, and a crop
whose seed has no gold price is simulated with zero seed cost while callers
mark it gross-only (see `Simulation.feasible` / the dataset's `seed_price`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from scripts.types import Crop

SEASONS = ("spring", "summer", "fall", "winter")
SEASON_DAYS = 28

QUALITY_MULT = {"normal": 1.0, "silver": 1.25, "gold": 1.5, "iridium": 2.0}
# HoeDirt.GetFertilizerQualityBoostLevel: (O)368/369/919 -> 1/2/3.
QUALITY_BOOST = {"none": 0, "basic": 1, "quality": 2, "deluxe": 3}

# Scenario.speed_gro models Deluxe Speed-Gro (HoeDirt id 466 -> 0.25), the tier
# the optimised scenario set assumes. Speed-Gro (0.10) and Hyper Speed-Gro
# (0.33) are not scenario dimensions; `growth_days_with_boost` takes any boost,
# so they stay reachable without widening the grid.
DELUXE_SPEED_GRO_BOOST = 0.25
AGRICULTURIST_BOOST = 0.10

EXTRA_HARVEST_CAP = 0.90
TILLER_MULT = 1.10
ARTISAN_MULT = 1.40

WINE_MULT = 3.0
JUICE_MULT = 2.25
JAR_MULT = 2.0
JAR_FLAT = 50.0
AGED_WINE_MULT = 2.0
# Fixed-price artisan goods: the value does not depend on the input crop.
FIXED_PRODUCT_PRICE = {"beer": 200.0, "ale": 300.0, "coffee": 150.0, "tea": 100.0}

MACHINE_DAYS = {"keg": 7, "keg_aged": 56, "jar": 3}
PROCESSING_MODES = ("raw", "keg", "keg_aged", "jar")


class UnsupportedProcessing(ValueError):
    """The crop has no artisan product for the requested processing mode.

    Raised instead of returning 0 so a flower, fiber, or an untyped crop can
    never enter a processed ranking with a silent zero value.
    """


# --------------------------------------------------------------------------
# Quality
# --------------------------------------------------------------------------


def quality_distribution(fertilizer: str, farming_level: int) -> dict[str, float]:
    """Return the exact 1.6 quality probabilities for one soil and level.

    Mirrors `Crop.harvest`: `g = 0.2*(FL/10) + 0.2*boost*((FL+2)/12) + 0.01`,
    `s = min(0.75, 2g)`; iridium is rolled first and only exists at deluxe
    (boost 3), gold is rolled against `g`, silver against `s` (or against 1 at
    deluxe), and the rest is normal quality.
    """
    if fertilizer not in QUALITY_BOOST:
        raise ValueError(f"unknown fertilizer {fertilizer!r}")
    if farming_level < 0:
        raise ValueError(f"farming_level must be >= 0, got {farming_level}")
    boost = QUALITY_BOOST[fertilizer]
    chance_gold = 0.2 * (farming_level / 10.0) + 0.2 * boost * (
        (farming_level + 2.0) / 12.0
    ) + 0.01
    chance_silver = min(0.75, chance_gold * 2.0)

    iridium = chance_gold / 2.0 if boost >= 3 else 0.0
    gold = (1.0 - iridium) * chance_gold
    silver = (1.0 - iridium - gold) * (1.0 if boost >= 3 else chance_silver)
    normal = 1.0 - iridium - gold - silver
    return {"normal": normal, "silver": silver, "gold": gold, "iridium": iridium}


def quality_multiplier(fertilizer: str, farming_level: int) -> float:
    """Expected price multiplier from quality alone (no Tiller)."""
    distribution = quality_distribution(fertilizer, farming_level)
    return sum(distribution[name] * QUALITY_MULT[name] for name in QUALITY_MULT)


# --------------------------------------------------------------------------
# Growth speed
# --------------------------------------------------------------------------


def growth_days_with_boost(crop: Crop, boost: float) -> int:
    """Replica of `HoeDirt.applySpeedIncreases` for this crop's phases.

    `daysToRemove = ceil(total * boost)`; the game walks the phases in order up
    to three times, decrementing a phase only if it is not the first phase with
    a single day left and still positive. Phase 0 therefore never drops below
    1, later phases may reach 0 (the stage is skipped), and a boost large enough
    to exceed three passes is truncated exactly as the game truncates it.
    """
    if boost < 0:
        raise ValueError(f"boost must be >= 0, got {boost}")
    phases = list(crop.phases)
    remove = math.ceil(sum(phases) * boost)
    tries = 0
    while remove > 0 and tries < 3:
        for index, phase in enumerate(phases):
            if (index > 0 or phase > 1) and phase > 0:
                phases[index] = phase - 1
                remove -= 1
            if remove <= 0:
                break
        tries += 1
    return sum(phases)


# --------------------------------------------------------------------------
# Units per harvest
# --------------------------------------------------------------------------


def _base_units(crop: Crop, farming_level: int) -> float:
    """Expected stack size from `Crop.harvest`'s uniform stack roll.

    `maxStack += (int)(FL * HarvestMaxIncreasePerFarmingLevel)` (C# truncation,
    i.e. floor for the non-negative values in the dataset) and the roll is only
    taken when a stack bound exceeds 1; with (1, 1) the count is exactly 1,
    which equals the uniform mean anyway.
    """
    max_stack = crop.harvest_max + int(
        farming_level * crop.harvest_max_increase_per_level
    )
    return (crop.harvest_min + max_stack) / 2.0


def expected_units(crop: Crop, farming_level: int) -> float:
    """Expected units per harvest: stack mean plus the geometric extra loop.

    The extra-harvest loop is `while (r < min(0.9, chance)) num++`, i.e. a
    geometric tail with mean `p/(1-p)` added on top of the stack roll.
    """
    chance = min(EXTRA_HARVEST_CAP, crop.extra_harvest_chance)
    extra = chance / (1.0 - chance) if chance > 0 else 0.0
    return _base_units(crop, farming_level) + extra


def season_window(crop: Crop, start_season: str) -> int:
    """Days the crop stays alive from `start_season`, 0 if it cannot be planted.

    Consecutive 28-day seasons from the planting season while each is in
    `crop.seasons`; the crop dies at the first season it does not cover.
    """
    if start_season not in crop.seasons:
        return 0
    window = 0
    for season in SEASONS[SEASONS.index(start_season) :]:
        if season not in crop.seasons:
            break
        window += SEASON_DAYS
    return window


# --------------------------------------------------------------------------
# Scenarios
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Scenario:
    """One point in the scenario grid.

    `fertilizer` sets the quality boost, `speed_gro` is Deluxe Speed-Gro,
    `agriculturist` adds +0.10 growth speed, `tiller` boosts raw produce only,
    `artisan` boosts processed goods only. `processing="keg_aged"` is
    equivalent to `processing="keg", aging=True`.
    """

    fertilizer: str = "none"
    speed_gro: bool = False
    tiller: bool = False
    agriculturist: bool = False
    processing: str = "raw"
    artisan: bool = False
    aging: bool = False

    def __post_init__(self) -> None:
        if self.fertilizer not in QUALITY_BOOST:
            raise ValueError(f"unknown fertilizer {self.fertilizer!r}")
        if self.processing not in PROCESSING_MODES:
            raise ValueError(f"unknown processing {self.processing!r}")

    def growth_boost(self) -> float:
        boost = DELUXE_SPEED_GRO_BOOST if self.speed_gro else 0.0
        if self.agriculturist:
            boost += AGRICULTURIST_BOOST
        return boost


def scenario_grid() -> list[Scenario]:
    """3 fertilizers x 2 Speed-Gro x 4 profession combos x 4 processing modes.

    Artisan and aging are not grid dimensions: `keg_aged` encodes aging, and
    Artisan is a separate multiplier the exporter applies where it wants the
    profession comparison (the plan's four profession combos are none, Tiller,
    Agriculturist, and both).
    """
    profession_combos = (
        (False, False),
        (True, False),
        (False, True),
        (True, True),
    )
    return [
        Scenario(
            fertilizer=fertilizer,
            speed_gro=speed_gro,
            tiller=tiller,
            agriculturist=agriculturist,
            processing=processing,
            aging=processing == "keg_aged",
        )
        for fertilizer in ("none", "quality", "deluxe")
        for speed_gro in (False, True)
        for tiller, agriculturist in profession_combos
        for processing in PROCESSING_MODES
    ]


# --------------------------------------------------------------------------
# Prices and processing
# --------------------------------------------------------------------------


def artisan_value(
    crop: Crop, processing: str, artisan: bool = False, aging: bool = False
) -> tuple[float, int]:
    """Return `(value_per_item, machine_days)` for one processed good.

    Keg rules: wine 3x fruit base, juice 2.25x vegetable base, beer 200, ale
    300, coffee 150, tea 100, 7 machine days. Jar: 2x base + 50, 3 days.
    `keg_aged` (or `aging=True`) doubles wine value — cask aging to iridium —
    and costs 56 cask days; cask time is aging, not tile occupancy. Input
    quality is ignored: artisan goods have no quality tier derived from it.
    """
    if processing not in MACHINE_DAYS:
        raise ValueError(f"unknown processing {processing!r}")
    # Flowers, fiber, and untyped crops cannot be kegged or jarred at all; a
    # zero-valued product would silently pollute the processed ranking.
    if crop.artisan_product is None:
        raise UnsupportedProcessing(f"{crop.id}: {crop.name} has no artisan product")
    if processing == "jar":
        value = crop.sell_price * JAR_MULT + JAR_FLAT
        days = MACHINE_DAYS["jar"]
    else:
        product = crop.artisan_product
        if product == "wine":
            value = crop.sell_price * WINE_MULT
        elif product == "juice":
            value = crop.sell_price * JUICE_MULT
        elif product in FIXED_PRODUCT_PRICE:
            value = FIXED_PRODUCT_PRICE[product]
        else:
            raise UnsupportedProcessing(f"{crop.id}: unknown artisan product {product!r}")
        days = MACHINE_DAYS["keg"]
        # Casks only accept wine among crop goods we model; aging any other
        # product would be an invented mechanic, so it is left unaged.
        if (processing == "keg_aged" or aging) and product == "wine":
            value *= AGED_WINE_MULT
            days = MACHINE_DAYS["keg_aged"]
    if artisan:
        value *= ARTISAN_MULT
    return (value, days)


def price_per_unit(
    crop: Crop, scenario: Scenario, farming_level: int = 10
) -> float | None:
    """Expected gold per unit at harvest, or None when processing is unsupported.

    Raw produce carries quality EV at `farming_level` and Tiller; processed
    goods bypass quality entirely (input quality does not survive processing)
    and take Artisan instead.
    """
    if scenario.processing == "raw":
        value = crop.sell_price * quality_multiplier(scenario.fertilizer, farming_level)
        if scenario.tiller:
            value *= TILLER_MULT
        return value
    try:
        value, _ = artisan_value(
            crop,
            scenario.processing,
            artisan=scenario.artisan,
            aging=scenario.aging,
        )
    except UnsupportedProcessing:
        return None
    return value


def harvest_revenue(
    crop: Crop, scenario: Scenario, farming_level: int, units: float
) -> float:
    """Expected gold from one harvest of `units` items.

    `Crop.harvest` rolls quality for exactly one item and creates the remaining
    `units - 1` items at normal quality, so quality EV applies to one item, not
    to the whole stack. Processed goods ignore input quality and multiply the
    full stack by the machine value.
    """
    if scenario.processing == "raw":
        ev = quality_multiplier(scenario.fertilizer, farming_level)
        value = crop.sell_price * (ev + max(0.0, units - 1.0))
        if scenario.tiller:
            value *= TILLER_MULT
        return value
    value, _ = artisan_value(
        crop,
        scenario.processing,
        artisan=scenario.artisan,
        aging=scenario.aging,
    )
    return value * units


def artisan_rows(crops: list[Crop]) -> list[dict]:
    """Per-crop processed value versus raw value, per artisan mode.

    Raw value is the plain sell price (no quality EV, no Tiller) so the uplift
    is attributable to the machine alone. `keg_aged` is listed only for wine,
    the one crop good a cask actually ages.
    """
    rows: list[dict] = []
    for crop in crops:
        if crop.artisan_product is None:
            continue
        modes = ["keg", "jar"]
        if crop.artisan_product == "wine":
            modes.append("keg_aged")
        for mode in modes:
            processed, days = artisan_value(crop, mode)
            rows.append(
                {
                    "crop_id": crop.id,
                    "name": crop.name,
                    "product": crop.artisan_product,
                    "processing": mode,
                    "raw_value": float(crop.sell_price),
                    "processed_value": processed,
                    "machine_days": days,
                    "uplift_per_day": (processed - crop.sell_price) / days,
                }
            )
    return rows


# --------------------------------------------------------------------------
# Simulation
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Harvest:
    day: int  # 1-based day inside the window
    units: float
    revenue: float


@dataclass(frozen=True)
class Simulation:
    """One crop in one scenario over one season window.

    `window_days` is the crop's occupied window (the season window), not the
    day of the last harvest, so net/day charges the crop for the time the tile
    is taken even when the last harvest comes days earlier.
    `feasible` is False when no harvest fits the window; a crop whose seed has
    no gold price still simulates (zero seed cost) and must be marked gross-only
    by the caller, because its net is a gross figure.
    """

    harvests: tuple[Harvest, ...]
    seed_cost: float
    gross: float
    net: float
    window_days: int
    net_per_day: float
    gross_per_day: float
    feasible: bool


def simulate(
    crop: Crop,
    start_season: str,
    scenario: Scenario,
    farming_level: int = 10,
) -> Simulation:
    """Expected profit of one tile planted on day 1 of `start_season`.

    Single-harvest crops are replanted as soon as a full cycle fits
    (`window // growth` cycles, one seed each); regrow crops pay one seed and
    are harvested at `growth, growth+regrow, ...` through the window. The
    regrow interval is never shortened by Speed-Gro (the game only accelerates
    the first growth).
    """
    window = season_window(crop, start_season)
    growth = growth_days_with_boost(crop, scenario.growth_boost())
    units = expected_units(crop, farming_level)
    if scenario.processing != "raw" and crop.artisan_product is None:
        raise UnsupportedProcessing(
            f"{crop.id}: processing {scenario.processing!r} is not supported for "
            f"{crop.name}"
        )
    revenue_per_harvest = harvest_revenue(crop, scenario, farming_level, units)
    # A seed with no gold price is a gross-only row; the cost is unknown, and
    # treating it as free is the wiki convention, not a marketplace fact.
    seed_price = crop.seed_price or 0

    harvest_days: list[int] = []
    seed_cost = 0.0
    # Game timing: a crop with N growth days is ready on day N+1 (it grows
    # overnight), so the first harvest is at growth+1, not growth.
    if window > 0 and 0 < growth and growth + 1 <= window:
        if crop.regrow_days:
            day = growth + 1
            while day <= window:
                harvest_days.append(day)
                day += crop.regrow_days
            seed_cost = float(seed_price)
        else:
            day = growth + 1
            while day <= window:
                harvest_days.append(day)
                day += growth
            seed_cost = float(seed_price * len(harvest_days))

    harvests = tuple(
        Harvest(day=day, units=units, revenue=revenue_per_harvest)
        for day in harvest_days
    )
    gross = sum(harvest.revenue for harvest in harvests)
    net = gross - seed_cost
    return Simulation(
        harvests=harvests,
        seed_cost=seed_cost,
        gross=gross,
        net=net,
        window_days=window,
        net_per_day=net / window if window else 0.0,
        gross_per_day=gross / window if window else 0.0,
        feasible=bool(harvests),
    )


def simulate_cycle(
    crop: Crop, start_season: str, level: int, use_extra_units: bool
) -> tuple[float, int]:
    """Wiki-style one-planting cycle: `(net, days)` with no quality or bonuses.

    Matches the wiki's gold/day definition so validation can compare against
    printed values: one planting, sell price without quality EV, extra produce
    only when `use_extra_units` (the wiki counts it for potatoes alone), and the
    window ending on the last harvest (`growth` for a single harvest,
    `growth + (n-1)*regrow` for a regrow crop). `level` only scales the stack
    maximum, as in `Crop.harvest`.
    """
    window = season_window(crop, start_season)
    growth = crop.growth_days()
    if window <= 0 or growth <= 0 or growth + 1 > window:
        return (0.0, 0)

    if use_extra_units:
        units = expected_units(crop, level)
    else:
        units = _base_units(crop, level)
    seed_price = crop.seed_price or 0

    if crop.regrow_days:
        # First harvest on growth+1; the wiki's day count is growth + (n-1)*r,
        # i.e. the day before the last harvest, for both single and regrow crops.
        harvests = 1 + (window - growth - 1) // crop.regrow_days
        days = growth + (harvests - 1) * crop.regrow_days
        net = harvests * crop.sell_price * units - seed_price
    else:
        # "One planting only": a single-harvest crop gets exactly one cycle,
        # which is also the wiki's Max Harvests = 1 for these crops.
        net = crop.sell_price * units - seed_price
        days = growth
    return (float(net), days)
