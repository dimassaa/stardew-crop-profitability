"""Generate the four static analysis charts from the validated tables.

The dashboard is the interactive view; these PNGs are the fixed report
figures. Both read the same processed artifacts so a chart cannot diverge from
the page: raw rankings come from ``summary.csv`` (deluxe fertilizer, Farming
10), while harvest schedules, prices, quality distributions, and artisan rows
come from ``window.CROP_DATA``.

``--tables`` prints the README ranking tables from the same loaders. The
README numbers are pasted from that output, never typed by hand, so a data
refresh regenerates the documentation with one command.

The palette is parsed from ``dashboard/styles.css`` rather than duplicated
here; a palette edit therefore changes the charts on the next run. Chart text
is always ``--ink``/``--muted`` on ``--surface`` (WCAG >= 4.5:1); the
categorical colors are marks only and meet the 3:1 mark threshold.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter

from scripts.export_dashboard import load_data_js
from scripts.validate import load_summary

ROOT = Path(__file__).resolve().parent.parent
ANALYSIS = ROOT / "analysis"
STYLES = ROOT / "dashboard" / "styles.css"
DATA_JS = ROOT / "dashboard" / "data.js"
SUMMARY = ROOT / "data" / "processed" / "summary.csv"

# 2x the screen resolution so the PNGs stay sharp when scaled in a report.
DPI = 200
SEASONS = ("spring", "summer", "fall")
TIERS = (
    ("normal", "Normal", "×1.00", "q-normal"),
    ("silver", "Silver", "×1.25", "q-silver"),
    ("gold", "Gold", "×1.50", "q-gold"),
    ("iridium", "Iridium", "×2.00", "q-iridium"),
)
FOOTNOTE = (
    "Sources: stardewvalleywiki.com Crops revid:193979 · Fertilizer revid:194274 · "
    "SVE 1.15.11 @ 7481ed5 · Farming 10 · deluxe fertilizer"
)


# --------------------------------------------------------------------------
# Palette and shared styling
# --------------------------------------------------------------------------


def load_palette(path: Path = STYLES) -> dict[str, str]:
    """Parse the ``:root`` color tokens from the dashboard stylesheet."""
    text = path.read_text(encoding="utf-8")
    root = re.search(r":root\s*\{(?P<body>.*?)\}", text, re.DOTALL)
    if root is None:
        raise SystemExit(f"{path}: no :root block")
    tokens = {
        name: value.lower()
        for name, value in re.findall(
            r"--([a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{6})\s*;", root.group("body")
        )
    }
    required = ("bg", "surface", "ink", "muted", "grid", "accent", "c1", "c2", "c3")
    missing = [token for token in required if token not in tokens]
    if missing:
        raise SystemExit(f"{path}: missing tokens {', '.join(missing)}")
    return tokens


def _apply_style(palette: dict[str, str]) -> None:
    plt.rcParams.update(
        {
            "figure.facecolor": palette["bg"],
            "savefig.facecolor": palette["bg"],
            "axes.facecolor": palette["surface"],
            "axes.edgecolor": palette["grid"],
            "axes.labelcolor": palette["muted"],
            "axes.titlecolor": palette["ink"],
            "text.color": palette["ink"],
            "xtick.color": palette["muted"],
            "ytick.color": palette["muted"],
            "grid.color": palette["grid"],
            "grid.linewidth": 0.8,
            "font.family": "DejaVu Sans",
            "font.size": 10,
        }
    )


def _clean_axes(ax, palette: dict[str, str], grid_axis: str = "x") -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(palette["grid"])
    ax.tick_params(length=0)
    ax.grid(axis=grid_axis, color=palette["grid"], linewidth=0.8, alpha=0.8)
    ax.set_axisbelow(True)


def _titles(ax, title: str, subtitle: str, palette: dict[str, str]) -> None:
    ax.set_title(title, loc="left", fontsize=15, fontweight="bold", pad=30)
    ax.text(
        0.0,
        1.015,
        subtitle,
        transform=ax.transAxes,
        ha="left",
        va="bottom",
        fontsize=9.5,
        color=palette["muted"],
    )


def _save(
    fig, path: Path, palette: dict[str, str], footnote_y: float = 0.005
) -> None:
    fig.text(0.01, footnote_y, FOOTNOTE, fontsize=7.5, color=palette["muted"])
    fig.savefig(path, dpi=DPI, bbox_inches="tight", pad_inches=0.22)
    plt.close(fig)


def _money(value: float) -> str:
    return f"{value:,.2f}"


def _thousands(value: float, _position=None) -> str:
    return f"{value:,.0f}"


def _item_gold(value: float) -> str:
    """Item values are exact to the cent; drop trailing zeros for readability."""
    return f"{value:,.2f}".rstrip("0").rstrip(".")


# --------------------------------------------------------------------------
# Rankings (shared by the charts and the README tables)
# --------------------------------------------------------------------------


def raw_ranking(summary: list[dict], season: str) -> list[dict]:
    """Net-ranked raw crops for one season, best first.

    ``summary.csv`` is the deluxe-fertilizer, Farming-10, raw scenario. Rows
    with ``seed_unknown`` are gross figures with a zero placeholder seed cost,
    so they are not net results and never enter this ranking. Year-round crops
    have their own 112-day group and are excluded from seasonal tables.
    """
    rows = [
        row
        for row in summary
        if row["season"] == season
        and not row["year_round"]
        and row["feasible"]
        and "seed_unknown" not in row["flags"]
    ]
    rows.sort(key=lambda row: row["net_per_day"], reverse=True)
    return rows


def _price_key(
    crop_id: str, fertilizer: str, tiller: bool, processing: str, artisan: bool
) -> str:
    return f"{crop_id}|{fertilizer}|{str(tiller).lower()}|{processing}|{str(artisan).lower()}"


def evaluate(
    data_pack: dict, crop: dict, season: str, processing: str = "raw"
) -> dict | None:
    """One crop under the dashboard's default filters, or None.

    Mirrors ``dashboard/app.js`` ``evaluate`` exactly: revenue is
    ``units * unitPrice + stackBonus`` per harvest, seed costs are summed, and
    net mode excludes crops whose seed has no gold price. Processed rows carry
    the Artisan profession because that is the dashboard's processed default.
    """
    sim = data_pack["sims"].get(f"{crop['id']}|{season}|plain")
    if not sim or not sim["feasible"]:
        return None
    artisan = processing != "raw"
    price = data_pack["prices"].get(
        _price_key(crop["id"], "deluxe", False, processing, artisan)
    )
    if price is None:
        return None
    if crop["seedPrice"] is None:
        return None
    revenue = sum(
        harvest["units"] * price["unitPrice"] + price["stackBonus"]
        for harvest in sim["harvests"]
    )
    seed = sum(cost["amount"] for cost in sim["seedCosts"])
    return {
        "crop": crop,
        "sim": sim,
        "revenue": revenue,
        "seed": seed,
        "net": revenue - seed,
        "net_per_day": (revenue - seed) / sim["windowDays"],
    }


def processed_ranking(data_pack: dict, season: str) -> list[dict]:
    """Keg ranking for one season, best net/day first, Artisan applied."""
    rows = [
        evaluate(data_pack, crop, season, processing="keg")
        for crop in data_pack["crops"]
    ]
    ranked = [row for row in rows if row is not None]
    ranked.sort(key=lambda row: row["net_per_day"], reverse=True)
    return ranked


def _window(summary_row: dict, data_pack: dict) -> int:
    sim = data_pack["sims"].get(
        f"{summary_row['crop_id']}|{summary_row['season']}|plain"
    )
    return sim["windowDays"] if sim else 28


# --------------------------------------------------------------------------
# 01 — spring raw ranking
# --------------------------------------------------------------------------


def chart_ranking(
    summary: list[dict], data_pack: dict, palette: dict[str, str], out: Path
) -> Path:
    rows = raw_ranking(summary, "spring")[:15]
    ordered = rows[::-1]
    values = [row["net_per_day"] for row in ordered]
    labels = []
    for row in ordered:
        window = _window(row, data_pack)
        labels.append(row["name"] + (f" · {window}d" if window > 28 else ""))

    fig, ax = plt.subplots(figsize=(10, 6.8))
    positions = list(range(len(ordered)))
    colors = [
        palette["c2"] if value < 0 else palette["accent"] for value in values
    ]
    ax.barh(positions, values, height=0.62, color=colors, zorder=3)
    ax.set_yticks(positions, labels, fontsize=10)
    ax.set_xlim(
        min(0, min(values)) - (max(values) - min(values)) * 0.18,
        max(values) + (max(values) - min(values)) * 0.16,
    )
    span = max(values) - min(values)
    for position, value in zip(positions, values):
        offset = span * 0.012
        if value >= 0:
            ax.text(
                value + offset,
                position,
                _money(value),
                va="center",
                ha="left",
                fontsize=9.5,
                fontweight="bold",
            )
        else:
            ax.text(
                value - offset,
                position,
                _money(value),
                va="center",
                ha="right",
                fontsize=9.5,
                fontweight="bold",
            )
    ax.axvline(0, color=palette["muted"], linewidth=0.9, zorder=4)
    ax.xaxis.set_major_formatter(FuncFormatter(_thousands))
    ax.set_xlabel("net gold per day per tile")
    _clean_axes(ax, palette)
    _titles(
        ax,
        "Spring raw ranking",
        "All 15 net-ranked spring crops · deluxe fertilizer · raw produce · "
        "window in label when longer than 28 days",
        palette,
    )
    _save(fig, out, palette)
    return out


# --------------------------------------------------------------------------
# 02 — cumulative net timeline
# --------------------------------------------------------------------------


def chart_timeline(
    summary: list[dict], data_pack: dict, palette: dict[str, str], out: Path
) -> Path:
    rows = raw_ranking(summary, "spring")[:3]
    colors = (palette["c1"], palette["c2"], palette["c3"])
    by_id = {crop["id"]: crop for crop in data_pack["crops"]}

    fig, ax = plt.subplots(figsize=(10, 5.8))
    max_day = 28
    longest = max(
        data_pack["sims"][f"{row['crop_id']}|spring|plain"]["windowDays"]
        for row in rows
    )
    for row, color in zip(rows, colors):
        crop = by_id[row["crop_id"]]
        sim = data_pack["sims"][f"{crop['id']}|spring|plain"]
        price = data_pack["prices"][
            _price_key(crop["id"], "deluxe", False, "raw", False)
        ]
        events: dict[int, float] = {}
        for cost in sim["seedCosts"]:
            events[cost["day"]] = events.get(cost["day"], 0.0) - cost["amount"]
        for harvest in sim["harvests"]:
            events[harvest["day"]] = events.get(harvest["day"], 0.0) + (
                harvest["units"] * price["unitPrice"] + price["stackBonus"]
            )
        days = list(range(1, sim["windowDays"] + 1))
        cumulative = 0.0
        values = []
        for day in days:
            cumulative += events.get(day, 0.0)
            values.append(cumulative)
        ax.step(days, values, where="post", color=color, linewidth=2.4, label=crop["name"])
        label = f"{crop['name']} · {cumulative:,.0f} g"
        if sim["windowDays"] < longest:
            # A shorter line ends among the longer lines; move its label below
            # the endpoint and keep a thin leader so the association stays clear.
            ax.annotate(
                label,
                xy=(sim["windowDays"], cumulative),
                xytext=(-10, 26),
                textcoords="offset points",
                va="bottom",
                ha="right",
                fontsize=9.5,
                color=palette["ink"],
                fontweight="bold",
                arrowprops=dict(
                    arrowstyle="-",
                    color=color,
                    linewidth=0.8,
                    shrinkA=0,
                    shrinkB=2,
                ),
            )
        else:
            ax.annotate(
                label,
                xy=(sim["windowDays"], cumulative),
                xytext=(8, 0),
                textcoords="offset points",
                va="center",
                fontsize=9.5,
                color=palette["ink"],
                fontweight="bold",
            )
        max_day = max(max_day, sim["windowDays"])

    ax.axhline(0, color=palette["muted"], linewidth=0.9)
    ax.set_xlim(0, max_day + 24)
    ax.set_xlabel("day in window")
    ax.set_ylabel("cumulative net gold per tile")
    ax.yaxis.set_major_formatter(FuncFormatter(_thousands))
    ax.legend(loc="upper left", frameon=False, fontsize=10)
    _clean_axes(ax, palette)
    _titles(
        ax,
        "Cumulative net by day",
        "Top 3 net-ranked spring crops · deluxe raw · seed cost paid on planting "
        "and replant days",
        palette,
    )
    _save(fig, out, palette)
    return out


# --------------------------------------------------------------------------
# 03 — quality distribution
# --------------------------------------------------------------------------


def chart_quality(
    data_pack: dict, palette: dict[str, str], out: Path
) -> Path:
    fertilizers = (("none", "None"), ("quality", "Quality"), ("deluxe", "Deluxe"))
    positions = [2, 1, 0]

    fig, ax = plt.subplots(figsize=(9.5, 4.4))
    for (fertilizer, label), position in zip(fertilizers, positions):
        quality = data_pack["quality"][fertilizer]
        left = 0.0
        for tier, _name, _mult, token in TIERS:
            share = quality[tier] * 100.0
            if share <= 0:
                continue
            ax.barh(
                position,
                share,
                left=left,
                height=0.5,
                color=palette[token],
                edgecolor=palette["surface"],
                linewidth=1.6,
                zorder=3,
            )
            # Labels sit above the stack on the surface, never on a mid-tone
            # segment where white or ink would miss the 4.5:1 text threshold.
            center = left + share / 2.0
            ax.plot(
                [center, center],
                [position + 0.26, position + 0.37],
                color=palette["grid"],
                linewidth=0.8,
                zorder=2,
            )
            ax.text(
                center,
                position + 0.40,
                f"{share:.1f}%",
                ha="center",
                va="bottom",
                fontsize=9,
                color=palette["ink"],
            )
            left += share
        ax.text(
            102,
            position,
            f"EV ×{quality['ev']:.2f}",
            va="center",
            ha="left",
            fontsize=10.5,
            fontweight="bold",
            color=palette["ink"],
        )
    ax.set_yticks(positions, [label for _key, label in fertilizers], fontsize=11)
    ax.set_xlim(0, 116)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _pos: f"{value:.0f}%"))
    ax.set_ylim(-0.65, 2.75)
    _clean_axes(ax, palette)
    ax.grid(axis="x", visible=False)
    handles = [
        Patch(facecolor=palette[token], label=f"{name} {mult}")
        for _tier, name, mult, token in TIERS
    ]
    ax.legend(
        handles=handles,
        loc="upper center",
        bbox_to_anchor=(0.5, -0.12),
        ncol=4,
        frameon=False,
        fontsize=9.5,
        handlelength=1.1,
        columnspacing=1.4,
    )
    _titles(
        ax,
        "Quality distribution at Farming 10",
        "Share of harvested items per quality tier and the expected-value "
        "multiplier; deluxe rolls iridium first",
        palette,
    )
    _save(fig, out, palette, footnote_y=-0.06)
    return out


# --------------------------------------------------------------------------
# 04 — artisan uplift
# --------------------------------------------------------------------------


def chart_artisan(data_pack: dict, palette: dict[str, str], out: Path) -> Path:
    rows = sorted(
        (row for row in data_pack["artisan"] if row["processing"] == "keg"),
        key=lambda row: row["upliftPerDay"],
        reverse=True,
    )[:10][::-1]

    fig, ax = plt.subplots(figsize=(10, 6.2))
    positions = list(range(len(rows)))
    raw = [row["rawValue"] for row in rows]
    processed = [row["processedValue"] for row in rows]
    ax.barh(
        [position - 0.19 for position in positions],
        raw,
        height=0.34,
        color=palette["c1"],
        label="Raw value",
        zorder=3,
    )
    ax.barh(
        [position + 0.19 for position in positions],
        processed,
        height=0.34,
        color=palette["c3"],
        label="Keg value",
        zorder=3,
    )
    for position, raw_value, keg_value in zip(positions, raw, processed):
        ax.text(
            raw_value + max(processed) * 0.012,
            position - 0.19,
            _item_gold(raw_value),
            va="center",
            ha="left",
            fontsize=8.5,
            color=palette["muted"],
        )
        ax.text(
            keg_value + max(processed) * 0.012,
            position + 0.19,
            _item_gold(keg_value),
            va="center",
            ha="left",
            fontsize=8.5,
            fontweight="bold",
            color=palette["ink"],
        )
    ax.set_yticks(
        positions,
        [
            f"{row['name']} · +{row['upliftPerDay']:,.0f} g/d"
            for row in rows
        ],
        fontsize=9.5,
    )
    ax.set_xlim(0, max(processed) * 1.16)
    ax.xaxis.set_major_formatter(FuncFormatter(_thousands))
    ax.set_xlabel("gold per item")
    ax.legend(loc="lower right", frameon=False, fontsize=9.5)
    _clean_axes(ax, palette)
    _titles(
        ax,
        "Top 10 keg uplifts per machine-day",
        "Raw produce vs keg product, base sell prices, no profession bonus · "
        "7 machine days per item",
        palette,
    )
    _save(fig, out, palette)
    return out


# --------------------------------------------------------------------------
# README tables
# --------------------------------------------------------------------------


def _raw_flags(row: dict) -> str:
    names = {"sve_single_source": "SVE single-source", "year_round": "year-round"}
    flags = [names[flag] for flag in row["flags"] if flag in names]
    return ", ".join(flags) or "—"


def _processed_flags(row: dict) -> str:
    return "SVE single-source" if row["crop"]["mod"] == "sve" else "—"


def _harvest_count(count: int) -> str:
    return f"{count} harvest" if count == 1 else f"{count} harvests"


def render_tables(summary: list[dict], data_pack: dict) -> str:
    """Markdown tables and headline lines for the README."""
    all_raw = sorted(
        (
            row
            for row in summary
            if not row["year_round"]
            and row["feasible"]
            and "seed_unknown" not in row["flags"]
        ),
        key=lambda row: row["net_per_day"],
        reverse=True,
    )
    best = all_raw[0]
    best_spring = raw_ranking(summary, "spring")[0]
    best_keg = max(
        (
            (season, processed_ranking(data_pack, season)[0])
            for season in SEASONS
        ),
        key=lambda pair: pair[1]["net_per_day"],
    )
    spring_gross = max(
        (
            row
            for row in summary
            if row["season"] == "spring" and not row["year_round"] and row["feasible"]
        ),
        key=lambda row: row["gross_per_day"],
    )

    lines = [
        "### Headline (generated)",
        "",
        f"- Best seasonal raw net/day with a known seed: **{best['name']}** — "
        f"{_money(best['net_per_day'])} g/day/tile, {best['season']}, "
        f"{_window(best, data_pack)}-day window, "
        f"{_harvest_count(best['harvests'])}.",
        f"- Best spring raw net: **{best_spring['name']}** — "
        f"{_money(best_spring['net_per_day'])} g/day/tile over an "
        f"{_window(best_spring, data_pack)}-day spring-to-fall window "
        f"({_harvest_count(best_spring['harvests'])}). It is not a 28-day crop, "
        "so it carries three seasons of seed cost and time in the denominator.",
        f"- Best keg net: **{best_keg[1]['crop']['name']}** — "
        f"{_money(best_keg[1]['net_per_day'])} g/day/tile, {best_keg[0]}, "
        f"{best_keg[1]['sim']['windowDays']}-day window (keg + Artisan).",
        f"- Highest spring gross/day is **{spring_gross['name']}** — "
        f"{_money(spring_gross['gross_per_day'])} gross/day/tile over "
        f"{_window(spring_gross, data_pack)} days; its seed has no gold price, "
        "so it is gross-only and cannot enter a net ranking.",
        "",
    ]

    lines += [
        "Net-ranked crops only: a seed with no gold price cannot produce a net "
        "result and is reported as gross-only under Limitations. Year-round crops "
        "are a separate group below.",
        "",
    ]
    for season in SEASONS:
        lines += [
            f"#### {season.capitalize()} — raw, deluxe fertilizer, net/day",
            "",
            "| # | Crop | Net/day | Net/planting | Window | Harvests | Flags |",
            "| --- | --- | ---: | ---: | ---: | ---: | --- |",
        ]
        for index, row in enumerate(raw_ranking(summary, season)[:5], start=1):
            lines.append(
                f"| {index} | {row['name']} | {_money(row['net_per_day'])} | "
                f"{row['net']:,.0f} | {_window(row, data_pack)} d | "
                f"{row['harvests']} | {_raw_flags(row)} |"
            )
        lines.append("")

    lines += [
        "Keg + Artisan (×1.40) with unlimited machine throughput: fertilizer "
        "and input quality do not affect processed goods.",
        "",
    ]
    for season in SEASONS:
        lines += [
            f"#### {season.capitalize()} — keg, Artisan, net/day",
            "",
            "| # | Crop | Net/day | Net/planting | Window | Harvests | Flags |",
            "| --- | --- | ---: | ---: | ---: | ---: | --- |",
        ]
        for index, row in enumerate(processed_ranking(data_pack, season)[:5], start=1):
            lines.append(
                f"| {index} | {row['crop']['name']} | "
                f"{_money(row['net_per_day'])} | {row['net']:,.0f} | "
                f"{row['sim']['windowDays']} d | {len(row['sim']['harvests'])} | "
                f"{_processed_flags(row)} |"
            )
        lines.append("")

    year_round = sorted(
        (
            row
            for row in summary
            if row["season"] == "year_round" and row["year_round"] and row["feasible"]
        ),
        key=lambda row: row["gross_per_day"],
        reverse=True,
    )
    net_year = [row for row in year_round if "seed_unknown" not in row["flags"]]
    gross_year = [row for row in year_round if "seed_unknown" in row["flags"]]
    lines += [
        "#### Year-round group (separate 112-day window)",
        "",
        (
            "Net-ranked: "
            + ", ".join(
                f"{row['name']} {_money(row['net_per_day'])} net/day"
                for row in net_year
            )
            + ". Gross-only: "
            + ", ".join(
                f"{row['name']} {_money(row['gross_per_day'])} gross/day"
                for row in gross_year
            )
            + " (no gold seed price). These are excluded from the seasonal "
            "tables so a tea bush does not pose as a spring crop."
        ),
    ]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Entry points
# --------------------------------------------------------------------------


def export_charts(
    summary: list[dict], data_pack: dict, out_dir: Path = ANALYSIS
) -> list[Path]:
    """Write the four PNGs and return their paths in report order."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    palette = load_palette()
    _apply_style(palette)
    paths = [
        chart_ranking(summary, data_pack, palette, out_dir / "01-ranking.png"),
        chart_timeline(summary, data_pack, palette, out_dir / "02-timeline.png"),
        chart_quality(data_pack, palette, out_dir / "03-quality.png"),
        chart_artisan(data_pack, palette, out_dir / "04-artisan.png"),
    ]
    return paths


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--tables",
        action="store_true",
        help="print the README ranking tables from the same data and exit",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=ANALYSIS,
        help="chart output directory (default: analysis)",
    )
    args = parser.parse_args(argv)

    summary = load_summary(SUMMARY)
    data_pack = load_data_js(DATA_JS)
    if args.tables:
        print(render_tables(summary, data_pack), end="")
        return
    for path in export_charts(summary, data_pack, args.out_dir):
        print(
            f"wrote {path.relative_to(ROOT)} "
            f"({path.stat().st_size / 1024:.0f} KiB)"
        )


if __name__ == "__main__":
    main()
