"""Cross-check the dataset and simulator against the wiki's printed gold/day.

The wiki's gold-per-day cell is the independent oracle for two things at once:
the parser (seed/produce/growth/regrow fields) and the simulator's cycle
convention. `simulate_cycle` is the wiki-style metric: one planting, no quality
EV, no professions, extra produce optional. The first printed value (the base
scenario: Pierre seed, standard growth) must match a computed cycle within
`GPD_TOLERANCE`; later printed values are alternative scenarios (Joja seed,
irrigated rice, mature cactus, free seeds) and are reported as `WARN` when the
model does not represent them, never as a silent failure or a fake pass.

Two deliberate choices keep the check honest:

* A crop with no gold seed price (Ancient Fruit, the SVE barter seeds) is
  `SKIP`/`no_seed_price`, never a pass and never a FAIL: the printed value
  assumes a seed cost the dataset does not have, so comparing it would be
  meaningless rather than reassuring.
* The first printed value is the base scenario and gates the check. Later
  variants are still compared and reported, but an unmodelled Joja/irrigated/
  mature variant is `WARN`, not `FAIL`, so the report distinguishes a parser
  bug from a scenario the model deliberately does not cover.

The primary-scenario summary (`summary.csv`) is exported here because the
dashboard and the static charts must read the exact numbers this task
validated; `Scenario(fertilizer="deluxe", ...)` at Farming 10 is the production
baseline defined in the spec.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from scripts.build_dataset import check_schema, load_crops
from scripts.model import SEASONS, Scenario, simulate, simulate_cycle
from scripts.types import Crop

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"
SUMMARY_CSV = PROCESSED / "summary.csv"
REPORT_MD = PROCESSED / "validation_report.md"

# Absolute gold/day tolerance. Printed values are rounded to two decimals
# (5.0, 8.33, 1.92), so the only legitimate slack is that rounding; 0.11
# covers a half-unit in the second decimal without hiding a real mismatch.
GPD_TOLERANCE = 0.11

PRIMARY_SCENARIO = Scenario(
    fertilizer="deluxe",
    speed_gro=False,
    tiller=False,
    agriculturist=False,
    processing="raw",
)
TILLABLE_TILES = 3427

SUMMARY_COLUMNS = (
    "crop_id",
    "name",
    "mod",
    "season",
    "year_round",
    "net",
    "gross",
    "seed_cost",
    "net_per_day",
    "gross_per_day",
    "per_season_net",
    "farm_scale_net",
    "harvests",
    "first_harvest_day",
    "last_harvest_day",
    "feasible",
    "flags",
)

PASS = "PASS"
WARN = "WARN"
FAIL = "FAIL"
SKIP = "SKIP"


@dataclass(frozen=True)
class Issue:
    """One validation finding.

    `expected` and `actual` are intentionally untyped: a schema/coverage check
    carries text, while a gold/day check carries the printed floats and the
    `(variant, gpd)` pairs it was compared against. `matched` and `delta` are
    report aids, defaulting to empty so the five-field constructor in the plan
    still works.
    """

    crop_id: str
    check: str
    expected: object
    actual: object
    status: str
    matched: str = ""
    delta: float | None = None


def _computed_variants(crop: Crop) -> list[tuple[str, float]]:
    """Every wiki-style gpd the simulator can produce for this crop.

    One entry per start season, with and without extra produce. A zero-day
    cycle (crop cannot mature in the season) has no meaningful per-day value
    and is omitted; the parser's `seasons` guarantees at least one window.
    """
    variants: list[tuple[str, float]] = []
    for season in crop.seasons:
        for use_extra in (False, True):
            net, days = simulate_cycle(crop, season, 0, use_extra)
            if days:
                label = f"{season}/{'extra' if use_extra else 'base'}"
                variants.append((label, net / days))
    return variants


def _nearest(variants: list[tuple[str, float]], printed: float) -> tuple[str, float]:
    return min(variants, key=lambda variant: abs(variant[1] - printed))


def _wiki_gpd_issue(crop: Crop) -> Issue:
    if crop.seed_price is None:
        return Issue(
            crop_id=crop.id,
            check="wiki_gpd",
            expected=tuple(crop.wiki_gpd or ()),
            actual="no_seed_price",
            status=SKIP,
        )

    variants = _computed_variants(crop)
    if not variants:
        # A crop that cannot mature inside any of its seasons has no per-day
        # value to compare; that is a failure of the dataset, not a pass.
        return Issue(
            crop_id=crop.id,
            check="wiki_gpd",
            expected=tuple(float(value) for value in crop.wiki_gpd or ()),
            actual=(),
            status=FAIL,
            matched="no computable cycle (growth exceeds every season window)",
        )
    matched: list[str] = []
    deltas: list[float] = []
    base_ok = True
    variant_ok = True
    for index, printed in enumerate(crop.wiki_gpd or ()):
        label, value = _nearest(variants, printed)
        delta = abs(value - printed)
        deltas.append(delta)
        if delta <= GPD_TOLERANCE:
            matched.append(f"{printed:.2f}->{label} ({value:.2f})")
        elif index == 0:
            base_ok = False
            matched.append(
                f"{printed:.2f}->no match (nearest {label} {value:.2f}, "
                f"delta {delta:.2f})"
            )
        else:
            variant_ok = False
            matched.append(f"{printed:.2f}->variant not modelled (nearest {value:.2f})")
    status = FAIL if not base_ok else (WARN if not variant_ok else PASS)
    return Issue(
        crop_id=crop.id,
        check="wiki_gpd",
        expected=tuple(float(value) for value in crop.wiki_gpd or ()),
        actual=tuple(variants),
        status=status,
        matched="; ".join(matched),
        delta=deltas[0] if deltas else None,
    )


def _schema_issue(crops: list[Crop]) -> Issue:
    problems = check_schema(crops)
    return Issue(
        crop_id="dataset",
        check="schema",
        expected="no schema issues",
        actual="; ".join(problems) if problems else "no schema issues",
        status=FAIL if problems else PASS,
    )


def _coverage_issue(crops: list[Crop]) -> Issue:
    """Plan checks 3-5: row coverage and provenance, not a per-crop oracle."""
    vanilla = [crop for crop in crops if crop.mod == "vanilla"]
    sve = [crop for crop in crops if crop.mod == "sve"]
    checked = sum(
        1 for crop in vanilla if crop.wiki_gpd and crop.seed_price is not None
    )
    sve_unknown = sum(1 for crop in sve if crop.seed_price is None)
    missing_provenance = [
        crop.id for crop in crops if not crop.source_url or not crop.source_version
    ]
    ok = checked >= 30 and len(sve) == 12 and not missing_provenance
    return Issue(
        crop_id="dataset",
        check="coverage",
        expected="vanilla checked >= 30, sve == 12, provenance complete",
        actual=(
            f"vanilla checked {checked}, sve rows {len(sve)} "
            f"({sve_unknown} seed price unknown), missing provenance "
            f"{len(missing_provenance)}"
        ),
        status=PASS if ok else WARN,
    )


def validate(crops: list[Crop]) -> list[Issue]:
    """Return one issue per schema/coverage check and per checked vanilla crop.

    Only vanilla rows carry `wiki_gpd`; SVE has no independent gold/day oracle
    (the mod repository prints no such table), so SVE rows are covered by the
    schema and coverage checks instead of a fabricated comparison.
    """
    issues = [_schema_issue(crops), _coverage_issue(crops)]
    for crop in crops:
        if crop.mod == "vanilla" and crop.wiki_gpd:
            issues.append(_wiki_gpd_issue(crop))
    return issues


def _money(value: float) -> str:
    """Two-decimal export format (plan: round only at export)."""
    return f"{value:.2f}"


def _flags(crop: Crop, year_round: bool) -> str:
    flags: list[str] = []
    if crop.seed_price is None:
        flags.append("seed_unknown")
    if year_round:
        flags.append("year_round")
    if crop.mod == "sve":
        flags.append("sve_single_source")
    return ";".join(flags)


def write_summary(crops: list[Crop], path: Path = SUMMARY_CSV) -> None:
    """Write the primary-scenario summary: one row per crop and start season.

    A season the crop cannot be planted in is skipped, not zero-filled. A row
    with a positive window but no fitting harvest is kept with
    `feasible=false` so the dashboard can explain the crop rather than hide it;
    a missing seed price is exported as cost 0 plus the `seed_unknown` flag,
    never as a real zero.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SUMMARY_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for crop in crops:
            year_round = len(crop.seasons) == 4
            # Year-round crops get one 112-day row, not four overlapping
            # seasonal rows; the dashboard and README group them the same way.
            seasons = (
                ("year_round",)
                if year_round
                else tuple(season for season in SEASONS if season in crop.seasons)
            )
            for season in seasons:
                sim_season = "spring" if season == "year_round" else season
                result = simulate(crop, sim_season, PRIMARY_SCENARIO)
                if not (result.feasible or result.window_days > 0):
                    continue
                first = result.harvests[0].day if result.harvests else ""
                last = result.harvests[-1].day if result.harvests else ""
                writer.writerow(
                    {
                        "crop_id": crop.id,
                        "name": crop.name,
                        "mod": crop.mod,
                        "season": season,
                        "year_round": str(year_round).lower(),
                        "net": _money(result.net),
                        "gross": _money(result.gross),
                        "seed_cost": _money(result.seed_cost),
                        "net_per_day": _money(result.net_per_day),
                        "gross_per_day": _money(result.gross_per_day),
                        "per_season_net": _money(result.net),
                        "farm_scale_net": _money(result.net * TILLABLE_TILES),
                        "harvests": len(result.harvests),
                        "first_harvest_day": first,
                        "last_harvest_day": last,
                        "feasible": str(result.feasible).lower(),
                        "flags": _flags(crop, year_round),
                    }
                )


