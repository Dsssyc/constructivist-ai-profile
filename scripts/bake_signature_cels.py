#!/usr/bin/env python3
"""Pre-bake 680x180 full-card 3-station 2.5D pop-out signature cels (`sig_cels/`).

Maps a character's banner holds (`holds/`) and 2-koma transition cels (`cels/`) through a smooth
2D trajectory across the full `680 x 178.5` card stage (`inner card x=24..610, y=20..178.5`), letting
the silhouette break freely across the left, top, and right card edges: right station (Act I),
left station (Act II), and dead-center spotlight station (Act III).
"""
from __future__ import annotations

import argparse
import base64
import json
import math
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

import cv2  # type: ignore
import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
CHARS_DIR = REPO_ROOT / "assets/characters"

# Full-card 2.5D pop-out stage for 680x180 daily WebP-cel signature (`sig_cels/*.webp`):
# Inner card frame is x=24..610, y=20..178.5 (left/top/right 2.5D skyline margins).
STAGE_W = 680.0
STAGE_H = 178.5

# The 548x142 identity card spans x=18..478, y=42..136. Each hold row has its own
# horizontal berth. The transition strip shares one face pivot for the continuous CSS pan.
ID_SVG_W = 548.0
ID_SVG_H = 142.0
ID_FLOOR_Y = 136.0
ID_HOLD_W = 320.0
ID_CEL_PIVOT = 200.0
ID_CEL_W = 400.0
ID_CRYS_X0 = 232.0
ID_CRYS_W = 68.0

# Mini-cel counts (SIG_CEL_COUNT spans full transition; ID_CEL_COUNT samples pure interior mid-action poses)
SIG_CEL_COUNT = 12
# Keep the master above the highest resized tier. At quality 100 the renderer
# embeds these WebPs directly instead of resampling or recompressing them.
SIG_HOLD_RETINA = 1.95
SIG_CEL_RETINA = 1.50
ID_CEL_COUNT = 4
ID_RET_STATIC = 1.46


def _sample_interior_cel_indices(n_total: int, n_pick: int) -> list[int]:
    """Sample interior mid-action transition poses, excluding near-stationary endpoint duplicates (0 and N-1)."""
    if n_total <= 0:
        raise ValueError("Cannot sample transition cels from an empty act")
    if n_total <= n_pick:
        return list(range(n_total))
    return [round((j + 1) * (n_total - 1) / float(n_pick + 1)) for j in range(n_pick)]

# Per-character signature hold placements:
# - `sig_holds`: 680x180 daily telemetry signature (card x=24..610, y=20..178.5)
# - `id_holds`:  548x142 evergreen identity signature (card x=18..478, y=42..136)
CHAR_SIG_SPECS: dict[str, dict[str, object]] = {
    "01_gemini": {
        "banner_hold_tx": {1: 368.0, 2: 24.0, 3: 182.3},
        "banner_hold_ty": -20.56,
        "banner_hold_sc": 0.44,
        # Full-card three-station 2.5D pop-out holds (`source_px * scale + (tx, ty)`):
        # Match head widths with 1.066x compensation for the pouncing pose.
        # Allow for the widest breeze pose and the leftward drop shadow.
        "sig_holds": {
            1: (324.5, -7.0, 0.236),
            2: (-12.6, -19.6, 0.2516),
            3: (136.58, -7.5, 0.236),
        },
        "sig_crystal_dx": -8.0,  # Clear the repository heading throughout the star's bob.
        # Leave the ear tips and V-sign above the roof. Match the daily card's
        # 1.066x compensation in Act II and keep its floating stars on a separate layer.
        "id_holds": {
            1: (199.0, -6.5, 0.224),
            2: (-14.0, -18.0, 0.2388),
            3: (75.5, -6.5, 0.224),
        },
        "id_hold_x0s": {
            1: ID_SVG_W - ID_HOLD_W,
            2: 0.0,
            3: 88.0,  # Centre the tile on the inner card, not the asymmetric skyline.
        },
        # Sample the drawings by action beats. The last six v3 drawings already hold the perch.
        # Heights are extrema of the face path in signature pixels, timed in fractions of the flight.
        "sig_cel_picks": {
            # Land on the complete curl. Drawing 17 already has a flat cut in the source.
            1: (0, 2, 3, 4, 5, 6, 7, 10, 12, 14, 15, 19),
            2: (0, 1, 2, 3, 5, 6, 7, 10, 11, 13, 16, 18),
            3: (1, 3, 5, 7, 8, 10, 12, 15, 17, 19, 21, 23),
        },
        "sig_arcs": {
            1: ((.16, 106), (.34, 87), (.56, 121), (.92, 79)),
            2: ((.27, 112), (.37, 107), (.60, 125), (.86, 104)),
            3: ((.22, 100), (.42, 75), (.69, 108)),
        },
        # In a back view the skin mask follows the outstretched hand. Use the head pivot (banner px).
        "head_pivots": {(2, 5): (430, 154), (3, 8): (648, 146), (3, 10): (587, 115)},
        "id_face_y": ((94, 100, 82, 77), (92, 82, 93, 78), (88, 74, 80, 83)),
        "id_cel_picks": {
            1: (3, 6, 12, 16),   # Star-hunt crouch gaze -> airborne cat pounce -> look-up chase -> upward star catch
            2: (2, 5, 11, 17),   # 3/4 spin takeoff -> back-turn spin -> front landing bounce -> V-sign rebound
            3: (4, 8, 13, 19),   # Focused wind-up -> airborne back leap -> front aerial descent -> upward claw-open
        },
    }
}


