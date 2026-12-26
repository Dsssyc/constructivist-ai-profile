#!/usr/bin/env python3
"""Pre-bake 680x180 forum signature 2.5D Pop-Out Follow-Cam hold & transition mini-cels (`sig_cels/`).

Maps a character's 1040x430 banner holds (`holds/`) and 2-koma transition cels (`cels/`)
through a smooth, endpoint-locked 2D Follow-Cam trajectory into the 2.5D pop-out window
(`x in [356, 680], y in [0, 178]`, unclipped across top `y < 18`, right `x > 672`, and left diagonal divider!).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import cv2  # type: ignore
import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
CHARS_DIR = REPO_ROOT / "assets/characters"

# Unclipped 2.5D pop-out window: covers full breakout across left diagonal (down to x=356),
# top sky above card roof (y=0..18), and right margin beyond card edge (x=672..680), flush at card floor y=178!
STAGE_X0 = 356.0
STAGE_Y0 = 0.0
STAGE_W = 324.0
STAGE_H = 178.0

# 8 evenly distributed 12.5fps (2-koma) indices across 0..19 hitting both entry (0) and landing (19)
SIG_CEL_INDICES = (0, 3, 6, 9, 11, 14, 17, 19)

# Per-character signature hold placements on 680x180:
# (sig_tx, sig_ty, sig_scale) applied to 1536x1024 hold sheet, paired with 1040x430 banner hold_tx
CHAR_SIG_SPECS: dict[str, dict[str, object]] = {
    "01_gemini": {
        "banner_hold_tx": {1: 368.0, 2: 24.0, 3: 182.3},
        "banner_hold_ty": -20.56,
        "banner_hold_sc": 0.44,
        "sig_holds": {
            1: (394.0, -11.5, 0.280),  # Cat ears & ahoge pop ~14.5px above y=18 card roof!
            2: (360.0, -18.5, 0.246),  # Reaching hand & ears pop above y=18; tail breaks left over divider; star pops past x=672!
            3: (368.0, -11.5, 0.280),  # Cat ears & V-sign fingertip pop above y=18; full V-sign sleeve overlaps left divider!
        },
    }
}


def _head_center_and_top(rgba: np.ndarray, bx: float, by: float, sc: float) -> tuple[float, float, float]:
    """Measure upper-head/shoulder (cx, cy) and highest visible pixel in 1040x430 banner coords."""
    a = rgba[:, :, 3].astype(np.float32) / 255.0
    ys, xs = np.where(a > 0.15)
    if len(xs) == 0:
        return 520.0, 110.0, 10.0
    top_y = by + float(ys.min()) * sc
    h = float(ys.max() - ys.min())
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
) -> list[float]:
    """Warp premultiplied RGBA into `[432..680] x [0..180]` at `retina`, clip diagonal, crop tight bbox, encode WebP."""
    W = round(STAGE_W * retina)
    H = round(STAGE_H * retina)
    arr = src_rgba.astype(np.float32)
    a = arr[:, :, 3:4] / 255.0
    pm = np.concatenate([arr[:, :, :3] * a, arr[:, :, 3:4]], axis=2)

    tot_sc = M * sc_banner * retina
    tx_o = (M * bx + tx - STAGE_X0) * retina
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
        round(STAGE_X0 + x0 / retina, 2),
        round(STAGE_Y0 + y0 / retina, 2),
        round((x1 - x0) / retina, 2),
        round((y1 - y0) / retina, 2),
    ]


def bake_character_signature_cels(
    variant_id: str,
    hold_retina: float = 1.52,
    cel_retina: float = 1.14,
    hold_q: int = 85,
    cel_q: int = 74,
    cel_alpha_q: int = 83,
) -> None:
    spec = CHAR_SIG_SPECS[variant_id]
    b_tx: dict[int, float] = spec["banner_hold_tx"]  # type: ignore[assignment]
    b_ty: float = float(spec["banner_hold_ty"])  # type: ignore[arg-type]
    b_sc: float = float(spec["banner_hold_sc"])  # type: ignore[arg-type]
    sig_holds: dict[int, tuple[float, float, float]] = spec["sig_holds"]  # type: ignore[assignment]

    cdir = CHARS_DIR / variant_id
    hdir = cdir / "holds"
    cel_dir = cdir / "cels"
    out_dir = cdir / "sig_cels"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old_f in out_dir.glob("*.webp"):
        old_f.unlink()

    cels_meta: dict[str, list[int]] = json.loads((cel_dir / "meta.json").read_text(encoding="utf-8"))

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

        # 2. Bake 3 x 8 Follow-Cam transition mini-cels (2D head-tracked so crouches never duck out of 180px frame)
        ker = (1.0, 2.0, 3.0, 2.0, 1.0)
        for v_idx, k0, k1 in ((1, 1, 2), (2, 2, 3), (3, 3, 1)):
            m0, tx0, ty0 = t_holds[k0]
            m1, tx1, ty1 = t_holds[k1]
            hx0, hs0, hy0, hys0 = hold_head[k0]
            hx1, hs1, hy1, hys1 = hold_head[k1]

            cels_rgba: list[np.ndarray] = []
            cels_box: list[tuple[float, float, float]] = []
            raw_cxs: list[float] = []
            raw_cys: list[float] = []
            raw_tops: list[float] = []

            for i in range(20):
                vk = f"v{v_idx}_{i:02d}"
                bx, by, bw, _ = cels_meta[vk]
                rgba = np.array(Image.open(cel_dir / f"{vk}.webp").convert("RGBA"))
                sc_i = bw / float(rgba.shape[1])
                cx_i, cy_i, top_i = _head_center_and_top(rgba, float(bx), float(by), sc_i)
                cels_rgba.append(rgba)
                cels_box.append((float(bx), float(by), sc_i))
                raw_cxs.append(cx_i)
                raw_cys.append(cy_i)
                raw_tops.append(top_i)

            pad_cx = [hx0, hx0] + raw_cxs + [hx1, hx1]
            sm_cxs = [sum(pad_cx[i + j] * ker[j] for j in range(5)) / 9.0 for i in range(20)]
            pad_cy = [hy0, hy0] + raw_cys + [hy1, hy1]
            sm_cys = [sum(pad_cy[i + j] * ker[j] for j in range(5)) / 9.0 for i in range(20)]

            ms: list[float] = []
            txs: list[float] = []
            req_tys: list[float] = []
            min_tys: list[float] = []
            for i in range(20):
                u = (i + 1) / 21.0
                su = u * u * (3.0 - 2.0 * u)
                mi = m0 + (m1 - m0) * su
                target_hs = hs0 + (hs1 - hs0) * su
                target_hys = hys0 + (hys1 - hys0) * su
                tx_track = target_hs - mi * sm_cxs[i]
                # Track 75% of vertical crouch/hop so head stays well-framed in 180px height while preserving bounce feel
                ty_interp = ty0 + (ty1 - ty0) * su
                ty_track = 0.25 * ty_interp + 0.75 * (target_hys - mi * sm_cys[i])
                w0 = (1.0 - u) ** 4
                w1 = u ** 4
                txi = w0 * tx0 + w1 * tx1 + (1.0 - w0 - w1) * tx_track
                tyi_raw = w0 * ty0 + w1 * ty1 + (1.0 - w0 - w1) * ty_track
                min_ty = 1.5 - mi * raw_tops[i]
                ms.append(mi)
                txs.append(txi)
                min_tys.append(min_ty)
                req_tys.append(max(tyi_raw, min_ty))

            pad_ty = [ty0, ty0] + req_tys + [ty1, ty1]
            sm_tys = [
                max(min_tys[i], sum(pad_ty[i + j] * ker[j] for j in range(5)) / 9.0)
                for i in range(20)
            ]

            for out_idx, src_idx in enumerate(SIG_CEL_INDICES):
                sv_key = f"sv{v_idx}_{out_idx:02d}"
                bx_i, by_i, sc_i = cels_box[src_idx]
                sig_meta[sv_key] = _warp_crop_encode(
                    cels_rgba[src_idx],
                    bx_i,
                    by_i,
                    sc_i,
                    ms[src_idx],
                    txs[src_idx],
                    sm_tys[src_idx],
                    cel_retina,
                    cel_q,
                    cel_alpha_q,
                    out_dir / f"{sv_key}.webp",
                    td,
                )

    (out_dir / "meta.json").write_text(json.dumps(sig_meta, indent=2) + "\n", encoding="utf-8")
    hold_bytes = sum((out_dir / f"{k}.webp").stat().st_size for k in hold_rgba)
    cel_bytes = sum(p.stat().st_size for p in out_dir.glob("sv*.webp"))
    tot_bytes = hold_bytes + cel_bytes
    print(
        f"Baked {variant_id}/sig_cels: 4 holds ({hold_bytes / 1024:.1f} KB) + "
        f"{3 * len(SIG_CEL_INDICES)} mini-cels ({cel_bytes / 1024:.1f} KB) = {tot_bytes / 1024:.1f} KB raw"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="Pre-bake 680x180 Follow-Cam signature mini-cels.")
    ap.add_argument("--character", default="01_gemini", choices=tuple(CHAR_SIG_SPECS.keys()))
    ap.add_argument("--hold-retina", type=float, default=1.52)
    ap.add_argument("--cel-retina", type=float, default=1.14)
    args = ap.parse_args()
    bake_character_signature_cels(args.character, hold_retina=args.hold_retina, cel_retina=args.cel_retina)


if __name__ == "__main__":
    main()
