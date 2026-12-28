#!/usr/bin/env python3
"""Constructivist AI-Chan 3-Plate Cyclic GitHub Profile SVG Generator.

Features:
  - Zero-redundancy orthogonal 3-plate telemetry (Plate I: Identity & Full-Year 7x53 Contribution Wall with Total Commits;
    Plate II: Featured Source Repositories with single-line descriptions, forks & topics;
    Plate III: Swatch-indexed Language Spectrum & 4 Orthogonal Global Totals).
  - Bespoke per-character Constructivist stage geometry, palette tokens, and Plate II orientation
    (including mirrored right-hand repository panel for 01_gemini's cross-screen star pounce).
  - Clean personal-override contract (`profile.toml` + optional `wordmark_svg` with {{PRIMARY}}/{{ACCENT}}
    theme tokens), with 100% automatic fallback for any arbitrary GitHub user.
  - Pure vector `<path>` typography via pre-baked SIL OFL glyph atlas + on-demand CJK/Unicode vector
    outline extraction (via `fontTools` + system CJK font when non-ASCII descriptions appear, with
    clean zero-`???` ASCII metadata fallback when offline without CJK fonts).
"""
from __future__ import annotations

import argparse
import base64
import dataclasses
import datetime as dt
import hashlib
import http.client
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
ATLAS_PATH = REPO_ROOT / "assets/fonts/constructivist_glyphs.json"
CHARS_DIR = REPO_ROOT / "assets/characters"

TZ_UTC = dt.timezone.utc
TOKEN_RE = re.compile(r"([CHLMQVZ])|(-?\d+(?:\.\d+)?)")
OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")

DEFAULT_ROSTER = ("01_gemini",)
ALL_VARIANTS = ("01_gemini",)
N_PER_TRANS = 20


@dataclasses.dataclass(frozen=True)
class ThemeSpec:
    variant_id: str
    # Telemetry card & text tokens
    card_bg: str       # Main telemetry panel background
    card_alt: str      # Secondary corner / bar track tint on card
    ink_primary: str   # Primary headline & bar fill on card
    ink_secondary: str # Subheaders & descriptions on card
    ink_muted: str     # Muted timestamps & level-0 matrix dots on card
    accent: str        # Signature character emotion accent
    accent_alt: str    # Secondary accent (e.g. cyan/gold/crimson fault)
    # Character stage tokens
    stage_dark: str    # Deep stage backdrop
    stage_mid: str     # Mid-tone geometric facet on stage
    stage_light: str   # Light architectural contrast wedge on stage (crucial for dark-haired characters)
    # Stage choreography & layout parameters
    plate2_side: str   # "left" (repos on left, char right) or "right" (mirrored: char left, repos right)
    hold_tx: tuple[float, float, float]  # (p1_tx, p2_tx, p3_tx)
    reticle_xy: tuple[float, float]      # (cx, cy) on Plate II
    reticle_kind: str                    # "diamond" | "star4" | "fault" | "compass"
    sync_label: str = "DAILY SYNC"


THEMES: dict[str, ThemeSpec] = {
    "01_gemini": ThemeSpec(
        variant_id="01_gemini",
        card_bg="#F7F6FC",
        card_alt="#E5DFF8",
        ink_primary="#111024",
        ink_secondary="#292654",
        ink_muted="#8A84B8",
        accent="#B166FF",
        accent_alt="#6FA8FF",
        stage_dark="#0E0D1E",
        stage_mid="#221F48",
        stage_light="#F4BE44",
        plate2_side="right",
        hold_tx=(368.0, 24.0, 182.3),
        reticle_xy=(541.6, 101.0),
        reticle_kind="star4",
    ),
}


@dataclasses.dataclass
class ProfileConfig:
    wordmark_svg_content: str | None = None
    ribbons: tuple[str, str] | None = None
    character: str = "01_gemini"
    roster: tuple[str, ...] = DEFAULT_ROSTER
    orgs: tuple[str, ...] = ()


def load_profile_config(config_path: Path | None) -> ProfileConfig:
    raw_toml: str | None = None
    base_dir = Path.cwd()
    if config_path is not None:
        if not config_path.is_file():
            raise FileNotFoundError(f"Profile config not found: {config_path}")
        raw_toml = config_path.read_text(encoding="utf-8")
        base_dir = config_path.resolve().parent
    elif os.environ.get("PROFILE_CONFIG_TOML", "").strip():
        raw_toml = os.environ["PROFILE_CONFIG_TOML"]

    if not raw_toml:
        return ProfileConfig()

    data = tomllib.loads(raw_toml)
    allowed_keys = {"wordmark_svg", "ribbons", "character", "roster", "orgs"}
    unknown = set(data.keys()) - allowed_keys
    if unknown:
        raise ValueError(f"Unknown keys in profile config: {sorted(unknown)}")

    wm_content: str | None = None
    if "wordmark_svg" in data and data["wordmark_svg"]:
        wm_val = str(data["wordmark_svg"]).strip()
        if wm_val.startswith("<"):
            wm_content = wm_val
        else:
            wm_path = (base_dir / wm_val).resolve()
            if not wm_path.is_file():
                raise FileNotFoundError(f"wordmark_svg file not found: {wm_path}")
            wm_content = wm_path.read_text(encoding="utf-8")

    ribbons_pair: tuple[str, str] | None = None
    if "ribbons" in data and data["ribbons"]:
        r_list = [str(x).strip() for x in data["ribbons"] if str(x).strip()]
        if len(r_list) == 1:
            ribbons_pair = (r_list[0], "OPEN SOURCE  //  SOFTWARE")
        elif len(r_list) >= 2:
            ribbons_pair = (r_list[0], r_list[1])

    character = str(data.get("character", "01_gemini")).strip()
    if character != "daily" and character not in ALL_VARIANTS:
        raise ValueError(f"character must be 'daily' or one of {ALL_VARIANTS}, got {character!r}")

    roster = tuple(str(x).strip() for x in data.get("roster", DEFAULT_ROSTER))
    if not roster or any(v not in ALL_VARIANTS for v in roster):
        raise ValueError(f"roster entries must be non-empty subset of {ALL_VARIANTS}, got {roster!r}")

    raw_orgs = data.get("orgs", ())
    if not isinstance(raw_orgs, list | tuple):
        raise ValueError(f"orgs must be a list of GitHub organization names, got {raw_orgs!r}")
    orgs_list: list[str] = []
    for item in raw_orgs:
        org_s = str(item).strip()
        if not org_s:
            continue
        if not OWNER_RE.match(org_s):
            raise ValueError(f"Invalid GitHub organization login in orgs: {org_s!r}")
        orgs_list.append(org_s)

    return ProfileConfig(
        wordmark_svg_content=wm_content,
        ribbons=ribbons_pair,
        character=character,
        roster=roster,
        orgs=tuple(orgs_list),
    )


def _has_complete_pack(variant_id: str) -> bool:
    vdir = CHARS_DIR / variant_id
    return (vdir / "holds/p1.webp").is_file() and any((vdir / "cels").glob("v1_*.webp"))


def select_variant(cfg: ProfileConfig, owner: str, sync_date: dt.date, cli_character: str | None) -> str:
    choice = (cli_character or cfg.character or "01_gemini").strip()
    if choice != "daily":
        if choice not in ALL_VARIANTS:
            raise ValueError(f"Unsupported character variant: {choice!r}")
        return choice
    ready_roster = tuple(v for v in cfg.roster if _has_complete_pack(v)) or ("01_gemini",)
    day_ordinal = sync_date.toordinal()
    return ready_roster[day_ordinal % len(ready_roster)]


def fmt_num(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}".rstrip("0").rstrip(".") + "M"
    if n >= 10_000:
        return f"{n / 1_000:.1f}".rstrip("0").rstrip(".") + "K"
    if n >= 1_000:
        return f"{n / 1_000:.2f}".rstrip("0").rstrip(".") + "K"
    return str(n)


def fmt_compact(n: int) -> str:
    if n >= 100_000:
        return f"{n // 1000}K"
    if n >= 10_000:
        return f"{n / 1000:.1f}K"
    return str(n)


def pct_f(frame: float, total: int = 720) -> str:
    v = (frame * 100.0) / total
    if abs(v) < 1e-6:
        return "0%"
    if abs(v - 100.0) < 1e-6:
        return "100%"
    return f"{v:.3f}%"


def shift_svg_path_x(d: str, dx: float) -> str:
    if not d or abs(dx) < 1e-6:
        return d
    out: list[str] = []
    cmd = ""
    arg_idx = 0
    for m in TOKEN_RE.finditer(d):
        c, num = m.group(1), m.group(2)
        if c:
            cmd = c
            arg_idx = 0
            out.append(c)
        else:
            val = float(num)
            is_x = (cmd == "H") or (cmd in ("M", "L", "Q", "C") and (arg_idx % 2 == 0))
            if is_x:
                val += dx
            s = f"{val:.1f}".rstrip("0").rstrip(".")
            out.append("0" if s in ("-0", "") else s)
            arg_idx += 1
    res: list[str] = []
    for tok in out:
        if tok[0].isalpha():
            res.append(tok)
        else:
            res.append(tok if (not res or res[-1][-1].isalpha()) else " " + tok)
    return "".join(res)


def _round_svg_d(d: str, ndigits: int = 1) -> str:
    def repl(m: re.Match[str]) -> str:
        val = float(m.group(0))
        s = f"{val:.{ndigits}f}"
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        return "0" if s in ("-0", "") else s

    return re.sub(r"-?\d+\.\d+", repl, d)


def _find_system_cjk_font(explicit_path: str | None = None) -> Path | None:
    candidates: list[str] = []
    if explicit_path:
        candidates.append(explicit_path)
    if os.environ.get("CJK_FONT_PATH"):
        candidates.append(os.environ["CJK_FONT_PATH"])
    candidates.extend([
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Bold.otf",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/msyh.ttc",
    ])
    for c in candidates:
        p = Path(c)
        if p.is_file():
            return p
    return None


class GlyphEngine:
    """Vector `<path>` typography engine with on-demand CJK/Unicode outline extraction."""

    def __init__(self, atlas_path: Path, cjk_font_path: str | None = None) -> None:
        self.atlas: dict[str, Any] = json.loads(atlas_path.read_text(encoding="utf-8"))
        self.cjk_font_path = cjk_font_path

    def has_char(self, ch: str) -> bool:
        for fk in ("mono", "bebas", "archivo"):
            gmap = self.atlas[fk]["glyphs"]
            if ch in gmap or ch.upper() in gmap:
                return True
        return False

    def ensure_unicode_glyphs(self, texts: list[str]) -> bool:
        """Extract missing non-ASCII characters on demand from an installed CJK/Unicode font."""
        missing = {ch for t in texts for ch in t if ord(ch) >= 128 and not self.has_char(ch)}
        if not missing:
            return True
        font_p = _find_system_cjk_font(self.cjk_font_path)
        if font_p is None:
            return False
        try:
            from fontTools.pens.boundsPen import BoundsPen
            from fontTools.pens.svgPathPen import SVGPathPen
            from fontTools.pens.transformPen import TransformPen
            from fontTools.ttLib import TTCollection, TTFont
        except ImportError:
            return False

        fonts = TTCollection(str(font_p)).fonts if font_p.suffix.lower() == ".ttc" else [TTFont(str(font_p))]
        mono_glyphs = self.atlas["mono"]["glyphs"]
        for ch in sorted(missing):
            cp = ord(ch)
            for fnt in fonts:
                cmap = fnt.getBestCmap() or {}
                if cp not in cmap:
                    continue
                gname = cmap[cp]
                upm = fnt["head"].unitsPerEm
                sc = 100.0 / upm
                gset = fnt.getGlyphSet()
                tpen = SVGPathPen(gset)
                bpen = BoundsPen(gset)
                mat = (sc, 0.0, 0.0, -sc, 0.0, 0.0)
                gset[gname].draw(TransformPen(tpen, mat))
                gset[gname].draw(TransformPen(bpen, mat))
                adv, _ = fnt["hmtx"][gname]
                d = _round_svg_d(tpen.getCommands(), 1)
                bounds = [round(v, 2) for v in (bpen.bounds or (0.0, -80.0, adv * sc, 0.0))]
                mono_glyphs[ch] = {"d": d, "adv": round(adv * sc, 2), "b": bounds}
                break
        return all(self.has_char(ch) for ch in missing)

    def can_render_all(self, text: str) -> bool:
        return all((ord(ch) < 32) or self.has_char(ch) for ch in text)

    def measure_and_build(
        self, text: str, font_key: str, tracking_em: float = 0.02
    ) -> tuple[str, tuple[float, float, float, float], float]:
        fd = self.atlas[font_key]["glyphs"]
        fb = self.atlas["mono"]["glyphs"]
        x_cur = 0.0
        parts: list[str] = []
        minx, miny, maxx, maxy = 1e9, 1e9, -1e9, -1e9

        for ch in text:
            g = fd.get(ch) or fb.get(ch) or fd.get(ch.upper()) or fb.get("·")
            if g is None:
                continue
            d = g["d"]
            if d:
                parts.append(shift_svg_path_x(d, x_cur))
                bx0, by0, bx1, by1 = g["b"]
                minx = min(minx, bx0 + x_cur)
                miny = min(miny, by0)
                maxx = max(maxx, bx1 + x_cur)
                maxy = max(maxy, by1)
            x_cur += g["adv"] + tracking_em * 100.0

        if minx > maxx:
            return "", (0.0, -75.0, x_cur, 0.0), x_cur
        return " ".join(parts), (minx, miny, maxx, maxy), x_cur

    def text_g(
        self,
        text: str,
        x: float,
        y: float,
        size_px: float,
        fill: str,
        font_key: str = "bebas",
        tracking_em: float = 0.02,
        align: str = "left",
        max_w: float | None = None,
        min_condense: float = 0.72,
    ) -> tuple[str, float]:
        sc = size_px / 100.0
        d, (x0, _, x1, _), _ = self.measure_and_build(text, font_key, tracking_em)
        raw_w = max(0.0, (x1 - x0) * sc)
        sx, sy = sc, sc

        if max_w is not None and raw_w > max_w and max_w > 4.0:
            ratio = max_w / raw_w
            if ratio >= min_condense:
                sx = sc * ratio
                raw_w = max_w
            else:
                sx = sc * min_condense
                budget_unscaled = max_w / sx
                lo, hi = 1, len(text)
                best = text[:1] + ".."
                while lo <= hi:
                    mid = (lo + hi) // 2
                    cand = text[:mid].rstrip() + ".."
                    _, (cx0, _, cx1, _), _ = self.measure_and_build(cand, font_key, tracking_em)
                    if (cx1 - cx0) <= budget_unscaled:
                        best = cand
                        lo = mid + 1
                    else:
                        hi = mid - 1
                d, (x0, _, x1, _), _ = self.measure_and_build(best, font_key, tracking_em)
                raw_w = max(0.0, (x1 - x0) * sx)

        if not d:
            return "", 0.0

        if align == "right":
            tx = x - x1 * sx
        elif align == "center":
            tx = x - 0.5 * (x0 + x1) * sx
        else:
            tx = x - x0 * sx

        if abs(sx - sy) < 1e-6:
            tr = f"translate({tx:.2f} {y:.2f}) scale({sx:.4f})"
        else:
            tr = f"translate({tx:.2f} {y:.2f}) scale({sx:.4f} {sy:.4f})"
        return f'<path transform="{tr}" fill="{fill}" d="{d}"/>', raw_w

    def centered_box_text(
        self,
        text: str,
        cx: float,
        cy: float,
        size_px: float,
        fill: str,
        font_key: str = "mono",
        tracking_em: float = 0.02,
    ) -> str:
        sc = size_px / 100.0
        d, (x0, y0, x1, y1), _ = self.measure_and_build(text, font_key, tracking_em)
        if not d:
            return ""
        tx = cx - 0.5 * (x0 + x1) * sc
        ty = cy - 0.5 * (y0 + y1) * sc
        return f'<path transform="translate({tx:.2f} {ty:.2f}) scale({sc:.4f})" fill="{fill}" d="{d}"/>'

    def text_use_g(
        self,
        text: str,
        x: float,
        y: float,
        size_px: float,
        fill: str,
        glyph_defs: dict[str, str],
        font_key: str = "bebas",
        tracking_em: float = 0.02,
        max_w: float | None = None,
        min_condense: float = 0.72,
    ) -> tuple[str, float]:
        """Deduplicated `<defs>` glyph layout (`<use href="#ig_..." x="..."/>`) saving ~75% text bytes in compact SVGs."""
        fd = self.atlas[font_key]["glyphs"]
        fb = self.atlas["mono"]["glyphs"]
        sc = size_px / 100.0

        def layout_chars(s: str) -> tuple[list[tuple[str, float]], float, float]:
            x_cur = 0.0
            placements: list[tuple[str, float]] = []
            minx, maxx = 1e9, -1e9
            for ch in s:
                fk_used = font_key if (ch in fd or ch.upper() in fd) else "mono"
                g = fd.get(ch) or fb.get(ch) or fd.get(ch.upper()) or fb.get("·")
                if g is None:
                    continue
                d = g["d"]
                if d:
                    ch_key = ch if ch in (fd if fk_used == font_key else fb) else (ch.upper() if ch.upper() in fd else "·")
                    gid = f"ig_{fk_used[0]}_{ord(ch_key):x}"
                    if gid not in glyph_defs:
                        glyph_defs[gid] = f'<path id="{gid}" d="{_round_svg_d(d, 1)}"/>'
                    placements.append((gid, x_cur))
                    bx0, _, bx1, _ = g["b"]
                    minx = min(minx, bx0 + x_cur)
                    maxx = max(maxx, bx1 + x_cur)
                x_cur += g["adv"] + tracking_em * 100.0
            if minx > maxx:
                return [], 0.0, 0.0
            return placements, minx, maxx

        placements, x0, x1 = layout_chars(text)
        if not placements:
            return "", 0.0
        raw_w = max(0.0, (x1 - x0) * sc)
        sx, sy = sc, sc

        if max_w is not None and raw_w > max_w and max_w > 4.0:
            ratio = max_w / raw_w
            if ratio >= min_condense:
                sx = sc * ratio
                raw_w = max_w
            else:
                sx = sc * min_condense
                budget_unscaled = max_w / sx
                lo, hi = 1, len(text)
                best = text[:1] + ".."
                while lo <= hi:
                    mid = (lo + hi) // 2
                    cand = text[:mid].rstrip() + ".."
                    _, cx0, cx1 = layout_chars(cand)
                    if (cx1 - cx0) <= budget_unscaled:
                        best = cand
                        lo = mid + 1
                    else:
                        hi = mid - 1
                placements, x0, x1 = layout_chars(best)
                raw_w = max(0.0, (x1 - x0) * sx)

        tx = x - x0 * sx
        tr = f"translate({tx:.1f} {y:.1f}) scale({sx:.4f})" if abs(sx - sy) < 1e-6 else f"translate({tx:.1f} {y:.1f}) scale({sx:.4f} {sy:.4f})"
        uses = "".join(
            f'<use href="#{gid}"/>' if abs(gx) < 0.05 else f'<use href="#{gid}" x="{gx:.1f}"/>'
            for gid, gx in placements
        )
        return f'<g transform="{tr}" fill="{fill}">{uses}</g>', raw_w


def star_poly(cx: float, cy: float, r_out: float = 6.2, r_in: float = 2.5, fill: str = "#8E7CE8") -> str:
    pts: list[str] = []
    for i in range(10):
        r = r_out if i % 2 == 0 else r_in
        ang = math.radians(-90 + i * 36)
        pts.append(f"{cx + r * math.cos(ang):.1f},{cy + r * math.sin(ang):.1f}")
    return f'<polygon points="{" ".join(pts)}" fill="{fill}"/>'


def star4_poly(cx: float, cy: float, r_out: float, r_in: float, fill: str, stroke: str | None = None) -> str:
    pts: list[str] = []
    for i in range(8):
        r = r_out if i % 2 == 0 else r_in
        ang = math.radians(-90 + i * 45)
        pts.append(f"{cx + r * math.cos(ang):.1f},{cy + r * math.sin(ang):.1f}")
    st = f' stroke="{stroke}" stroke-width="1.5" fill="none"' if fill == "none" and stroke else f' fill="{fill}"'
    return f'<polygon points="{" ".join(pts)}"{st}/>'


def fork_icon(cx: float, cy: float, col: str) -> str:
    return (
        f'<g fill="none" stroke="{col}" stroke-width="1.5">'
        f'<path d="M{cx-3.2:.1f} {cy-3.2:.1f} V{cy-0.5:.1f} L{cx:.1f} {cy+1.8:.1f} V{cy+4.2:.1f}"/>'
        f'<path d="M{cx+3.2:.1f} {cy-3.2:.1f} V{cy-0.5:.1f} L{cx:.1f} {cy+1.8:.1f}"/>'
        f"</g>"
        f'<rect x="{cx-4.6:.1f}" y="{cy-5.6:.1f}" width="2.8" height="2.8" fill="{col}"/>'
        f'<rect x="{cx+1.8:.1f}" y="{cy-5.6:.1f}" width="2.8" height="2.8" fill="{col}"/>'
        f'<rect x="{cx-1.4:.1f}" y="{cy+3.2:.1f}" width="2.8" height="2.8" fill="{col}"/>'
    )


def build_slash_ticks(
    x0: float, y0: float, count: int, step: float, h: float, slant: float, col: str, w: float = 2.4
) -> str:
    polys: list[str] = []
    for i in range(count):
        xi = x0 + i * step
        polys.append(
            f'<polygon points="{xi:.1f},{y0+h:.1f} {xi+slant:.1f},{y0:.1f} '
            f'{xi+slant+w:.1f},{y0:.1f} {xi+w:.1f},{y0+h:.1f}" fill="{col}"/>'
        )
    return "".join(polys)


# ==================== CSS Keyframe Builders ====================

def build_vis_step(on_ranges: list[tuple[float, float]], total: int = 720) -> str:
    events: dict[float, str] = {0.0: "hidden"}
    for f0, f1 in on_ranges:
        if f0 >= f1:
            continue
        events[float(f0)] = "visible"
        if f1 < total:
            events[float(f1)] = "hidden"
    return " ".join(f"{pct_f(f, total)} {{ visibility: {st}; }}" for f, st in sorted(events.items()))


def _vis_step_from_ranges(on_ranges: list[tuple[float, float]], total: int) -> str:
    """Build visibility keyframes from expanded ranges, guaranteeing >= 2 strictly increasing stops."""
    if not on_ranges:
        return "0% { visibility: hidden; } 100% { visibility: hidden; }"
    css = build_vis_step(on_ranges, total=total)
    if css.count("%") < 2:
        state = "visible" if on_ranges[0][0] <= 1e-6 else "hidden"
        return f"0% {{ visibility: {state}; }} 100% {{ visibility: {state}; }}"
    return css


def _expand_hold_idle_ranges(
    hold_spans: list[tuple[float, float]],
    base_key: str,
    seq: list[Any],
    n_cycles: int,
    key_map: dict[str, str] | None = None,
) -> dict[str, list[tuple[float, float]]]:
    """Expand weighted hold micro-idle sequences into merged `{mapped_key: [(start, end), ...]}` ranges.

    Each non-zero hold span `(h0, h1)` (zero-length tail segments ignored) is divided into `n_cycles` equal
    rounds; each round is split by `[frame_key, weight]` slots in `seq` and adjacent same-key slots merge
    automatically, preserving momentum-continuous entry/exit frames configured per act.
    """
    entries: list[tuple[str, float]] = []
    for item in seq or []:
        if len(item) < 2:
            continue
        weight = float(item[1])
        if weight > 0.0:
            entries.append((str(item[0]), weight))
    if not entries:
        entries = [(base_key, 1.0)]
    n_cyc = max(1, int(n_cycles))
    total_w = sum(w for _, w in entries)
    denom = n_cyc * total_w
    raw: dict[str, list[tuple[float, float]]] = {}
    for h0, h1 in hold_spans:
        t_h0, t_h1 = float(h0), float(h1)
        dur = t_h1 - t_h0
        if dur <= 1e-6:
            continue
        for c in range(n_cyc):
            cum = 0.0
            for frame_key, weight in entries:
                t_start = t_h0 + dur * ((c * total_w + cum) / denom)
                cum += weight
                t_end = t_h0 + dur * ((c * total_w + cum) / denom)
                mapped = key_map.get(frame_key, frame_key) if key_map else frame_key
                raw.setdefault(mapped, []).append((t_start, t_end))
    merged: dict[str, list[tuple[float, float]]] = {}
    for mapped, spans in raw.items():
        acc: list[tuple[float, float]] = []
        for a, b in sorted(spans):
            if acc and a <= acc[-1][1] + 1e-6:
                acc[-1] = (acc[-1][0], max(acc[-1][1], b))
            else:
                acc.append((a, b))
        merged[mapped] = acc
    return merged


def _load_idles_meta(cdir: Path) -> dict[str, Any] | None:
    """Load optional `idles/meta.json`; absent meta naturally degrades to a single master hold pose."""
    meta_p = cdir / "idles/meta.json"
    if not meta_p.is_file():
        return None
    return json.loads(meta_p.read_text(encoding="utf-8"))


