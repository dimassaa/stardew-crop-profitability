# Stardew Crop Profitability — Spec

Date: 2026-12-08. Status: awaiting user approval (grill-me round 3 consolidated).

## Goal

Determine which Stardew Valley crops are most profitable to plant, with numbers that can be defended: verified data tables, an explicit economic model, and an offline HTML dashboard. Vanilla 1.6 plus Stardew Valley Expanded 1.15.11.

## Success criteria

1. `data/processed/crops.csv` contains every plantable vanilla + SVE crop with provenance per row; vanilla rows reproduce the wiki's printed gold/day within tolerance.
2. `pytest` green; model tests cover regrow, multi-season, extra harvest, quality EV, Speed-Gro, professions, processing.
3. Dashboard opens from `file://` with no network, no console errors, all six blocks plus drilldown functional.
4. Per-season top-5 (raw and processed) is defensible from the tables, not from vibes.
5. Every crop in the dashboard has an icon; gaps are listed, not hidden.

## Scope contract (1.13)

- **Deliverable:** data pipeline (fetch → parse → merge → validate), economic model, scenario tables, static charts, one dashboard, README, ledger.
- **Prototype/production:** research-grade artifact, reproducible and audited; not a maintained product.
- **Lifetime:** one-off study; data pinned to game/mod versions.
- **Quality bar:** every number traceable to a source row; all model code tested; validation failures block release.
- **Security/privacy:** no backend, no user data, no external requests at runtime.
- **Scale:** ~40 vanilla crops + 12 SVE crops. Of the SVE set, 5 have a gold seed price and are net-ranked; 7 have no gold seed price (barter, drops, festivals) and are gross-ranked with a visible `seed cost unknown` flag; 1 is winter-only and listed as out-of-window. `HarvestMinStack/MaxStack = 0` in the mod data means one unit, not zero (game code), and is normalised to 1. Dataset under 2 MB; dashboard loads instantly.
- **Out of scope:** greenhouse, Ginger Island, winter-only crops (standard farm outdoor; SVE Shadow Crop is listed as out-of-window), RNG variance, Seed Maker, other mods, labor costs.
- **Time:** no hard cap; estimate 4–6 h of agent work. Unknowns: quality-table extraction, SVE spritesheet slicing, growth-rounding verification.
- **Acceptance owner:** user reviews the plan and the final dashboard; orchestrator reviews every task.
- **Budget:** no paid services; only free wiki/API/GitHub access.

## Model definitions

- **Season:** 28 days. Planting day 1. A crop lives while its `Seasons` list covers consecutive seasons starting from the planting season; crops die at the first season boundary not in the list.
- **Simulation:** deterministic expectation, day-based. A crop with N growth days matures on day N+1 (`Crop.newDay` runs overnight); single-harvest crops are replanted immediately while another cycle fits; regrow crops are harvested at `growth+1, growth+1+regrow, …`; multi-season crops use the full window.
- **Primary metric:** `net / window_days` (net gold per day per tile), where `net = Σ revenue − Σ seed cost`.
- **Secondary:** gross/day, net per season per tile, farm-scale net per season (standard farm = 3427 tillable tiles, wiki `Farm Maps`; theoretical maximum, no sprinkler/scarecrow overhead), wiki-style gold/day (validation only).
- **Quality:** exact 1.6 algorithm (`Crop.harvest`). With `g = 0.2*(FL/10) + 0.2*fertLevel*((FL+2)/12) + 0.01`, `s = min(0.75, 2g)`: iridium = `g/2` only at deluxe; gold = `(1−P_iridium)*g`; silver = remainder × `s`, or remainder × 1 at deluxe; normal = remainder. Multipliers: normal 1.0, silver 1.25, gold 1.5, iridium 2.0. Validated against the four tables on the wiki `Fertilizer` page at every Farming level.
- **Professions:** Tiller ×1.10 on raw crop value; Agriculturist adds +0.10 to the growth-speed boost; Artisan ×1.40 on processed goods.
- **Speed-Gro:** exact replica of `HoeDirt::applySpeedIncreases`: boost = fertilizer (0.10 / 0.25) + Agriculturist (0.10); `daysToRemove = ceil(total_growth_days * boost)`; remove one day per stage in order, up to 3 passes; stage 0 never below 1; the sentinel phase (99999) is untouched. Regrow interval is unaffected.
- **Extra harvest:** base units uniform over `[min, max + floor(FL * HarvestMaxIncreasePerFarmingLevel)]`; extra units geometric with `p = ExtraHarvestChance` (capped 0.9), expectation `p/(1−p)`; `p` does not scale with Farming level.
- **Processing:** wine 3× fruit base, juice 2.25× vegetable base, beer 200, pale ale 300, coffee 150, green tea 100; jelly/pickles 2× base + 50. Machine days: keg 7 (wine/juice), jar 3 (rounded from 4000 min), cask aging to iridium 56 days at ×2 wine value. Input quality is ignored. Machine throughput is not limiting for the per-tile metric.
- **Seed prices:** base shop price (Pierre); festival/rare seeds use the documented purchase price; unavailable seeds are `None`, excluded from net rankings and flagged.

## Assumptions and cost if wrong

- Wiki numbers match the current 1.6.x game: if not, vanilla rankings shift; validation would expose gross mismatches.
- SVE repo state represents the released 1.15.11 mod: if not, SVE rows shift; version and commit are recorded.
- Quality table applies at Farming 10: if the table is misread, all quality scenarios shift uniformly; ordering tests catch structural errors.
- Extra harvest chance is constant across Farming levels (verified in 1.6 code); only the max stack grows with level. If SVE overrides behavior in C#, spot-check is needed.
- Unlimited machine throughput: if wrong, processed per-tile numbers are optimistic; the separate ROI table still answers the machine-bound question.

## Dashboard contract

Six blocks plus drilldown, English UI, warm light palette, vendored ECharts, `file://`-safe data via `window.CROP_DATA`:

1. KPI row (biggest numbers: best gold/day, best season net, best processed uplift).
2. Ranking bar with filters (season, mod, fertilizer, speed-gro, profession, processing).
3. Cumulative profit timeline (step chart) for selected crops.
4. Quality EV breakdown (stacked contribution of normal/silver/gold/iridium).
5. Artisan ROI (processed vs raw, machine-days).
6. Planting-window heatmap (crop × planting day → net).
7. Drilldown card (icon, price breakdown, harvest dates, formula, provenance).

Palette: warm parchment background, dark warm text, Okabe–Ito-based categorical colors adjusted for contrast; quality encoded by color *and* label/value; text contrast ≥ 4.5:1, chart marks ≥ 3:1.

## Acceptance checklist

- [ ] Vanilla wiki gold/day reproduced for 100% of rows that print it (tolerance 0.11 g/day).
- [ ] SVE rows resolve seed and produce prices or are explicitly flagged.
- [ ] Model tests green, including boundary cases.
- [ ] Six dashboard blocks render offline, filters work, no console errors.
- [ ] Icon coverage 100% or gap list in README.
- [ ] README states assumptions, sources, top-5 per season, how to reproduce.
- [ ] `IMPROVEMENTS.md` risks updated with what was resolved and what stayed open.
