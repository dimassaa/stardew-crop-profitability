# Stardew Crop Profitability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce verified crop profitability tables (vanilla 1.6 + SVE 1.15.11), a tested economic model, and one offline HTML dashboard that ranks crops by net gold per day per tile.

**Architecture:** Fetch pinned sources once into `data/raw/`, parse each source into a single `Crop` dataclass, merge and schema-check, then run a deterministic day-level simulator over scenario combinations (season × fertilizer × Speed-Gro × profession × processing). Export a self-contained `dashboard/data.js` consumed by a static ECharts page that also works from `file://`.

**Tech Stack:** Python 3.14 (`.venv`), pytest, beautifulsoup4 + lxml, Pillow, matplotlib; vanilla HTML/CSS/JS; vendored ECharts 5.5.1; Node only for `node --check` and browser smoke via the `agent-browser` skill.

**Spec:** `docs/specs/2026-12-08-crop-profitability.md` (decisions: `IMPROVEMENTS.md`).

## Global Constraints

- Vanilla game data source: `https://stardewvalleywiki.com` via MediaWiki API, revision id pinned per page. SVE source: `FlashShifter/StardewValleyExpanded` commit pinned, manifest version 1.15.11. The SVE wiki is blocked from this environment (Cloudflare 403) — do not retry it.
- Every crop row carries `source_url`, `source_version`, `fetched_at`; raw snapshots carry sha256.
- Tests never touch the network. Network access lives only in `scripts/fetch.py` (and the one-time ECharts vendoring step).
- Seasons are 28 days; planting on day 1; Farming level 10 for production scenarios; standard farm outdoor only; 3427 tillable tiles for farm-scale.
- Money: base prices are integers; computed values rounded to 2 decimals only at export.
- Dashboard: English UI, warm light palette, offline, no CDN, no runtime fetches; all data through `window.CROP_DATA` in `dashboard/data.js`.
- Text contrast ≥ 4.5:1; chart marks ≥ 3:1 against their background; quality is never encoded by color alone.
- Commits: conventional messages, one per task, system identity `DimAss <dimon.kharkevich@gmail.com>`; no pushes.
- Python dependencies installed only into `.venv` (no system pip).

## Review Focus

1. **Multi-season window** — a crop planted in `spring` with `Seasons = [spring, summer, fall]` must get 84 days; a `summer+fall` crop gets 56 from summer and 28 from fall. A wrong boundary inflates gold/day and the ranking.
2. **Missing seed price** — SVE/festival-only seeds must yield `seed_price = None` and be excluded from net rankings with a visible flag; never silently `0`.
3. **Extra harvest** — the geometric loop (`p/(1−p)`) and the level-scaled max stack (`floor(FL * HarvestMaxIncreasePerFarmingLevel)`) are independent; validation must run at the level the wiki used, production at 10.
4. **Quality vs processing** — quality EV applies only to raw produce; keg/jar output ignores input quality; cask aging multiplies the *processed* wine value and costs machine time, not tile time.
5. **Growth rounding** — `ceil(total * boost)` days removed round-robin across phases, max 3 passes, phase 0 floor 1. Off-by-one changes harvest counts.

---

### Task 1: Scaffold and raw ingestion

**Files:**
- Create: `.gitignore`, `requirements.txt`, `scripts/__init__.py`, `scripts/types.py`, `scripts/raw.py`, `scripts/fetch.py`, `tests/test_types.py`, `tests/test_raw.py`
- Create (by running fetch): `data/raw/vanilla/crops.json`, `data/raw/vanilla/fertilizer.json`, `data/raw/vanilla/farm_maps.json`, `data/raw/vanilla/meta.json`, `data/raw/sve/*.json`, `data/raw/sve/meta.json`

**Interfaces:**
- `scripts/types.py`:
```python
@dataclass(frozen=True)
class Crop:
    id: str                      # "vanilla:potato", "sve:ancient_ferns"
    name: str
    mod: str                     # "vanilla" | "sve"
    seasons: tuple[str, ...]     # subset of spring/summer/fall/winter, order preserved
    phases: tuple[int, ...]      # DaysInPhase without the 99999 sentinel
    regrow_days: int | None
    seed_price: int | None
    availability: str            # "shop"|"festival"|"rare"|"special"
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
    wiki_gpd: tuple[float, ...] | None = None  # validation only; every printed variant

    def growth_days(self) -> int: ...
```
- `scripts/raw.py`:
```python
@dataclass(frozen=True)
class RawDoc:
    name: str
    content: str
    source_url: str
    source_version: str
    fetched_at: str
    sha256: str

def sha256_text(text: str) -> str
def save_raw(path: Path, doc: RawDoc) -> None
def load_raw(path: Path) -> RawDoc
def load_raw_dir(dir: Path) -> dict[str, RawDoc]   # keyed by doc.name
```
- `scripts/fetch.py`:
```python
SVE_RAW = "https://raw.githubusercontent.com/FlashShifter/StardewValleyExpanded/{commit}/{path}"
def wiki_api_url(page: str, prop: str = "wikitext") -> str
def fetch_wiki_page(page: str) -> RawDoc          # parse API, pin revid in source_version
def fetch_sve_sources() -> list[RawDoc]           # tree API once, then raw.githubusercontent
def main() -> None
```
`fetch_wiki_page` uses `https://stardewvalleywiki.com/mediawiki/api.php`, sends a normal browser User-Agent (plain urllib is 403), stores `source_version = f"revid:{revid}"`, and writes a JSON envelope `{name, content, source_url, source_version, fetched_at, sha256}`. `fetch_sve_sources` pins `source_version = "1.15.11@<commit>"`, URL-encodes paths (`%20` for spaces, `%5B`/`%5D` for brackets), and fetches `manifest.json`, `code/Items/Crops.json`, `code/Items/Objects.json`, the full `code/Shops/**/*.json` list, plus the `code/Items/Crops.json` tree listing. Every SVE JSON is read with `encoding="utf-8-sig"` (CP files start with a BOM). Store `data/raw/vanilla/meta.json` and `data/raw/sve/meta.json` with fetch timestamps and revision/commit.

- [ ] **Step 1: Create the venv and install dependencies**

