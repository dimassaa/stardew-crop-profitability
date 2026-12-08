# Stardew Crop Profitability

**Which crop should you plant?** A pinned, auditable profit model for Stardew Valley 1.6 and Stardew Valley Expanded 1.15.11, with an offline dashboard, a season planner, static charts, and a wiki cross-check.

![Planner and headline numbers: date, gold, tiles, recommended mix, and the spring ranking below](docs/images/dashboard-overview.png)

Most crop guides compare raw sell prices. This project simulates the whole planting: seed cost per cycle, the days a tile is actually occupied, multi-season windows, regrow intervals, extra produce, quality rolls, Speed-Gro, professions, and keg/jar/cask processing. The planner turns those numbers into a concrete answer for your own save: date, gold, and free tiles in, recommended crop mix and expected profit out. Every number is traceable to a pinned snapshot: Stardew Valley Wiki revisions and a specific SVE commit.

> [!TIP]
> Open `dashboard/index.html` — the planner is the first block. No install, no server, no runtime requests.

Snapshot: 58 crops (46 vanilla + 12 SVE) · 32/32 wiki gold/day checks · 114 tests.

## At a glance

Deluxe fertilizer, Farming 10, standard farm outdoor soil, net gold per day per tile. Use the dashboard's `Mod` filter to switch between the base game and SVE.

### Vanilla only

| Season | Best raw | Net/day | Window | Best keg + Artisan | Net/day | Window |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| Spring | Strawberry | 32.74 | 28 d | Coffee Bean | 302.12 | 56 d |
| Summer | Starfruit | 61.12 | 28 d | Hops | 252.86 | 28 d |
| Fall | Sweet Gem Berry | 143.67 | 28 d | Cranberries | 110.18 | 28 d |

### With SVE enabled

| Season | Best raw | Net/day | Window | Best keg + Artisan | Net/day | Window |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| Spring | Joja Berry | 137.43 | 84 d | Joja Berry | 496.15 | 84 d |
| Summer | Joja Veggie | 102.52 | 56 d | Joja Berry | 342.75 | 56 d |
| Fall | Sweet Gem Berry | 143.67 | 28 d | Joja Veggie | 242.14 | 28 d |

