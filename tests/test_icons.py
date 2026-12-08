"""Icon manifest tests: coverage, valid PNGs, and the winter exclusion.

These tests read the artifacts of `scripts.fetch_icons`; the network stays in
that module only (AGENTS.md). Every crop must be either resolved to an icon or
explicitly listed as missing/out of window, so a silently absent icon cannot
reach the dashboard.
"""

import json
from pathlib import Path

from PIL import Image

from scripts.build_dataset import load_crops

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "data" / "processed" / "icons.json"
DASHBOARD = ROOT / "dashboard"
QUALITY_ICONS = (
    "quality_coin.png",
    "quality_silver.png",
    "quality_gold.png",
    "quality_iridium.png",
)


def load_manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def test_manifest_structure():
    manifest = load_manifest()
    assert set(manifest) == {"crops", "missing", "out_of_window"}
    assert isinstance(manifest["crops"], dict)
    assert all(isinstance(row["crop_id"], str) for row in manifest["out_of_window"])
    assert all(isinstance(row["reason"], str) for row in manifest["out_of_window"])
    for path in manifest["crops"].values():
        assert path.startswith("assets/icons/") and path.endswith(".png")


def test_manifest_covers_dataset():
    manifest = load_manifest()
    crops = load_crops()
    missing = set(manifest["missing"])
    out_of_window = {row["crop_id"] for row in manifest["out_of_window"]}
    for crop in crops:
        assert (
            crop.id in manifest["crops"] or crop.id in missing or crop.id in out_of_window
        ), crop.id
    assert len(missing) <= 3


def test_winter_crops_are_out_of_window():
    manifest = load_manifest()
    reasons = {
        row["crop_id"]: row["reason"] for row in manifest["out_of_window"]
    }
    assert "sve:void" in reasons
    assert reasons["sve:void"].startswith("winter")
    # Every out-of-window row must be genuinely outside the dashboard seasons.
    crops = {crop.id: crop for crop in load_crops()}
    for crop_id in reasons:
        assert set(crops[crop_id].seasons) == {"winter"}, crop_id


def test_icons_are_square_png():
    manifest = load_manifest()
    paths = list(manifest["crops"].values())
    assert len(paths) >= 50
    for path in paths:
        image_path = DASHBOARD / path
        assert image_path.is_file(), path
        with Image.open(image_path) as img:
            assert img.format == "PNG", path
            assert img.width == img.height, f"{path}: {img.width}x{img.height}"
            assert img.mode in ("RGBA", "P"), f"{path}: {img.mode}"
            if img.mode == "RGBA":
                assert img.getchannel("A").getextrema()[0] < 255, (
                    f"{path}: fully opaque, no alpha"
                )


def test_quality_icons_exist():
    for name in QUALITY_ICONS:
        with Image.open(DASHBOARD / "assets" / "icons" / name) as img:
            assert img.width == img.height
            assert img.mode in ("RGBA", "P")


def test_sve_slices_are_16px():
    manifest = load_manifest()
    for crop_id, path in manifest["crops"].items():
        if not crop_id.startswith("sve:"):
            continue
        with Image.open(DASHBOARD / path) as img:
            assert (img.width, img.height) == (16, 16), crop_id