def build_wipe_keyframes(
    f_start: float,
    f_end: float,
    total: int = 720,
    curve: str = "ease-out",
    direction: str = "rtl",
    hold_stage: tuple[float, float, float] | None = None,
) -> str:
    if direction not in ("rtl", "ltr"):
        raise ValueError(f"Unsupported wipe direction: {direction!r}")
    dur = max(1.0, float(f_end - f_start))
    if direction == "ltr":
        hidden_poly = "polygon(-28% 0%, -28% 0%, -16% 100%, -16% 100%)"
        full_poly = "polygon(-28% 0%, 118% 0%, 130% 100%, -16% 100%)"
    else:
        hidden_poly = "polygon(118% 0%, 130% 0%, 118% 100%, 106% 100%)"
        full_poly = "polygon(-16% 0%, 130% 0%, 118% 100%, -28% 100%)"

    def _poly_at(eased: float) -> str:
        if direction == "ltr":
            x_top = -28.0 + 146.0 * eased
            x_bot = x_top + 12.0
            return f"polygon(-28% 0%, {x_top:.2f}% 0%, {x_bot:.2f}% 100%, -16% 100%)"
        x_top = 118.0 - 134.0 * eased
        x_bot = x_top - 12.0
        return f"polygon({x_top:.2f}% 0%, 130% 0%, 118% 100%, {x_bot:.2f}% 100%)"

    def _ease(u: float) -> float:
        return u * u * (3.0 - 2.0 * u) if curve == "smoothstep" else (1.0 - (1.0 - u) ** 2.6)

    lines = [
        f"0% {{ clip-path: {hidden_poly}; }}",
        f"{pct_f(f_start - 0.1, total)} {{ clip-path: {hidden_poly}; }}",
    ]
    if hold_stage is not None:
        h0, h1, h_val = float(hold_stage[0]), float(hold_stage[1]), float(hold_stage[2])
        if not (f_start < h0 < h1 < f_end and 0.0 < h_val < 1.0):
            raise ValueError(f"Invalid hold_stage={hold_stage!r} for [{f_start}, {f_end}]")
        for step in range(0, 7):
            u = step / 6.0
            f_cur = f_start + u * (h0 - f_start)
            lines.append(f"{pct_f(f_cur, total)} {{ clip-path: {_poly_at(h_val * _ease(u))}; }}")
        lines.append(f"{pct_f(h1, total)} {{ clip-path: {_poly_at(h_val)}; }}")
        for step in range(1, 9):
            u = step / 8.0
            f_cur = h1 + u * (f_end - h1)
            lines.append(f"{pct_f(f_cur, total)} {{ clip-path: {_poly_at(h_val + (1.0 - h_val) * _ease(u))}; }}")
    else:
        for step in range(0, 15):
            u = step / 14.0
            f_cur = f_start + u * dur
            lines.append(f"{pct_f(f_cur, total)} {{ clip-path: {_poly_at(_ease(u))}; }}")
    lines.append(f"100% {{ clip-path: {full_poly}; }}")
    return "\n      ".join(lines)


def build_bg_parallax_kf(
    enter_f: int | None, dx_from: float, start_at_rest: bool = False, reopen_f: int | None = None, total: int = 720
) -> str:
    pts: list[tuple[float, float]] = []
    if start_at_rest:
        pts.append((0.0, 0.0))
        if reopen_f is not None:
            pts.append((reopen_f - 1.0, 0.0))
            pts.append((float(reopen_f), dx_from))
            span = min(44.0, max(2.0, float(total) - float(reopen_f)))
            for k in range(1, 22):
                tau = k / 22.0
                pts.append((float(reopen_f) + tau * span, dx_from * ((1.0 - tau) ** 2.8)))
            if float(reopen_f) + span < float(total) - 0.05:
                pts.append((float(reopen_f) + span, 0.0))
        pts.append((float(total), 0.0))
    else:
        assert enter_f is not None
        pts.append((0.0, dx_from))
        pts.append((enter_f - 0.2, dx_from))
        span = min(48.0, max(2.0, float(total) - float(enter_f)))
        for k in range(1, 24):
            tau = k / 24.0
            pts.append((float(enter_f) + tau * span, dx_from * ((1.0 - tau) ** 2.8)))
        if float(enter_f) + span < float(total) - 0.05:
            pts.append((float(enter_f) + span, 0.0))
        pts.append((float(total), 0.0))
    return "\n      ".join(f"{pct_f(f, total)} {{ transform: translateX({x:.2f}px); }}" for f, x in pts)


def build_panel_slide_kf(
    enter_f: int | None,
    exit_f: int,
    dx_enter: float,
    start_visible: bool = False,
    reopen_f: int | None = None,
    total: int = 720,
) -> str:
    pts: list[tuple[float, float, float]] = []
    if start_visible:
        pts.append((0.0, 1.0, 0.0))
        pts.append((float(exit_f), 1.0, 0.0))
        pts.append((exit_f + 8.0, 0.0, dx_enter * 0.75))
        if reopen_f is not None:
            pts.append((reopen_f - 0.2, 0.0, dx_enter))
            span = min(16.0, max(2.0, float(total) - float(reopen_f)))
            for k in range(1, 16):
                u = k / 16.0
                eased = 1.0 - (1.0 - u) ** 3.0
                pts.append((float(reopen_f) + u * span, min(1.0, u * 1.8), dx_enter * (1.0 - eased)))
            if float(reopen_f) + span < float(total) - 0.05:
                pts.append((float(reopen_f) + span, 1.0, 0.0))
        pts.append((float(total), 1.0, 0.0))
    else:
        assert enter_f is not None
        pts.append((0.0, 0.0, dx_enter))
        pts.append((enter_f - 0.2, 0.0, dx_enter))
        for k in range(1, 17):
            u = k / 16.0
            eased = 1.0 - (1.0 - u) ** 3.0
            pts.append((enter_f + k, min(1.0, u * 1.8), dx_enter * (1.0 - eased)))
        pts.append((float(exit_f), 1.0, 0.0))
        pts.append((exit_f + 8.0, 0.0, dx_enter * 0.75))
        pts.append((float(total), 0.0, dx_enter))
    return "\n      ".join(
        f"{pct_f(f, total)} {{ opacity: {op:.3f}; transform: translateX({x:.2f}px); }}" for f, op, x in pts
    )


def build_p2_crystal_kf(
    total: int = 720,
    mirrored: bool = False,
    enter_f: float = 222.0,
    exit_f: float = 420.0,
    chase_start_f: float | None = None,
) -> str:
    if chase_start_f is not None:
        # Synchronized Act I->II star-escape choreography (`01_gemini`):
        # Star pops onto dark lower-left stage `(215, 255)` -> hovers teasingly in front of her lunging left paw
        # -> darts UP & OVER her cat ears (`(225, 115) -> (305, 58) -> (395, 72)`, 100% clear of her face!)
        # -> glides along her upward-right gaze (`(460, 102)`) -> elastic settle into Act II reticle `(541.6, 101.0)`!
        t0 = float(chase_start_f)
        dx0, dy0 = -326.0, 174.0
        pts: list[tuple[float, float, float, float]] = [
            (0.0, 0.0, dx0, dy0),
            (t0 + 4.2, 0.0, dx0, dy0),
            (t0 + 8.0, 1.0, -326.0, 154.0),
            (t0 + 12.6, 1.0, -324.0, 146.0),
            (t0 + 17.0, 1.0, -326.0, 154.0),
            (t0 + 21.5, 1.0, -316.0, 14.0),
            (t0 + 28.0, 1.0, -236.0, -43.0),
            (t0 + 36.0, 1.0, -146.0, -29.0),
            (t0 + 46.0, 1.0, -86.0, -2.0),
            (t0 + 56.0, 1.0, -58.0, 4.0),
            (t0 + 65.0, 1.0, -16.0, -12.0),
            (t0 + 74.0, 1.0, 3.0, 2.0),
            (t0 + 80.0, 1.0, 0.0, 0.0),
        ]
        drift_start = t0 + 80.0
        drift_end = exit_f - 6.0
        drift_span = max(12, int(drift_end - drift_start))
        for k in range(6, drift_span + 1, 6):
            ang = (k / float(drift_span)) * (2.0 * math.pi)
            pts.append((drift_start + k, 1.0, 1.4 * math.sin(ang), -2.8 * math.sin(ang)))
        fade_base = exit_f - 5.0
        for k in range(1, 8):
            u = (k / 7.0) ** 1.6
            pts.append((fade_base + k, max(0.0, 1.0 - u), 20.0 * u, -28.0 * u))
        pts.append((float(total), 0.0, dx0, dy0))
        return "\n      ".join(
            f"{pct_f(f, total)} {{ opacity: {op:.3f}; transform: translate({dx:.2f}px, {dy:.2f}px); }}"
            for f, op, dx, dy in pts
        )

    dx0 = 26.0 if mirrored else -26.0
    pts = [
        (0.0, 0.0, dx0, -14.0),
        (enter_f - 0.1, 0.0, dx0, -14.0),
    ]
    for k in range(0, 35):
        tau = k / 34.0
        decay = ((1.0 - tau) ** 3.1) * math.cos(2.5 * tau)
        op = min(1.0, k / 6.0)
        pts.append((enter_f + k, op, dx0 * decay, -14.0 * decay))
    drift_start = enter_f + 34.0
    drift_end = exit_f - 6.0
    drift_span = max(12, int(drift_end - drift_start))
    for k in range(6, drift_span + 1, 6):
        ang = (k / float(drift_span)) * (2.0 * math.pi)
        pts.append((drift_start + k, 1.0, (1.4 if mirrored else 1.1) * math.sin(ang), -2.8 * math.sin(ang)))
    fade_base = exit_f - 5.0
    for k in range(1, 8):
        u = (k / 7.0) ** 1.6
        pts.append((fade_base + k, max(0.0, 1.0 - u), (20.0 if mirrored else -20.0) * u, -28.0 * u))
    pts.append((float(total), 0.0, dx0, -14.0))
    return "\n      ".join(
        f"{pct_f(f, total)} {{ opacity: {op:.3f}; transform: translate({dx:.2f}px, {dy:.2f}px); }}"
        for f, op, dx, dy in pts
    )


# ==================== GitHub API Live Stats Fetcher ====================

def _http_json(url: str, token: str | None = None, payload: dict[str, Any] | None = None) -> Any:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "constructivist-ai-profile/1.0",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    for attempt in range(3):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if attempt < 2 and exc.code in (429, 502, 503, 504):
                time.sleep(1.2 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError):
            if attempt < 2:
                time.sleep(1.2 * (attempt + 1))
                continue
            raise


LVL_ENUM_BY_INT = {
    0: "NONE",
    1: "FIRST_QUARTILE",
    2: "SECOND_QUARTILE",
    3: "THIRD_QUARTILE",
    4: "FOURTH_QUARTILE",
}
LVL_INT_BY_ENUM = {v: k for k, v in LVL_ENUM_BY_INT.items()}


def parse_public_contributions_html(html: str) -> dict[str, Any] | None:
    """Parse GitHub's public contribution calendar fragment (`/users/<owner>/contributions`).

    Matches the user's real GitHub profile contribution wall 1:1 (including anonymized private
    contribution squares whenever the user enabled 'Include private contributions on my profile'),
    requiring zero PAT/token configuration.
    """
    cells = re.findall(r"<td[^>]*ContributionCalendar-day[^>]*>", html)
    if not cells:
        return None

    tips = dict(re.findall(r'<tool-tip[^>]*\bfor="([^"]+)"[^>]*>(.*?)</tool-tip>', html, re.S))
    cols_by_ix: dict[int, list[tuple[int, dict[str, Any]]]] = {}
    by_date: dict[str, dict[str, Any]] = {}
    parsed_nonzero_tips = 0
    nonzero_level_cells = 0

    for cell in cells:
        m_dt = re.search(r'\bdata-date="(\d{4}-\d{2}-\d{2})"', cell)
        m_lv = re.search(r'\bdata-level="([0-4])"', cell)
        if not (m_dt and m_lv):
            continue
        d_str = m_dt.group(1)
        lv = int(m_lv.group(1))
        if lv > 0:
            nonzero_level_cells += 1
        m_id = re.search(r'\bid="([^"]+)"', cell)
        cid = m_id.group(1) if m_id else ""
        cnt = 0
        if cid and cid in tips:
            tip_txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", tips[cid])).strip()
            m_cnt = re.search(r"([\d,]+)\s+contributions?\b", tip_txt, re.I)
            if m_cnt:
                cnt = int(m_cnt.group(1).replace(",", ""))
                if cnt > 0:
                    parsed_nonzero_tips += 1
            elif lv > 0:
                cnt = lv
        elif lv > 0:
            cnt = lv

        rec = {
            "date": d_str,
            "contributionCount": cnt,
            "contributionLevel": LVL_ENUM_BY_INT[lv],
        }
        by_date[d_str] = rec
        m_rc = re.search(r"(\d+)-(\d+)$", cid)
        if m_rc:
            r_i, c_i = int(m_rc.group(1)), int(m_rc.group(2))
            cols_by_ix.setdefault(c_i, []).append((r_i, rec))

    if len(by_date) < 28:
        return None

    if cols_by_ix:
        weeks = [
            {"contributionDays": [rec for _, rec in sorted(cols_by_ix[c_i], key=lambda item: item[0])]}
            for c_i in sorted(cols_by_ix.keys())
        ]
    else:
        sorted_ds = sorted(by_date.keys())
        first_d = dt.date.fromisoformat(sorted_ds[0])
        first_sun = first_d - dt.timedelta(days=(first_d.weekday() + 1) % 7)
        week_buckets: dict[int, list[tuple[int, dict[str, Any]]]] = {}
        for d_s in sorted_ds:
            d_obj = dt.date.fromisoformat(d_s)
            delta = (d_obj - first_sun).days
            week_buckets.setdefault(delta // 7, []).append((delta % 7, by_date[d_s]))
        weeks = [
            {"contributionDays": [rec for _, rec in sorted(week_buckets[w_i], key=lambda item: item[0])]}
            for w_i in sorted(week_buckets.keys())
        ]

    ordered_days = [by_date[d_s] for d_s in sorted(by_date.keys())]
    streak = 0
    for rec in reversed(ordered_days):
        if int(rec["contributionCount"]) > 0:
            streak += 1
        elif streak > 0:
            break

    max_day = max((int(rec["contributionCount"]) for rec in ordered_days), default=0)
    total_commits = sum(int(rec["contributionCount"]) for rec in ordered_days)
    if nonzero_level_cells > 0 and parsed_nonzero_tips == 0:
        hdr_txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
        m_hdr = re.search(r"([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year", hdr_txt, re.I)
        if m_hdr:
            total_commits = int(m_hdr.group(1).replace(",", ""))
        else:
            return None

    return {
        "year_contributions": total_commits,
        "current_streak": streak,
        "max_day": max_day,
        "weeks": weeks,
    }


def fetch_public_contribution_calendar(owner: str) -> dict[str, Any] | None:
    q_owner = urllib.parse.quote(owner)
    url = f"https://github.com/users/{q_owner}/contributions"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "constructivist-ai-profile/1.0",
            "X-Requested-With": "XMLHttpRequest",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            html = resp.read().decode("utf-8", "replace")
        return parse_public_contributions_html(html)
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError):
        return None


def _discover_user_orgs(owner: str, token: str | None, extra_orgs: tuple[str, ...]) -> list[str]:
    """Discover public organization memberships via REST `/users/<owner>/orgs` + optional explicit `orgs`."""
    seen: dict[str, str] = {}
    for eo in extra_orgs:
        if eo and eo.lower() != owner.lower():
            seen[eo.lower()] = eo
    q_owner = urllib.parse.quote(owner)
    try:
        page = 1
        while True:
            pub_orgs = _http_json(f"https://api.github.com/users/{q_owner}/orgs?per_page=100&page={page}", token=token)
            if not isinstance(pub_orgs, list) or not pub_orgs:
                break
            for o in pub_orgs:
                lg = str((o or {}).get("login") or "").strip()
                if lg and lg.lower() != owner.lower() and lg.lower() not in seen:
                    seen[lg.lower()] = lg
            if len(pub_orgs) < 100:
                break
            page += 1
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError):
        pass
    return list(seen.values())


def _repo_has_contributor(full_name: str, owner_lc: str, token: str | None) -> bool:
    q_parts = "/".join(urllib.parse.quote(seg) for seg in full_name.split("/", 1))
    try:
        page = 1
        while True:
            url = f"https://api.github.com/repos/{q_parts}/contributors?per_page=100&page={page}"
            headers = {"Accept": "application/vnd.github+json", "User-Agent": "constructivist-ai-profile/1.0"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=15) as resp:
                if resp.status == 204:
                    return False
                items = json.loads(resp.read().decode("utf-8"))
            if not isinstance(items, list) or not items:
                return False
            if any(str((c or {}).get("login") or "").lower() == owner_lc for c in items):
                return True
            if len(items) < 100:
                return False
            page += 1
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError, ValueError):
        return False


def _discover_contributed_org_repos_rest(
    owner: str, org_logins: list[str], token: str | None, already_known_lc: set[str] | None = None
) -> list[dict[str, Any]]:
    """Return non-fork PUBLIC repositories inside `org_logins` to which `owner` has contributed code."""
    if not org_logins:
        return []
    from concurrent.futures import ThreadPoolExecutor

    owner_lc = owner.lower()
    known_lc = set(already_known_lc or ())
    candidates: list[dict[str, Any]] = []

    for org in org_logins:
        q_org = urllib.parse.quote(org)
        try:
            page = 1
            while True:
                batch = _http_json(
                    f"https://api.github.com/orgs/{q_org}/repos?type=public&per_page=100&page={page}",
                    token=token,
                )
                if not isinstance(batch, list) or not batch:
                    break
                for r in batch:
                    if not isinstance(r, dict) or r.get("fork") or r.get("private"):
                        continue
                    fn = str(r.get("full_name") or "")
                    if fn and fn.lower() not in known_lc:
                        candidates.append(r)
                if len(batch) < 100:
                    break
                page += 1
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError):
            continue

    if not candidates:
        return []

    # When unauthenticated and candidate count exceeds safe core quota, pre-seed via 2 Search API queries
    if token is None and len(candidates) > 42:
        matched_lc: set[str] = set()
        for kind in ("commits", "issues"):
            for org in org_logins:
                q_str = urllib.parse.quote(f"author:{owner} org:{org}")
                try:
                    sr = _http_json(f"https://api.github.com/search/{kind}?q={q_str}&per_page=100", token=None)
                    for it in (sr.get("items") or []):
                        if kind == "commits":
                            fn = str(((it.get("repository") or {}).get("full_name")) or "")
                        else:
                            fn = str(it.get("repository_url") or "").split("/repos/")[-1]
                        if fn:
                            matched_lc.add(fn.lower())
                except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError):
                    pass
        return [r for r in candidates if str(r.get("full_name") or "").lower() in matched_lc]

    with ThreadPoolExecutor(max_workers=8) as ex:
        flags = list(
            ex.map(lambda r: _repo_has_contributor(str(r.get("full_name") or ""), owner_lc, token), candidates)
        )
    return [r for r, ok in zip(candidates, flags) if ok]


def _batch_graphql_repo_languages(
    full_names: list[str], token: str
) -> dict[str, list[tuple[str, int]]]:
    """Fetch exact linguist language byte maps for multiple `owner/name` repos in one aliased GraphQL query."""
    out: dict[str, list[tuple[str, int]]] = {}
    for start in range(0, len(full_names), 40):
        chunk = full_names[start : start + 40]
        fields: list[str] = []
        alias_to_lc: dict[str, str] = {}
        for idx, fn in enumerate(chunk):
            if "/" not in fn:
                continue
            ro, rn = fn.split("/", 1)
            alias = f"r{idx}"
            alias_to_lc[alias] = fn.lower()
            fields.append(
                f'{alias}: repository(owner: {json.dumps(ro)}, name: {json.dumps(rn)}) {{ '
                f"isPrivate languages(first: 10, orderBy: {{field: SIZE, direction: DESC}}) {{ "
                f"edges {{ size node {{ name }} }} }} }}"
            )
        if not fields:
            continue
        q = "query { " + " ".join(fields) + " }"
        try:
            res = _http_json("https://api.github.com/graphql", token=token, payload={"query": q})
            data = res.get("data") or {}
            for alias, fn_lc in alias_to_lc.items():
                node = data.get(alias)
                if not node or node.get("isPrivate"):
                    continue
                langs: list[tuple[str, int]] = []
                for edge in ((node.get("languages") or {}).get("edges") or []):
                    lname = str((edge.get("node") or {}).get("name") or "")
                    sz = int(edge.get("size") or 0)
                    if lname and sz > 0:
                        langs.append((lname, sz))
                out[fn_lc] = langs
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError):
            continue
    return out


def fetch_github_stats(
    owner: str, token: str | None = None, extra_orgs: tuple[str, ...] = ()
) -> dict[str, Any]:
    """Fetch orthogonal GitHub profile telemetry including contributed public source repos in user's organizations."""
    pub_cal = fetch_public_contribution_calendar(owner)
    org_logins = _discover_user_orgs(owner, token=token, extra_orgs=extra_orgs)
    org_set_lc = {o.lower() for o in org_logins}
    owner_lc = owner.lower()

    if token:
        repo_fragment = """
          name
          nameWithOwner
          isPrivate
          isFork
          owner { login }
          description
          stargazerCount
          forkCount
          pushedAt
          primaryLanguage { name }
          repositoryTopics(first: 8) { nodes { topic { name } } }
          languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
            edges { size node { name } }
          }
        """
        query = f"""
        query($login: String!) {{
          user(login: $login) {{
            login
            name
            bio
            createdAt
            followers {{ totalCount }}
            contributionsCollection {{
              contributionCalendar {{
                totalContributions
                weeks {{
                  contributionDays {{
                    date
                    contributionCount
                    contributionLevel
                  }}
                }}
              }}
            }}
            repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, orderBy: {{field: STARGAZERS, direction: DESC}}) {{
              totalCount
              nodes {{ {repo_fragment} }}
            }}
            contributedTop: repositoriesContributedTo(first: 100, includeUserRepositories: true, privacy: PUBLIC, contributionTypes: [COMMIT, PULL_REQUEST, REPOSITORY], orderBy: {{field: STARGAZERS, direction: DESC}}) {{
              nodes {{ {repo_fragment} }}
            }}
            contributedRecent: repositoriesContributedTo(first: 100, includeUserRepositories: true, privacy: PUBLIC, contributionTypes: [COMMIT, PULL_REQUEST, REPOSITORY], orderBy: {{field: PUSHED_AT, direction: DESC}}) {{
              nodes {{ {repo_fragment} }}
            }}
          }}
        }}
        """
        res = _http_json("https://api.github.com/graphql", token=token, payload={"query": query, "variables": {"login": owner}})
        user = (res.get("data") or {}).get("user")
        if user:
            merged_by_fn: dict[str, dict[str, Any]] = {}
            for r in ((user.get("repositories") or {}).get("nodes") or []):
                if not r or r.get("isPrivate") or r.get("isFork"):
                    continue
                fn = str(r.get("nameWithOwner") or f"{owner}/{r.get('name', '')}")
                merged_by_fn[fn.lower()] = r

            for field_k in ("contributedTop", "contributedRecent"):
                for r in ((user.get(field_k) or {}).get("nodes") or []):
                    if not r or r.get("isPrivate") or r.get("isFork"):
                        continue
                    ro_login = str(((r.get("owner") or {}).get("login")) or "")
                    if ro_login.lower() not in org_set_lc:
                        continue
                    fn = str(r.get("nameWithOwner") or f"{ro_login}/{r.get('name', '')}")
                    merged_by_fn.setdefault(fn.lower(), r)

            # Also pick up older/created contributed public repos inside user's organizations via REST + batch GraphQL linguist bytes
            extra_rest_org_repos = _discover_contributed_org_repos_rest(
                owner, org_logins, token=token, already_known_lc=set(merged_by_fn.keys())
            )
            extra_langs = _batch_graphql_repo_languages(
                [str(r.get("full_name") or "") for r in extra_rest_org_repos], token=token
            )
            for r in extra_rest_org_repos:
                if r.get("private") or r.get("fork"):
                    continue
                fn = str(r.get("full_name") or "")
                ro_login = str(((r.get("owner") or {}).get("login")) or "")
                edges = [
                    {"size": sz, "node": {"name": lname}}
                    for lname, sz in extra_langs.get(fn.lower(), [])
                ]
                if not edges and token:
                    q_parts = "/".join(urllib.parse.quote(seg) for seg in fn.split("/", 1))
                    try:
                        lmap = _http_json(f"https://api.github.com/repos/{q_parts}/languages", token=token)
                        if isinstance(lmap, dict):
                            edges = [
                                {"size": int(sz), "node": {"name": str(lname)}}
                                for lname, sz in lmap.items()
                                if lname and int(sz or 0) > 0
                            ]
                    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError, ValueError):
                        edges = []
                merged_by_fn[fn.lower()] = {
                    "name": str(r.get("name") or ""),
                    "nameWithOwner": fn,
                    "isPrivate": False,
                    "isFork": False,
                    "owner": {"login": ro_login},
                    "description": str(r.get("description") or ""),
                    "stargazerCount": int(r.get("stargazers_count") or 0),
                    "forkCount": int(r.get("forks_count") or 0),
                    "pushedAt": str(r.get("pushed_at") or ""),
                    "primaryLanguage": {"name": str(r.get("language") or "CODE")},
                    "repositoryTopics": {
                        "nodes": [{"topic": {"name": str(t)}} for t in (r.get("topics") or []) if t]
                    },
                    "languages": {"edges": edges},
                }

            repos_nodes = list(merged_by_fn.values())
            total_stars = sum(int(r.get("stargazerCount") or 0) for r in repos_nodes)
            total_forks = sum(int(r.get("forkCount") or 0) for r in repos_nodes)
            lang_totals: dict[str, int] = {}
            topic_counts: dict[str, int] = {}
            top_repos: list[dict[str, Any]] = []

            for r in repos_nodes:
                rname = str(r.get("name") or "")
                ro_login = str(((r.get("owner") or {}).get("login")) or owner)
                is_self_owner = ro_login.lower() == owner_lc
                disp_name = rname if is_self_owner else f"{ro_login}/{rname}"
                r_topics = [
                    str(tn["topic"]["name"]).upper()
                    for tn in ((r.get("repositoryTopics") or {}).get("nodes") or [])
                    if tn.get("topic") and tn["topic"].get("name")
                ]
                for tp in r_topics:
                    topic_counts[tp] = topic_counts.get(tp, 0) + 1
                for edge in ((r.get("languages") or {}).get("edges") or []):
                    lname = str((edge.get("node") or {}).get("name") or "")
                    sz = int(edge.get("size") or 0)
                    if lname and sz > 0:
                        lang_totals[lname] = lang_totals.get(lname, 0) + sz
                if not (is_self_owner and rname.lower() == owner_lc):
                    top_repos.append({
                        "name": disp_name,
                        "stars": int(r.get("stargazerCount") or 0),
                        "forks": int(r.get("forkCount") or 0),
                        "pushed_at": str(r.get("pushedAt") or ""),
                        "language": str((r.get("primaryLanguage") or {}).get("name") or "CODE"),
                        "description": str(r.get("description") or ""),
                        "topics": r_topics,
                    })

            top_repos.sort(key=lambda x: (int(x["stars"]), str(x["pushed_at"])), reverse=True)
            sorted_langs = sorted(lang_totals.items(), key=lambda kv: kv[1], reverse=True)[:5]
            sorted_topics = [k for k, _ in sorted(topic_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:8]]

            if pub_cal is not None:
                year_contributions = pub_cal["year_contributions"]
                streak = pub_cal["current_streak"]
                max_day = pub_cal["max_day"]
                weeks = pub_cal["weeks"]
            else:
                cal = ((user.get("contributionsCollection") or {}).get("contributionCalendar") or {})
                weeks = cal.get("weeks") or []
                all_days = [d for w in weeks for d in (w.get("contributionDays") or [])]
                streak = 0
                for d in reversed(all_days):
                    if int(d.get("contributionCount") or 0) > 0:
                        streak += 1
                    elif streak > 0:
                        break
                max_day = max((int(d.get("contributionCount") or 0) for d in all_days), default=0)
                year_contributions = int(cal.get("totalContributions") or 0)

            own_personal_total = int((user.get("repositories") or {}).get("totalCount") or 0)
            org_contrib_count = sum(
                1 for r in repos_nodes if str(((r.get("owner") or {}).get("login")) or owner).lower() != owner_lc
            )
            return {
                "source": "graphql",
                "owner": owner,
                "bio": str(user.get("bio") or ""),
                "followers": int((user.get("followers") or {}).get("totalCount") or 0),
                "own_repos": max(len(repos_nodes), own_personal_total + org_contrib_count),
                "stars": total_stars,
                "total_forks": total_forks,
                "created_year": str(user.get("createdAt") or "2020")[:4],
                "year_contributions": year_contributions,
                "current_streak": streak,
                "max_day": max_day,
                "weeks": weeks,
                "languages": [[k, v] for k, v in sorted_langs],
                "topics": sorted_topics,
                "top_repos": top_repos[:6],
            }

    # Zero-token public mode: public REST personal repos + contributed public org repos + real 1Y public contribution calendar
    q_owner = urllib.parse.quote(owner)
    u_info = _http_json(f"https://api.github.com/users/{q_owner}", token=token)
    repos = _http_json(f"https://api.github.com/users/{q_owner}/repos?per_page=100&sort=pushed", token=token)
    personal_repos = [r for r in repos if not r.get("fork") and not r.get("private")]
    known_lc = {str(r.get("full_name") or "").lower() for r in personal_repos if r.get("full_name")}
    org_repos = _discover_contributed_org_repos_rest(owner, org_logins, token=token, already_known_lc=known_lc)
    own_repos = personal_repos + org_repos

    total_stars = sum(int(r.get("stargazers_count") or 0) for r in own_repos)
    total_forks = sum(int(r.get("forks_count") or 0) for r in own_repos)

    topic_counts = {}
    lang_weights: dict[str, int] = {}
    top_repos = []
    for r in own_repos:
        rname = str(r.get("name") or "")
        ro_login = str(((r.get("owner") or {}).get("login")) or owner)
        is_self_owner = ro_login.lower() == owner_lc
        disp_name = rname if is_self_owner else f"{ro_login}/{rname}"
        r_topics = [str(t).upper() for t in (r.get("topics") or []) if t]
        for tp in r_topics:
            topic_counts[tp] = topic_counts.get(tp, 0) + 1
        lang = str(r.get("language") or "")
        sz_kb = max(1, int(r.get("size") or 1))
        if lang:
            lang_weights[lang] = lang_weights.get(lang, 0) + sz_kb * 1024
        if not (is_self_owner and rname.lower() == owner_lc):
            top_repos.append({
                "name": disp_name,
                "stars": int(r.get("stargazers_count") or 0),
                "forks": int(r.get("forks_count") or 0),
                "pushed_at": str(r.get("pushed_at") or ""),
                "language": lang or "CODE",
                "description": str(r.get("description") or ""),
                "topics": r_topics,
            })

    top_repos.sort(key=lambda x: (int(x["stars"]), str(x["pushed_at"])), reverse=True)

    return {
        "source": "public",
        "owner": owner,
        "bio": str(u_info.get("bio") or ""),
        "followers": int(u_info.get("followers") or 0),
        "own_repos": len(own_repos),
        "stars": total_stars,
        "total_forks": total_forks,
        "created_year": str(u_info.get("created_at") or "2020")[:4],
        "year_contributions": pub_cal["year_contributions"] if pub_cal else 0,
        "current_streak": pub_cal["current_streak"] if pub_cal else 0,
        "max_day": pub_cal["max_day"] if pub_cal else 0,
        "weeks": pub_cal["weeks"] if pub_cal else [],
        "languages": [[k, v] for k, v in sorted(lang_weights.items(), key=lambda kv: kv[1], reverse=True)[:5]],
        "topics": [k for k, _ in sorted(topic_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:8]],
        "top_repos": top_repos[:6],
    }


