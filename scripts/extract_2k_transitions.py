#!/usr/bin/env python3
"""2K Full-Body Master Stage & Constant-Focal-Length Director Camera Cel Extractor (`01_gemini`)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import subprocess
from pathlib import Path
from typing import Sequence

import cv2  # type: ignore
import numpy as np
from PIL import Image

STAGE_W = 2560
STAGE_H = 1440
CAM_W = 1136
CAM_H = 470  # Exact 1040:430 aspect ratio at 1.092x native 2K supersampling + 449px jump sky + 70px floor
CAM_X0 = (STAGE_W - CAM_W) // 2  # 712


def unmix_subpixel_plane_1040(crop_native: np.ndarray) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """4:2:0 CrCb-deblocked Linear Color-Plane Sub-Pixel 8-Bit Anti-Aliased Green-Screen Unmixer -> Tight 1040x430 BBox."""
    ycrcb = cv2.cvtColor(crop_native, cv2.COLOR_RGB2YCrCb).astype(np.float32)
    y_up = cv2.resize(ycrcb[:, :, 0], (1040, 430), interpolation=cv2.INTER_LANCZOS4)
    cr_up = cv2.resize(cv2.GaussianBlur(ycrcb[:, :, 1], (0, 0), 0.72), (1040, 430), interpolation=cv2.INTER_CUBIC)
    cb_up = cv2.resize(cv2.GaussianBlur(ycrcb[:, :, 2], (0, 0), 0.72), (1040, 430), interpolation=cv2.INTER_CUBIC)
    rgb = cv2.cvtColor(np.clip(np.dstack([y_up, cr_up, cb_up]), 0, 255).astype(np.uint8), cv2.COLOR_YCrCb2RGB)

    corners = np.concatenate([rgb[4:44, 4:72].reshape(-1, 3), rgb[4:44, -72:-4].reshape(-1, 3)], axis=0).astype(np.float32)
    bg = np.median(corners, axis=0)
    arr = rgb.astype(np.float32)
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    g_cap_obs = np.maximum(r, 0.20 * b + 0.82 * r)
    denom = max(120.0, float(bg[1]) - max(float(bg[0]), 0.20 * float(bg[2]) + 0.82 * float(bg[0])))
    alpha_raw = 1.0 - np.clip(np.maximum(0.0, g - g_cap_obs) / denom, 0.0, 1.0)
    alpha = np.clip((alpha_raw - 0.16) / (0.95 - 0.16), 0.0, 1.0).astype(np.float32)

    inv_a = 1.0 / np.maximum(alpha, 0.22)
    rf = np.clip((r - (1.0 - alpha) * bg[0]) * inv_a, 0.0, 255.0)
    gf = np.clip((g - (1.0 - alpha) * bg[1]) * inv_a, 0.0, 255.0)
    bf = np.clip((b - (1.0 - alpha) * bg[2]) * inv_a, 0.0, 255.0)
    gf = np.minimum(gf, np.maximum(rf, 0.20 * bf + 0.82 * rf))
    fg = np.stack([rf, gf, bf], axis=2).astype(np.uint8)

    a_u8 = np.round(alpha * 255.0).astype(np.uint8)
    a_u8[a_u8 < 5] = 0
    fg[a_u8 == 0] = 0
    rgba = np.dstack([fg, a_u8])
    ys, xs = np.where(a_u8 > 0)
    if len(ys) == 0:
        return rgba[:2, :2], (0, 0, 2, 2)
    bx0, by0 = max(0, (int(xs.min()) - 2) & ~1), max(0, (int(ys.min()) - 2) & ~1)
    bx1, by1 = min(1040, int(xs.max()) + 3), min(430, int(ys.max()) + 3)
    return rgba[by0:by1, bx0:bx1], (bx0, by0, max(2, bx1 - bx0), max(2, by1 - by0))


def unmix_chroma_green(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Closed-form #00EF00 chroma unmixing + Telea edge color restoration."""
    corners = np.concatenate(
        [rgb[6:64, 6:96].reshape(-1, 3), rgb[6:64, -96:-6].reshape(-1, 3)],
        axis=0,
    ).astype(np.float32)
    g_mask = (corners[:, 1] > 150) & (corners[:, 0] < 80) & (corners[:, 2] < 80)
    bg = corners[g_mask].mean(axis=0) if g_mask.any() else np.array([0.0, 239.0, 0.0], dtype=np.float32)

    arr = rgb.astype(np.float32)
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    max_rb = np.maximum(r, b)
    denom = max(120.0, float(bg[1] - max(bg[0], bg[2])))
    alpha = 1.0 - np.clip((g - max_rb) / denom, 0.0, 1.0)

    inv_a = 1.0 / np.maximum(alpha, 0.20)
    fg_rgb = np.zeros_like(arr)
    for c_i in range(3):
        fg_rgb[:, :, c_i] = np.clip((arr[:, :, c_i] - (1.0 - alpha) * bg[c_i]) * inv_a, 0, 255)

    fringe = ((alpha >= 0.04) & (alpha < 0.84)).astype(np.uint8)
    fg_u8 = fg_rgb.astype(np.uint8)
    if fringe.any():
        fg_u8 = cv2.inpaint(fg_u8, fringe, inpaintRadius=3, flags=cv2.INPAINT_TELEA)

    fg_mask = (cv2.GaussianBlur(alpha, (3, 3), 0.75) >= 0.50).astype(np.uint8) * 255
    return fg_u8, fg_mask


