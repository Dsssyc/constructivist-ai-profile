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
import functools
import hashlib
import http.client
import io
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
MIN_QUALITY = 20
MAX_QUALITY = 100
DEFAULT_QUALITY = 50


def validate_quality(val: Any) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"quality must be an integer between {MIN_QUALITY} and {MAX_QUALITY}, got {val!r}")
    if not (MIN_QUALITY <= val <= MAX_QUALITY):
        raise ValueError(f"quality must be between {MIN_QUALITY} and {MAX_QUALITY}, got {val}")
    return val


def _lerp_knots(q: int, knots: tuple[tuple[int, float], ...]) -> float:
    if q <= knots[0][0]:
        return knots[0][1]
    for (q0, v0), (q1, v1) in zip(knots, knots[1:]):
        if q <= q1:
            t = (q - q0) / float(q1 - q0)
            return v0 + (v1 - v0) * t
    return knots[-1][1]


def _banner_raster_params(quality: int) -> tuple[float, int, int, float, int, int]:
    """Return (hold_density, hold_q, hold_alpha_q, cel_density, cel_q, cel_alpha_q) for 1040x430 banner."""
    hd = _lerp_knots(quality, ((20, 0.88), (25, 1.00), (50, 1.45), (99, 1.98)))
    hq = round(_lerp_knots(quality, ((20, 62.0), (25, 66.0), (50, 76.0), (99, 88.0))))
    haq = round(_lerp_knots(quality, ((20, 74.0), (25, 78.0), (50, 86.0), (99, 94.0))))
    cd = _lerp_knots(quality, ((20, 0.58), (25, 0.66), (50, 1.15), (99, 1.75)))
    cq = round(_lerp_knots(quality, ((20, 46.0), (25, 50.0), (50, 66.0), (99, 82.0))))
    caq = round(_lerp_knots(quality, ((20, 60.0), (25, 65.0), (50, 78.0), (99, 90.0))))
    return hd, hq, haq, cd, cq, caq


def _sig_raster_params(quality: int) -> tuple[float, int, int, float, int, int]:
    """Return (hold_density, hold_q, hold_alpha_q, cel_density, cel_q, cel_alpha_q) for 680x180 signature."""
    hd = _lerp_knots(quality, ((20, 0.82), (25, 0.92), (50, 1.14), (99, 1.35)))
    hq = round(_lerp_knots(quality, ((20, 60.0), (25, 64.0), (50, 74.0), (99, 84.0))))
    haq = round(_lerp_knots(quality, ((20, 72.0), (25, 76.0), (50, 86.0), (99, 94.0))))
    cd = _lerp_knots(quality, ((20, 0.56), (25, 0.64), (50, 0.78), (99, 0.87)))
    cq = round(_lerp_knots(quality, ((20, 44.0), (25, 48.0), (50, 56.0), (99, 64.0))))
    caq = round(_lerp_knots(quality, ((20, 58.0), (25, 62.0), (50, 68.0), (99, 76.0))))
    return hd, hq, haq, cd, cq, caq


@functools.lru_cache(maxsize=512)
def _cached_webp_b64(
    resolved_path: str,
    mtime_ns: int,
    target_w: int,
    target_h: int,
    q: int,
    alpha_q: int,
    resample: str,
) -> str:
    del mtime_ns  # Cache invalidation key when pre-baked assets are rebuilt
    src_p = Path(resolved_path)
    if target_w <= 0 or target_h <= 0:
        return base64.b64encode(src_p.read_bytes()).decode("ascii")
    try:
        from PIL import Image
    except ImportError:
        Image = None  # type: ignore[assignment]
    if Image is not None:
        with Image.open(src_p) as im:
            rgba = im.convert("RGBA")
            tw = min(rgba.width, max(1, target_w))
            th = min(rgba.height, max(1, target_h))
            resized = rgba if (tw == rgba.width and th == rgba.height) else rgba.resize((tw, th), Image.Resampling[resample])
            buf = io.BytesIO()
            resized.save(buf, format="WEBP", quality=q, alpha_quality=alpha_q, method=4)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    cwebp = shutil.which("cwebp")
    if cwebp is None:
        raise RuntimeError("Pillow (`pip install pillow`) or `cwebp` CLI is required when quality < 100")
    with tempfile.TemporaryDirectory() as td:
        dst_p = Path(td) / "out.webp"
        subprocess.run(
            [
                cwebp,
                "-quiet",
                "-resize",
                str(max(1, target_w)),
                str(max(1, target_h)),
                "-q",
                str(q),
                "-alpha_q",
                str(alpha_q),
                "-af",
                "-sns",
                "85",
                "-f",
                "25",
                "-sharp_yuv",
                "-m",
                "4",
                str(src_p),
                "-o",
                str(dst_p),
            ],
            check=True,
        )
        return base64.b64encode(dst_p.read_bytes()).decode("ascii")


def _encode_webp_batch(
    jobs: list[tuple[str, Path, int, int, int, int]], *, resample: str = "LANCZOS",
) -> dict[str, str]:
    """Encode `(key, path, tw, th, q, alpha_q)` items in parallel threads using `_cached_webp_b64`."""
    from concurrent.futures import ThreadPoolExecutor

    def _one(item: tuple[str, Path, int, int, int, int]) -> tuple[str, str]:
        k, p, tw, th, q, aq = item
        rp_s = str(p.resolve())
        mt = p.stat().st_mtime_ns
        return k, _cached_webp_b64(rp_s, mt, tw, th, q, aq, resample)

    if len(jobs) <= 2:
        return dict(_one(it) for it in jobs)
    with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as ex:
        return dict(ex.map(_one, jobs))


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
    quality: int = DEFAULT_QUALITY

    def __post_init__(self) -> None:
        validate_quality(self.quality)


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
    allowed_keys = {"wordmark_svg", "ribbons", "character", "roster", "orgs", "quality"}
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

    quality = validate_quality(data["quality"]) if "quality" in data else DEFAULT_QUALITY

    return ProfileConfig(
        wordmark_svg_content=wm_content,
        ribbons=ribbons_pair,
        character=character,
        roster=roster,
        orgs=tuple(orgs_list),
        quality=quality,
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
        height_px: float | None = None,
    ) -> tuple[str, float]:
        """Share compact outlines across wordmark fragments and ribbon phrases."""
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
                    gid = f"{fk_used[0]}{ord(ch_key):x}"
                    if gid not in glyph_defs:
                        # At the signature's display size one atlas unit is a fraction of a pixel.
                        outline = _round_svg_d(d, 0).replace(" -", "-")
                        glyph_defs[gid] = f'<path id="{gid}" d="{outline}"/>'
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
        sx, sy = sc, (height_px / 100 if height_px else sc)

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
            f'<use href="#{gid}"/>' if abs(gx) < 0.05 else f'<use href="#{gid}" x="{round(gx)}"/>'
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
    if idles_meta is not None:
        raw_boxes = idles_meta.get("boxes") or {}
        for ik, box in raw_boxes.items():
            p_idle = idles_dir / f"{ik}.webp"
            if not p_idle.is_file():
                continue
            idle_boxes[ik] = [int(v) for v in box]
            idle_keys.append(ik)

    vid_keys: list[str] = []
    if static_plate is None:
        for v_idx in (1, 2, 3):
            for c_idx in range(n_by_act[v_idx]):
                vid_keys.append(f"v{v_idx}_{c_idx:02d}")

    q_val = validate_quality(cfg.quality)
    if q_val >= MAX_QUALITY:
        hold_tw = hold_th = hq = haq = cq = caq = 0
        hd = cd = 0.0
    else:
        hd, hq, haq, cd, cq, caq = _banner_raster_params(q_val)
        k_hold = max(1, round((1536.0 * 0.44 * hd) / 3.0))
        hold_tw, hold_th = 3 * k_hold, 2 * k_hold

    jobs: list[tuple[str, Path, int, int, int, int]] = [
        ("hold:p1", hdir / "p1.webp", hold_tw, hold_th, hq, haq),
        ("hold:p2", hdir / "p2_body.webp", hold_tw, hold_th, hq, haq),
        ("hold:p3", hdir / "p3.webp", hold_tw, hold_th, hq, haq),
        ("hold:crystal", hdir / "p2_crystal.webp", hold_tw, hold_th, hq, haq),
    ]
    for ik in idle_keys:
        bw_i, bh_i = idle_boxes[ik][2], idle_boxes[ik][3]
        tw_i = 0 if q_val >= MAX_QUALITY else max(1, round(bw_i * hd))
        th_i = 0 if q_val >= MAX_QUALITY else max(1, round(bh_i * hd))
        jobs.append((f"idle:{ik}", idles_dir / f"{ik}.webp", tw_i, th_i, hq, haq))
    for vk in vid_keys:
        if vk in cels_meta:
            bw_c, bh_c = cels_meta[vk][2], cels_meta[vk][3]
        else:
            bw_c, bh_c = 1040, 430
        tw_c = 0 if q_val >= MAX_QUALITY else max(1, round(bw_c * cd))
        th_c = 0 if q_val >= MAX_QUALITY else max(1, round(bh_c * cd))
        jobs.append((f"vid:{vk}", cel_dir / f"{vk}.webp", tw_c, th_c, cq, caq))

    encoded = _encode_webp_batch(jobs)
    b64_hold = {k: encoded[f"hold:{k}"] for k in ("p1", "p2", "p3")}
    b64_crystal = encoded["hold:crystal"]
    b64_idle = {ik: encoded[f"idle:{ik}"] for ik in idle_keys}
    b64_vid = {vk: encoded[f"vid:{vk}"] for vk in vid_keys}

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


# ==================== 3-Act Animated 680x180 Forum Signature (<=700x220, SVG Vector + Full-Card Roaming Cels) ====================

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


# ==================== 680x180 Full-Card Particles, Capsule Field & Modular Blocks ====================

# Persistent top-bar layout (user units). The wordmark and its ribbon word bricks dock on the Act I
# left bay, slide one bay right for Act II, and split into the Act III wings (x=24..186 / 494..656).
# Every wing holds one wordmark half + a >=10 px breathing gap + one ribbon group per row, so the
# wordmark halves are capped at `_SIG_WM_MAX_HALF` and the brick type scales to fit the tightest group.
_SIG_WM_X0, _SIG_WM_BASE = 26.0, 48.5
_SIG_WM_MAX_HALF = 56.0
_SIG_WING_GAP = 10.0
_SIG_WINGS = ((24.0, 186.0), (494.0, 656.0))
_SIG_RIB_ROWS, _SIG_RIB_H = (22.5, 37.0), 13.5
_SIG_RIB_SEAM, _SIG_RIB_BAND = 3.0, 3.0
_SIG_FS_MAX, _SIG_FS_MIN = 9.6, 6.6
_SIG_DOCK2 = 280.0
# Ink flight limits inside `sigPopClip` (0..680 x 0..178.5): the top leaves room for the spark debris
# that rides each block, so nothing is ever cut by the canvas edge.
_SIG_POP_BOUNDS = (3.0, 8.0, 677.0, 170.0)
# Act I left data bay; its right edge keeps >= 10 px clear of the slanted stage divider at every row.
_SIG_BAY1 = (26.0, 398.0)


@dataclasses.dataclass(frozen=True)
class _SigHeaderPart:
    """One persistent top-bar ink block: rest bounding box plus its Act II / Act III horizontal docks."""

    kind: str
    box: tuple[float, float, float, float]
    dock2: float
    dock3: float
    svg: str

    @property
    def x(self) -> float:
        return (self.box[0] + self.box[2]) * 0.5

    @property
    def y(self) -> float:
        return (self.box[1] + self.box[3]) * 0.5

    @property
    def docks(self) -> tuple[float, float, float]:
        return 0.0, self.dock2, self.dock3


@dataclasses.dataclass(frozen=True)
class _SigDataBlock:
    act: int
    side: str
    x0: float
    y0: float
    x1: float
    y1: float
    svg: str

    @property
    def pivot(self) -> tuple[float, float]:
        return (self.x0 + self.x1) * 0.5, (self.y0 + self.y1) * 0.5


def _sig_text(
    ge: GlyphEngine,
    glyph_defs: dict[str, str],
    text: str,
    x: float,
    y: float,
    size: float,
    fill: str,
    font_key: str = "mono",
    tracking_em: float = 0.02,
    align: str = "left",
    max_w: float | None = None,
    min_condense: float = 0.72,
    height_px: float | None = None,
) -> tuple[str, float]:
    """Right/center-aware shared-glyph text helper for the 680x180 vector cards."""
    g, w = ge.text_use_g(
        text, 0.0, y, size, fill, glyph_defs, font_key, tracking_em,
        max_w=max_w, min_condense=min_condense, height_px=height_px,
    )
    if not g:
        return "", 0.0
    tx = x - w if align == "right" else (x - w * 0.5 if align == "center" else x)
    if abs(tx) > 1e-6:
        g, w = ge.text_use_g(
            text, tx, y, size, fill, glyph_defs, font_key, tracking_em,
            max_w=max_w, min_condense=min_condense, height_px=height_px,
        )
    return g, w


def _sig_matrix(dx: float, dy: float, angle: float, stretch: float) -> str:
    """Area-preserving rotate/stretch matrix with det == 1 (rounded compactly)."""
    radians = math.radians(angle)
    c, s = math.cos(radians), math.sin(radians)
    values = [c * stretch, s * stretch, -s / stretch, c / stretch, dx, dy]
    nums = [f"{round(v, 3 if i < 4 else 2) or 0:g}" for i, v in enumerate(values)]
    return ("matrix(" + ",".join(nums) + ")").replace("-0.", "-.").replace(",0.", ",.").replace("(0.", "(.")


def _soft_clamp(value: float, lo: float, hi: float, k: float = 5.0) -> float:
    """Smoothly keep `value` inside (lo, hi): asymptotic to the limits, identity far away (no hard kinks)."""
    def floor(v: float) -> float:
        return v if v - lo >= 36.0 else lo + k * math.log1p(math.exp((v - lo) / k))

    def ceil(v: float) -> float:
        return v if hi - v >= 36.0 else hi - k * math.log1p(math.exp((hi - v) / k))

    return ceil(floor(value))