```bash
python3 -m venv .venv && .venv/bin/pip install -q pytest beautifulsoup4 lxml pillow matplotlib
printf '.venv/\n__pycache__/\n.pytest_cache/\n*.pyc\nnode_modules/\n' > .gitignore
```
`requirements.txt` gets the exact installed versions (`pip freeze`).

- [ ] **Step 2: Write failing tests for `Crop` and raw IO**

```python
def test_growth_days_sums_phases():
    crop = make_crop(phases=(1, 2, 1, 2))
    assert crop.growth_days() == 6

def test_save_raw_roundtrip(tmp_path):
    doc = RawDoc(name="crops", content="x", source_url="u", source_version="v",
                 fetched_at="2026-12-08T00:00:00Z", sha256=sha256_text("x"))
    save_raw(tmp_path / "crops.json", doc)
    assert load_raw(tmp_path / "crops.json") == doc

def test_wiki_api_url_pins_prop():
    url = wiki_api_url("Crop_Growth_Calendars")
    assert "Crop_Growth_Calendars" in url and "format=json" in url

def test_load_raw_accepts_bom(tmp_path):
    p = tmp_path / "sve.json"
    p.write_text('\ufeff{"name": "x", "content": "y", "source_url": "u",'
                 ' "source_version": "v", "fetched_at": "t", "sha256": "s"}', encoding="utf-8")
    assert load_raw(p).content == "y"
```

- [ ] **Step 3: Run tests, verify they fail on missing modules**

Run: `.venv/bin/pytest tests/test_types.py tests/test_raw.py -q`
Expected: import/attribute errors.

- [ ] **Step 4: Implement `types.py`, `raw.py`, `fetch.py`**

`save_raw` writes UTF-8 JSON with `ensure_ascii=False, indent=1` and atomic replace. `fetch_wiki_page` retries once on 5xx, refuses a response without `parse.revid`. `fetch_sve_sources` uses the GitHub tree API only once (60 req/h unauthenticated limit); every file fetch goes to `raw.githubusercontent.com`.

- [ ] **Step 5: Run tests, then run the fetch once**

Run: `.venv/bin/pytest tests/test_types.py tests/test_raw.py -q` → PASS.
Run: `.venv/bin/python -m scripts.fetch`
Expected: `data/raw/vanilla/{crops,fertilizer,farm_maps}.json` and `data/raw/sve/` populated; `meta.json` shows `revid` for each wiki page and `1.15.11@<sha>` for SVE. Record the sha256 of every file.

- [ ] **Step 6: Commit**

```bash
git add .gitignore requirements.txt scripts tests data/raw docs/specs docs/superpowers IMPROVEMENTS.md
git commit -m "chore: scaffold repo and pin raw Stardew data sources"
```

---

### Task 2: Parse vanilla crops from wiki wikitext

**Files:**
- Create: `scripts/parse_vanilla.py`, `tests/test_parse_vanilla.py`

**Interfaces:**
- `parse_vanilla_crops(wikitext: str) -> list[Crop]` — one `Crop` per `===[[File:...]] [[Name]]===` section on the `Crops` page.
- `wiki_gpd` holds every printed gold/day value in table order. Values are variants, not a fixed pair: potato prints base and extra-produce values (`5.0`, `≈8.33`), corn prints summer-only and summer+fall values (`≈1.92`, `≈7.41`), coffee prints bought-seed and free-seed values. Keep the order and the raw text notes.

**Parsing pins** (verify against the saved raw file, not from memory):
- Stage durations from the row after the stage icons (`1 day`, `2 days`); `growth_days` from `Total: N days`.
- `seed_price`: first `{{Price|N}}` inside the section's seed cell, preferring Pierre; festival/rare price if no shop price is printed.
- `sell_price`: base argument of `{{Qualityprice|Name|N|...}}`.
- `harvest_min`/`harvest_max`: from prose (`Yields at least 1 ...`, `3 blueberries per harvest`) or default `1`/`1`.
- `extra_harvest_chance`: from prose (`chance to produce, on average, 0.25 extra` → `p/(1−p)=0.25` ⇒ `p=0.2`) or the `Extra Harvest` note; store the chance, not the average.
- `regrow_days`: from the "Regrowth" row (`Regrowth: N days` / prose "regrows every N days"), else `None`.
- `availability`: `"shop"` when a Pierre/Joja price is printed; `"festival"` when the seed is festival-only (e.g., Strawberry at the Egg Festival); `"rare"` for Traveling Cart/Rare Seed items; `"special"` for quest/artifact-gated crops (Ancient Fruit).
- `seasons` from the page's season sections (Spring/Summer/Fall crops), preserving order.
- `wiki_gpd`: every `{{Price|X}}/d` value in the gold-per-day cell, in printed order (with any `≈` prefix stripped); keep the cell's footnote text in `notes`.
- Multi-season crops may appear under several season sections (Corn under Summer and Fall). Merge sections with the same crop name, union `seasons` preserving page order, and assert no duplicate names in the result.
- `source_url = "https://stardewvalleywiki.com/Crops"`, `source_version` copied from the raw envelope.

- [ ] **Step 1: Write failing tests**

```python
FIXTURE = json.loads(Path("data/raw/vanilla/crops.json").read_text(encoding="utf-8"))["content"]

def test_parsnip():
    c = by_name(parse_vanilla_crops(FIXTURE))["Parsnip"]
    assert (c.phases, c.seed_price, c.sell_price) == ((1, 1, 1, 1), 20, 35)
    assert c.wiki_gpd == (3.75,)

def test_potato_extra_units():
    c = by_name(parse_vanilla_crops(FIXTURE))["Potato"]
    assert c.extra_harvest_chance == pytest.approx(0.2)
    assert c.growth_days() == 6 and c.harvest_min == 1 and c.harvest_max == 1
    assert c.wiki_gpd[0] == pytest.approx(5.0, abs=0.01)
    assert c.wiki_gpd[1] == pytest.approx(8.33, abs=0.01)

def test_blueberry_and_corn():
    crops = by_name(parse_vanilla_crops(FIXTURE))
    assert (crops["Blueberry"].regrow_days, crops["Blueberry"].harvest_min) == (4, 3)
    assert crops["Corn"].seasons == ("summer", "fall")
    assert crops["Ancient Fruit"].growth_days() == 28

def test_every_row_is_sane():
    crops = parse_vanilla_crops(FIXTURE)
    assert len(crops) >= 30
    for c in crops:
        assert c.growth_days() > 0 and c.sell_price > 0 and c.seasons
        assert 0 <= c.extra_harvest_chance < 1
        assert c.availability in {"shop", "festival", "rare", "special"}

def test_availability_labels():
    crops = by_name(parse_vanilla_crops(FIXTURE))
    assert crops["Parsnip"].availability == "shop"
    assert crops["Strawberry"].availability == "festival"
    assert crops["Ancient Fruit"].availability == "special"
```