def unsharp_shock_filter(fg_u8: np.ndarray, passes: int = 3) -> np.ndarray:
    """Micro-bilateral H.264 mosquito denoise + Unsharp Mask + Kramer-Bruckner Vector Shock Filter."""
    dn = cv2.bilateralFilter(fg_u8, d=3, sigmaColor=10, sigmaSpace=3)
    blur = cv2.GaussianBlur(dn, (0, 0), 1.12)
    sharp = np.clip(1.36 * dn.astype(np.float32) - 0.36 * blur.astype(np.float32), 0, 255).astype(np.uint8)

    lum = (0.299 * sharp[:, :, 0] + 0.587 * sharp[:, :, 1] + 0.114 * sharp[:, :, 2]).astype(np.float32)
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    work = sharp.copy()
    for _ in range(passes):
        l_max = cv2.dilate(lum, k3)
        l_min = cv2.erode(lum, k3)
        steep = (l_max - l_min) > 13.0
        hi = lum >= 0.5 * (l_max + l_min)
        rgb_hi = cv2.dilate(work, k3)
        rgb_lo = cv2.erode(work, k3)
        for c_i in range(3):
            work[:, :, c_i] = np.where(steep, np.where(hi, rgb_hi[:, :, c_i], rgb_lo[:, :, c_i]), work[:, :, c_i])
        lum = np.where(steep, np.where(hi, l_max, l_min), lum)
    return work


def measure_stage_bounds_2k(rgb_native: np.ndarray) -> tuple[float, float]:
    """Return `(y_core_head_top, y_foot_sole)` in unified `2560x1440` stage coordinates."""
    sm = cv2.resize(rgb_native, (640, 360), interpolation=cv2.INTER_AREA)
    m = ~((sm[:, :, 1].astype(int) - np.maximum(sm[:, :, 0], sm[:, :, 2]).astype(int)) > 65)
    ys, xs = np.where(m)
    if len(ys) < 30:
        return 448.0, 1380.0
    scale = 4.0
    y_sole = float(np.percentile(ys, 99.6)) * scale
    y_top_m, y_bot_m = int(ys.min()), int(ys.max())
    y_upper_cut = y_top_m + max(24, round(0.50 * (y_bot_m - y_top_m)))
    r_s, g_s, b_s = sm[:, :, 0].astype(int), sm[:, :, 1].astype(int), sm[:, :, 2].astype(int)
    upper_mask = np.zeros_like(m)
    upper_mask[: min(360, y_upper_cut), :] = True
    skin_ys, skin_xs = np.where(m & upper_mask & (r_s > 205) & (g_s > 168) & (b_s > 155) & ((r_s - b_s) < 85))
    x_head_sm = float(np.median(skin_xs)) if len(skin_xs) > 10 else float(np.median(xs))
    core = m[:, max(0, round(x_head_sm - 44)) : min(640, round(x_head_sm + 44))]
    c_ys = np.where(core)[0]
    y_head = (float(c_ys.min()) if len(c_ys) > 10 else float(ys.min())) * scale
    return y_head, y_sole


