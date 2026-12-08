# Project Rules — Stardew Crop Profitability

Inherits the global `~/.config/opencode/AGENTS.md`. This file tightens it for this repository.

## Data integrity

- No number in the dataset, model, or dashboard without a source. Every crop row carries `source_url`, `source_version`, `fetched_at`; raw snapshots carry sha256.
- Vanilla source: `stardewvalleywiki.com` via MediaWiki API, revision pinned. SVE source: public repo `FlashShifter/StardewValleyExpanded`, manifest 1.15.11, commit pinned.
- The SVE Fandom wiki is blocked from this environment (Cloudflare 403). Never retry it; use the mod repository.
- A missing price is `None`, never `0`. Missing data is flagged and listed in the report and UI.
- Parsers raise on unknown fields instead of guessing. Parsing rules live in code comments only where non-obvious.
- Never edit `data/raw/` by hand. It is a snapshot; re-fetch to change it.

## Model conventions

- One canonical `Crop` dataclass in `scripts/types.py`; no parallel crop types.
- Seasons are 28 days; planting day 1; Farming level 10 for production scenarios; standard farm outdoor; 3427 tillable tiles.
- Primary metric: net gold per day per tile over the occupied window (`net / window_days`).
- Wiki-style gold/day exists only for validation (`simulate_cycle`), never for ranking.
- Quality EV applies to raw produce only; processed goods ignore input quality; aging multiplies processed wine value.
- Growth speed follows the exact `applySpeedIncreases` algorithm; no approximating formulas.
- No RNG in outputs: expected values only.

## Tests and verification

- pytest; tests never touch the network. Live fetches happen only in `scripts/fetch.py`.
- Every task's deliverable is tested before commit. A task with failing tests is not done.
- Validation (`scripts/validate.py`) must exit 0 on the real dataset before any dashboard work is declared complete.
- Dashboard verification: `node --check`, data-pack schema test, contrast check, browser smoke test via `agent-browser`, saved screenshot.
- Report unverified claims as `unverified` with the check that would settle them.

## Dashboard

- English UI, warm light parchment palette, WCAG: text ≥ 4.5:1, chart marks ≥ 3:1.
- Offline only: no CDN, no runtime fetch, no external fonts; data via `window.CROP_DATA`.
- Color is never the only carrier of meaning: quality gets labels and values; bars get direct labels.
- Minimal prose; the most important numbers are the largest elements on screen.

## Git

- One commit per plan task, conventional message (`feat:`, `fix:`, `docs:`, `chore:`), system identity only.
- Do not push. Do not rewrite history. Do not commit `.venv/`, caches, or temporary screenshots outside `docs/review/`.