def _head_center_and_top(rgba: np.ndarray, bx: float, by: float, sc: float) -> tuple[float, float, float]:
    """Measure face/upper-head (cx, cy) and highest visible pixel in 1040x430 banner coords.

    Prioritizes upper warm skin/eye pixels so thrown-up hair plumes during crouch landings
    never let the head tracker push the character's face off the bottom of the signature card.
    """
    a = rgba[:, :, 3].astype(np.float32) / 255.0
    ys, xs = np.where(a > 0.15)
    if len(xs) == 0:
        return 520.0, 110.0, 10.0
    top_y = by + float(ys.min()) * sc
    h = float(ys.max() - ys.min())
    r, g, b = rgba[:, :, 0].astype(np.float32), rgba[:, :, 1].astype(np.float32), rgba[:, :, 2].astype(np.float32)
    y_lim = float(ys.min()) + 0.65 * h
    warm_face = (a > 0.65) & (r > 185.0) & (g > 135.0) & (r > b + 18.0) & (np.arange(rgba.shape[0])[:, None] <= y_lim)
    fys, fxs = np.where(warm_face)
    if len(fxs) >= 120:
        keep = fys <= np.percentile(fys, 60)
        cx = bx + float(np.median(fxs[keep])) * sc
        cy = by + float(np.median(fys[keep])) * sc
        return cx, cy, top_y
    y_cut = float(ys.min()) + 0.36 * h
    mask = (a > 0.25) & (np.arange(a.shape[0])[:, None] <= y_cut)
    mys, mxs = np.where(mask)
    if len(mxs) == 0:
        mys, mxs = ys, xs
    w = a[mys, mxs]
    w_sum = max(1e-6, float(w.sum()))
    cx = bx + float((mxs * w).sum() / w_sum) * sc
    cy = by + float((mys * w).sum() / w_sum) * sc
    return cx, cy, top_y


def _skin_tone(rgba: np.ndarray) -> np.ndarray:
    """Measure lit skin on the source drawing, before a small hand shrinks to a few pixels."""
    r, g, b, a = rgba.transpose(2, 0, 1)
    red = r.astype(np.int16)
    skin = (a == 255) & (red >= 235) & (g >= 180) & (b >= 155) & (red - b > 18) & (red - g > 10)
    return rgba[skin, :3].mean(axis=0) if skin.any() else np.full(3, np.nan)


def _match_cel_tone(rgba: np.ndarray, target: np.ndarray) -> None:
    """Nudge warm opaque midtones towards the holds before premultiplying for either signature."""
    delta = np.clip(target - _skin_tone(rgba), -14, 14)
    if not np.isfinite(delta).all():
        return
    r, g, b, a = rgba.transpose(2, 0, 1)
    mask = (a == 255) & (r > 185) & (g > 135) & (b > 110) & (r > b)
    rgb = rgba[mask, :3].astype(np.float32)
    # Feather out towards neutral highlights and the darker hair, shadows and outlines.
    weight = np.clip(np.minimum((rgb[:, 0] - rgb[:, 2] - 5) / 16, (rgb[:, 2] - 110) / 45), 0, 1)
    rgba[mask, :3] = np.rint(np.clip(rgb + weight[:, None] * delta, 0, 255)).astype(np.uint8)


def _sample_window(
    src: Image.Image, left: float, top: float, right: float, bottom: float, size: tuple[int, int],
) -> Image.Image:
    """Sample a fractional source window once, padding outside the drawing with transparency."""
    x0, y0 = math.floor(left), math.floor(top)
    window = src.crop((x0, y0, math.ceil(right), math.ceil(bottom)))
    box = (left - x0, top - y0, right - x0, bottom - y0)
    return window.convert("RGBa").resize(size, Image.Resampling.LANCZOS, box).convert("RGBA")


def _smoothstep(u: float) -> float:
    return u * u * (3 - 2 * u)


def _arc_height(arc: list[tuple[float, float]], u: float) -> float:
    (ta, ya), (tb, yb) = next(pair for pair in zip(arc, arc[1:]) if u <= pair[1][0])
    return ya + (yb - ya) * _smoothstep((u - ta) / (tb - ta))