# ==================== Telemetry Plate Builders ====================

def build_1y_cadence(stats: dict[str, Any], today: dt.date) -> tuple[list[list[int]], str, str, str, str]:
    weeks = (stats.get("weeks") or [])[-53:]
    grid: list[list[int]] = []
    active_days = 0
    peak_day = int(stats.get("max_day") or 0)
    sum_commits = 0

    for w in weeks:
        col = [-1] * 7
        days = list((w.get("contributionDays") or [])[:7])
        for idx, d in enumerate(days):
            d_str = str(d.get("date") or "")
            if d_str:
                try:
                    if dt.date.fromisoformat(d_str) > today:
                        col[idx] = -1
                        continue
                except ValueError:
                    pass
            cnt = int(d.get("contributionCount", 0))
            sum_commits += cnt
            if cnt > 0:
                active_days += 1
                peak_day = max(peak_day, cnt)
            lv = d.get("contributionLevel")
            if lv in LVL_INT_BY_ENUM:
                col[idx] = LVL_INT_BY_ENUM[lv]
            else:
                col[idx] = 0 if cnt == 0 else (1 if cnt <= 2 else (2 if cnt <= 5 else (3 if cnt <= 10 else 4)))
        grid.append(col)

    while len(grid) < 53:
        grid.insert(0, [0] * 7)

    yc_raw = stats.get("year_contributions")
    total_commits = int(yc_raw) if yc_raw is not None else sum_commits
    streak = int(stats.get("current_streak") or 0)
    return (
        grid,
        f"COMMITS // {total_commits:,}",
        f"ACTIVE {active_days}D",
        f"STREAK {streak}D",
        f"PEAK {fmt_compact(peak_day)}/D",
    )


def derive_ribbons(cfg: ProfileConfig, stats: dict[str, Any], ge: GlyphEngine) -> tuple[str, str]:
    if cfg.ribbons is not None:
        r1, r2 = cfg.ribbons
        if ge.can_render_all(r1) and ge.can_render_all(r2):
            return r1, r2
    langs = [str(k).upper() for k, _ in (stats.get("languages") or []) if k]
    bio = " ".join(str(stats.get("bio") or "").split())
    if bio and ge.can_render_all(bio):
        chunks = [c.strip().upper() for c in re.split(r"(?:\/\/|\||;|·|—|\n)", bio) if c.strip()]
        if len(chunks) >= 2:
            return chunks[0], chunks[1]
        if len(chunks) == 1 and len(chunks[0]) <= 38:
            line2 = "  //  ".join(langs[:2]) if langs else "OPEN SOURCE  //  SYSTEMS"
            return chunks[0], line2

    line1 = "  //  ".join(langs[:2]) if len(langs) >= 2 else (f"{langs[0]}  //  ENGINEERING" if langs else "OPEN SOURCE  //  ENGINEERING")
    line2 = "  //  ".join(langs[2:4]) if len(langs) >= 4 else "OPEN SOURCE  //  SOFTWARE ARCHITECTURE"
    return line1, line2


def render_wordmark(owner: str, cfg: ProfileConfig, theme: ThemeSpec, ge: GlyphEngine) -> str:
    if cfg.wordmark_svg_content:
        wm = cfg.wordmark_svg_content
        replacements = {
            "{{PRIMARY}}": theme.ink_primary,
            "{{SECONDARY}}": theme.ink_secondary,
            "{{ACCENT}}": theme.accent,
            "{{ACCENT_ALT}}": theme.accent_alt,
            "{{CARD_BG}}": theme.card_bg,
            "{{MUTED}}": theme.ink_muted,
        }
        for k, v in replacements.items():
            wm = wm.replace(k, v)
        return wm

    # Generic auto-sized Constructivist wordmark for ANY GitHub username (2..39 chars)
    size = 82.0 if len(owner) <= 7 else (66.0 if len(owner) <= 11 else (52.0 if len(owner) <= 16 else 42.0))
    font_k = "archivo" if len(owner) <= 12 else "bebas"
    g_wm, w_wm = ge.text_g(
        owner, 0, 0, size, theme.ink_primary, font_k, tracking_em=-0.025 if font_k == "archivo" else 0.02, max_w=338.0, min_condense=0.72
    )
    accent_bar = f'<rect x="{w_wm + 8.0:.1f}" y="{-size * 0.74:.1f}" width="10" height="{size * 0.74:.1f}" fill="{theme.accent}"/>'
    return g_wm + accent_bar


def build_plate1_fg(
    ge: GlyphEngine, owner: str, cfg: ProfileConfig, theme: ThemeSpec, stats: dict[str, Any], sync_date: dt.date
) -> tuple[str, str]:
    grid, matrix_label, c1_s, c2_s, c3_s = build_1y_cadence(stats, sync_date)
    mx0, my0 = 32.0, 36.0
    cw, ch, gx, gy = 5.6, 5.6, 1.8, 1.8
    n_cols = len(grid)
    total_mw = n_cols * cw + (n_cols - 1) * gx
    matrix_h = 7 * ch + 6 * gy

    hdr_l, _ = ge.text_g(matrix_label, mx0, 27, 10.8, theme.ink_primary, "mono", tracking_em=0.04)
    hdr_r, _ = ge.text_g("1Y CADENCE", mx0 + total_mw, 27, 10.2, theme.ink_muted, "mono", tracking_em=0.03, align="right")

    cells = [
        f'<rect x="{mx0 - 5:.1f}" y="{my0 - 5:.1f}" width="{total_mw + 10:.1f}" height="{matrix_h + 10:.1f}" '
        f'fill="{theme.card_bg}" stroke="{theme.ink_primary}" stroke-width="1.5"/>'
    ]
    lvl_fills = {
        0: theme.card_alt,
        1: theme.ink_muted,
        2: theme.accent_alt,
        3: theme.ink_primary,
        4: theme.accent,
    }
    for c_idx, col in enumerate(grid):
        cx = mx0 + c_idx * (cw + gx)
        for r_idx, lv in enumerate(col):
            cy = my0 + r_idx * (ch + gy)
            if lv < 0:
                continue
            if lv == 0:
                cells.append(f'<rect x="{cx + 1.7:.1f}" y="{cy + 1.7:.1f}" width="2.2" height="2.2" fill="{theme.ink_muted}"/>')
            else:
                cells.append(f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cw:.1f}" height="{ch:.1f}" fill="{lvl_fills[lv]}"/>')

    bar_y = 91.0
    amy_w = 96.0
    amy_x = mx0 + total_mw + 5.0 - amy_w
    strip_bg = theme.ink_primary if theme.card_bg != "#0C0E14" else theme.card_alt
    strip_fg = theme.card_bg if theme.card_bg != "#0C0E14" else theme.ink_primary
    m_meta = [
        f'<rect x="{mx0 - 5:.1f}" y="{bar_y:.1f}" width="{total_mw + 10:.1f}" height="21" fill="{strip_bg}"/>',
        ge.text_g(c1_s, mx0 + 4, bar_y + 14.5, 10.2, strip_fg, "mono", tracking_em=0.02, max_w=128.0)[0],
        ge.text_g(c2_s, mx0 + 144, bar_y + 14.5, 10.2, theme.ink_muted if theme.card_bg == "#0C0E14" else theme.card_alt, "mono", tracking_em=0.02, max_w=138.0)[0],
        f'<rect x="{amy_x:.1f}" y="{bar_y:.1f}" width="{amy_w:.1f}" height="21" fill="{theme.accent}"/>',
        ge.centered_box_text(c3_s, amy_x + amy_w / 2.0, bar_y + 10.5, 10.4, "#F7F8FC", "mono", tracking_em=0.02),
    ]

    wm_svg = render_wordmark(owner, cfg, theme, ge)
    rib1, rib2 = derive_ribbons(cfg, stats, ge)
    r1_bg = strip_bg
    r1_fg = strip_fg
    g_spec1, _ = ge.text_g(rib1, 6, 0, 18.0, r1_fg, "bebas", tracking_em=0.07, max_w=314.0)
    g_spec2, _ = ge.text_g(rib2, 6, 25, 17.5, theme.ink_primary, "bebas", tracking_em=0.07, max_w=292.0)

    left_fg = f"""
      {hdr_l}{hdr_r}
      {"".join(cells)}
      {"".join(m_meta)}
      <g transform="translate(34 276) rotate(-14)">
        {wm_svg}
      </g>
      <g transform="translate(34 358) rotate(-16)">
        <polygon points="-4,-18 326,-18 318,5 -12,5" fill="{r1_bg}"/>
        <polygon points="-12,9 302,9 295,30 -18,30" fill="{theme.card_bg}"/>
        <polygon points="-12,9 -4,9 -10,30 -18,30" fill="{theme.accent}"/>
        {g_spec1}
        {g_spec2}
      </g>"""

    right_fg = "\n      ".join([
        f'<polygon points="878,414 892,370 1024,370 1024,414" fill="{theme.stage_dark}" stroke="{theme.stage_mid}" stroke-width="1.2"/>',
        f'<rect x="1020" y="370" width="4" height="44" fill="{theme.accent}"/>',
        build_slash_ticks(894, 377, 6, 5.5, 7.0, 3.0, theme.accent, 2.0),
        ge.text_g(theme.sync_label, 936, 384, 9.4, theme.ink_muted, "mono", tracking_em=0.05)[0],
        ge.text_g(sync_date.strftime("UTC %Y.%m.%d"), 1012, 404, 11.4, "#F7F8FC", "mono", tracking_em=0.03, align="right")[0],
    ])
    return left_fg, right_fg


def build_plate2_fg(ge: GlyphEngine, owner: str, theme: ThemeSpec, stats: dict[str, Any]) -> tuple[str, str]:
    raw_repos = [
        r for r in (stats.get("top_repos") or [])
        if str(r.get("name") or "").lower() != owner.lower()
    ][:4]
    while len(raw_repos) < 4:
        raw_repos.append({"name": "—", "stars": 0, "forks": 0, "pushed_at": "", "language": "—", "description": "", "topics": []})

    max_stars = max(1, max(int(r.get("stars") or 0) for r in raw_repos))
    mirrored = theme.plate2_side == "right"

    if not mirrored:
        hdr_x0, hdr_x1 = 28.0, 364.0
        parts: list[str] = [
            ge.text_g("FEATURED REPOSITORIES", hdr_x0, 31, 11.2, theme.ink_secondary, "mono", tracking_em=0.05)[0],
            ge.text_g("IMPACT", hdr_x1, 31, 11.2, theme.accent, "mono", tracking_em=0.05, align="right")[0],
            f'<rect x="28" y="39" width="272" height="2" fill="{theme.ink_primary}"/>',
            f'<rect x="300" y="39" width="64" height="2" fill="{theme.accent}"/>',
        ]
    else:
        hdr_x0, hdr_x1 = 686.0, 1012.0
        parts = [
            ge.text_g("FEATURED REPOSITORIES", hdr_x0, 31, 11.2, theme.ink_secondary, "mono", tracking_em=0.05)[0],
            ge.text_g("IMPACT", hdr_x1, 31, 11.2, theme.accent, "mono", tracking_em=0.05, align="right")[0],
            f'<rect x="686" y="39" width="262" height="2" fill="{theme.ink_primary}"/>',
            f'<rect x="948" y="39" width="64" height="2" fill="{theme.accent}"/>',
        ]

    row_ys = [52.0, 136.0, 220.0, 304.0]
    for idx, r in enumerate(raw_repos):
        y0 = row_ys[idx]
        is_top = idx == 0
        if not mirrored:
            x_left = 28.0
            x_right = min(364.0, (440.0 - (74.0 / 430.0) * (y0 + 60.0)) - 22.0)
        else:
            # Uniform vertical left axis clearing the bottom-most diagonal border (665.3 at y=362)
            x_left = 686.0
            x_right = 1012.0

        text_x = x_left + 13.0
        parts.append(f'<rect x="{x_left:.1f}" y="{y0:.1f}" width="4.5" height="58" fill="{theme.accent if is_top else theme.ink_primary}"/>')

        st_val = int(r.get("stars") or 0)
        fk_val = int(r.get("forks") or 0)
        st_str = fmt_compact(st_val)
        g_st, w_st = ge.text_g(
            st_str, x_right, y0 + 18.5, 23.0 if is_top else 20.5, theme.accent if is_top else theme.ink_primary, "bebas", align="right"
        )
        parts.append(g_st)
        star_cx = x_right - w_st - 8.5
        parts.append(star_poly(star_cx, y0 + 11.2, 5.4, 2.2, theme.accent if is_top else theme.ink_muted))
        metric_left_x = star_cx - 7.0

        if fk_val > 0:
            fk_str = fmt_compact(fk_val)
            fk_right = metric_left_x - 10.0
            g_fk, w_fk = ge.text_g(fk_str, fk_right, y0 + 18.0, 18.5, theme.ink_secondary, "bebas", align="right")
            parts.append(g_fk)
            fk_cx = fk_right - w_fk - 7.5
            parts.append(fork_icon(fk_cx, y0 + 11.2, theme.ink_muted))
            metric_left_x = fk_cx - 7.0

        name_max_w = max(84.0, (metric_left_x - 10.0) - text_x)
        raw_name = str(r.get("name") or "—").upper()
        g_name, _ = ge.text_g(
            raw_name,
            text_x,
            y0 + 19.0,
            27.5 if is_top else 22.8,
            theme.ink_primary,
            "bebas",
            tracking_em=0.025,
            max_w=name_max_w,
            min_condense=0.70,
        )
        parts.append(g_name)

        desc = " ".join(str(r.get("description") or "").split())
        if not desc or not ge.can_render_all(desc):
            if str(r.get("name") or "—") == "—":
                desc = "—"
            else:
                desc = "Public source repository"
        has_cjk = any(ord(ch) >= 0x2E80 for ch in desc)
        g_desc, _ = ge.text_g(
            desc,
            text_x,
            y0 + 35.8,
            10.8 if has_cjk else 9.6,
            theme.ink_secondary,
            "mono",
            tracking_em=0.02 if has_cjk else 0.01,
            max_w=max(90.0, x_right - text_x),
            min_condense=0.84,
        )
        parts.append(g_desc)

        lang = str(r.get("language") or "CODE").upper()
        pushed = (str(r.get("pushed_at") or ""))[:7].replace("-", ".") or "—"
        meta_str = f"{lang} · {pushed}"
        g_meta, w_meta = ge.text_g(meta_str, text_x, y0 + 52.0, 9.6, theme.ink_muted, "mono", tracking_em=0.02, max_w=138.0)
        parts.append(g_meta)

        bar_x0 = text_x + w_meta + 10.0
        bar_w = max(36.0, x_right - bar_x0)
        ratio = (math.log1p(st_val) / math.log1p(max_stars)) if st_val > 0 else 0.08
        fill_w = max(8.0, round(bar_w * ratio, 1))
        parts.append(f'<rect x="{bar_x0:.1f}" y="{y0 + 46.5:.1f}" width="{bar_w:.1f}" height="4.4" fill="{theme.card_alt}"/>')
        parts.append(
            f'<rect x="{bar_x0:.1f}" y="{y0 + 46.5:.1f}" width="{fill_w:.1f}" height="4.4" fill="{theme.accent if is_top else theme.ink_primary}"/>'
        )

    pushed_months = [
        str(r.get("pushed_at") or "")[:7].replace("-", ".")
        for r in raw_repos
        if str(r.get("name") or "—") != "—" and str(r.get("pushed_at") or "")[:7]
    ]
    latest_ym = max(pushed_months) if pushed_months else ""
    portfolio_line = (
        f"GITHUB.COM/{owner.upper()}  //  UPDATED {latest_ym}"
        if latest_ym
        else f"GITHUB.COM/{owner.upper()}  //  PUBLIC REPOSITORIES"
    )

    foot_x, foot_w = (686.0, 326.0) if mirrored else (28.0, 312.0)
    parts.append(f'<rect x="{foot_x:.1f}" y="388" width="{foot_w:.0f}" height="1.5" fill="{theme.ink_primary}"/>')
    parts.append(
        ge.text_g(portfolio_line, foot_x, 407, 10.0, theme.ink_secondary, "mono", tracking_em=0.02, max_w=foot_w, min_condense=0.80)[0]
    )

    if not mirrored:
        spine = f"""
      <rect x="992" y="0" width="48" height="430" fill="{theme.stage_dark}"/>
      <rect x="992" y="0" width="2.5" height="430" fill="{theme.accent}"/>
      <g transform="translate(1020 402) rotate(-90)">
        {ge.text_g("SOURCE ARCHITECTURE  //  SELECTED WORKS", 0, 0, 10.8, theme.ink_muted, "mono", tracking_em=0.08)[0]}
      </g>
      {build_slash_ticks(1002, 24, 4, 6.0, 8.0, 3.0, theme.accent, 2.2)}"""
        return "\n      ".join(parts), spine
    else:
        spine = f"""
      <rect x="0" y="0" width="48" height="430" fill="{theme.stage_dark}"/>
      <rect x="45.5" y="0" width="2.5" height="430" fill="{theme.accent}"/>
      <g transform="translate(28 402) rotate(-90)">
        {ge.text_g("SOURCE ARCHITECTURE  //  SELECTED WORKS", 0, 0, 10.8, theme.ink_muted, "mono", tracking_em=0.08)[0]}
      </g>
      {build_slash_ticks(10, 24, 4, 6.0, 8.0, 3.0, theme.accent, 2.2)}"""
        return spine, "\n      ".join(parts)


def build_plate3_fg(ge: GlyphEngine, theme: ThemeSpec, stats: dict[str, Any]) -> tuple[str, str]:
    raw_langs = list(stats.get("languages") or [])[:5]
    total_w_bytes = sum(int(v) for _, v in raw_langs) or 1
    norm_langs = [(str(k).upper(), (int(v) * 100.0) / total_w_bytes) for k, v in raw_langs]
    while len(norm_langs) < 5:
        norm_langs.append(("—", 0.0))

    max_pct = max(1.0, max(p for _, p in norm_langs))
    bay_w = 172.0
    lx0 = 22.0

    l_parts = [
        ge.text_g("LANGUAGE SPECTRUM", lx0, 31, 10.8, theme.ink_primary, "mono", tracking_em=0.04, max_w=bay_w)[0],
    ]
    seg_cols = [theme.accent, theme.ink_primary, theme.accent_alt, theme.ink_muted, theme.card_alt]
    cur_x = lx0
    for i, (_, pct) in enumerate(norm_langs):
        sw = round(bay_w * (pct / 100.0), 1) if i < len(norm_langs) - 1 else round(lx0 + bay_w - cur_x, 1)
        if sw > 1.5:
            gap = 1.6 if i < len(norm_langs) - 1 else 0.0
            l_parts.append(
                f'<rect x="{cur_x:.1f}" y="40" width="{max(1.0, sw - gap):.1f}" height="11" fill="{seg_cols[i]}"/>'
            )
        cur_x += sw

    for idx, (lname, pct) in enumerate(norm_langs):
        ry = 92.0 + idx * 60.0
        pct_s = f"{pct:.1f}%" if pct < 10.0 else f"{round(pct):.0f}%"
        g_p, wp = ge.text_g(pct_s, lx0 + bay_w, ry, 20.0, theme.accent if idx == 0 else theme.ink_primary, "bebas", align="right")
        sw_stroke = f' stroke="{theme.ink_primary}" stroke-width="1"' if idx == 4 else ""
        swatch = f'<rect x="{lx0:.1f}" y="{ry - 13.0:.1f}" width="7.5" height="7.5" fill="{seg_cols[idx]}"{sw_stroke}/>'
        g_n, _ = ge.text_g(lname, lx0 + 13.0, ry, 19.5, theme.ink_primary, "bebas", tracking_em=0.03, max_w=bay_w - wp - 21.0)
        bar_fill = round(bay_w * (pct / max_pct), 1) if pct > 0 else 0.0
        l_parts.append(swatch + g_n + g_p)
        l_parts.append(f'<rect x="{lx0}" y="{ry + 7:.1f}" width="{bay_w}" height="6.2" fill="{theme.card_alt}"/>')
        if bar_fill > 0:
            l_parts.append(
                f'<rect x="{lx0}" y="{ry + 7:.1f}" width="{bar_fill:.1f}" height="6.2" fill="{theme.accent if idx == 0 else theme.ink_primary}"/>'
            )

    l_parts.append(f'<rect x="{lx0}" y="388" width="{bay_w}" height="1.5" fill="{theme.ink_primary}"/>')
    l_parts.append(ge.text_g("BYTE-WEIGHTED // SOURCE", lx0, 407, 10.2, theme.ink_secondary, "mono", tracking_em=0.02, max_w=bay_w)[0])

    rx0, rx1 = 846.0, 1018.0
    rw = rx1 - rx0
    tot_forks = int(stats.get("total_forks") or 0)
    own_cnt = int(stats.get("own_repos") or stats.get("repos") or 0)
    created_yr = str(stats.get("created_year") or "2020")[:4]

    # Orthogonal to Plate I (which already owns COMMITS // <1Y total>)
    metrics = [
        ("TOTAL STARS", fmt_num(int(stats.get("stars") or 0)), theme.accent),
        ("SOURCE REPOS", fmt_num(own_cnt), theme.ink_primary),
        ("TOTAL FORKS", fmt_num(tot_forks), theme.ink_primary),
        ("FOLLOWERS", fmt_num(int(stats.get("followers") or 0)), theme.ink_primary),
    ]
    r_parts = [
        ge.text_g("GLOBAL METRICS", rx0, 31, 10.8, theme.ink_primary, "mono", tracking_em=0.04)[0],
        build_slash_ticks(992, 22, 4, 5.5, 9.0, 3.0, theme.accent, 2.0),
        f'<rect x="{rx0}" y="40" width="122" height="11" fill="{theme.ink_primary}"/>',
        f'<rect x="{rx0 + 124}" y="40" width="48" height="11" fill="{theme.accent}"/>',
    ]
    for idx, (mlbl, mval, mcol) in enumerate(metrics):
        my = 72.0 + idx * 79.0
        r_parts.append(f'<rect x="{rx0}" y="{my:.1f}" width="{rw}" height="2" fill="{theme.accent if idx == 0 else theme.ink_primary}"/>')
        r_parts.append(ge.text_g(mlbl, rx0, my + 15.5, 10.2, theme.ink_secondary, "mono", tracking_em=0.03, max_w=rw)[0])
        r_parts.append(ge.text_g(mval, rx1, my + 62.0, 50.0, mcol, "bebas", tracking_em=0.01, align="right", max_w=rw)[0])

    r_parts.append(f'<rect x="{rx0}" y="388" width="{rw}" height="1.5" fill="{theme.ink_primary}"/>')
    r_parts.append(ge.text_g(f"SINCE {created_yr} // PUBLIC", rx1, 407, 10.2, theme.ink_secondary, "mono", tracking_em=0.02, align="right")[0])
    return "\n      ".join(l_parts), "\n      ".join(r_parts)