- [ ] **Step 2: Run tests, verify they fail**
- [ ] **Step 3: Implement the parser**

Parse sections first, then fields within each section. Use BeautifulSoup only for the HTML fragments inside cells if wikitext regex becomes unreadable; keep the raw wikitext as the source of truth. Unknown/missing fields raise `ParseError(f"{crop}: {field}")` — no silent defaults.

- [ ] **Step 4: Run tests, verify they pass**

Run: `.venv/bin/pytest tests/test_parse_vanilla.py -q`
Expected: PASS, ≥30 crops.

- [ ] **Step 5: Commit**

```bash
git add scripts/parse_vanilla.py tests/test_parse_vanilla.py
git commit -m "feat: parse vanilla crop data from the wiki"
```

---

### Task 2b: Enrich vanilla crops with types and season variants

**Why:** the `Crops` page does not print fruit/vegetable type, and it prints several gold/day variants per crop (season, extra produce, free seeds). Without types, the artisan block is nearly empty; without variant semantics, validation cannot tell a parsing bug from a legitimate alternative. Individual crop pages carry category tags (`Fruits`, `Vegetables`, `Spring crops`, …).

**Files:**
- Create: `scripts/fetch_crop_meta.py`, `tests/test_parse_vanilla_meta.py`
- Modify: `scripts/parse_vanilla.py`
- Output: `data/raw/vanilla/crop_meta.json`

**Interfaces:**
- `fetch_crop_meta(names: list[str]) -> RawDoc` — batched MediaWiki query, max 50 titles per request, `prop=categories|info`, `cllimit=max`; store `{name: {categories: [...], lastrevid: N}}` as JSON; `source_version = f"meta:{max_lastrevid}"`.
- `parse_vanilla_crops(wikitext: str, meta: dict[str, list[str]] | None = None) -> list[Crop]` — when `meta` is present, use it for both fields; when absent, keep the page-section seasons and `artisan_product=None` (the existing Task 2 behaviour stays valid on its own).
- Season mapping: category `Spring crops`/`Summer crops`/`Fall crops`/`Winter crops` → season. Categories win over page sections, which fixes Coffee Bean (`spring`, `summer`).
- Artisan mapping: `Fruits` → `"wine"`, `Vegetables` → `"juice"`, `Flowers` → `None`; explicit overrides by name: Wheat → `"beer"`, Hops → `"ale"`, Coffee Bean → `"coffee"`, Tea Leaves → `"tea"`.

- [ ] **Step 1: Write failing tests**

```python
def test_coffee_bean_seasons():
    crops = by_name(parse_vanilla_crops(FIXTURE, META))
    assert crops["Coffee Bean"].seasons == ("spring", "summer")

def test_types_feed_artisan_block():
    crops = by_name(parse_vanilla_crops(FIXTURE, META))
    assert crops["Blueberry"].artisan_product == "wine"
    assert crops["Cauliflower"].artisan_product == "juice"
    assert crops["Tulip"].artisan_product is None
    assert crops["Wheat"].artisan_product == "beer"

def test_gpd_variants_kept_in_order():
    crops = by_name(parse_vanilla_crops(FIXTURE, META))
    assert crops["Corn"].wiki_gpd == pytest.approx((1.92, 7.41))
    assert crops["Potato"].wiki_gpd == pytest.approx((5.0, 8.33))
```

- [ ] **Step 2: Fetch categories for all parsed crop names**

Run: `.venv/bin/python -m scripts.fetch_crop_meta`
Expected: every crop name resolves to at least one category; `crop_meta.json` records lastrevid per page.

- [ ] **Step 3: Extend the parser and run tests**

Run: `.venv/bin/pytest tests/test_parse_vanilla_meta.py tests/test_parse_vanilla.py -q`
Expected: PASS; Coffee Bean has two seasons; every fruit/vegetable has an artisan product; `wiki_gpd` keeps all variants.

- [ ] **Step 4: Commit**

```bash
git add scripts/fetch_crop_meta.py scripts/parse_vanilla.py tests/test_parse_vanilla_meta.py data/raw/vanilla/crop_meta.json
git commit -m "feat: add vanilla crop types and season variants"
```

---

### Task 3: Parse SVE crops from the mod source

**Files:**
- Create: `scripts/parse_sve.py`, `tests/test_parse_sve.py`

**Interfaces:**
- `parse_sve_crops(raw: dict[str, RawDoc]) -> list[Crop]` — keys `crops`, `objects`, `manifest`, and every shop doc.
- `load_cp_json(text: str) -> dict` — strips a UTF-8 BOM and `//` / `/* */` comments outside strings, then parses. SVE `Objects.json` and shop files are JSON5-style with comments; plain `json.load` fails.
- `id = "sve:" + <seed display name>` with `Seed`/`Seeds`/`Starter` removed, lowercased, non-alphanumerics → `_` (e.g., `Ancient Ferns Seed` → `sve:ancient_ferns`, `Void Seed` → `sve:void`).
- Seed price = minimum positive `Price` for the seed item id across all shop files; `None` when absent, with a note naming the seed id.
- `availability`: `"shop"` if any shop sells the seed; `"festival"` if the only seller is a festival shop; `"rare"`/`"special"` for non-shop acquisition; `None` seeds with no known source are `"rare"` and flagged.
- Produce price from `Data/Objects` `Price` (fallback: `Name` lookup in the parse result; if unresolved, `sell_price = 0` is forbidden — raise and list the item id).
- Categories from the object `Category`/`Type`: fruit → `wine`, vegetable → `juice`; explicit overrides by item name for wheat (`beer`), hops (`ale`), coffee bean (`coffee`), tea leaves (`tea`); flowers/no-category → `None`.
- `phases = tuple(DaysInPhase)`; `regrow_days = RegrowDays if > 0 else None`; `harvest_min = HarvestMinStack`, `harvest_max = HarvestMaxStack`, `harvest_max_increase_per_level = HarvestMaxIncreasePerFarmingLevel`, `extra_harvest_chance = ExtraHarvestChance`.
- `HarvestMinStack/HarvestMaxStack = 0` appears for six SVE crops, but `Crop.Harvest` keeps the count at 1 unless a stack exceeds 1: store effective `(1, 1)` and put `raw stacks 0/0` in `notes`. Never store 0 units.

