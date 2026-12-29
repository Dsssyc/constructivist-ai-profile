#!/usr/bin/env python3
"""Generate compressed Lorem-Ipsum README showcase SVGs for Constructivist AI Profile.

Produces three deterministic, zero-personal-data showcase deliverables per character variant
inside `examples/` using `quality=25`:
  - `examples/<variant_id>_profile.svg`: 1040x430 3-plate cyclic banner (~1.9 MiB vs ~8.9 MiB at quality=100).
  - `examples/<variant_id>_signature.svg`: 680x180 3-act roaming telemetry forum signature (~350 KiB).
  - `examples/<variant_id>_signature_lite.svg`: 626x174 (<=200 KB) pure-CSS/vector roaming identity signature.
"""
from __future__ import annotations

import argparse
import datetime as dt
import math
import sys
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
SHOWCASE_QUALITY = 25


def lorem_ipsum_config(character: str = "01_gemini", quality: int = SHOWCASE_QUALITY) -> rp.ProfileConfig:
    return rp.ProfileConfig(
        wordmark_svg_content=None,
        ribbons=LOREM_RIBBONS,
        character=character,
        roster=(character,),
        orgs=(),
        quality=quality,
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


def build_variant_examples(
    variant_id: str,
    out_dir: Path,
    quality: int = SHOWCASE_QUALITY,
) -> tuple[Path, Path, Path]:
    cfg = lorem_ipsum_config(variant_id, quality=quality)
    stats = lorem_ipsum_stats(LOREM_OWNER)
    out_dir.mkdir(parents=True, exist_ok=True)

    profile_svg = rp.build_svg(
        owner=LOREM_OWNER,
        variant_id=variant_id,
        stats=stats,
        sync_date=LOREM_SYNC_DATE,
        cfg=cfg,
    )
    sig_svg = rp.build_signature_svg(
        owner=LOREM_OWNER,
        variant_id=variant_id,
        stats=stats,
        sync_date=LOREM_SYNC_DATE,
        cfg=cfg,
        signature_theme="auto",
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
    sig_out = out_dir / f"{variant_id}_signature.svg"
    sig_lite_out = out_dir / f"{variant_id}_signature_lite.svg"
    profile_out.write_text(profile_svg, encoding="utf-8")
    sig_out.write_text(sig_svg, encoding="utf-8")
    sig_lite_out.write_text(sig_lite_svg, encoding="utf-8")
    return profile_out, sig_out, sig_lite_out


def main() -> None:
    ap = argparse.ArgumentParser(description="Build compressed Lorem-Ipsum README showcase SVGs.")
    ap.add_argument(
        "--character",
        default="all",
        help="Variant id (e.g. '01_gemini') or 'all' for every ready built-in character",
    )
    ap.add_argument("--out-dir", type=Path, default=REPO_ROOT / "examples", help="Output directory (default: examples/)")
    ap.add_argument("--quality", type=int, default=SHOWCASE_QUALITY, help="Showcase quality tier 20..100 (default: 25)")
    args = ap.parse_args()

    q = rp.validate_quality(args.quality)
    variants = list(rp.ALL_VARIANTS) if args.character == "all" else [args.character.strip()]
    for vid in variants:
        if vid not in rp.ALL_VARIANTS:
            raise SystemExit(f"Unknown character variant: {vid!r}; expected one of {rp.ALL_VARIANTS}")
        p_out, s_out, sl_out = build_variant_examples(variant_id=vid, out_dir=args.out_dir, quality=q)
        p_sz = p_out.stat().st_size
        s_sz = s_out.stat().st_size
        sl_sz = sl_out.stat().st_size
        print(f"[{vid}] profile showcase : {p_out} ({p_sz:,} B / {p_sz / (1024 * 1024):.2f} MiB)")
        print(f"[{vid}] signature        : {s_out} ({s_sz:,} B / {s_sz / 1024:.1f} KiB)")
        print(f"[{vid}] signature-lite   : {sl_out} ({sl_sz:,} B / {sl_sz / 1024:.1f} KiB)")


if __name__ == "__main__":
    main()
