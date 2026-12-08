"""Parse the vanilla `Crops` wiki page wikitext into canonical `Crop` rows.

The page is one level-3 section per crop, grouped under level-2 season headers.
Each crop section contains a single wikitable: a row of stage icons followed by
a row of stage durations, a ``Total: N days`` cell, an optional ``Regrowth``
cell, and an optional gold-per-day cell. Every cell is a single wikitext line
(or a line plus its continuation line), so targeted regexes read it without an
HTML round trip; the raw wikitext stays the source of truth.

Fields the page does not print are never invented. A seed with no printed gold
price becomes ``None`` (never ``0``), and a field the page should print but does
not (stage days, sell price, total) raises `ParseError` so a wiki layout change
fails loudly instead of producing silent zeros.
"""

from __future__ import annotations

import re
from dataclasses import fields, replace

from scripts.types import Crop

SOURCE_URL = "https://stardewvalleywiki.com/Crops"
# Used only when a caller has bare wikitext without its raw envelope; the
# dataset builder passes the envelope's pinned revision instead.
DEFAULT_SOURCE_VERSION = "revid:unpinned"

SEASONS = ("spring", "summer", "fall", "winter")
_SEASON_SECTIONS = {
    "spring crops": "spring",
    "summer crops": "summer",
    "fall crops": "fall",
    "winter crops": "winter",
}
# Per-crop pages carry the same seasons as categories. Categories win over
# page sections because a section header cannot list every season (Coffee Bean
# is filed under Spring only, while its own page says Spring and Summer).
_CATEGORY_SEASONS = _SEASON_SECTIONS

# Crop types named by the individual pages' lead sentences. Crop pages are not
# in a Fruits/Flowers category, so the type comes from the pinned page text.
_TYPE_NAMES = ("Fruits", "Vegetables", "Flowers")
# A fruit goes into a Keg as wine, a vegetable as juice; flowers are not processed.
_TYPE_PRODUCTS = {"Fruits": "wine", "Vegetables": "juice", "Flowers": None}
# Products the page names explicitly; these bypass the fruit/vegetable mapping.
_ARTISAN_OVERRIDES = {
    "Wheat": "beer",
    "Hops": "ale",
    "Coffee Bean": "coffee",
    "Tea Leaves": "tea",
}

# Festivals that sell seeds directly. Matched before the vendor icons because a
# festival stall is still listed with the seller's icon (e.g. Strawberry seeds
# at the Egg Festival carry Pierre's icon).
_FESTIVALS = (
    "Egg Festival",
    "Flower Dance",
    "Luau",
    "Dance of the Moonlight Jellies",
    "Festival of Ice",
    "Feast of the Winter Star",
)
# Permanent shops: Pierre, JojaMart, and Sandy's Oasis.
_SHOP_MARKERS = ("Pierre's General Store", "JojaMart", "Oasis")

# Keg products named on the page's "Artisan Goods" section. Wine/juice are
# generic in the game data and are not printed per crop on this page, so they
# are deliberately left unresolved rather than guessed.
_KEG_PRODUCTS = {"Pale Ale": "ale", "Beer": "beer", "Coffee": "coffee", "Green Tea": "tea"}

