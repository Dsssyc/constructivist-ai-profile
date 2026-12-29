#!/usr/bin/env python3
"""Generate compressed Lorem-Ipsum README showcase SVGs for Constructivist AI Profile.

Produces two deterministic, zero-personal-data showcase deliverables per character variant
inside `examples/`:
  - `examples/<variant_id>_profile.svg`: 1040x430 3-plate cyclic banner with all holds,
    micro-idles, and transition cels preserved, downsampled to GitHub README column density
    (Tier A, ~1.8-1.9 MiB vs ~8.9 MiB raw production 2K).
  - `examples/<variant_id>_signature_lite.svg`: 626x174 (<=200 KB) pure-CSS/vector roaming
    forum identity signature with per-glyph squeeze-repulsion & spark particles.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import render_profile as rp  # noqa: E402

LOREM_OWNER = "lorem-ipsum"
LOREM_SYNC_DATE = dt.date(2026, 1, 1)
LOREM_RIBBONS: tuple[str, str] = (
    "LOREM IPSUM DOLOR  //  SIT AMET",
    "CONSECTETUR ELIT  //  EIUSMOD TEMPOR",
)
HOLD_SVG_SCALE = 0.44


def lorem_ipsum_config(character: str = "01_gemini") -> rp.ProfileConfig:
    return rp.ProfileConfig(
        wordmark_svg_content=None,
        ribbons=LOREM_RIBBONS,
        character=character,
        roster=(character,),
        orgs=(),
    )


def lorem_ipsum_stats(owner: str = LOREM_OWNER) -> dict[str, Any]:
    """Build deterministic 100% synthetic Lorem-Ipsum telemetry across all 3 plates."""
    start_sunday = dt.date(2025, 1, 5)
    weeks: list[dict[str, Any]] = []
    ordered_counts: list[int] = []

    for w_idx in range(53):
        days: list[dict[str, Any]] = []
        for d_idx in range(7):
            day_idx = w_idx * 7 + d_idx
            cur_date = start_sunday + dt.timedelta(days=day_idx)
            if cur_date > LOREM_SYNC_DATE:
                continue
            wave = (
                0.52 * math.sin(w_idx * 0.27 + 0.4)
                + 0.34 * math.cos(w_idx * 0.61 - d_idx * 0.45)
                + 0.28 * math.sin(day_idx * 0.93)
            )
            weekend_damp = 0.72 if d_idx in (0, 6) else 1.0
            sprint_boost = 1.45 if (14 <= w_idx <= 21 or 36 <= w_idx <= 47) else 1.0
            score = (wave + 0.58) * weekend_damp * sprint_boost
            if score < 0.34 or ((w_idx * 13 + d_idx * 7) % 11 == 0 and w_idx < 50):
                cnt = 0
                lvl = "NONE"
            elif score < 0.68:
                cnt = 2 + ((day_idx * 3) % 3)
                lvl = "FIRST_QUARTILE"
            elif score < 1.02:
                cnt = 6 + ((day_idx * 5) % 5)
                lvl = "SECOND_QUARTILE"
            elif score < 1.36:
                cnt = 13 + ((day_idx * 7) % 7)
                lvl = "THIRD_QUARTILE"
            else:
                cnt = 22 + ((day_idx * 11) % 15)
                lvl = "FOURTH_QUARTILE"
            ordered_counts.append(cnt)
            days.append(
                {
                    "date": cur_date.isoformat(),
                    "contributionCount": cnt,
                    "contributionLevel": lvl,
                }
            )
        if days:
            weeks.append({"contributionDays": days})

    streak = 0
    for c in reversed(ordered_counts):
        if c > 0:
            streak += 1
        else:
            break

    return {
        "source": "lorem-ipsum",
        "owner": owner,
        "bio": "Lorem ipsum dolor sit amet // Consectetur adipiscing elit",
        "followers": 512,
        "own_repos": 24,
        "stars": 2450,
        "total_forks": 286,
        "created_year": "2020",
        "year_contributions": sum(ordered_counts),
        "current_streak": streak,
        "max_day": max(ordered_counts, default=0),
        "topics": ["LOREM", "IPSUM", "DOLOR", "AMET"],
        "languages": [
            ["Lorem", 420000],
            ["Ipsum", 280000],
            ["Dolor", 160000],
            ["Amet", 92000],
            ["Elit", 48000],
        ],
        "weeks": weeks,
        "top_repos": [
            {
                "name": "lorem-ipsum-core",
                "stars": 1280,
                "forks": 142,
                "pushed_at": "2026-01-01",
                "language": "Lorem",
                "description": "Lorem ipsum dolor sit amet, consectetur adipiscing elit.",
                "topics": ["LOREM", "IPSUM"],
            },
            {
                "name": "dolor-sit-amet",
                "stars": 640,
                "forks": 78,
                "pushed_at": "2025-12-18",
                "language": "Ipsum",
                "description": "Sed do eiusmod tempor incididunt ut labore et dolore magna.",
                "topics": ["DOLOR", "AMET"],
            },
            {
                "name": "consectetur-adipiscing",
                "stars": 310,
                "forks": 34,
                "pushed_at": "2025-11-24",
                "language": "Dolor",
                "description": "Ut enim ad minim veniam, quis nostrud exercitation ullamco.",
                "topics": ["CONSECTETUR", "ELIT"],
            },
            {
                "name": "eiusmod-tempor",
                "stars": 145,
                "forks": 19,
                "pushed_at": "2025-10-09",
                "language": "Amet",
                "description": "Duis aute irure dolor in reprehenderit in voluptate velit.",
                "topics": ["EIUSMOD", "TEMPOR"],
            },
        ],
    }


def _encode_resized_webp(
    src_webp: Path,
    dst_webp: Path,
    target_w: int,
    target_h: int,
    q: int,
    alpha_q: int,
    scratch_png: Path,
) -> None:
    from PIL import Image

    dst_webp.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src_webp) as im:
        rgba = im.convert("RGBA")
        resized = rgba.resize((max(1, target_w), max(1, target_h)), Image.Resampling.LANCZOS)
        resized.save(scratch_png, format="PNG", compress_level=1)
    subprocess.run(
        [
            "cwebp",
            "-quiet",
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
            "6",
            str(scratch_png),
            "-o",
            str(dst_webp),
        ],
        check=True,
    )


def _stage_tier_a_char_pack(
    src_cdir: Path,
    dst_cdir: Path,
    hold_density: float,
    hold_q: int,
    hold_alpha_q: int,
    cel_density: float,
    cel_q: int,
    cel_alpha_q: int,
) -> None:
    """Create a density-matched Tier-A character pack in `dst_cdir` without altering `src_cdir`."""
    if shutil.which("cwebp") is None:
        raise RuntimeError("`cwebp` CLI is required on PATH to encode Tier-A showcase WebP rasters.")

    scratch_png = dst_cdir / "_tmp.png"
    dst_cdir.mkdir(parents=True, exist_ok=True)

    # Preserve exact 3:2 aspect ratio on 1536x1024 master holds (`width="1536" height="1024"` scaled by 0.44)
    k_hold = max(1, round((1536.0 * HOLD_SVG_SCALE * hold_density) / 3.0))
    hold_w, hold_h = 3 * k_hold, 2 * k_hold
    for p_hold in sorted((src_cdir / "holds").glob("*.webp")):
        _encode_resized_webp(
            p_hold,
            dst_cdir / "holds" / p_hold.name,
            hold_w,
            hold_h,
            hold_q,
            hold_alpha_q,
            scratch_png,
        )

    # Match micro-idle pixel density 1:1 with holds so hold <-> micro-idle swaps never shift sharpness
    src_idles_meta = src_cdir / "idles/meta.json"
    if src_idles_meta.is_file():
        (dst_cdir / "idles").mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_idles_meta, dst_cdir / "idles/meta.json")
        imeta = json.loads(src_idles_meta.read_text(encoding="utf-8"))
        for ik, box in (imeta.get("boxes") or {}).items():
            p_idle = src_cdir / "idles" / f"{ik}.webp"
            if not p_idle.is_file():
                continue
            tw = max(1, round(float(box[2]) * hold_density))
            th = max(1, round(float(box[3]) * hold_density))
            _encode_resized_webp(
                p_idle,
                dst_cdir / "idles" / p_idle.name,
                tw,
                th,
                hold_q,
                hold_alpha_q,
                scratch_png,
            )

    # Downsample fast 67ms motion transition cels uniformly by `cel_density`
    src_cels_meta = src_cdir / "cels/meta.json"
    (dst_cdir / "cels").mkdir(parents=True, exist_ok=True)
    cmeta: dict[str, list[int]] = {}
    if src_cels_meta.is_file():
        shutil.copy2(src_cels_meta, dst_cdir / "cels/meta.json")
        cmeta = json.loads(src_cels_meta.read_text(encoding="utf-8"))
    for p_cel in sorted((src_cdir / "cels").glob("v*.webp")):
        vk = p_cel.stem
        if vk in cmeta:
            tw = max(1, round(float(cmeta[vk][2]) * cel_density))
            th = max(1, round(float(cmeta[vk][3]) * cel_density))
        else:
            tw = max(1, round(1040.0 * cel_density))
            th = max(1, round(430.0 * cel_density))
        _encode_resized_webp(
            p_cel,
            dst_cdir / "cels" / p_cel.name,
            tw,
            th,
            cel_q,
            cel_alpha_q,
            scratch_png,
        )

    scratch_png.unlink(missing_ok=True)


def build_variant_examples(
    variant_id: str,
    out_dir: Path,
    hold_density: float = 1.00,
    hold_q: int = 66,
    hold_alpha_q: int = 78,
    cel_density: float = 0.66,
    cel_q: int = 50,
    cel_alpha_q: int = 65,
) -> tuple[Path, Path]:
    src_cdir = rp.CHARS_DIR / variant_id
    cfg = lorem_ipsum_config(variant_id)
    stats = lorem_ipsum_stats(LOREM_OWNER)
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as td:
        td_cdir = Path(td) / variant_id
        _stage_tier_a_char_pack(
            src_cdir=src_cdir,
            dst_cdir=td_cdir,
            hold_density=hold_density,
            hold_q=hold_q,
            hold_alpha_q=hold_alpha_q,
            cel_density=cel_density,
            cel_q=cel_q,
            cel_alpha_q=cel_alpha_q,
        )
        profile_svg = rp.build_svg(
            owner=LOREM_OWNER,
            variant_id=variant_id,
            stats=stats,
            sync_date=LOREM_SYNC_DATE,
            cfg=cfg,
            char_dir_override=td_cdir,
        )

    sig_lite_svg = rp.build_identity_signature_svg(
        owner=LOREM_OWNER,
        variant_id=variant_id,
        cfg=cfg,
        stats=stats,
        sync_date=LOREM_SYNC_DATE,
        signature_theme="auto",
    )

    profile_out = out_dir / f"{variant_id}_profile.svg"
    sig_out = out_dir / f"{variant_id}_signature_lite.svg"
    profile_out.write_text(profile_svg, encoding="utf-8")
    sig_out.write_text(sig_lite_svg, encoding="utf-8")
    return profile_out, sig_out


def main() -> None:
    ap = argparse.ArgumentParser(description="Build compressed Lorem-Ipsum README showcase SVGs.")
    ap.add_argument(
        "--character",
        default="all",
        help="Variant id (e.g. '01_gemini') or 'all' for every ready built-in character",
    )
    ap.add_argument("--out-dir", type=Path, default=REPO_ROOT / "examples", help="Output directory (default: examples/)")
    ap.add_argument("--hold-density", type=float, default=1.00, help="Hold & micro-idle px per SVG unit (default: 1.00)")
    ap.add_argument("--hold-q", type=int, default=66, help="WebP RGB quality for holds & idles (default: 66)")
    ap.add_argument("--hold-alpha-q", type=int, default=78, help="WebP alpha quality for holds & idles (default: 78)")
    ap.add_argument("--cel-density", type=float, default=0.66, help="Transition cel px per SVG unit (default: 0.66)")
    ap.add_argument("--cel-q", type=int, default=50, help="WebP RGB quality for transition cels (default: 50)")
    ap.add_argument("--cel-alpha-q", type=int, default=65, help="WebP alpha quality for transition cels (default: 65)")
    args = ap.parse_args()

    variants = list(rp.ALL_VARIANTS) if args.character == "all" else [args.character.strip()]
    for vid in variants:
        if vid not in rp.ALL_VARIANTS:
            raise SystemExit(f"Unknown character variant: {vid!r}; expected one of {rp.ALL_VARIANTS}")
        p_out, s_out = build_variant_examples(
            variant_id=vid,
            out_dir=args.out_dir,
            hold_density=args.hold_density,
            hold_q=args.hold_q,
            hold_alpha_q=args.hold_alpha_q,
            cel_density=args.cel_density,
            cel_q=args.cel_q,
            cel_alpha_q=args.cel_alpha_q,
        )
        p_sz = p_out.stat().st_size
        s_sz = s_out.stat().st_size
        print(f"[{vid}] profile showcase : {p_out} ({p_sz:,} B / {p_sz / (1024 * 1024):.2f} MiB)")
        print(f"[{vid}] signature-lite   : {s_out} ({s_sz:,} B / {s_sz / 1024:.1f} KiB)")


if __name__ == "__main__":
    main()
