#!/usr/bin/env python3
"""Pre-bake 680x180 full-card 3-station 2.5D pop-out signature cels (`sig_cels/`).

Maps a character's banner holds (`holds/`) and 2-koma transition cels (`cels/`) through a smooth
2D trajectory across the full `680 x 178.5` card stage (`inner card x=14..666, y=18..178.5`), letting
the silhouette break freely across the left, top, and right card edges: right station (Act I),
left station (Act II), and dead-center spotlight station (Act III).
"""
from __future__ import annotations

import argparse
import base64
import json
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
# Inner card frame is x=14..666, y=18..178.5 (left/top/right 2.5D skyline margins).
STAGE_X0 = 0.0
STAGE_Y0 = 0.0
STAGE_W = 680.0
STAGE_H = 178.5

# 626x174 full-card playground 2.5D pop-out sub-viewports for Discourse-upload-safe CSS-background strips (`id_strips.json`):
# Unified wide card is x=18..556 (width 538), y=36..168 (height 132), with 18px left sky, 36px top sky, and 70px right sky
# so the catgirl roams across Right (Act I) -> Far-Left (Act II) -> Mid-Right (Act III) with uncut 2.5D pop-out on all 3 sides!
ID_SVG_W = 626.0
ID_SVG_H = 174.0
ID_FLOOR_Y = 168.0
ID_DIV_TOP_X = 304.0
ID_DIV_BOT_X = 274.0
ID_HOLD_X0 = 306.0
ID_HOLD_W = 320.0   # Per-row x0 roams freely across [0 .. 306] (width 320) via CSS background-position-x!
# Register every roaming drawing at the same local head pivot. The wide transparent
# margins fit both the leading hand and trailing hair when background-position-x pans.
ID_CEL_PIVOT = 244.0
ID_CEL_W = 464.0
ID_CRYS_X0 = 254.0
ID_CRYS_W = 66.0    # Act II full-scale (0.258) left-perch floating twin crystal window x = 254..320