_HEADER_LEVEL2 = re.compile(r"^==(?!=)(.*?)==\s*$")
_HEADER_LEVEL3 = re.compile(r"^===(?!=)(.*?)===\s*$")
_LINK = re.compile(r"\[\[([^\[\]]+)\]\]")
_CELL_PREFIX = re.compile(r'^((?:[a-z][a-z-]*="[^"]*"\s*)+)\|')
_TOTAL_DAYS = re.compile(r"Total:\s*(\d+)\s+days?")
_REGROWTH = re.compile(r"Regrowth:\s*(?:<br\s*/?>)?\s*(\d+)\s+days?")
_DAY_VALUE = re.compile(r"(\d+)\s+days?\b")
_QUALITY_PRICE = re.compile(r"\{\{Qualityprice\|[^|}]*\|(\d+)\|")
_FLAT_PRICE = re.compile(r"\{\{Price\|(\d+)\}\}\s*each")
_WIKI_GPD = re.compile(r"(&#8776;)?\{\{Price\|(-?\d+(?:\.\d+)?)\}\}/d")
_ANY_PRICE = re.compile(r"\{\{Price\|(\d+)\}\}")
_GROW_SENTENCE = re.compile(
    r"(?:[Gg]rows in|[Cc]an be grown in|[Cc]an only be grown in)([^.]*)\.", re.S
)
_YIELD = re.compile(
    r"(?:produces?|yields?|gives?)\s+(?:at least\s+)?(\d+)\s*(?:[-\u2013]\s*(\d+))?",
    re.I,
)
_EXTRA_AVERAGE = re.compile(r"on average,\s*(\d+(?:\.\d+)?)\s*extra")
_EXTRA_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*(?:chance)?[^.]{0,40}?(?:more|extra)")
_KEG_SENTENCE = re.compile(
    r"\[\[([^\]|]+)\]\]s?\s+(?:can be processed\s+)?into\s+\[\[([^\]|]+)\]\]"
)
# The page intro names the crops that survive a season change; it is the only
# multi-season statement for crops whose own section omits the season list.
_MULTI_SEASON_INTRO = re.compile(r"Multi-season crops \((.*?)\)", re.S)


class ParseError(ValueError):
    """A crop section is missing or malformed where the page should be explicit."""


def _plain(text: str) -> str:
    """Strip wiki links and templates so prose regexes see readable sentences."""
    text = re.sub(r"\[\[(?:[^\[\]|]*\|)?([^\[\]]*)\]\]", r"\1", text)
    return re.sub(r"\{\{[^{}]*\}\}", "", text)


def _header_identity(inner: str) -> tuple[str, str] | None:
    """Return (crop name, icon filename), or None for a non-crop subsection.

    Crop sections are exactly the headers the page renders with a crop icon
    (``===[[File:Parsnip.png]] [[Parsnip]]===``); the page's other level-3
    headers (``===Monsters===``, ``===Grow Times===``) carry no icon.
    """
    if "[[File:" not in inner:
        return None
    links = [
        link for link in _LINK.findall(inner) if not link.split("|")[0].startswith("File:")
    ]
    if not links:
        raise ParseError(f"section header without a crop link: {inner!r}")
    link = links[-1]
    name = link.split("|")[-1].strip()
    icon_match = re.search(r"\[\[File:([^|\]]+)", inner)
    icon = icon_match.group(1).strip() if icon_match else ""
    return name, icon


def _split_cells(row: str) -> list[str]:
    """Split a table row into cell bodies, keeping multi-line cell content."""
    cells: list[str] = []
    current: str | None = None
    for line in row.splitlines():
        if line.startswith("|") and not line.startswith("||"):
            if current is not None:
                cells.append(current)
            current = line[1:]
        elif current is not None:
            current += "\n" + line
    if current is not None:
        cells.append(current)
    return [_strip_prefix(cell) for cell in cells]


def _strip_prefix(cell: str) -> str:
    match = _CELL_PREFIX.match(cell)
    return cell[match.end() :] if match else cell


def _day_values(cell: str) -> list[int]:
    """All stage lengths a cell prints; two when it lists irrigated/unirrigated."""
    values = []
    for part in re.split(r"<br\s*/?>", cell):
        match = _DAY_VALUE.search(part)
        if match:
            values.append(int(match.group(1)))
    return values


def _seasons_from_prose(prose: str) -> list[str]:
    found: list[str] = []
    for sentence in _GROW_SENTENCE.findall(prose):
        plain = _plain(sentence)
        if "all seasons" in plain.lower():
            return list(SEASONS)
        for season in SEASONS:
            if re.search(rf"\b{season}\b", plain, re.I) and season not in found:
                found.append(season)
    return found


def _seasons_from_categories(categories: list[str]) -> tuple[str, ...]:
    found = {
        _CATEGORY_SEASONS[value.lower()]
        for value in categories
        if value.lower() in _CATEGORY_SEASONS
    }
    return tuple(season for season in SEASONS if season in found)


