# Stardew Valley Crop Profitability

Vanilla 1.6.x plus Stardew Valley Expanded 1.15.11, ranked by **net gold per day
per tile** with every number traceable to a pinned source snapshot. The
deliverable is an offline dashboard, four static charts, the processed tables,
and a validation report — not a wiki copy.

## What this answers

Which crops are worth planting in each season, at Farming 10 with deluxe
fertilizer, once seed cost and the days a tile is occupied are charged? A
secondary table answers the same question after keg processing. The primary
metric is `net / window_days`, where the window is the crop's full occupied
season window, not the day of its last harvest.

## Results

The tables below are generated from `data/processed/summary.csv` (raw, deluxe
fertilizer) and `dashboard/data.js` (keg rows, harvest schedules, quality) with:

```bash
.venv/bin/python -m scripts.export_charts --tables
```

Do not edit the generated block by hand; rerun the command after a data change.

### Headline (generated)

- Best seasonal raw net/day with a known seed: **Sweet Gem Berry** — 143.67 g/day/tile, fall, 28-day window, 1 harvest.
- Best spring raw net: **Joja Berry** — 137.43 g/day/tile over an 84-day spring-to-fall window (15 harvests). It is not a 28-day crop, so it carries three seasons of seed cost and time in the denominator.
- Best keg net: **Joja Berry** — 496.15 g/day/tile, spring, 84-day window (keg + Artisan).
- Highest spring gross/day is **Gold Carrot** — 259.11 gross/day/tile over 84 days; its seed has no gold price, so it is gross-only and cannot enter a net ranking.

Net-ranked crops only: a seed with no gold price cannot produce a net result and is reported as gross-only under Caveats. Year-round crops are a separate group below.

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


Reading the tables:

- **Joja Berry tops spring at 137.43 net/day because it is an 84-day crop.**
  It survives spring, summer, and fall, so the denominator is 84 days and the
  result includes 15 harvests; it is not comparable to a 28-day spring crop.
  The best 28-day spring row is Strawberry at 32.74, then Cucumber at 31.56.
- **Fall's Sweet Gem Berry is the best seasonal net despite a single harvest**
  (143.67/day at a 28-day window) because its 1,000 g seed returns a 5,022.71 g
  harvest.
- **SVE rows lead the raw tables** (Joja Berry, Joja Veggie, Cucumber),
  and Gold Carrot has the highest spring gross overall. They carry the `SVE
  single-source` flag: the mod repository is the only source, and there is no
  independent SVE wiki cross-check.
- **Keg net/day assumes one keg per harvested item and unlimited machines.**
  It is a processing-potential number, not a farm layout. Artisan ×1.40 is
  applied; fertilizer and input quality are irrelevant for processed goods.
- **Gold Carrot is the highest spring gross/day (259.11) but not a net result.**
  Its seed has no gold price, so it is gross-only and excluded from every net
  table. Hiding it would overstate what is known; ranking it would invent a
  seed cost.

## Methodology

- **Season simulation.** Seasons are 28 days and planting happens on day 1. A
  crop with N growth days matures on day N+1 (`Crop.newDay` advances overnight);
  regrow crops are harvested at `growth+1, growth+1+regrow, …`; single-harvest
  crops are replanted whenever another full cycle fits. Multi-season crops use
  the consecutive-season window from the planting season. Net is
  `revenue − seed cost`, divided by the occupied window.
- **Seed costs.** One base shop seed per planting (Pierre price; documented
  festival/rare price where applicable), paid on planting day and on each
  replant. Regrow crops pay one seed for the whole window. A seed with no gold
  price is `None`, never `0`; the row becomes gross-only.
- **Quality EV.** Exact 1.6 `Crop.harvest` probabilities at Farming 10 with
  none/quality/deluxe fertilizer. Quality is rolled for **one item per stack**;
  the rest of the stack stays normal. Multipliers are 1.00 / 1.25 / 1.50 /
  2.00. Quality applies to raw produce only.
- **Speed-Gro and Agriculturist.** Exact replica of `HoeDirt.applySpeedIncreases`:
  `daysToRemove = ceil(total_growth_days × boost)`, one day per stage in order,
  at most three passes, phase 0 never below 1. The regrow interval is not
  shortened. Scenarios are none, Deluxe Speed-Gro, Agriculturist, and both.
- **Processing is separate.** Keg/jar/cask values bypass quality EV: wine 3×
  fruit base, juice 2.25× vegetable base, jelly/pickles 2× + 50, beer/ale/
  coffee/tea fixed. Machine days are 7 (keg), 3 (jar), 56 (cask aging). The
  per-tile processed numbers assume unlimited machine throughput; the artisan
  ROI table is the machine-bound view.

## Assumptions and caveats