The 84-day entries are multi-season crops, not 28-day crops: they are planted in spring and keep producing through fall, so the denominator carries the whole window and the seed cost. The dashboard marks those rows with an `84d` chip. SVE rows are single-source from the pinned mod repository; see [Data provenance](#data-provenance-and-validation).

## Plan a planting

The planner answers the practical question: *I am on day D with G gold and T free tiles — what should I plant for the rest of the season?* It uses the same pinned data pack as the charts, so there is no second model to drift.

![Planner: 50,000 gold and 100 tiles in spring with SVE on; the recommended mix is Joja Veggie x12 plus Cucumber x88 for 181,114 gold net](docs/images/planner.png)

Inputs: season and day, gold available, free tiles, fertilizer, Deluxe Speed-Gro, include SVE, processing mode (raw, keg, keg + aged, jar), and professions (Tiller / Agriculturist / both, plus Artisan for processed goods). Output: a recommended tile allocation, expected net after seeds, seed cost, ROI, and the best single-crop alternatives. The screenshot uses 50,000g, 100 tiles, spring day 1, SVE on: **Joja Veggie ×12 + Cucumber ×88**, 49,800g seed cost, **181,114.62g net**, ROI 3.64×.

The allocation is a near-optimal 2-crop search, not a global integer solver: it evaluates single-crop all-in plans plus the budget/slots vertices for every crop pair, then picks the best total. The budget is seed-only; fertilizer and machine costs are not charged, and processed mode assumes enough kegs/jars for every harvest. Crops with no gold seed price are excluded because a zero-cost seed would invent a marketplace fact.

## The dashboard

Open `dashboard/index.html` directly in a browser. It is fully offline: no server, no CDN, no runtime requests. Filters cover season, mod, fertilizer, Speed-Gro, profession, processing, and net/gross; clicking a crop opens its price and harvest breakdown.

Screenshots below use the **Vanilla** filter unless labeled otherwise. The planner above has its own inputs and does not change these ranking filters.

### Vanilla ranking

![Vanilla ranking: net gold per day per tile for spring crops, with icons and window chips](docs/images/ranking-vanilla.png)

### Profit over time and quality

<p align="center">
  <img src="docs/images/timeline-vanilla.png" alt="Vanilla cumulative net gold by day for the top three spring crops" width="49%">
  <img src="docs/images/quality-vanilla.png" alt="Quality distribution at Farming 10 for none, quality, and deluxe fertilizer" width="49%">
</p>

### Processing and planting windows

<p align="center">
  <img src="docs/images/artisan-vanilla.png" alt="Vanilla raw versus keg value per item and machine days" width="49%">
  <img src="docs/images/heatmap-vanilla.png" alt="Vanilla heatmap of net gold for each crop planted on each day of the season" width="49%">
</p>

### Vanilla crop drilldown

![Vanilla crop drilldown for Strawberry: net per day, net per planting, seed cost, growth, harvests, and provenance](docs/images/drilldown-vanilla.png)

### SVE filter

The `SVE` mod filter isolates the twelve Expanded crops; five have a gold seed price and enter the net ranking, the rest are gross-only.

<p align="center">
  <img src="docs/images/dashboard-overview-sve.png" alt="SVE-filtered dashboard overview with Joja Berry leading the spring ranking" width="49%">
  <img src="docs/images/ranking-sve.png" alt="SVE-filtered ranking: Joja Berry, Joja Veggie, and Cucumber" width="49%">
</p>

## Full results

<details>
<summary>Generated per-season tables: raw and keg, top 5 each (click to expand)</summary>

### Headline (generated)

- Best seasonal raw net/day with a known seed: **Sweet Gem Berry** — 143.67 g/day/tile, fall, 28-day window, 1 harvest.
- Best spring raw net: **Joja Berry** — 137.43 g/day/tile over an 84-day spring-to-fall window (15 harvests). It is not a 28-day crop, so it carries three seasons of seed cost and time in the denominator.
- Best keg net: **Joja Berry** — 496.15 g/day/tile, spring, 84-day window (keg + Artisan).
- Highest spring gross/day is **Gold Carrot** — 259.11 gross/day/tile over 84 days; its seed has no gold price, so it is gross-only and cannot enter a net ranking.

Net-ranked crops only: a seed with no gold price cannot produce a net result and is reported as gross-only under Limitations. Year-round crops are a separate group below.

#### Spring — raw, deluxe fertilizer, net/day

| # | Crop | Net/day | Net/planting | Window | Harvests | Flags |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 1 | Joja Berry | 137.43 | 11,544 | 84 d | 15 | SVE single-source |
| 2 | Joja Veggie | 102.52 | 8,612 | 84 d | 6 | SVE single-source |
| 3 | Strawberry | 32.74 | 917 | 28 d | 5 | — |
| 4 | Cucumber | 31.56 | 884 | 28 d | 8 | SVE single-source |
| 5 | Rhubarb | 19.17 | 537 | 28 d | 2 | — |

#### Summer — raw, deluxe fertilizer, net/day

| # | Crop | Net/day | Net/planting | Window | Harvests | Flags |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 1 | Joja Veggie | 102.52 | 5,741 | 56 d | 4 | SVE single-source |
| 2 | Starfruit | 61.12 | 1,711 | 28 d | 2 | — |
| 3 | Joja Berry | 55.78 | 3,124 | 56 d | 8 | SVE single-source |
| 4 | Red Cabbage | 35.93 | 1,006 | 28 d | 3 | — |
| 5 | Melon | 24.18 | 677 | 28 d | 2 | — |

#### Fall — raw, deluxe fertilizer, net/day

| # | Crop | Net/day | Net/planting | Window | Harvests | Flags |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 1 | Sweet Gem Berry | 143.67 | 4,023 | 28 d | 1 | — |
| 2 | Joja Veggie | 102.52 | 2,871 | 28 d | 2 | SVE single-source |
| 3 | Pumpkin | 31.13 | 872 | 28 d | 2 | — |
| 4 | Sweet Potato | 30.27 | 848 | 28 d | 2 | SVE single-source |
| 5 | Cranberries | 28.73 | 805 | 28 d | 5 | — |

Keg + Artisan (×1.40) with unlimited machine throughput: fertilizer and input quality do not affect processed goods.

#### Spring — keg, Artisan, net/day

| # | Crop | Net/day | Net/planting | Window | Harvests | Flags |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 1 | Joja Berry | 496.15 | 41,676 | 84 d | 15 | SVE single-source |
| 2 | Coffee Bean | 302.12 | 16,919 | 56 d | 23 | — |
| 3 | Joja Veggie | 242.14 | 20,340 | 84 d | 6 | SVE single-source |
| 4 | Strawberry | 88.27 | 2,471 | 28 d | 5 | — |
| 5 | Cucumber | 83.95 | 2,350 | 28 d | 8 | SVE single-source |

#### Summer — keg, Artisan, net/day

| # | Crop | Net/day | Net/planting | Window | Harvests | Flags |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 1 | Joja Berry | 342.75 | 19,194 | 56 d | 8 | SVE single-source |
| 2 | Hops | 252.86 | 7,080 | 28 d | 17 | — |
| 3 | Joja Veggie | 242.14 | 13,560 | 56 d | 4 | SVE single-source |
| 4 | Starfruit | 196.43 | 5,500 | 28 d | 2 | — |
| 5 | Coffee Bean | 182.09 | 5,099 | 28 d | 9 | — |

#### Fall — keg, Artisan, net/day

| # | Crop | Net/day | Net/planting | Window | Harvests | Flags |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 1 | Joja Veggie | 242.14 | 6,780 | 28 d | 2 | SVE single-source |
| 2 | Cranberries | 110.18 | 3,085 | 28 d | 5 | — |
| 3 | Grape | 69.86 | 1,956 | 28 d | 6 | — |
| 4 | Pumpkin | 64.86 | 1,816 | 28 d | 2 | — |
| 5 | Sweet Potato | 59.79 | 1,674 | 28 d | 2 | SVE single-source |

#### Year-round group (separate 112-day window)

Net-ranked: Cactus Fruit 36.78 net/day. Gross-only: Tea Leaves 68.76 gross/day, Fiber 0.83 gross/day (no gold seed price). These are excluded from the seasonal tables so a tea bush does not pose as a spring crop.

</details>

These tables are generated from `data/processed/summary.csv` and `dashboard/data.js`; regenerate instead of editing:

```bash
.venv/bin/python -m scripts.export_charts --tables
```

## Method

- **Season simulation.** 28-day seasons; a crop with N growth days matures on day N+1 (`Crop.newDay` advances overnight). Single-harvest crops are replanted while a full cycle fits; regrow crops harvest at `growth+1, growth+1+regrow, …`. Multi-season crops use the consecutive-season window from the planting season. Net is `revenue − seed cost`, divided by the occupied window.
- **Quality EV.** Exact 1.6 `Crop.harvest` probabilities at Farming 10. Quality is rolled for exactly one item per stack; the rest stays normal. Multipliers are 1.00 / 1.25 / 1.50 / 2.00. Processed goods ignore input quality.
- **Speed-Gro and Agriculturist.** Exact replica of `HoeDirt.applySpeedIncreases`: `daysToRemove = ceil(total_growth_days × boost)`, one day per stage in order, at most three passes, first stage never below one day. The regrow interval is not shortened.
- **Professions.** Tiller ×1.10 on raw crops, Agriculturist +0.10 growth speed, Artisan ×1.40 on processed goods; the dashboard toggles them independently.
- **Processing is separate.** Wine 3× fruit base, juice 2.25× vegetable base, jelly/pickles 2× + 50, beer/ale/coffee/tea fixed. Machine days: keg 7, jar 3, cask 56. Per-tile processed numbers assume unlimited machine throughput; the artisan panel is the machine-bound view.

## Data provenance and validation

Every number in the tables is fetched, not remembered. The raw snapshots are committed with sha256 hashes, so the parsers and the dashboard can be audited without network access.

### What came from where

| Artifact | Source | Pinned snapshot |
| --- | --- | --- |
| Vanilla seed prices, sell prices, growth stages, regrow, seasons, printed gold/day | [Stardew Valley Wiki — Crops](https://stardewvalleywiki.com/Crops) wikitext | `revid:193979` |
| Quality probability tables for every Farming level and fertilizer tier | [Stardew Valley Wiki — Fertilizer](https://stardewvalleywiki.com/Fertilizer) wikitext | `revid:194274` |
| 3,427 tillable tiles on the standard farm | [Stardew Valley Wiki — Farm Maps](https://stardewvalleywiki.com/Farm_Maps) wikitext | `revid:195262` |
| Vanilla crop icons, gold coin, silver/gold/iridium quality markers | [Stardew Valley Wiki](https://stardewvalleywiki.com/) MediaWiki `imageinfo` API | original PNG files, URL recorded per icon |
| SVE crop definitions, produce prices, shop seed prices | [SVE repository](https://github.com/FlashShifter/StardewValleyExpanded) — `code/Items/Crops.json`, `code/Items/Objects.json`, `code/Shops/**` | `1.15.11` at commit `7481ed586043802876d047d09aeaa3a6b7834858` |
| SVE produce icons | Same repository, `Data/Objects` `Texture` + `SpriteIndex`, sliced from the object spritesheets | same commit |
| Exact quality roll, harvest quantity, and Speed-Gro algorithms | Community 1.6.8 decompilation: [`Dannode36/StardewValleyDecompiled`](https://github.com/Dannode36/StardewValleyDecompiled) — `Crop.cs`, `HoeDirt.cs` | commit `5844070873dcdd35f69750518e9fe0322f6523d9` |
| Wiki gold/day oracle | Printed values on the `Crops` page, one row per crop | `revid:193979` |

The decompiled source is used only to verify mechanics (quality roll order, stack behaviour, growth-day removal); no game code is copied into this repository. The SVE Fandom wiki is unreachable from this environment (Cloudflare 403), so SVE values come from the mod repository and are marked `single-source`.

### Snapshots

- `data/raw/vanilla/*.json` — wiki wikitext envelopes with page title, revision id, fetch time, and sha256.
- `data/raw/sve/*.json` — mod JSON envelopes with repository path, commit, version, and sha256.
- `data/raw/vanilla/meta.json`, `data/raw/sve/meta.json` — fetch summaries and the exact revision/commit pins.
- `data/processed/validation_report.md` — per-crop comparison against the wiki.

The vanilla simulator reproduces the wiki's printed gold/day: **32 checked, 32 passed, 0 failed, 7 skipped** because those seeds have no gold price, plus 5 alternative-variant warnings for Joja seed, irrigated rice, mature cactus, and free-seed cases. The 16 rows without a gold seed price (9 vanilla, 7 SVE) are never treated as zero cost.

## Run it

### Dashboard only (no install)

Open `dashboard/index.html` in a browser. Or:

```bash
xdg-open dashboard/index.html   # Linux
open dashboard/index.html       # macOS
```

### Reproduce the pipeline

Requires Python 3.14 and network access for the two fetch steps.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

.venv/bin/python -m scripts.fetch            # Wikipedia + SVE repository snapshots
.venv/bin/python -m scripts.build_dataset    # data/processed/crops.{csv,json}
.venv/bin/python -m scripts.parse_quality    # quality_ev.csv
.venv/bin/python -m scripts.fetch_icons      # wiki and mod icon assets
.venv/bin/python -m scripts.validate         # must exit 0
.venv/bin/python -m scripts.export_dashboard # dashboard/data.js
.venv/bin/python -m scripts.export_charts    # analysis/*.png
```

### Tests

```bash
.venv/bin/pytest -q
```

The suite covers parsers with saved snapshots, model edge cases, wiki validation, dashboard data parity between Python and JavaScript, icon coverage, and chart outputs. Current snapshot: 114 tests passing.

## Limitations

- 28-day seasons, planting day 1, Farming 10, deluxe fertilizer for the headline scenario, standard farm outdoor soil only, 3,427 tillable tiles.
- Greenhouse, Ginger Island, winter-only outdoor crops, and year-round crops in the seasonal rankings are excluded. Year-round crops (Tea Leaves, Fiber, Cactus Fruit) have a separate 112-day group.
- 16 rows have no gold seed price (9 vanilla, 7 SVE), including Ancient Fruit and the SVE barter/drop seeds. They are gross-only with a `seed cost unknown` flag; a zero seed cost would invent a marketplace fact.
- No Seed Maker economics. Fertilizer purchase cost, scarecrow/sprinkler overhead, and labor are not charged.
- Processed per-tile figures assume unlimited kegs/jars; the artisan panel isolates the machine-bound view. The planner uses the same assumption and a seed-only budget; fertilizer and machine costs are not charged.
- The planner's allocation is a near-optimal 2-crop search, not a global integer solver. It is labelled as a recommendation; the full ranking remains the authoritative table.
- SVE numbers are single-source. Fertilizer and Joja-price alternatives are reported as warnings, not modeled as ranking rows.
- Outputs are deterministic expectations: no RNG variance, daily-luck double harvests, or confidence intervals.

## Project layout

```
dashboard/            offline HTML/CSS/JS app, planner.js, data.js, vendored ECharts, icons
data/raw/             pinned snapshots: wiki wikitext, SVE JSON, sha256 metadata
data/processed/       crops.csv/json, summary.csv, quality_ev.csv, validation report
scripts/              fetch, parsers, model, validator, exporters, icon fetcher
analysis/             four static PNG charts
docs/                 spec, implementation plan, screenshots, icon contact sheet
tests/                pytest suite plus the Python↔JS parity test
```

## License

MIT for the source code. See [LICENSE](LICENSE). Copyright (c) 2026 dimassaa. Derived data tables keep the attribution and terms of the sources above.

Stardew Valley game assets and Stardew Valley Expanded assets used as crop icons are **not** covered by the MIT license. They remain the property of ConcernedApe and the SVE authors and are used here only for a non-commercial research artifact.

## Acknowledgements

Crop data and validation oracle: [Stardew Valley Wiki](https://stardewvalleywiki.com/). Expanded content and assets: [Stardew Valley Expanded](https://github.com/FlashShifter/StardewValleyExpanded) by FlashShifter. Stardew Valley is by ConcernedApe.