def _crop_type(name: str, entry: dict) -> str | None:
    """Read the crop type from its page metadata.

    The fetched entry keeps the lead sentence's link target under ``type``. The
    category fallback exists because a hand-authored meta entry may only carry
    categories; multiple conflicting types raise instead of picking one.
    """
    explicit = entry.get("type")
    if explicit is not None:
        if explicit not in _TYPE_NAMES:
            raise ParseError(f"{name}: unknown crop type {explicit!r}")
        return explicit
    from_categories = {value for value in entry["categories"] if value in _TYPE_NAMES}
    if len(from_categories) > 1:
        raise ParseError(f"{name}: categories name several crop types: {sorted(from_categories)}")
    return from_categories.pop() if from_categories else None


def _seed_source(cell: str, notes: list[str]) -> tuple[int | None, str]:
    """Classify the seed cell into (seed_price, availability)."""
    for festival in _FESTIVALS:
        if festival in cell:
            price = _ANY_PRICE.search(cell)
            return (int(price.group(1)) if price else None, "festival")
    # Sweet Gem Berry's seed item is literally named "Rare Seed".
    if "Traveling Cart" in cell or "[[Rare Seed]]" in cell:
        price = _ANY_PRICE.search(cell)
        return (int(price.group(1)) if price else None, "rare")
    if "Island Trader" in cell:
        barter = re.search(r"\{\{Name\|([^|}]*)\|?([^}]*)\}\}", cell)
        if barter:
            quantity = barter.group(2).strip()
            notes.append(
                f"Island Trader barter: {barter.group(1).strip()} x{quantity or '1'}; no gold price"
            )
        return (None, "rare")
    if "Crafting Recipe" in cell:
        notes.append("seed is crafted, no gold price")
        return (None, "special")
    if any(marker in cell for marker in _SHOP_MARKERS):
        price = _ANY_PRICE.search(cell)
        if price is None:
            raise ParseError("shop seed cell without a printed price")
        return (int(price.group(1)), "shop")
    if _ANY_PRICE.search(cell):
        raise ParseError(f"seed cell has a price but no recognised source: {cell!r}")
    notes.append("seed source not printed on the Crops page")
    return (None, "rare")


def _harvest_units(prose: str) -> tuple[int, int]:
    plain = _plain(prose)
    for match in _YIELD.finditer(plain):
        # Sunflower's "produce 0-2 Sunflower Seeds" is a by-product, not the crop.
        if "seed" in plain[match.end() : match.end() + 40].lower():
            continue
        low = int(match.group(1))
        return low, int(match.group(2) or low)
    return 1, 1


def _extra_harvest_chance(prose: str) -> float:
    average = _EXTRA_AVERAGE.search(prose)
    if average:
        # "0.25 extra on average" is p/(1-p); store p, not the average.
        extra = float(average.group(1))
        return extra / (1.0 + extra)
    percent = _EXTRA_PERCENT.search(prose)
    if percent:
        return float(percent.group(1)) / 100.0
    return 0.0


def _keg_overrides(wikitext: str) -> dict[str, str]:
    """Read the page's explicit crop -> keg product sentence."""
    overrides: dict[str, str] = {}
    for crop, product in _KEG_SENTENCE.findall(wikitext):
        if product in _KEG_PRODUCTS:
            overrides[crop.strip()] = _KEG_PRODUCTS[product]
    return overrides


def _slug(name: str) -> str:
    return "vanilla:" + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _growth_phases(
    name: str, day_row: list[str], body: str
) -> tuple[tuple[int, ...], list[str]]:
    """Return the stage durations and any note about a discarded variant.

    Unmilled Rice and Taro Root print an irrigated and an unirrigated column;
    both variants are read and the one whose sum matches its printed total wins,
    so a mis-parse still raises instead of producing a plausible wrong number.
    """
    day_variants = [
        _day_values(cell)
        for cell in day_row
        if not re.search(r"Total:|Regrowth|/d\b", cell)
    ]
    day_variants = [values for values in day_variants if values]
    totals = [int(value) for value in _TOTAL_DAYS.findall(body)]
    if not totals:
        raise ParseError(f"{name}: growth time")
    if not day_variants:
        raise ParseError(f"{name}: phases")

    phases = tuple(values[0] for values in day_variants)
    if sum(phases) == totals[0]:
        return phases, []
    alternative = tuple(
        values[1] if len(values) > 1 else values[0] for values in day_variants
    )
    if len(totals) > 1 and sum(alternative) == totals[1]:
        return alternative, [f"irrigated variant ({totals[1]} days) used, not {totals[0]} days"]
    raise ParseError(f"{name}: phases sum to {sum(phases)}, page says {totals[0]}")