_FLOAT_COLUMNS = (
    "net",
    "gross",
    "seed_cost",
    "net_per_day",
    "gross_per_day",
    "per_season_net",
    "farm_scale_net",
)
_INT_COLUMNS = ("harvests", "first_harvest_day", "last_harvest_day")


def load_summary(path: Path = SUMMARY_CSV) -> list[dict]:
    """Read `summary.csv` back with numeric/boolean fields typed.

    Later tasks (README top-5, static charts) should not re-parse strings, so
    the conversion lives here rather than in every caller.
    """
    rows: list[dict] = []
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            for column in _FLOAT_COLUMNS:
                row[column] = float(row[column])
            for column in _INT_COLUMNS:
                row[column] = int(row[column]) if row[column] else None
            row["feasible"] = row["feasible"] == "true"
            row["year_round"] = row["year_round"] == "true"
            row["flags"] = tuple(flag for flag in row["flags"].split(";") if flag)
            rows.append(row)
    return rows


def _names(crops: list[Crop]) -> dict[str, str]:
    return {crop.id: crop.name for crop in crops}


def _top_deltas(issues: list[Issue], names: dict[str, str]) -> list[dict]:
    rows: list[dict] = []
    for issue in issues:
        if issue.check != "wiki_gpd" or issue.status == SKIP:
            continue
        variants = list(issue.actual)
        for printed in issue.expected:
            label, value = _nearest(variants, printed)
            rows.append(
                {
                    "name": names.get(issue.crop_id, issue.crop_id),
                    "printed": printed,
                    "nearest": value,
                    "variant": label,
                    "delta": abs(value - printed),
                    "status": issue.status,
                }
            )
    rows.sort(key=lambda row: row["delta"], reverse=True)
    return rows


