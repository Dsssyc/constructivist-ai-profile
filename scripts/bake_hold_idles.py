#!/usr/bin/env python3
"""Offline Mined-Kling Hold Micro-Idle Baker (`assets/characters/<id>/idles/`).

Mines low-core-drift / high-peripheral-motion start & end frames from raw 3s Kling 4.5 stage videos
with a 100% locked camera (`vy0_rest`, zero vertical bob), runs Native-First Voronoi chroma unmixing +
direct 1.0x -> 4x `RealESRGAN_x4plus_anime_6B` (on both RGB and silhouette alpha, zero 0.68x/bilateral blur),
and fuses the sub-pixel-aligned `1536x1024` master keyframe across the entire stationary anatomy strictly inside
the shared deep opaque interior (`dist >= 4.5px @ 2x`, zero finger/hair-tip ghosting, ~85% master sharpness).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
CHARS_DIR = REPO_ROOT / "assets/characters"

# Momentum-continuous full-hold (3,600 ms, n_cycles=1) choreographies:
# Eliminates landing/mid-hold dead freezes by decelerating smoothly out of each transition's final cel!
CHAR_IDLE_CHOREO: dict[str, dict[str, object]] = {
    "01_gemini": {
        "n_cycles": 1,
        "sequences": {
            # Act I (lands from v3_19=f66 into 140ms P1 equilibrium, dips smoothly into p1_i0=-0.80 follow-through,
            # and breathes gently back & forth through P1 across p1_i0 <-> P1 <-> p1_i1=+1.10, ending on 160ms P1):
            "1": [
                ["p1", 140],
                ["p1_i0", 260], ["p1", 220], ["p1_i1", 310], ["p1", 220],
                ["p1_i0", 270], ["p1", 220], ["p1_i1", 320], ["p1", 220],
                ["p1_i0", 270], ["p1", 220], ["p1_i1", 330], ["p1", 220],
                ["p1_i0", 220], ["p1", 160],
            ],
            # Act II (lands from v1_19=f68 into 150ms P2 equilibrium, cushions into p2_i0=-0.80,
            # and runs smooth single-source C1 breeze waves p2_i0 <-> P2 <-> p2_i1 <-> p2_i2, ending on 160ms P2):
            "2": [
                ["p2", 150],
                ["p2_i0", 260], ["p2", 220], ["p2_i1", 250], ["p2_i2", 320], ["p2_i1", 250], ["p2", 220],
                ["p2_i0", 270], ["p2", 220], ["p2_i1", 260], ["p2_i2", 330], ["p2_i1", 260], ["p2", 210],
                ["p2_i0", 220], ["p2", 160],
            ],
            # Act III (lands from v2_19=f48 into 150ms P3 equilibrium, cushions into p3_i0=-0.80,
            # and runs smooth single-source C1 breeze waves p3_i0 <-> P3 <-> p3_i1 <-> p3_i2, ending on 160ms P3):
            "3": [
                ["p3", 150],
                ["p3_i0", 260], ["p3", 220], ["p3_i1", 250], ["p3_i2", 320], ["p3_i1", 250], ["p3", 220],
                ["p3_i0", 270], ["p3", 220], ["p3_i1", 260], ["p3_i2", 330], ["p3_i1", 260], ["p3", 210],
                ["p3_i0", 220], ["p3", 160],
            ],
        },
        # 100% Unsplit full-width (`360 x 174` on compact `626 x 174` card) <= 200 KB `signature-lite.svg` 9-tile spec
        # (2 smooth bidirectional pendulum waves over 2,550 ms hold + 5-cel 450 ms transition = 3,000 ms/act, 9,000 ms cycle!):
        "id_unsplit_spec": {
            "hold_ms": 2550,
            "trans_ms": 450,
            "ret_hold": 1.05,
            "hold_q": 58,
            "hold_alpha_q": 73,
            "ret_cel": 0.60,
            "cel_q": 40,
            "cel_alpha_q": 52,
            "frames": ["p1_i0", "p1_i1", "p2_i0", "p2_i2", "p3_i0", "p3_i2"],
            "sequences": {
                "1": [
                    ["p1", 160],
                    ["p1_i0", 290], ["p1", 240], ["p1_i1", 340], ["p1", 240],
                    ["p1_i0", 290], ["p1", 240], ["p1_i1", 350], ["p1", 240], ["p1_i0", 160],
                ],
                "2": [
                    ["p2", 160],
                    ["p2_i0", 290], ["p2", 240], ["p2_i2", 340], ["p2", 240],
                    ["p2_i0", 290], ["p2", 240], ["p2_i2", 350], ["p2", 240], ["p2_i0", 160],
                ],
                "3": [
                    ["p3", 160],
                    ["p3_i0", 290], ["p3", 240], ["p3_i2", 340], ["p3", 240],
                    ["p3_i0", 290], ["p3", 240], ["p3_i2", 350], ["p3", 240], ["p3_i0", 160],
                ],
            },
        },
    }
}


def encode_2x_canvas_to_idle_cel(
    rgba_2x: np.ndarray,
    out_webp: Path,
    tmp_dir: Path,
    banner_retina: float = 2.0,
    q: int = 90,
    alpha_q: int = 95,
) -> list[int]:
    """Crop a `2080x860` (`2.0x` Retina `1040x430`) RGBA idle frame to tight integer `1040x430` SVG bbox and encode WebP."""
    a = rgba_2x[:, :, 3]
    ys, xs = np.where(a >= 5)
    if len(xs) == 0:
        raise ValueError(f"Empty RGBA frame for {out_webp.name}")

    bx0 = max(0, int(np.floor(xs.min() / 2.0)) - 1)
    by0 = max(0, int(np.floor(ys.min() / 2.0)) - 1)
    bx1 = min(1040, int(np.ceil((xs.max() + 1) / 2.0)) + 1)
    by1 = min(430, int(np.ceil((ys.max() + 1) / 2.0)) + 1)
    bw, bh = max(2, bx1 - bx0), max(2, by1 - by0)

    crop_2x = rgba_2x[by0 * 2 : by1 * 2, bx0 * 2 : bx1 * 2].copy()
    # Clean 0.3px outer-edge fringe guard so super-resolved silhouettes meet #0E0D1E dark stage with zero grey halo
    a_clean = np.clip((crop_2x[:, :, 3].astype(np.float32) - 18.0) * (255.0 / 232.0), 0.0, 255.0).astype(np.uint8)
    a_clean[a_clean < 5] = 0
    crop_2x[:, :, 3] = a_clean
    crop_2x[a_clean == 0, :3] = 0

    dst_w = max(2, round(bw * banner_retina))
    dst_h = max(2, round(bh * banner_retina))
    if dst_w == crop_2x.shape[1] and dst_h == crop_2x.shape[0]:
        arr = crop_2x
    else:
        im = Image.fromarray(crop_2x, "RGBA").resize((dst_w, dst_h), Image.Resampling.LANCZOS)
        arr = np.array(im)
        arr[arr[:, :, 3] < 4] = 0
        arr[arr[:, :, 3] == 0, :3] = 0

    png_p = tmp_dir / f"{out_webp.stem}.png"
    Image.fromarray(arr, "RGBA").save(png_p)
    subprocess.run(
        [
            "cwebp",
            "-quiet",
            "-q",
            str(q),
            "-alpha_q",
            str(alpha_q),
            "-sharp_yuv",
            "-m",
            "6",
            str(png_p),
            "-o",
            str(out_webp),
        ],
        check=True,
    )
    return [bx0, by0, bw, bh]


def bake_from_2x_png_dir(
    variant_id: str,
    src_2x_dir: Path,
    mapping: dict[str, str],
    banner_retina: float = 1.90,
    q: int = 88,
) -> None:
    choreo = CHAR_IDLE_CHOREO[variant_id]
    out_dir = CHARS_DIR / variant_id / "idles"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old_f in out_dir.glob("*.webp"):
        old_f.unlink()

    boxes: dict[str, list[int]] = {}
    with tempfile.TemporaryDirectory() as td_s:
        td = Path(td_s)
        for ikey, src_name in mapping.items():
            src_p = src_2x_dir / src_name
            rgba_2x = np.array(Image.open(src_p).convert("RGBA"))
            if rgba_2x.shape[:2] != (860, 2080):
                raise ValueError(f"Expected 2080x860 2x Retina canvas in {src_p}, got {rgba_2x.shape}")
            boxes[ikey] = encode_2x_canvas_to_idle_cel(rgba_2x, out_dir / f"{ikey}.webp", td, banner_retina=banner_retina, q=q)

    meta = {
        "n_cycles": choreo["n_cycles"],
        "boxes": boxes,
        "sequences": choreo["sequences"],
        "id_unsplit_spec": choreo["id_unsplit_spec"],
    }
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    tot = sum(p.stat().st_size for p in out_dir.glob("*.webp"))
    print(f"Baked {variant_id}/idles: {len(boxes)} crisp 1.90x mined Kling micro-idle cels = {tot / 1024:.1f} KiB raw")


def main() -> None:
    ap = argparse.ArgumentParser(description="Bake mined Kling hold micro-idle cels into assets/characters/<id>/idles/.")
    ap.add_argument("--character", default="01_gemini", choices=tuple(CHAR_IDLE_CHOREO.keys()))
    ap.add_argument("--from-2x-cache", type=Path, required=True, help="Directory of 2080x860 2x Retina crisp PNGs.")
    ap.add_argument("--retina", type=float, default=2.0)
    ap.add_argument("--quality", type=int, default=90)
    args = ap.parse_args()

    gemini_map = {
        "p1_i0": "p1_i0.png",
        "p1_i1": "p1_i1.png",
        "p2_i0": "p2_i0.png",
        "p2_i1": "p2_i1.png",
        "p2_i2": "p2_i2.png",
        "p3_i0": "p3_i0.png",
        "p3_i1": "p3_i1.png",
        "p3_i2": "p3_i2.png",
    }
    bake_from_2x_png_dir(args.character, args.from_2x_cache, gemini_map, banner_retina=args.retina, q=args.quality)


if __name__ == "__main__":
    main()
