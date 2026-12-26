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
    title_label: str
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
        title_label="01 · GEMINI // IRIDESCENT CONSTRUCTIVISM",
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
    allowed_keys = {"wordmark_svg", "ribbons", "character", "roster"}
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
            ribbons_pair = (r_list[0], "OPEN SOURCE // ARCHITECTURE")
        elif len(r_list) >= 2:
            ribbons_pair = (r_list[0], r_list[1])

    character = str(data.get("character", "01_gemini")).strip()
    if character != "daily" and character not in ALL_VARIANTS:
        raise ValueError(f"character must be 'daily' or one of {ALL_VARIANTS}, got {character!r}")

    roster = tuple(str(x).strip() for x in data.get("roster", DEFAULT_ROSTER))
    if not roster or any(v not in ALL_VARIANTS for v in roster):
        raise ValueError(f"roster entries must be non-empty subset of {ALL_VARIANTS}, got {roster!r}")

    return ProfileConfig(
        wordmark_svg_content=wm_content,
        ribbons=ribbons_pair,
        character=character,
        roster=roster,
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
        s = f"{val:.{ndigits}f}".rstrip("0").rstrip(".")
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


def build_wipe_keyframes(f_start: int, f_end: int, total: int = 720) -> str:
    dur = max(1, f_end - f_start)
    lines = [
        "0% { clip-path: polygon(118% 0%, 130% 0%, 118% 100%, 106% 100%); }",
        f"{pct_f(f_start - 0.1, total)} {{ clip-path: polygon(118% 0%, 130% 0%, 118% 100%, 106% 100%); }}",
    ]
    for step in range(0, 15):
        u = step / 14.0
        eased = 1.0 - (1.0 - u) ** 2.6
        f_cur = f_start + u * dur
        x_top = 118.0 - 134.0 * eased
        x_bot = x_top - 12.0
        lines.append(
            f"{pct_f(f_cur, total)} {{ clip-path: polygon({x_top:.2f}% 0%, 130% 0%, 118% 100%, {x_bot:.2f}% 100%); }}"
        )
    lines.append("100% { clip-path: polygon(-16% 0%, 130% 0%, 118% 100%, -28% 100%); }")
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
            for k in range(1, 23):
                tau = k / 22.0
                pts.append((reopen_f + k * 2.0, dx_from * ((1.0 - tau) ** 2.8)))
        pts.append((float(total), 0.0))
    else:
        assert enter_f is not None
        pts.append((0.0, dx_from))
        pts.append((enter_f - 0.2, dx_from))
        for k in range(1, 25):
            tau = k / 24.0
            pts.append((enter_f + k * 2.0, dx_from * ((1.0 - tau) ** 2.8)))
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
            for k in range(1, 17):
                u = k / 16.0
                eased = 1.0 - (1.0 - u) ** 3.0
                pts.append((reopen_f + k, min(1.0, u * 1.8), dx_enter * (1.0 - eased)))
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
    total: int = 720, mirrored: bool = False, enter_f: float = 222.0, exit_f: float = 420.0
) -> str:
    dx0 = 26.0 if mirrored else -26.0
    pts: list[tuple[float, float, float, float]] = [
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
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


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


def fetch_github_stats(owner: str, token: str | None = None) -> dict[str, Any]:
    """Fetch orthogonal GitHub profile telemetry with 1:1 public profile contribution calendar."""
    pub_cal = fetch_public_contribution_calendar(owner)

    if token:
        query = """
        query($login: String!) {
          user(login: $login) {
            login
            name
            bio
            createdAt
            followers { totalCount }
            contributionsCollection {
              contributionCalendar {
                totalContributions
                weeks {
                  contributionDays {
                    date
                    contributionCount
                    contributionLevel
                  }
                }
              }
            }
            repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, orderBy: {field: STARGAZERS, direction: DESC}) {
              totalCount
              nodes {
                name
                description
                stargazerCount
                forkCount
                pushedAt
                primaryLanguage { name }
                repositoryTopics(first: 8) { nodes { topic { name } } }
                languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
                  edges { size node { name } }
                }
              }
            }
          }
        }
        """
        res = _http_json("https://api.github.com/graphql", token=token, payload={"query": query, "variables": {"login": owner}})
        user = (res.get("data") or {}).get("user")
        if user:
            repos_nodes = (user.get("repositories") or {}).get("nodes") or []
            total_stars = sum(int(r.get("stargazerCount") or 0) for r in repos_nodes)
            total_forks = sum(int(r.get("forkCount") or 0) for r in repos_nodes)
            lang_totals: dict[str, int] = {}
            topic_counts: dict[str, int] = {}
            top_repos: list[dict[str, Any]] = []

            for r in repos_nodes:
                rname = str(r.get("name") or "")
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
                if rname.lower() != owner.lower():
                    top_repos.append({
                        "name": rname,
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

            return {
                "source": "graphql",
                "owner": owner,
                "bio": str(user.get("bio") or ""),
                "followers": int((user.get("followers") or {}).get("totalCount") or 0),
                "own_repos": int((user.get("repositories") or {}).get("totalCount") or len(repos_nodes)),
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

    # Zero-token public mode: public REST repos + real 1Y public contribution calendar
    q_owner = urllib.parse.quote(owner)
    u_info = _http_json(f"https://api.github.com/users/{q_owner}", token=token)
    repos = _http_json(f"https://api.github.com/users/{q_owner}/repos?per_page=100&sort=pushed", token=token)
    own_repos = [r for r in repos if not r.get("fork")]
    total_stars = sum(int(r.get("stargazers_count") or 0) for r in own_repos)
    total_forks = sum(int(r.get("forks_count") or 0) for r in own_repos)

    topic_counts = {}
    lang_weights: dict[str, int] = {}
    top_repos = []
    for r in own_repos:
        rname = str(r.get("name") or "")
        r_topics = [str(t).upper() for t in (r.get("topics") or []) if t]
        for tp in r_topics:
            topic_counts[tp] = topic_counts.get(tp, 0) + 1
        lang = str(r.get("language") or "")
        sz_kb = max(1, int(r.get("size") or 1))
        if lang:
            lang_weights[lang] = lang_weights.get(lang, 0) + sz_kb * 1024
        if rname.lower() != owner.lower():
            top_repos.append({
                "name": rname,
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
    bio = " ".join(str(stats.get("bio") or "").split())
    if bio and ge.can_render_all(bio):
        chunks = [c.strip().upper() for c in re.split(r"(?:\/\/|\||;|·|—|\n)", bio) if c.strip()]
        if len(chunks) >= 2:
            return chunks[0], chunks[1]
        if len(chunks) == 1 and len(chunks[0]) <= 38:
            topics = [str(t).upper() for t in (stats.get("topics") or [])[:2]]
            line2 = "  //  ".join(topics) if topics else "OPEN SOURCE  //  SYSTEMS"
            return chunks[0], line2

    topics = [str(t).upper() for t in (stats.get("topics") or []) if t]
    langs = [str(k).upper() for k, _ in (stats.get("languages") or []) if k]
    line1 = "  //  ".join(topics[:2]) if len(topics) >= 2 else ("  //  ".join(langs[:2]) or "OPEN SOURCE  //  ENGINEERING")
    line2 = "  //  ".join(topics[2:4]) if len(topics) >= 4 else ("  //  ".join(langs[2:4]) or "SOFTWARE ARCHITECTURE  //  RESEARCH")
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
            r_tps = [str(t).upper() for t in (r.get("topics") or []) if t]
            if r_tps:
                desc = "Topics: " + " · ".join(r_tps[:3])
            elif str(r.get("name") or "—") == "—":
                desc = "—"
            else:
                desc = "Open-source research & engineering repository"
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

    topics = [str(t).upper() for t in (stats.get("topics") or []) if t]
    if topics:
        topic_line = "TOPICS // " + " · ".join(topics[:4])
    else:
        langs_seen: list[str] = []
        for r in raw_repos:
            lu = str(r.get("language") or "").upper()
            if lu and lu not in ("—", "CODE") and lu not in langs_seen:
                langs_seen.append(lu)
        topic_line = "STACK // " + (" · ".join(langs_seen) or "OPEN SOURCE")

    foot_x, foot_w = (686.0, 326.0) if mirrored else (28.0, 312.0)
    parts.append(f'<rect x="{foot_x:.1f}" y="388" width="{foot_w:.0f}" height="1.5" fill="{theme.ink_primary}"/>')
    parts.append(
        ge.text_g(topic_line, foot_x, 407, 10.0, theme.ink_secondary, "mono", tracking_em=0.02, max_w=foot_w, min_condense=0.80)[0]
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
    v1_files = sorted(cel_dir.glob("v1_*.webp"))
    n_per_trans = len(v1_files) if v1_files else N_PER_TRANS
    meta_path = cel_dir / "meta.json"
    cels_meta: dict[str, list[int]] = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}

    vid_keys: list[str] = []
    b64_vid: dict[str, str] = {}
    if static_plate is None:
        for v_idx in (1, 2, 3):
            for c_idx in range(n_per_trans):
                vk = f"v{v_idx}_{c_idx:02d}"
                vid_keys.append(vk)
                b64_vid[vk] = base64.b64encode((cel_dir / f"{vk}.webp").read_bytes()).decode("ascii")

    # Authentic 2-koma anime rhythm (70ms/cel = 1.40s per 20-cel transition, 15.0s total 3-act cycle; 3.60s hold/plate)
    if n_per_trans >= 18:
        act_ticks = 300
        dt_cel = 4.2
    else:
        act_ticks = 240
        dt_cel = 3.0
    total_ticks = 3 * act_ticks
    cycle_ms = round(total_ticks * 1000.0 / 60.0)
    trans_ticks = round(n_per_trans * dt_cel)
    t1_base = act_ticks - trans_ticks
    t2_base = 2 * act_ticks - trans_ticks
    t3_base = 3 * act_ticks - trans_ticks
    t1_end = t1_base + trans_ticks
    t2_end = t2_base + trans_ticks
    t3_end = t3_base + trans_ticks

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
        anim_css = "\n    ".join(rules)
    else:
        vis_kf_blocks = [
            f"    @keyframes vis_p1 {{ {build_vis_step([(0.0, float(t1_base)), (float(t3_end), float(total_ticks))], total=total_ticks)} }}",
            f"    @keyframes vis_p2 {{ {build_vis_step([(float(t1_end), float(t2_base))], total=total_ticks)} }}",
            f"    @keyframes vis_p3 {{ {build_vis_step([(float(t2_end), float(t3_base))], total=total_ticks)} }}",
        ]
        vis_cls_blocks = [
            f"    .vis-p1 {{ animation: vis_p1 {cycle_ms}ms steps(1, end) 0ms infinite; }}",
            f"    .vis-p2 {{ animation: vis_p2 {cycle_ms}ms steps(1, end) 0ms infinite; }}",
            f"    .vis-p3 {{ animation: vis_p3 {cycle_ms}ms steps(1, end) 0ms infinite; }}",
        ]
        for v_idx, t_base in ((1, float(t1_base)), (2, float(t2_base)), (3, float(t3_base))):
            for c_idx in range(n_per_trans):
                vk = f"v{v_idx}_{c_idx:02d}"
                f0 = t_base + c_idx * dt_cel
                vis_kf_blocks.append(f"    @keyframes vis_{vk} {{ {build_vis_step([(f0, f0 + dt_cel)], total=total_ticks)} }}")
                vis_cls_blocks.append(f"    .vis-{vk} {{ animation: vis_{vk} {cycle_ms}ms steps(1, end) 0ms infinite; }}")

        vis_kfs = "\n".join(vis_kf_blocks)
        vis_clss = "\n".join(vis_cls_blocks)
        hide_all_vids = ", ".join(f".vis-{vk}" for vk in vid_keys)

        p2_l_enter = -20.0 if mirrored_p2 else -24.0
        p2_r_enter = 24.0 if mirrored_p2 else 20.0
        p2_in = max(t1_base + 41, t1_end - 8)
        p3_in = max(t2_base + 41, t2_end - 8)
        p1_reopen = min(total_ticks - 19, max(t3_base + 35, t3_end - 12))
        wipe_span = round(trans_ticks * 0.68)

        anim_css = f"""
{vis_kfs}

    @keyframes wipeP2    {{ {build_wipe_keyframes(t1_base + 8, t1_base + 8 + wipe_span, total=total_ticks)} }}
    @keyframes wipeP3    {{ {build_wipe_keyframes(t2_base + 8, t2_base + 8 + wipe_span, total=total_ticks)} }}
    @keyframes wipeP1Top {{ {build_wipe_keyframes(t3_base + 8, t3_base + 8 + wipe_span, total=total_ticks)} }}

    @keyframes haloP1     {{ {build_bg_parallax_kf(None, -48.0, start_at_rest=True, reopen_f=t3_base + 14, total=total_ticks)} }}
    @keyframes beamP2     {{ {build_bg_parallax_kf(t1_base + 14, 48.0 if mirrored_p2 else -48.0, total=total_ticks)} }}
    @keyframes mandorlaP3 {{ {build_bg_parallax_kf(t2_base + 14, 52.0, total=total_ticks)} }}
    @keyframes crystalP2  {{ {build_p2_crystal_kf(total=total_ticks, mirrored=mirrored_p2, enter_f=float(t1_end), exit_f=float(t2_base))} }}

    @keyframes p1L {{ {build_panel_slide_kf(None, t1_base - 8, -24.0, start_visible=True, reopen_f=p1_reopen, total=total_ticks)} }}
    @keyframes p1R {{ {build_panel_slide_kf(None, t1_base - 8, 24.0, start_visible=True, reopen_f=p1_reopen + 2, total=total_ticks)} }}
    @keyframes p2L {{ {build_panel_slide_kf(p2_in, t2_base - 8, p2_l_enter, total=total_ticks)} }}
    @keyframes p2R {{ {build_panel_slide_kf(p2_in + 2, t2_base - 8, p2_r_enter, total=total_ticks)} }}
    @keyframes p3L {{ {build_panel_slide_kf(p3_in, t3_base - 8, -22.0, total=total_ticks)} }}
    @keyframes p3R {{ {build_panel_slide_kf(p3_in + 2, t3_base - 8, 22.0, total=total_ticks)} }}

{vis_clss}

    .p2-reticle  {{ animation: vis_p2     {cycle_ms}ms steps(1, end) 0ms infinite; }}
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
      .vis-p2, .vis-p3, {hide_all_vids}, .p2-reticle, .p2-crystal,
      .bg-p2, .bg-p3, .bg-p1-top, .p2-l, .p2-r, .p3-l, .p3-r {{ display: none !important; }}
    }}
"""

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
    imgs_defs = "\n    ".join(defs_list)

    hold_stage = "\n      ".join(
        f'<g class="vis-{k}" transform="translate({hold_tx[k]:.2f} {ty_hold:.2f}) scale({s_hold:.4f})"><use href="#cel_{k}"/></g>'
        for k in ("p1", "p2", "p3")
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
  <title id="cvTitle">{safe_owner} — {theme.title_label}</title>
  <desc id="cvDesc">Low-Poly Constructivist 3-plate cyclic GitHub profile ({theme.title_label}) with orthogonal daily telemetry and 20-FPS 2K straight-polygon restored 3D transitions.</desc>
  <style>{anim_css}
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
    {vid_stage}
    {crystal_stage}

    <g class="p1-l">{p1_l}</g>
    <g class="p1-r">{p1_r}</g>

    <g class="p2-l">{p2_l}</g>
    <g class="p2-r">{p2_r}</g>

    <g class="p3-l">{p3_l}</g>
    <g class="p3-r">{p3_r}</g>
  </g>
</svg>
"""
    ET.fromstring(svg)
    return svg


def main() -> None:
    ap = argparse.ArgumentParser(description="Render Low-Poly Constructivist 3-Plate GitHub Profile SVG.")
    ap.add_argument("--owner", default=os.environ.get("GITHUB_REPOSITORY_OWNER", ""), help="GitHub username")
    ap.add_argument("--config", type=Path, default=None, help="Optional profile.toml path")
    ap.add_argument("--character", default=None, help="Override variant id or 'daily'")
    ap.add_argument("--date", default=None, help="UTC date YYYY-MM-DD for deterministic rotation")
    ap.add_argument("--stats-json", type=Path, default=None, help="Optional pre-fetched stats JSON path")
    ap.add_argument("--cjk-font", default=None, help="Optional path to CJK TrueType/OpenType font")
    ap.add_argument("--static-plate", type=int, choices=(1, 2, 3), default=None, help="Render single static plate")
    ap.add_argument("--output", type=Path, required=True, help="Output SVG path")
    args = ap.parse_args()

    owner = args.owner.strip()
    if not OWNER_RE.match(owner):
        raise SystemExit(f"Invalid or missing GitHub --owner / GITHUB_REPOSITORY_OWNER: {owner!r}")

    cfg = load_profile_config(args.config)
    sync_date = dt.date.fromisoformat(args.date) if args.date else dt.datetime.now(TZ_UTC).date()
    variant_id = select_variant(cfg, owner, sync_date, args.character)

    if args.stats_json is not None:
        stats = json.loads(args.stats_json.read_text(encoding="utf-8"))
    else:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or None
        stats = fetch_github_stats(owner, token=token)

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


if __name__ == "__main__":
    main()
