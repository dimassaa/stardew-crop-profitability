"""Static chart contract: four readable PNGs generated from processed data."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from scripts.export_charts import export_charts
from scripts.export_dashboard import load_data_js
from scripts.validate import load_summary

ROOT = Path(__file__).resolve().parent.parent
CHARTS = ("01-ranking", "02-timeline", "03-quality", "04-artisan")


def test_all_charts_exist_and_are_nonempty(tmp_path):
    paths = export_charts(
        load_summary(), load_data_js(ROOT / "dashboard" / "data.js"), tmp_path
    )

    assert [path.name for path in paths] == [f"{name}.png" for name in CHARTS]
    for name in CHARTS:
        path = tmp_path / f"{name}.png"
        assert path.exists(), name
        assert path.stat().st_size > 20_000, name
        with Image.open(path) as image:
            assert image.format == "PNG", name
            assert image.width >= 1200 and image.height >= 700, name


def test_tables_list_year_round_crops():
    from scripts.export_charts import render_tables

    text = render_tables(load_summary(), load_data_js(ROOT / "dashboard" / "data.js"))
    assert "#### Year-round group (separate 112-day window)" in text
    assert "Cactus Fruit 36.78 net/day" in text
    assert "Tea Leaves 68.76 gross/day" in text