def _parse_section(
    season: str | None,
    name: str,
    icon: str,
    body: str,
    artisan: str | None,
    source_version: str,
    multi_season: bool,
    meta_entry: dict | None = None,
) -> Crop:
    """Build one Crop. `artisan` is the page-derived keg product, used only
    without `meta_entry`; the metadata supplies seasons and type when present."""
    table_match = re.search(r"^\{\|.*?^\|\}\s*$", body, re.S | re.M)
    if table_match is None:
        raise ParseError(f"{name}: no wikitable")
    rows = re.split(r"^\|-\s*$", table_match.group(0), flags=re.M)
    if len(rows) < 3:
        raise ParseError(f"{name}: table has no stage rows")

    prose = body[: table_match.start()]
    phases, notes = _growth_phases(name, _split_cells(rows[2]), body)

    sell_match = _QUALITY_PRICE.search(body)
    if sell_match:
        sell_price = int(sell_match.group(1))
    else:
        flat_match = _FLAT_PRICE.search(body)
        if flat_match is None:
            raise ParseError(f"{name}: sell price")
        sell_price = int(flat_match.group(1))
        notes.append("flat sell price, no quality tiers")

    regrowth = _REGROWTH.search(body)
    regrow_days = int(regrowth.group(1)) if regrowth else None
    if regrow_days is None and re.search(
        r"keeps producing|continues to produce", prose, re.I
    ):
        raise ParseError(f"{name}: regrowth")

    gpd_values = [float(value) for _, value in _WIKI_GPD.findall(body)]
    wiki_gpd = tuple(gpd_values) if gpd_values else None
    if len(gpd_values) > 2:
        notes.append(f"page prints {len(gpd_values)} gold/day values (variants kept in order)")

    seed_cells = _split_cells(rows[1])
    if not seed_cells:
        raise ParseError(f"{name}: seed cell")
    seed_price, availability = _seed_source(seed_cells[0], notes)

    prose_seasons = _seasons_from_prose(prose)
    seasons = list(prose_seasons)
    if season:
        seasons = [season] + [value for value in seasons if value != season]
    if multi_season and not prose_seasons:
        # Corn, Sunflower, and Wheat print "Can be grown in ..."; Coffee Bean does
        # not and is named only in the page intro's multi-season list.
        notes.append(
            "page intro lists this crop as multi-season; section prints no season list"
        )
    if meta_entry is not None:
        category_seasons = _seasons_from_categories(meta_entry["categories"])
        if category_seasons:
            seasons = list(category_seasons)
        else:
            notes.append("no '<season> crops' category; page section seasons kept")
    if not seasons:
        low = prose.lower()
        if any(marker in low for marker in ("greenhouse", "garden pot", "ginger island")):
            # Greenhouse/indoor growth ignores the season cycle: year-round.
            seasons = list(SEASONS)
            notes.append(
                "not plantable on the outdoor farm (greenhouse/Ginger Island); "
                "seasons denote year-round growth"
            )
        else:
            raise ParseError(f"{name}: seasons")
    seasons = tuple(value for value in SEASONS if value in seasons)

    if meta_entry is not None:
        crop_type = _crop_type(name, meta_entry)
        artisan = _ARTISAN_OVERRIDES.get(name) or _TYPE_PRODUCTS.get(crop_type)
        if crop_type is None and artisan is None:
            # No type link in the page's lead sentence: leave the artisan block
            # empty rather than infer a type from nearby crops.
            notes.append(
                "crop page states no fruit/vegetable/flower type; artisan product left unset"
            )

    harvest_min, harvest_max = _harvest_units(prose)
    chance = _extra_harvest_chance(prose)

    return Crop(
        id=_slug(name),
        name=name,
        mod="vanilla",
        seasons=seasons,
        phases=phases,
        regrow_days=regrow_days,
        seed_price=seed_price,
        availability=availability,
        sell_price=sell_price,
        harvest_min=harvest_min,
        harvest_max=harvest_max,
        # Not printed by the page, and no printed harvest range scales with
        # Farming level, so the page implies no per-level stack increase.
        harvest_max_increase_per_level=0.0,
        extra_harvest_chance=chance,
        artisan_product=artisan,
        icon=icon,
        source_url=SOURCE_URL,
        source_version=source_version,
        notes="; ".join(notes),
        wiki_gpd=wiki_gpd,
    )


