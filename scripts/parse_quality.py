"""Extract the wiki `Fertilizer` Crop Quality Ratio tables into a CSV oracle.

The CSV is not the runtime source. `scripts/model.py` derives the quality
distribution from the 1.6 `Crop.harvest` formula, and `tests/test_model.py`
compares the two at every printed Farming level. For the oracle to be worth
anything it must stay independent, so `ev_multiplier` is the *printed* average
price and the quality columns are the *printed* percentages, never our own
computed numbers.

The deluxe table has no regular-quality column because normal-quality crops
cannot be produced with Deluxe Fertilizer; that column is written as 0.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

from scripts.raw import load_raw

ROOT = Path(__file__).resolve().parent.parent
RAW_FERTILIZER = ROOT / "data" / "raw" / "vanilla" / "fertilizer.json"
QUALITY_CSV = ROOT / "data" / "processed" / "quality_ev.csv"

FERTILIZERS = ("none", "basic", "quality", "deluxe")
# Section heading on the Fertilizer page -> fertilizer key used by the model.
SECTIONS = {
    "normal soil": "none",
    "soil with basic fertilizer": "basic",
    "soil with quality fertilizer": "quality",
    "soil with deluxe fertilizer": "deluxe",
}
QUALITY_COLUMNS = ("normal", "silver", "gold", "iridium")
COLUMNS = ("fertilizer", "farming_level", *QUALITY_COLUMNS, "ev_multiplier")
MIN_LEVELS = 11  # the page prints 0..14; fewer means a truncated parse


class ParseError(ValueError):
    """A table row or header did not have the shape the page guarantees."""


def _plain(cell: str) -> str:
    """Strip wiki markup from a table cell and normalise it for matching."""
    text = re.sub(r"\[\[[^]|]*\|([^]]*)\]\]", r"\1", cell)  # [[a|b]] -> b
    text = re.sub(r"\[\[([^]]*)\]\]", r"\1", text)  # [[a]] -> a
    text = re.sub(r"<[^>]+>", "", text)
    return " ".join(text.split()).rstrip(":").lower()


def _header_key(cell: str) -> str:
    """Map a printed column header to a CSV key; raise on anything unknown."""
    plain = _plain(cell)
    if plain.startswith("farming level"):
        return "level"
    match = re.fullmatch(r"%\s*(regular|silver|gold|iridium)\s*quality", plain)
    if match:
        return "normal" if match.group(1) == "regular" else match.group(1)
    if plain.startswith("average price"):
        return "ev"
    raise ParseError(f"unknown quality-table column {cell!r}")


def _split_row(line: str) -> list[str]:
    body = line[1:].strip()  # drop the leading table pipe
    return [cell.strip() for cell in body.split("||")]


def _percent(cell: str) -> float:
    if not cell.endswith("%"):
        raise ParseError(f"expected a percentage, got {cell!r}")
    return float(cell.rstrip("%")) / 100.0


def parse_quality_tables(wikitext: str) -> dict[str, dict[int, dict[str, float]]]:
    """Parse the four Crop Quality Ratio tables into `{fert: {level: {...}}}`.

    Each level entry holds the four quality probabilities, with absent
    qualities set to 0, plus `ev` from the printed "Average price" column.
    Raises `ParseError` on an unknown header, a malformed row, or a table that
    lost rows; a silently shorter table would weaken every quality test.
    """
    tables: dict[str, dict[int, dict[str, float]]] = {}
    section: str | None = None
    in_table = False
    headers: list[str] = []

    for line in wikitext.splitlines():
        stripped = line.strip()
        # Any heading level resets the state: the page has level-2 sections
        # ("==Appearance==") whose tables must not be read as quality tables.
        heading = re.fullmatch(r"=+(.+?)=+", stripped)
        if heading:
            section = SECTIONS.get(_plain(heading.group(1)))
            in_table = False
            headers = []
            continue
        if section is None:
            continue
        if stripped.startswith("{|"):
            in_table = True
            headers = []
            tables[section] = {}
            continue
        if not in_table:
            continue
        if stripped.startswith("|}"):
            in_table = False
            if len(tables[section]) < MIN_LEVELS:
                raise ParseError(
                    f"{section}: parsed {len(tables[section])} levels, "
                    f"expected at least {MIN_LEVELS}"
                )
            continue
        if stripped.startswith("!"):
            headers.extend(_header_key(cell) for cell in _split_row(stripped))
            continue
        if not stripped.startswith("|") or stripped.startswith("|-"):
            continue

        cells = _split_row(stripped)
        if len(cells) != len(headers):
            raise ParseError(f"{section}: row {cells!r} does not match {headers!r}")
        row = dict(zip(headers, cells))
        if "level" not in row or "ev" not in row:
            raise ParseError(f"{section}: row without level or average price: {cells!r}")

        level = int(row["level"])
        entry = {column: 0.0 for column in QUALITY_COLUMNS}
        for column in QUALITY_COLUMNS:
            if column in row:
                entry[column] = _percent(row[column])
        entry["ev"] = float(row["ev"])
        total = sum(entry[column] for column in QUALITY_COLUMNS)
        if abs(total - 1.0) > 0.011:  # percentages are printed rounded
            raise ParseError(f"{section} level {level}: quality shares sum to {total}")
        tables[section][level] = entry

    missing = [name for name in FERTILIZERS if name not in tables]
    if missing:
        raise ParseError(f"missing fertilizer tables: {missing}")
    return tables


def read_quality_csv(path: Path = QUALITY_CSV) -> dict[str, dict[int, dict[str, float]]]:
    """Read the CSV oracle back into `{fert: {level: {...}}}`."""
    tables: dict[str, dict[int, dict[str, float]]] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            fertilizer = row["fertilizer"]
            level = int(row["farming_level"])
            entry = {column: float(row[column]) for column in QUALITY_COLUMNS}
            entry["ev"] = float(row["ev_multiplier"])
            tables.setdefault(fertilizer, {})[level] = entry
    return tables


def write_quality_csv(
    tables: dict[str, dict[int, dict[str, float]]], path: Path = QUALITY_CSV
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(COLUMNS)
        for fertilizer in FERTILIZERS:
            for level in sorted(tables[fertilizer]):
                entry = tables[fertilizer][level]
                writer.writerow(
                    [
                        fertilizer,
                        level,
                        *(f"{entry[column]:.6f}" for column in QUALITY_COLUMNS),
                        f"{entry['ev']:.4f}",
                    ]
                )


def main() -> None:
    document = load_raw(RAW_FERTILIZER)
    tables = parse_quality_tables(document.content)
    write_quality_csv(tables)
    for fertilizer in FERTILIZERS:
        levels = tables[fertilizer]
        print(
            f"{fertilizer:8s} levels {min(levels)}-{max(levels)} "
            f"({len(levels)} rows)  ev(10)={levels[10]['ev']:.2f}"
        )
    print(f"wrote {QUALITY_CSV.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
