"""WCAG contrast gate for the dashboard palette.

Parses the `:root` tokens from `dashboard/styles.css` and checks the two
thresholds from the spec:

* body/normal-size text (ink, muted, accent) >= 4.5:1 on bg and surface;
* every categorical/quality mark (``--c*``, ``--q-*``) >= 3.0:1 on both.

``--gold`` is allowed only as the large KPI number, so it is asserted against
the WCAG large-text threshold (3.0:1) separately and reported as such. If it
ever clears 4.5:1 the note stays, because the token is still reserved for large
numbers in the stylesheet.
"""

from __future__ import annotations

import sys

# `python scripts/check_contrast.py` puts `scripts/` first on sys.path, where
# the project's `types.py` shadows the standard library module and breaks
# `re`/`dataclasses` imports. This checker is stdlib-only, so dropping that
# entry is safe and keeps the documented direct-script invocation working.
sys.path[:] = [path for path in sys.path if not path.rstrip("/").endswith("/scripts")]

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STYLES = ROOT / "dashboard" / "styles.css"

TEXT_TOKENS = ("ink", "muted", "accent")
LARGE_TEXT_TOKENS = ("gold",)
TEXT_MIN = 4.5
LARGE_TEXT_MIN = 3.0
MARK_MIN = 3.0
BACKGROUNDS = ("bg", "surface")


def luminance(hex_color: str) -> float:
    value = hex_color.lstrip("#")
    channels = [int(value[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]

    def linear(channel: float) -> float:
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4

    red, green, blue = (linear(channel) for channel in channels)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(a: str, b: str) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def parse_tokens(stylesheet: Path) -> dict[str, str]:
    text = stylesheet.read_text(encoding="utf-8")
    root = re.search(r":root\s*\{(?P<body>.*?)\}", text, re.DOTALL)
    if root is None:
        raise SystemExit(f"{stylesheet}: no :root block")
    tokens = {
        name: value.lower()
        for name, value in re.findall(
            r"--([a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{6})\s*;", root.group("body")
        )
    }
    missing = [
        token
        for token in (*TEXT_TOKENS, *LARGE_TEXT_TOKENS, *BACKGROUNDS)
        if token not in tokens
    ]
    if missing:
        raise SystemExit(f"{stylesheet}: missing tokens {', '.join(missing)}")
    return tokens


def check(tokens: dict[str, str]) -> list[str]:
    failures: list[str] = []
    marks = [
        name
        for name in tokens
        if name.startswith("c") or name.startswith("q-")
    ]
    for background in BACKGROUNDS:
        print(f"\nagainst --{background} {tokens[background]}")
        for token in TEXT_TOKENS:
            ratio = contrast(tokens[token], tokens[background])
            ok = ratio >= TEXT_MIN
            print(f"  text   --{token:<12} {ratio:5.2f}  {'PASS' if ok else 'FAIL'} (>= {TEXT_MIN})")
            if not ok:
                failures.append(f"--{token} on --{background}: {ratio:.2f} < {TEXT_MIN}")
        for token in LARGE_TEXT_TOKENS:
            ratio = contrast(tokens[token], tokens[background])
            ok = ratio >= LARGE_TEXT_MIN
            print(
                f"  large  --{token:<12} {ratio:5.2f}  {'PASS' if ok else 'FAIL'} "
                f"(>= {LARGE_TEXT_MIN}, KPI numbers only)"
            )
            if not ok:
                failures.append(
                    f"--{token} on --{background}: {ratio:.2f} < {LARGE_TEXT_MIN}"
                )
        for token in marks:
            ratio = contrast(tokens[token], tokens[background])
            ok = ratio >= MARK_MIN
            print(f"  mark   --{token:<12} {ratio:5.2f}  {'PASS' if ok else 'FAIL'} (>= {MARK_MIN})")
            if not ok:
                failures.append(f"--{token} on --{background}: {ratio:.2f} < {MARK_MIN}")
    return failures


def main() -> None:
    tokens = parse_tokens(STYLES)
    failures = check(tokens)
    if failures:
        print(f"\ncontrast failures: {len(failures)}")
        for failure in failures:
            print(f"  {failure}")
        raise SystemExit(1)
    print("\ncontrast: all tokens pass")


if __name__ == "__main__":
    main()