# ==================== Bespoke Constructivist Stage Geometry per Theme ====================

def build_theme_backgrounds(theme: ThemeSpec) -> tuple[str, str, str, str]:
    """Return (bg_p1_def_inner, bg_p2_inner, bg_p3_inner, p2_reticle_inner) tailored to each character."""
    cx2, cy2 = theme.reticle_xy

    # Focal halo on Plate I
    halo_p1 = f"""
      <g class="halo-p1">
        {star4_poly(668, 198, 178, 52, theme.accent)}
        <g transform="translate(668 198) rotate(45) translate(-668 -198)">
          {star4_poly(668, 198, 134, 38, theme.accent_alt)}
        </g>
        {star4_poly(668, 198, 106, 30, theme.stage_mid)}
        {star4_poly(820, 78, 22, 6, theme.stage_light)}
        <line x1="668" y1="12" x2="668" y2="404" stroke="{theme.card_alt}" stroke-width="1" opacity="0.24"/>
        <line x1="448" y1="198" x2="988" y2="198" stroke="{theme.card_alt}" stroke-width="1" opacity="0.24"/>
      </g>"""

    bg_p1 = f"""
      <rect width="1040" height="430" fill="{theme.card_bg}"/>
      <polygon points="0,0 356,0 228,136 0,104" fill="{theme.card_alt}"/>
      <polygon points="0,284 446,164 388,430 0,430" fill="{theme.card_alt}"/>
      <polygon points="0,334 434,202 418,248 0,418" fill="{theme.accent}"/>
      <polygon points="0,316 456,178 450,192 0,328" fill="{theme.ink_primary}"/>

      <polygon points="388,430 488,0 1040,0 1040,430" fill="{theme.stage_dark}"/>
      <polygon points="388,430 488,0 688,212" fill="{theme.stage_mid}"/>
      <polygon points="688,212 1040,0 1040,224" fill="{theme.stage_mid}"/>
      <polygon points="688,212 1040,224 892,430 562,430" fill="{theme.stage_dark}"/>
      <polygon points="385,430 485,0 490,0 390,430" fill="{theme.accent}"/>
      {halo_p1}"""

    # Plate II background (supports mirrored right-hand repository wall)
    if theme.plate2_side == "right":
        bg_p2 = f"""
      <rect width="1040" height="430" fill="{theme.stage_dark}"/>
      <polygon points="48,0 360,0 538,430 48,430" fill="{theme.stage_mid}"/>
      <polygon points="48,0 284,0 166,254" fill="{theme.stage_dark}"/>
      <g class="beam-p2">
        <polygon points="146,430 406,0 442,0 182,430" fill="{theme.accent}"/>
        <polygon points="190,430 450,0 464,0 204,430" fill="{theme.accent_alt}"/>
        {star4_poly(148, 86, 20, 5.5, theme.stage_light)}
      </g>

      <polygon points="600,0 1040,0 1040,430 674,430" fill="{theme.card_bg}"/>
      <polygon points="600,0 1040,0 1040,98 632,186" fill="{theme.card_alt}" opacity="0.55"/>
      <polygon points="658,336 1040,336 1040,430 674,430" fill="{theme.card_alt}" opacity="0.7"/>
      <polygon points="598,0 603,0 677,430 672,430" fill="{theme.accent}"/>"""
    else:
        bg_p2 = f"""
      <rect width="1040" height="430" fill="{theme.stage_dark}"/>
      <polygon points="440,0 756,0 578,430 366,430" fill="{theme.stage_mid}"/>
      <polygon points="756,0 1040,0 874,254" fill="{theme.stage_mid}"/>
      <g class="beam-p2">
        <polygon points="598,430 858,0 894,0 634,430" fill="{theme.accent}"/>
        <polygon points="638,430 898,0 908,0 648,430" fill="{theme.accent_alt}"/>
      </g>

      <polygon points="0,0 440,0 366,430 0,430" fill="{theme.card_bg}"/>
      <polygon points="0,0 440,0 408,186 0,98" fill="{theme.card_alt}" opacity="0.55"/>
      <polygon points="0,336 382,336 366,430 0,430" fill="{theme.card_alt}" opacity="0.7"/>
      <polygon points="437,0 442,0 368,430 363,430" fill="{theme.accent}"/>"""

    center_p3 = f"""
      <g class="mandorla-p3">
        <polygon points="292,0 332,0 748,430 708,430" fill="{theme.accent}" opacity="0.88"/>
        <polygon points="708,0 748,0 332,430 292,430" fill="{theme.accent_alt}" opacity="0.82"/>
        {star4_poly(520, 176, 138, 38, theme.stage_mid)}
        {star4_poly(312, 82, 20, 5.5, theme.stage_light)}
        {star4_poly(732, 314, 18, 5.0, theme.stage_light)}
      </g>"""

    bg_p3 = f"""
      <rect width="1040" height="430" fill="{theme.card_bg}"/>
      <polygon points="0,0 214,0 214,132 0,84" fill="{theme.card_alt}" opacity="0.55"/>
      <polygon points="0,342 214,296 214,430 0,430" fill="{theme.card_alt}" opacity="0.65"/>
      <polygon points="826,0 1040,0 1040,84 826,132" fill="{theme.card_alt}" opacity="0.55"/>
      <polygon points="826,296 1040,342 1040,430 826,430" fill="{theme.card_alt}" opacity="0.65"/>

      <rect x="214" y="0" width="612" height="430" fill="{theme.stage_dark}"/>
      <polygon points="214,430 326,0 520,215" fill="{theme.stage_mid}"/>
      <polygon points="826,430 714,0 520,215" fill="{theme.stage_mid}"/>
      <polygon points="326,0 520,0 520,215" fill="{theme.stage_dark}"/>
      <polygon points="714,0 520,0 520,215" fill="{theme.stage_dark}"/>
      <polygon points="214,430 520,215 826,430" fill="{theme.stage_mid}" opacity="0.55"/>
      {center_p3}
      <rect x="212" y="0" width="3.5" height="430" fill="{theme.accent}"/>
      <rect x="824.5" y="0" width="3.5" height="430" fill="{theme.accent}"/>"""

    reticle = f"""
      <line x1="{cx2:.1f}" y1="0" x2="{cx2:.1f}" y2="{cy2 + 96:.1f}" stroke="{theme.accent_alt}" stroke-width="1.2" opacity="0.55"/>
      <line x1="{cx2 - 96:.1f}" y1="{cy2:.1f}" x2="{cx2 + 96:.1f}" y2="{cy2:.1f}" stroke="{theme.accent_alt}" stroke-width="1.2" opacity="0.55"/>
      {star4_poly(cx2, cy2, 78, 22, "none", theme.accent_alt)}
      {star4_poly(cx2, cy2, 94, 27, "none", theme.accent)}"""

    return bg_p1, bg_p2, bg_p3, reticle


# ==================== Complete SVG Assembler ====================

def build_svg(
    owner: str,
    variant_id: str,
    stats: dict[str, Any],
    sync_date: dt.date,
    cfg: ProfileConfig,
    static_plate: int | None = None,
    cjk_font_path: str | None = None,
    char_dir_override: Path | None = None,
) -> str:
    theme = THEMES[variant_id]
    cdir = char_dir_override or (CHARS_DIR / variant_id)
    hdir = cdir / "holds"
    if not (hdir / "p1.webp").is_file():
        raise FileNotFoundError(f"Missing pre-baked character hold assets in {hdir}")

    ge = GlyphEngine(ATLAS_PATH, cjk_font_path=cjk_font_path)
    candidate_texts = [owner, str(stats.get("bio") or "")]
    if cfg.ribbons:
        candidate_texts.extend(cfg.ribbons)
    for r in stats.get("top_repos") or []:
        candidate_texts.append(str(r.get("description") or ""))
    ge.ensure_unicode_glyphs(candidate_texts)

    b64_hold = {
        "p1": base64.b64encode((hdir / "p1.webp").read_bytes()).decode("ascii"),
        "p2": base64.b64encode((hdir / "p2_body.webp").read_bytes()).decode("ascii"),
        "p3": base64.b64encode((hdir / "p3.webp").read_bytes()).decode("ascii"),
    }
    b64_crystal = base64.b64encode((hdir / "p2_crystal.webp").read_bytes()).decode("ascii")

    cel_dir = cdir / "cels"
    meta_path = cel_dir / "meta.json"
    cels_meta: dict[str, list[int]] = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    n_by_act: dict[int, int] = {}
    for v_idx in (1, 2, 3):
        v_files = sorted(cel_dir.glob(f"v{v_idx}_*.webp"))
        if v_files:
            expected_names = [f"v{v_idx}_{i:02d}.webp" for i in range(len(v_files))]
            actual_names = [p.name for p in v_files]
            if actual_names != expected_names:
                raise ValueError(f"Non-contiguous cel files for v{v_idx}: {actual_names}")
            if cels_meta:
                meta_keys = sorted(k for k in cels_meta if k.startswith(f"v{v_idx}_"))
                exp_keys = [f"v{v_idx}_{i:02d}" for i in range(len(v_files))]
                if meta_keys != exp_keys:
                    raise ValueError(f"cels/meta.json keys mismatch for v{v_idx}: {meta_keys} != {exp_keys}")
            n_by_act[v_idx] = len(v_files)
        else:
            n_by_act[v_idx] = N_PER_TRANS
    max_trans_cels = max(n_by_act.values())

    idles_dir = cdir / "idles"
    idles_meta = _load_idles_meta(cdir) if static_plate is None else None
    idle_boxes: dict[str, list[int]] = {}
    idle_keys: list[str] = []
    b64_idle: dict[str, str] = {}
    if idles_meta is not None:
        raw_boxes = idles_meta.get("boxes") or {}
        for ik, box in raw_boxes.items():
            p_idle = idles_dir / f"{ik}.webp"
            if not p_idle.is_file():
                continue
            idle_boxes[ik] = [int(v) for v in box]
            idle_keys.append(ik)
            b64_idle[ik] = base64.b64encode(p_idle.read_bytes()).decode("ascii")

    vid_keys: list[str] = []
    b64_vid: dict[str, str] = {}
    if static_plate is None:
        for v_idx in (1, 2, 3):
            for c_idx in range(n_by_act[v_idx]):
                vk = f"v{v_idx}_{c_idx:02d}"
                vid_keys.append(vk)
                b64_vid[vk] = base64.b64encode((cel_dir / f"{vk}.webp").read_bytes()).decode("ascii")

    # Keep the first two cuts at 84 ticks. Give the longer return up to four
    # ticks per cel, borrowing time from the Act III hold within the same cycle.
    if max_trans_cels >= 15:
        act_ticks = 300
        trans_ticks = 84
        t3_ticks = min(100, max(trans_ticks, 4 * n_by_act[3]))
    else:
        act_ticks = 240
        trans_ticks = round(max_trans_cels * 3.0)
        t3_ticks = trans_ticks
    total_ticks = 3 * act_ticks
    cycle_ms = round(total_ticks * 1000.0 / 60.0)
    t1_end, t2_end = act_ticks, 2 * act_ticks
    t1_base = t1_end - trans_ticks
    t2_base = t2_end - trans_ticks
    t3_base = total_ticks - t3_ticks

    s_hold = 0.44
    ty_hold = -20.56
    tx_p1, tx_p2, tx_p3 = theme.hold_tx
    hold_tx = {"p1": tx_p1, "p2": tx_p2, "p3": tx_p3}
    mirrored_p2 = theme.plate2_side == "right"

    p1_l, p1_r = build_plate1_fg(ge, owner, cfg, theme, stats, sync_date)
    p2_l, p2_r = build_plate2_fg(ge, owner, theme, stats)
    p3_l, p3_r = build_plate3_fg(ge, theme, stats)
    bg_p1, bg_p2, bg_p3, reticle_p2 = build_theme_backgrounds(theme)

    if static_plate is not None:
        active_pose = f"p{static_plate}"
        rules = [".bg-p1-top { display: none; }"]
        for k in ("p1", "p2", "p3"):
            if k != active_pose:
                rules.append(f".vis-{k} {{ display: none; }}")
        for vk in vid_keys:
            rules.append(f".vis-{vk} {{ display: none; }}")
        for s in (1, 2, 3):
            if s != static_plate:
                rules.append(f".p{s}-l, .p{s}-r, .bg-p{s} {{ display: none; }}")
        if static_plate != 2:
            rules.append(".p2-reticle, .p2-crystal { display: none; }")
        top_css = "\n    ".join(rules)
        boot_style_block = ""
    else:
        hold_vis_spans: dict[int, list[tuple[float, float]]] = {
            1: [(0.0, float(t1_base))],
            2: [(float(t1_end), float(t2_base))],
            3: [(float(t2_end), float(t3_base))],
        }
        n_idle_cycles = int(idles_meta.get("n_cycles", 1)) if idles_meta is not None else 1
        idle_sequences: dict[str, Any] = (idles_meta.get("sequences") or {}) if idles_meta is not None else {}
        all_vis_ranges: dict[str, list[tuple[float, float]]] = {}
        for k in (1, 2, 3):
            base_key = f"p{k}"
            seq = idle_sequences.get(str(k))
            if seq:
                act_ranges = _expand_hold_idle_ranges(hold_vis_spans[k], base_key, seq, n_idle_cycles)
            else:
                act_ranges = _expand_hold_idle_ranges(hold_vis_spans[k], base_key, [[base_key, 1]], 1)
            for fk_r, rngs in act_ranges.items():
                all_vis_ranges.setdefault(fk_r, []).extend(rngs)

        vis_kf_blocks = [
            f"    @keyframes vis_{k} {{ {_vis_step_from_ranges(all_vis_ranges.get(k, []), total_ticks)} }}"
            for k in ("p1", "p2", "p3")
        ]
        # Background wireframe star `.p2-reticle` emerges cleanly at the midpoint of `crystalP2`'s fade-in
        # (`t1_end - 4` = 296.0 ticks) and stays steadily visible across the entire Act II hold `[t1_end - 4, t2_base]`.
        vis_kf_blocks.append(
            f"    @keyframes vis_p2_hold {{ {build_vis_step([(float(t1_end - 4.0), float(t2_base))], total=total_ticks)} }}"
        )
        vis_cls_blocks = [
            f"    .vis-{k} {{ animation: vis_{k} {cycle_ms}ms steps(1, end) 0ms infinite; }}"
            for k in ("p1", "p2", "p3")
        ]
        for ik in idle_keys:
            vis_kf_blocks.append(
                f"    @keyframes vis_{ik} {{ {_vis_step_from_ranges(all_vis_ranges.get(ik, []), total_ticks)} }}"
            )
            vis_cls_blocks.append(
                f"    .vis-{ik} {{ animation: vis_{ik} {cycle_ms}ms steps(1, end) 0ms infinite; }}"
            )
        for v_idx, t_base, t_end in ((1, t1_base, t1_end), (2, t2_base, t2_end), (3, t3_base, total_ticks)):
            n_v = n_by_act[v_idx]
            dt_v = (t_end - t_base) / n_v
            for c_idx in range(n_v):
                vk = f"v{v_idx}_{c_idx:02d}"
                f0 = t_base + c_idx * dt_v
                f1 = t_base + (c_idx + 1) * dt_v
                vis_kf_blocks.append(f"    @keyframes vis_{vk} {{ {build_vis_step([(f0, f1)], total=total_ticks)} }}")
                vis_cls_blocks.append(f"    .vis-{vk} {{ animation: vis_{vk} {cycle_ms}ms steps(1, end) 0ms infinite; }}")

        vis_kfs = "\n".join(vis_kf_blocks)
        vis_clss = "\n".join(vis_cls_blocks)
        hide_all_vids = ", ".join(f".vis-{vk}" for vk in vid_keys)
        hidden_vis_parts = [".vis-p2", ".vis-p3", ".p2-reticle"]
        if hide_all_vids:
            hidden_vis_parts.append(hide_all_vids)
        hidden_vis_parts.extend(f".vis-{ik}" for ik in idle_keys)
        hidden_vis_sel = ", ".join(hidden_vis_parts)

        p2_l_enter = -20.0 if mirrored_p2 else -24.0
        p2_r_enter = 24.0 if mirrored_p2 else 20.0
        p2_in = max(t1_base + 41, t1_end - 8)
        p3_in = max(t2_base + 41, t2_end - 8)
        # Scale the wipe and halo with the turn. Reserve 19 ticks for both
        # panels to settle before the first Act I hold at the loop boundary.
        return_scale = t3_ticks / trans_ticks
        wipe_p1_start = t3_base + round(10 * return_scale)
        wipe_p1_end = wipe_p1_start + round(t3_ticks * 0.68)
        halo_p1_in = t3_base + round(14 * return_scale)
        p1_reopen = total_ticks - 19
        wipe_span = round(trans_ticks * 0.68)
        beam_dx0 = 48.0 if mirrored_p2 else -48.0
        crystal_dx0 = -326.0 if mirrored_p2 else -26.0
        crystal_dy0 = 174.0 if mirrored_p2 else -14.0

        wipe_p2_dir = "ltr" if mirrored_p2 else "rtl"
        wipe_p2_hold = (t1_base + 10, t1_base + 56, 0.52) if mirrored_p2 else None
        wipe_p2_start = t1_base if mirrored_p2 else (t1_base + 2)
        wipe_p2_end = (t1_base + 76) if mirrored_p2 else (t1_base + 77)
        bg_p2_rest_clip = (
            "polygon(-28% 0%, -28% 0%, -16% 100%, -16% 100%)"
            if wipe_p2_dir == "ltr"
            else "polygon(118% 0%, 130% 0%, 118% 100%, 106% 100%)"
        )

        # Top <style> holds ONLY @keyframes + static Plate I resting state (zero `animation:` rules!),
        # so progressive XML network streaming renders a crisp static Plate I while downloading and never starts
        # staggered per-node animation clocks.
        top_css = f"""
{vis_kfs}

    @keyframes wipeP2    {{ {build_wipe_keyframes(wipe_p2_start, wipe_p2_end, total=total_ticks, curve="smoothstep", direction=wipe_p2_dir, hold_stage=wipe_p2_hold)} }}
    @keyframes wipeP3    {{ {build_wipe_keyframes(t2_base + 10, t2_base + 10 + wipe_span, total=total_ticks, curve="smoothstep")} }}
    @keyframes wipeP1Top {{ {build_wipe_keyframes(wipe_p1_start, wipe_p1_end, total=total_ticks, curve="smoothstep")} }}

    @keyframes haloP1     {{ {build_bg_parallax_kf(None, -48.0, start_at_rest=True, reopen_f=halo_p1_in, total=total_ticks)} }}
    @keyframes beamP2     {{ {build_bg_parallax_kf(t1_base + 18, beam_dx0, total=total_ticks)} }}
    @keyframes mandorlaP3 {{ {build_bg_parallax_kf(t2_base + 14, 52.0, total=total_ticks)} }}
    @keyframes crystalP2  {{ {build_p2_crystal_kf(total=total_ticks, mirrored=mirrored_p2, enter_f=float(t1_end - 7.0), exit_f=float(t2_base), chase_start_f=float(t1_base) if mirrored_p2 else None)} }}

    @keyframes p1L {{ {build_panel_slide_kf(None, t1_base - 8, -24.0, start_visible=True, reopen_f=p1_reopen, total=total_ticks)} }}
    @keyframes p1R {{ {build_panel_slide_kf(None, t1_base - 8, 24.0, start_visible=True, reopen_f=p1_reopen + 2, total=total_ticks)} }}
    @keyframes p2L {{ {build_panel_slide_kf(p2_in, t2_base - 8, p2_l_enter, total=total_ticks)} }}
    @keyframes p2R {{ {build_panel_slide_kf(p2_in + 2, t2_base - 8, p2_r_enter, total=total_ticks)} }}
    @keyframes p3L {{ {build_panel_slide_kf(p3_in, t3_base - 8, -22.0, total=total_ticks)} }}
    @keyframes p3R {{ {build_panel_slide_kf(p3_in + 2, t3_base - 8, 22.0, total=total_ticks)} }}

    .vis-p1 {{ visibility: visible; }}
    {hidden_vis_sel} {{ visibility: hidden; }}
    .bg-p2 {{ clip-path: {bg_p2_rest_clip}; }}
    .bg-p3, .bg-p1-top {{ clip-path: polygon(118% 0%, 130% 0%, 118% 100%, 106% 100%); }}
    .p1-l, .p1-r {{ opacity: 1; transform: translateX(0px); }}
    .p2-l {{ opacity: 0; transform: translateX({p2_l_enter:.2f}px); }}
    .p2-r {{ opacity: 0; transform: translateX({p2_r_enter:.2f}px); }}
    .p3-l {{ opacity: 0; transform: translateX(-22.00px); }}
    .p3-r {{ opacity: 0; transform: translateX(22.00px); }}
    .p2-crystal {{ opacity: 0; transform: translate({crystal_dx0:.2f}px, {crystal_dy0:.2f}px); }}
    .beam-p2 {{ transform: translateX({beam_dx0:.2f}px); }}
    .mandorla-p3 {{ transform: translateX(52.00px); }}
"""

        # EOF <style> sits right before </svg> after every animated DOM element is parsed,
        # booting all 77 CSS animations in a single atomic style-recalc tick (SKEW = 0.00ms).
        boot_style_block = f"""
  <style>
{vis_clss}

    .p2-reticle  {{ animation: vis_p2_hold {cycle_ms}ms steps(1, end) 0ms infinite; }}
    .p2-crystal  {{ animation: crystalP2  {cycle_ms}ms linear        0ms infinite; }}

    .halo-p1     {{ animation: haloP1     {cycle_ms}ms linear        0ms infinite; }}
    .beam-p2     {{ animation: beamP2     {cycle_ms}ms linear        0ms infinite; }}
    .mandorla-p3 {{ animation: mandorlaP3 {cycle_ms}ms linear        0ms infinite; }}

    .bg-p2     {{ animation: wipeP2    {cycle_ms}ms linear 0ms infinite; }}
    .bg-p3     {{ animation: wipeP3    {cycle_ms}ms linear 0ms infinite; }}
    .bg-p1-top {{ animation: wipeP1Top {cycle_ms}ms linear 0ms infinite; }}

    .p1-l {{ animation: p1L {cycle_ms}ms linear 0ms infinite; }}
    .p1-r {{ animation: p1R {cycle_ms}ms linear 0ms infinite; }}
    .p2-l {{ animation: p2L {cycle_ms}ms linear 0ms infinite; }}
    .p2-r {{ animation: p2R {cycle_ms}ms linear 0ms infinite; }}
    .p3-l {{ animation: p3L {cycle_ms}ms linear 0ms infinite; }}
    .p3-r {{ animation: p3R {cycle_ms}ms linear 0ms infinite; }}

    @media (prefers-reduced-motion: reduce) {{
      .vis-p1, .p1-l, .p1-r, .halo-p1 {{ animation: none !important; opacity: 1 !important; transform: none !important; }}
      {hidden_vis_sel}, .p2-crystal,
      .bg-p2, .bg-p3, .bg-p1-top, .p2-l, .p2-r, .p3-l, .p3-r {{ display: none !important; }}
    }}
  </style>"""

    defs_list = [
        f'<image id="cel_{k}" width="1536" height="1024" href="data:image/webp;base64,{b64_hold[k]}"/>'
        for k in ("p1", "p2", "p3")
    ]
    defs_list.append(
        f'<image id="cel_p2_crystal" width="1536" height="1024" href="data:image/webp;base64,{b64_crystal}"/>'
    )
    for vk in vid_keys:
        if vk in cels_meta:
            bx, by, bw, bh = cels_meta[vk]
            defs_list.append(
                f'<image id="cel_{vk}" x="{bx}" y="{by}" width="{bw}" height="{bh}" href="data:image/webp;base64,{b64_vid[vk]}"/>'
            )
        else:
            defs_list.append(f'<image id="cel_{vk}" width="1560" height="645" href="data:image/webp;base64,{b64_vid[vk]}"/>')
    for ik in idle_keys:
        bx, by, bw, bh = idle_boxes[ik]
        defs_list.append(
            f'<image id="cel_{ik}" x="{bx}" y="{by}" width="{bw}" height="{bh}" href="data:image/webp;base64,{b64_idle[ik]}"/>'
        )
    imgs_defs = "\n    ".join(defs_list)

    hold_stage = "\n      ".join(
        f'<g class="vis-{k}" transform="translate({hold_tx[k]:.2f} {ty_hold:.2f}) scale({s_hold:.4f})"><use href="#cel_{k}"/></g>'
        for k in ("p1", "p2", "p3")
    )
    idle_stage = "\n      ".join(
        f'<g class="vis-{ik}"><use href="#cel_{ik}"/></g>' for ik in idle_keys
    )
    vid_stage = "\n      ".join(
        (f'<g class="vis-{vk}"><use href="#cel_{vk}"/></g>' if vk in cels_meta else f'<g class="vis-{vk}" transform="scale(0.666667)"><use href="#cel_{vk}"/></g>')
        for vk in vid_keys
    )
    crystal_stage = (
        f'<g class="p2-crystal"><g transform="translate({hold_tx["p2"]:.2f} {ty_hold:.2f}) scale({s_hold:.4f})">'
        f'<use href="#cel_p2_crystal"/></g></g>'
    )

    safe_owner = owner.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1040 430" width="1040" height="430" role="img" aria-labelledby="cvTitle cvDesc">
  <title id="cvTitle">{safe_owner} // GitHub Profile</title>
  <desc id="cvDesc">GitHub profile overview for {safe_owner}: 1-year contribution activity, featured source repositories, language spectrum, and global repository metrics.</desc>
  <style>{top_css}
  </style>
  <defs>
    <clipPath id="stageClip"><rect width="1040" height="430"/></clipPath>
    <g id="bgP1Def">{bg_p1}
    </g>
    {imgs_defs}
  </defs>

  <g clip-path="url(#stageClip)">
    <g class="bg-p1"><use href="#bgP1Def"/></g>
    <g class="bg-p2">{bg_p2}
    </g>
    <g class="bg-p3">{bg_p3}
    </g>
    <g class="bg-p1-top"><use href="#bgP1Def"/></g>

    <g class="p2-reticle">{reticle_p2}
    </g>

    {hold_stage}
    {idle_stage}
    {vid_stage}
    {crystal_stage}

    <g class="p1-l">{p1_l}</g>
    <g class="p1-r">{p1_r}</g>

    <g class="p2-l">{p2_l}</g>
    <g class="p2-r">{p2_r}</g>

    <g class="p3-l">{p3_l}</g>
    <g class="p3-r">{p3_r}</g>
  </g>{boot_style_block}