- [ ] **Step 1: Write failing tests**

```python
RAW = load_raw_dir(Path("data/raw/sve"))

def test_ancient_ferns_matches_source():
    c = by_id(parse_sve_crops(RAW))["sve:ancient_ferns"]
    assert c.seasons == ("summer",)
    assert c.growth_days() == 12
    assert (c.harvest_min, c.harvest_max) == (2, 4)
    assert c.extra_harvest_chance == pytest.approx(0.05)
    assert c.regrow_days is None

def test_exact_crop_set():
    crops = parse_sve_crops(RAW)
    assert len(crops) == 12
    assert {c.id for c in crops} == SVE_IDS  # pinned from code/Items/Crops.json
    assert min(c.harvest_min for c in crops) >= 1
    assert sum("raw stacks 0/0" in c.notes for c in crops) == 6

def test_scale_and_prices():
    crops = parse_sve_crops(RAW)
    for c in crops:
        assert c.sell_price > 0
        assert c.seed_price is None or c.seed_price > 0
    assert sum(1 for c in crops if c.seed_price is not None) == 5
    assert sum(1 for c in crops if c.seed_price is None) == 7

def test_cp_json_handles_comments_and_bom():
    text = '\ufeff{"a": "http://x", // comment\n "b": 2 /* block */}'
    assert load_cp_json(text) == {"a": "http://x", "b": 2}

def test_missing_seed_price_is_not_zero():
    crops = parse_sve_crops(minimal_raw_without_shop())
    assert crops[0].seed_price is None
    assert "seed" in crops[0].notes.lower()
```

Add two more pinned crops after inspecting the JSON; cite the JSON path in a comment (e.g., `code/Items/Crops.json -> Entries["FlashShifter..."]`).

- [ ] **Step 2: Run tests, verify they fail**
- [ ] **Step 3: Implement the parser**

Load the CP envelope (`Changes[].Entries`); merge multiple entries. Do not guess prices: every unresolved produce item is collected into one error listing all ids. Seed ids are `Entries` keys; shop entries reference them via `ItemId` (check both qualified and unqualified forms).

- [ ] **Step 4: Run tests, verify they pass**

Run: `.venv/bin/pytest tests/test_parse_sve.py -q` → PASS.

- [ ] **Step 5: Commit**

```bash
git add scripts/parse_sve.py tests/test_parse_sve.py
git commit -m "feat: parse Stardew Valley Expanded crops from mod data"
```

---

### Task 4: Merge dataset and schema validation

**Files:**
- Create: `scripts/build_dataset.py`, `tests/test_build_dataset.py`
- Output: `data/processed/crops.csv`, `data/processed/crops.json`

**Interfaces:**
- `build_crops() -> list[Crop]` — runs both parsers from `data/raw` and sorts by `(mod, name)`.
- `load_crops() -> list[Crop]` — reads `data/processed/crops.json` (used by later tasks and tests).
- `write_dataset(crops, out_dir: Path) -> None` — JSON list of dataclass dicts + CSV with the same columns, stable order.
- `check_schema(crops) -> list[str]` — returns human-readable issues; empty means OK.

Schema checks: unique `id`, unique `(mod, name)`, `seasons ⊆ {spring,summer,fall,winter}`, `phases` non-empty positive integers, `sell_price > 0`, `seed_price is None or > 0`, `1 <= harvest_min <= harvest_max`, `extra_harvest_chance ∈ [0,1)`, `availability ∈ {shop,festival,rare,special}`, every `artisan_product` in the allowed set, provenance non-empty. Vanilla ≥ 30 rows, SVE exactly 12 rows.

- [ ] **Step 1: Write failing tests**

```python
def test_schema_rejects_zero_seed_price():
    bad = replace(make_crop(), seed_price=0)
    assert any("seed_price" in issue for issue in check_schema([bad]))

def test_real_dataset_has_both_mods():
    crops = build_crops()
    assert {c.mod for c in crops} == {"vanilla", "sve"}
    assert check_schema(crops) == []
```

- [ ] **Step 2: Run tests, verify they fail**
- [ ] **Step 3: Implement merge + writers**
- [ ] **Step 4: Run tests and build the dataset**

Run: `.venv/bin/pytest tests/test_build_dataset.py -q` → PASS.
Run: `.venv/bin/python -m scripts.build_dataset`
Expected: `data/processed/crops.json` with ≥45 rows (≥30 vanilla + 12 SVE); `crops.csv` header identical to JSON keys; spot-check Potato and Ancient Ferns; the six SVE `raw stacks 0/0` notes are present.

- [ ] **Step 5: Commit**

```bash
git add scripts/build_dataset.py tests/test_build_dataset.py data/processed/crops.csv data/processed/crops.json
git commit -m "feat: merge vanilla and SVE crops with schema validation"
```

---

### Task 5: Economic model

**Files:**
- Create: `scripts/model.py`, `scripts/parse_quality.py`, `tests/test_model.py`, `docs/references/game-code.md`
- Output: `data/processed/quality_ev.csv`