def compute_constant_zoom_cam_y0(
    frames: Sequence[np.ndarray],
    idxs: Sequence[int],
    cam_y0_rest: int,
    damping: float = 0.24,
) -> list[int]:
    """Constant-focal-length (`1136x470`) damped vertical camera trajectory (`0%` zoom) with ear-tip ceiling guard."""
    _, sole_start = measure_stage_bounds_2k(frames[0])
    _, sole_end = measure_stage_bounds_2k(frames[-1])
    bounds = [measure_stage_bounds_2k(frames[fi]) for fi in idxs]

    raw_y: list[float] = []
    for k, (y_head, y_sole) in enumerate(bounds):
        u = (k + 1.0) / (len(idxs) + 1.0)
        sole_ground = (1.0 - u) * sole_start + u * sole_end
        lift = max(0.0, (sole_ground - 12.0) - y_sole)
        if lift > 6.0:
            y_damped = float(cam_y0_rest) - damping * lift
            y_damped = max(y_damped, y_head - 14.0)
            y_damped = min(y_damped, y_head - 8.0)
        elif y_head > cam_y0_rest + 48.0:
            y_damped = float(cam_y0_rest) + 0.68 * (y_head - (cam_y0_rest + 36.0))
        else:
            y_damped = float(cam_y0_rest)
        raw_y.append(float(np.clip(y_damped, 0.0, STAGE_H - CAM_H)))

    ext = [float(cam_y0_rest)] + raw_y + [float(cam_y0_rest)]
    sm = [int(round(0.22 * ext[i] + 0.56 * ext[i + 1] + 0.22 * ext[i + 2])) for i in range(len(raw_y))]
    for i, (yh_i, ysole_i) in enumerate(bounds):
        u = (i + 1.0) / (len(idxs) + 1.0)
        sole_g = (1.0 - u) * sole_start + u * sole_end
        if (sole_g - 12.0 - ysole_i) > 6.0 and yh_i <= cam_y0_rest + 36.0:
            sm[i] = min(sm[i], max(0, int(round(yh_i - 12.0))))
    return [int(np.clip(v, 0, STAGE_H - CAM_H)) for v in sm]


def decode_video_2k(mp4_path: Path) -> tuple[list[np.ndarray], tuple[int, int], float]:
    """Decode native frames (1080p Kling 4.5 or 2K MiniMax-H3) without pre-upscaling blur."""
    cap = cv2.VideoCapture(str(mp4_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    frames: list[np.ndarray] = []
    while True:
        ok, bgr = cap.read()
        if not ok:
            break
        frames.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    cap.release()
    return frames, (w, h), fps


def encode_cels_parallel(
    cels: Sequence[tuple[str, int, Image.Image]],
    out_cel_dir: Path,
) -> tuple[int, list[Image.Image]]:
    out_cel_dir.mkdir(parents=True, exist_ok=True)
    indexed = [(i, pfx, ci, im) for i, (pfx, ci, im) in enumerate(cels)]

    def _work(item: tuple[int, str, int, Image.Image]) -> tuple[int, int, Image.Image]:
        seq_i, pfx, ci, im = item
        tmp_png = out_cel_dir / f"{pfx}_{ci:02d}.png"
        webp_p = out_cel_dir / f"{pfx}_{ci:02d}.webp"
        im.save(tmp_png)
        subprocess.run(
            ["cwebp", "-lossless", "-exact", "-m", "4", "-q", "100", str(tmp_png), "-o", str(webp_p)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        tmp_png.unlink(missing_ok=True)
        bg = Image.new("RGBA", im.size, (14, 13, 30, 255))
        bg.alpha_composite(im)
        return seq_i, webp_p.stat().st_size, bg.convert("RGB").resize((240, 99), Image.Resampling.LANCZOS)

    with ThreadPoolExecutor(max_workers=8) as ex:
        res = sorted(ex.map(_work, indexed), key=lambda r: r[0])
    return sum(r[1] for r in res), [r[2] for r in res]