def _warp_crop_encode(
    src_rgba: np.ndarray,
    bx: float,
    by: float,
    sc_banner: float,
    M: float,
    tx: float,
    ty: float,
    retina: float,
    q: int,
    alpha_q: int,
    out_webp: Path,
    tmp_dir: Path,
    *,
    travel: tuple[float, float, float] | None = None,
) -> list[float]:
    """Register the full silhouette before sampling. Only the floor may crop a drawing."""
    src = Image.fromarray(src_rgba)
    scale = M * sc_banner
    x, y = M * bx + tx, M * by + ty
    height = STAGE_H
    if travel is not None:
        dx_min, dx_max, dy_min = travel
        # Include the shadow, filter footprint and rounding of CSS keyframe times.
        inset = 4.5
        bounds = src.getchannel("A").getbbox()
        if not bounds:
            raise ValueError(f"Empty transition drawing: {out_webp.name}")
        left, top, right, _ = bounds
        min_x = inset - dx_min - scale * left
        max_x = STAGE_W - inset - dx_max - scale * right
        if min_x > max_x:
            raise ValueError(f"Transition too wide for its exposure: {out_webp.name}")
        x = max(min_x, min(x, max_x))
        y = max(y, inset - dy_min - scale * top)
        # Leave real pixels below the floor for the highest point of the exposure.
        height += 1 - dy_min

    # Round the sampling window outwards without stretching each drawing to
    # a different effective scale as the amount of floor overscan varies.
    w, h = math.ceil(STAGE_W * retina), math.ceil(height * retina)
    tile = _sample_window(src, -x / scale, -y / scale, (w / retina - x) / scale, (h / retina - y) / scale, (w, h))
    rgba = np.array(tile)
    rgba[rgba[:, :, 3] <= 10] = 0
    rgba[rgba[:, :, 3] >= 245, 3] = 255
    tile = Image.fromarray(rgba)
    bounds = tile.getchannel("A").getbbox()
    if not bounds or bounds[0] == 0 or bounds[1] == 0 or bounds[2] == tile.width:
        raise ValueError(f"Empty or clipped signature silhouette: {out_webp.name}")
    x0, y0, x1, y1 = bounds
    x0, y0, x1, y1 = x0 - 1, y0 - 1, x1 + 1, min(tile.height, y1 + 1)
    crop = _face_spotlight_sharpen(
        tile.crop((x0, y0, x1, y1)),
        face_amount=.24 if travel else .38,
        body_amount=.06 if travel else .10,
    )
    png_p = tmp_dir / f"{out_webp.stem}.png"
    crop.save(png_p)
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
    return [
        round(x0 / retina, 2),
        round(y0 / retina, 2),
        round((x1 - x0) / retina, 2),
        round((y1 - y0) / retina, 2),
    ]


def _load_frame_preferring_2x_png(
    webp_path: Path,
    box: list[int],
    png_2x_path: Path | None,
) -> tuple[np.ndarray, float, float, float]:
    """Load lossless `2080x860` (`2.0x` Retina `1040x430`) PNG when available to avoid double WebP re-encoding."""
    if png_2x_path is not None and png_2x_path.is_file():
        rgba_2x = np.array(Image.open(png_2x_path).convert("RGBA"))
        if rgba_2x.shape[:2] == (860, 2080):
            return rgba_2x, 0.0, 0.0, 0.5
    bx, by, bw, _ = box
    rgba = np.array(Image.open(webp_path).convert("RGBA"))
    return rgba, float(bx), float(by), float(bw) / float(rgba.shape[1])


IDLE_2X_FILENAMES: dict[str, str] = {
    "p1_i0": "p1_i0.png",
    "p1_i1": "p1_i1.png",
    "p2_i0": "p2_i0.png",
    "p2_i1": "p2_i1.png",
    "p2_i2": "p2_i2.png",
    "p3_i0": "p3_i0.png",
    "p3_i1": "p3_i1.png",
    "p3_i2": "p3_i2.png",
}