# Mini-cel counts (SIG_CEL_COUNT spans full transition; ID_CEL_COUNT samples pure interior mid-action poses)
SIG_CEL_COUNT = 12
# Keep the master above the highest resized tier. At quality 100 the renderer
# embeds these WebPs directly instead of resampling or recompressing them.
SIG_CEL_RETINA = 1.25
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
# - `sig_holds`: 680x180 daily telemetry signature (card x=1.5..672, y=18..178.5)
# - `id_holds`:  626x174 compact-card evergreen identity signature (card x=4..502, y=36..168, divider x=304..274)
CHAR_SIG_SPECS: dict[str, dict[str, object]] = {
    "01_gemini": {
        "banner_hold_tx": {1: 368.0, 2: 24.0, 3: 182.3},
        "banner_hold_ty": -20.56,
        "banner_hold_sc": 0.44,
        # Full-card three-station 2.5D pop-out holds (`source_px * scale + (tx, ty)`):
        # Act I right bay (x_min >= 426, tail breaks x > 666, ears/ahoge break y < 18);
        # Act II left bay (tail breaks x < 14, body + twin crystal stay x_max <= 300) with 1.066x head-size
        # compensation (0.2516 / 0.236 = 1.0661, matching id_holds 0.258 vs 0.242);
        # Act III dead-center V-sign spotlight (corridor x in [192, 488] for y >= 22, V-sign breaks y < 18).
        "sig_holds": {
            1: (386.9, -9.3, 0.236),
            2: (-26.8, -21.0, 0.2516),
            3: (159.58, -8.8, 0.236),
        },
        "id_holds": {
            1: (266.0, -4.0, 0.242),   # Far-Right perch (x=312..625): hair breaks 69px past right border x=556; unified nameplate on Left!
            2: (-18.0, -16.5, 0.258),  # Far-Left perch (x=0.3..276, matched 1:1 head/eye scale!): hair breaks 18px past x=18; unified nameplate on Right!
            3: (105.5, -4.0, 0.242),   # Dead-Center spotlight perch (x=140..441): V-sign pops 27px above y=36, cleaving Dsss | Λc & ribbons Left/Right!
        },
        "id_hold_x0s": {
            1: 306.0,  # [306..626] (xp = 100%)
            2: 0.0,    # [0..320]   (xp = 0%)
            3: 130.0,  # [130..450] (xp = 42.484%)
        },
        # Sample the drawings by action beats. The last six v3 drawings already hold the perch.
        # Heights are extrema of the face path in signature pixels, timed in fractions of the flight.
        "sig_cel_picks": {
            1: (0, 2, 3, 4, 5, 6, 7, 10, 12, 14, 15, 17),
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
        "id_face_y": ((106, 113, 95, 82), (102, 91, 104, 90), (100, 85, 90, 91)),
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
    moving: bool = False,
) -> list[float]:
    """Warp premultiplied RGBA, crop the visible silhouette and encode the WebP."""
    # Travel continues on either side of the exposure midpoint. Leave enough overscan
    # for half a cel of motion so the moving crop never lifts off the floor or side wall.
    margin_x, margin_y = (22, 12) if moving else (0, 0)
    W = round((STAGE_W + 2 * margin_x) * retina)
    H = round((STAGE_H + margin_y) * retina)
    arr = src_rgba.astype(np.float32)
    a = arr[:, :, 3:4] / 255.0
    pm = np.concatenate([arr[:, :, :3] * a, arr[:, :, 3:4]], axis=2)

    tot_sc = M * sc_banner * retina
    tx_o = (M * bx + tx - STAGE_X0 + margin_x) * retina
    ty_o = (M * by + ty - STAGE_Y0) * retina
    mat = np.array([[tot_sc, 0.0, tx_o], [0.0, tot_sc, ty_o]], dtype=np.float32)
    interp = cv2.INTER_AREA if tot_sc < 1.0 else cv2.INTER_LANCZOS4
    warped = cv2.warpAffine(
        pm,
        mat,
        (W, H),
        flags=interp,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0.0, 0.0, 0.0, 0.0),
    )

    # No left-diagonal clip! Full character silhouette breaks freely out across the diagonal divider,
    # top card roof (y < 18), and right card border (x > 672), clipped only at bottom floor y = STAGE_H (178).
    wa = warped[:, :, 3:4] / 255.0
    rgb = np.where(wa > 1e-3, warped[:, :, :3] / np.maximum(wa, 1e-3), 0.0)
    rgba = np.concatenate(
        [np.clip(np.round(rgb), 0, 255), np.clip(np.round(warped[:, :, 3:4]), 0, 255)],
        axis=2,
    ).astype(np.uint8)
    rgba[rgba[:, :, 3] < 4] = 0

    ys, xs = np.where(rgba[:, :, 3] > 0)
    if len(xs) == 0:
        crop = np.zeros((2, 2, 4), dtype=np.uint8)
        x0, y0, x1, y1 = 0, 0, 2, 2
    else:
        x0 = max(0, int(xs.min()) - 1)
        y0 = max(0, int(ys.min()) - 1)
        x1 = min(W, int(xs.max()) + 2)
        y1 = min(H, int(ys.max()) + 2)
        crop = rgba[y0:y1, x0:x1].copy()
        crop[crop[:, :, 3] == 0, :3] = 0

    png_p = tmp_dir / f"{out_webp.stem}.png"
    Image.fromarray(crop, "RGBA").save(png_p)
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
        round(STAGE_X0 - margin_x + x0 / retina, 2),
        round(STAGE_Y0 + y0 / retina, 2),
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
    hold_retina: float = 1.36,
    cel_retina: float = SIG_CEL_RETINA,
    hold_q: int = 80,
    cel_q: int = 76,
    cel_alpha_q: int = 89,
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
    for k, hk in ((1, "s1"), (2, "s2_body"), (3, "s3")):
        cx_b, cy_b, _ = _head_center_and_top(hold_rgba[hk][1], b_tx[k], b_ty, b_sc)
        mk, txk, tyk = t_holds[k]
        hold_head[k] = (cx_b, mk * cx_b + txk, cy_b, mk * cy_b + tyk)

    sig_meta: dict[str, list[float]] = {}
    with tempfile.TemporaryDirectory() as td_s:
        td = Path(td_s)

        # 1. Bake 4 crisp Retina hold layers
        for hk, (k, rgba) in hold_rgba.items():
            mk, txk, tyk = t_holds[k]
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
                cx, cy, top = _head_center_and_top(rgba, bx, by, sc)
                cx, cy = pivots.get((v_idx, src_idx), (cx, cy))
                u = (j + .5) / SIG_CEL_COUNT
                progress = u * u * (3 - 2 * u)
                x = x0 + (x1 - x0) * progress
                (ta, ya), (tb, yb) = next(pair for pair in zip(arc, arc[1:]) if u <= pair[1][0])
                t = (u - ta) / (tb - ta)
                y = ya + (yb - ya) * t * t * (3 - 2 * t)
                origins.append([round(x, 2), round(y, 2)])
                scale = m0 + (m1 - m0) * progress
                # Preserve the silhouette at the skyline even on a high hair toss.
                ty = max(y - scale * cy, 2 - scale * top)
                sv_key = f"sv{v_idx}_{j:02d}"
                sig_meta[sv_key] = _warp_crop_encode(
                    rgba, bx, by, sc, scale, x - scale * cx, ty, cel_retina, cel_q, cel_alpha_q,
                    out_dir / f"{sv_key}.webp", td, moving=True,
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
        idles_meta=idles_meta,
        idles_dir=idles_dir,
        cels_2x_cache=cels_2x_cache,
        idles_2x_cache=idles_2x_cache,
        head_pivots=pivots,
        face_y=spec["id_face_y"],  # type: ignore[arg-type]
        id_cel_picks=spec.get("id_cel_picks"),  # type: ignore[arg-type]
        id_hold_x0s=spec.get("id_hold_x0s"),  # type: ignore[arg-type]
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


def _warp_id_full_pm(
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
    clip_left_of_divider: bool = False,
    out_w: int | None = None,
) -> np.ndarray:
    """Warp premultiplied RGBA from master RGBA into `[sub_x0..sub_x0+sub_w] x [0..174]` as float32 premultiplied RGBA."""
    W = out_w if out_w is not None else round(sub_w * ret)
    H = round(ID_SVG_H * ret)
    floor_px = round(ID_FLOOR_Y * ret)
    arr = src_rgba.astype(np.float32)
    a = arr[:, :, 3:4] / 255.0
    pm = np.concatenate([arr[:, :, :3] * a, arr[:, :, 3:4]], axis=2)

    tot_sc = M * sc_b * ret
    tx_o = (M * bx + tx - sub_x0) * ret
    ty_o = (M * by + ty) * ret
    mat = np.array([[tot_sc, 0.0, tx_o], [0.0, tot_sc, ty_o]], dtype=np.float32)
    interp = cv2.INTER_AREA if tot_sc < 1.0 else cv2.INTER_LANCZOS4
    warped = cv2.warpAffine(
        pm, mat, (W, H), flags=interp, borderMode=cv2.BORDER_CONSTANT, borderValue=(0.0, 0.0, 0.0, 0.0)
    )
    warped[floor_px:, :, :] = 0.0

    if clip_left_of_divider:
        # Cleanly mask out any pixel left of the #B166FF diagonal divider (`x = 304 -> 274` for `y = 36..168`)
        # so root-<svg> CSS background never peeks under the left card's top/left edge!
        ys_px = np.arange(H, dtype=np.float32)[:, None] / ret
        xs_px = sub_x0 + np.arange(W, dtype=np.float32)[None, :] / ret
        div_x = np.where(
            ys_px < 36.0,
            ID_DIV_TOP_X,
            ID_DIV_TOP_X - (ID_DIV_TOP_X - ID_DIV_BOT_X) * (ys_px - 36.0) / 132.0,
        )
        warped[xs_px < div_x] = 0.0

    return warped


def _pm_to_rgba_uint8(warped: np.ndarray) -> np.ndarray:
    """Unpremultiply float32 premultiplied RGBA and quantize to 8-bit RGBA with clean transparent pixels."""
    wa = warped[:, :, 3:4] / 255.0
    rgb = np.where(wa > 1e-3, warped[:, :, :3] / np.maximum(wa, 1e-3), 0.0)
    rgba = np.concatenate(
        [np.clip(np.round(rgb), 0, 255), np.clip(np.round(warped[:, :, 3:4]), 0, 255)],
        axis=2,
    ).astype(np.uint8)
    rgba[rgba[:, :, 3] < 4] = 0
    rgba[rgba[:, :, 3] == 0, :3] = 0
    return rgba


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
    clip_left_of_divider: bool = False,
) -> Image.Image:
    """Premultiplied INTER_AREA/LANCZOS4 downsample directly from master RGBA into `[sub_x0..sub_x0+sub_w] x [0..174]`."""
    warped = _warp_id_full_pm(
        src_rgba,
        bx,
        by,
        sc_b,
        M,
        tx,
        ty,
        sub_x0,
        sub_w,
        ret,
        clip_left_of_divider=clip_left_of_divider,
    )
    return Image.fromarray(_pm_to_rgba_uint8(warped), "RGBA")


def _face_spotlight_sharpen(pil_im: Image.Image, face_amount: float = 0.26, body_amount: float = 0.0) -> Image.Image:
    """Crisp flat-cel facial facets (eyes, hairpin, collar) after INTER_AREA downsample without outer halo or hair DCT bloat."""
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
    idles_meta: dict[str, object] | None = None,
    idles_dir: Path | None = None,
    cels_2x_cache: Path | None = None,
    idles_2x_cache: Path | None = None,
    id_cel_picks: dict[int, Sequence[int]] | None = None,
    id_hold_x0s: dict[int, float] | None = None,
) -> dict[str, object]:
    """Bake unsplit hold, idle and head-registered roaming strips for the identity card."""
    raw_spec = (idles_meta or {}).get("id_unsplit_spec")
    m_spec = raw_spec if isinstance(raw_spec, dict) else {
        "ret_hold": 1.15,
        "hold_q": 68,
        "hold_alpha_q": 80,
        "ret_cel": 0.89,
        "cel_q": 54,
        "cel_alpha_q": 70,
        "frames": [],
        "sequences": {"1": [["p1", 1]], "2": [["p2", 1]], "3": [["p3", 1]]},
    }
    ret_hold = float(m_spec["ret_hold"])
    # Compact Direct-Upload budget: keep the 9-tile hold/idle strip + 12 cels comfortably inside the
    # <=197.5 KB raw / <=200 KB Nokogiri serialized signature-lite ceiling on every theme/username.
    hold_q_u = max(36, int(m_spec["hold_q"]) - 5)
    hold_aq_u = int(m_spec["hold_alpha_q"])
    ret_cel = float(m_spec["ret_cel"])
    cel_q_u = max(38, int(m_spec["cel_q"]) - 5)
    cel_aq_u = int(m_spec["cel_alpha_q"])
    ret_static = ID_RET_STATIC
    ret_crys = 1.15
    pad_h = 3
    pad_c = 2
    act_x0 = {1: 306.0, 2: 0.0, 3: 130.0}
    if id_hold_x0s:
        for k_a, v_x in id_hold_x0s.items():
            act_x0[int(k_a)] = float(np.clip(v_x, 0.0, ID_SVG_W - ID_HOLD_W))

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

    # 1. Build 100% unsplit (`ID_HOLD_W = 340.0`) full-card roaming hold+idle tiles (ZERO divider clip, ZERO vertical seam!)
    hold_tiles: list[Image.Image] = []
    hold_rows: dict[str, int] = {}
    hold_row_x0s: dict[str, float] = {"0": act_x0[1]}
    for k, src_m in ((1, p1), (2, p2), (3, p3)):
        hx0_k = act_x0[k]
        hold_tiles.append(
            _face_spotlight_sharpen(
                _warp_id_sub_tile(src_m, b_tx[k], b_ty, b_sc, *t_id_holds[k], hx0_k, ID_HOLD_W, ret_hold, clip_left_of_divider=False),
                face_amount=0.14,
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
                        rgba_i, bx_f, by_f, sc_i, *t_id_holds[k_act], hx0_k, ID_HOLD_W, ret_hold, clip_left_of_divider=False
                    ),
                    face_amount=0.14,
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

    crys_tile = _warp_id_sub_tile(p2c, b_tx[2], b_ty, b_sc, *t_id_holds[2], ID_CRYS_X0, ID_CRYS_W, ret_crys)
    static_hold_tiles = [
        _warp_id_sub_tile(p1, b_tx[1], b_ty, b_sc, *t_id_holds[1], act_x0[1], ID_HOLD_W, ret_static, clip_left_of_divider=False),
        _warp_id_sub_tile(p2, b_tx[2], b_ty, b_sc, *t_id_holds[2], act_x0[2], ID_HOLD_W, ret_static, clip_left_of_divider=False),
        _warp_id_sub_tile(p3, b_tx[3], b_ty, b_sc, *t_id_holds[3], act_x0[3], ID_HOLD_W, ret_static, clip_left_of_divider=False),
    ]
    p2_full_im = static_hold_tiles[1].copy()
    crys_full_hold = _warp_id_sub_tile(p2c, b_tx[2], b_ty, b_sc, *t_id_holds[2], act_x0[2], ID_HOLD_W, ret_static)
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
        crys_b64, th_cr, sh_cr = _encode_1col_webp_strip([crys_tile], pad_h, q=76, alpha_q=84, td=td, name="crys")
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
        "hold_x0": act_x0[1],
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
        "cel_x0": cel_row_x0s["0"],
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
    ap.add_argument("--hold-retina", type=float, default=1.36)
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