**Interfaces:**
- `QUALITY_MULT = {"normal": 1.0, "silver": 1.25, "gold": 1.5, "iridium": 2.0}`
- `quality_distribution(fertilizer: str, farming_level: int) -> dict[str, float]` — exact 1.6 roll math; `fertilizer ∈ {"none","quality","deluxe"}` (map to quality boost 0/2/3).
- `growth_days_with_boost(crop: Crop, boost: float) -> int` — exact `applySpeedIncreases` replica.
- `expected_units(crop: Crop, farming_level: int) -> float`
- `season_window(crop: Crop, start_season: str) -> int` — consecutive 28-day seasons from `start_season` while each season is in `crop.seasons`; 0 when `start_season` is not allowed.
- `@dataclass(frozen=True) Scenario: fertilizer="none"; speed_gro=False; tiller=False; agriculturist=False; processing="raw"; artisan=False; aging=False`
- `price_per_unit(crop, scenario, farming_level=10) -> float | None` — `None` for unsupported processing.
- `artisan_value(crop, processing, artisan=False, aging=False) -> tuple[float, int]` — `(value_per_item, machine_days)`; raises `UnsupportedProcessing` for flowers/unsupported crops.
- `simulate(crop, start_season, scenario, farming_level=10) -> Simulation` with `harvests: list[Harvest(day, units, revenue)]`, `seed_cost`, `gross`, `net`, `window_days`, `net_per_day`, `gross_per_day`, `feasible`.
- `simulate_cycle(crop, start_season, level, use_extra_units: bool) -> tuple[float, int]` — wiki-style: one planting, window = `growth + (n−1)*regrow` (the wiki's day count), clipped by the season window, no quality, no professions; returns `(net, days)`.
- `artisan_rows(crops) -> list[dict]` — product, raw value, processed value, machine days, uplift per machine day.
- `scenario_grid() -> list[Scenario]` — 3 fertilizers × 2 Speed-Gro × 4 profession combos (none, Tiller, Agriculturist, both) × 4 processing modes (raw, keg, keg_aged, jar); `keg_aged` maps to `processing="keg", aging=True`.
- `simulate` applies quality EV at `farming_level` (default 10); `simulate_cycle` deliberately does not, because the wiki's printed gold/day is pre-quality.

**Rules to implement exactly** (source: `docs/references/game-code.md` with URLs and line refs):
- Quality: `g = 0.2*(FL/10) + 0.2*boost*((FL+2)/12) + 0.01`, `s = min(0.75, 2g)`; `P_irid = g/2` only when boost == 3; `P_gold = (1−P_irid)*g`; `P_silver = (1−P_irid−P_gold)*(1 if boost==3 else s)`; `P_normal = rest`.
- Speed: `total = sum(phases)`; `remove = ceil(total * boost)`; up to 3 passes over phases, decrement phase if `(i > 0 or phase > 1) and phase > 0`, stop at `remove == 0`. Regrow untouched.
- Units: `max_adj = harvest_max + floor(FL * inc)`; base expectation `(harvest_min + max_adj)/2`; extra `p/(1−p)` with `p = min(0.9, extra_harvest_chance)`. Total expected units per harvest, apply quality EV to price, not to units.
- Single harvest: first harvest at `growth+1`, then every `growth` days while `≤ window`; seeds paid per cycle.
- Regrow: harvest days `growth+1, growth+1+regrow, … ≤ window`; one seed.
- Processing: wine 3×, juice 2.25×, beer 200, ale 300, coffee 150, tea 100; jar `2×base+50`; Artisan ×1.4; aged iridium wine ×2 with 56 machine days (not tile days); quality ignored for keg/jar.
- Farm scale: `net_per_season_per_tile * 3427` (export only).

- [ ] **Step 1: Write failing tests (synthetic + golden)**

```python
def test_parsnip_season():
    r = simulate(parsnip(), "spring", Scenario())
    assert r.harvests[-1].day == 28 and len(r.harvests) == 7
    assert r.net == pytest.approx(151.04775, abs=1e-2)
    assert r.net_per_day == pytest.approx(5.39456, abs=1e-3)

def test_potato_extra_units():
    r = simulate(potato(), "spring", Scenario())
    assert len(r.harvests) == 4
    assert r.net_per_day == pytest.approx(9.82786, abs=1e-3)

def test_blueberry_regrow():
    r = simulate(blueberry(), "summer", Scenario())
    assert [h.day for h in r.harvests] == [13, 17, 21, 25]
    assert r.net_per_day == pytest.approx(22.5989, abs=1e-3)

def test_corn_multi_season():
    r = simulate(corn(), "summer", Scenario())
    assert r.window_days == 56 and len(r.harvests) == 11
    assert r.net_per_day == pytest.approx(8.98879, abs=1e-3)

def test_ancient_fruit_window():
    r = simulate(ancient_fruit(), "spring", Scenario())
    assert r.window_days == 84 and len(r.harvests) == 9
    assert r.net_per_day == pytest.approx(68.8137, abs=1e-2)

def test_cycle_matches_wiki_without_quality():
    assert simulate_cycle(parsnip(), "spring", 0, False) == (15.0, 4)
    assert simulate_cycle(potato(), "spring", 0, False) == (30.0, 6)
    assert simulate_cycle(potato(), "spring", 0, True) == (50.0, 6)
    assert simulate_cycle(corn(), "summer", 0, False) == (400.0, 54)
    assert simulate_cycle(corn(), "fall", 0, False) == (50.0, 26)

def test_season_window_boundaries():
    assert season_window(corn(), "summer") == 56
    assert season_window(ancient_fruit(), "fall") == 28
    assert season_window(ancient_fruit(), "winter") == 0
    assert season_window(parsnip(), "summer") == 0

def test_speed_gro_rounding():
    assert growth_days_with_boost(parsnip(), 0.25) == 3
    assert growth_days_with_boost(parsnip(), 0.35) == 2
    assert growth_days_with_boost(corn(), 0.0) == 14

def test_tiller():
    r = simulate(parsnip(), "spring", Scenario(tiller=True))
    assert r.net_per_day == pytest.approx(6.43402, abs=1e-3)

def test_quality_tables_are_not_empty():
    table = read_quality_csv()
    assert set(table) == {"none", "basic", "quality", "deluxe"}
    for fertilizer, levels in table.items():
        assert len(levels) >= 11, fertilizer

def test_quality_matches_wiki_table():
    table = read_quality_csv()
    for fert in ("none", "quality", "deluxe"):
        for level in range(11):
            dist = quality_distribution(fert, level)
            assert sum(dist.values()) == pytest.approx(1.0, abs=1e-9)
            for q in QUALITY_MULT:
                assert dist[q] == pytest.approx(table[fert][level][q], abs=0.011)
            ev = sum(dist[q] * QUALITY_MULT[q] for q in QUALITY_MULT)
            assert ev == pytest.approx(table[fert][level]["ev"], abs=0.011)

def test_starfruit_processing():
    assert artisan_value(starfruit(), "keg") == (2250, 7)
    assert artisan_value(starfruit(), "keg", artisan=True) == (3150, 7)
    assert artisan_value(starfruit(), "jar") == (1550, 3)
```

- [ ] **Step 2: Run tests, verify they fail**
- [ ] **Step 3: Parse the quality table**

`parse_quality.py` reads `data/raw/vanilla/fertilizer.json`, extracts the four level tables (no fertilizer / basic / quality / deluxe; the deluxe table has an iridium column), and writes `quality_ev.csv` with `fertilizer,farming_level,normal,silver,gold,iridium,ev_multiplier`. The CSV is an oracle, not the runtime source: runtime uses the formula, and the test compares them.

- [ ] **Step 4: Implement the model, then run tests**

Run: `.venv/bin/pytest tests/test_model.py -q` → PASS.

- [ ] **Step 5: Write `docs/references/game-code.md`**

Record exact source URLs and line ranges for `HoeDirt::applySpeedIncreases`, crop quality rolls, and harvest quantity; note the decompiled snapshot date and that it targets 1.6.

- [ ] **Step 6: Commit**

```bash
git add scripts/model.py scripts/parse_quality.py tests/test_model.py docs/references data/processed/quality_ev.csv
git commit -m "feat: add profitability model with exact 1.6 crop mechanics"
```

---

### Task 6: Wiki gold-per-day validation

**Files:**
- Create: `scripts/validate.py`, `tests/test_validate.py`
- Output: `data/processed/validation_report.md`, `data/processed/summary.csv`

**Interfaces:**
- `validate(crops: list[Crop]) -> list[Issue]` — `Issue(crop_id, check, expected, actual, status)`.
- `load_summary() -> list[dict]` — reads `data/processed/summary.csv` for README and tests.
- `main()` writes the report and exits non-zero on any `FAIL`.
- `summary.csv`: per crop and start season at the primary scenario (`deluxe` fertilizer, no Speed-Gro, no profession, raw): `net_per_day`, `gross_per_day`, `net_per_season_per_tile`, `farm_scale_net`, `first_harvest_day`, `last_harvest_day`, `harvests`, `feasible`, `flag`.

Checks:
1. Schema (reuse `check_schema`).
2. For every vanilla crop with `wiki_gpd` and a known seed price: run `simulate_cycle` for each start season at Farming 0, with and without extra produce. The **first** printed value (base scenario) must match a computed value within 0.11; later variants (Joja seed, irrigated rice, mature cactus, free seeds) are compared and reported `WARN` when the model does not represent them. Crops with `seed_price is None` are skipped and listed as `not_validated:no_seed_price`.
3. SVE rows: 5 net-ranked; 7 with `seed_price is None` flagged `seed_unknown` and ranked by gross only; never treated as zero.
4. Coverage: ≥30 vanilla rows with a printed gold/day value were checked; exactly 12 SVE rows present, with the 7 seed-price gaps flagged rather than failed.
5. Provenance present on every row.

- [ ] **Step 1: Write failing tests**

```python
def test_validator_flags_wrong_value():
    crop = replace(make_crop(name="Fake", wiki_gpd=(99.0,)), sell_price=1)
    issues = validate([crop])
    assert any(i.check == "wiki_gpd" and i.status == "FAIL" for i in issues)

def test_real_dataset_passes():
    issues = validate(build_crops())
    failures = [i for i in issues if i.status == "FAIL"]
    assert failures == [], failures
```

- [ ] **Step 2: Run tests, verify they fail**
- [ ] **Step 3: Implement validation and summary export**
- [ ] **Step 4: Run validation, inspect the report**

Run: `.venv/bin/pytest tests/test_validate.py -q` → PASS.
Run: `.venv/bin/python -m scripts.validate`
Expected: report lists every checked vanilla crop with `wiki`, `computed`, `delta`; `FAIL` count 0. Manually inspect the 10 largest deltas and confirm they are rounding, not parsing errors.

- [ ] **Step 5: Commit**

```bash
git add scripts/validate.py tests/test_validate.py data/processed/validation_report.md data/processed/summary.csv
git commit -m "feat: validate simulated profits against wiki gold-per-day"
```

---

### Task 7: Icons

**Files:**
- Create: `scripts/fetch_icons.py`, `tests/test_icons.py`
- Output: `dashboard/assets/icons/*.png`, `data/processed/icons.json`

**Interfaces:**
- `fetch_vanilla_icon(name: str, out_dir: Path) -> Path` — MediaWiki `imageinfo` for `File:<Name>.png`, original URL, saved as `vanilla_<slug>.png`.
- `fetch_quality_icons(out_dir) -> dict[str, Path]` — coin `File:Gold.png`; quality markers `File:Silver Quality.png`, `File:Gold Quality.png`, `File:Iridium Quality.png` (verified via the MediaWiki API; normal quality has no star and is rendered as a neutral CSS dot).
- `slice_sve_icon(object_entry: dict, out_dir: Path, slug: str) -> Path` — SVE produce icons come from `Data/Objects` (`Texture` + `SpriteIndex`), **not** `Data/Crops` (crop textures are growth sprites). Fetch the object texture sheet, compute `cols = width // 16`, `rows = height // 16`, assert `SpriteIndex < rows * cols`, crop `16×16`, save as `sve_<slug>.png`.
- `build_icon_manifest(crops, out_dir) -> dict` — `{crop_id: relative_path}`, plus `missing: [crop_id]` and `out_of_window: [{crop_id, reason}]` (winter-only SVE crop).
- `load_icon_manifest() -> dict` — reads `data/processed/icons.json`.

Rules: icons are 16×16 or 32×32 PNG with alpha; a missing icon is recorded in `missing`, never replaced by a wrong crop's sprite. `icons.json` is written only after every crop either resolves or is listed.

- [ ] **Step 1: Write failing tests**

```python
def test_manifest_covers_dataset():
    manifest = load_icon_manifest()
    crops = load_crops()
    missing = set(manifest["missing"])
    out_of_window = {row["crop_id"] for row in manifest["out_of_window"]}
    for c in crops:
        assert c.id in manifest["crops"] or c.id in missing or c.id in out_of_window
    assert len(missing) <= 3
    assert any(row["reason"].startswith("winter") for row in manifest["out_of_window"])

def test_icons_are_square_png():
    for path in load_icon_manifest()["crops"].values():
        img = Image.open(Path("dashboard") / path)
        assert img.width == img.height and img.mode in ("RGBA", "P")
```

- [ ] **Step 2: Run tests, verify they fail**
- [ ] **Step 3: Implement fetching and slicing**
- [ ] **Step 4: Build icons; visually review a contact sheet**

Run: `.venv/bin/python -m scripts.fetch_icons`
Open a generated contact sheet (`docs/review/icons-contact-sheet.png`) and check 20 random crops plus the 4 quality markers against the names/colors. Fix any mismatched sprite index.

- [ ] **Step 5: Commit**

```bash
git add scripts/fetch_icons.py tests/test_icons.py data/processed/icons.json dashboard/assets/icons docs/review/icons-contact-sheet.png
git commit -m "feat: fetch vanilla and SVE crop icons"
```

---

### Task 8: Dashboard

**Files:**
- Create: `scripts/export_dashboard.py`, `tests/test_dashboard_data.py`, `tests/test_dashboard_math.mjs`, `scripts/check_contrast.py`
- Create: `dashboard/index.html`, `dashboard/app.js`, `dashboard/styles.css`, `dashboard/data.js`, `dashboard/vendor/echarts.min.js`
- Output: `data/processed/metrics_sample.json`, `docs/review/dashboard.png` (smoke screenshot)

**Interfaces:**
- `export_dashboard(crops, summary, quality, out_dir) -> None` — writes `dashboard/data.js` and `data/processed/metrics_sample.json`.
- `load_data_js(path="dashboard/data.js") -> dict` — strips the `window.CROP_DATA = ` prefix and parses JSON (used by tests and the parity script).

**Data pack (`window.CROP_DATA`):**
```js
{
  meta: { gameVersion, sveVersion, generatedAt, echartsSha256, sources: [...],
          validation: { checked, failed },
          gaps: { outOfWindow: [...], zeroYield: [...], missingSeedPrice: [...], missingIcon: [...] } },
  seasons: ["spring", "summer", "fall"],
  crops: [{ id, name, mod, icon, seasons, growthDays, regrowDays, seedPrice, availability,
            sellPrice, baseUnits, extraUnits, notes }],
  quality: { "<none|quality|deluxe>": { normal, silver, gold, iridium, ev } },
  prices: { "<cropId>|<fertilizer>|<tiller>|<processing>|<artisan>": {
              unitPrice, stackBonus, product, machineDays } },
  sims: { "<cropId>|<startSeason>|<growthVariant>": {
            windowDays, feasible,
            seedCosts: [{ day, amount }],
            harvests: [{ day, units }] } },
  artisan: [{ cropId, product, rawValue, processedValue, machineDays, upliftPerDay }]
}
```
`growthVariant ∈ {plain, speed, agri, speed+agri}` for Speed-Gro × Agriculturist; `processing ∈ {raw, keg, keg_aged, jar}`, where `keg_aged` maps to `processing=keg, aging=True`. The exporter precomputes harvest schedules and prices with quality EV, Tiller, Artisan, and aging already applied. Because quality is rolled for only one item per stack, `stackBonus` carries the extra value of that one quality item; revenue per harvest is `units * unitPrice + stackBonus` (zero for processed goods). The dashboard only does that arithmetic and subtracts seed costs — no model rules are reimplemented in JS. Cap `data.js` at 2.0 MB, total `dashboard/` at 4 MB, and write `window.CROP_DATA = <json>;`.

Parity: `export_dashboard.py` also writes `data/processed/metrics_sample.json` with 20 `(crop, season, scenario)` rows computed by `simulate`; `tests/test_dashboard_math.mjs` recomputes them from `data.js` and fails on any mismatch > 0.01. `pytest` invokes that Node test.

**UI blocks** (exact order): KPI row; ranking bar; cumulative profit timeline; quality EV stacked bars; artisan ROI scatter/bar; planting-window heatmap; drilldown card. Filters: season (spring/summer/fall/year-round), mod, fertilizer, Speed-Gro, profession (none/Tiller/Agriculturist/both), processing (raw/keg/keg_aged/jar), metric (net/gross). Year-round crops (all four seasons: Tea Leaves, Fiber, Cactus Fruit) are simulated from spring with a 112-day window and grouped under the `year-round` season so they never dominate the seasonal default view. Primary number on every card is `netPerDay` at 2 decimals.

**Palette tokens** in `:root` (parchment theme, WCAG-checked):
```css
--bg: #F6EFDF; --surface: #FFF9EC; --ink: #241A10; --muted: #6B5B47;
--grid: #D9CCB4; --accent: #2F6B4F; --gold: #B8791B;
--q-normal: #A9704B; --q-silver: #7E8C93; --q-gold: #A8741A; --q-iridium: #6E5AA8;
--c1: #0072B2; --c2: #D55E00; --c3: #00795A; --c4: #A8577F;
--c5: #8C6D1F; --c6: #1F7FA8; --c7: #7A4E7E; --c8: #3B3B3B;
```
Quality icons and text labels accompany color; no red/green-only encoding; direct value labels on bars. `check_contrast.py` parses the `:root` tokens, requires text tokens (`ink`, `muted`, `accent`, `gold`) ≥ 4.5 on `bg`/`surface` (large KPI numbers may use the ≥ 3.0 large-text threshold, asserted separately) and every `c*`/`q-*` mark ≥ 3.0 on `bg` and `surface`.

- [ ] **Step 1: Write failing data-pack tests**

```python
def test_data_pack_schema():
    data = load_data_js()
    assert set(data) == {"meta", "seasons", "crops", "quality", "prices", "sims", "artisan"}
    for c in data["crops"]:
        assert c["icon"].startswith("assets/icons/")
        assert Path("dashboard", c["icon"]).exists()
    crop_ids = {c["id"] for c in data["crops"]}
    for key in data["sims"]:
        crop_id, season, variant = key.split("|")
        assert crop_id in crop_ids and variant in {"plain", "speed", "agri", "speed+agri"}
    for key in data["prices"]:
        crop_id, fert, tiller, processing, artisan = key.split("|")
        assert crop_id in crop_ids and fert in {"none", "quality", "deluxe"}

def test_parity_with_python_model():
    result = subprocess.run(["node", "tests/test_dashboard_math.mjs"], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr

def test_pack_under_size_cap():
    assert Path("dashboard/data.js").stat().st_size < 2_000_000
    total = sum(p.stat().st_size for p in Path("dashboard").rglob("*") if p.is_file())
    assert total < 4_000_000
```

- [ ] **Step 2: Run tests, verify they fail**
- [ ] **Step 3: Implement the exporter and the page**

Ranking is computed in JS from `sims` × `prices` (units × unit price − seed cost), sorted by `netPerDay`; top-20 by default with a "show all" toggle. Crops with `seedPrice == null` have no net metric: they appear only in gross mode, marked with a `seed cost unknown` chip, and never enter the net ranking. Timeline plots cumulative net by day for up to 5 selected crops. Heatmap: rows = crops, columns = planting days 1–28; window end = end of the last consecutive allowed season from the planting season (so corn planted on summer day 20 still runs to the end of fall). Shift `harvests` by `day−1`, drop events past the window end, clip `seedCosts` by the same rule (a seed paid for a cycle that no longer harvests is removed), and mark `n/a` when no first harvest fits. Drilldown opens on row click with an availability badge (`shop`/`festival`/`rare`/`special`), price math, and provenance.

- [ ] **Step 4: Vendor ECharts and run static checks**

```bash
mkdir -p dashboard/vendor
curl -sL https://cdn.jsdelivr.net/npm/echarts@5.5.1/dist/echarts.min.js -o dashboard/vendor/echarts.min.js
sha256sum dashboard/vendor/echarts.min.js   # record in meta.echartsSha256
node --check dashboard/app.js
.venv/bin/python scripts/check_contrast.py
.venv/bin/pytest tests/test_dashboard_data.py -q
```
Expected: JS syntax OK; the recorded sha256 is in the data pack; contrast script prints every pair and exits 0 (text ≥ 4.5, marks ≥ 3.0); parity and size tests pass.

- [ ] **Step 5: Browser smoke test with `agent-browser`**

Load `file:///home/dimass/opencode/45/dashboard/index.html`; assert: 0 console errors, 6 chart sections + KPI row visible, switching season changes the top bar's crop name, opening a drilldown shows a price breakdown. Save a full-page screenshot to `docs/review/dashboard.png`.

- [ ] **Step 6: Commit**

```bash
git add scripts/export_dashboard.py scripts/check_contrast.py tests/test_dashboard_data.py dashboard docs/review/dashboard.png
git commit -m "feat: build offline crop profitability dashboard"
```

---

### Task 9: Static charts, README, and final acceptance

**Files:**
- Create: `scripts/export_charts.py`, `README.md`, `AGENTS.md`
- Output: `analysis/01-ranking.png`, `analysis/02-timeline.png`, `analysis/03-quality.png`, `analysis/04-artisan.png`

**Interfaces:**
- `export_charts(summary, data_pack, out_dir)` — matplotlib, 2× DPI, palette from `styles.css` tokens, no chartjunk, direct labels.
- README sections: what this answers, top-5 per season (raw) and top-5 processed, methodology in five bullets, assumptions, data sources and versions, validation result, SVE coverage (12 crops: 5 net-ranked, 7 gross-only, 1 winter), how to reproduce (`venv`, `python -m scripts.fetch`, build, validate, export, open dashboard), out of scope, icon provenance.
- `AGENTS.md`: durable rules — every number traceable; SVE wiki blocked, use the repo; primary metric definition; tests offline; dashboard offline; palette tokens; commit format.

- [ ] **Step 1: Write a failing test for chart output**

```python
def test_all_charts_exist_and_are_nonempty(tmp_path):
    export_charts(load_summary(), load_data_js(), tmp_path)
    for name in ("01-ranking", "02-timeline", "03-quality", "04-artisan"):
        p = tmp_path / f"{name}.png"
        assert p.exists() and p.stat().st_size > 20_000
```

- [ ] **Step 2: Implement `export_charts`, generate and visually review**

Run: `.venv/bin/python -m scripts.export_charts`
Open all four PNGs; check labels are legible at 100%, colors match the dashboard, no overlapping text.

- [ ] **Step 3: Write README and `AGENTS.md` from the actual outputs**

Top-5 lists come from `summary.csv`, not from memory. State the exact SVE version/commit, wiki revision ids, validation pass count, and the open risks from `IMPROVEMENTS.md`.

- [ ] **Step 4: Final acceptance run**

```bash
.venv/bin/pytest -q
.venv/bin/python -m scripts.build_dataset
.venv/bin/python -m scripts.validate
.venv/bin/python -m scripts.export_dashboard
node --check dashboard/app.js
.venv/bin/python scripts/check_contrast.py
```
Expected: all tests pass, validation exits 0 with zero `FAIL`, data pack under the cap, contrast checks pass. Re-run the browser smoke test and confirm the screenshot matches the current build.

- [ ] **Step 5: Update the ledger**

Move resolved risks (R3/R5 formula uncertainty) to "resolved" with the source; add any leftover gaps (missing icons, unresolved seed prices, SVE single-source rows) with counts.

- [ ] **Step 6: Commit**

```bash
git add analysis README.md AGENTS.md IMPROVEMENTS.md
git commit -m "docs: add static charts, README, and final acceptance results"
```

---

## Self-Review Notes

- **Spec coverage:** universe (T1–T4), prices and validation (T2, T3, T6), model incl. quality/Speed-Gro/extra harvest/processing (T5), six dashboard blocks plus drilldown (T8), icons (T7), static charts and docs (T9). Every spec section maps to a task.
- **Data dependency order:** T1 → (T2 ∥ T3) → T4 → T5 → T6 → T7 → T8 → T9. T6 depends on T5 because validation reuses the simulator; T8 depends on T5/T7.
- **No silent zeros:** seed price and produce price resolution raise or flag; tests pin it.
- **No double-counting:** processing rows bypass quality EV; aging multiplies processed value only.
- **Numbers in tests:** EV-free cycle pins (parsnip 15/4 = 3.75, potato 30/6 and 50/6) validate against the wiki; production pins include quality EV at Farming 10 and one quality item per stack (parsnip 4.6239/day, potato 9.2909, blueberry 20.0597, corn 8.9888, ancient fruit 8 harvests gross-only). Starfruit processing pins 2250/3150/1550.