def bake_character_signature_cels(
    variant_id: str,
    hold_retina: float = SIG_HOLD_RETINA,
    cel_retina: float = SIG_CEL_RETINA,
    hold_q: int = 84,
    cel_q: int = 78,
    cel_alpha_q: int = 90,
    cels_2x_cache: Path | None = None,
    idles_2x_cache: Path | None = None,
) -> None:
    spec = CHAR_SIG_SPECS[variant_id]
    b_tx: dict[int, float] = spec["banner_hold_tx"]  # type: ignore[assignment]
    b_ty: float = float(spec["banner_hold_ty"])  # type: ignore[arg-type]
    b_sc: float = float(spec["banner_hold_sc"])  # type: ignore[arg-type]
    sig_holds: dict[int, tuple[float, float, float]] = spec["sig_holds"]  # type: ignore[assignment]

    cdir = CHARS_DIR / variant_id
    hdir = cdir / "holds"
    cel_dir = cdir / "cels"
    idles_dir = cdir / "idles"
    out_dir = cdir / "sig_cels"
    out_dir.mkdir(parents=True, exist_ok=True)

    cels_meta: dict[str, list[int]] = json.loads((cel_dir / "meta.json").read_text(encoding="utf-8"))
    idles_meta_p = idles_dir / "meta.json"
    idles_meta: dict[str, object] | None = (
        json.loads(idles_meta_p.read_text(encoding="utf-8")) if idles_meta_p.is_file() else None
    )

    # Affine transforms T_k: (M_k, tx_k, ty_k) mapping 1040x430 banner (X_b, Y_b) -> 680x180 sig (X_s, Y_s)
    t_holds: dict[int, tuple[float, float, float]] = {}
    for k in (1, 2, 3):
        stx, sty, ssc = sig_holds[k]
        mk = ssc / b_sc
        t_holds[k] = (mk, stx - b_tx[k] * mk, sty - b_ty * mk)

    hold_rgba = {
        "s1": (1, np.array(Image.open(hdir / "p1.webp").convert("RGBA"))),
        "s2_body": (2, np.array(Image.open(hdir / "p2_body.webp").convert("RGBA"))),
        "s2_crystal": (2, np.array(Image.open(hdir / "p2_crystal.webp").convert("RGBA"))),
        "s3": (3, np.array(Image.open(hdir / "p3.webp").convert("RGBA"))),
    }

    hold_head: dict[int, tuple[float, float, float, float]] = {}
    tones = {}
    for k, hk in ((1, "s1"), (2, "s2_body"), (3, "s3")):
        tones[k] = _skin_tone(hold_rgba[hk][1])
        cx_b, cy_b, _ = _head_center_and_top(hold_rgba[hk][1], b_tx[k], b_ty, b_sc)
        mk, txk, tyk = t_holds[k]
        hold_head[k] = (cx_b, mk * cx_b + txk, cy_b, mk * cy_b + tyk)

    sig_meta: dict[str, list[float]] = {}
    with tempfile.TemporaryDirectory() as td_s:
        td = Path(td_s)

        # 1. Bake 4 crisp Retina hold layers
        for hk, (k, rgba) in hold_rgba.items():
            mk, txk, tyk = t_holds[k]
            if hk == "s2_crystal":
                txk += float(spec["sig_crystal_dx"])  # type: ignore[arg-type]
            sig_meta[hk] = _warp_crop_encode(
                rgba,
                b_tx[k],
                b_ty,
                b_sc,
                mk,
                txk,
                tyk,
                hold_retina,
                hold_q,
                95,
                out_dir / f"{hk}.webp",
                td,
            )

        # 2. Bake hold micro-idle frames (`idles/meta.json` boxes -> `sig_cels/s{k}_i{m}.webp`)
        idle_baked = 0
        if idles_meta is not None:
            idle_boxes = idles_meta.get("boxes") or {}
            for ik, box in idle_boxes.items():
                k = int(ik[1])
                sk = "s" + ik[1:]
                p2x_i = (idles_2x_cache / IDLE_2X_FILENAMES.get(ik, f"{ik}.png")) if idles_2x_cache is not None else None
                rgba, bx_f, by_f, sc_b = _load_frame_preferring_2x_png(idles_dir / f"{ik}.webp", box, p2x_i)
                mk, txk, tyk = t_holds[k]
                sig_meta[sk] = _warp_crop_encode(
                    rgba,
                    bx_f,
                    by_f,
                    sc_b,
                    mk,
                    txk,
                    tyk,
                    hold_retina,
                    hold_q,
                    95,
                    out_dir / f"{sk}.webp",
                    td,
                )
                idle_baked += 1

        # 3. Bake each drawing at its exposure midpoint. The SVG cancels this reference
        # position and tracks the same smooth path continuously between changes of drawing.
        picks = spec["sig_cel_picks"]
        arcs = spec["sig_arcs"]
        pivots = spec["head_pivots"]
        assert isinstance(picks, dict) and isinstance(arcs, dict) and isinstance(pivots, dict)
        flights = []
        for v_idx, nxt in ((1, 2), (2, 3), (3, 1)):
            m0, m1 = t_holds[v_idx][0], t_holds[nxt][0]
            _, x0, _, y0 = hold_head[v_idx]
            _, x1, _, y1 = hold_head[nxt]
            arc = [(0., round(y0, 2)), *arcs[v_idx], (1., round(y1, 2))]
            origins = []
            if len(picks[v_idx]) != SIG_CEL_COUNT:
                raise ValueError(f"Expected {SIG_CEL_COUNT} drawings for transition {v_idx}")
            for j, src_idx in enumerate(picks[v_idx]):
                vk = f"v{v_idx}_{src_idx:02d}"
                cache = cels_2x_cache / f"{vk}.png" if cels_2x_cache else None
                rgba, bx, by, sc = _load_frame_preferring_2x_png(cel_dir / f"{vk}.webp", cels_meta[vk], cache)
                cx, cy, _ = _head_center_and_top(rgba, bx, by, sc)
                cx, cy = pivots.get((v_idx, src_idx), (cx, cy))
                u = (j + .5) / SIG_CEL_COUNT
                progress = _smoothstep(u)
                _match_cel_tone(rgba, (1 - progress) * tones[v_idx] + progress * tones[nxt])
                x = x0 + (x1 - x0) * progress
                y = _arc_height(arc, u)
                origins.append([round(x, 2), round(y, 2)])
                scale = m0 + (m1 - m0) * progress
                # Horizontal travel is monotone. Each vertical segment is monotone
                # too, but an exposure can straddle an apex or a landing.
                a, b = j / SIG_CEL_COUNT, (j + 1) / SIG_CEL_COUNT
                dx = [(x1 - x0) * (_smoothstep(t) - progress) for t in (a, b)]
                highest = min(_arc_height(arc, a), _arc_height(arc, b), *(v for t, v in arc if a < t < b))
                sv_key = f"sv{v_idx}_{j:02d}"
                sig_meta[sv_key] = _warp_crop_encode(
                    rgba, bx, by, sc, scale, x - scale * cx, y - scale * cy, cel_retina, cel_q, cel_alpha_q,
                    out_dir / f"{sv_key}.webp", td, travel=(min(dx), max(dx), highest - y),
                )
            flights.append({"x": [round(x0, 2), round(x1, 2)], "arc": arc, "origins": origins})

    (out_dir / "motion.json").write_text(json.dumps(flights, indent=2) + "\n", encoding="utf-8")
    (out_dir / "meta.json").write_text(json.dumps(sig_meta, indent=2) + "\n", encoding="utf-8")
    hold_bytes = sum((out_dir / f"{k}.webp").stat().st_size for k in hold_rgba)
    idle_bytes = sum((out_dir / f"{sk}.webp").stat().st_size for sk in sig_meta if "_i" in sk)
    cel_bytes = sum(p.stat().st_size for p in out_dir.glob("sv*.webp"))
    tot_bytes = hold_bytes + idle_bytes + cel_bytes
    print(
        f"Baked {variant_id}/sig_cels: 4 holds ({hold_bytes / 1024:.1f} KB) + "
        f"{idle_baked} micro-idle frames ({idle_bytes / 1024:.1f} KB) + "
        f"{3 * SIG_CEL_COUNT} mini-cels ({cel_bytes / 1024:.1f} KB) = {tot_bytes / 1024:.1f} KB raw"
    )

    # 4. The identity card uses unsplit CSS background strips, with no <image> elements.
    id_holds: dict[int, tuple[float, float, float]] = spec["id_holds"]  # type: ignore[assignment]
    t_id_holds: dict[int, tuple[float, float, float]] = {}
    for k in (1, 2, 3):
        itx, ity, isc = id_holds[k]
        mk = isc / b_sc
        t_id_holds[k] = (mk, itx - b_tx[k] * mk, ity - b_ty * mk)

    id_strips = _bake_identity_webp_strips(
        hold_rgba,
        b_tx,
        b_ty,
        b_sc,
        t_id_holds,
        cel_dir,
        cels_meta,
        tones=tones,
        act_x0=spec["id_hold_x0s"],  # type: ignore[arg-type]
        idles_meta=idles_meta,
        idles_dir=idles_dir,
        cels_2x_cache=cels_2x_cache,
        idles_2x_cache=idles_2x_cache,
        head_pivots=pivots,
        face_y=spec["id_face_y"],  # type: ignore[arg-type]
        id_cel_picks=spec.get("id_cel_picks"),  # type: ignore[arg-type]
    )
    strips_json_p = out_dir / "id_strips.json"
    strips_json_p.write_text(json.dumps(id_strips, separators=(",", ":")) + "\n", encoding="utf-8")
    anim_b64_sum = sum(len(str(id_strips[k])) for k in ("holds_b64", "crys_b64", "cels_b64"))
    print(
        f"Baked {variant_id}/sig_cels/id_strips.json: "
        f"{len(id_strips['hold_rows'])} unsplit full-width hold+idle tiles + "
        f"{3 * ID_CEL_COUNT} 2-koma cels "
        f"(animated b64 payload = {anim_b64_sum / 1024:.1f} KiB)"
    )