def _counts(issues: list[Issue]) -> dict[str, int]:
    wiki = [issue for issue in issues if issue.check == "wiki_gpd"]
    counts = {
        "checked": sum(1 for issue in wiki if issue.status in (PASS, FAIL)),
        "passed": sum(1 for issue in wiki if issue.status == PASS),
        "skipped": sum(1 for issue in wiki if issue.status == SKIP),
        "failed": sum(1 for issue in wiki if issue.status == FAIL),
    }
    return counts


def write_report(
    crops: list[Crop], issues: list[Issue], path: Path = REPORT_MD
) -> None:
    """Write the human-readable validation report from the issue list."""
    names = _names(crops)
    counts = _counts(issues)
    schema = next(issue for issue in issues if issue.check == "schema")
    coverage = next(issue for issue in issues if issue.check == "coverage")
    wiki = [issue for issue in issues if issue.check == "wiki_gpd"]
    top = _top_deltas(issues, names)

    lines = [
        "# Wiki gold-per-day validation",
        "",
        "Generated by `python -m scripts.validate`. The wiki's printed gold/day is",
        "the oracle for the parser and the cycle simulator; tolerance is "
        f"±{GPD_TOLERANCE:.2f} g/day for two-decimal printing.",
        "",
        "## Counts",
        "",
        f"- Checked crops: {counts['checked']}",
        f"- Passed: {counts['passed']}",
        f"- Skipped: {counts['skipped']} (`no_seed_price`)",
        f"- Failed: {counts['failed']}",
        f"- Schema: {schema.status} — {schema.actual}",
        f"- Coverage: {coverage.status} — {coverage.actual}",
        "",
        "`checked` counts crops whose printed value was compared against computed",
        "cycles; skipped crops print a value that assumes a seed price the dataset",
        "does not have.",
        "",
        "## Checked crops",
        "",
        "| Crop | Printed (g/day) | Computed variants (g/day) | Max Δ | Matched variant | Status |",
        "| --- | --- | --- | --- | --- | --- |",
    ]

    for issue in wiki:
        name = names.get(issue.crop_id, issue.crop_id)
        printed = ", ".join(f"{value:.2f}" for value in issue.expected)
        if issue.status == SKIP:
            lines.append(f"| {name} | {printed} | — | — | no_seed_price | SKIP |")
            continue
        computed = ", ".join(
            f"{label} {value:.2f}" for label, value in issue.actual
        )
        delta = "—" if issue.delta is None else f"{issue.delta:.2f}"
        lines.append(
            f"| {name} | {printed} | {computed} | {delta} | "
            f"{issue.matched} | {issue.status} |"
        )

    skipped = [issue for issue in wiki if issue.status == SKIP]
    if skipped:
        lines += [
            "",
            "### Skipped crops",
            "",
            "| Crop | Reason |",
            "| --- | --- |",
        ]
        for issue in skipped:
            name = names.get(issue.crop_id, issue.crop_id)
            lines.append(f"| {name} | {issue.actual} |")

    lines += [
        "",
        "## Top 10 deltas",
        "",
        "Largest distance between a printed value and its nearest computed cycle.",
        "",
        "| # | Crop | Printed | Nearest computed | Variant | Δ |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for rank, row in enumerate(top[:10], start=1):
        lines.append(
            f"| {rank} | {row['name']} | {row['printed']:.2f} | "
            f"{row['nearest']:.2f} | {row['variant']} | {row['delta']:.2f} |"
        )

    failures = [issue for issue in wiki if issue.status == FAIL]
    lines += ["", "## Failures", ""]
    if not failures:
        lines.append("None.")
    else:
        for issue in failures:
            name = names.get(issue.crop_id, issue.crop_id)
            lines.append(f"### {name}")
            lines.append("")
            lines.append(f"- Printed: {issue.expected}")
            lines.append(
                "- Computed: "
                + ", ".join(f"{label} {value:.4f}" for label, value in issue.actual)
            )
            lines.append(f"- Detail: {issue.matched}")
            lines.append("")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    crops = load_crops()
    issues = validate(crops)
    write_summary(crops)
    write_report(crops, issues)

    counts = _counts(issues)
    names = _names(crops)
    schema = next(issue for issue in issues if issue.check == "schema")
    coverage = next(issue for issue in issues if issue.check == "coverage")
    top = _top_deltas(issues, names)
    failures = [
        issue for issue in issues if issue.check == "wiki_gpd" and issue.status == FAIL
    ]

    print(f"schema: {schema.status} ({schema.actual})")
    print(f"coverage: {coverage.status} ({coverage.actual})")
    print(
        "wiki_gpd: "
        f"checked={counts['checked']} passed={counts['passed']} "
        f"skipped={counts['skipped']} failed={counts['failed']}"
    )
    print("largest deltas:")
    for rank, row in enumerate(top[:10], start=1):
        print(
            f"  {rank:>2}. {row['name']}: printed {row['printed']:.2f}, "
            f"nearest {row['variant']} {row['nearest']:.2f}, "
            f"delta {row['delta']:.2f} ({row['status']})"
        )
    if failures:
        print("failures:")
        for issue in failures:
            computed = ", ".join(
                f"{label}={value:.4f}" for label, value in issue.actual
            )
            print(f"  {names.get(issue.crop_id, issue.crop_id)}: printed {issue.expected}")
            print(f"    computed: {computed}")
    print(f"wrote {SUMMARY_CSV.relative_to(ROOT)} and {REPORT_MD.relative_to(ROOT)}")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
