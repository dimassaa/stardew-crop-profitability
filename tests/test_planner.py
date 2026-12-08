"""The browser planner is tested in Node against the real data pack."""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_planner_node_suite():
    result = subprocess.run(
        ["node", "tests/test_planner.mjs"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_planner_script_loads_before_app():
    html = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
    assert html.index("planner.js") < html.index("app.js")