</svg>
"""
    ET.fromstring(svg)
    return svg


# ==================== Tier-B 3-Act Animated 680x180 Forum Signature (<=700x220, SVG Vector + Follow-Cam Cels) ====================

def _signature_theme_vars(theme: ThemeSpec) -> tuple[str, str]:
    """Return (light_css_vars, dark_css_vars) for the 680x180 signature card surface & typography."""
    if theme.card_bg == "#0C0E14":
        dark_vars = (
            f"--sc-bg:{theme.card_bg};--sc-alt:{theme.card_alt};--sc-ink1:{theme.ink_primary};"
            f"--sc-ink2:{theme.ink_secondary};--sc-muted:{theme.ink_muted};--sc-lv1:#323D59;"
            f"--sc-strip-bg:{theme.card_alt};--sc-strip-fg:{theme.ink_primary};"
            f"--sc-streak-fg:{theme.ink_secondary};--sc-border:rgba(86,136,232,0.38);"
        )
        light_vars = (
            f"--sc-bg:#F4F6FB;--sc-alt:#DFE5F2;--sc-ink1:#0E1320;--sc-ink2:#2B354D;"
            f"--sc-muted:#73809C;--sc-lv1:#8B97B3;--sc-strip-bg:#0E1320;--sc-strip-fg:#F4F6FB;"
            f"--sc-streak-fg:#DFE5F2;--sc-border:rgba(14,19,32,0.34);"
        )
        return light_vars, dark_vars

    light_vars = (
        f"--sc-bg:{theme.card_bg};--sc-alt:{theme.card_alt};--sc-ink1:{theme.ink_primary};"
        f"--sc-ink2:{theme.ink_secondary};--sc-muted:{theme.ink_muted};--sc-lv1:{theme.ink_muted};"
        f"--sc-strip-bg:{theme.ink_primary};--sc-strip-fg:{theme.card_bg};"
        f"--sc-streak-fg:{theme.card_alt};--sc-border:rgba(17,16,36,0.36);"
    )
    dark_vars = (
        f"--sc-bg:#121124;--sc-alt:#211E42;--sc-ink1:#F4F2FF;--sc-ink2:#C6C0EC;"
        f"--sc-muted:#7C75AE;--sc-lv1:#4A437E;--sc-strip-bg:#24204A;--sc-strip-fg:#F4F2FF;"
        f"--sc-streak-fg:#C6C0EC;--sc-border:rgba(177,102,255,0.40);"
    )
    return light_vars, dark_vars


def build_signature_svg(
    owner: str,
    variant_id: str,
    stats: dict[str, Any],
    sync_date: dt.date,
    cfg: ProfileConfig,
    pose_override: int | None = None,
    signature_theme: str = "auto",
    cjk_font_path: str | None = None,
    char_dir_override: Path | None = None,
) -> str:
    """Build a 680x180 3-act 2.5D Pop-Out animated Constructivist GitHub signature SVG (auto/light/dark card theme)."""
    if signature_theme not in ("auto", "light", "dark"):
        raise ValueError(f"signature_theme must be 'auto', 'light', or 'dark', got {signature_theme!r}")
    theme = THEMES[variant_id]
    cdir = char_dir_override or (CHARS_DIR / variant_id)
    hdir = cdir / "holds"
    sig_dir = cdir / "sig_cels"
    if not (hdir / "p1.webp").is_file():
        raise FileNotFoundError(f"Missing pre-baked character hold assets in {hdir}")

    ge = GlyphEngine(ATLAS_PATH, cjk_font_path=cjk_font_path)
    candidate_texts = [owner, str(stats.get("bio") or "")]
    if cfg.ribbons:
        candidate_texts.extend(cfg.ribbons)
    for r in stats.get("top_repos") or []:
        candidate_texts.append(str(r.get("description") or ""))
    ge.ensure_unicode_glyphs(candidate_texts)

    light_vars, dark_vars = _signature_theme_vars(theme)
    if signature_theme == "light":
        theme_css = f"    svg {{ {light_vars} }}"
    elif signature_theme == "dark":
        theme_css = f"    svg {{ {dark_vars} }}"
    else:
        theme_css = (
            f"    svg {{ {light_vars} }}\n"
            f"    @media (prefers-color-scheme: dark) {{ svg {{ {dark_vars} }} }}"
        )

    c_bg = "var(--sc-bg)"
    c_alt = "var(--sc-alt)"
    c_ink1 = "var(--sc-ink1)"
    c_ink2 = "var(--sc-ink2)"
    c_muted = "var(--sc-muted)"
    c_lv1 = "var(--sc-lv1)"
    c_strip_bg = "var(--sc-strip-bg)"
    c_strip_fg = "var(--sc-strip-fg)"
    c_streak_fg = "var(--sc-streak-fg)"
    c_border = "var(--sc-border)"

    # 2.5D Pop-Out Card Geometry:
    # Outer SVG viewport is 680x180 (transparent sky y=0..18 & right margin x=672..680);
    # Card frame occupies x=1.5..672.0, y=18.0..178.5 (670.5 x 160.5); left telemetry spans full standard width
    # x=18..422 (ribbons ..442), letting the top-layer character naturally overlap across the frame & edge!

    # 1. Persistent Top Header: Wordmark & 2 Domain Ribbons (y = 23.5..54.2 — top & bottom aligned!)
    rib1, rib2 = derive_ribbons(cfg, stats, ge)
    if cfg.wordmark_svg_content:
        wm_raw = cfg.wordmark_svg_content
        for tok, val in {
            "{{PRIMARY}}": c_ink1,
            "{{SECONDARY}}": c_ink2,
            "{{ACCENT}}": theme.accent,
            "{{ACCENT_ALT}}": theme.accent_alt,
            "{{CARD_BG}}": c_bg,
            "{{MUTED}}": c_muted,
        }.items():
            wm_raw = wm_raw.replace(tok, val)
        # DsssΛc peak (-94) * 0.325 = -30.55 -> 54.0 - 30.55 = 23.45 (flush with Ribbon 1 top y=23.5 & 5.45px clear of y=18 roof!)
        wm_block = f'<g transform="translate(18.0 54.0) scale(0.325)">{wm_raw}</g>'
        rib_x0 = 156.0
    else:
        sz_wm = 34.0 if len(owner) <= 10 else (27.0 if len(owner) <= 16 else 22.0)
        g_wm, w_wm = ge.text_g(owner, 18.0, 53.0, sz_wm, c_ink1, "archivo", tracking_em=-0.02, max_w=136.0)
        bar_h = max(24.0, sz_wm * 0.74)
        wm_block = g_wm + f'<rect x="{18.0 + w_wm + 4.0:.1f}" y="{53.5 - bar_h:.1f}" width="4.8" height="{bar_h:.1f}" fill="{theme.accent}"/>'
        rib_x0 = max(154.0, min(176.0, 18.0 + w_wm + 18.0))

    rib_x1 = 442.0
    rib_w = rib_x1 - rib_x0
    g_r1, _ = ge.text_g(rib1, rib_x0 + 8.0, 34.8, 11.2, c_strip_fg, "bebas", tracking_em=0.06, max_w=rib_w - 14.0)
    g_r2, _ = ge.text_g(rib2, rib_x0 + 9.5, 51.0, 10.8, c_ink1, "bebas", tracking_em=0.06, max_w=rib_w - 18.0)
    top_row = f"""
      {wm_block}
      <polygon points="{rib_x0:.1f},23.5 {rib_x1:.1f},23.5 {rib_x1 - 4.5:.1f},38.0 {rib_x0 - 4.5:.1f},38.0" fill="{c_strip_bg}"/>
      <polygon points="{rib_x0 - 3.5:.1f},40.0 {rib_x1 - 6.5:.1f},40.0 {rib_x1 - 11.0:.1f},54.2 {rib_x0 - 8.0:.1f},54.2" fill="{c_alt}"/>
      <polygon points="{rib_x0 - 3.5:.1f},40.0 {rib_x0 + 1.0:.1f},40.0 {rib_x0 - 3.5:.1f},54.2 {rib_x0 - 8.0:.1f},54.2" fill="{theme.accent}"/>
      {g_r1}
      {g_r2}"""

    # 2. Persistent Bottom Footer: Full Standard Width x = 18..422 (y = 153..170)
    footer_bar = "\n      ".join([
        f'<rect x="18.0" y="153.0" width="404.0" height="1.2" fill="{c_ink1}"/>',
        ge.text_g(f"GITHUB.COM/{owner.upper()}", 18.0, 167.5, 9.0, c_ink2, "mono", tracking_em=0.03, max_w=220.0)[0],
        ge.text_g(sync_date.strftime("DAILY SYNC · UTC %Y.%m.%d"), 422.0, 167.5, 8.6, c_muted, "mono", tracking_em=0.025, align="right")[0],
    ])

    # 3A. Drawer 1 (Act I): Full-Width 53x7 Contribution Heat-Wall & Cadence Strip (x = 18..422, y = 60..141)
    grid, matrix_label, c1_s, c2_s, c3_s = build_1y_cadence(stats, sync_date)
    mx0, my0 = 18.0, 73.6
    cw, ch, gx, gy = 6.1, 4.7, 1.55, 1.2
    total_mw = len(grid) * cw + (len(grid) - 1) * gx
    matrix_h = 7 * ch + 6 * gy

    d1_parts = [
        ge.text_g(matrix_label, mx0, 67.2, 9.4, c_ink1, "mono", tracking_em=0.035)[0],
        ge.text_g("1Y CADENCE", mx0 + total_mw, 67.2, 8.8, c_muted, "mono", tracking_em=0.03, align="right")[0],
        f'<rect x="{mx0 - 3.0:.1f}" y="{my0 - 3.0:.1f}" width="{total_mw + 6.0:.1f}" height="{matrix_h + 6.0:.1f}" '
        f'fill="{c_bg}" stroke="{c_ink1}" stroke-width="1.2"/>',
    ]
    lvl_fills = {0: c_muted, 1: c_lv1, 2: theme.accent_alt, 3: c_ink1, 4: theme.accent}
    lvl_cmds: dict[int, list[str]] = {0: [], 1: [], 2: [], 3: [], 4: []}
    for c_idx, col in enumerate(grid):
        cx = mx0 + c_idx * (cw + gx)
        for r_idx, lv in enumerate(col):
            cy = my0 + r_idx * (ch + gy)
            if lv < 0:
                continue
            if lv == 0:
                lvl_cmds[0].append(f"M{cx + 2.0:.1f} {cy + 1.4:.1f}h2v2h-2z")
            else:
                lvl_cmds[lv].append(f"M{cx:.1f} {cy:.1f}h{cw:.1f}v{ch:.1f}h-{cw:.1f}z")
    for lv, cmds in lvl_cmds.items():
        if cmds:
            d1_parts.append(f'<path fill="{lvl_fills[lv]}" d="{"".join(cmds)}"/>')

    bar_y = 121.0
    amy_w = 92.0
    amy_x = mx0 + total_mw + 3.0 - amy_w
    d1_parts.extend([
        f'<rect x="{mx0 - 3.0:.1f}" y="{bar_y:.1f}" width="{total_mw + 6.0:.1f}" height="18.2" fill="{c_strip_bg}"/>',
        ge.text_g(c1_s, mx0 + 3.5, bar_y + 12.6, 9.0, c_strip_fg, "mono", tracking_em=0.02, max_w=124.0)[0],
        ge.text_g(c2_s, mx0 + 138.0, bar_y + 12.6, 9.0, c_streak_fg, "mono", tracking_em=0.02, max_w=132.0)[0],
        f'<rect x="{amy_x:.1f}" y="{bar_y:.1f}" width="{amy_w:.1f}" height="18.2" fill="{theme.accent}"/>',
        ge.centered_box_text(c3_s, amy_x + amy_w / 2.0, bar_y + 9.1, 9.2, "#F7F8FC", "mono", tracking_em=0.02),
    ])
    drawer1_fg = "\n      ".join(d1_parts)

    # 3B. Drawer 2 (Act II): Full-Width Top 2 Featured Source Repositories (x = 18..422, y = 60..147)
    raw_repos = [
        r for r in (stats.get("top_repos") or [])
        if str(r.get("name") or "").lower() != owner.lower()
    ][:2]
    while len(raw_repos) < 2:
        raw_repos.append({"name": "—", "stars": 0, "forks": 0, "pushed_at": "", "language": "—", "description": ""})
    max_stars = max(1, max(int(r.get("stars") or 0) for r in raw_repos))

    d2_parts = [
        ge.text_g("FEATURED REPOSITORIES", 18.0, 66.8, 9.2, c_ink2, "mono", tracking_em=0.045)[0],
        ge.text_g("IMPACT", 422.0, 66.8, 9.2, theme.accent, "mono", tracking_em=0.045, align="right")[0],
        f'<rect x="18" y="70.5" width="354" height="1.4" fill="{c_ink1}"/>',
        f'<rect x="372" y="70.5" width="50" height="1.4" fill="{theme.accent}"/>',
    ]
    for idx, r in enumerate(raw_repos):
        y0 = 76.2 + idx * 36.0
        is_top = idx == 0
        tx, rx = 26.8, 422.0
        d2_parts.append(f'<rect x="18.0" y="{y0:.1f}" width="3.6" height="31.0" fill="{theme.accent if is_top else c_ink1}"/>')

        st_val = int(r.get("stars") or 0)
        fk_val = int(r.get("forks") or 0)
        g_st, w_st = ge.text_g(
            fmt_compact(st_val), rx, y0 + 11.8, 15.2 if is_top else 14.2, theme.accent if is_top else c_ink1, "bebas", align="right"
        )
        d2_parts.append(g_st)
        st_cx = rx - w_st - 6.6
        d2_parts.append(star_poly(st_cx, y0 + 7.0, 4.1, 1.6, theme.accent if is_top else c_muted))
        m_left = st_cx - 5.4

        if fk_val > 0:
            fk_r = m_left - 7.2
            g_fk, w_fk = ge.text_g(fmt_compact(fk_val), fk_r, y0 + 11.6, 13.4, c_ink2, "bebas", align="right")
            d2_parts.append(g_fk)
            fk_cx = fk_r - w_fk - 5.6
            d2_parts.append(f'<g transform="translate({fk_cx:.1f} {y0 + 7.0:.1f}) scale(0.76) translate({-fk_cx:.1f} {-(y0 + 7.0):.1f})">{fork_icon(fk_cx, y0 + 7.0, c_muted)}</g>')
            m_left = fk_cx - 5.4

        lang = str(r.get("language") or "CODE").upper()
        pushed = (str(r.get("pushed_at") or ""))[:7].replace("-", ".") or "—"
        meta_tag = f"{lang} · {pushed}"
        g_mt, w_mt = ge.text_g(meta_tag, m_left - 8.5, y0 + 10.8, 8.0, c_muted, "mono", tracking_em=0.015, align="right", max_w=110.0)
        d2_parts.append(g_mt)
        title_max_w = max(92.0, (m_left - 8.5 - w_mt - 9.5) - tx)

        raw_name = str(r.get("name") or "—").upper()
        d2_parts.append(
            ge.text_g(
                raw_name, tx, y0 + 12.2, 15.8 if is_top else 14.8, c_ink1, "bebas",
                tracking_em=0.025, max_w=title_max_w, min_condense=0.72,
            )[0]
        )

        desc = " ".join(str(r.get("description") or "").split())
        if not desc or not ge.can_render_all(desc):
            desc = "—" if str(r.get("name") or "—") == "—" else "Public source repository"
        has_cjk = any(ord(ch) >= 0x2E80 for ch in desc)
        d2_parts.append(
            ge.text_g(
                desc, tx, y0 + 23.0, 9.0 if has_cjk else 8.3, c_ink2, "mono",
                tracking_em=0.015 if has_cjk else 0.01, max_w=rx - tx, min_condense=0.84,
            )[0]
        )

        bar_w = rx - tx
        ratio = (math.log1p(st_val) / math.log1p(max_stars)) if st_val > 0 else 0.08
        fill_w = max(8.0, round(bar_w * ratio, 1))
        d2_parts.append(f'<rect x="{tx:.1f}" y="{y0 + 27.8:.1f}" width="{bar_w:.1f}" height="3.0" fill="{c_alt}"/>')
        d2_parts.append(
            f'<rect x="{tx:.1f}" y="{y0 + 27.8:.1f}" width="{fill_w:.1f}" height="3.0" fill="{theme.accent if is_top else c_ink1}"/>'
        )
    drawer2_fg = "\n      ".join(d2_parts)

    # 3C. Drawer 3 (Act III): Full-Width Language Spectrum (x=18..218) + 2x2 Global Metrics (x=238..422)
    raw_langs = list(stats.get("languages") or [])[:4]
    total_w_bytes = sum(int(v) for _, v in raw_langs) or 1
    norm_langs = [(str(k).upper(), (int(v) * 100.0) / total_w_bytes) for k, v in raw_langs]
    while len(norm_langs) < 4:
        norm_langs.append(("—", 0.0))
    max_pct = max(1.0, max(p for _, p in norm_langs))

    lx0, bay_w = 18.0, 200.0
    seg_cols = [theme.accent, c_ink1, theme.accent_alt, c_muted]
    d3_parts = [
        ge.text_g("LANGUAGE SPECTRUM", lx0, 66.8, 9.0, c_ink1, "mono", tracking_em=0.035, max_w=bay_w)[0],
    ]
    cur_x = lx0
    for i, (_, pct) in enumerate(norm_langs):
        sw = round(bay_w * (pct / 100.0), 1) if i < len(norm_langs) - 1 else round(lx0 + bay_w - cur_x, 1)
        if sw > 1.2:
            gap = 1.4 if i < len(norm_langs) - 1 else 0.0
            d3_parts.append(f'<rect x="{cur_x:.1f}" y="70.8" width="{max(1.0, sw - gap):.1f}" height="5.6" fill="{seg_cols[i]}"/>')
        cur_x += sw

    for idx, (lname, pct) in enumerate(norm_langs):
        ry = 90.2 + idx * 17.2
        pct_s = f"{pct:.1f}%" if pct < 10.0 else f"{round(pct):.0f}%"
        g_p, _ = ge.text_g(pct_s, lx0 + bay_w, ry, 12.2, theme.accent if idx == 0 else c_ink1, "bebas", align="right")
        swatch = f'<rect x="{lx0:.1f}" y="{ry - 8.4:.1f}" width="5.6" height="5.6" fill="{seg_cols[idx]}"/>'
        g_n, _ = ge.text_g(lname, lx0 + 9.2, ry, 12.0, c_ink1, "bebas", tracking_em=0.03, max_w=80.0)
        b_track_x, b_track_w = lx0 + 94.0, 68.0
        b_fill = round(b_track_w * (pct / max_pct), 1) if pct > 0 else 0.0
        d3_parts.append(swatch + g_n + g_p)
        d3_parts.append(f'<rect x="{b_track_x:.1f}" y="{ry - 6.5:.1f}" width="{b_track_w:.1f}" height="4.0" fill="{c_alt}"/>')
        if b_fill > 0:
            d3_parts.append(
                f'<rect x="{b_track_x:.1f}" y="{ry - 6.5:.1f}" width="{b_fill:.1f}" height="4.0" fill="{theme.accent if idx == 0 else c_ink1}"/>'
            )

    d3_parts.append(f'<rect x="228.0" y="60.0" width="1.2" height="84.5" fill="{c_alt}"/>')

    gx0, gx1 = 238.0, 422.0
    d3_parts.extend([
        ge.text_g("GLOBAL METRICS", gx0, 66.8, 9.0, c_ink1, "mono", tracking_em=0.035)[0],
        build_slash_ticks(404.5, 59.8, 3, 4.6, 6.8, 2.2, theme.accent, 1.7),
        f'<rect x="{gx0:.1f}" y="70.8" width="136.0" height="5.6" fill="{c_ink1}"/>',
        f'<rect x="{gx0 + 138.0:.1f}" y="70.8" width="{gx1 - (gx0 + 138.0):.1f}" height="5.6" fill="{theme.accent}"/>',
    ])
    sig_metrics = [
        ("TOTAL STARS", fmt_num(int(stats.get("stars") or 0)), theme.accent),
        ("SOURCE REPOS", fmt_num(int(stats.get("own_repos") or stats.get("repos") or 0)), c_ink1),
        ("TOTAL FORKS", fmt_num(int(stats.get("total_forks") or 0)), c_ink1),
        ("FOLLOWERS", fmt_num(int(stats.get("followers") or 0)), c_ink1),
    ]
    col_w = 87.5
    for idx, (mlbl, mval, mcol) in enumerate(sig_metrics):
        cx_m = gx0 if (idx % 2 == 0) else (gx0 + col_w + 9.0)
        cy_m = 82.0 if (idx < 2) else 115.0
        d3_parts.append(f'<rect x="{cx_m:.1f}" y="{cy_m:.1f}" width="{col_w:.1f}" height="1.5" fill="{theme.accent if idx == 0 else c_ink1}"/>')
        d3_parts.append(ge.text_g(mlbl, cx_m, cy_m + 9.8, 7.6, c_ink2, "mono", tracking_em=0.025, max_w=col_w)[0])
        d3_parts.append(ge.text_g(mval, cx_m + col_w, cy_m + 28.4, 22.0, mcol, "bebas", tracking_em=0.01, align="right", max_w=col_w)[0])
    drawer3_fg = "\n      ".join(d3_parts)

    # 4. Right Constructivist Stage Backdrops (clipped flush inside card stage polygon 476,18 .. 672.5,178.5)
    bg_s1 = f"""
        <polygon points="476,18 672.5,18 672.5,178.5 444,178.5" fill="{theme.stage_dark}"/>
        <polygon points="444,178.5 476,18 584,104" fill="{theme.stage_mid}"/>
        <polygon points="584,104 672.5,18 672.5,126" fill="{theme.stage_mid}"/>
        <g class="sig-halo1">
          {star4_poly(576, 98, 80, 23, theme.accent)}
          <g transform="translate(576 98) rotate(45) translate(-576 -98)">{star4_poly(576, 98, 60, 17, theme.accent_alt)}</g>
          {star4_poly(650, 38, 11, 3.2, theme.stage_light)}
        </g>"""
    bg_s2 = f"""
        <polygon points="476,18 672.5,18 672.5,178.5 444,178.5" fill="{theme.stage_dark}"/>
        <polygon points="476,18 604,18 662,178.5 444,178.5" fill="{theme.stage_mid}"/>
        <g class="sig-beam2">
          <polygon points="492,178.5 618,18 639,18 513,178.5" fill="{theme.accent}"/>
          <polygon points="518,178.5 644,18 653,18 527,178.5" fill="{theme.accent_alt}"/>
          {star4_poly(498, 44, 11, 3.2, theme.stage_light)}
        </g>"""
    bg_s3 = f"""
        <polygon points="476,18 672.5,18 672.5,178.5 444,178.5" fill="{theme.stage_dark}"/>
        <g class="sig-mandorla3">
          <polygon points="462,18 483,18 662,178.5 641,178.5" fill="{theme.accent}" opacity="0.88"/>
          <polygon points="641,18 662,18 483,178.5 462,178.5" fill="{theme.accent_alt}" opacity="0.82"/>
          {star4_poly(568, 94, 68, 19, theme.stage_mid)}
          {star4_poly(494, 42, 10.5, 3.0, theme.stage_light)}
          {star4_poly(652, 146, 9.5, 2.8, theme.stage_light)}
        </g>"""

    # Load pre-baked Follow-Cam signature assets (`sig_cels/meta.json`) when available
    sig_meta_p = sig_dir / "meta.json"
    has_sig_cels = sig_meta_p.is_file() and (sig_dir / "s1.webp").is_file()
    sig_meta: dict[str, list[float]] = json.loads(sig_meta_p.read_text(encoding="utf-8")) if has_sig_cels else {}
    sv1_files = sorted(sig_dir.glob("sv1_*.webp")) if has_sig_cels else []
    n_sig_trans = len(sv1_files)

    safe_owner = owner.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    # Optional Single-Act Static Override (`--signature-pose 1|2|3`, or fallback if sig_cels not baked)
    if pose_override in (1, 2, 3) or n_sig_trans == 0:
        act_idx = pose_override if pose_override in (1, 2, 3) else ((sync_date.toordinal() % 3) + 1)
        active_drawer = {1: drawer1_fg, 2: drawer2_fg, 3: drawer3_fg}[act_idx]
        active_bg = {1: bg_s1, 2: bg_s2, 3: bg_s3}[act_idx]
        if has_sig_cels:
            hk = {1: "s1", 2: "s2_body", 3: "s3"}[act_idx]
            bx, by, bw, bh = sig_meta[hk]
            b64_h = base64.b64encode((sig_dir / f"{hk}.webp").read_bytes()).decode("ascii")
            char_defs = f'<image id="sig_{hk}" x="{bx}" y="{by}" width="{bw}" height="{bh}" href="data:image/webp;base64,{b64_h}"/>'
            char_use = f'<use href="#sig_{hk}"/>'
            if act_idx == 2 and "s2_crystal" in sig_meta:
                cx, cy, cw_c, ch_c = sig_meta["s2_crystal"]
                b64_cr = base64.b64encode((sig_dir / "s2_crystal.webp").read_bytes()).decode("ascii")
                char_defs += f'\n    <image id="sig_s2_crystal" x="{cx}" y="{cy}" width="{cw_c}" height="{ch_c}" href="data:image/webp;base64,{b64_cr}"/>'
                char_use += '<use href="#sig_s2_crystal"/>'
        else:
            fname = {1: "p1.webp", 2: "p2_body.webp", 3: "p3.webp"}[act_idx]
            b64_h = base64.b64encode((hdir / fname).read_bytes()).decode("ascii")
            char_defs = f'<image id="sigCel" width="1536" height="1024" href="data:image/webp;base64,{b64_h}"/>'
            tr = {1: "translate(394.0 -11.5) scale(0.280)", 2: "translate(360.0 -18.5) scale(0.246)", 3: "translate(368.0 -11.5) scale(0.280)"}[act_idx]
            char_use = f'<g transform="{tr}"><use href="#sigCel"/></g>'

        static_svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 180" width="680" height="180" role="img" aria-labelledby="sigTitle sigDesc">
  <title id="sigTitle">{safe_owner} // GitHub Signature</title>
  <desc id="sigDesc">Constructivist GitHub signature card for {safe_owner} (680x180): 1-year contributions, featured repositories, language spectrum, and global metrics.</desc>
  <style>
{theme_css}
  </style>
  <defs>
    <clipPath id="sigCardClip"><rect x="1.5" y="18.0" width="670.5" height="160.5" rx="3"/></clipPath>
    <clipPath id="sigStageClip"><polygon points="476,18 672.5,18 672.5,178.5 444,178.5"/></clipPath>
    <clipPath id="sigPopClip"><rect x="0" y="0" width="680" height="178.0"/></clipPath>
    {char_defs}
  </defs>
  <g clip-path="url(#sigCardClip)">
    <rect x="1.5" y="18.0" width="670.5" height="160.5" fill="{c_bg}"/>
    <polygon points="1.5,18 214,18 132,76 1.5,60" fill="{c_alt}" opacity="0.65"/>
    <polygon points="1.5,138 456,116 444,178.5 1.5,178.5" fill="{c_alt}" opacity="0.55"/>
    <g clip-path="url(#sigStageClip)">
      {active_bg}
    </g>
    {top_row}
    {active_drawer}
    {footer_bar}
    <rect x="1.5" y="18.0" width="670.5" height="160.5" rx="3" fill="none" stroke="{c_border}" stroke-width="2.4"/>
    <polygon points="474,18 478.2,18 446.2,178.5 442,178.5" fill="{theme.accent}"/>
  </g>
  <g clip-path="url(#sigPopClip)" style="filter: drop-shadow(-2.2px 2.2px 0px rgba(17, 16, 36, 0.22));">
    {char_use}
  </g>
</svg>
"""
        ET.fromstring(static_svg)
        return static_svg

    # Tier-B Full 3-Act Animated 680x180 Signature (13.50s cycle: 3.75s hold + 10 x 75ms 2-koma Follow-Cam transition per act)
    act_ticks = 270
    dt_cel = 4.5
    total_ticks = 3 * act_ticks  # 810 ticks @ 60Hz = 13,500 ms
    cycle_ms = round(total_ticks * 1000.0 / 60.0)
    trans_ticks = round(n_sig_trans * dt_cel)  # 45 ticks = 750 ms
    t1_base = act_ticks - trans_ticks          # 225
    t2_base = 2 * act_ticks - trans_ticks      # 495
    t3_base = 3 * act_ticks - trans_ticks      # 765
    t1_end = t1_base + trans_ticks             # 270
    t2_end = t2_base + trans_ticks             # 540
    t3_end = t3_base + trans_ticks             # 810

    idles_dir = cdir / "idles"
    idles_meta = _load_idles_meta(cdir)
    sig_idle_keys: list[str] = []
    sig_key_map: dict[str, str] = {"p1": "s1", "p2": "s2", "p3": "s3"}
    if idles_meta is not None:
        raw_boxes = idles_meta.get("boxes") or {}
        for ik in raw_boxes:
            sk_i = "s" + ik[1:]
            sig_key_map[ik] = sk_i
            if sk_i in sig_meta:
                sig_idle_keys.append(sk_i)

    defs_imgs: list[str] = []
    for hk in ("s1", "s2_body", "s2_crystal", "s3"):
        bx, by, bw, bh = sig_meta[hk]
        b64_h = base64.b64encode((sig_dir / f"{hk}.webp").read_bytes()).decode("ascii")
        defs_imgs.append(
            f'<image id="sig_{hk}" x="{bx}" y="{by}" width="{bw}" height="{bh}" href="data:image/webp;base64,{b64_h}"/>'
        )

    sv_keys: list[str] = []
    for v_idx in (1, 2, 3):
        for c_idx in range(n_sig_trans):
            sk = f"sv{v_idx}_{c_idx:02d}"
            sv_keys.append(sk)
            bx, by, bw, bh = sig_meta[sk]
            b64_c = base64.b64encode((sig_dir / f"{sk}.webp").read_bytes()).decode("ascii")
            defs_imgs.append(
                f'<image id="sig_{sk}" x="{bx}" y="{by}" width="{bw}" height="{bh}" href="data:image/webp;base64,{b64_c}"/>'
            )
    for sk in sig_idle_keys:
        bx, by, bw, bh = sig_meta[sk]
        b64_i = base64.b64encode((sig_dir / f"{sk}.webp").read_bytes()).decode("ascii")
        defs_imgs.append(
            f'<image id="sig_{sk}" x="{bx}" y="{by}" width="{bw}" height="{bh}" href="data:image/webp;base64,{b64_i}"/>'
        )

    hold_vis_spans: dict[int, list[tuple[float, float]]] = {
        1: [(0.0, float(t1_base)), (float(t3_end), float(total_ticks))],
        2: [(float(t1_end), float(t2_base))],
        3: [(float(t2_end), float(t3_base))],
    }
    n_idle_cycles = int(idles_meta.get("n_cycles", 1)) if idles_meta is not None else 1
    idle_sequences: dict[str, Any] = (idles_meta.get("sequences") or {}) if idles_meta is not None else {}
    all_vis_ranges: dict[str, list[tuple[float, float]]] = {}
    for k in (1, 2, 3):
        base_key = f"p{k}"
        seq = idle_sequences.get(str(k))
        if seq:
            act_ranges = _expand_hold_idle_ranges(
                hold_vis_spans[k], base_key, seq, n_idle_cycles, key_map=sig_key_map
            )
        else:
            act_ranges = _expand_hold_idle_ranges(
                hold_vis_spans[k], base_key, [[base_key, 1]], 1, key_map=sig_key_map
            )
        for fk_r, rngs in act_ranges.items():
            all_vis_ranges.setdefault(fk_r, []).extend(rngs)

    vis_kf_blocks = [
        f"    @keyframes svis_{sk} {{ {_vis_step_from_ranges(all_vis_ranges.get(sk, []), total_ticks)} }}"
        for sk in ("s1", "s2", "s3")
    ]
    vis_cls_blocks = [
        f"    .svis-{sk} {{ animation: svis_{sk} {cycle_ms}ms steps(1, end) 0ms infinite; }}"
        for sk in ("s1", "s2", "s3")
    ]
    for sk in sig_idle_keys:
        vis_kf_blocks.append(
            f"    @keyframes svis_{sk} {{ {_vis_step_from_ranges(all_vis_ranges.get(sk, []), total_ticks)} }}"
        )
        vis_cls_blocks.append(
            f"    .svis-{sk} {{ animation: svis_{sk} {cycle_ms}ms steps(1, end) 0ms infinite; }}"
        )
    for v_idx, t_base in ((1, float(t1_base)), (2, float(t2_base)), (3, float(t3_base))):
        for c_idx in range(n_sig_trans):
            sk = f"sv{v_idx}_{c_idx:02d}"
            f0 = t_base + c_idx * dt_cel
            vis_kf_blocks.append(f"    @keyframes svis_{sk} {{ {build_vis_step([(f0, f0 + dt_cel)], total=total_ticks)} }}")
            vis_cls_blocks.append(f"    .svis-{sk} {{ animation: svis_{sk} {cycle_ms}ms steps(1, end) 0ms infinite; }}")

    wipe_span = max(18, round(trans_ticks * 0.68))
    # Tightly coupled cross-slide locked to character push-off (t_base + 2) and landing (t_base + 28)
    d1_exit = t1_base + 2
    d2_in = t1_base + 12
    d2_exit = t2_base + 2
    d3_in = t2_base + 12
    d3_exit = t3_base + 2
    d1_reopen = t3_base + 12
    hide_all_svs = ", ".join(f".svis-{sk}" for sk in sv_keys)
    hidden_svis_parts = [".svis-s2", ".svis-s3"]
    if hide_all_svs:
        hidden_svis_parts.append(hide_all_svs)
    hidden_svis_parts.extend(f".svis-{sk}" for sk in sig_idle_keys)
    hidden_svis_sel = ", ".join(hidden_svis_parts)

    sig_top_css = f"""
{theme_css}
{chr(10).join(vis_kf_blocks)}

    @keyframes sigWipe2   {{ {build_wipe_keyframes(t1_base + 3, t1_base + 3 + wipe_span, total=total_ticks)} }}
    @keyframes sigWipe3   {{ {build_wipe_keyframes(t2_base + 3, t2_base + 3 + wipe_span, total=total_ticks)} }}
    @keyframes sigWipe1   {{ {build_wipe_keyframes(t3_base + 3, t3_base + 3 + wipe_span, total=total_ticks)} }}

    @keyframes sigHalo1     {{ {build_bg_parallax_kf(None, -22.0, start_at_rest=True, reopen_f=t3_base + 8, total=total_ticks)} }}
    @keyframes sigBeam2     {{ {build_bg_parallax_kf(t1_base + 8, 22.0, total=total_ticks)} }}
    @keyframes sigMandorla3 {{ {build_bg_parallax_kf(t2_base + 8, 24.0, total=total_ticks)} }}
    @keyframes sigCrystal2  {{ {build_p2_crystal_kf(total=total_ticks, mirrored=True, enter_f=float(t1_end), exit_f=float(t2_base))} }}

    @keyframes sigD1 {{ {build_panel_slide_kf(None, d1_exit, -16.0, start_visible=True, reopen_f=d1_reopen, total=total_ticks)} }}
    @keyframes sigD2 {{ {build_panel_slide_kf(d2_in, d2_exit, -16.0, total=total_ticks)} }}
    @keyframes sigD3 {{ {build_panel_slide_kf(d3_in, d3_exit, -16.0, total=total_ticks)} }}

    .svis-s1 {{ visibility: visible; }}
    {hidden_svis_sel} {{ visibility: hidden; }}
    .sig-bg2, .sig-bg3, .sig-bg1top {{ transform-box: fill-box; clip-path: polygon(118% 0%, 130% 0%, 118% 100%, 106% 100%); }}
    .sig-d1 {{ opacity: 1; transform: translateX(0px); }}
    .sig-d2, .sig-d3 {{ opacity: 0; transform: translateX(-16.00px); }}
    .sig-crystal2 {{ opacity: 0; transform: translate(26.00px, -14.00px); }}
    .sig-beam2 {{ transform: translateX(22.00px); }}
    .sig-mandorla3 {{ transform: translateX(24.00px); }}
    .sig-char-popout {{ filter: drop-shadow(-2.2px 2.2px 0px rgba(17, 16, 36, 0.22)); }}
"""

    sig_boot_css = f"""
{chr(10).join(vis_cls_blocks)}

    .sig-crystal2  {{ animation: sigCrystal2  {cycle_ms}ms linear 0ms infinite; }}
    .sig-halo1     {{ animation: sigHalo1     {cycle_ms}ms linear 0ms infinite; }}
    .sig-beam2     {{ animation: sigBeam2     {cycle_ms}ms linear 0ms infinite; }}
    .sig-mandorla3 {{ animation: sigMandorla3 {cycle_ms}ms linear 0ms infinite; }}

    .sig-bg2    {{ animation: sigWipe2 {cycle_ms}ms linear 0ms infinite; }}
    .sig-bg3    {{ animation: sigWipe3 {cycle_ms}ms linear 0ms infinite; }}
    .sig-bg1top {{ animation: sigWipe1 {cycle_ms}ms linear 0ms infinite; }}

    .sig-d1 {{ animation: sigD1 {cycle_ms}ms linear 0ms infinite; }}
    .sig-d2 {{ animation: sigD2 {cycle_ms}ms linear 0ms infinite; }}
    .sig-d3 {{ animation: sigD3 {cycle_ms}ms linear 0ms infinite; }}

    @media (prefers-reduced-motion: reduce) {{
      .svis-s1, .sig-d1, .sig-halo1 {{ animation: none !important; opacity: 1 !important; transform: none !important; }}
      {hidden_svis_sel}, .sig-crystal2,
      .sig-bg2, .sig-bg3, .sig-bg1top, .sig-d2, .sig-d3 {{ display: none !important; }}
    }}
"""

    sig_idle_stage = "\n      ".join(
        f'<g class="svis-{sk}"><use href="#sig_{sk}"/></g>' for sk in sig_idle_keys
    )
    sv_stage = "\n      ".join(f'<g class="svis-{sk}"><use href="#sig_{sk}"/></g>' for sk in sv_keys)
    defs_joined = "\n    ".join(defs_imgs)

    sig_svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 180" width="680" height="180" role="img" aria-labelledby="sigTitle sigDesc">
  <title id="sigTitle">{safe_owner} // GitHub Signature</title>
  <desc id="sigDesc">Animated 3-act 2.5D Pop-Out Constructivist GitHub signature for {safe_owner} (680x180): 1-year contributions, featured repositories, language spectrum, and global metrics.</desc>
  <style>{sig_top_css}
  </style>
  <defs>
    <clipPath id="sigCardClip"><rect x="1.5" y="18.0" width="670.5" height="160.5" rx="3"/></clipPath>
    <clipPath id="sigStageClip"><polygon points="476,18 672.5,18 672.5,178.5 444,178.5"/></clipPath>
    <clipPath id="sigPopClip"><rect x="0" y="0" width="680" height="178.0"/></clipPath>
    <g id="sigBg1Def">{bg_s1}
    </g>
    {defs_joined}
  </defs>
  <g clip-path="url(#sigCardClip)">
    <rect x="1.5" y="18.0" width="670.5" height="160.5" fill="{c_bg}"/>
    <polygon points="1.5,18 214,18 132,76 1.5,60" fill="{c_alt}" opacity="0.65"/>
    <polygon points="1.5,138 456,116 444,178.5 1.5,178.5" fill="{c_alt}" opacity="0.55"/>

    <g clip-path="url(#sigStageClip)">
      <g class="sig-bg1"><use href="#sigBg1Def"/></g>
      <g class="sig-bg2">{bg_s2}
      </g>
      <g class="sig-bg3">{bg_s3}
      </g>
      <g class="sig-bg1top"><use href="#sigBg1Def"/></g>
    </g>

    {top_row}
    <g class="sig-d1">{drawer1_fg}</g>
    <g class="sig-d2">{drawer2_fg}</g>
    <g class="sig-d3">{drawer3_fg}</g>
    {footer_bar}
    <rect x="1.5" y="18.0" width="670.5" height="160.5" rx="3" fill="none" stroke="{c_border}" stroke-width="2.4"/>
    <polygon points="474,18 478.2,18 446.2,178.5 442,178.5" fill="{theme.accent}"/>
  </g>
  <g class="sig-char-popout" clip-path="url(#sigPopClip)">
    <g class="svis-s1"><use href="#sig_s1"/></g>
    <g class="svis-s2"><use href="#sig_s2_body"/></g>
    <g class="svis-s3"><use href="#sig_s3"/></g>
    {sig_idle_stage}
    {sv_stage}
    <g class="sig-crystal2"><use href="#sig_s2_crystal"/></g>
  </g>
  <style>{sig_boot_css}
  </style>