def _warp_id_sub_tile(
    src_rgba: np.ndarray,
    bx: float,
    by: float,
    sc_b: float,
    M: float,
    tx: float,
    ty: float,
    sub_x0: float,
    sub_w: float,
    ret: float,
) -> Image.Image:
    """Sample the visible source window with a premultiplied Lanczos filter."""
    # Keep fractional source coordinates so alternating masters and tightly cropped
    # idle frames share a pixel grid. crop() pads the part outside the drawing.
    scale = M * sc_b
    left = (sub_x0 - tx - M * bx) / scale
    top = (-ty - M * by) / scale
    right, bottom = left + sub_w / scale, top + ID_SVG_H / scale
    size = round(sub_w * ret), round(ID_SVG_H * ret)
    tile = _sample_window(Image.fromarray(src_rgba), left, top, right, bottom, size)
    floor = round(ID_FLOOR_Y * tile.height / ID_SVG_H)
    tile.paste((0, 0, 0, 0), (0, floor, tile.width, tile.height))
    # Discard the near-transparent and near-opaque ripples around hard outlines.
    # Retain the antialiased edge and spend the alpha budget on fine strands.
    rgba = np.array(tile)
    rgba[rgba[:, :, 3] <= 10] = 0
    rgba[rgba[:, :, 3] >= 245, 3] = 255
    return Image.fromarray(rgba)


