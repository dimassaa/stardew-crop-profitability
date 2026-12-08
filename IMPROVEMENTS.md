# Improvements & Decisions

Project: Stardew Valley crop profitability research (vanilla 1.6 + SVE).
Ledger rule: decisions are recorded when made; risks are never deleted, only resolved.

## Decisions

- **D1 — Crop universe.** Vanilla 1.6.x (current) plus Stardew Valley Expanded 1.15.11. Planted crops only; forage is out (not "planting"). Rare/late-game crops (Ancient Fruit, Sweet Gem Berry, SVE equivalents) are included and labelled by availability.
- **D2 — Primary metric.** Net gold per day per tile, season-simulated: seeds are paid per planting, regrowing crops are amortized over the days the tile is occupied, multi-season crops use the consecutive-season window from their `Seasons` list. Secondary metrics: gross/day, net per season per tile, farm-scale net per season (`tile count` constant, wiki-cited), and wiki-style gold/day used only for validation.
- **D3 — Processing.** Raw produce is the main ranking. Keg / preserve jar / cask are a separate block with an explicit assumption of non-limiting machine throughput, plus a machine ROI table (uplift per machine-day).
- **D4 — Quality.** Expected-value pricing with quality distribution at Farming 10 and three fertilizer scenarios: none / quality / deluxe. Quality is irrelevant for processed goods (keg/jar), so it does not double-count.
- **D5 — Professions.** Baseline no professions; toggles for Tiller (+10% crop value), Agriculturist (+10% growth speed), Artisan (+40% processed goods).
- **D6 — Speed-Gro.** Deluxe Speed-Gro is a separate scenario axis; it only affects growth time (and therefore first-harvest timing), not quality.
- **D7 — Location.** Standard farm, outdoor soil only. Greenhouse and Ginger Island are out of scope: they mix year-round conditions into a seasonal ranking.
- **D8 — SVE data source.** The SVE wiki is unreachable from this environment (Fandom/Cloudflare 403). Authoritative source: public repo `FlashShifter/StardewValleyExpanded`, tag/state of 2025-09-10, manifest 1.15.11 (`Data/Crops`, `Data/Objects`, shop data, icon assets). This is more precise than the wiki; no second independent source for SVE, so SVE rows stay marked `single-source` until spot-checked.
- **D9 — Vanilla data source.** Stardew Valley Wiki, page `Crops` (wikitext via MediaWiki API), revision pinned per fetch; icons via MediaWiki `imageinfo` API. Wiki's printed gold/day values are the validation oracle for the parser and simulator.
- **D10 — Deliverable.** One static, offline HTML dashboard (English UI, warm light palette, locally vendored ECharts), openable from `file://`; plus CSV/JSON tables, a validation report, static PNG charts, and a README with per-season top-5.
- **D11 — Engineering.** Python 3.14 venv (`.venv`), pytest, beautifulsoup4, Pillow, matplotlib. Tests use fixtures and never touch the network; live fetches happen only in the ingestion script. Every row carries `source_url`, `source_version`, `fetched_at`.
- **D14 — Harvest timing.** A crop with N growth days matures on day N+1, not N: `Crop.newDay` advances overnight. The wiki's gold/day denominator stays `growth + (n−1)*regrow` (the day before the last harvest), which is why `simulate_cycle` keeps matching printed values while the season simulator now charges the true occupied window. This changed parsnip from 7 to 6 harvests per spring and Ancient Fruit from 9 to 8 per year.
- **D15 — Validation scope.** The first printed gold/day value is the base scenario and gates the check; later values encode Joja seed, irrigated rice, mature cactus, or free seeds and are reported as `WARN`, not modeled silently.
- **D12 — VCS.** Git repo initialized at the user's request. System identity `DimAss <dimon.kharkevich@gmail.com>` verified. One commit per task; no pushes without explicit approval.
- **D13 — Year-round plants.** Crops whose `Seasons` list covers all four seasons (Tea Leaves, Fiber, Cactus Fruit) are simulated from spring with a 112-day window and shown under a separate `year-round` season group. Default seasonal rankings exclude them, so a tea bush does not pose as a spring crop. Cactus Fruit has no documented fruit/vegetable type in the wiki lead, so its artisan product stays `None` (flag) until settled from game data.

## Risks

- **R1 — SVE wiki unavailable.** No independent cross-check for SVE numbers. Mitigation: authoritative mod source, spot-check a sample against the in-game data fields, label single-source rows.
- **R2 — Wiki page drift.** Crops page changes between game versions. Mitigation: pin revision id, store raw snapshot + sha256, record game version (1.6.x) in meta.
- **R3 — Extra-harvest formula.** 1.6 level scaling for extra produce is subtle (`ExtraHarvestChance`, `HarvestMaxIncreasePerFarmingLevel`). Mitigation: validate against the wiki's stated averages; if level dependence cannot be sourced, use level-0 averages, set slope 0, and mark conservative.
- **R4 — Quality probability table.** Extract the wiki "Crop Quality" table; if it is missing or ambiguous, derive from the documented formula and verify: rows sum to 1, deluxe stochastically dominates quality dominates none.
- **R5 — Growth-time rounding.** Speed-Gro and Agriculturist stack; day rounding can shift results by one harvest. Mitigation: pin the rule with wiki examples; test the boundary cases.
- **R6 — Multi-season windows.** Corn/wheat/sunflower/Ancient Fruit and SVE multi-season crops die or survive at boundaries; wrong window length inflates gold/day. Mitigation: explicit `season_window` tests at boundaries.
- **R7 — Missing seed prices.** 7 of 12 SVE crops have no gold seed price in the mod data (barter, drops, festivals; only 5 are sold for gold), and vanilla Rare Seed is festival-limited. Mitigation: `seed_price = None`, gross-only ranking behind a `seed cost unknown` chip, never silently zero; counts reported.
- **R8 — Icon extraction.** SVE icons are spritesheet slices; wrong sprite index yields a wrong or blank icon. Mitigation: coverage test + visual review of every icon sheet.
- **R9 — Assets licensing.** Icons are game/mod assets used for a private research artifact; README notes provenance and non-commercial use.
- **R10 — Machine throughput assumption.** Processed per-tile numbers assume unlimited kegs/jars; real farms are machine-bound. Mitigation: separate machine ROI table and a visible assumption note.
- **R11 — SVE files are JSON5.** `content.json`, `Objects.json`, and shop files carry a UTF-8 BOM and `//` comments; plain `json.load` fails. Mitigation: comment-aware loader with string-safe stripping, tested.
- **R12 — SVE `0/0` stacks (resolved).** Six SVE crops define `HarvestMinStack/MaxStack = 0`. `Crop.harvest` keeps the count at 1 unless a stack exceeds 1, so the parser normalises to `(1,1)` and records the raw values in notes. No zero-yield rows exist.

## Deferred

- Greenhouse, Ginger Island, and year-round crops.
- RNG variance / Monte Carlo confidence intervals for harvest counts.
- Seed Maker economics (free seeds from produce).
- Other mods (Ridgeside, Cornucopia, etc.).
- Labor/time cost (harvest clicks, walking), fertilizer cost, and scarecrow/sprinkler overhead.
- Joja vs Pierre price comparison beyond the base seed price.