</svg>
"""
    ET.fromstring(sig_svg)
    return sig_svg


def _encode_id_stage_svg_strip(
    theme: ThemeSpec,
    border_css_color: str,
    acts: tuple[int, ...] = (0, 1, 2),
    include_wipe_rows: bool = False,
    dark_border_css_color: str | None = None,
    force_dark: bool = False,
) -> tuple[str, int, int]:
    """Build a full-card (`626 x 174`, inner card `x=18..556, y=36..168`) vector `data:image/svg+xml;base64,...` board strip.

    Lives in Layer 4 (bottom) of root `<svg>`'s `background-image` so the roaming 2.5D catgirl (Layers 1..3)
    pops cleanly IN FRONT OF the card roof (`y < 36`), left border (`x < 18` in Act II), and right border (`x > 556` in Acts I & III)!
    """
    if theme.card_bg == "#0C0E14":
        l_bg, l_alt = "#F4F6FB", "#DFE5F2"
        d_bg, d_alt = theme.card_bg, theme.card_alt
    else:
        l_bg, l_alt = theme.card_bg, theme.card_alt
        d_bg, d_alt = "#121124", "#211E42"

    init_bg, init_alt = (d_bg, d_alt) if force_dark else (l_bg, l_alt)
    base_css = f".cb{{fill:{init_bg}}}.ca{{fill:{init_alt}}}#bd{{stroke:{border_css_color}}}"
    if dark_border_css_color and not force_dark:
        style_xml = (
            f"<style>{base_css}"
            f"@media(prefers-color-scheme:dark){{.cb{{fill:{d_bg}}}.ca{{fill:{d_alt}}}#bd{{stroke:{dark_border_css_color}}}}}"
            f"</style>"
        )
    else:
        style_xml = f"<style>{base_css}</style>"

    # Act 0 (Act I): Unified nameplate bay on Left (18..312), Dark Twin-Star Stage on Far-Right (312..556)
    # Act 1 (Act II): Mirrored Dark Chase-Beam Stage on Far-Left (18..318), Unified nameplate bay on Right (318..556)
    # Act 2 (Act III): Cleaved Left/Right Wings (18..150 & 426..556) flanking Centered Trapezoidal Spotlight Stage (136..442)!
    bg_acts = [
        (
            '<rect x="18" y="36" width="538" height="132" class="cb"/>'
            '<polygon points="18,36 196,36 122,88 18,70" class="ca" opacity="0.58"/>'
            '<polygon points="316,36 556,36 556,168 286,168" fill="' + theme.stage_dark + '"/>'
            '<polygon points="290,168 320,36 436,108" fill="' + theme.stage_mid + '"/>'
            '<polygon points="436,108 556,36 556,132" fill="' + theme.stage_mid + '"/>'
            f"{star4_poly(436, 102, 66, 19.0, theme.accent)}"
            f'<g transform="translate(436 102) rotate(45) translate(-436 -102)">{star4_poly(436, 102, 50, 14.0, theme.accent_alt)}</g>'
            f"{star4_poly(524, 52, 10.5, 3.0, theme.stage_light)}"
            f"{star4_poly(338, 142, 7.5, 2.1, theme.accent_alt)}"
            '<polygon points="312,36 316.2,36 286.2,168 282,168" fill="' + theme.accent + '"/>'
        ),
        (
            '<rect x="18" y="36" width="538" height="132" class="cb"/>'
            '<polygon points="382,168 444,36 556,36 556,168" class="ca" opacity="0.56"/>'
            '<polygon points="18,36 290,36 318,168 18,168" fill="' + theme.stage_dark + '"/>'
            '<polygon points="18,36 208,36 266,168 18,168" fill="' + theme.stage_mid + '"/>'
            '<polygon points="68,168 176,36 194,36 86,168" fill="' + theme.accent + '"/>'
            '<polygon points="94,168 202,36 210,36 102,168" fill="' + theme.accent_alt + '"/>'
            f"{star4_poly(58, 56, 10.0, 2.8, theme.stage_light)}"
            f"{star4_poly(250, 138, 8.5, 2.4, theme.accent)}"
            '<polygon points="290,36 294.2,36 322.2,168 318,168" fill="' + theme.accent_alt + '"/>'
        ),
        (
            '<rect x="18" y="36" width="538" height="132" class="cb"/>'
            '<polygon points="18,36 116,36 78,76 18,62" class="ca" opacity="0.55"/>'
            '<polygon points="468,168 508,114 556,114 556,168" class="ca" opacity="0.55"/>'
            '<polygon points="154,36 422,36 442,168 136,168" fill="' + theme.stage_dark + '"/>'
            '<polygon points="154,36 289,102 136,168" fill="' + theme.stage_mid + '"/>'
            '<polygon points="422,36 289,102 442,168" fill="' + theme.stage_mid + '" opacity="0.72"/>'
            '<polygon points="196,36 212,36 380,168 364,168" fill="' + theme.accent + '" opacity="0.88"/>'
            '<polygon points="364,36 380,36 212,168 196,168" fill="' + theme.accent_alt + '" opacity="0.82"/>'
            f"{star4_poly(289, 98, 56, 15.5, theme.stage_mid)}"
            f"{star4_poly(176, 54, 8.8, 2.5, theme.stage_light)}"
            f"{star4_poly(402, 54, 8.8, 2.5, theme.stage_light)}"
            '<polygon points="150,36 154.2,36 136.2,168 132,168" fill="' + theme.accent + '"/>'
            '<polygon points="422,36 426.2,36 446.2,168 442,168" fill="' + theme.accent_alt + '"/>'
        ),
    ]
    th = 174
    pad = 4
    rows_xml: list[str] = []
    defs_xml: list[str] = [
        '<clipPath id="cSt"><rect x="18" y="36" width="538" height="132" rx="3"/></clipPath>',
        '<rect id="bd" x="18" y="36" width="538" height="132" rx="3" fill="none" stroke-width="2.3"/>',
    ]
    used_acts = sorted(set(acts) | ({0, 1, 2} if include_wipe_rows else set()))
    for ai in used_acts:
        defs_xml.append(f'<g id="a{ai}">{bg_acts[ai]}</g>')

    for idx_r, act_i in enumerate(acts):
        dy = idx_r * (th + pad)
        rows_xml.append(
            f'<g transform="translate(0 {dy})"><g clip-path="url(#cSt)"><use href="#a{act_i}"/></g><use href="#bd"/></g>'
        )

    if include_wipe_rows:
        # Staged Dark-Stage Wipe (zero double-white washout in Light mode!):
        # - 1->2 sweeps LTR (x_top=284 covers a0's left white with a1's left dark -> full-card dark stage at mid-pounce! Then 435 unveils a1's right bay);
        # - 2->3 sweeps RTL (x_top=290 covers a1's right white with a2's right dark -> full-card dark stage at mid-spin! Then 145 unveils a2's left bay);
        # - 3->1 sweeps RTL across the right dark stage (450 -> 330).
        wipe_specs = [
            (0, 1, "ltr", 288, True),
            (0, 1, "ltr", 442, False),
            (1, 2, "rtl", 290, True),
            (1, 2, "ltr", 436, False),
            (2, 0, "rtl", 370, False),
            (2, 0, "rtl", 230, False),
        ]
        next_idx = len(acts)
        for tr_i, nxt_i, wdir, x_top, full_dark in wipe_specs:
            x_bot = x_top - 28 if wdir == "rtl" else x_top + 28
            cid = f"cw{next_idx}"
            if wdir == "rtl":
                c_pts = f"{x_top},36 560,36 560,168 {x_bot},168"
                s_pts1 = f"{x_top - 14},36 {x_top + 2},36 {x_bot + 2},168 {x_bot - 14},168"
                s_pts2 = f"{x_top + 2},36 {x_top + 9},36 {x_bot + 9},168 {x_bot + 2},168"
            else:
                c_pts = f"14,36 {x_top},36 {x_bot},168 14,168"
                s_pts1 = f"{x_top - 2},36 {x_top + 14},36 {x_bot + 14},168 {x_bot - 2},168"
                s_pts2 = f"{x_top - 9},36 {x_top - 2},36 {x_bot - 2},168 {x_bot - 9},168"
            dy = next_idx * (th + pad)
            if full_dark:
                rows_xml.append(
                    f'<g transform="translate(0 {dy})"><g clip-path="url(#cSt)">'
                    f'<rect x="18" y="36" width="538" height="132" fill="{theme.stage_dark}"/>'
                    f'<polygon points="96,168 216,36 420,36 300,168" fill="{theme.stage_mid}"/>'
                    f'<polygon points="{s_pts1}" fill="{theme.accent}"/><polygon points="{s_pts2}" fill="{theme.accent_alt}"/>'
                    f'</g><use href="#bd"/></g>'
                )
            else:
                defs_xml.append(f'<clipPath id="{cid}"><polygon points="{c_pts}"/></clipPath>')
                rows_xml.append(
                    f'<g transform="translate(0 {dy})">'
                    f'<g clip-path="url(#cSt)"><use href="#a{tr_i}"/><g clip-path="url(#{cid})"><use href="#a{nxt_i}"/></g>'
                    f'<polygon points="{s_pts1}" fill="{theme.accent}"/><polygon points="{s_pts2}" fill="{theme.accent_alt}"/></g>'
                    f'<use href="#bd"/></g>'
                )
            next_idx += 1

    n_total = len(rows_xml)
    sh = n_total * th + (n_total - 1) * pad
    strip_svg = re.sub(
        r"(\d)\.0(?!\d)",
        r"\1",
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 626 {sh}" width="626" height="{sh}">'
        f'{style_xml}<defs>{"".join(defs_xml)}</defs>{"".join(rows_xml)}</svg>',
    )
    return base64.b64encode(strip_svg.encode("utf-8")).decode("ascii"), th, sh


def _split_wordmark_svg_x(wm_raw: str) -> float:
    """Find the cleanest central inter-glyph vertical seam `x_local` inside a custom `wordmark_svg` fragment."""
    try:
        wroot = ET.fromstring(f"<svg>{wm_raw}</svg>")
    except ET.ParseError:
        return 215.5
    spans: list[tuple[float, float]] = []
    for el in wroot.iter():
        tag = el.tag.split("}")[-1]
        tr = el.attrib.get("transform", "")
        tx_m = re.search(r"translate\(\s*(-?\d+(?:\.\d+)?)", tr)
        sc_m = re.search(r"scale\(\s*(-?\d+(?:\.\d+)?)", tr)
        tx_e = float(tx_m.group(1)) if tx_m else 0.0
        sx_e = float(sc_m.group(1)) if sc_m else 1.0
        if tag == "path" and el.attrib.get("d"):
            for sub_d in re.split(r"(?=M)", el.attrib["d"]):
                if not sub_d.strip():
                    continue
                xs_s: list[float] = []
                cmd = ""
                a_i = 0
                for m_tok in TOKEN_RE.finditer(sub_d):
                    c_t, n_t = m_tok.group(1), m_tok.group(2)
                    if c_t:
                        cmd, a_i = c_t, 0
                    elif n_t is not None:
                        if cmd == "H" or (cmd in ("M", "L", "Q", "C") and a_i % 2 == 0):
                            xs_s.append(tx_e + sx_e * float(n_t))
                        a_i += 1
                if xs_s:
                    spans.append((min(xs_s), max(xs_s)))
        elif tag in ("polygon", "polyline") and el.attrib.get("points"):
            nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", el.attrib["points"])]
            xs_p = [tx_e + sx_e * nums[i] for i in range(0, len(nums) - 1, 2)]
            if xs_p:
                spans.append((min(xs_p), max(xs_p)))
        elif tag == "rect":
            rx = tx_e + sx_e * float(el.attrib.get("x", "0"))
            rw = sx_e * float(el.attrib.get("width", "0"))
            spans.append((rx, rx + rw))
    if not spans:
        return 215.5
    spans.sort()
    merged: list[tuple[float, float]] = [spans[0]]
    for x0, x1 in spans[1:]:
        if x0 <= merged[-1][1] + 1.5:
            merged[-1] = (merged[-1][0], max(merged[-1][1], x1))
        else:
            merged.append((x0, x1))
    lo_all, hi_all = merged[0][0], merged[-1][1]
    target = lo_all + 0.56 * (hi_all - lo_all)
    if len(merged) >= 2:
        gaps = [0.5 * (merged[i][1] + merged[i + 1][0]) for i in range(len(merged) - 1)]
        return round(min(gaps, key=lambda g: abs(g - target)), 1)
    return round(target, 1)


def build_identity_signature_svg(
    owner: str,
    variant_id: str,
    cfg: ProfileConfig,
    stats: dict[str, Any] | None = None,
    sync_date: dt.date | None = None,
    pose_override: int | None = None,
    signature_theme: str = "auto",
    cjk_font_path: str | None = None,
    char_dir_override: Path | None = None,
) -> str:
    """Build a <= 196 KB (< 200 KB) 626x174 Full-Card Roaming 2.5D Pop-Out evergreen identity signature SVG.

    - Zero `<image>` tags and 100% Discourse `UploadCreator::ALLOWED_SVG_ELEMENTS` compliant for direct forum upload.
    - Full-card playground (`x=18..556, y=36..168` unified board in Layer 4 `var(--bg-st)` behind character Layers 1..3):
      Act I perches Far-Right (nameplate on Left) -> `1->2` chases a 60fps fleeing golden star Right-to-Left across the card
      while the `DsssΛc` nameplate & ribbons dodge Left-to-Right -> Act II perches Far-Left -> `2->3` spins Left-to-Mid-Right
      while nameplate dodges back Left -> `3->1` executes a 360-deg turnaround leap to Far-Right with a landing shockwave hop!
    """
    if signature_theme not in ("auto", "light", "dark"):
        raise ValueError(f"signature_theme must be 'auto', 'light', or 'dark', got {signature_theme!r}")
    theme = THEMES[variant_id]
    cdir = char_dir_override or (CHARS_DIR / variant_id)
    hdir = cdir / "holds"
    sig_dir = cdir / "sig_cels"
    if not (hdir / "p1.webp").is_file():
        raise FileNotFoundError(f"Missing pre-baked character hold assets in {hdir}")

    strips_p = sig_dir / "id_strips.json"
    if not strips_p.is_file():
        raise FileNotFoundError(f"Missing pre-baked identity raster strips in {strips_p}")
    strips: dict[str, Any] = json.loads(strips_p.read_text(encoding="utf-8"))

    st_dict = stats or {}
    ge = GlyphEngine(ATLAS_PATH, cjk_font_path=cjk_font_path)
    candidate_texts = [owner, str(st_dict.get("bio") or "")]
    if cfg.ribbons:
        candidate_texts.extend(cfg.ribbons)
    ge.ensure_unicode_glyphs(candidate_texts)

    light_vars, dark_vars = _signature_theme_vars(theme)
    light_border = "rgba(14,19,32,0.34)" if theme.card_bg == "#0C0E14" else "rgba(17,16,36,0.36)"
    dark_border = "rgba(86,136,232,0.38)" if theme.card_bg == "#0C0E14" else "rgba(177,102,255,0.40)"

    c_bg = "var(--sc-bg)"
    c_alt = "var(--sc-alt)"
    c_ink1 = "var(--sc-ink1)"
    c_ink2 = "var(--sc-ink2)"
    c_muted = "var(--sc-muted)"
    c_strip_bg = "var(--sc-strip-bg)"
    c_strip_fg = "var(--sc-strip-fg)"

    # 1. Two-Wing Modular Docking & Cleaving Typography (`.sig-id-L` + `.sig-id-R`):
    #    - Act I: Docked seamlessly on Left (`tx_L = 0, tx_R = 0`) while catgirl perches Far-Right.
    #    - Act II: Docked seamlessly on Right (`tx_L = +294, tx_R = +294`) while 0.258 full-scale catgirl perches Far-Left.
    #    - Act III: Cleaved symmetrically into Left Wing (`tx_L = -3`: `Dsss` + left ribbon clauses) & Right Wing
    #      (`tx_R = +309`: `Λc` + right ribbon clauses) around the Dead-Center V-sign spotlight catgirl!
    svg_w = float(strips["svg_w"])
    svg_w_i = round(svg_w)
    glyph_defs: dict[str, str] = {}
    rib1, rib2 = derive_ribbons(cfg, st_dict, ge)

    wm_clip_defs = ""
    extra_wm_r_kf = ""
    extra_wm_r_boot = ""
    wm_r_cls = ""
    if cfg.wordmark_svg_content:
        wm_raw = cfg.wordmark_svg_content
        for tok, val in {
            "{{PRIMARY}}": c_ink1,
            "{{SECONDARY}}": c_ink2,
            "{{ACCENT}}": theme.accent,
            "{{ACCENT_ALT}}": theme.accent_alt,
            "{{CARD_BG}}": c_bg,
            "{{MUTED}}": c_muted,
        }.items():
            wm_raw = wm_raw.replace(tok, val)
        x_sp = _split_wordmark_svg_x(wm_raw)
        wm_clip_defs = (
            f'<g id="sigWmDef">{wm_raw}</g>'
            f'<clipPath id="wmCL"><rect x="-80" y="-140" width="{x_sp + 80.0:.1f}" height="180"/></clipPath>'
            f'<clipPath id="wmCR"><rect x="{x_sp:.1f}" y="-140" width="420" height="180"/></clipPath>'
        )
        wm_left_fg = '<g transform="translate(30 97) scale(0.5)" clip-path="url(#wmCL)"><use href="#sigWmDef"/></g>'
        wm_right_inner = '<g transform="translate(30 97) scale(0.5)" clip-path="url(#wmCR)"><use href="#sigWmDef"/></g>'
        x_wm_r0 = 30.0 + 0.5 * x_sp
    else:
        sz_wm = 40.0 if len(owner) <= 10 else (31.0 if len(owner) <= 16 else 23.5)
        bar_h = max(24.0, sz_wm * 0.74)
        if len(owner) <= 1:
            g_wm, w_wm = ge.text_use_g(owner, 30.0, 96.5, sz_wm, c_ink1, glyph_defs, "archivo", tracking_em=0.02, max_w=104.0)
            wm_left_fg = g_wm
            wm_right_inner = f'<rect x="{30.0 + w_wm + 6.0:.1f}" y="{97.0 - bar_h:.1f}" width="5.5" height="{bar_h:.1f}" fill="{theme.accent}"/>'
            x_wm_r0 = 30.0 + w_wm + 6.0
        else:
            h_idx = owner.find("-")
            k_sp = (h_idx + 1) if (1 <= h_idx <= len(owner) - 2 and abs((h_idx + 1) - 0.5 * len(owner)) <= 3) else ((len(owner) + 1) // 2)
            own_l, own_r = owner[:k_sp], owner[k_sp:]
            g_wml, w_wml = ge.text_use_g(own_l, 30.0, 96.5, sz_wm, c_ink1, glyph_defs, "archivo", tracking_em=0.02, max_w=104.0)
            x_wm_r0 = 30.0 + w_wml + 2.5
            g_wmr, w_wmr = ge.text_use_g(own_r, x_wm_r0, 96.5, sz_wm, c_ink1, glyph_defs, "archivo", tracking_em=0.02, max_w=92.0)
            wm_left_fg = g_wml
            wm_right_inner = g_wmr + f'<rect x="{x_wm_r0 + w_wmr + 6.0:.1f}" y="{97.0 - bar_h:.1f}" width="5.5" height="{bar_h:.1f}" fill="{theme.accent}"/>'

    # If a custom/plain-text wordmark split seam differs from 138px, nudge `.sig-wm-r` inside `.sig-id-R` during Act III so it always lands at x=448!
    wm_r_dx3 = round(139.0 - x_wm_r0, 1)
    if abs(wm_r_dx3) > 4.0:
        wm_r_cls = ' class="sig-wm-r"'
        extra_wm_r_kf = (
            f"@keyframes sigWmR{{0%{{transform:translateX(0)}}62.8%{{transform:translateX(0)}}"
            f"66.8%{{transform:translateX({wm_r_dx3}px)}}94.2%{{transform:translateX({wm_r_dx3}px)}}"
            f"97.8%{{transform:translateX(0)}}100%{{transform:translateX(0)}}}}\n"
        )
        extra_wm_r_boot = ".sig-wm-r{animation:sigWmR 9000ms linear 0ms infinite}"
    wm_right_fg = f"<g{wm_r_cls}>{wm_right_inner}</g>" if wm_r_cls else wm_right_inner

    def _split_rib_clause(s: str) -> tuple[str, str]:
        if "//" in s:
            a, b = s.split("//", 1)
            return a.strip(), b.strip()
        parts_r = s.split()
        if len(parts_r) >= 2:
            m_r = (len(parts_r) + 1) // 2
            return " ".join(parts_r[:m_r]), " ".join(parts_r[m_r:])
        return s.strip(), ""

    r1_l_txt, r1_r_txt = _split_rib_clause(rib1)
    r2_l_txt, r2_r_txt = _split_rib_clause(rib2)

    g_r1l, w_r1l = ge.text_use_g(r1_l_txt, 37.5, 124.2, 10.6, c_strip_fg, glyph_defs, "bebas", tracking_em=0.11, max_w=94.0)
    g_r2l, w_r2l = ge.text_use_g(r2_l_txt, 33.5, 149.2, 10.5, c_ink1, glyph_defs, "bebas", tracking_em=0.10, max_w=95.0)
    r1l_x1 = 137.5
    r2l_x1 = 133.5
    left_identity_fg = (
        f"{wm_left_fg}"
        f'<polygon points="32.5,111.5 {r1l_x1},111.5 {r1l_x1 - 4.5},129 28,129" fill="{c_strip_bg}"/>'
        f'<polygon points="26,111.5 30.5,111.5 26,129 21.5,129" fill="{theme.accent}"/>'
        f'<polygon points="29,136.5 {r2l_x1},136.5 {r2l_x1 - 4.5},154 24.5,154" fill="{c_alt}"/>'
        f'<polygon points="23,136.5 27.5,136.5 23,154 18.5,154" fill="{theme.accent_alt}"/>'
        f"{g_r1l}{g_r2l}"
    )

    right_rib_parts: list[str] = [wm_right_fg]
    if r1_r_txt:
        g_r1r, w_r1r = ge.text_use_g(r1_r_txt, 147.0, 124.2, 10.6, c_strip_fg, glyph_defs, "bebas", tracking_em=0.11, max_w=91.0)
        r1r_x1 = min(242.5, max(194.0, 147.0 + w_r1r + 7.5))
        right_rib_parts.append(
            f'<polygon points="142.5,111.5 {r1r_x1:.1f},111.5 {r1r_x1 - 4.5:.1f},129 138,129" fill="{c_strip_bg}"/>'
            f'<polygon points="138.8,111.5 141.3,111.5 136.8,129 134.3,129" fill="{theme.accent}"/>'
            f"{g_r1r}"
        )
    if r2_r_txt:
        g_r2r, w_r2r = ge.text_use_g(r2_r_txt, 143.0, 149.2, 10.5, c_ink1, glyph_defs, "bebas", tracking_em=0.10, max_w=91.0)
        r2r_x1 = min(238.5, max(186.0, 143.0 + w_r2r + 8.5))
        right_rib_parts.append(
            f'<polygon points="138.5,136.5 {r2r_x1:.1f},136.5 {r2r_x1 - 4.5:.1f},154 134,154" fill="{c_alt}"/>'
            f'<polygon points="134.8,136.5 137.3,136.5 132.8,154 130.3,154" fill="{theme.accent_alt}"/>'
            f"{g_r2r}"
        )
    right_identity_fg = "".join(right_rib_parts)

    # 2. Multi-Degree-of-Freedom 60fps Constructivist Kinetic Accents per Open Wing (strictly zero overlap with centered Act III stage!)
    st_big_0 = star4_poly(0, 0, 14.5, 4.0, theme.accent)
    st_sm_0 = star4_poly(0, 0, 8.0, 2.2, theme.accent_alt)
    ret_star_0 = star4_poly(0, 0, 15.5, 4.3, "none", theme.accent)
    ret_cal_0 = (
        f'<path d="M0 -24V-14M0 14V24M-24 0H-14M14 0H24'
        f'M-16 -10V-16H-10M10 -16H16V-10M16 10V16H10M-10 16H-16V10" '
        f'fill="none" stroke="{theme.accent_alt}" stroke-width="1.25"/>'
    )
    ret_rng_0 = f'<polygon points="0,-21 21,0 0,21 -21,0" fill="none" stroke="{theme.accent}" stroke-width="1.0"/>'

    lbg_s1 = (
        f'<polygon class="sig-pl-a" points="18,36 182,36 112,86 18,68" fill="{c_alt}" opacity="0.65"/>'
        f'<polygon class="sig-pl-b" points="18,144 278,126 270,168 18,168" fill="{c_alt}" opacity="0.48"/>'
        f'<polygon class="sig-bm-a" points="188,188 232,16 245,16 201,188" fill="{theme.accent}" opacity="0.22"/>'
        f'<polygon class="sig-bm-b" points="210,188 254,16 262,16 218,188" fill="{theme.accent_alt}" opacity="0.28"/>'
        f'<g transform="translate(254 66)"><g class="sig-st-a">{st_big_0}</g></g>'
        f'<g transform="translate(271 52)"><g class="sig-st-b">{st_sm_0}</g></g>'
    )
    lbg_s2 = (
        f'<polygon class="sig-pl-b" points="124,168 186,36 262,36 200,168" fill="{c_alt}" opacity="0.68"/>'
        f'<polygon class="sig-pl-a" points="24,36 126,36 82,76 24,60" fill="{c_alt}" opacity="0.45"/>'
        f'<polygon class="sig-bm-b" points="154,188 222,16 234,16 166,188" fill="{theme.accent_alt}" opacity="0.26"/>'
        f'<polygon class="sig-bm-a" points="176,188 244,16 252,16 184,188" fill="{theme.accent}" opacity="0.22"/>'
        f'<g transform="translate(230 66)">'
        f'<g class="sig-ret-rng">{ret_rng_0}</g>'
        f'<g class="sig-ret-cal">{ret_cal_0}</g>'
        f'<g class="sig-ret-in">{ret_star_0}</g>'
        f"</g>"
        f'<g transform="translate(248 50)"><g class="sig-st-b">{st_sm_0}</g></g>'
    )
    lbg_s3_left = (
        f'<polygon class="sig-pl-a" points="21,36 116,36 78,76 21,62" fill="{c_alt}" opacity="0.58"/>'
        f'<polygon class="sig-bm-x1" points="76,186 114,18 124,18 86,186" fill="{theme.accent}" opacity="0.22"/>'
        f'<g transform="translate(120 52)"><g class="sig-st-b">{st_sm_0}</g></g>'
    )
    lbg_s3_right = (
        f'<polygon class="sig-bm-x2" points="198,18 208,18 168,186 158,186" fill="{theme.accent_alt}" opacity="0.24"/>'
        f'<g transform="translate(226 62)"><g class="sig-st-a">{star4_poly(0, 0, 11.5, 3.2, theme.accent)}</g></g>'
        f'<g transform="translate(239 49)"><g class="sig-st-b">{st_sm_0}</g></g>'
    )

    hold_x0_default, hold_w = float(strips["hold_x0"]), float(strips["hold_w"])
    hold_row_x0s: dict[int, float] = {int(k): float(v) for k, v in (strips.get("hold_row_x0s") or {}).items()}
    static_hold_x0s: dict[int, float] = {int(k): float(v) for k, v in (strips.get("static_hold_x0s") or {}).items()}
    cel_row_x0s: dict[int, float] = {int(k): float(v) for k, v in (strips.get("cel_row_x0s") or {}).items()}
    glyph_defs_joined = "".join(glyph_defs.values())
    safe_owner = owner.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")

    def _fmt_pct(v: float, ndigits: int) -> str:
        if abs(v) < 1e-5:
            return "0%"
        if abs(v - 100.0) < 1e-5:
            return "100%"
        return f"{v:.{ndigits}f}".rstrip("0").rstrip(".") + "%"

    def x_pct(x0: float, w: float) -> str:
        denom = svg_w - w
        if abs(denom) < 1e-6:
            return "0%"
        return _fmt_pct((x0 / denom) * 100.0, 3)

    def y_pct(row_idx: int, th: int, pad: int, sh: int) -> str:
        if row_idx == 0 or sh <= th:
            return "0%"
        return _fmt_pct((row_idx * (th + pad) / float(sh - th)) * 100.0, 3)

    if pose_override in (1, 2, 3):
        act_idx = pose_override
        sh_b64 = strips["static_holds_b64"][str(act_idx)]
        sz_h_1row = f"{(hold_w / svg_w) * 100.0:.4f}% 100%"
        xp_h_st = x_pct(static_hold_x0s.get(act_idx, hold_x0_default), hold_w)
        tx_l_st = 294 if act_idx == 2 else (-3 if act_idx == 3 else 0)
        tx_r_st = 294 if act_idx == 2 else (309 if act_idx == 3 else 0)
        st_lbg_l = {1: lbg_s1, 2: lbg_s2, 3: lbg_s3_left}[act_idx]
        st_lbg_r = f'<g clip-path="url(#sigWingRClip)">{lbg_s3_right}</g>' if act_idx == 3 else ""
        st_wm_r_fg = (
            f'<g transform="translate({wm_r_dx3} 0)">{wm_right_inner}</g>'
            if (act_idx == 3 and abs(wm_r_dx3) > 4.0)
            else wm_right_inner
        )
        st_right_fg = st_wm_r_fg + "".join(right_rib_parts[1:])
        if signature_theme == "light":
            st_1_b64, _, _ = _encode_id_stage_svg_strip(theme, light_border, acts=(act_idx - 1,))
            st_css = f'    svg{{{light_vars};--bg-st:url("data:image/svg+xml;base64,{st_1_b64}")}}'
        elif signature_theme == "dark":
            st_1_b64, _, _ = _encode_id_stage_svg_strip(theme, dark_border, acts=(act_idx - 1,), force_dark=True)
            st_css = f'    svg{{{dark_vars};--bg-st:url("data:image/svg+xml;base64,{st_1_b64}")}}'
        else:
            st_1_b64, _, _ = _encode_id_stage_svg_strip(
                theme, light_border, acts=(act_idx - 1,), dark_border_css_color=dark_border
            )
            st_css = (
                f'    svg{{{light_vars};--bg-st:url("data:image/svg+xml;base64,{st_1_b64}")}}\n'
                f"    @media (prefers-color-scheme:dark){{svg{{{dark_vars}}}}}"
            )

        static_svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w_i} 174" width="{svg_w_i}" height="174" role="img" aria-label="{safe_owner} // GitHub Identity Signature">
  <style>
{st_css}
    svg{{background-image:url("data:image/webp;base64,{sh_b64}"),var(--bg-st);background-repeat:no-repeat;background-size:{sz_h_1row},100% 100%;background-position:{xp_h_st} 0%,0% 0%}}
  </style>
  <defs>
    <clipPath id="sigCardClip"><rect x="18" y="36" width="538" height="132" rx="3"/></clipPath>
    <clipPath id="sigBayClip"><rect x="18" y="36" width="268" height="132"/></clipPath>
    <clipPath id="sigWingRClip"><rect x="136" y="36" width="111" height="132"/></clipPath>
    {wm_clip_defs}{glyph_defs_joined}
  </defs>
  <g clip-path="url(#sigCardClip)">
    <g transform="translate({tx_l_st} 0)"><g clip-path="url(#sigBayClip)">{st_lbg_l}</g>{left_identity_fg}</g>
    <g transform="translate({tx_r_st} 0)">{st_lbg_r}{st_right_fg}</g>
  </g>
</svg>
"""
        ET.fromstring(static_svg)
        return static_svg

    # Animated 3-act cycle: 9,000 ms = 3 acts x 3,000 ms (2,600 ms 2-wave hold + 4 x 100 ms = 400 ms cross-card roaming transition!)
    n_cels = int(strips["n_cels_per_act"])
    hold_pad = int(strips.get("hold_pad", 3))
    th_h, sh_h = int(strips["hold_th"]), int(strips["hold_sh"])
    hold_rows: dict[str, int] = {str(k): int(v) for k, v in strips["hold_rows"].items()}
    act_seqs: dict[str, Any] = strips.get("act_seqs") or {}
    crys_x0, crys_w = float(strips["crys_x0"]), float(strips["crys_w"])
    crys_pad = int(strips.get("crys_pad", 3))
    crys_ret = float(strips.get("crys_ret", 1.15))
    th_cr, sh_cr = int(strips["crys_th"]), int(strips["crys_sh"])
    cel_x0_default, cel_w = float(strips["cel_x0"]), float(strips["cel_w"])
    pad_c = int(strips["cel_pad"])
    th_c, sh_c = int(strips["cel_th"]), int(strips["cel_sh"])

    if signature_theme == "light":
        st_b64, th_st, sh_st = _encode_id_stage_svg_strip(theme, light_border, acts=(0, 1, 2), include_wipe_rows=True)
        theme_bg_css = f'svg{{{light_vars};--bg-st:url("data:image/svg+xml;base64,{st_b64}")}}'
    elif signature_theme == "dark":
        st_b64, th_st, sh_st = _encode_id_stage_svg_strip(
            theme, dark_border, acts=(0, 1, 2), include_wipe_rows=True, force_dark=True
        )
        theme_bg_css = f'svg{{{dark_vars};--bg-st:url("data:image/svg+xml;base64,{st_b64}")}}'
    else:
        st_b64, th_st, sh_st = _encode_id_stage_svg_strip(
            theme, light_border, acts=(0, 1, 2), include_wipe_rows=True, dark_border_css_color=dark_border
        )
        theme_bg_css = (
            f'svg{{{light_vars};--bg-st:url("data:image/svg+xml;base64,{st_b64}")}}\n'
            f"@media (prefers-color-scheme:dark){{svg{{{dark_vars}}}}}"
        )

    sz_cr = f"{(crys_w / svg_w) * 100.0:.4f}% {(sh_cr / float(th_cr)) * 100.0:.4f}%"
    sz_h = f"{(hold_w / svg_w) * 100.0:.4f}% {(sh_h / float(th_h)) * 100.0:.4f}%"
    sz_c = f"{(cel_w / svg_w) * 100.0:.4f}% {(sh_c / float(th_c)) * 100.0:.4f}%"
    sz_st = f"100% {(sh_st / float(th_st)) * 100.0:.4f}%"

    xp_cr = x_pct(crys_x0, crys_w)

    def pos_tuple(cr_row: int, h_row: int, c_row: int, st_row: int, cr_dy_px: float = 0.0) -> str:
        if cr_row == 0:
            p_cr = f"{xp_cr} 0%"
        else:
            y_px = cr_row * (th_cr + crys_pad) - cr_dy_px * crys_ret
            p_cr = f"{xp_cr} {_fmt_pct((y_px / float(sh_cr - th_cr)) * 100.0, 3)}"
        hx_cur = hold_row_x0s.get(h_row, hold_x0_default)
        cx_cur = cel_row_x0s.get(c_row, cel_x0_default)
        p_h = f"{x_pct(hx_cur, hold_w)} {y_pct(h_row, th_h, hold_pad, sh_h)}"
        p_c = f"{x_pct(cx_cur, cel_w)} {y_pct(c_row, th_c, pad_c, sh_c)}"
        p_st = f"0% {y_pct(st_row, th_st, 4, sh_st)}"
        return f"{p_cr},{p_h},{p_c},{p_st}"

    def act_hold_slots(act_k: int) -> list[tuple[float, float, int]]:
        """Expand unsplit `h_row` hold slots using momentum-continuous `act_seqs`."""
        seq = act_seqs.get(str(act_k)) or [[f"p{act_k}", 1]]
        master_hr = hold_rows.get(f"p{act_k}", act_k)
        entries: list[tuple[int, float]] = []
        for item in seq:
            if len(item) < 2:
                continue
            weight = float(item[1])
            if weight > 0.0:
                entries.append((hold_rows.get(str(item[0]), master_hr), weight))
        if not entries:
            entries = [(master_hr, 1.0)]
        total_w = sum(w for _, w in entries)
        slots: list[tuple[float, float, int]] = []
        cum = 0.0
        for hr, weight in entries:
            t_start = hold_ms * (cum / total_w)
            cum += weight
            t_end = hold_ms * (cum / total_w)
            if slots and slots[-1][2] == hr and abs(slots[-1][1] - t_start) <= 1e-6:
                slots[-1] = (slots[-1][0], t_end, hr)
            else:
                slots.append((t_start, t_end, hr))
        return slots

    hold_ms = float(strips.get("hold_ms", 2600))
    trans_ms = float(strips.get("trans_ms", 400))
    dt_ms = trans_ms / float(max(1, n_cels))
    act_ms = hold_ms + trans_ms             # 3,000 ms (180 ticks @ 60 Hz)
    cycle_ms = round(3 * act_ms)            # 9,000 ms (540 ticks @ 60 Hz)
    total_ticks = round(cycle_ms * 60 / 1000)
    act_ticks = total_ticks // 3
    hold_ticks = round(hold_ms * 60 / 1000)
    t1_base = hold_ticks
    t2_base = act_ticks + hold_ticks
    t3_base = 2 * act_ticks + hold_ticks

    stop_events: list[tuple[float, str]] = []
    for act_i in range(3):
        t0 = act_i * act_ms
        slots = act_hold_slots(act_i + 1)
        if act_i == 1:
            bobs = (0.0, 1.4, 2.4, 1.2, -0.6, -1.3, 0.0, 1.5, 0.7)
            sub_dt = hold_ms / float(len(bobs))
            bob_times = [bi * sub_dt for bi in range(len(bobs))]
            switch_times = [s[0] for s in slots]
            critical = {round(t, 6) for t in switch_times}
            grid = sorted({round(t, 6) for t in (switch_times + bob_times)})
            merged_times: list[float] = []
            for tt in grid:
                if not merged_times:
                    merged_times.append(tt)
                    continue
                if tt - merged_times[-1] < 20.0 - 1e-6:
                    if tt in critical and merged_times[-1] not in critical:
                        merged_times[-1] = tt
                    continue
                merged_times.append(tt)
            for tt in merged_times:
                hr = slots[0][2]
                for s_start, _s_end, shr in slots:
                    if s_start <= tt + 1e-6:
                        hr = shr
                    else:
                        break
                bi = min(len(bobs) - 1, int((tt + 1e-6) / sub_dt))
                stop_events.append((t0 + tt, pos_tuple(1, hr, 0, 1, bobs[bi])))
        else:
            for s_start, _s_end, hr in slots:
                stop_events.append((t0 + s_start, pos_tuple(0, hr, 0, act_i)))

        for ci in range(n_cels):
            tc = t0 + hold_ms + ci * dt_ms
            if ci == 0:
                st_i = act_i
            elif ci == 1 and n_cels >= 3:
                st_i = 3 + 2 * act_i
            elif ci == 2 and n_cels >= 4:
                st_i = 4 + 2 * act_i
            else:
                st_i = (act_i + 1) % 3
            cel_row = 1 + act_i * n_cels + ci
            stop_events.append((tc, pos_tuple(0, 0, cel_row, st_i)))

    stop_events.append((float(cycle_ms), pos_tuple(0, hold_rows.get("p1", 1), 0, 0)))
    stop_events.sort(key=lambda ev: ev[0])
    kf_stops: list[str] = []
    last_t = -1e9
    for t_ms, pos in stop_events:
        if t_ms <= last_t + 1e-6:
            continue
        if abs(t_ms) < 1e-6:
            pct = "0%"
        elif abs(t_ms - cycle_ms) < 1e-6:
            pct = "100%"
        else:
            pct = f"{(t_ms / float(cycle_ms)) * 100.0:.3f}%"
        kf_stops.append(f"{pct}{{background-position:{pos}}}")
        last_t = t_ms

    def compact_wipe_kf(f0: int, f1: int) -> str:
        return (
            f"0%{{clip-path:polygon(118% 0%,130% 0%,118% 100%,106% 100%)}}"
            f"{pct_f(f0, total_ticks)}{{clip-path:polygon(118% 0%,130% 0%,118% 100%,106% 100%);animation-timing-function:cubic-bezier(.16,1,.3,1)}}"
            f"{pct_f(f1, total_ticks)}{{clip-path:polygon(-16% 0%,130% 0%,118% 100%,-28% 100%)}}"
            f"100%{{clip-path:polygon(-16% 0%,130% 0%,118% 100%,-28% 100%)}}"
        )

    def compact_sweep_kf(f0: int, f1: int, x_start: int, x_end: int) -> str:
        tail = (
            f"{pct_f(f1 + 1, total_ticks)}{{transform:translateX({x_end}px);opacity:0}}"
            if f1 + 1 < total_ticks
            else ""
        )
        return (
            f"0%{{transform:translateX({x_start}px);opacity:0}}"
            f"{pct_f(f0 - 1, total_ticks)}{{transform:translateX({x_start}px);opacity:0}}"
            f"{pct_f(f0, total_ticks)}{{transform:translateX({x_start}px);opacity:1;animation-timing-function:cubic-bezier(.16,1,.3,1)}}"
            f"{pct_f(f1, total_ticks)}{{transform:translateX({x_end}px);opacity:1}}"
            f"{tail}"
            f"100%{{transform:translateX({x_end}px);opacity:0}}"
        )

    esc_star_fg = (
        f'<g class="sig-esc-star">'
        f"{star4_poly(0, 0, 14.5, 4.2, theme.stage_light)}"
        f"{star4_poly(0, 0, 9.5, 2.7, theme.accent)}"
        f"</g>"
    )
    act_dur = round(act_ms)

    # Two-Wing Modular Docking, Act III Center Cleave & Act III->I Magnetic Re-Dock (`sigWingL` + `sigWingR`)
    wing_l_kf = (
        "0%{transform:translate(0,0);opacity:1}"
        "28.0%{transform:translate(0,0);opacity:1;animation-timing-function:cubic-bezier(.4,0,1,1)}"
        "29.4%{transform:translate(-26px,0);opacity:0}"
        "31.9%{transform:translate(320px,0);opacity:0;animation-timing-function:cubic-bezier(.22,1.28,.36,1)}"
        "33.8%{transform:translate(294px,0);opacity:1}"
        "61.4%{transform:translate(294px,0);opacity:1;animation-timing-function:cubic-bezier(.4,0,1,1)}"
        "62.7%{transform:translate(256px,0);opacity:0}"
        "64.6%{transform:translate(-26px,0);opacity:0;animation-timing-function:cubic-bezier(.22,1.28,.36,1)}"
        "66.8%{transform:translate(-3px,0);opacity:1}"
        "98.9%{transform:translate(-3px,0);opacity:1;animation-timing-function:ease-out}"
        "99.2%{transform:translate(-3.5px,-3.6px);opacity:1;animation-timing-function:ease-in-out}"
        "99.7%{transform:translate(.8px,1.2px);opacity:1}"
        "100%{transform:translate(0,0);opacity:1}"
    )
    wing_r_kf = (
        "0%{transform:translate(0,0);opacity:1}"
        "28.0%{transform:translate(0,0);opacity:1;animation-timing-function:cubic-bezier(.4,0,1,1)}"
        "29.4%{transform:translate(-26px,0);opacity:0}"
        "31.9%{transform:translate(320px,0);opacity:0;animation-timing-function:cubic-bezier(.22,1.28,.36,1)}"
        "33.8%{transform:translate(294px,0);opacity:1}"
        "61.4%{transform:translate(294px,0);opacity:1;animation-timing-function:cubic-bezier(.4,0,1,1)}"
        "62.8%{transform:translate(322px,0);opacity:0}"
        "64.6%{transform:translate(330px,0);opacity:0;animation-timing-function:cubic-bezier(.22,1.28,.36,1)}"
        "66.8%{transform:translate(309px,0);opacity:1}"
        "94.2%{transform:translate(309px,0);opacity:1;animation-timing-function:cubic-bezier(.4,0,1,1)}"
        "95.4%{transform:translate(274px,0);opacity:0}"
        "97.8%{transform:translate(34px,0);opacity:0;animation-timing-function:cubic-bezier(.16,1,.3,1)}"
        "98.9%{transform:translate(0,0);opacity:1;animation-timing-function:ease-out}"
        "99.2%{transform:translate(-3.5px,-3.6px);opacity:1;animation-timing-function:ease-in-out}"
        "99.7%{transform:translate(.8px,1.2px);opacity:1}"
        "100%{transform:translate(0,0);opacity:1}"
    )
    star_esc_kf = (
        "0%{transform:translate(332px,96px) scale(0) rotate(0deg);opacity:0}"
        "26.8%{transform:translate(332px,96px) scale(0) rotate(0deg);opacity:0;animation-timing-function:cubic-bezier(.2,1.4,.4,1)}"
        "27.9%{transform:translate(322px,90px) scale(1.06) rotate(35deg);opacity:1}"
        "29.1%{transform:translate(272px,68px) scale(1.16) rotate(105deg);opacity:1}"
        "30.5%{transform:translate(188px,44px) scale(1.22) rotate(195deg);opacity:1}"
        "32.0%{transform:translate(248px,48px) scale(1.08) rotate(265deg);opacity:1}"
        "33.3%{transform:translate(284px,54px) scale(.35) rotate(320deg);opacity:0}"
        "100%{transform:translate(284px,54px) scale(0) rotate(320deg);opacity:0}"
    )

    id_top_css = (
        f"{theme_bg_css}\n"
        f'svg{{background-image:url("data:image/webp;base64,{strips["crys_b64"]}"),url("data:image/webp;base64,{strips["holds_b64"]}"),url("data:image/webp;base64,{strips["cels_b64"]}"),var(--bg-st);background-repeat:no-repeat;background-size:{sz_cr},{sz_h},{sz_c},{sz_st};background-position:{pos_tuple(0, hold_rows.get("p1", 1), 0, 0)}}}\n'
        f'@keyframes sig_bg{{{"".join(kf_stops)}}}\n'
        f"@keyframes sigWingL{{{wing_l_kf}}}\n"
        f"@keyframes sigWingR{{{wing_r_kf}}}\n"
        f"{extra_wm_r_kf}"
        f"@keyframes sigStarEsc{{{star_esc_kf}}}\n"
        "@keyframes sigVis1{0%{visibility:visible}30.5%{visibility:hidden}97.6%{visibility:visible}100%{visibility:visible}}\n"
        "@keyframes sigVis2{0%{visibility:hidden}30.5%{visibility:visible}63.6%{visibility:hidden}100%{visibility:hidden}}\n"
        "@keyframes sigVis3{0%{visibility:hidden}63.6%{visibility:visible}95.5%{visibility:hidden}100%{visibility:hidden}}\n"
        "@keyframes sigPlA{0%{transform:translate(0,0)}46%{transform:translate(-9px,-2px)}100%{transform:translate(0,0)}}\n"
        "@keyframes sigPlB{0%{transform:translate(0,0)}54%{transform:translate(10px,2.5px)}100%{transform:translate(0,0)}}\n"
        "@keyframes sigShA{0%{transform:translate(0,0);opacity:.2}38%{transform:translate(7px,-23px);opacity:.34}74%{transform:translate(-3px,11px);opacity:.17}100%{transform:translate(0,0);opacity:.2}}\n"
        "@keyframes sigShB{0%{transform:translate(0,0);opacity:.29}34%{transform:translate(-5px,18px);opacity:.17}70%{transform:translate(6px,-21px);opacity:.34}100%{transform:translate(0,0);opacity:.29}}\n"
        "@keyframes sigShX1{0%{transform:translate(0,0);opacity:.22}48%{transform:translate(6px,10px);opacity:.34}100%{transform:translate(0,0);opacity:.22}}\n"
        "@keyframes sigShX2{0%{transform:translate(0,0);opacity:.26}52%{transform:translate(-6px,-10px);opacity:.16}100%{transform:translate(0,0);opacity:.26}}\n"
        "@keyframes sigRotA{0%{transform:rotate(0deg) scale(1)}34%{transform:rotate(52deg) scale(1.18)}52%{transform:rotate(44deg) scale(.93)}86%{transform:rotate(94deg) scale(1.06)}100%{transform:rotate(90deg) scale(1)}}\n"
        "@keyframes sigRotB{0%{transform:rotate(0deg) scale(.86);opacity:.72}46%{transform:rotate(-54deg) scale(1.26);opacity:1}100%{transform:rotate(-90deg) scale(.86);opacity:.72}}\n"
        "@keyframes sigRetIn{0%{transform:rotate(-45deg) scale(.84)}28%{transform:rotate(6deg) scale(1.12)}44%{transform:rotate(0deg) scale(1)}76%{transform:rotate(0deg) scale(1.04)}100%{transform:rotate(45deg) scale(.84)}}\n"
        "@keyframes sigRetCal{0%{transform:scale(1.22);opacity:.4}32%{transform:scale(.88);opacity:.9}50%{transform:scale(.95);opacity:.74}100%{transform:scale(1.22);opacity:.4}}\n"
        "@keyframes sigRetRng{0%{transform:rotate(0deg) scale(.92);opacity:.22}50%{transform:rotate(-45deg) scale(1.08);opacity:.48}100%{transform:rotate(-90deg) scale(.92);opacity:.22}}\n"
        ".sig-id-L,.sig-id-R{transform:translate(0,0)}"
        ".sig-lbg2,.sig-lbg3{visibility:hidden}"
        ".sig-esc-star{opacity:0;transform:translate(332px,96px) scale(0)}"
    )

    id_boot_css = (
        f"svg{{animation:sig_bg {cycle_ms}ms steps(1,end) 0ms infinite}}"
        f".sig-id-L{{animation:sigWingL {cycle_ms}ms linear 0ms infinite}}"
        f".sig-id-R{{animation:sigWingR {cycle_ms}ms linear 0ms infinite}}"
        f"{extra_wm_r_boot}"
        f".sig-esc-star{{animation:sigStarEsc {cycle_ms}ms linear 0ms infinite}}"
        f".sig-lbg1{{animation:sigVis1 {cycle_ms}ms steps(1,end) 0ms infinite}}"
        f".sig-lbg2{{animation:sigVis2 {cycle_ms}ms steps(1,end) 0ms infinite}}"
        f".sig-lbg3{{animation:sigVis3 {cycle_ms}ms steps(1,end) 0ms infinite}}"
        f".sig-pl-a{{animation:sigPlA {act_dur}ms ease-in-out 0ms infinite}}"
        f".sig-pl-b{{animation:sigPlB {act_dur}ms ease-in-out 0ms infinite}}"
        f".sig-bm-a{{animation:sigShA {act_dur}ms ease-in-out 0ms infinite}}"
        f".sig-bm-b{{animation:sigShB {act_dur}ms ease-in-out 0ms infinite}}"
        f".sig-bm-x1{{animation:sigShX1 {act_dur}ms ease-in-out 0ms infinite}}"
        f".sig-bm-x2{{animation:sigShX2 {act_dur}ms ease-in-out 0ms infinite}}"
        f".sig-st-a{{animation:sigRotA {act_dur}ms cubic-bezier(.34,1.24,.54,1) 0ms infinite}}"
        f".sig-st-b{{animation:sigRotB {act_dur}ms ease-in-out 0ms infinite}}"
        f".sig-ret-in{{animation:sigRetIn {act_dur}ms cubic-bezier(.26,1.18,.48,1) 0ms infinite}}"
        f".sig-ret-cal{{animation:sigRetCal {act_dur}ms ease-in-out 0ms infinite}}"
        f".sig-ret-rng{{animation:sigRetRng {act_dur}ms linear 0ms infinite}}"
        "@media (prefers-reduced-motion:reduce){"
        "svg,.sig-id-L,.sig-id-R,.sig-wm-r,.sig-lbg1,.sig-pl-a,.sig-pl-b,.sig-bm-a,.sig-bm-b,.sig-bm-x1,.sig-bm-x2,.sig-st-a,.sig-st-b,.sig-ret-in,.sig-ret-cal,.sig-ret-rng{animation:none!important;transform:none!important;opacity:1!important;visibility:visible!important}"
        ".sig-esc-star,.sig-lbg2,.sig-lbg3{display:none!important}"
        "}"
    )

    # Zero <image>, <title>, or <desc> tags: 100% pure Discourse UploadCreator::ALLOWED_SVG_ELEMENTS!
    id_svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w_i} 174" width="{svg_w_i}" height="174" role="img" aria-label="{safe_owner} // GitHub Identity Signature">'
        f"<style>{id_top_css}</style>"
        f'<defs><clipPath id="sigCardClip"><rect x="18" y="36" width="538" height="132" rx="3"/></clipPath>'
        f'<clipPath id="sigBayClip"><rect x="18" y="36" width="268" height="132"/></clipPath>'
        f'<clipPath id="sigWingRClip"><rect x="136" y="36" width="111" height="132"/></clipPath>'
        f"{wm_clip_defs}{glyph_defs_joined}</defs>"
        f'<g clip-path="url(#sigCardClip)">'
        f'<g class="sig-id-L"><g clip-path="url(#sigBayClip)">'
        f'<g class="sig-lbg1">{lbg_s1}</g><g class="sig-lbg2">{lbg_s2}</g><g class="sig-lbg3">{lbg_s3_left}</g>'
        f"</g>{left_identity_fg}</g>"
        f'<g class="sig-id-R"><g class="sig-lbg3" clip-path="url(#sigWingRClip)">{lbg_s3_right}</g>{right_identity_fg}</g>'
        f"</g>{esc_star_fg}<style>{id_boot_css}</style></svg>\n"
    )
    ET.fromstring(id_svg)
    return id_svg