def _face_spotlight_sharpen(pil_im: Image.Image, face_amount: float = 0.26, body_amount: float = 0.0) -> Image.Image:
    """Crisp flat-cel facial facets (eyes, hairpin, collar) after downsampling without outer halo or hair DCT bloat."""
    if face_amount <= 0.0 and body_amount <= 0.0:
        return pil_im
    arr = np.array(pil_im).astype(np.float32)
    rgb, a = arr[:, :, :3], arr[:, :, 3]
    interior = cv2.erode((a >= 235).astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1).astype(np.float32)
    interior = cv2.GaussianBlur(interior, (3, 3), 0.6)
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    ys, xs = np.where((a > 180) & (r > 185.0) & (g > 135.0) & (r > b + 18.0))
    h, w = a.shape
    if len(xs) >= 20:
        keep = ys <= np.percentile(ys, 65)
        fcx, fcy = float(np.median(xs[keep])), float(np.median(ys[keep]))
        yy, xx = np.ogrid[:h, :w]
        spot = np.exp(-0.5 * (((xx - fcx) / (0.22 * w)) ** 2 + ((yy - fcy) / (0.34 * h)) ** 2)).astype(np.float32)
    else:
        spot = np.full((h, w), 0.20, dtype=np.float32)
    amt = (body_amount + (face_amount - body_amount) * spot) * interior
    blur = cv2.GaussianBlur(rgb, (0, 0), 0.72)
    sharp = np.clip(rgb + amt[:, :, None] * (rgb - blur), 0.0, 255.0)
    out = np.concatenate([np.round(sharp), np.round(a[:, :, None])], axis=2).astype(np.uint8)
    out[out[:, :, 3] == 0, :3] = 0
    return Image.fromarray(out, "RGBA")


def _encode_1col_webp_strip(
    tiles: list[Image.Image], pad_px: int, q: int, alpha_q: int, td: Path, name: str, include_blank0: bool = True
) -> tuple[str, int, int]:
    """Pack `[blank_row_0] + tiles` into a 1-column vertical WebP strip (`<= 16383 px` tall) with guard bands."""
    tw, th = tiles[0].size
    rows = ([Image.new("RGBA", (tw, th), (0, 0, 0, 0))] + tiles) if include_blank0 else tiles
    n = len(rows)
    sh = n * th + (n - 1) * pad_px
    strip = Image.new("RGBA", (tw, sh), (0, 0, 0, 0))
    for i, im in enumerate(rows):
        strip.paste(im, (0, i * (th + pad_px)))
    png_p = td / f"{name}.png"
    webp_p = td / f"{name}.webp"
    strip.save(png_p)
    subprocess.run(
        [
            "cwebp",
            "-quiet",
            "-q",
            str(q),
            "-alpha_q",
            str(alpha_q),
            "-sns",
            "85",
            "-f",
            "25",
            "-af",
            "-pass",
            "10",
            "-sharp_yuv",
            "-m",
            "6",
            str(png_p),
            "-o",
            str(webp_p),
        ],
        check=True,
    )
    return base64.b64encode(webp_p.read_bytes()).decode("ascii"), th, sh