def _bounded_shift(
    box: tuple[float, float, float, float], dx: float, dy: float, angle: float, stretch: float, bounds: tuple[float, float, float, float],
) -> tuple[float, float]:
    """Keep the rotated/stretched box inside `bounds` by soft-limiting its translation."""
    cx, cy = (box[0] + box[2]) * 0.5, (box[1] + box[3]) * 0.5
    radians = math.radians(angle)
    c, s = math.cos(radians), math.sin(radians)
    corners = [((px - cx) * c * stretch - (py - cy) * s / stretch, (px - cx) * s * stretch + (py - cy) * c / stretch)
               for px in (box[0], box[2]) for py in (box[1], box[3])]
    left = min(p[0] for p in corners)
    right = max(p[0] for p in corners)
    top = min(p[1] for p in corners)
    bottom = max(p[1] for p in corners)
    lo_x, lo_y, hi_x, hi_y = bounds
    return (
        _soft_clamp(dx, lo_x - cx - left, hi_x - cx - right),
        _soft_clamp(dy, lo_y - cy - top, hi_y - cy - bottom),
    )


def _ribbon_row_groups(ribbons: tuple[str, str]) -> list[tuple[list[str], list[str]]]:
    """Split each ribbon at `//` (or its word midpoint) into 1..2 compact word bricks per side."""
    row_groups: list[tuple[list[str], list[str]]] = []
    for text in ribbons:
        if "//" in text:
            ls, rs = text.split("//", 1)
            ltoks, rtoks = ls.split(), rs.split()
        else:
            words = text.split()
            if len(words) >= 2:
                mid = (len(words) + 1) // 2
                ltoks, rtoks = words[:mid], words[mid:]
            else:
                word = words[0] if words else "·"
                mid = max(1, len(word) // 2)
                ltoks, rtoks = [word[:mid]], [word[mid:] or "·"]
        if not ltoks or not rtoks:
            joined = " ".join(ltoks + rtoks)
            mid = max(1, len(joined) // 2)
            ltoks, rtoks = [joined[:mid]], [joined[mid:] or "·"]
        row_groups.append((_compact_ribbon_words(ltoks), _compact_ribbon_words(rtoks)))
    return row_groups


def _ink_width(ge: GlyphEngine, text: str, fs: float) -> float:
    """Bebas caps ink width at `fs` (`measure_and_build` returns (minx, miny, maxx, maxy) in atlas units)."""
    _, bnd, _ = ge.measure_and_build(text.upper(), "bebas", .1)
    return max(1.0, (bnd[2] - bnd[0]) * fs / 100.0)


def _brick_group_width(ge: GlyphEngine, texts: list[str], fs: float) -> float:
    """Lead band + one seam before every brick; each brick = ink + 6.5 padding + 4 px slant."""
    return 2.0 * _SIG_RIB_BAND + len(texts) * (_SIG_RIB_SEAM + 10.5) + sum(_ink_width(ge, t, fs) for t in texts)


def _ribbon_font_size(
    ge: GlyphEngine, row_groups: list[tuple[list[str], list[str]]], budget_l: float, budget_r: float, fs_max: float, fs_min: float,
) -> float:
    """One shared type size for every ribbon brick, shrunk just enough that each group fits its dock budget."""
    fs = fs_max
    for lbricks, rbricks in row_groups:
        for texts, budget in ((lbricks, budget_l), (rbricks, budget_r)):
            need = sum(_ink_width(ge, t, fs_max) for t in texts)
            if need > 0.0:
                over = _brick_group_width(ge, texts, fs_max) - need
                fs = min(fs, fs_max * max(0.0, budget - over) / need)
    return max(fs_min, fs)


def _sig_build_header(
    owner: str,
    cfg: ProfileConfig,
    theme: ThemeSpec,
    ge: GlyphEngine,
    glyph_defs: dict[str, str],
    ribbons: tuple[str, str],
    c_ink1: str,
    c_ink2: str,
    c_muted: str,
) -> tuple[list[_SigHeaderPart], float, float]:
    """Build top-bar single-char wordmark particles + compact ribbon word bricks (persistent Layer 1).

    Ribbon rows are laid out from measured ink widths (`cur_x += chip_w + seam`) so every brick is a
    self-contained parallelogram with uniform constructivist seams and no trailing orphan band.
    """
    parts: list[_SigHeaderPart] = []
    max_wm_total, max_wm_half = 2.0 * _SIG_WM_MAX_HALF, _SIG_WM_MAX_HALF
    wml_display = 0.0
    wmr_display = 0.0
    cursor_w = 0.0

    def add(kind: str, x0: float, y0: float, x1: float, y1: float, svg: str, dock3: float) -> None:
        parts.append(_SigHeaderPart(kind, (x0, y0, x1, y1), _SIG_DOCK2, round(dock3, 2), svg))

    if cfg.wordmark_svg_content:
        fragment = cfg.wordmark_svg_content
        for tok, val in {
            "{{PRIMARY}}": c_ink1,
            "{{SECONDARY}}": c_ink2,
            "{{ACCENT}}": theme.accent,
            "{{ACCENT_ALT}}": theme.accent_alt,
            "{{CARD_BG}}": "var(--sc-bg)",
            "{{MUTED}}": c_muted,
        }.items():
            fragment = fragment.replace(tok, val)
        glyphs = _wordmark_glyphs(fragment)
        if glyphs:
            gx0, gx1 = glyphs[0][0], glyphs[-1][1]
            gy0, gy1 = min(g[2] for g in glyphs), max(g[3] for g in glyphs)
            target = gx0 + (gx1 - gx0) * .56
            cut = min(range(1, len(glyphs)), key=lambda i: abs((glyphs[i - 1][1] + glyphs[i][0]) / 2 - target), default=1)
            right = glyphs[cut][0] if cut < len(glyphs) else gx1
            scale = min(
                .42,
                max_wm_total / max(1.0, gx1 - gx0),
                max_wm_half / max(1.0, glyphs[cut - 1][1] - gx0),
                max_wm_half / max(1.0, gx1 - right),
                26.0 / max(1.0, gy1 - gy0),
            )
            tx = _SIG_WM_X0 - gx0 * scale
            ty = 37.0 - 0.5 * (gy0 + gy1) * scale
            wml_display = (right - gx0) * scale
            wmr_display = (gx1 - right) * scale
            for start, stop, side in ((0, cut, "L"), (cut, len(glyphs), "R")):
                step = 1 if len(glyphs) <= 8 else math.ceil((stop - start) / 4)
                for j in range(start, stop, max(1, step)):
                    group = glyphs[j:min(j + step, stop)]
                    bx0 = tx + group[0][0] * scale
                    bx1 = tx + group[-1][1] * scale
                    by0 = ty + min(g[2] for g in group) * scale
                    by1 = ty + max(g[3] for g in group) * scale
                    dx3 = _SIG_WINGS[0][0] - _SIG_WM_X0 if side == "L" else _SIG_WINGS[1][0] - (tx + right * scale)
                    add("g", bx0, by0, bx1, by1, f'<g transform="translate({tx:g} {ty:g}) scale({scale:g})">{"".join(g[4] for g in group)}</g>', dx3)

    if not parts:
        face = "archivo" if len(owner) <= 12 else "bebas"
        label = owner if face == "archivo" else owner.upper()
        tracking = -.02 if face == "archivo" else .02
        mid = (len(label) + 1) // 2
        hyphen = label.find("-") + 1
        cut = hyphen if hyphen and abs(hyphen - mid) <= 1 else mid
        halves = label[:cut], label[cut:]
        bounds = [ge.measure_and_build(word, face, tracking)[1] if word else (0.0, -75.0, 1.0, 0.0) for word in halves]
        bw0 = bounds[0][2] - bounds[0][0]
        bw1 = bounds[1][2] - bounds[1][0]
        base_size = 34.0 if len(owner) <= 10 else (27.0 if len(owner) <= 16 else 22.0)
        sx = min(
            base_size / 100.0,
            (max_wm_total - 2.0) / max(1.0, bw0 + bw1),
            max_wm_half / max(1.0, max(bw0, bw1)),
        )
        sx = max(0.08, sx)
        size = sx * 100.0
        size_y = base_size
        if len(label) <= 12:
            chunk_lists = [list(halves[0]), list(halves[1])]
        else:
            n_tot = 12
            l0, l1 = len(halves[0]), len(halves[1])
            n0 = max(1 if l0 else 0, min(l0, round(n_tot * l0 / max(1, l0 + l1))))
            n1 = max(1 if l1 else 0, min(l1, n_tot - n0))
            if n0 + n1 > 12 and n0 > 1:
                n0 = 12 - n1
            chunk_lists = [_chunk_text(halves[0], n0), _chunk_text(halves[1], n1)]
        x = _SIG_WM_X0
        for side, chunks in enumerate(chunk_lists):
            lo, top, hi, bottom = bounds[side]
            if not chunks:
                continue
            dx3 = _SIG_WINGS[0][0] - _SIG_WM_X0 if side == 0 else _SIG_WINGS[1][0] - x
            advance = 0.0
            for ci, chunk in enumerate(chunks):
                _, (bx, _, _, _), adv = ge.measure_and_build(chunk, face, tracking)
                px = x + (advance + bx - lo) * sx
                svg, w = ge.text_use_g(chunk, px, _SIG_WM_BASE, size, c_ink1, glyph_defs, face, tracking, height_px=size_y)
                advance += adv
                x1 = px + w
                if side and ci == len(chunks) - 1:
                    # Accent cursor bar closes the wordmark; it is part of the last glyph block.
                    cursor_w = 8.0
                    bar = round(size_y * .74)
                    svg += f'<rect x="{x1 + 4:.1f}" y="{_SIG_WM_BASE - bar}" width="4" height="{bar}" fill="{theme.accent}"/>'
                    x1 += cursor_w
                add("g", px, _SIG_WM_BASE + top * size_y / 100.0, x1, _SIG_WM_BASE + bottom * size_y / 100.0, svg, dx3)
            side_w = (hi - lo) * sx
            if side == 0:
                wml_display = side_w
            else:
                wmr_display = side_w + cursor_w
            x += side_w + 2.0

    # Two compact rows of parallelogram ribbon bricks: lead band + word bricks, laid out by measured
    # ink width with uniform seams. The row type scales so every group fits its Act III wing budget.
    row_groups = _ribbon_row_groups(ribbons)

    wing_w = _SIG_WINGS[0][1] - _SIG_WINGS[0][0] - 4.0  # 4 px air before the centre stage
    fs = _ribbon_font_size(
        ge, row_groups, wing_w - wml_display - _SIG_WING_GAP, wing_w - wmr_display - _SIG_WING_GAP, _SIG_FS_MAX, _SIG_FS_MIN,
    )

    x_rows = _SIG_WM_X0 + wml_display + 2.0 + wmr_display + _SIG_WING_GAP
    for row, (lbricks, rbricks) in enumerate(row_groups):
        y = _SIG_RIB_ROWS[row]
        color_a = theme.accent_alt if row else theme.accent
        bg = "var(--sc-alt)" if row else "var(--sc-strip-bg)"
        fg = c_ink1 if row else "var(--sc-strip-fg)"
        dock3_l = _SIG_WINGS[0][0] + wml_display + _SIG_WING_GAP - x_rows
        dock3_r0 = _SIG_WINGS[1][0] + wmr_display + _SIG_WING_GAP

        def _band(bx: float, dx3: float, fill: str) -> float:
            d = f"M{bx:.1f} {y + _SIG_RIB_H:.1f}l{_SIG_RIB_BAND:g}-{_SIG_RIB_H:g}h{_SIG_RIB_BAND:g}l-{_SIG_RIB_BAND:g} {_SIG_RIB_H:g}Z"
            add("r", bx, y, bx + 2.0 * _SIG_RIB_BAND, y + _SIG_RIB_H, f'<path d="{d}" fill="{fill}"/>', dx3)
            return bx + 2.0 * _SIG_RIB_BAND + _SIG_RIB_SEAM

        def _word(bx: float, label: str, dx3: float) -> float:
            bw = _ink_width(ge, label, fs) + 6.5
            d = f"M{bx:.1f} {y + _SIG_RIB_H:.1f}l4-{_SIG_RIB_H:g}h{bw:.1f}l-4 {_SIG_RIB_H:g}Z"
            plate = f'<path d="{d}" fill="{bg}"/>'
            lg, _ = ge.text_use_g(label.upper(), bx + 4.8, y + 10.1, fs, fg, glyph_defs, "bebas", .1, max_w=bw - 6.0, min_condense=.68)
            add("r", bx, y, bx + bw + 4.0, y + _SIG_RIB_H, plate + lg, dx3)
            return bx + bw + 4.0 + _SIG_RIB_SEAM

        cur = _band(x_rows, dock3_l, color_a)
        for lb in lbricks:
            cur = _word(cur, lb, dock3_l)
        x_r = cur
        dock3_r = dock3_r0 - x_r
        cur = _band(x_r, dock3_r, color_a)
        for rb in rbricks:
            cur = _word(cur, rb, dock3_r)

    # Keep small highlights close to the passing edges of the letters and ribbon plates.
    dust_shapes = ("M0-3 2 0 0 3-2 0Z", "M0-4 1-1 4 0 1 1 0 4-1 1-4 0-1-1Z", "M-3 1l2-3h4L2 1Z")
    dust_cols = (theme.accent, theme.accent_alt, theme.stage_light)
    if parts:
        picks = [min(len(parts) - 1, round(k * (len(parts) - 1) / 5.0)) for k in range(6)]
        for k, idx in enumerate(picks):
            p = parts[idx]
            ang = -158 if k % 2 else -18
            dust = (
                f'<g transform="translate({p.x:.1f} {p.y:.1f}) rotate({ang})">'
                f'<path class="dust" fill="{dust_cols[k % 3]}" d="{dust_shapes[k % 3]}"/></g>'
            )
            parts[idx] = dataclasses.replace(p, svg=p.svg + dust)
    return parts, wml_display, wmr_display


def _sig_build_data_blocks(
    owner: str,
    stats: dict[str, Any],
    sync_date: dt.date,
    theme: ThemeSpec,
    ge: GlyphEngine,
    glyph_defs: dict[str, str],
    c_bg: str,
    c_alt: str,
    c_ink1: str,
    c_ink2: str,
    c_muted: str,
    c_lv1: str,
    c_strip_bg: str,
    c_strip_fg: str,
    c_streak_fg: str,
) -> list[_SigDataBlock]:
    """Build the 42 independent modular data blocks (19 Act I + 11 Act II + 12 Act III)."""
    blocks: list[_SigDataBlock] = []

    def add(act: int, side: str, bx0: float, by0: float, bx1: float, by1: float, parts_svg: list[str]) -> None:
        blocks.append(_SigDataBlock(act, side, bx0, by0, bx1, by1, "".join(parts_svg)))

    # ---------- Act I: left bay x=26..398 (19 blocks) ----------
    bay1_x0, bay1_x1 = _SIG_BAY1
    grid, matrix_label, c1_s, c2_s, c3_s = build_1y_cadence(stats, sync_date)
    mx0, my0 = 29.0, 73.0
    cw, ch, gx, gy = 5.5, 4.5, 1.4, 1.15
    total_mw = len(grid) * cw + (len(grid) - 1) * gx
    matrix_h = 7 * ch + 6 * gy
    g_title_l, _ = _sig_text(ge, glyph_defs, matrix_label, bay1_x0, 65.4, 9.8, c_ink1, "mono", 0.035)
    add(1, "L", bay1_x0, 57.4, 230.0, 67.2, [g_title_l])
    g_title_r, w_title_r = _sig_text(ge, glyph_defs, "1Y CADENCE", bay1_x1 - 0.6, 65.4, 8.8, c_muted, "mono", 0.03, align="right")
    add(1, "L", bay1_x1 - max(60.0, w_title_r + 2.0), 57.4, bay1_x1, 67.2, [g_title_r])

    cluster_sizes = (5, 5, 5, 4, 4, 4, 4, 4, 4, 4, 5, 5)
    lvl_fills = {0: c_muted, 1: c_lv1, 2: theme.accent_alt, 3: c_ink1, 4: theme.accent}
    c0 = 0
    for k, csize in enumerate(cluster_sizes):
        c1 = min(len(grid), c0 + csize)
        last_col = c1 - 1
        x_col_start = mx0 + c0 * (cw + gx)
        x_col_end = mx0 + last_col * (cw + gx) + cw
        if k == 0:
            fx0 = mx0 - 3.0
        else:
            prev_right = mx0 + (c0 - 1) * (cw + gx) + cw
            fx0 = (prev_right + x_col_start) * 0.5
        if k == len(cluster_sizes) - 1:
            fx1 = mx0 + total_mw + 3.0
        else:
            next_left = mx0 + c1 * (cw + gx)
            fx1 = (x_col_end + next_left) * 0.5
        fy0, fy1 = my0 - 3.0, my0 + matrix_h + 3.0
        c_parts = [
            f'<rect x="{fx0:.2f}" y="{fy0:.2f}" width="{fx1 - fx0:.2f}" height="{fy1 - fy0:.2f}" fill="{c_bg}"/>',
            f'<rect x="{fx0:.2f}" y="{fy0:.2f}" width="{fx1 - fx0:.2f}" height="1.2" fill="{c_ink1}"/>',
            f'<rect x="{fx0:.2f}" y="{fy1 - 1.2:.2f}" width="{fx1 - fx0:.2f}" height="1.2" fill="{c_ink1}"/>',
        ]
        if k == 0:
            c_parts.append(f'<rect x="{fx0:.2f}" y="{fy0:.2f}" width="1.2" height="{fy1 - fy0:.2f}" fill="{c_ink1}"/>')
        if k == len(cluster_sizes) - 1:
            c_parts.append(f'<rect x="{fx1 - 1.2:.2f}" y="{fy0:.2f}" width="1.2" height="{fy1 - fy0:.2f}" fill="{c_ink1}"/>')
        lvl_cmds: dict[int, list[str]] = {0: [], 1: [], 2: [], 3: [], 4: []}
        for col_i in range(c0, c1):
            cx = mx0 + col_i * (cw + gx)
            for row_i, lv in enumerate(grid[col_i]):
                if lv < 0:
                    continue
                cy = my0 + row_i * (ch + gy)
                if lv == 0:
                    lvl_cmds[0].append(f"M{cx + 1.9:.1f} {cy + 1.4:.1f}h2v2h-2z")
                else:
                    lvl_cmds[lv].append(f"M{cx:.1f} {cy:.1f}h{cw:.1f}v{ch:.1f}h-{cw:.1f}z")
        for lv, cmds in lvl_cmds.items():
            if cmds:
                c_parts.append(f'<path fill="{lvl_fills[lv]}" d="{"".join(cmds)}"/>')
        add(1, "L", fx0, fy0, fx1, fy1, c_parts)
        c0 = c1

    bar_y, bar_h = 122.5, 18.0
    bar_specs = [
        (26.0, 118.0, c_strip_bg, c1_s, c_strip_fg, "left", 0.02),
        (144.0, 118.0, c_strip_bg, c2_s, c_streak_fg, "left", 0.02),
        (262.0, bay1_x1 - 262.0, theme.accent, c3_s, "#F7F8FC", "center", 0.02),
    ]
    for bx, bw, bfill, label_s, tfill, align, trk in bar_specs:
        if align == "center":
            gt, _ = _sig_text(ge, glyph_defs, label_s, bx + bw * 0.5, bar_y + 12.4, 9.2, tfill, "mono", trk, align="center", max_w=bw - 10.0)
        else:
            gt, _ = _sig_text(ge, glyph_defs, label_s, bx + 7.0, bar_y + 12.4, 8.8, tfill, "mono", trk, max_w=bw - 12.0)
        add(1, "L", bx, bar_y, bx + bw, bar_y + bar_h, [
            f'<rect x="{bx:.1f}" y="{bar_y:.1f}" width="{bw:.1f}" height="{bar_h:.1f}" fill="{bfill}"/>', gt,
        ])

    foot_y_line, foot_base = 151.0, 166.2
    ft_left, w_ft_l = _sig_text(ge, glyph_defs, f"GITHUB.COM/{owner.upper()}", bay1_x0, foot_base, 8.8, c_ink2, "mono", 0.03, max_w=180.0)
    ft_right, w_ft_r = _sig_text(
        ge, glyph_defs, sync_date.strftime("DAILY SYNC · UTC %Y.%m.%d"), bay1_x1 - 0.6, foot_base, 8.4, c_muted, "mono", 0.025,
        align="right", max_w=bay1_x1 - bay1_x0 - 232.0,
    )
    ft_l_w = max(120.0, min(184.0, w_ft_l + 6.0))
    ft_r_w = max(120.0, min(bay1_x1 - bay1_x0 - 232.0, w_ft_r + 6.0))
    add(1, "L", bay1_x0, foot_y_line, bay1_x0 + ft_l_w, 170.5, [
        f'<rect x="{bay1_x0:.1f}" y="{foot_y_line:.1f}" width="{ft_l_w:.1f}" height="1.2" fill="{c_ink1}"/>',
        ft_left,
    ])
    add(1, "L", bay1_x1 - ft_r_w, foot_y_line, bay1_x1, 170.5, [
        f'<rect x="{bay1_x1 - ft_r_w:.1f}" y="{foot_y_line:.1f}" width="{ft_r_w:.1f}" height="1.2" fill="{c_ink1}"/>',
        ft_right,
    ])

    # ---------- Act II: right bay x=306..652 (2 title + 8 repo + 1 footer = 11 blocks) ----------
    g2_title_l, _ = _sig_text(ge, glyph_defs, "FEATURED REPOSITORIES", 306.0, 65.2, 8.8, c_ink2, "mono", 0.045, max_w=240.0)
    add(2, "R", 306.0, 57.0, 520.0, 67.0, [g2_title_l])
    g2_title_r, _ = _sig_text(ge, glyph_defs, "IMPACT", 651.4, 65.2, 8.8, theme.accent, "mono", 0.045, align="right", max_w=90.0)
    add(2, "R", 600.0, 57.0, 652.0, 67.0, [g2_title_r])

    raw_repos = [
        r for r in (stats.get("top_repos") or [])
        if str(r.get("name") or "").lower() != owner.lower()
    ][:2]
    while len(raw_repos) < 2:
        raw_repos.append({"name": "—", "stars": 0, "forks": 0, "pushed_at": "", "language": "—", "description": ""})
    max_stars = max(1, max(int(r.get("stars") or 0) for r in raw_repos))
    bay2_x0 = 306.0
    tx2, rx2 = 313.6, 651.4
    for idx, r in enumerate(raw_repos):
        y0 = 73.0 + idx * 35.0
        is_top = idx == 0
        st_val = int(r.get("stars") or 0)
        fk_val = int(r.get("forks") or 0)
        size_st = 14.8 if is_top else 13.8
        col_st = theme.accent if is_top else c_ink1
        g_st, w_st = _sig_text(ge, glyph_defs, fmt_compact(st_val), rx2, y0 + 12.0, size_st, col_st, "bebas", align="right")
        st_cx = rx2 - w_st - 6.2
        star_el = star_poly(st_cx, y0 + 7.2, 4.0, 1.55, theme.accent if is_top else c_muted)
        m_left = st_cx - 5.2
        b_parts = [star_el, g_st]
        b_left = rx2 - w_st - 6.2
        if fk_val > 0:
            fk_r = m_left - 7.0
            g_fk, w_fk = _sig_text(ge, glyph_defs, fmt_compact(fk_val), fk_r, y0 + 11.8, 13.0, c_ink2, "bebas", align="right")
            fk_cx = fk_r - w_fk - 5.4
            fork_el = f'<g transform="translate({fk_cx:.1f} {y0 + 7.2:.1f}) scale(0.72) translate({-fk_cx:.1f} {-(y0 + 7.2):.1f})">{fork_icon(fk_cx, y0 + 7.2, c_muted)}</g>'
            b_parts.extend([fork_el, g_fk])
            b_left = min(b_left, fk_cx - 5.4)
            m_left = fk_cx - 5.2
        lang = str(r.get("language") or "CODE").upper()
        pushed = (str(r.get("pushed_at") or ""))[:7].replace("-", ".") or "—"
        meta_tag = f"{lang} · {pushed}"
        g_mt, w_mt = _sig_text(
            ge, glyph_defs, meta_tag, m_left - 7.5, y0 + 10.4, 7.5, c_muted, "mono", 0.015,
            align="right", max_w=104.0,
        )
        b_parts.append(g_mt)
        meta_left = m_left - 7.5 - w_mt
        b_left = min(b_left, meta_left)
        title_max_w = max(58.0, meta_left - 7.0 - tx2)
        raw_name = str(r.get("name") or "—").upper()
        g_name, w_name = _sig_text(
            ge, glyph_defs, raw_name, tx2, y0 + 12.4, 14.2 if is_top else 13.4, c_ink1, "bebas",
            0.025, max_w=title_max_w, min_condense=0.72,
        )
        bar_col = theme.accent if is_top else c_ink1
        a_parts = [
            f'<rect x="{bay2_x0:.1f}" y="{y0:.1f}" width="3.4" height="30.0" fill="{bar_col}"/>',
            g_name,
        ]
        add(2, "R", bay2_x0, y0, min(rx2, tx2 + max(w_name, 1.0) + 1.0), y0 + 30.0, a_parts)
        add(2, "R", max(bay2_x0, b_left), y0 + 0.5, rx2, y0 + 14.0, b_parts)

        desc = " ".join(str(r.get("description") or "").split())
        if not desc or not ge.can_render_all(desc):
            desc = "—" if str(r.get("name") or "—") == "—" else "Public source repository"
        has_cjk = any(ord(ch) >= 0x2E80 for ch in desc)
        g_desc, _ = _sig_text(
            ge, glyph_defs, desc, tx2, y0 + 22.4, 8.6 if has_cjk else 7.8, c_ink2, "mono",
            0.015 if has_cjk else 0.01, max_w=rx2 - tx2, min_condense=0.84,
        )
        add(2, "R", tx2, y0 + 14.8, rx2, y0 + 25.2, [g_desc])

        bar_w = rx2 - tx2
        ratio = (math.log1p(st_val) / math.log1p(max_stars)) if st_val > 0 else 0.08
        fill_w = max(8.0, round(bar_w * ratio, 1))
        d_parts = [
            f'<rect x="{tx2:.1f}" y="{y0 + 26.6:.1f}" width="{bar_w:.1f}" height="2.8" fill="{c_alt}"/>',
            f'<rect x="{tx2:.1f}" y="{y0 + 26.6:.1f}" width="{fill_w:.1f}" height="2.8" fill="{theme.accent if is_top else c_ink1}"/>',
        ]
        add(2, "R", tx2, y0 + 26.2, rx2, y0 + 29.8, d_parts)

    line_l, _ = _sig_text(ge, glyph_defs, f"GITHUB.COM/{owner.upper()}", 306.0, 165.6, 8.4, c_ink2, "mono", 0.03, max_w=168.0)
    date2 = sync_date.strftime("DAILY SYNC · UTC %Y.%m.%d")
    g_date2, _ = _sig_text(ge, glyph_defs, date2, 651.4, 165.6, 8.2, c_muted, "mono", 0.025, align="right", max_w=172.0)
    add(2, "R", 306.0, 149.0, 652.0, 170.0, [
        f'<rect x="306.0" y="149.0" width="345.4" height="1.2" fill="{c_ink1}"/>',
        line_l, g_date2,
    ])

    # ---------- Act III: left wing x=24..186 (6 blocks) + right wing x=494..656 (6 blocks) = 12 blocks ----------
    raw_langs = list(stats.get("languages") or [])[:4]
    total_w_bytes = sum(int(v) for _, v in raw_langs) or 1
    norm_langs = [(str(k).upper(), (int(v) * 100.0) / total_w_bytes) for k, v in raw_langs]
    while len(norm_langs) < 4:
        norm_langs.append(("—", 0.0))
    max_pct = max(1.0, max(p for _, p in norm_langs))
    seg_cols = [theme.accent, c_ink1, theme.accent_alt, c_muted]
    lx0, lx1 = 24.0, 186.0
    bay_l_w = lx1 - lx0
    g_l_title, _ = _sig_text(ge, glyph_defs, "LANGUAGE SPECTRUM", lx0, 65.2, 8.4, c_ink1, "mono", 0.035, max_w=bay_l_w)
    add(3, "L", lx0, 57.0, lx1, 67.0, [g_l_title])
    for idx, (lname, pct) in enumerate(norm_langs):
        ry = 74.0 + idx * 17.6
        row_base = ry + 8.0
        pct_s = f"{pct:.1f}%" if pct < 10.0 else f"{round(pct):.0f}%"
        g_pct, w_pct = _sig_text(ge, glyph_defs, pct_s, lx1, row_base, 10.4, theme.accent if idx == 0 else c_ink1, "bebas", align="right", max_w=38.0)
        name_max = max(28.0, lx1 - w_pct - 4.0 - (lx0 + 9.0))
        g_lang, _ = _sig_text(ge, glyph_defs, lname, lx0 + 9.0, row_base, 10.2, c_ink1, "bebas", 0.03, max_w=name_max)
        swatch = f'<rect x="{lx0:.1f}" y="{ry + 1.2:.1f}" width="5.2" height="5.2" fill="{seg_cols[idx]}"/>'
        bar_track_y = ry + 10.8
        b_fill = round(bay_l_w * (pct / max_pct), 1) if pct > 0 else 0.0
        row_parts = [
            swatch, g_lang, g_pct,
            f'<rect x="{lx0:.1f}" y="{bar_track_y:.1f}" width="{bay_l_w:.1f}" height="3.4" fill="{c_alt}"/>',
        ]
        if b_fill > 0:
            row_parts.append(f'<rect x="{lx0:.1f}" y="{bar_track_y:.1f}" width="{b_fill:.1f}" height="3.4" fill="{theme.accent if idx == 0 else c_ink1}"/>')
        add(3, "L", lx0, ry, lx1, bar_track_y + 3.8, row_parts)
    g_l_foot, _ = _sig_text(ge, glyph_defs, f"GITHUB.COM/{owner.upper()}", lx0, 164.6, 8.0, c_ink2, "mono", 0.03, max_w=bay_l_w)
    add(3, "L", lx0, 149.0, lx1, 169.5, [
        f'<rect x="{lx0:.1f}" y="149.0" width="{bay_l_w:.1f}" height="1.2" fill="{c_ink1}"/>', g_l_foot,
    ])

    rx0, rx1 = 494.0, 656.0
    bay_r_w = rx1 - rx0
    g_r_title, _ = _sig_text(ge, glyph_defs, "GLOBAL METRICS", rx0, 65.2, 8.4, c_ink1, "mono", 0.035, max_w=bay_r_w - 26.0)
    ticks_r = build_slash_ticks(rx1 - 20.0, 57.6, 3, 4.4, 6.6, 2.2, theme.accent, 1.7)
    add(3, "R", rx0, 57.0, rx1, 67.0, [g_r_title, ticks_r])
    sig_metrics = [
        ("TOTAL STARS", fmt_num(int(stats.get("stars") or 0)), theme.accent),
        ("SOURCE REPOS", fmt_num(int(stats.get("own_repos") or stats.get("repos") or 0)), c_ink1),
        ("TOTAL FORKS", fmt_num(int(stats.get("total_forks") or 0)), c_ink1),
        ("FOLLOWERS", fmt_num(int(stats.get("followers") or 0)), c_ink1),
    ]
    col_w = (bay_r_w - 8.0) * 0.5
    for idx, (mlbl, mval, mcol) in enumerate(sig_metrics):
        cx_m = rx0 if (idx % 2 == 0) else (rx0 + col_w + 8.0)
        cy_m = 73.0 if (idx < 2) else 110.0
        g_lbl, _ = _sig_text(ge, glyph_defs, mlbl, cx_m, cy_m + 9.2, 7.0, c_ink2, "mono", 0.025, max_w=col_w)
        g_val, _ = _sig_text(ge, glyph_defs, mval, cx_m + col_w - 0.5, cy_m + 26.4, 18.0, mcol, "bebas", 0.01, align="right", max_w=col_w)
        add(3, "R", cx_m, cy_m, cx_m + col_w, cy_m + 30.0, [
            f'<rect x="{cx_m:.1f}" y="{cy_m:.1f}" width="{col_w:.1f}" height="1.4" fill="{theme.accent if idx == 0 else c_ink1}"/>',
            g_lbl, g_val,
        ])
    date3 = sync_date.strftime("DAILY SYNC · UTC %Y.%m.%d")
    g_r_foot, _ = _sig_text(ge, glyph_defs, date3, rx1 - 0.5, 164.6, 7.8, c_muted, "mono", 0.025, align="right", max_w=bay_r_w)
    add(3, "R", rx0, 149.0, rx1, 169.5, [
        f'<rect x="{rx0:.1f}" y="149.0" width="{bay_r_w:.1f}" height="1.2" fill="{c_ink1}"/>', g_r_foot,
    ])
    return blocks


_SIG_ACT_MS = 4500
_SIG_TRANS_MS = 500
_SIG_HOLD_MS = _SIG_ACT_MS - _SIG_TRANS_MS
_SIG_CYCLE_MS = 3 * _SIG_ACT_MS
_SIG_STARTS = tuple(i * _SIG_ACT_MS + _SIG_HOLD_MS for i in range(3))
# Zero end slopes at each extremum. Advance a little faster on release than on approach.
_INK_EASE = "cubic-bezier(.35,0,.49,1)"
_TRAVEL_EASE = "cubic-bezier(.33333,0,.66667,1)"  # smoothstep, also used to bake the reference positions


def _motion_frames(stops: list[tuple[float, str]], cycle: float = _SIG_CYCLE_MS) -> str:
    """Group identical neighbouring declarations without losing either end of a dwell."""
    groups: list[tuple[list[str], str]] = []
    for t, decl in sorted(stops):
        pct = f"{t * 100 / cycle:.2f}".rstrip("0").rstrip(".") + "%"
        if groups and groups[-1][0][-1] == pct:
            times, previous = groups[-1]
            times.pop()
            if not times:
                groups.pop()
            decl = previous + ";" + decl
        if not groups or groups[-1][1] != decl:
            groups.append(([], decl))
        if not groups[-1][0] or groups[-1][0][-1] != pct:
            groups[-1][0].append(pct)
    return "".join(f'{",".join(times)}{{{decl}}}' for times, decl in groups)


def _pass_height(path: list[list[float]], x: float) -> float:
    """Blend nearby face heights over roughly one head width so adjacent rails bend together."""
    weights = [math.exp(-.5 * ((px - x) / 84) ** 2) for px, _ in path]
    return sum(w * py for w, (_, py) in zip(weights, path)) / sum(weights)


def _ink_motion(
    parts: list[_SigHeaderPart] | list[_IdentityPart], paths: list[list[list[float]]],
    act_ms: float, hold_ms: float, *, header: bool,
) -> list[str]:
    """Propagate a pressure wave from the departing head, then capture the ink at its new dock.

    CSS interpolates properties independently. 'translate' carries the long horizontal throw,
    'transform' the local recoil, lift and bank. Their extrema are offset so velocity is continuous
    and the letters never stall at the crest. The two tracks share the same clock and pivot.
    """
    bounds = _SIG_POP_BOUNDS if header else _ID_FLIGHT_BOUNDS
    period = act_ms - hold_ms
    cycle = 3 * act_ms
    rest = "transform:none"

    def dock(x: float) -> str:
        return f"{rest};translate:{x:g}px"

    tracks = [[(0., dock(0))] for _ in parts]
    for act, path in enumerate(paths):
        hx, hy = path[0]
        direction = math.copysign(1, path[-1][0] - hx)
        # In the closing act the left wing also feels the returning right wing, inside edge first.
        distances = [math.hypot(p.x + p.docks[act] - hx, p.y - hy) for p in parts]
        nearest = min(distances, default=0.)
        for part, stops, distance in zip(parts, tracks, distances):
            x0, x1 = part.docks[act], part.docks[(act + 1) % 3]
            glyph = part.kind == "g"
            # The left half passes through the centre on the split. The right half returns across it.
            left_wing = part.x + part.docks[2] < bounds[2] / 2
            crossing = act == 0 or (act == 1 and left_wing) or (act == 2 and not left_wing)
            receiving = act == 2 and left_wing
            delay = (distance - nearest) * .43
            strength = .55 + .45 * math.exp(-((distance / 265) ** 2))
            start = act * act_ms + hold_ms
            if crossing:
                start += -112 + delay
                duration = period + 45
            elif receiving:
                # The return hits the inside edge first, with maximum compression at the join.
                start += period * (.065 if header and not glyph else .19) + delay * .55
                duration = period * .68
            else:
                start += -46 + delay * .68
                duration = period * .85
            start = min(start, cycle - duration - 2)
            end = start + duration
            pressure = direction if crossing or act == 1 else -1
            tilt = (6.5 if glyph else 2.8) * strength
            kick = (7 if crossing else 10) * strength
            bank = .24
            height = _pass_height(path, part.x + (x0 + x1) / 2)
            if header:
                # The left ribbon and right letters trade places on the split and reunion.
                # Let the ribbon dive below the letters while they vault the frame.
                if not glyph and left_wing and act:
                    rise = 18 if receiving else 15
                    bank = .84
                elif glyph and not receiving:
                    rise = -24 + .1 * (height - 100)
                    if act == 1 and not crossing:
                        bank = .93
                else:
                    rise = -18 if crossing else -8
            elif glyph:
                rise = 26 + .13 * (height - 95) - part.y if crossing else -12
            else:
                rise = (143 if part.y < 130 else 162) - part.y if crossing else 9
            rise *= .84 + .16 * strength

            def local(dx: float, dy: float, angle: float, scale: float) -> str:
                dx, dy = _bounded_shift(part.box, dx, dy, angle, scale, bounds)
                return "transform:" + _sig_matrix(round(dx, 1), round(dy, 1), angle, scale)

            # The first maximum of an underdamped step is exp(-pi * damping ratio / sqrt(1-zeta²)).
            # The dock absorbs the small return stroke instead of oscillating through the reading hold.
            zeta = .78 if act == 2 else .72
            ratio = math.exp(-math.pi * zeta / math.sqrt(1 - zeta * zeta))
            overshoot = (x1 - x0) * ratio
            recoil = 0.
            if receiving:
                # Yield to the incoming half, leaving space for its overshoot. A long
                # ribbon also has to slide back under the raised letters before docking.
                recoil = -12 if abs(x0) < 20 else -7
                kick *= .32
                overshoot = 1.2
            stops.extend([
                (start, dock(x0)),
                (start + duration * .13, f"translate:{x0:g}px"),
                (start + duration * .18, local(pressure * kick, rise * bank, pressure * tilt, 1 - .071 * strength)),
                (start + duration * .49, local(recoil, rise, -pressure * tilt * .87, 1 + .063 * strength)),
                (start + duration * .74, f"translate:{x1 + overshoot:.2f}px"),
                (start + duration * .79, f"transform:translateY({-.085 * rise:.1f}px)"),
                (end, dock(x1)),
            ])
    return [_motion_frames(stops + [(cycle, dock(0))], cycle) for stops in tracks]


def _sig_header_keyframes(parts: list[_SigHeaderPart], paths: list[list[list[float]]]) -> list[str]:
    return _ink_motion(parts, paths, _SIG_ACT_MS, _SIG_HOLD_MS, header=True)


def _sig_data_keyframes(blocks: list[_SigDataBlock], paths: list[list[list[float]]]) -> list[str]:
    """Slide the modules on short rails, in order of contact with the head and its trailing wake."""
    tracks = []
    for block in blocks:
        cx, cy = block.pivot
        act = block.act - 1
        hx, hy = paths[act][0]
        side = -1 if block.side == "L" else 1
        width = block.x1 - block.x0
        # The pounce compresses successive heat columns. On the wings the impulse fans out
        # from the centre and travels down the rows, with less roll on long rules and labels.
        distance = math.hypot(cx - hx, .7 * (cy - hy))
        across = (distance - (140, 105, 135)[act]) / (370, 350, 180)[act]
        down = (cy - 60) / 104
        wave = .76 * min(1., max(0., across)) + .24 * down
        hit = _SIG_STARTS[act] + (52 if act == 2 and side < 0 else 146) * wave
        # Follow the tail across a vacated bay. Allow the old language and repository
        # rows to clear before reusing their space on the two same-side exchanges.
        if act == 0:
            reveal = 171 + .22 * (cx - _SIG_BAY1[0]) + 19 * down
        elif act == 1:
            reveal = 141 + .28 * (652 - cx) + 24 * down
        elif side < 0:
            reveal = 126 + 100 * down
        else:
            reveal = 208 + .26 * (cx - _SIG_WINGS[1][0]) + 31 * down
        enter = _SIG_STARTS[act - 1] + reveal
        normal = math.tanh((cy - _pass_height(paths[act], cx) - 6) / 42)
        run = side * (42 - 13 * wave)
        lift = 10 * normal
        angle = side * (3 * normal - .6) * 85 / (85 + width)

        def slide(amount: float, stretch: float) -> str:
            return "transform:" + _sig_matrix(run * amount, lift * amount, angle * amount, stretch)

        shown = "transform:translate(0px);opacity:1"
        hidden = "transform:translate(0px);opacity:0"
        seam = shown if act == 0 else hidden
        # Opacity trims the tail of the outgoing slide, independently of the velocity.
        stops = [
            (0., seam), (hit, shown), (hit + 23, "opacity:1"),
            (hit + 148, slide(1, .957) + ";opacity:0"),
            (enter, slide(.84, 1.035) + ";opacity:0"),
            (enter + 113, "opacity:1"),
            (enter + 135, slide(-.078, .978)),
            (enter + 185, slide(.014, 1.006)),
            (enter + 220, shown), (_SIG_CYCLE_MS, seam),
        ]
        tracks.append(_motion_frames(stops))
    return tracks


def _sig_bg_wipe_kf(act: int) -> str:
    hidden = "clip-path:polygon(118% 0%,130% 0%,118% 100%,106% 100%)"
    full = "clip-path:polygon(-16% 0%,130% 0%,118% 100%,-28% 100%)"
    stops = [(0., full if act == 1 else hidden)]
    for i, t in enumerate(_SIG_STARTS):
        if i + 1 == act:
            stops.extend([(t, full), (t + _SIG_TRANS_MS * .61, hidden)])
        elif (i + 1) % 3 + 1 == act:
            stops.extend([(t + _SIG_TRANS_MS * .24, hidden), (t + _SIG_TRANS_MS, full)])
    stops.append((_SIG_CYCLE_MS, full if act == 1 else hidden))
    return _motion_frames(stops)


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
    """Build a 680x180 full-card 3-act 2.5D particle-block signature SVG."""
    if signature_theme not in ("auto", "light", "dark"):
        raise ValueError(f"signature_theme must be 'auto', 'light', or 'dark', got {signature_theme!r}")
    theme = THEMES[variant_id]
    cdir = char_dir_override or (CHARS_DIR / variant_id)
    sig_dir = cdir / "sig_cels"
    sig_meta_p = sig_dir / "meta.json"
    if not sig_meta_p.is_file():
        raise FileNotFoundError(f"Missing pre-baked full-card signature assets in {sig_dir}")
    sig_meta: dict[str, list[float]] = json.loads(sig_meta_p.read_text(encoding="utf-8"))
    needed_keys = ("s1", "s2_body", "s2_crystal", "s3")
    for hk in needed_keys:
        if hk not in sig_meta or not (sig_dir / f"{hk}.webp").is_file():
            raise FileNotFoundError(f"Missing pre-baked signature layer {hk!r} in {sig_dir}")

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

    ribbons = derive_ribbons(cfg, stats, ge)
    glyph_defs: dict[str, str] = {}
    header_parts, _wml, _wmr = _sig_build_header(
        owner, cfg, theme, ge, glyph_defs, ribbons, c_ink1, c_ink2, c_muted,
    )
    blocks = _sig_build_data_blocks(
        owner, stats, sync_date, theme, ge, glyph_defs,
        c_bg, c_alt, c_ink1, c_ink2, c_muted, c_lv1, c_strip_bg, c_strip_fg, c_streak_fg,
    )
    glyph_defs_joined = "".join(glyph_defs.values())

    card_decor = (
        f'<polygon points="14.0,18.0 190.0,18.0 120.0,72.0 14.0,58.0" fill="{c_alt}" opacity="0.65"/>'
        f'<polygon points="14.0,142.0 430.0,120.0 418.0,178.5 14.0,178.5" fill="{c_alt}" opacity="0.55"/>'
    )
    # Act I right stage: its slanted edge sits +14 px right of the data bay so every Act I block keeps
    # >= 10 px clear of the purple divider while the character silhouette still owns x >= 431.
    bg_s1 = (
        f'<polygon points="438,18 666,18 666,178.5 416,178.5" fill="{theme.stage_dark}"/>'
        f'<polygon points="416,178.5 438,18 548,106" fill="{theme.stage_mid}"/>'
        f'<polygon points="548,106 666,18 666,126" fill="{theme.stage_mid}"/>'
        f'{star4_poly(566, 96, 74, 21, theme.accent)}'
        f'<g transform="translate(566 96) rotate(45) translate(-566 -96)">{star4_poly(566, 96, 55, 16, theme.accent_alt)}</g>'
        f'{star4_poly(638, 40, 10, 3, theme.stage_light)}'
        f'<polygon points="434,18 440,18 418,178.5 412,178.5" fill="{theme.accent}"/>'
    )
    bg_s2 = (
        f'<polygon points="14,18 298,18 286,178.5 14,178.5" fill="{theme.stage_dark}"/>'
        f'<polygon points="14,18 174,18 226,178.5 14,178.5" fill="{theme.stage_mid}"/>'
        f'<polygon points="52,178.5 160,18 178,18 70,178.5" fill="{theme.accent}"/>'
        f'<polygon points="82,178.5 190,18 199,18 91,178.5" fill="{theme.accent_alt}"/>'
        f'{star4_poly(142, 42, 10, 3, theme.stage_light)}'
        f'<polygon points="296,18 302,18 290,178.5 284,178.5" fill="{theme.accent_alt}"/>'
    )
    bg_s3 = (
        f'<polygon points="190,18 490,18 486,178.5 194,178.5" fill="{theme.stage_dark}"/>'
        f'<polygon points="196,178.5 250,18 330,18 276,178.5" fill="{theme.accent}" opacity="0.85"/>'
        f'<polygon points="484,178.5 430,18 350,18 404,178.5" fill="{theme.accent_alt}" opacity="0.80"/>'
        f'<polygon points="190,178.5 340,98 490,178.5" fill="{theme.stage_mid}" opacity="0.55"/>'
        f'{star4_poly(340, 90, 62, 17, theme.stage_mid)}'
        f'{star4_poly(240, 44, 9, 2.8, theme.stage_light)}'
        f'{star4_poly(446, 146, 9, 2.8, theme.stage_light)}'
    )
    frame_border = (
        f'<rect x="14.0" y="18.0" width="652.0" height="160.5" rx="3" fill="none" '
        f'stroke="{c_border}" stroke-width="2.4"/>'
    )
    clips_defs = (
        '<clipPath id="sigCardClip"><rect x="14.0" y="18.0" width="652.0" height="160.5" rx="3"/></clipPath>'
        '<clipPath id="sigPopClip"><rect x="0" y="0" width="680" height="178.5"/></clipPath>'
    )
    safe_owner = owner.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    # A shorter filter keeps thin details sharp without the extra translucent
    # rings that inflate the alpha planes of the small signature cels.
    sig_filter = "HAMMING"
    q_sig = validate_quality(cfg.quality)
    shd, shq, shaq, scd, scq, scaq = (0.0, 0, 0, 0.0, 0, 0) if q_sig >= MAX_QUALITY else _sig_raster_params(q_sig)

    # Static single-act pose mode: zero @keyframes, only the active act stage + blocks + hold layer.
    if pose_override in (1, 2, 3):
        act_idx = pose_override
        active_bg = {1: bg_s1, 2: bg_s2, 3: bg_s3}[act_idx]
        char_defs: list[str] = []
        char_use_parts: list[str] = []
        hk = {1: "s1", 2: "s2_body", 3: "s3"}[act_idx]
        bx, by, bw, bh = sig_meta[hk]
        tw_h = 0 if q_sig >= MAX_QUALITY else max(1, round(bw * shd))
        th_h = 0 if q_sig >= MAX_QUALITY else max(1, round(bh * shd))
        st_jobs = [(hk, sig_dir / f"{hk}.webp", tw_h, th_h, shq, shaq)]
        if act_idx == 2:
            cx, cy, cw_c, ch_c = sig_meta["s2_crystal"]
            tw_cr = 0 if q_sig >= MAX_QUALITY else max(1, round(cw_c * shd))
            th_cr = 0 if q_sig >= MAX_QUALITY else max(1, round(ch_c * shd))
            st_jobs.append(("s2_crystal", sig_dir / "s2_crystal.webp", tw_cr, th_cr, shq, shaq))
        st_enc = _encode_webp_batch(st_jobs, resample=sig_filter)
        char_defs.append(f'<image id="sig_{hk}" x="{bx}" y="{by}" width="{bw}" height="{bh}" href="data:image/webp;base64,{st_enc[hk]}"/>')
        char_use_parts.append(f'<use href="#sig_{hk}"/>')
        if act_idx == 2:
            cx, cy, cw_c, ch_c = sig_meta["s2_crystal"]
            char_defs.append(f'<image id="sig_s2_crystal" x="{cx}" y="{cy}" width="{cw_c}" height="{ch_c}" href="data:image/webp;base64,{st_enc["s2_crystal"]}"/>')
            char_use_parts.append('<use href="#sig_s2_crystal"/>')
        header_static = []
        for i, p in enumerate(header_parts):
            dx = 0.0 if act_idx == 1 else (p.dock2 if act_idx == 2 else p.dock3)
            tr = f' transform="translate({dx:.2f} 0)"' if abs(dx) > 1e-4 else ""
            header_static.append(f'<g class="h{i}"{tr}>{p.svg}</g>')
        data_static = [
            f'<g class="b{i}">{b.svg}</g>' for i, b in enumerate(blocks) if b.act == act_idx
        ]
        static_svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 180" width="680" height="180" role="img" aria-labelledby="sigTitle sigDesc">
  <title id="sigTitle">{safe_owner} // GitHub Signature</title>
  <desc id="sigDesc">Constructivist GitHub signature card for {safe_owner} (680x180): 1-year contributions, featured repositories, language spectrum, and global metrics.</desc>
    <style>
{theme_css}
    .dust {{ transform: scale(0); }}
  </style>
  <defs>
    {clips_defs}
    {glyph_defs_joined}
    {"".join(char_defs)}
  </defs>
  <g clip-path="url(#sigCardClip)">
    <rect x="14.0" y="18.0" width="652.0" height="160.5" fill="{c_bg}"/>
    {card_decor}
    {active_bg}
    {"".join(data_static)}
    {frame_border}
  </g>
  <g clip-path="url(#sigPopClip)">
    {"".join(header_static)}
  </g>
  <g clip-path="url(#sigPopClip)" style="filter: drop-shadow(-2.2px 2.2px 0px rgba(17, 16, 36, 0.22));">
    {"".join(char_use_parts)}
  </g>
</svg>
"""
        ET.fromstring(static_svg)
        return static_svg

    # All three layers share the same millisecond clock, independent of the cel count.
    cycle_ms = _SIG_CYCLE_MS
    flights = json.loads((sig_dir / "motion.json").read_text(encoding="utf-8"))
    n_sig_trans = len(flights[0]["origins"]) if flights else 0
    if len(flights) != 3 or not n_sig_trans or any(len(f["origins"]) != n_sig_trans for f in flights):
        raise ValueError("Expected three complete signature flights with equal cel counts")
    dt_cel = _SIG_TRANS_MS / n_sig_trans
    paths = []
    for flight in flights:
        x0, x1 = flight["x"]
        arc = flight["arc"]
        paths.append([[x0, arc[0][1]], *flight["origins"], [x1, arc[-1][1]]])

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

    sv_keys: list[str] = [f"sv{v_idx}_{c_idx:02d}" for v_idx in (1, 2, 3) for c_idx in range(n_sig_trans)]
    sig_jobs: list[tuple[str, Path, int, int, int, int]] = []
    for hk in ("s1", "s2_body", "s2_crystal", "s3"):
        _, _, bw_s, bh_s = sig_meta[hk]
        tw_s = 0 if q_sig >= MAX_QUALITY else max(1, round(bw_s * shd))
        th_s = 0 if q_sig >= MAX_QUALITY else max(1, round(bh_s * shd))
        sig_jobs.append((hk, sig_dir / f"{hk}.webp", tw_s, th_s, shq, shaq))
    for sk in sv_keys:
        _, _, bw_s, bh_s = sig_meta[sk]
        tw_s = 0 if q_sig >= MAX_QUALITY else max(1, round(bw_s * scd))
        th_s = 0 if q_sig >= MAX_QUALITY else max(1, round(bh_s * scd))
        sig_jobs.append((sk, sig_dir / f"{sk}.webp", tw_s, th_s, scq, scaq))
    for sk in sig_idle_keys:
        _, _, bw_s, bh_s = sig_meta[sk]
        tw_s = 0 if q_sig >= MAX_QUALITY else max(1, round(bw_s * shd))
        th_s = 0 if q_sig >= MAX_QUALITY else max(1, round(bh_s * shd))
        sig_jobs.append((sk, sig_dir / f"{sk}.webp", tw_s, th_s, shq, shaq))
    sig_enc = _encode_webp_batch(sig_jobs, resample=sig_filter)

    defs_imgs: list[str] = []
    for hk in ("s1", "s2_body", "s2_crystal", "s3"):
        bx, by, bw, bh = sig_meta[hk]
        defs_imgs.append(f'<image id="sig_{hk}" x="{bx}" y="{by}" width="{bw}" height="{bh}" href="data:image/webp;base64,{sig_enc[hk]}"/>')
    for sk in sv_keys:
        bx, by, bw, bh = sig_meta[sk]
        defs_imgs.append(f'<image id="sig_{sk}" x="{bx}" y="{by}" width="{bw}" height="{bh}" href="data:image/webp;base64,{sig_enc[sk]}"/>')
    for sk in sig_idle_keys:
        bx, by, bw, bh = sig_meta[sk]
        defs_imgs.append(f'<image id="sig_{sk}" x="{bx}" y="{by}" width="{bw}" height="{bh}" href="data:image/webp;base64,{sig_enc[sk]}"/>')

    hold_vis_spans = {i + 1: [(i * _SIG_ACT_MS, t)] for i, t in enumerate(_SIG_STARTS)}
    n_idle_cycles = int(idles_meta.get("n_cycles", 1)) if idles_meta is not None else 1
    idle_sequences: dict[str, Any] = (idles_meta.get("sequences") or {}) if idles_meta is not None else {}
    all_vis_ranges: dict[str, list[tuple[float, float]]] = {}
    for k in (1, 2, 3):
        base_key = f"p{k}"
        seq = idle_sequences.get(str(k))
        if seq:
            act_ranges = _expand_hold_idle_ranges(hold_vis_spans[k], base_key, seq, n_idle_cycles, key_map=sig_key_map)
        else:
            act_ranges = _expand_hold_idle_ranges(hold_vis_spans[k], base_key, [[base_key, 1]], 1, key_map=sig_key_map)
        for fk_r, rngs in act_ranges.items():
            all_vis_ranges.setdefault(fk_r, []).extend(rngs)

    vis_kf_blocks: list[str] = []
    vis_cls_blocks: list[str] = []
    for sk in ("s1", "s2", "s3", *sig_idle_keys):
        vis_kf_blocks.append(f"    @keyframes svis_{sk} {{ {_vis_step_from_ranges(all_vis_ranges.get(sk, []), cycle_ms)} }}")
        vis_cls_blocks.append(f"    .svis-{sk} {{ animation: svis_{sk} {cycle_ms}ms steps(1, end) 0ms infinite; }}")
    for v_idx, t_base in enumerate(_SIG_STARTS, 1):
        for c_idx in range(n_sig_trans):
            sk = f"sv{v_idx}_{c_idx:02d}"
            f0 = t_base + c_idx * dt_cel
            vis_kf_blocks.append(f"    @keyframes svis_{sk} {{ {build_vis_step([(f0, f0 + dt_cel)], total=cycle_ms)} }}")
            vis_cls_blocks.append(f"    .svis-{sk} {{ animation: svis_{sk} {cycle_ms}ms steps(1, end) 0ms infinite; }}")

    hidden_svis_parts = [".svis-s2", ".svis-s3"]
    if sv_keys:
        hidden_svis_parts.append(", ".join(f".svis-{sk}" for sk in sv_keys))
    hidden_svis_parts.extend(f".svis-{sk}" for sk in sig_idle_keys)
    hidden_svis_sel = ", ".join(hidden_svis_parts)

    header_tracks = _sig_header_keyframes(header_parts, paths)
    data_tracks = _sig_data_keyframes(blocks, paths)
    # Keep the character travelling between exposures. Each drawing is registered to
    # the same face pivot while the independent x and y tracks run at display rate.
    first_x = flights[0]["x"][0]
    first_y = flights[0]["arc"][0][1]
    travel_stops = [(0., f"transform:translateY({first_y:.2f}px);translate:{first_x}px")]
    sv_groups = []
    for v_idx, (t, flight) in enumerate(zip(_SIG_STARTS, flights), 1):
        x0, x1 = flight["x"]
        travel_stops.extend([(t, f"translate:{x0}px"), (t + _SIG_TRANS_MS, f"translate:{x1}px")])
        for u, y in flight["arc"]:
            travel_stops.append((t + u * _SIG_TRANS_MS, f"transform:translateY({y:.2f}px)"))
        for i, (x, y) in enumerate(flight["origins"]):
            sk = f"sv{v_idx}_{i:02d}"
            sv_groups.append(f'<use class="svis-{sk}" href="#sig_{sk}" x="{-x}" y="{-y}"/>')
    sv_stage = '<g class="sig-travel">' + "".join(sv_groups) + '</g>'
    ink_tracks = {f"h{i}": track for i, track in enumerate(header_tracks)}
    ink_tracks.update({f"b{i}": track for i, track in enumerate(data_tracks)})
    ink_css = "".join(f"@keyframes {name}{{{track}}}" for name, track in ink_tracks.items())
    bg_wipes = {a: _sig_bg_wipe_kf(a) for a in (1, 2, 3)}

    hidden_poly = "polygon(118% 0%,130% 0%,118% 100%,106% 100%)"
    full_poly = "polygon(-16% 0%,130% 0%,118% 100%,-28% 100%)"
    crystal_kf = (
        "0%,33%{opacity:0;transform:translate(4px,-4px)}"
        "34.5%{opacity:1;transform:translate(0px,0px)}"
        "40%{transform:translate(0px,-1.8px)}"
        "46%{transform:translate(1.2px,0.8px)}"
        "52%{transform:translate(-1px,-1.4px)}"
        "58%{transform:translate(0.8px,1px)}"
        "62%{opacity:1;transform:translate(0px,0px)}"
        "63.5%,100%{opacity:0;transform:translate(4px,-4px)}"
    )
    dust_kf = _motion_frames([
        (t, "transform:scale(0)") for t in (0, _SIG_CYCLE_MS)
    ] + [
        (t + dt, "transform:" + pose) for t in _SIG_STARTS for dt, pose in (
            (0, "translate(6px,0) rotate(0deg) scale(0)"), (152, "translate(14px,1px) rotate(28deg) scale(.73)"),
            (360, "translate(26px,4px) rotate(74deg) scale(0)"),
        )
    ])

    n_letters = sum(p.kind == "g" for p in header_parts)
    sig_top_css = f"""
{theme_css}
{chr(10).join(vis_kf_blocks)}

    @keyframes sigBgWipe1   {{ {bg_wipes[1]} }}
    @keyframes sigBgWipe2   {{ {bg_wipes[2]} }}
    @keyframes sigBgWipe3   {{ {bg_wipes[3]} }}
    @keyframes sigCrystal2  {{ {crystal_kf} }}
    @keyframes sigDust      {{ {dust_kf} }}
    @keyframes sigTravel {{ {_motion_frames(travel_stops)} }}
    @keyframes sigRim {{ 0%,87%{{stroke-width:0}}91%,96%{{stroke-width:7}}100%{{stroke-width:0}} }}
    {ink_css}

    .svis-s1 {{ visibility: visible; }}
    {hidden_svis_sel} {{ visibility: hidden; }}
    .sig-bg {{ transform-box: fill-box; clip-path: {hidden_poly}; }}
    .sig-bg1 {{ clip-path: {full_poly}; }}
    .sig-crystal2 {{ opacity: 0; transform: translate(4px,-4px); }}
    .sig-header-popout {{ stroke-width: 0; }}
    .sig-header-popout > :nth-child(-n+{n_letters}) {{ paint-order: stroke; stroke: var(--sc-bg); stroke-linejoin: round; }}
    .dust {{ stroke: none; transform-box: fill-box; transform-origin: center; transform: scale(0); }}
    .sig-char-popout {{ filter: drop-shadow(-2.2px 2.2px 0px rgba(17, 16, 36, 0.22)); }}
"""

    boot_bindings = [
        *vis_cls_blocks,
        *(f"    .sig-bg{i} {{ animation: sigBgWipe{i} {cycle_ms}ms ease-in-out infinite; }}" for i in (1, 2, 3)),
        f"    .sig-crystal2 {{ animation: sigCrystal2 {cycle_ms}ms ease-in-out infinite; }}",
        f"    .sig-header-popout {{ animation: sigRim {_SIG_ACT_MS}ms ease-in-out infinite; }}",
        f"    .sig-travel {{ animation: sigTravel {cycle_ms}ms {_TRAVEL_EASE} infinite; }}",
        f"    .dust {{ animation: sigDust {cycle_ms}ms {_INK_EASE} infinite; }}",
        *(f".{nm}{{animation:{nm} {cycle_ms}ms {_INK_EASE} infinite}}" for nm in ink_tracks),
    ]
    sig_boot_css = f"""
{chr(10).join(boot_bindings)}

    @media (prefers-reduced-motion: reduce) {{
      svg, svg * {{ animation: none !important; }}
      {hidden_svis_sel}, .sig-crystal2, .sig-bg2, .sig-bg3 {{ display: none !important; }}
    }}
"""

    sig_idle_stage = "\n      ".join(
        f'<g class="svis-{sk}"><use href="#sig_{sk}"/></g>' for sk in sig_idle_keys
    )
    defs_joined = "\n    ".join(defs_imgs)
    # Persistent Layer 1 rides the pop-out clip above the frame line (and under the character), so
    # its skyline crossings are true 2.5D fly-overs instead of glyphs cut by the inner card frame.
    header_dynamic = "\n      ".join(
        f'<g class="h{i}" transform-origin="{p.x:.1f} {p.y:.1f}">{p.svg}</g>' for i, p in enumerate(header_parts)
    )
    data_dynamic = "\n      ".join(
        f'<g class="b{i}" transform-origin="{b.pivot[0]:.1f} {b.pivot[1]:.1f}"'
        + (' opacity="0"' if b.act != 1 else "")
        + f'>{b.svg}</g>'
        for i, b in enumerate(blocks)
    )

    sig_svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 180" width="680" height="180" role="img" aria-labelledby="sigTitle sigDesc">
  <title id="sigTitle">{safe_owner} // GitHub Signature</title>
  <desc id="sigDesc">Animated 3-act 2.5D full-card Constructivist GitHub signature for {safe_owner} (680x180): 1-year contributions, featured repositories, language spectrum, and global metrics.</desc>
  <style>{sig_top_css}
  </style>
  <defs>
    {clips_defs}
    {glyph_defs_joined}
    {defs_joined}
  </defs>
  <g clip-path="url(#sigCardClip)">
    <rect x="14.0" y="18.0" width="652.0" height="160.5" fill="{c_bg}"/>
    {card_decor}
    <g class="sig-bg sig-bg1">{bg_s1}</g>
    <g class="sig-bg sig-bg2">{bg_s2}</g>
    <g class="sig-bg sig-bg3">{bg_s3}</g>
    {data_dynamic}
    {frame_border}
  </g>
  <g class="sig-header-popout" clip-path="url(#sigPopClip)">
    {header_dynamic}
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

    # All six wipes sit behind the roaming character. Share the frame and the three painted
    # bays across cells so the direct-upload byte budget goes to the motion of the type.
    dark, mid, violet, blue = theme.stage_dark, theme.stage_mid, theme.accent, theme.accent_alt
    panels = (
        f'<path class="ca" opacity=".58" d="M18 36H196L122 88 18 70Z"/>'
        f'<path fill="{dark}" d="M316 36H556V168H286Z"/>'
        f'<path fill="{mid}" d="M290 168L320 36 436 108ZM436 108L556 36V132Z"/>'
        f'<use href="#s" transform="translate(436 102) scale(6.6)" fill="{violet}"/>'
        f'<use href="#s" transform="translate(436 102) rotate(45) scale(5)" fill="{blue}"/>'
        f'<use href="#s" x="524" y="52"/><use href="#s" x="338" y="142" fill="{blue}"/>'
        f'<path fill="{violet}" d="M312 36h4l-30 132h-4Z"/>',
        f'<path class="ca" opacity=".56" d="M382 168L444 36H556V168Z"/>'
        f'<path fill="{dark}" d="M18 36H290L318 168H18Z"/>'
        f'<path fill="{mid}" d="M18 36H208L266 168H18Z"/>'
        f'<path fill="{violet}" d="M68 168L176 36h18L86 168Z"/>'
        f'<path fill="{blue}" d="M94 168L202 36h8L102 168ZM290 36h4l28 132h-4Z"/>'
        f'<use href="#s" x="58" y="56"/><use href="#s" x="250" y="138" fill="{violet}"/>',
        f'<path class="ca" opacity=".55" d="M18 36H116L78 76 18 62ZM468 168L508 114H556V168Z"/>'
        f'<path fill="{dark}" d="M154 36H422L442 168H136Z"/>'
        f'<path fill="{mid}" d="M154 36L289 102 136 168ZM422 36L289 102 442 168Z"/>'
        f'<path fill="{violet}" d="M196 36h16L380 168h-16ZM150 36h4L136 168h-4Z"/>'
        f'<path fill="{blue}" d="M364 36h16L212 168h-16ZM422 36h4l20 132h-4Z"/>'
        f'<use href="#s" transform="translate(289 98) scale(5.6)" fill="{mid}"/>'
        f'<use href="#s" x="176" y="54"/><use href="#s" x="402" y="54"/>',
    )
    th, pad = 174, 4
    defs_xml = [
        '<rect id="box" x="18" y="36" width="538" height="132" rx="3"/>',
        '<use id="bd" href="#box" fill="none" stroke-width="2.3"/>',
        '<clipPath id="c"><use href="#box"/></clipPath>',
        '<path id="s" d="M0-10 2-2 10 0 2 2 0 10-2 2-10 0-2-2Z"/>',
    ]
    for i in (range(3) if include_wipe_rows else acts):
        defs_xml.append(f'<g id="a{i}" fill="{theme.stage_light}"><use href="#box" class="cb"/>{panels[i]}</g>')
    rows = [f'<use href="#a{i}"/>' for i in acts]
    if include_wipe_rows:
        rows.append(f'<use href="#box" fill="{dark}"/><path fill="{mid}" d="M96 168L216 36H420L300 168Z"/>')
        # Sweep the new bay in through a slanted mask and mark its leading edge.
        for prev, nxt, x, dx in ((0, 1, 442, 28), (1, 2, 290, -28), (1, 2, 436, 28), (2, 0, 370, -28), (2, 0, 230, -28)):
            edge = 18 if dx > 0 else 556
            key = f"w{len(rows)}"
            defs_xml.append(f'<clipPath id="{key}"><path d="M{edge} 36H{x}l{dx} 132H{edge}Z"/></clipPath>')
            rows.append(
                f'<use href="#a{prev}"/><use href="#a{nxt}" clip-path="url(#{key})"/>'
                f'<path d="M{x} 36l{dx} 132" stroke="{violet}" stroke-width="12"/>'
                f'<path d="M{x + 9} 36l{dx} 132" stroke="{blue}" stroke-width="6"/>'
            )
    sh = len(rows) * (th + pad) - pad
    cells = "".join(
        f'<g transform="translate(0 {i * (th + pad)})"><g clip-path="url(#c)">{row}</g>'
        f'<use href="#bd"/></g>'
        for i, row in enumerate(rows)
    )
    strip_svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="626" height="{sh}">'
        f'{style_xml}<defs>{"".join(defs_xml)}</defs>{cells}</svg>'
    )
    return base64.b64encode(strip_svg.encode("utf-8")).decode("ascii"), th, sh


@dataclasses.dataclass(frozen=True)
class _IdentityPart:
    """One piece of ink: its rest bounding box and the Act III horizontal offset (Act II is one bay right)."""

    kind: str
    box: tuple[float, float, float, float]
    split: float
    svg: str

    @property
    def x(self) -> float:
        return (self.box[0] + self.box[2]) * 0.5

    @property
    def y(self) -> float:
        return (self.box[1] + self.box[3]) * 0.5

    @property
    def docks(self) -> tuple[float, float, float, float]:
        return 0, 288, self.split, 0


# 626x174 stage: inner card x=18..556 / y=36..168 with a 14 px safe margin for resting ink, the Act III
# left ribbons must stop short of the centred character (ink x >= 141), and flight stays inside the canvas.
_ID_SAFE = (32.0, 50.0, 542.0, 154.0)
_ID_LEFT_LIMIT = 135.0
_ID_FLIGHT_BOUNDS = (4.0, 4.0, 622.0, 170.0)


_SVG_NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[Ee][-+]?\d+)?"


def _wordmark_contours(d: str) -> list[tuple[str, list[tuple[float, float]]]]:
    """Keep curves verbatim. Only a relative moveto needs rebasing when removing a preceding contour."""
    tokens = list(re.finditer(rf"{_SVG_NUMBER}|[a-zA-Z]", d))
    arity = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7}
    contours: list[tuple[str, list[tuple[float, float]]]] = []
    x = y = 0.0
    i = 0
    while i < len(tokens):
        start = i
        cmd = tokens[i][0]
        if cmd not in ("M", "m"):
            raise ValueError("Expected a moveto in wordmark path")
        points: list[tuple[float, float]] = []
        while i < len(tokens) and (i == start or tokens[i][0] not in ("M", "m")):
            if tokens[i][0].isalpha():
                cmd = tokens[i][0]
                i += 1
            op = cmd.upper()
            if op == "Z":
                x, y = points[0]
                cmd = ""
                continue
            n = arity[op]
            args = [float(t[0]) for t in tokens[i:i + n]]
            i += n
            ox, oy = (x, y) if cmd.islower() else (0.0, 0.0)
            if op == "H":
                x = ox + args[0]
            elif op == "V":
                y = oy + args[0]
            else:
                if op != "A":
                    points.extend((ox + args[j], oy + args[j + 1]) for j in range(0, n - 2, 2))
                x, y = ox + args[-2], oy + args[-1]
            points.append((x, y))
        end = tokens[i - 1].end()
        if tokens[start][0] == "m":
            # Additional coordinate pairs following m are implicit relative lineto commands.
            tail = d[tokens[start + 2].end():end].lstrip(" ,\n\t")
            line = "l" if tail and not tail[0].isalpha() else ""
            path = f"M{points[0][0]:g} {points[0][1]:g}{line}{tail}"
        else:
            path = d[tokens[start].start():end]
        contours.append((path, points))
    return contours


def _wordmark_glyphs(fragment: str) -> list[tuple[float, float, float, float, str]]:
    """Cluster ink spans, keeping counters (same path, same fill rule) and dots with their parent glyph."""
    spans: list[tuple[float, float, float, float, ET.Element, str]] = []

    def visit(el: ET.Element, parent: dict[str, str]) -> None:
        tag = el.tag.split("}")[-1]
        attrs = {**parent, **el.attrib}
        tr = " ".join(filter(None, (parent.get("transform"), el.get("transform"))))
        if tr:
            attrs["transform"] = tr
        if tag in ("svg", "g"):
            for child in el:
                visit(child, attrs)
            return
        if tag not in ("path", "rect", "polygon", "polyline", "circle", "ellipse", "line"):
            return
        shape = ET.Element(tag, {k: v for k, v in attrs.items() if k not in ("d", "id") and not k.lower().startswith("on")})
        if tag == "path":
            contours = _wordmark_contours(el.get("d", ""))
        elif tag in ("polygon", "polyline"):
            coords = [float(n) for n in re.findall(_SVG_NUMBER, el.get("points", ""))]
            contours = [("", list(zip(coords[::2], coords[1::2])))]
        else:
            def num(k: str) -> float:
                return float(el.get(k, "0"))

            if tag == "rect":
                x, y = num("x"), num("y")
                pts = [(x, y), (x + num("width"), y + num("height"))]
            elif tag == "line":
                pts = [(num("x1"), num("y1")), (num("x2"), num("y2"))]
            else:
                x, y = num("cx"), num("cy")
                rx, ry = (num("r"), num("r")) if tag == "circle" else (num("rx"), num("ry"))
                pts = [(x - rx, y - ry), (x + rx, y + ry)]
            contours = [("", pts)]
        for path, pts in contours:
            if not pts:
                continue
            for fn, values in reversed(re.findall(r"(\w+)\s*\(([^)]+)\)", tr)):
                v = [float(s) for s in re.findall(_SVG_NUMBER, values)]
                if fn == "translate":
                    pts = [(x + v[0], y + (v[1] if len(v) > 1 else 0)) for x, y in pts]
                elif fn == "scale":
                    pts = [(x * v[0], y * v[-1]) for x, y in pts]
                elif fn == "matrix":
                    a, b, c, d, e, f = v
                    pts = [(a * x + c * y + e, b * x + d * y + f) for x, y in pts]
                elif fn == "rotate":
                    c, s = math.cos(math.radians(v[0])), math.sin(math.radians(v[0]))
                    cx, cy = v[1:] if len(v) == 3 else (0.0, 0.0)
                    pts = [(cx + c * (x - cx) - s * (y - cy), cy + s * (x - cx) + c * (y - cy)) for x, y in pts]
            xs, ys = zip(*pts)
            spans.append((min(xs), max(xs), min(ys), max(ys), shape, path))

    visit(ET.fromstring(f"<svg>{fragment}</svg>"), {})
    glyphs = []
    spans.sort(key=lambda s: s[0])
    i = 0
    while i < len(spans):
        lo, hi, top, bottom = spans[i][:4]
        paths: dict[ET.Element, list[str]] = {}
        while i < len(spans) and spans[i][0] <= hi:
            _, right, y0, y1, shape, path = spans[i]
            hi, top, bottom = max(hi, right), min(top, y0), max(bottom, y1)
            paths.setdefault(shape, []).append(path)
            i += 1
        ink = []
        for shape, ds in paths.items():
            if ds[0]:
                shape.set("d", "".join(ds))
            ink.append(ET.tostring(shape, encoding="unicode").replace(" />", "/>"))
        glyphs.append((lo, hi, top, bottom, "".join(ink)))
    return glyphs


def _chunk_text(text: str, n_chunks: int) -> list[str]:
    """Split `text` into `n_chunks` contiguous chunks (used to cap long-handle particle blocks)."""
    n = len(text)
    if n == 0:
        return []
    k = max(1, min(n_chunks, n))
    if k >= n:
        return list(text)
    cuts = [round(i * n / k) for i in range(k + 1)]
    return [text[cuts[i]:cuts[i + 1]] for i in range(k) if cuts[i + 1] > cuts[i]]


def _compact_ribbon_words(tokens: list[str]) -> list[str]:
    """Keep 1..2 word/phrase bricks per ribbon side so both rows total 10..14 particle bricks."""
    if len(tokens) <= 2:
        return tokens or ["·"]
    total = sum(len(t) for t in tokens)
    target = total / 2.0
    acc = 0
    cut = 1
    for i, tk in enumerate(tokens[:-1]):
        acc += len(tk)
        if acc >= target:
            cut = i + 1
            break
    return [" ".join(tokens[:cut]), " ".join(tokens[cut:])]


def _identity_parts(
    owner: str, cfg: ProfileConfig, theme: ThemeSpec, ge: GlyphEngine, glyph_defs: dict[str, str], ribbons: tuple[str, str],
) -> list[_IdentityPart]:
    """Share all home coordinates between static poses, reduced motion and animated output."""
    parts: list[_IdentityPart] = []
    ink = "var(--sc-ink1)"
    left, baseline = 47, 95
    if cfg.wordmark_svg_content:
        fragment = cfg.wordmark_svg_content
        for token, value in {
            "PRIMARY": ink, "SECONDARY": "var(--sc-ink2)", "MUTED": "var(--sc-muted)",
            "ACCENT": theme.accent, "ACCENT_ALT": theme.accent_alt, "CARD_BG": "var(--sc-bg)",
        }.items():
            fragment = fragment.replace("{{" + token + "}}", value)
        glyphs = _wordmark_glyphs(fragment)
        if glyphs:
            x0, x1 = glyphs[0][0], glyphs[-1][1]
            y0, y1 = min(g[2] for g in glyphs), max(g[3] for g in glyphs)
            target = x0 + (x1 - x0) * .56
            cut = min(range(1, len(glyphs)), key=lambda i: abs((glyphs[i - 1][1] + glyphs[i][0]) / 2 - target), default=1)
            right = glyphs[cut][0] if cut < len(glyphs) else x1
            scale = min(.45, 96 / max(1, glyphs[cut - 1][1] - x0), 89 / max(1, x1 - right),
                        44 / max(1, y1 - y0), 192 / max(1, x1 - x0))
            tx, ty = left - x0 * scale, 96 - y1 * scale
            for start, stop, split in ((0, cut, -8), (cut, len(glyphs), round(451 - tx - right * scale, 1))):
                # Bound CSS size for ornate marks with many isolated strokes. Never cut across the central gap.
                step = 1 if len(glyphs) <= 8 else math.ceil((stop - start) / 4)
                for j in range(start, stop, max(1, step)):
                    group = glyphs[j:min(j + step, stop)]
                    bx0, bx1 = tx + group[0][0] * scale, tx + group[-1][1] * scale
                    by0, by1 = ty + min(g[2] for g in group) * scale, ty + max(g[3] for g in group) * scale
                    parts.append(_IdentityPart(
                        "g", (bx0, by0, bx1, by1), split,
                        f'<g transform="translate({tx:g} {ty:g}) scale({scale:g})">{"".join(g[4] for g in group)}</g>',
                    ))

    if not parts:
        # Single-character wordmark particle blocks: <=12 chars = 1 char/block; 13..39 chars = max 12 merged blocks.
        face = "archivo" if len(owner) <= 12 else "bebas"
        label = owner if face == "archivo" else owner.upper()
        mid = (len(label) + 1) // 2
        hyphen = label.find("-") + 1
        cut = hyphen if hyphen and abs(hyphen - mid) <= 1 else mid
        halves = label[:cut], label[cut:]
        tracking = .02
        bounds = [ge.measure_and_build(word, face, tracking)[1] if word else (0.0, -75.0, 1.0, 0.0) for word in halves]
        size = min(42.0, 9600 / max(bounds[0][2] - bounds[0][0], 1), 7900 / max(bounds[1][2] - bounds[1][0], 1))
        height = min(42.0, size * 1.48)
        if len(label) <= 12:
            chunk_lists = [list(halves[0]), list(halves[1])]
        else:
            n_tot = 12
            l0, l1 = len(halves[0]), len(halves[1])
            n0 = max(1 if l0 else 0, min(l0, round(n_tot * l0 / max(1, l0 + l1))))
            n1 = max(1 if l1 else 0, min(l1, n_tot - n0))
            if n0 + n1 > 12 and n0 > 1:
                n0 = 12 - n1
            chunk_lists = [_chunk_text(halves[0], n0), _chunk_text(halves[1], n1)]
        x = float(left)
        for side, chunks in enumerate(chunk_lists):
            lo, top, hi, bottom = bounds[side]
            if not chunks:
                continue
            split = round(451 - x, 1) if side else -8
            advance = 0.0
            for ci, chunk in enumerate(chunks):
                _, (bx, _, _, _), adv = ge.measure_and_build(chunk, face, tracking)
                px = x + (advance + bx - lo) * size / 100.0
                svg, w = ge.text_use_g(chunk, px, baseline, size, ink, glyph_defs, face, tracking, height_px=height)
                advance += adv
                x1 = px + w
                if side and ci == len(chunks) - 1:
                    # Accent cursor bar closes the wordmark; it belongs to the last glyph block.
                    bar = round(height * .74)
                    svg += f'<rect x="{x1 + 5:.1f}" y="{baseline - bar}" width="5" height="{bar}" fill="{theme.accent}"/>'
                    x1 += 10.0
                parts.append(_IdentityPart("g", (px, baseline + top * height / 100, x1, baseline + bottom * height / 100), split, svg))
            x += (hi - lo) * size / 100 + 2

    # Ribbons: compact constructivist parallelogram word bricks laid out by measured ink width
    # (`cur_x += chip_w + seam`), so every brick is a self-contained tile with uniform seams and no
    # orphan trailing band. The left group docks under the left wordmark half in Act III and must stop
    # short of the centred character; the right group docks on the right wing inside the card margin.
    row_groups = _ribbon_row_groups(ribbons)
    fs_max, fs_min, seam, band = 10.0, 7.0, _SIG_RIB_SEAM, _SIG_RIB_BAND
    x_l0s = (46.0, 42.0)
    x_r3s = (449.0, 445.0)
    fs = fs_max
    for row, (lbricks, rbricks) in enumerate(row_groups):
        # 0.1 px of slack absorbs the rounded Act III dock so a group fitted to its budget never crosses it.
        fs = min(fs, _ribbon_font_size(
            ge, [(lbricks, rbricks)], _ID_LEFT_LIMIT - (x_l0s[row] - 8.0) - 0.1, _ID_SAFE[2] - x_r3s[row] - 0.1, fs_max, 0.0,
        ))
    fs = max(fs_min, fs)

    for row, (lbricks, rbricks) in enumerate(row_groups):
        y = 109 + 24 * row
        color_a = theme.accent_alt if row else theme.accent
        bg = "var(--sc-alt)" if row else "var(--sc-strip-bg)"
        fg = ink if row else "var(--sc-strip-fg)"

        def _add_band(bx: float, split: float) -> float:
            d = f"M{bx:.1f} {y + 17}l{band:g}-17h{band:g}l-{band:g} 17Z"
            parts.append(_IdentityPart("r", (bx, y, bx + 2.0 * band, y + 17), split, f'<path d="{d}" fill="{color_a}"/>'))
            return bx + 2.0 * band + seam

        def _add_word(bx: float, label: str, split: float) -> float:
            bw = _ink_width(ge, label, fs) + 6.5
            d = f"M{bx:.1f} {y + 17}l4-17h{bw:.1f}l-4 17Z"
            plate = f'<path d="{d}" fill="{bg}"/>'
            label_g, _ = ge.text_use_g(
                label.upper(), bx + 4.8, y + 12.1, fs, fg, glyph_defs, "bebas", .1,
                max_w=bw - 6.0, min_condense=.68,
            )
            parts.append(_IdentityPart("r", (bx, y, bx + bw + 4.0, y + 17), split, plate + label_g))
            return bx + bw + 4.0 + seam

        cur = _add_band(x_l0s[row], -8.0)
        for lb in lbricks:
            cur = _add_word(cur, lb, -8.0)
        x_r0 = cur
        split_r = round(x_r3s[row] - x_r0, 2)
        cur = _add_band(x_r0, split_r)
        for rb in rbricks:
            cur = _add_word(cur, rb, split_r)
    return parts


# Character head anchors for the 626x174 full-card stage.
# The baked `id_strips.json` carries `hold_heads` and `motion_heads`, with these card-coordinate defaults.
_ID_HOLD_FALLBACK = {"1": [425.7, 94.0], "2": [219.6, 86.4], "3": [294.7, 81.4]}
_ID_MOTION_FALLBACK = {
    "1": [[412.9, 127.1], [370.6, 120.6], [254.1, 92.3], [241.8, 79.7]],
    "2": [[196.4, 100.2], [233.4, 118.9], [266.0, 79.2], [291.4, 106.8]],
    "3": [[324.3, 99.1], [422.2, 52.9], [419.6, 90.7], [423.5, 109.2]],
}


def _id_path_heads(act: int, motion_data: dict[str, Any]) -> list[list[float]]:
    hh = motion_data.get("hold_heads") or _ID_HOLD_FALLBACK
    mh = motion_data.get("motion_heads") or _ID_MOTION_FALLBACK
    k0, k1 = ((1, 2), (2, 3), (3, 1))[act]
    start = list(hh[str(k0)])
    end = list(hh[str(k1)])
    mids = [list(p) for p in mh.get(str(act + 1), _ID_MOTION_FALLBACK[str(act + 1)])]
    return [start] + mids + [end]


def _identity_motion(
    parts: list[_IdentityPart], theme: ThemeSpec, hold_ms: float, act_ms: float, motion_data: dict[str, Any],
) -> tuple[str, str, str]:
    """Keep all bindings at EOF. First/last stops are exact 0.0 px closure; all 3 acts keep >=1.8s still windows."""
    css, boot, wordmark, ribbons = [], [], [], []
    sparks = ("M0-4 3 0 0 4-3 0Z", "M0-6 1-1 5 0 1 1 0 6-1 1-5 0-1-1Z", "M-4 2l3-4h6L2 2Z")
    colors = (theme.accent, theme.accent_alt, "#F3EEFF")
    emitters = [round(k * (len(parts) - 1) / 7) for k in range(8)]
    cycle = 3.0 * act_ms
    paths = [_id_path_heads(act, motion_data) for act in range(3)]
    tracks = _ink_motion(parts, paths, act_ms, hold_ms, header=False)
    for index, (part, frames) in enumerate(zip(parts, tracks)):
        name = f"{part.kind}{index}"
        css.append(f'@keyframes {name}{{{frames}}}')
        boot.append(f".{name}{{animation:{name} {cycle / 1000:g}s {_INK_EASE} infinite}}")
        particle = ""
        for k, parent in enumerate(emitters):
            if parent != index:
                continue
            angle = (-158 if k % 2 else -18) if part.kind == "g" else (16 if k % 2 else 165)
            particle += (
                f'<g transform="translate({part.x:.1f} {part.y:.1f}) rotate({angle})">'
                f'<path class="dust" fill="{colors[k % 3]}" d="{sparks[k % 3]}"/></g>'
            )
        ink = wordmark if part.kind == "g" else ribbons
        ink.append(f'<g class="{name}" transform-origin="{part.x:.1f} {part.y:.1f}">{part.svg}{particle}</g>')
    css.append(".mark{paint-order:stroke;stroke:var(--sc-bg);stroke-width:0;stroke-linejoin:round}"
               ".mark path,.mark polygon,defs path{vector-effect:non-scaling-stroke}"
               "@keyframes rim{0%,82%{stroke-width:0}90%,96%{stroke-width:4}100%{stroke-width:0}}"
               ".dust{stroke:none;transform:scale(0)}@keyframes dust{"
               "0%,87%{transform:translate(10px,0) rotate(0deg) scale(0)}91%{transform:translate(20px,2px) rotate(34deg) scale(.68)}"
               "97%,100%{transform:translate(32px,6px) rotate(81deg) scale(0)}}")
    seconds = act_ms / 1000
    boot.append(f".mark{{animation:rim {seconds:g}s ease-in-out infinite}}.dust{{animation:dust {seconds:g}s ease-in-out infinite}}")
    return "".join(css), "".join(boot), f'<g class="mark">{"".join(wordmark)}</g>{"".join(ribbons)}'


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
    """Build the 626x174 identity signature with roaming WebP strips and independently moving vector type."""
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

    svg_w = float(strips["svg_w"])
    svg_w_i = round(svg_w)
    glyph_defs: dict[str, str] = {}
    parts = _identity_parts(owner, cfg, theme, ge, glyph_defs, derive_ribbons(cfg, st_dict, ge))

    # The motifs stay in their own bays. Only the ink and the sparks cross the stage.
    accent, alt = theme.accent, theme.accent_alt
    star = "M0-14 3-3 14 0 3 3 0 14-3 3-14 0-3-3Z"
    motifs = (
        f'<path class="sig-bm-a" d="M190 192l46-180h12l-46 180Z" fill="{accent}"/>'
        f'<path class="sig-bm-b" d="M209 192l46-180h8l-46 180Z" fill="{alt}"/>'
        f'<g transform="translate(258 67)"><path class="sig-st-a" d="{star}" fill="{accent}"/></g>'
        f'<path d="M274 44l2 6 6 2-6 2-2 6-2-6-6-2 6-2Z" fill="{alt}"/>',
        f'<path class="sig-bm-b" d="M418 192l90-180h12l-90 180Z" fill="{alt}"/>'
        f'<g transform="translate(528 60) scale(.75)" fill="none" stroke="{alt}">'
        f'<path class="sig-st-a" d="M0-21 21 0 0 21-21 0ZM0-27v10M0 17v10M-27 0h10M17 0h10"/>'
        f'<path class="sig-ret-in" d="{star}" stroke="{accent}" stroke-width="1.5"/></g>',
        f'<path class="sig-bm-a" d="M76 192l37-180h9L85 192Z" fill="{accent}"/>'
        f'<path class="sig-bm-b" d="M463 192l39-180h8l-39 180Z" fill="{alt}"/>'
        f'<g transform="translate(526 61) scale(.77)"><path class="sig-st-a" d="{star}" fill="{accent}"/></g>',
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
        static_ink = "".join(
            f'<g class="{p.kind}{i}" transform="translate({p.docks[act_idx - 1]:g})">{p.svg}</g>'
            for i, p in enumerate(parts)
        )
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
    .sig-bm-a,.sig-bm-b{{opacity:.24}}
    svg{{background-image:url("data:image/webp;base64,{sh_b64}"),var(--bg-st);background-repeat:no-repeat;background-size:{sz_h_1row},100% 100%;background-position:{xp_h_st} 0%,0% 0%}}
  </style>
  <defs>
    <clipPath id="sigCardClip"><rect x="18" y="36" width="538" height="132" rx="3"/></clipPath>
    {glyph_defs_joined}
  </defs>
  <g clip-path="url(#sigCardClip)">{motifs[act_idx - 1]}{static_ink}</g>
</svg>
"""
        ET.fromstring(static_svg)
        return static_svg

    # Each 3 s act has two idle cycles, then four changes of pose along a continuous 400 ms pan.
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
            p_cr = "0 0"
        else:
            y_px = cr_row * (th_cr + crys_pad) - cr_dy_px * crys_ret
            p_cr = f"{xp_cr} {_fmt_pct((y_px / float(sh_cr - th_cr)) * 100.0, 3)}"
        hx_cur = hold_row_x0s.get(h_row, hold_x0_default)
        cx_cur = cel_row_x0s.get(c_row, cel_x0_default)
        p_h = f"{x_pct(hx_cur, hold_w)} {y_pct(h_row, th_h, hold_pad, sh_h)}" if h_row else "0 0"
        p_c = f"{x_pct(cx_cur, cel_w)} {y_pct(c_row, th_c, pad_c, sh_c)}" if c_row else "0 0"
        p_st = f"0 {y_pct(st_row, th_st, 4, sh_st)}"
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

    motion_data = {
        "hold_heads": strips.get("hold_heads") or _ID_HOLD_FALLBACK,
        "motion_heads": strips.get("motion_heads") or _ID_MOTION_FALLBACK,
    }
    motion_css, motion_boot, moving_ink = _identity_motion(parts, theme, hold_ms, act_ms, motion_data)
    # Rows change in steps, while the head travels at display rate. The hold layer
    # changes berth only while its blank row is visible, and vice versa for the cels.
    pan_css = pan_boot = ""
    if "cel_pivot" in strips:
        pan_stops = []
        for i in range(4):
            k = i % 3 + 1
            hold_x = x_pct(hold_row_x0s[hold_rows[f"p{k}"]], hold_w)
            cel_x = x_pct(motion_data["hold_heads"][str(k)][0] - strips["cel_pivot"], cel_w)
            decl = f"background-position-x:{xp_cr},{hold_x},{cel_x},0"
            pan_stops.append((i * act_ms, decl))
            if i < 3:
                pan_stops.append((i * act_ms + hold_ms, decl))
        pan_css = f"@keyframes sigPan{{{_motion_frames(pan_stops, cycle_ms)}}}"
        pan_boot = f",sigPan {cycle_ms}ms {_TRAVEL_EASE} infinite"
    esc_star_fg = (
        f'<g class="sig-esc-star"><path d="{star}" fill="{theme.stage_light}"/>'
        f'<path d="{star}" fill="{theme.accent}" transform="scale(.65)"/></g>'
    )
    act_dur = round(act_ms)
    star_esc_kf = (
        "0%,26.8%{transform:translateX(332px);translate:0 96px;rotate:0deg;scale:0}"
        "28%{scale:1}30.5%{translate:0 90px}31.5%{transform:translateX(147px)}"
        "32.5%{translate:0 23px;scale:.88}"
        "33.3%,100%{transform:translateX(262px);translate:0 44px;rotate:360deg;scale:0}"
    )

    id_top_css = (
        f"{theme_bg_css}\n"
        f'svg{{background-image:url("data:image/webp;base64,{strips["crys_b64"]}"),url("data:image/webp;base64,{strips["holds_b64"]}"),url("data:image/webp;base64,{strips["cels_b64"]}"),var(--bg-st);background-repeat:no-repeat;background-size:{sz_cr},{sz_h},{sz_c},{sz_st};background-position:{pos_tuple(0, hold_rows.get("p1", 1), 0, 0)}}}\n'
        f'@keyframes sig_bg{{{"".join(kf_stops)}}}\n'
        f"{motion_css}{pan_css}"
        f"@keyframes sigStarEsc{{{star_esc_kf}}}\n"
        "@keyframes sigVis1{0%{visibility:visible}28%{visibility:hidden}100%{visibility:visible}}"
        "@keyframes sigVis2{33.33%{visibility:visible}61%{visibility:hidden}}"
        "@keyframes sigVis3{66.67%{visibility:visible}93%{visibility:hidden}}"
        "@keyframes sigShA{38%{translate:7px -23px;opacity:.34}74%{translate:-3px 11px;opacity:.17}}\n"
        "@keyframes sigShB{34%{translate:-5px 18px;opacity:.17}70%{translate:6px -21px;opacity:.34}}\n"
        "@keyframes sigRotA{0%{transform:rotate(0deg) scale(1)}34%{transform:rotate(52deg) scale(1.18)}52%{transform:rotate(44deg) scale(.93)}86%{transform:rotate(94deg) scale(1.06)}100%{transform:rotate(90deg) scale(1)}}\n"
        "@keyframes sigRetIn{0%{transform:rotate(-45deg) scale(.84)}28%{transform:rotate(6deg) scale(1.12)}44%{transform:rotate(0deg) scale(1)}76%{transform:rotate(0deg) scale(1.04)}100%{transform:rotate(45deg) scale(.84)}}\n"
        ".sig-bm-a,.sig-bm-b{opacity:.24}"
        ".sig-lbg2,.sig-lbg3{visibility:hidden}"
        ".sig-esc-star{scale:0}"
    )

    id_boot_css = (
        f"svg{{animation:sig_bg {cycle_ms}ms step-end infinite{pan_boot}}}"
        f"{motion_boot}"
        f".sig-esc-star{{animation:sigStarEsc {cycle_ms}ms ease-in-out infinite}}"
        f".sig-lbg1{{animation:sigVis1 {cycle_ms}ms step-end infinite}}"
        f".sig-lbg2{{animation:sigVis2 {cycle_ms}ms step-end infinite}}"
        f".sig-lbg3{{animation:sigVis3 {cycle_ms}ms step-end infinite}}"
        f".sig-bm-a{{animation:sigShA {act_dur}ms ease-in-out infinite}}"
        f".sig-bm-b{{animation:sigShB {act_dur}ms ease-in-out infinite}}"
        f".sig-st-a{{animation:sigRotA {act_dur}ms ease-in-out infinite}}"
        f".sig-ret-in{{animation:sigRetIn {act_dur}ms ease-in-out infinite}}"
        "@media (prefers-reduced-motion:reduce){svg,*{animation:none!important}}"
    )
    bays = "".join(f'<g class="sig-lbg{i}">{motif}</g>' for i, motif in enumerate(motifs, 1))

    # Zero <image>, <title>, or <desc> tags: 100% pure Discourse UploadCreator::ALLOWED_SVG_ELEMENTS!
    id_svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w_i} 174" width="{svg_w_i}" height="174" role="img" aria-label="{safe_owner} // GitHub Identity Signature">'
        f"<style>{id_top_css}</style>"
        f'<defs><clipPath id="sigCardClip"><rect x="18" y="36" width="538" height="132" rx="3"/></clipPath>'
        f'{glyph_defs_joined}</defs><g clip-path="url(#sigCardClip)">{bays}</g>'
        f'{moving_ink}{esc_star_fg}<style>{id_boot_css}</style></svg>\n'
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
                "--mute-audio",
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
        help="Optional <=200KB pure-<path> 626x174 2.5D evergreen identity signature output path (.svg, .png, or .webp; repeatable)",
    )
    ap.add_argument(
        "--identity-signature-dark-output",
        type=Path,
        action="append",
        default=None,
        help="Optional always-dark <=200KB pure-<path> 626x174 2.5D evergreen identity signature output path (.svg, .png, or .webp; repeatable)",
    )
    ap.add_argument(
        "--signature-theme",
        choices=("auto", "light", "dark"),
        default="auto",
        help="Color theme for --signature-output / --identity-signature-output: 'auto' (prefers-color-scheme), 'light', or 'dark'",
    )
    ap.add_argument("--signature-pose", type=int, choices=(1, 2, 3), default=None, help="Optional pose override (1..3) for signature")
    ap.add_argument(
        "--quality",
        type=int,
        default=None,
        help="Embedded character raster quality tier 20..100 (default: profile.toml quality or 50; 100 = raw 2K)",
    )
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
    if args.quality is not None:
        cfg = dataclasses.replace(cfg, quality=validate_quality(args.quality))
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