def _find_headless_browser() -> str | None:
    for cand in (
        os.environ.get("CHROME_BIN", ""),
        shutil.which("google-chrome") or "",
        shutil.which("google-chrome-stable") or "",
        shutil.which("chromium") or "",
        shutil.which("chromium-browser") or "",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ):
        if cand and Path(cand).is_file():
            return cand
    return None


def write_signature_output(sig_svg: str, out_path: Path) -> None:
    """Write signature card as .svg (animated or static) or rasterized static .png / .webp (<=700x220 px)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ext = out_path.suffix.lower()
    if ext == ".svg":
        out_path.write_text(sig_svg, encoding="utf-8")
        return
    if ext not in (".png", ".webp"):
        raise ValueError(f"Unsupported --signature-output extension {ext!r}; expected .svg, .png, or .webp")

    browser = _find_headless_browser()
    if browser is None:
        raise RuntimeError(f"Headless Chrome/Chromium is required to rasterize {out_path.name} ({ext})")

    root = ET.fromstring(sig_svg)
    w_px = int(float(root.attrib.get("width", "680")))
    h_px = int(float(root.attrib.get("height", "180")))

    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        svg_p = td_p / "sig.svg"
        htm_p = td_p / "sig.html"
        shot_p = td_p / f"sig{ext}"
        udir = td_p / "profile"
        svg_p.write_text(sig_svg, encoding="utf-8")
        htm_p.write_text(
            '<!doctype html><meta charset="utf-8">'
            f'<style>html,body{{margin:0;padding:0;width:{w_px}px;height:{h_px}px;overflow:hidden;background:transparent;}}'
            f'img{{width:{w_px}px;height:{h_px}px;display:block;}}</style>'
            '<img src="sig.svg"/>',
            encoding="utf-8",
        )
        subprocess.run(
            [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--hide-scrollbars",
                "--default-background-color=00000000",
                "--force-device-scale-factor=1",
                f"--user-data-dir={udir}",
                f"--window-size={w_px},{h_px}",
                f"--screenshot={shot_p}",
                htm_p.as_uri(),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        shutil.copy2(shot_p, out_path)


def main() -> None:
    ap = argparse.ArgumentParser(description="Render Low-Poly Constructivist 3-Plate GitHub Profile SVG.")
    ap.add_argument("--owner", default=os.environ.get("GITHUB_REPOSITORY_OWNER", ""), help="GitHub username")
    ap.add_argument("--config", type=Path, default=None, help="Optional profile.toml path")
    ap.add_argument("--character", default=None, help="Override variant id or 'daily'")
    ap.add_argument("--date", default=None, help="UTC date YYYY-MM-DD for deterministic rotation")
    ap.add_argument("--stats-json", type=Path, default=None, help="Optional pre-fetched stats JSON path")
    ap.add_argument("--cjk-font", default=None, help="Optional path to CJK TrueType/OpenType font")
    ap.add_argument("--static-plate", type=int, choices=(1, 2, 3), default=None, help="Render single static plate")
    ap.add_argument("--output", type=Path, default=None, help="Output 1040x430 profile SVG path")
    ap.add_argument(
        "--signature-output",
        type=Path,
        action="append",
        default=None,
        help="Optional 680x180 forum signature output path (.svg, .png, or .webp; repeatable)",
    )
    ap.add_argument(
        "--signature-dark-output",
        type=Path,
        action="append",
        default=None,
        help="Optional 680x180 always-dark forum signature output path (.svg, .png, or .webp; repeatable)",
    )
    ap.add_argument(
        "--identity-signature-output",
        type=Path,
        action="append",
        default=None,
        help="Optional <=200KB pure-<path> 680x174 2.5D evergreen identity signature output path (.svg, .png, or .webp; repeatable)",
    )
    ap.add_argument(
        "--identity-signature-dark-output",
        type=Path,
        action="append",
        default=None,
        help="Optional always-dark <=200KB pure-<path> 680x174 2.5D evergreen identity signature output path (.svg, .png, or .webp; repeatable)",
    )
    ap.add_argument(
        "--signature-theme",
        choices=("auto", "light", "dark"),
        default="auto",
        help="Color theme for --signature-output / --identity-signature-output: 'auto' (prefers-color-scheme), 'light', or 'dark'",
    )
    ap.add_argument("--signature-pose", type=int, choices=(1, 2, 3), default=None, help="Optional pose override (1..3) for signature")
    args = ap.parse_args()

    has_any_output = bool(
        args.output
        or args.signature_output
        or args.signature_dark_output
        or args.identity_signature_output
        or args.identity_signature_dark_output
    )
    if not has_any_output:
        raise SystemExit(
            "At least one of --output, --signature-output, --signature-dark-output, "
            "--identity-signature-output, or --identity-signature-dark-output must be specified"
        )

    owner = args.owner.strip()
    if not OWNER_RE.match(owner):
        raise SystemExit(f"Invalid or missing GitHub --owner / GITHUB_REPOSITORY_OWNER: {owner!r}")

    cfg = load_profile_config(args.config)
    sync_date = dt.date.fromisoformat(args.date) if args.date else dt.datetime.now(TZ_UTC).date()
    variant_id = select_variant(cfg, owner, sync_date, args.character)

    needs_telemetry = bool(args.output or args.signature_output or args.signature_dark_output or cfg.ribbons is None)
    if args.stats_json is not None:
        stats = json.loads(args.stats_json.read_text(encoding="utf-8"))
    elif needs_telemetry:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or None
        stats = fetch_github_stats(owner, token=token, extra_orgs=cfg.orgs)
    else:
        stats = {}

    if args.output is not None:
        svg = build_svg(
            owner=owner,
            variant_id=variant_id,
            stats=stats,
            sync_date=sync_date,
            cfg=cfg,
            static_plate=args.static_plate,
            cjk_font_path=args.cjk_font,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(svg, encoding="utf-8")
        print(f"Rendered {variant_id} for {owner} -> {args.output} ({len(svg.encode('utf-8')):,} bytes)")

    if args.signature_output:
        sig_svg = build_signature_svg(
            owner=owner,
            variant_id=variant_id,
            stats=stats,
            sync_date=sync_date,
            cfg=cfg,
            pose_override=args.signature_pose,
            signature_theme=args.signature_theme,
            cjk_font_path=args.cjk_font,
        )
        for sig_p in args.signature_output:
            write_signature_output(sig_svg, sig_p)
            print(f"Rendered 680x180 signature ({variant_id}, theme={args.signature_theme}) -> {sig_p} ({sig_p.stat().st_size:,} bytes)")

    if args.signature_dark_output:
        sig_dark_svg = build_signature_svg(
            owner=owner,
            variant_id=variant_id,
            stats=stats,
            sync_date=sync_date,
            cfg=cfg,
            pose_override=args.signature_pose,
            signature_theme="dark",
            cjk_font_path=args.cjk_font,
        )
        for sig_dp in args.signature_dark_output:
            write_signature_output(sig_dark_svg, sig_dp)
            print(f"Rendered 680x180 signature ({variant_id}, theme=dark) -> {sig_dp} ({sig_dp.stat().st_size:,} bytes)")

    if args.identity_signature_output:
        id_svg = build_identity_signature_svg(
            owner=owner,
            variant_id=variant_id,
            cfg=cfg,
            stats=stats,
            sync_date=sync_date,
            pose_override=args.signature_pose,
            signature_theme=args.signature_theme,
            cjk_font_path=args.cjk_font,
        )
        for id_p in args.identity_signature_output:
            write_signature_output(id_svg, id_p)
            print(f"Rendered 626x174 identity signature ({variant_id}, theme={args.signature_theme}) -> {id_p} ({id_p.stat().st_size:,} bytes)")

    if args.identity_signature_dark_output:
        id_dark_svg = build_identity_signature_svg(
            owner=owner,
            variant_id=variant_id,
            cfg=cfg,
            stats=stats,
            sync_date=sync_date,
            pose_override=args.signature_pose,
            signature_theme="dark",
            cjk_font_path=args.cjk_font,
        )
        for id_dp in args.identity_signature_dark_output:
            write_signature_output(id_dark_svg, id_dp)
            print(f"Rendered 626x174 identity signature ({variant_id}, theme=dark) -> {id_dp} ({id_dp.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