- 28-day seasons; planting day 1; Farming level 10; deluxe fertilizer for the
  headline raw scenario; standard farm outdoor soil only; 3,427 tillable tiles
  for farm-scale figures.
- Greenhouse, Ginger Island, winter-only outdoor crops, and year-round crops in
  the seasonal rankings are excluded. Year-round crops (Tea Leaves, Fiber,
  Cactus Fruit) use a separate 112-day group.
- No Seed Maker: Ancient Fruit and 15 other rows have no gold seed price (16
  total: 7 SVE, 9 vanilla) and are gross-only. Two of those, Powdermelon and
  Void, are also winter-only and out of the outdoor window.
- The 7 SVE crops without a gold seed price are Ancient Ferns, Fungus, Gold
  Carrot, Shrub, Slime, Stalk, and Void. Five SVE crops are net-ranked:
  Butternut Squash, Cucumber, Joja Berry, Joja Veggie, Sweet Potato.
- SVE numbers are single-source from the pinned mod repository; the SVE Fandom
  wiki is unreachable from this environment. Treat SVE rows as strong but not
  independently cross-checked.
- Fertilizer purchase cost, scarecrow/sprinkler overhead, and labor are not
  charged. Deluxe fertilizer is a scenario axis, not a cost line.
- Outputs are deterministic expectations: no RNG draws, no daily-luck double
  harvests, no variance intervals.

## Data sources and versions

| Source | Version | Used for |
| --- | --- | --- |
| [Stardew Valley Wiki — Crops](https://stardewvalleywiki.com/Crops) | revid:193979 | Vanilla crop fields and printed gold/day oracle |
| [Stardew Valley Wiki — Fertilizer](https://stardewvalleywiki.com/Fertilizer) | revid:194274 | Quality probability tables |
| [Stardew Valley Wiki — Farm_Maps](https://stardewvalleywiki.com/Farm_Maps) | revid:195262 | 3,427 tillable tiles |
| [SVE 1.15.11](https://github.com/FlashShifter/StardewValleyExpanded/tree/7481ed586043802876d047d09aeaa3a6b7834858) | commit `7481ed586043802876d047d09aeaa3a6b7834858` | SVE crops, objects, shops, icon sheets |

Raw snapshots live under `data/raw/` with sha256 hashes; the SVE commit and
version are recorded in `data/raw/sve/meta.json`. Validation result:
**32 checked, 32 passed, 0 failed, 7 skipped** (`no_seed_price`), plus **5
alternative-variant WARNs** (Joja seed, irrigated rice, mature cactus, and
free-seed scenarios that the model does not rank). Schema and coverage pass;
details in `data/processed/validation_report.md`.

## Reproduce

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

.venv/bin/python -m scripts.fetch            # only network step for raw data
.venv/bin/python -m scripts.build_dataset
.venv/bin/python -m scripts.parse_quality
.venv/bin/python -m scripts.fetch_icons      # network: wiki/SVE icon assets
.venv/bin/python -m scripts.validate         # must exit 0
.venv/bin/python -m scripts.export_dashboard
.venv/bin/python -m scripts.export_charts    # analysis/*.png

.venv/bin/pytest -q
open dashboard/index.html
```

The dashboard is offline: no CDN, no runtime fetch, no external fonts. Data is
loaded from `dashboard/data.js` via `window.CROP_DATA`, and ECharts is vendored.

## Outputs

| Path | Contents |
| --- | --- |
| `dashboard/index.html` | Offline interactive dashboard with filters and drilldown |
| `data/processed/summary.csv` | Primary raw scenario, one row per crop-season |
| `data/processed/crops.csv`, `crops.json` | Full crop dataset with provenance |
| `data/processed/validation_report.md` | Wiki gold/day comparison and failures |
| `data/processed/quality_ev.csv` | Quality probability table at every Farming level |
| `analysis/01-ranking.png` | Spring raw net ranking, top 15 |
| `analysis/02-timeline.png` | Cumulative net by day, top 3 spring crops |
| `analysis/03-quality.png` | Quality distribution and EV at Farming 10 |
| `analysis/04-artisan.png` | Top 10 keg uplifts per machine-day |

## Out of scope

Greenhouse and Ginger Island; winter-only crops on the standard farm; Seed
Maker economics; other mods; RNG variance and confidence intervals; labor,
fertilizer, scarecrow, and sprinkler costs; Joja-versus-Pierre seed pricing
beyond the base shop price.

## Icon provenance

Crop icons are 16×16 or 32×32 game and SVE mod assets, fetched from the wiki
and the SVE repository; SVE produce icons are sliced from spritesheets at the
indices declared in `Data/Objects`. All 58 crops have an icon (0 missing). They
are used here for personal, non-commercial research and remain the property of
their respective authors. The visual contact sheet is
`docs/review/icons-contact-sheet.png`.