def parse_vanilla_crops(
    wikitext: str,
    meta: dict[str, dict] | None = None,
    *,
    source_version: str = DEFAULT_SOURCE_VERSION,
) -> list[Crop]:
    """Parse the `Crops` page wikitext into one Crop per crop section.

    `meta` is the decoded content of ``data/raw/vanilla/crop_meta.json``:
    ``{name: {"categories": [...], "lastrevid": N, "type": ...}}``. When given,
    per-page categories supply seasons and the page type supplies the artisan
    product, because the Crops page cannot express either for every crop. When
    omitted, page-section seasons and page-printed keg products are kept.

    `source_version` is copied verbatim from the raw envelope (``revid:<id>``)
    and is keyword-only so a bare revision string cannot be mistaken for
    `meta`. Sections that only describe seed packets (Mixed Seeds, Wild Seeds)
    hold no crop table and are skipped; a crop section with a table but missing
    fields raises `ParseError`.
    """
    lines = wikitext.splitlines()
    season: str | None = None
    sections: list[tuple[str | None, str, str, str]] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        level2 = _HEADER_LEVEL2.match(line)
        if level2:
            season = _SEASON_SECTIONS.get(_plain(level2.group(1)).strip().lower())
            index += 1
            continue
        level3 = _HEADER_LEVEL3.match(line)
        if level3:
            identity = _header_identity(level3.group(1))
            if identity is None:
                index += 1
                continue
            name, icon = identity
            index += 1
            body: list[str] = []
            while index < len(lines) and not lines[index].startswith("=="):
                body.append(lines[index])
                index += 1
            sections.append((season, name, icon, "\n".join(body)))
            continue
        index += 1

    overrides = _keg_overrides(wikitext)
    intro = _MULTI_SEASON_INTRO.search(wikitext)
    multi_season = (
        {link.split("|")[-1].strip() for link in _LINK.findall(intro.group(1))}
        if intro
        else set()
    )
    crops: dict[str, Crop] = {}
    for section_season, name, icon, body in sections:
        if "{|" not in body:
            # Seed-packet summaries (Mixed Seeds, Mixed Flower Seeds, Wild Seeds)
            # have no growth table: they are not crops in the model's sense.
            continue
        meta_entry = None
        if meta is not None:
            meta_entry = meta.get(name)
            if meta_entry is None:
                raise ParseError(f"{name}: no crop_meta entry")
        crop = _parse_section(
            section_season,
            name,
            icon,
            body,
            overrides.get(name),
            source_version,
            name in multi_season,
            meta_entry=meta_entry,
        )
        existing = crops.get(name)
        if existing is None:
            crops[name] = crop
            continue
        # A multi-season crop may be listed under several season sections;
        # merge the rows, but only if every printed field agrees.
        differing = [
            field.name
            for field in fields(crop)
            if field.name not in {"seasons", "notes"}
            and getattr(crop, field.name) != getattr(existing, field.name)
        ]
        if differing:
            raise ParseError(f"{name}: conflicting duplicate rows ({', '.join(differing)})")
        merged = tuple(value for value in SEASONS if value in existing.seasons + crop.seasons)
        crops[name] = replace(existing, seasons=merged)

    if not crops:
        raise ParseError("no crop sections found")
    return list(crops.values())