def _bake_identity_webp_strips(
    hold_rgba: dict[str, tuple[int, np.ndarray]],
    b_tx: dict[int, float],
    b_ty: float,
    b_sc: float,
    t_id_holds: dict[int, tuple[float, float, float]],
    cel_dir: Path,
    cels_meta: dict[str, list[int]],
    head_pivots: dict[tuple[int, int], tuple[float, float]],
    face_y: Sequence[Sequence[float]],
    tones: dict[int, np.ndarray],
    act_x0: dict[int, float],
    idles_meta: dict[str, object] | None = None,
    idles_dir: Path | None = None,
    cels_2x_cache: Path | None = None,
    idles_2x_cache: Path | None = None,
    id_cel_picks: dict[int, Sequence[int]] | None = None,
) -> dict[str, object]:
    """Bake unsplit hold, idle and head-registered roaming strips for the identity card."""
    raw_spec = (idles_meta or {}).get("id_unsplit_spec")
    m_spec = raw_spec if isinstance(raw_spec, dict) else {
        "ret_hold": 1.38,
        "hold_q": 76,
        "hold_alpha_q": 88,
        "ret_cel": 0.72,
        "cel_q": 46,
        "cel_alpha_q": 65,
        "frames": [],
        "sequences": {"1": [["p1", 1]], "2": [["p2", 1]], "3": [["p3", 1]]},
    }
    ret_hold = float(m_spec["ret_hold"])
    hold_q_u = int(m_spec["hold_q"])
    hold_aq_u = int(m_spec["hold_alpha_q"])
    ret_cel = float(m_spec["ret_cel"])
    cel_q_u = int(m_spec["cel_q"])
    cel_aq_u = int(m_spec["cel_alpha_q"])
    ret_static = ID_RET_STATIC
    ret_crys = ret_hold
    pad_h = 4
    pad_c = 2

    id_head: dict[int, tuple[float, float, float, float]] = {}
    hold_heads: dict[str, list[float]] = {}
    for k, hk in ((1, "s1"), (2, "s2_body"), (3, "s3")):
        cx_b, cy_b, _ = _head_center_and_top(hold_rgba[hk][1], b_tx[k], b_ty, b_sc)
        mk, txk, tyk = t_id_holds[k]
        id_head[k] = (cx_b, mk * cx_b + txk, cy_b, mk * cy_b + tyk)
        hold_heads[str(k)] = [round(id_head[k][1], 1), round(id_head[k][3], 1)]

    p1 = hold_rgba["s1"][1]
    p2 = hold_rgba["s2_body"][1]
    p2c = hold_rgba["s2_crystal"][1]
    p3 = hold_rgba["s3"][1]

    # Keep each master and its idle on the same full-height canvas.
    hold_tiles: list[Image.Image] = []
    hold_rows: dict[str, int] = {}
    hold_row_x0s: dict[str, float] = {"0": act_x0[1]}
    for k, src_m in ((1, p1), (2, p2), (3, p3)):
        hx0_k = act_x0[k]
        hold_tiles.append(
            _face_spotlight_sharpen(
                _warp_id_sub_tile(src_m, b_tx[k], b_ty, b_sc, *t_id_holds[k], hx0_k, ID_HOLD_W, ret_hold),
                face_amount=.42, body_amount=.12,
            )
        )
        r_idx = len(hold_tiles)
        hold_rows[f"p{k}"] = r_idx
        hold_row_x0s[str(r_idx)] = hx0_k

    idle_boxes: dict[str, list[int]] = (idles_meta or {}).get("boxes") or {}  # type: ignore[assignment]
    if idles_meta is not None and idles_dir is not None:
        for ik in list(m_spec.get("frames") or []):
            if ik not in idle_boxes:
                raise KeyError(f"Micro-idle frame {ik!r} missing from idles/meta.json boxes")
            k_act = int(ik[1])
            hx0_k = act_x0[k_act]
            p2x_i = (idles_2x_cache / IDLE_2X_FILENAMES.get(ik, f"{ik}.png")) if idles_2x_cache is not None else None
            rgba_i, bx_f, by_f, sc_i = _load_frame_preferring_2x_png(idles_dir / f"{ik}.webp", idle_boxes[ik], p2x_i)
            hold_tiles.append(
                _face_spotlight_sharpen(
                    _warp_id_sub_tile(
                        rgba_i, bx_f, by_f, sc_i, *t_id_holds[k_act], hx0_k, ID_HOLD_W, ret_hold
                    ),
                    face_amount=.42, body_amount=.12,
                )
            )
            r_idx = len(hold_tiles)
            hold_rows[ik] = r_idx
            hold_row_x0s[str(r_idx)] = hx0_k

    act_seqs: dict[str, list[list[object]]] = {}
    raw_seqs = m_spec.get("sequences") or {}
    for k in (1, 2, 3):
        base_key = f"p{k}"
        s_list = (raw_seqs.get(str(k)) if isinstance(raw_seqs, dict) else None) or [[base_key, 1]]
        cleaned: list[list[object]] = []
        for item in s_list:
            fk = str(item[0])
            w = float(item[1])
            if w > 0.0:
                cleaned.append([fk if fk in hold_rows else base_key, w])
        act_seqs[str(k)] = cleaned or [[base_key, 1]]

    # Float both stars over the roof, with headroom for the full bob in Act II.
    scale, tx, ty = t_id_holds[2]
    crystal = (scale, tx, ty - 20.0)
    crys_tile = _warp_id_sub_tile(p2c, b_tx[2], b_ty, b_sc, *crystal, ID_CRYS_X0, ID_CRYS_W, ret_crys)
    static_hold_tiles = [
        _warp_id_sub_tile(p1, b_tx[1], b_ty, b_sc, *t_id_holds[1], act_x0[1], ID_HOLD_W, ret_static),
        _warp_id_sub_tile(p2, b_tx[2], b_ty, b_sc, *t_id_holds[2], act_x0[2], ID_HOLD_W, ret_static),
        _warp_id_sub_tile(p3, b_tx[3], b_ty, b_sc, *t_id_holds[3], act_x0[3], ID_HOLD_W, ret_static),
    ]
    p2_full_im = static_hold_tiles[1].copy()
    crys_full_hold = _warp_id_sub_tile(p2c, b_tx[2], b_ty, b_sc, *crystal, act_x0[2], ID_HOLD_W, ret_static)
    p2_full_im.alpha_composite(crys_full_hold)
    static_hold_ims = [static_hold_tiles[0], p2_full_im, static_hold_tiles[2]]

    cel_tiles: list[Image.Image] = []
    cel_row_x0s = {"0": round(id_head[1][1] - ID_CEL_PIVOT, 2)}
    motion_heads: dict[str, list[list[float]]] = {}
    for act, nxt in ((1, 2), (2, 3), (3, 1)):
        m0, m1 = t_id_holds[act][0], t_id_holds[nxt][0]
        x0, x1 = id_head[act][1], id_head[nxt][1]
        n_v = len(list(cel_dir.glob(f"v{act}_*.webp")))
        picks = (id_cel_picks or {}).get(act) or _sample_interior_cel_indices(n_v, ID_CEL_COUNT)
        motion_heads[str(act)] = []
        for j, src_idx in enumerate(picks):
            vk = f"v{act}_{src_idx:02d}"
            cache = cels_2x_cache / f"{vk}.png" if cels_2x_cache else None
            rgba, bx, by, sc = _load_frame_preferring_2x_png(cel_dir / f"{vk}.webp", cels_meta[vk], cache)
            cx, cy, top = _head_center_and_top(rgba, bx, by, sc)
            cx, cy = head_pivots.get((act, src_idx), (cx, cy))
            u = (j + .5) / len(picks)
            progress = u * u * (3 - 2 * u)
            _match_cel_tone(rgba, (1 - progress) * tones[act] + progress * tones[nxt])
            scale = m0 + (m1 - m0) * progress
            x = x0 + (x1 - x0) * progress
            y = max(face_y[act - 1][j], 3.5 + scale * (cy - top))
            tile = _warp_id_sub_tile(
                rgba, bx, by, sc, scale, ID_CEL_PIVOT - scale * cx, y - scale * cy, 0, ID_CEL_W, ret_cel,
            )
            cel_tiles.append(_face_spotlight_sharpen(tile, face_amount=.26))
            motion_heads[str(act)].append([round(x, 1), round(y, 1)])
            cel_row_x0s[str(len(cel_tiles))] = round(x - ID_CEL_PIVOT, 2)

    with tempfile.TemporaryDirectory() as td_s:
        td = Path(td_s)
        holds_b64, th_h, sh_h = _encode_1col_webp_strip(
            hold_tiles, pad_h, q=hold_q_u, alpha_q=hold_aq_u, td=td, name="holds", include_blank0=True
        )
        crys_b64, th_cr, sh_cr = _encode_1col_webp_strip([crys_tile], pad_h, q=hold_q_u, alpha_q=hold_aq_u, td=td, name="crys")
        cels_b64, th_c, sh_c = _encode_1col_webp_strip(cel_tiles, pad_c, q=cel_q_u, alpha_q=cel_aq_u, td=td, name="cels")
        static_b64s: dict[str, str] = {}
        for idx_s, sim in enumerate(static_hold_ims, start=1):
            sb64, _, _ = _encode_1col_webp_strip([sim], 0, q=86, alpha_q=92, td=td, name=f"st_{idx_s}", include_blank0=False)
            static_b64s[str(idx_s)] = sb64

    return {
        "svg_w": ID_SVG_W,
        "svg_h": ID_SVG_H,
        "hold_ms": int(m_spec.get("hold_ms", 2600)),
        "trans_ms": int(m_spec.get("trans_ms", 400)),
        "hold_row_x0s": hold_row_x0s,
        "static_hold_x0s": {str(k): act_x0[k] for k in (1, 2, 3)},
        "hold_w": ID_HOLD_W,
        "hold_ret": ret_hold,
        "hold_pad": pad_h,
        "hold_th": th_h,
        "hold_sh": sh_h,
        "holds_b64": holds_b64,
        "hold_rows": hold_rows,
        "act_seqs": act_seqs,
        "crys_x0": ID_CRYS_X0,
        "crys_w": ID_CRYS_W,
        "crys_pad": pad_h,
        "crys_ret": ret_crys,
        "crys_th": th_cr,
        "crys_sh": sh_cr,
        "crys_b64": crys_b64,
        "cel_pivot": ID_CEL_PIVOT,
        "cel_row_x0s": cel_row_x0s,
        "cel_w": ID_CEL_W,
        "cel_pad": pad_c,
        "cel_th": th_c,
        "cel_sh": sh_c,
        "n_cels_per_act": ID_CEL_COUNT,
        "cels_b64": cels_b64,
        "static_holds_b64": static_b64s,
        "hold_heads": hold_heads,
        "motion_heads": motion_heads,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Pre-bake 680x180 full-card roaming signature mini-cels & <=200KB unsplit identity strips.")
    ap.add_argument("--character", default="01_gemini", choices=tuple(CHAR_SIG_SPECS.keys()))
    ap.add_argument("--hold-retina", type=float, default=SIG_HOLD_RETINA)
    ap.add_argument("--cel-retina", type=float, default=SIG_CEL_RETINA)
    ap.add_argument("--cels-2x-cache", type=Path, default=None, help="Optional lossless 2080x860 2x PNG cache for cels.")
    ap.add_argument("--idles-2x-cache", type=Path, default=None, help="Optional lossless 2080x860 2x PNG cache for idles.")
    args = ap.parse_args()
    bake_character_signature_cels(
        args.character,
        hold_retina=args.hold_retina,
        cel_retina=args.cel_retina,
        cels_2x_cache=args.cels_2x_cache,
        idles_2x_cache=args.idles_2x_cache,
    )


if __name__ == "__main__":
    main()
