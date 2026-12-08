"""Canonical crop data model shared by every parser, model, and exporter.

`phases` excludes the 99999 sentinel the game uses to mark a crop as fully
grown; `regrow_days` is None for single-harvest crops. Numeric fields are
expected values, never RNG outputs (see AGENTS.md).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Crop:
    id: str  # "vanilla:potato", "sve:ancient_ferns"
    name: str
    mod: str  # "vanilla" | "sve"
    seasons: tuple[str, ...]  # subset of spring/summer/fall/winter, order preserved
    phases: tuple[int, ...]  # DaysInPhase without the 99999 sentinel
    regrow_days: int | None
    seed_price: int | None
    availability: str  # "shop"|"festival"|"rare"|"special"
    sell_price: int
    harvest_min: int
    harvest_max: int
    harvest_max_increase_per_level: float
    extra_harvest_chance: float
    artisan_product: str | None  # "wine"|"juice"|"beer"|"ale"|"coffee"|"tea"
    icon: str
    source_url: str
    source_version: str
    notes: str = ""
    # Validation only: every gold/day the page prints, in printed order. Values
    # are variants (season window, extra produce, free seeds), not a base/bonus pair.
    wiki_gpd: tuple[float, ...] | None = None

    def growth_days(self) -> int:
        return sum(self.phases)
