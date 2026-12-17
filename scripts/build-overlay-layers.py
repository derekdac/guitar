#!/usr/bin/env python3
"""
Offline asset pre-processing pipeline for Stratocaster & Telecaster Customizer.

Produces pixel-aligned, photorealistic multi-layer stacks for all 6 guitar models
(strat-sss, strat-hss, strat-hh, tele-ss, tele-deluxe, tele-thinline) plus all
810 real pickguard product photos as aligned transparent WebP overlays so the
browser can composite builds instantaneously with zero API key.

Usage:
  python3 scripts/build-overlay-layers.py --stage all
  python3 scripts/build-overlay-layers.py --stage masks
  python3 scripts/build-overlay-layers.py --stage layers
  python3 scripts/build-overlay-layers.py --stage pickguards
  python3 scripts/build-overlay-layers.py --stage composites
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from collections import deque
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

APP_ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DIR = APP_ROOT / "public"
ASSETS_DIR = PUBLIC_DIR / "assets"
LAYERS_DIR = PUBLIC_DIR / "layers"
PG_OVERLAY_DIR = PUBLIC_DIR / "pickguards-overlay"
DATA_DIR = PUBLIC_DIR / "data"

W, H = 756, 1344

MODELS = [
    "strat-sss",
    "strat-hss",
    "strat-hh",
    "tele-ss",
    "tele-deluxe",
    "tele-thinline",
]

PLASTIC_SWATCHES: Dict[str, str] = {
    "white": "#F9F9F7",
    "parchment": "#EFECE1",
    "aged-white": "#EAE0C8",
    "cream": "#E5D3A8",
    "mint": "#D4E2D4",
    "black": "#1E1F22",
    "chrome": "#D2D6DC",
    "gold": "#D8B35B",
}

HARDWARE_FINISHES = ["chrome", "gold", "black"]

FRETBOARD_SPECS: Dict[str, Dict[str, Any]] = {
    "maple": {
        "base": (228, 194, 138),
        "grain": (198, 154, 92),
        "inlay": (28, 24, 20),
        "dark_inlay": True,
    },
    "roasted-maple": {
        "base": (176, 120, 68),
        "grain": (132, 80, 36),
        "inlay": (24, 18, 14),
        "dark_inlay": True,
    },
    "rosewood": {
        "base": (88, 52, 36),
        "grain": (54, 28, 18),
        "inlay": (236, 230, 214),
        "dark_inlay": False,
        "keep_stock": True,
    },
    "ebony": {
        "base": (32, 29, 27),
        "grain": (18, 16, 15),
        "inlay": (244, 240, 230),
        "dark_inlay": False,
    },
}

BODY_FINISH_SPECS: Dict[str, Dict[str, Any]] = {
    "3t-sunburst": {"type": "burst3"},
    "2t-sunburst": {"type": "burst2"},
    "olympic-white": {"type": "solid", "hex": "#EFECE0", "spec": 0.42, "gamma": 1.05},
    "buttercream": {"type": "solid", "hex": "#F2E09C", "spec": 0.48, "gamma": 1.08},
    "butterscotch": {"type": "ash", "hex": "#E3B052", "spec": 0.50, "gamma": 1.12},
    "fiesta-red": {"type": "solid", "hex": "#DF463A", "spec": 0.58, "gamma": 1.20},
    "dakota-red": {"type": "metallic", "hex": "#9E1629", "spec": 0.78, "gamma": 1.35},
    "surf-green": {"type": "solid", "hex": "#98D1BE", "spec": 0.50, "gamma": 1.12},
    "shell-pink": {"type": "solid", "hex": "#F1C4C5", "spec": 0.48, "gamma": 1.08},
    "lake-placid-blue": {"type": "metallic", "hex": "#285D90", "spec": 0.78, "gamma": 1.35},
    "sonic-blue": {"type": "solid", "hex": "#A4C6DF", "spec": 0.50, "gamma": 1.12},
    "sherwood-green": {"type": "metallic", "hex": "#1B4E3E", "spec": 0.78, "gamma": 1.38},
    "black": {"type": "gloss_black", "hex": "#16171A", "spec": 0.90, "gamma": 1.48},
}


# ---------------------------------------------------------------------------
# Fast C-Backed Pillow + NumPy Morphological & Geometry Helpers
# ---------------------------------------------------------------------------


def hex_to_rgb(h: str) -> Tuple[int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def dilate_mask(mask: np.ndarray, radius: int = 1) -> np.ndarray:
    if radius <= 0:
        return mask.copy()
    im = Image.fromarray((mask.astype(np.uint8) * 255), mode="L")
    im = im.filter(ImageFilter.MaxFilter(2 * radius + 1))
    return np.array(im) > 127


def erode_mask(mask: np.ndarray, radius: int = 1) -> np.ndarray:
    if radius <= 0:
        return mask.copy()
    im = Image.fromarray((mask.astype(np.uint8) * 255), mode="L")
    im = im.filter(ImageFilter.MinFilter(2 * radius + 1))
    return np.array(im) > 127


def blur_float(arr: np.ndarray, radius: float) -> np.ndarray:
    if radius <= 0:
        return arr.copy()
    im = Image.fromarray(np.clip(arr * 255.0, 0, 255).astype(np.uint8), mode="L")
    im = im.filter(ImageFilter.GaussianBlur(radius))
    return np.array(im, dtype=np.float32) / 255.0


def _np_border_flood(allowed: np.ndarray, max_iters: int = 80) -> np.ndarray:
    """100x faster vectorized NumPy flood fill from all 4 image borders inside `allowed`."""
    ext = np.zeros_like(allowed, dtype=np.bool_)
    ext |= np.minimum.accumulate(allowed, axis=1)
    ext |= np.minimum.accumulate(allowed[:, ::-1], axis=1)[:, ::-1]
    ext |= np.minimum.accumulate(allowed, axis=0)
    ext |= np.minimum.accumulate(allowed[::-1, :], axis=0)[::-1, :]
    for _ in range(max_iters):
        prev_cnt = int(ext.sum())
        nxt = ext.copy()
        nxt[1:, :] |= ext[:-1, :]
        nxt[:-1, :] |= ext[1:, :]
        nxt[:, 1:] |= ext[:, :-1]
        nxt[:, :-1] |= ext[:, 1:]
        ext = nxt & allowed
        if int(ext.sum()) == prev_cnt:
            break
    return ext


def flood_fill_region(allowed: np.ndarray, seeds: List[Tuple[int, int]]) -> np.ndarray:
    """Fast 4-connected flood fill inside `allowed` starting from `seeds` (x, y)."""
    h, w = allowed.shape
    # Special fast path if seeds are the 4 corners (exterior border fill)
    if len(seeds) == 4 and set(seeds) == {(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)}:
        return _np_border_flood(allowed)
    # Crop to bounding box of allowed for speed
    ys, xs = np.where(allowed)
    if len(ys) == 0:
        return np.zeros_like(allowed, dtype=np.bool_)
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    sub = allowed[y0:y1, x0:x1]
    sh, sw = sub.shape
    sub_list = sub.tolist()
    vis = [[False] * sw for _ in range(sh)]
    stack = []
    for sx, sy in seeds:
        ry, rx = sy - y0, sx - x0
        if 0 <= ry < sh and 0 <= rx < sw and sub_list[ry][rx] and not vis[ry][rx]:
            vis[ry][rx] = True
            stack.append((ry, rx))
    while stack:
        cy, cx = stack.pop()
        if cy > 0 and sub_list[cy - 1][cx] and not vis[cy - 1][cx]:
            vis[cy - 1][cx] = True
            stack.append((cy - 1, cx))
        if cy + 1 < sh and sub_list[cy + 1][cx] and not vis[cy + 1][cx]:
            vis[cy + 1][cx] = True
            stack.append((cy + 1, cx))
        if cx > 0 and sub_list[cy][cx - 1] and not vis[cy][cx - 1]:
            vis[cy][cx - 1] = True
            stack.append((cy, cx - 1))
        if cx + 1 < sw and sub_list[cy][cx + 1] and not vis[cy][cx + 1]:
            vis[cy][cx + 1] = True
            stack.append((cy, cx + 1))
    out = np.zeros_like(allowed, dtype=np.bool_)
    out[y0:y1, x0:x1] = np.array(vis, dtype=np.bool_)
    return out


def fill_holes(mask: np.ndarray) -> np.ndarray:
    """Fast vectorized hole filling on cropped bounding box."""
    ys, xs = np.where(mask)
    if len(ys) == 0:
        return mask.copy()
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    sub = mask[y0:y1, x0:x1]
    padded = np.pad(~sub, 1, mode="constant", constant_values=True)
    ext = _np_border_flood(padded, max_iters=60)[1:-1, 1:-1]
    out = mask.copy()
    out[y0:y1, x0:x1] = ~ext
    return out


def _connected_components(mask: np.ndarray) -> List[Tuple[int, np.ndarray, np.ndarray]]:
    """Fast 4-connected components on cropped bbox."""
    ys, xs = np.where(mask)
    if len(ys) == 0:
        return []
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    sub = mask[y0:y1, x0:x1]
    sh, sw = sub.shape
    sub_list = sub.tolist()
    vis = [[False] * sw for _ in range(sh)]
    comps = []
    for sy, sx in zip((ys - y0).tolist(), (xs - x0).tolist()):
        if vis[sy][sx]:
            continue
        vis[sy][sx] = True
        stack = [(sy, sx)]
        cy_list = [sy]
        cx_list = [sx]
        while stack:
            cy, cx = stack.pop()
            if cy > 0 and sub_list[cy - 1][cx] and not vis[cy - 1][cx]:
                vis[cy - 1][cx] = True
                stack.append((cy - 1, cx))
                cy_list.append(cy - 1)
                cx_list.append(cx)
            if cy + 1 < sh and sub_list[cy + 1][cx] and not vis[cy + 1][cx]:
                vis[cy + 1][cx] = True
                stack.append((cy + 1, cx))
                cy_list.append(cy + 1)
                cx_list.append(cx)
            if cx > 0 and sub_list[cy][cx - 1] and not vis[cy][cx - 1]:
                vis[cy][cx - 1] = True
                stack.append((cy, cx - 1))
                cy_list.append(cy)
                cx_list.append(cx - 1)
            if cx + 1 < sw and sub_list[cy][cx + 1] and not vis[cy][cx + 1]:
                vis[cy][cx + 1] = True
                stack.append((cy, cx + 1))
                cy_list.append(cy)
                cx_list.append(cx + 1)
        comps.append((len(cy_list), np.array(cy_list) + y0, np.array(cx_list) + x0))
    return comps


def keep_largest_cc(mask: np.ndarray, min_size: int = 20) -> np.ndarray:
    comps = _connected_components(mask)
    out = np.zeros_like(mask, dtype=np.bool_)
    if not comps:
        return out
    cnt, cy, cx = max(comps, key=lambda t: t[0])
    if cnt >= min_size:
        out[cy, cx] = True
    return out


def filter_small_ccs(mask: np.ndarray, min_size: int = 30) -> np.ndarray:
    comps = _connected_components(mask)
    out = np.zeros_like(mask, dtype=np.bool_)
    for cnt, cy, cx in comps:
        if cnt >= min_size:
            out[cy, cx] = True
    return out


def exact_edt_2d(mask: np.ndarray) -> np.ndarray:
    """Exact 2D Euclidean distance transform inside `mask` (2x downscaled then bilinear upsampled)."""
    h, w = mask.shape
    out = np.zeros((h, w), dtype=np.float32)
    ys, xs = np.where(mask)
    if len(ys) == 0:
        return out
    y0, y1 = max(0, int(ys.min()) - 2), min(h, int(ys.max()) + 3)
    x0, x1 = max(0, int(xs.min()) - 2), min(w, int(xs.max()) + 3)
    sub = mask[y0:y1, x0:x1]
    sh, sw = sub.shape
    im_small = Image.fromarray((sub.astype(np.uint8) * 255), mode="L").resize(
        (max(1, sw // 2), max(1, sh // 2)), Image.NEAREST
    )
    sm = np.array(im_small) > 127
    padded = np.pad(sm, 1, mode="constant", constant_values=False)
    eroded = (
        padded[1:-1, 1:-1]
        & padded[:-2, 1:-1]
        & padded[2:, 1:-1]
        & padded[1:-1, :-2]
        & padded[1:-1, 2:]
    )
    border = sm & ~eroded
    by, bx = np.where(border)
    iy, ix = np.where(sm)
    if len(by) == 0 or len(iy) == 0:
        return out
    min_d2 = np.full(len(iy), 1e12, dtype=np.float32)
    by_f = by.astype(np.float32)
    bx_f = bx.astype(np.float32)
    iy_f = iy.astype(np.float32)
    ix_f = ix.astype(np.float32)
    chunk = 2000
    for i in range(0, len(iy), chunk):
        dy = iy_f[i : i + chunk, None] - by_f[None, :]
        dx = ix_f[i : i + chunk, None] - bx_f[None, :]
        min_d2[i : i + chunk] = (dy * dy + dx * dx).min(axis=1)
    d_small = np.zeros(sm.shape, dtype=np.float32)
    d_small[iy, ix] = np.sqrt(min_d2) * 2.0
    d_max = float(d_small.max()) if d_small.max() > 0 else 1.0
    d_up = (
        np.array(
            Image.fromarray(np.clip(d_small / d_max * 255.0, 0, 255).astype(np.uint8), mode="L").resize(
                (sw, sh), Image.BILINEAR
            ),
            dtype=np.float32,
        )
        / 255.0
        * d_max
    )
    out[y0:y1, x0:x1] = d_up * sub
    return out


def save_webp_rgba(arr_rgba: np.ndarray, path: Path, quality: int = 88) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr_rgba, mode="RGBA").save(path, format="WEBP", quality=quality, method=4)


def save_png_rgba(arr_rgba: np.ndarray, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr_rgba, mode="RGBA").save(path, format="PNG", optimize=True)


# ---------------------------------------------------------------------------
# Stage 1: Exact Per-Model Masks
# ---------------------------------------------------------------------------


def load_asset_rgb(name: str) -> np.ndarray:
    return np.array(Image.open(ASSETS_DIR / name).convert("RGB"))


def load_asset_mask(name: str) -> np.ndarray:
    return np.array(Image.open(ASSETS_DIR / name).convert("RGBA"))[:, :, 3] > 127


def build_model_masks(model: str) -> Dict[str, np.ndarray]:
    """Derive crisp pixel-exact boolean masks for a given guitar model."""
    rgb = load_asset_rgb(f"{model}.jpg")
    lum = rgb.mean(axis=2)
    mx = rgb.max(axis=2).astype(np.float32)
    mn = rgb.min(axis=2).astype(np.float32)
    sat = (mx - mn) / (mx + 1e-5)

    Y, X = np.ogrid[:H, :W]

    bg_cand = (rgb[:, :, 0] > 246) & (rgb[:, :, 1] > 246) & (rgb[:, :, 2] > 246)
    bg_ext = flood_fill_region(bg_cand, [(0, 0), (W - 1, 0), (0, H - 1), (W - 1, H - 1)])
    guitar_sil = ~bg_ext

    fam = "strat" if model.startswith("strat") else "tele"
    base_body = filter_small_ccs(load_asset_mask(f"{fam}-body-mask.png"), 500)
    base_fb = keep_largest_cc(load_asset_mask(f"{fam}-fretboard-mask.png"))
    base_pg = keep_largest_cc(load_asset_mask(f"{fam}-pickguard-mask.png"))
    base_pu = load_asset_mask(f"{fam}-pickups-mask.png")
    base_kn = load_asset_mask(f"{fam}-knobs-mask.png")
    base_sw = load_asset_mask(f"{fam}-switch-mask.png")

    if fam == "strat":
        body = base_body.copy()
        fretboard = base_fb.copy()
        knobs = filter_small_ccs(base_kn & (X >= 430) & (X <= 565) & (Y >= 1065) & (Y <= 1180), 80)
        switch = filter_small_ccs(base_sw & (X >= 465) & (X <= 525) & (Y >= 1020) & (Y <= 1075), 15)

        bridge = guitar_sil & (X >= 316) & (X <= 440) & (Y >= 1118) & (Y <= 1192) & (~body) & (lum < 235)
        bridge = fill_holes(filter_small_ccs(bridge, 40))
        jack = guitar_sil & (X >= 460) & (X <= 548) & (Y >= 1168) & (Y <= 1250) & (~body)
        jack = fill_holes(filter_small_ccs(jack, 40))
        strap_top = guitar_sil & (X >= 210) & (X <= 248) & (Y >= 698) & (Y <= 725) & (lum < 215)
        strap_bot = guitar_sil & (X >= 362) & (X <= 396) & (Y >= 1300) & (Y <= 1330) & (lum < 215)
        head_metal = filter_small_ccs(guitar_sil & (Y < 265) & (sat < 0.22) & (lum < 228), 12)
        hardware = bridge | jack | strap_top | strap_bot | head_metal

        if model == "strat-sss":
            pickups = filter_small_ccs(base_pu & (X >= 305) & (X <= 448) & (Y >= 890) & (Y <= 1125), 80)
            pickguard = base_pg & (~pickups) & (~knobs) & (~switch) & (~bridge) & (~fretboard)
        elif model == "strat-hss":
            pu_nm = filter_small_ccs(base_pu & (X >= 305) & (X <= 448) & (Y >= 890) & (Y <= 1030), 80)
            sss_rgb = load_asset_rgb("strat-sss.jpg")
            diff = np.abs(rgb.astype(int) - sss_rgb.astype(int)).max(axis=2)
            hb_box = (X >= 312) & (X <= 444) & (Y >= 1038) & (Y <= 1118)
            hb = erode_mask(fill_holes(keep_largest_cc(dilate_mask(hb_box & ((diff > 18) | (lum < 180)), 1))), 1)
            pickups = pu_nm | hb
            pickguard = base_pg & (~pickups) & (~knobs) & (~switch) & (~bridge) & (~fretboard)
        else:  # strat-hh
            sss_rgb = load_asset_rgb("strat-sss.jpg")
            diff = np.abs(rgb.astype(int) - sss_rgb.astype(int)).max(axis=2)
            # Start at Y >= 905 to avoid fretboard overhang shadow!
            nhb_box = (X >= 312) & (X <= 444) & (Y >= 905) & (Y <= 972)
            nhb = erode_mask(fill_holes(keep_largest_cc(dilate_mask(nhb_box & ((diff > 18) | (lum < 180)), 1))), 1)
            bhb_box = (X >= 312) & (X <= 444) & (Y >= 1038) & (Y <= 1118)
            bhb = erode_mask(fill_holes(keep_largest_cc(dilate_mask(bhb_box & ((diff > 18) | (lum < 180)), 1))), 1)
            pickups = nhb | bhb
            pg_filled = fill_holes(base_pg | (base_pu & (Y >= 968) & (Y <= 1038)))
            pickguard = pg_filled & (~pickups) & (~knobs) & (~switch) & (~bridge) & (~fretboard)

        pg_outer = fill_holes(pickguard | pickups | knobs | switch)
        body_full_sil = fill_holes(body | pg_outer | bridge | jack)

    else:  # tele family
        fretboard = base_fb.copy()
        head_metal = filter_small_ccs(guitar_sil & (Y < 270) & (sat < 0.22) & (lum < 228), 12)
        strap_top = guitar_sil & (X >= 232) & (X <= 268) & (Y >= 752) & (Y <= 780) & (lum < 215)
        strap_bot = guitar_sil & (X >= 362) & (X <= 396) & (Y >= 1295) & (Y <= 1326) & (lum < 215)

        if model == "tele-ss":
            body = base_body.copy()
            pickups = filter_small_ccs(base_pu & (X >= 325) & (X <= 430) & (Y >= 880) & (Y <= 1125), 80)
            knobs = filter_small_ccs(base_kn & (X >= 475) & (X <= 520) & (Y >= 1100) & (Y <= 1225), 50)
            switch = filter_small_ccs(base_sw & (X >= 478) & (X <= 516) & (Y >= 1050) & (Y <= 1110), 15)
            bridge = fill_holes(filter_small_ccs(guitar_sil & (X >= 318) & (X <= 438) & (Y >= 1028) & (Y <= 1185) & (~body), 100))
            ctrl_plate = fill_holes(filter_small_ccs(guitar_sil & (X >= 470) & (X <= 526) & (Y >= 1025) & (Y <= 1252) & (~body), 100))
            pickguard = base_pg & (~pickups) & (~bridge) & (~ctrl_plate) & (~fretboard)
            hardware = bridge | ctrl_plate | strap_top | strap_bot | head_metal
            pg_outer = fill_holes(pickguard | (pickups & (Y < 960)))
            body_full_sil = fill_holes(body | pg_outer | pickups | bridge | ctrl_plate)

        elif model == "tele-thinline":
            tss_rgb = load_asset_rgb("tele-ss.jpg")
            fhole = (lum < 145) & (tss_rgb.mean(axis=2) > 185) & (X >= 200) & (X <= 355) & (Y >= 895) & (Y <= 1160)
            fhole = dilate_mask(filter_small_ccs(fhole, 100), 1)

            pickups = filter_small_ccs(base_pu & (X >= 325) & (X <= 430) & (Y >= 880) & (Y <= 1125), 80)
            knobs = filter_small_ccs(base_kn & (X >= 475) & (X <= 520) & (Y >= 1100) & (Y <= 1225), 50)
            switch = filter_small_ccs(base_sw & (X >= 478) & (X <= 516) & (Y >= 1050) & (Y <= 1110), 15)
            bridge = fill_holes(filter_small_ccs(guitar_sil & (X >= 318) & (X <= 438) & (Y >= 1028) & (Y <= 1185) & (~base_body), 100))
            ctrl_plate = fill_holes(filter_small_ccs(guitar_sil & (X >= 470) & (X <= 526) & (Y >= 1025) & (Y <= 1252) & (~base_body), 100))

            gy = np.abs(np.diff(lum, axis=0, prepend=lum[:1, :]))
            gx = np.abs(np.diff(lum, axis=1, prepend=lum[:, :1]))
            grad = np.maximum(gx, gy)
            # Relax grad threshold slightly in string zone (X in 346..412) so strings don't split the fill!
            in_strings = (X >= 346) & (X <= 412) & (Y >= 885) & (Y <= 1030)
            allowed = (
                guitar_sil
                & (Y >= 792)
                & (Y <= 1050)
                & (X >= 260)
                & (X <= 555)
                & (lum > 188)
                & ((grad < 18) | (in_strings & (lum > 185)))
                & (~fretboard)
                & (~pickups)
                & (~bridge)
                & (~ctrl_plate)
                & (~fhole)
            )
            pg_seeds = [(460, 950), (490, 920), (320, 880), (430, 980), (365, 950), (378, 950), (392, 950)]
            pg_raw = flood_fill_region(allowed, pg_seeds)
            pg_closed = fill_holes(dilate_mask(pg_raw, 2))
            pickguard = pg_closed & base_pg & (~pickups) & (~bridge) & (~ctrl_plate) & (~fretboard) & (~fhole)
            exposed_wood = base_pg & (~pickguard) & (~bridge) & (~ctrl_plate) & (~pickups) & (~fretboard) & (~fhole)
            body = (base_body | exposed_wood) & (~fhole) & (~bridge) & (~ctrl_plate) & (~pickguard) & (~fretboard)
            hardware = bridge | ctrl_plate | strap_top | strap_bot | head_metal
            pg_outer = fill_holes(pickguard | (pickups & (Y < 960)))
            body_full_sil = fill_holes(body | pg_outer | pickups | bridge | ctrl_plate | fhole)

        else:  # tele-deluxe
            bridge_box = (X >= 325) & (X <= 432) & (Y >= 1110) & (Y <= 1185)
            bridge = erode_mask(fill_holes(keep_largest_cc(dilate_mask(bridge_box & (lum < 210), 2))), 1)

            nhb_box = (X >= 324) & (X <= 432) & (Y >= 886) & (Y <= 958)
            nhb = erode_mask(fill_holes(keep_largest_cc(dilate_mask(nhb_box & (lum < 210), 2))), 1)
            bhb_box = (X >= 324) & (X <= 432) & (Y >= 1034) & (Y <= 1106)
            bhb = erode_mask(fill_holes(keep_largest_cc(dilate_mask(bhb_box & (lum < 210), 2))), 1)
            pickups = nhb | bhb

            knob_box = (X >= 458) & (X <= 570) & (Y >= 1105) & (Y <= 1260)
            knobs = fill_holes(filter_small_ccs(dilate_mask(knob_box & (lum < 145), 1), 150))

            sw_box = (X >= 242) & (X <= 284) & (Y >= 820) & (Y <= 864)
            switch = fill_holes(keep_largest_cc(dilate_mask(sw_box & (lum < 185), 1)))

            gy = np.abs(np.diff(lum, axis=0, prepend=lum[:1, :]))
            gx = np.abs(np.diff(lum, axis=1, prepend=lum[:, :1]))
            grad = np.maximum(gx, gy)
            in_strings = (X >= 346) & (X <= 412) & (Y >= 950) & (Y <= 1040)
            allowed = (
                guitar_sil
                & (Y >= 780)
                & (Y <= 1295)
                & (X >= 210)
                & (X <= 578)
                & (lum > 188)
                & ((grad < 18) | (in_strings & (lum > 185)))
                & (~fretboard)
                & (~pickups)
                & (~bridge)
                & (~knobs)
                & (~switch)
            )
            pg_seeds = [
                (275, 890),
                (300, 960),
                (470, 950),
                (480, 1080),
                (500, 1180),
                (475, 1235),
                (305, 825),
                (365, 995),
                (378, 995),
                (392, 995),
            ]
            pg_raw = flood_fill_region(allowed, pg_seeds)
            pg_closed = fill_holes(dilate_mask(pg_raw, 2))
            pickguard = pg_closed & (~pickups) & (~bridge) & (~knobs) & (~switch) & (~fretboard)

            tele_full = fill_holes(base_body | base_pg | (guitar_sil & (Y >= 770) & (Y <= 1305)))
            body = (
                tele_full
                & (~pickguard)
                & (~pickups)
                & (~bridge)
                & (~knobs)
                & (~switch)
                & (~fretboard)
                & (~strap_top)
                & (~strap_bot)
            )
            body = filter_small_ccs(body, 500)
            hardware = bridge | pickups | strap_top | strap_bot | head_metal
            pg_outer = fill_holes(pickguard | pickups | knobs | switch)
            body_full_sil = fill_holes(body | pg_outer | bridge)

    # Strings over pickguard & pickup zone (thin vertical metallic lines)
    str_zone = (X >= 342) & (X <= 415) & (Y >= 875) & (Y <= 1145)
    lum_h = (
        np.roll(lum, -3, axis=1)
        + np.roll(lum, -2, axis=1)
        + np.roll(lum, 2, axis=1)
        + np.roll(lum, 3, axis=1)
    ) / 4.0
    string_dark = (lum_h - lum) > 9.0
    strings_pg = str_zone & string_dark & (pickguard | dilate_mask(pickups, 2))

    return {
        "guitar_sil": guitar_sil,
        "body": body,
        "body_full_sil": body_full_sil,
        "fretboard": fretboard,
        "pickguard": pickguard,
        "pg_outer": pg_outer,
        "pickups": pickups,
        "knobs": knobs,
        "switch": switch,
        "hardware": hardware,
        "strings_pg": strings_pg,
    }


# ---------------------------------------------------------------------------
# Stage 2: Photorealistic Per-Model Stage Layers
# ---------------------------------------------------------------------------


def make_wood_grain(h: int, w: int, seed: int = 42, scale_x: float = 0.22, scale_y: float = 0.015) -> np.ndarray:
    """Generate realistic vertical alder/ash/maple wood grain in [-1, 1]."""
    rng = np.random.default_rng(seed)
    # Low-res smooth noise upsampled vertically for natural organic fibers
    nh, nw = max(8, int(h * scale_y)), max(8, int(w * scale_x))
    n1 = rng.standard_normal((nh, nw)).astype(np.float32)
    n1_im = Image.fromarray(np.clip((n1 * 0.25 + 0.5) * 255, 0, 255).astype(np.uint8), mode="L")
    n1_up = np.array(n1_im.resize((w, h), Image.BICUBIC), dtype=np.float32) / 255.0 - 0.5

    # Finer vertical fiber streaks
    nh2, nw2 = max(8, int(h * scale_y * 2)), max(8, int(w * scale_x * 2.5))
    n2 = rng.standard_normal((nh2, nw2)).astype(np.float32)
    n2_im = Image.fromarray(np.clip((n2 * 0.25 + 0.5) * 255, 0, 255).astype(np.uint8), mode="L")
    n2_up = np.array(n2_im.resize((w, h), Image.BILINEAR), dtype=np.float32) / 255.0 - 0.5

    # Cathedral ring wave
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    wave = np.sin((xx * 0.14 + n1_up * 18.0 + 0.012 * (yy - h * 0.5) * np.sin(xx * 0.015)))
    grain = 0.55 * wave + 0.45 * (n2_up * 3.0)
    return np.clip(grain, -1.0, 1.0)


def render_body_layers(model: str, rgb: np.ndarray, masks: Dict[str, np.ndarray], out_dir: Path) -> None:
    """Generate all 12 photorealistic body finish layers + custom-hex mask & shading."""
    body = masks["body"]
    body_full = masks["body_full_sil"]
    body_dir = out_dir / "body"
    body_dir.mkdir(parents=True, exist_ok=True)

    # Anti-aliased body alpha (0.7px feather)
    alpha_f = blur_float(body.astype(np.float32), 0.7)
    alpha_u8 = np.clip(alpha_f * 255.0, 0, 255).astype(np.uint8)

    # Extract real 3D studio shading from stock white guitar (smooth 1.2px to kill JPEG micro-noise!)
    lum_raw = (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]).astype(np.float32)
    lum = blur_float(lum_raw / 255.0, 1.3) * 255.0
    l_ref = float(np.percentile(lum[body], 82))
    shade = np.clip(lum / max(l_ref, 1.0), 0.54, 1.05)

    # Distance transform from full body silhouette for sunburst & glossy edge specular
    edt = exact_edt_2d(body_full)
    d_max = float(edt.max()) if edt.max() > 0 else 1.0

    # Specular gloss highlight map:
    # 1. Real photo specular where lum > l_ref * 0.992 (smoothed for glass-like poly lacquer)
    spec_photo = blur_float(np.clip((lum - l_ref * 0.992) / 14.0, 0.0, 1.0) ** 1.3, 1.8)
    # 2. Studio rim/bevel softbox reflection along rounded body edges (d in 4..26px, stronger on upper-left)
    Y, X = np.mgrid[0:H, 0:W].astype(np.float32)
    rim_band = np.exp(-((edt - 11.0) / 7.5) ** 2) * body_full
    # Softbox bias: stronger on left & top-left bevels + subtle right horn rim
    left_bias = np.clip((420.0 - X) / 260.0, 0.15, 1.0)
    top_bias = np.clip((1180.0 - Y) / 420.0, 0.25, 1.0)
    arm_contour = np.exp(-(((X - 245.0) / 55.0) ** 2 + ((Y - 900.0) / 95.0) ** 2))
    spec_rim = rim_band * (0.55 * left_bias * top_bias + 0.25) + 0.28 * arm_contour
    spec_rim = blur_float(np.clip(spec_rim, 0.0, 1.0), 2.5)
    spec_map = np.clip(spec_photo * 0.85 + spec_rim * 0.42, 0.0, 1.0)

    # Wood grain for burst & butterscotch
    grain = make_wood_grain(H, W, seed=101 if model.startswith("strat") else 202)

    # Subtle metallic micro-flake texture
    rng = np.random.default_rng(77)
    flake = rng.normal(0.0, 0.018, (H, W)).astype(np.float32)

    # Save custom-hex support: body-mask.png + body-shading.webp
    mask_rgba = np.zeros((H, W, 4), dtype=np.uint8)
    mask_rgba[:, :, :3] = 255
    mask_rgba[:, :, 3] = alpha_u8
    save_png_rgba(mask_rgba, out_dir / "body-mask.png")

    # Neutral shading map (multiply layer at ~white with 3D shadows + subtle highlight)
    sh_val = np.clip(shade * 245.0 + spec_map * 22.0, 0, 255).astype(np.uint8)
    sh_rgba = np.stack([sh_val, sh_val, sh_val, alpha_u8], axis=2)
    save_webp_rgba(sh_rgba, out_dir / "body-shading.webp", quality=90)

    # Normalized sunburst distance (slight vertical teardrop bias matching Fender bursts)
    # Center of body ~ (378, 1050)
    d_norm = np.clip(edt / (d_max * 0.78), 0.0, 1.0)
    # Slightly soften transition
    d_norm = blur_float(d_norm, 3.0)

    for fid, spec in BODY_FINISH_SPECS.items():
        ftype = spec["type"]
        if ftype in ("burst3", "burst2"):
            base_rgb = np.zeros((H, W, 3), dtype=np.float32)
            if ftype == "burst3":
                # 3-Tone Sunburst: Espresso Black -> Cherry Red -> Warm Amber -> Golden Center
                stops = [
                    (0.00, np.array([15, 10, 8], dtype=np.float32)),
                    (0.14, np.array([22, 13, 10], dtype=np.float32)),
                    (0.30, np.array([138, 28, 20], dtype=np.float32)),
                    (0.52, np.array([218, 140, 34], dtype=np.float32)),
                    (0.78, np.array([236, 178, 56], dtype=np.float32)),
                    (1.00, np.array([244, 198, 78], dtype=np.float32)),
                ]
            else:
                # 2-Tone Sunburst: Dark Tobacco -> Chestnut Brown -> Warm Amber -> Honey Center
                stops = [
                    (0.00, np.array([18, 12, 9], dtype=np.float32)),
                    (0.16, np.array([28, 16, 11], dtype=np.float32)),
                    (0.38, np.array([118, 56, 22], dtype=np.float32)),
                    (0.64, np.array([224, 158, 46], dtype=np.float32)),
                    (1.00, np.array([244, 196, 82], dtype=np.float32)),
                ]
            for i in range(len(stops) - 1):
                t0, c0 = stops[i]
                t1, c1 = stops[i + 1]
                m = (d_norm >= t0) & (d_norm <= t1) if i == len(stops) - 2 else (d_norm >= t0) & (d_norm < t1)
                w_lerp = np.clip((d_norm - t0) / max(t1 - t0, 1e-5), 0.0, 1.0)
                # Smoothstep for organic spray-gun gradient
                w_lerp = w_lerp * w_lerp * (3.0 - 2.0 * w_lerp)
                for ch in range(3):
                    base_rgb[:, :, ch] = np.where(m, c0[ch] * (1.0 - w_lerp) + c1[ch] * w_lerp, base_rgb[:, :, ch])

            # Modulate subtle translucent alder wood grain in amber center
            grain_vis = np.clip((d_norm - 0.18) / 0.45, 0.0, 1.0)
            base_rgb *= (1.0 + 0.085 * grain[:, :, None] * grain_vis[:, :, None])
            # Studio shading + glossy nitro specular
            lit = base_rgb * (shade[:, :, None] ** 1.25)
            # Gloss specular stronger on dark outer edges (Fresnel effect!)
            fresnel = 0.55 + 0.45 * (1.0 - d_norm)
            lit = lit + (spec_map * fresnel)[:, :, None] * 145.0

        elif ftype == "ash":
            col = np.array(hex_to_rgb(spec["hex"]), dtype=np.float32)
            base_rgb = col[None, None, :] * (1.0 + 0.055 * grain[:, :, None])
            lit = base_rgb * (shade[:, :, None] ** spec["gamma"])
            lit = lit + spec_map[:, :, None] * (spec["spec"] * 120.0)

        elif ftype == "metallic":
            col = np.array(hex_to_rgb(spec["hex"]), dtype=np.float32)
            base_rgb = col[None, None, :] * (1.0 + flake[:, :, None])
            lit = base_rgb * (shade[:, :, None] ** spec["gamma"])
            # Metallic tinted specular + crisp white softbox highlight
            lit = lit + (spec_map[:, :, None] ** 1.1) * (col[None, None, :] * 0.45 + 115.0 * spec["spec"])

        elif ftype == "gloss_black":
            col = np.array(hex_to_rgb(spec["hex"]), dtype=np.float32)
            lit = col[None, None, :] * (shade[:, :, None] ** spec["gamma"])
            # Gloss black relies on crisp softbox reflections for 3D shape
            lit = lit + (spec_map[:, :, None] ** 1.25) * 165.0

        else:  # solid
            col = np.array(hex_to_rgb(spec["hex"]), dtype=np.float32)
            lit = col[None, None, :] * (shade[:, :, None] ** spec["gamma"])
            lit = lit + spec_map[:, :, None] * (spec["spec"] * 115.0)

        out = np.zeros((H, W, 4), dtype=np.uint8)
        out[:, :, :3] = np.clip(lit, 0, 255).astype(np.uint8)
        out[:, :, 3] = alpha_u8
        save_webp_rgba(out, body_dir / f"{fid}.webp", quality=88)


def render_fretboard_layers(model: str, rgb: np.ndarray, masks: Dict[str, np.ndarray], out_dir: Path) -> None:
    """Generate all 4 fretboard wood layers while preserving crisp metallic frets, inlays, and strings."""
    fb = masks["fretboard"]
    fb_dir = out_dir / "fretboard"
    fb_dir.mkdir(parents=True, exist_ok=True)

    alpha_f = blur_float(fb.astype(np.float32), 0.6)
    alpha_u8 = np.clip(alpha_f * 255.0, 0, 255).astype(np.uint8)

    lum = (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]).astype(np.float32)
    # Local smooth background of the dark rosewood fretboard
    lum_blur = blur_float(lum / 255.0, 5.0) * 255.0
    bright_delta = lum - lum_blur

    # Detect horizontal fret rows: rows inside fretboard where >36% of width is bright_delta > 10 AND bright metal
    ys_fb, xs_fb = np.where(fb)
    y0, y1 = int(ys_fb.min()), int(ys_fb.max()) + 1
    x0, x1 = int(xs_fb.min()), int(xs_fb.max()) + 1

    fret_mask = np.zeros((H, W), dtype=np.bool_)
    for y in range(y0, y1):
        row_fb = fb[y]
        n_fb = int(row_fb.sum())
        if n_fb < 15:
            continue
        if int((row_fb & (bright_delta[y] > 10.0) & (lum[y] > 108.0)).sum()) > n_fb * 0.34:
            fret_mask[max(0, y - 1) : min(H, y + 2), :] |= fb[max(0, y - 1) : min(H, y + 2), :]

    # Detect vertical strings inside fretboard: MUST be genuinely bright metallic (lum > 122), never dark rosewood grain!
    lum_h = (np.roll(lum, -2, axis=1) + np.roll(lum, 2, axis=1)) * 0.5
    string_mask = fb & ((lum - lum_h) > 12.0) & (lum > 122.0)

    # Detect dot inlays: bright blobs inside fretboard NOT on fret lines
    inlay_cand = fb & (bright_delta > 42.0) & (lum > 135.0) & (~dilate_mask(fret_mask, 1))
    inlay_mask = filter_small_ccs(inlay_cand, 12)
    inlay_soft = blur_float(inlay_mask.astype(np.float32), 0.7)

    # Combined metal (frets + strings) preservation factor — strictly bright metallic pixels (>115)
    metal_raw = (fret_mask & (bright_delta > 8.0) & (lum > 112.0)) | string_mask
    metal_soft = np.clip(blur_float(metal_raw.astype(np.float32), 0.4) * 1.10, 0.0, 1.0)

    # Cylindrical fingerboard radius shading across neck width
    cyl_shade = np.ones((H, W), dtype=np.float32)
    for y in range(y0, y1):
        xs_row = np.where(fb[y])[0]
        if len(xs_row) > 4:
            cx = 0.5 * (xs_row[0] + xs_row[-1])
            hw = max(0.5 * (xs_row[-1] - xs_row[0]), 1.0)
            u = (xs_row - cx) / hw  # -1..1
            cyl_shade[y, xs_row] = 0.88 + 0.14 * np.cos(u * math.pi * 0.5)

    grain = make_wood_grain(H, W, seed=303, scale_x=0.45, scale_y=0.025)

    for wid, wspec in FRETBOARD_SPECS.items():
        if wspec.get("keep_stock"):
            out = np.zeros((H, W, 4), dtype=np.uint8)
            out[:, :, :3] = rgb
            out[:, :, 3] = alpha_u8
            save_webp_rgba(out, fb_dir / f"{wid}.webp", quality=90)
            continue

        c_base = np.array(wspec["base"], dtype=np.float32)
        c_grain = np.array(wspec["grain"], dtype=np.float32)
        c_inlay = np.array(wspec["inlay"], dtype=np.float32)

        g_t = np.clip(grain * 0.5 + 0.5, 0.0, 1.0)[:, :, None]
        wood = (c_base[None, None, :] * (1.0 - 0.35 * g_t) + c_grain[None, None, :] * (0.35 * g_t)) * cyl_shade[:, :, None]

        # Blend dot inlays cleanly
        wood = wood * (1.0 - inlay_soft[:, :, None]) + c_inlay[None, None, :] * inlay_soft[:, :, None]

        # Preserve metallic frets & strings on top (bright silver-grey metallic from stock photo)
        # Boost fret metallic contrast slightly on light maple so silver frets read crisply!
        fret_rgb = rgb.astype(np.float32)
        if wspec["dark_inlay"]:
            # Silver frets with subtle dark edge shadow on light maple
            fret_rgb = np.clip(fret_rgb * 0.88 + 20.0, 0, 255)
        final = wood * (1.0 - metal_soft[:, :, None]) + fret_rgb * metal_soft[:, :, None]

        out = np.zeros((H, W, 4), dtype=np.uint8)
        out[:, :, :3] = np.clip(final, 0, 255).astype(np.uint8)
        out[:, :, 3] = alpha_u8
        save_webp_rgba(out, fb_dir / f"{wid}.webp", quality=90)


def recolor_plastic_region(
    rgb: np.ndarray,
    mask: np.ndarray,
    hex_color: str,
    preserve_dark_poles: bool = True,
) -> np.ndarray:
    """Recolor a plastic/cover region (pickups, knobs, switch) preserving 3D shading & dark pole pieces."""
    alpha_f = blur_float(mask.astype(np.float32), 0.6)
    alpha_u8 = np.clip(alpha_f * 255.0, 0, 255).astype(np.uint8)

    lum = (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]).astype(np.float32)
    vals = lum[mask]
    l_hi = float(np.percentile(vals, 88)) if len(vals) > 0 else 235.0
    l_lo = float(np.percentile(vals, 15)) if len(vals) > 0 else 80.0

    # Normalize luminance into 3D shading [0.55 .. 1.05]
    if l_hi < 140.0:
        # Stock part is dark (e.g., Tele Deluxe black knobs or Tele bridge pickup)
        shade = np.clip((lum - l_lo * 0.6) / max(l_hi - l_lo * 0.6, 40.0), 0.35, 1.05)
        shade = 0.55 + 0.50 * shade
    else:
        shade = np.clip(lum / max(l_hi, 1.0), 0.42, 1.05)

    target = np.array(hex_to_rgb(hex_color), dtype=np.float32)
    is_black = target.mean() < 55.0
    is_gold = hex_color.upper() == "#D8B35B"

    spec = np.clip((lum - l_hi * 0.96) / 18.0, 0.0, 1.0)
    if is_black:
        lit = target[None, None, :] * (shade[:, :, None] ** 1.3) + spec[:, :, None] * 95.0
    elif is_gold:
        lit = target[None, None, :] * (shade[:, :, None] ** 1.25) + spec[:, :, None] * 115.0
    else:
        lit = target[None, None, :] * (shade[:, :, None] ** 1.08) + spec[:, :, None] * 40.0

    if preserve_dark_poles and l_hi > 150.0:
        # Preserve metallic pole pieces, screw holes, and dark outline shadows (lum < 145)
        pole_w = np.clip((152.0 - lum) / 42.0, 0.0, 1.0)[:, :, None]
        lit = lit * (1.0 - pole_w) + rgb.astype(np.float32) * pole_w

    out = np.zeros((H, W, 4), dtype=np.uint8)
    out[:, :, :3] = np.clip(lit, 0, 255).astype(np.uint8)
    out[:, :, 3] = alpha_u8
    return out


def render_hardware_layers(rgb: np.ndarray, masks: Dict[str, np.ndarray], out_dir: Path) -> None:
    """Generate chrome, gold, and black hardware layers."""
    hw = masks["hardware"]
    hw_dir = out_dir / "hardware"
    hw_dir.mkdir(parents=True, exist_ok=True)

    alpha_f = blur_float(hw.astype(np.float32), 0.5)
    alpha_u8 = np.clip(alpha_f * 255.0, 0, 255).astype(np.uint8)
    lum = (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]).astype(np.float32)
    ln = np.clip(lum / 255.0, 0.0, 1.0)

    # Chrome (original studio metal)
    chrome = np.zeros((H, W, 4), dtype=np.uint8)
    chrome[:, :, :3] = rgb
    chrome[:, :, 3] = alpha_u8
    save_webp_rgba(chrome, hw_dir / "chrome.webp", quality=90)

    # Gold (24k metallic tone mapping: dark bronze shadows -> warm gold midtones -> crisp champagne highlights)
    gold_rgb = np.zeros((H, W, 3), dtype=np.float32)
    gold_rgb[:, :, 0] = np.clip(ln * 250.0 + (ln ** 3) * 45.0, 0, 255)
    gold_rgb[:, :, 1] = np.clip((ln ** 1.12) * 208.0 + (ln ** 4) * 52.0, 0, 255)
    gold_rgb[:, :, 2] = np.clip((ln ** 1.65) * 112.0 + (ln ** 5) * 115.0, 0, 255)
    gold = np.zeros((H, W, 4), dtype=np.uint8)
    gold[:, :, :3] = gold_rgb.astype(np.uint8)
    gold[:, :, 3] = alpha_u8
    save_webp_rgba(gold, hw_dir / "gold.webp", quality=90)

    # Black chrome (deep stealth metallic preserving sharp speculars)
    blk_val = np.clip((ln ** 1.75) * 85.0 + (ln ** 6) * 145.0, 8, 230)
    blk = np.zeros((H, W, 4), dtype=np.uint8)
    blk[:, :, 0] = blk_val.astype(np.uint8)
    blk[:, :, 1] = np.clip(blk_val * 1.02, 0, 255).astype(np.uint8)
    blk[:, :, 2] = np.clip(blk_val * 1.06, 0, 255).astype(np.uint8)
    blk[:, :, 3] = alpha_u8
    save_webp_rgba(blk, hw_dir / "black.webp", quality=90)


def render_model_layers(model: str) -> Dict[str, Any]:
    """Build and save all pixel-aligned stage layers for one guitar model."""
    rgb = load_asset_rgb(f"{model}.jpg")
    masks = build_model_masks(model)
    out_dir = LAYERS_DIR / model
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Body finishes (12) + custom-hex mask & shading
    render_body_layers(model, rgb, masks, out_dir)

    # 2. Fretboards (4)
    render_fretboard_layers(model, rgb, masks, out_dir)

    # 3. Pickguard mask & bevel/screw shading overlay
    pg = masks["pickguard"]
    pg_alpha = np.clip(blur_float(pg.astype(np.float32), 0.7) * 255.0, 0, 255).astype(np.uint8)
    pg_mask_rgba = np.zeros((H, W, 4), dtype=np.uint8)
    pg_mask_rgba[:, :, :3] = 255
    pg_mask_rgba[:, :, 3] = pg_alpha
    save_png_rgba(pg_mask_rgba, out_dir / "pickguard-mask.png")

    # Pickguard shading overlay: subtle edge bevel + mounting screw heads + soft shadow near neck/pickups
    lum = (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]).astype(np.float32)
    pg_ref = float(np.percentile(lum[pg], 75)) if pg.any() else 238.0
    # Dark features on the white stock pickguard (screws, bevel line, pickup/knob drop shadows)
    dark_diff = np.clip((pg_ref - lum) / max(pg_ref, 1.0), 0.0, 1.0)
    # Exclude strings (handled in strings-top.webp)
    screws_and_shadows = np.clip((dark_diff - 0.05) * 1.65, 0.0, 0.78) * pg * (~dilate_mask(masks["strings_pg"], 1))
    pg_sh_rgba = np.zeros((H, W, 4), dtype=np.uint8)
    pg_sh_rgba[:, :, :3] = 18  # Subtle dark shadow/screw tone
    pg_sh_rgba[:, :, 3] = np.clip(screws_and_shadows * 255.0, 0, 255).astype(np.uint8)
    save_webp_rgba(pg_sh_rgba, out_dir / "pickguard-shading.webp", quality=88)

    # 4. Hardware (3 finishes)
    render_hardware_layers(rgb, masks, out_dir)

    # 5. Pickups, Knobs, Switch (8 plastic colors each)
    for part_name, mask_key, preserve_poles in [
        ("pickups", "pickups", True),
        ("knobs", "knobs", True),
        ("switch", "switch", False),
    ]:
        pdir = out_dir / part_name
        pdir.mkdir(parents=True, exist_ok=True)
        for sw_id, sw_hex in PLASTIC_SWATCHES.items():
            arr = recolor_plastic_region(rgb, masks[mask_key], sw_hex, preserve_dark_poles=preserve_poles)
            save_webp_rgba(arr, pdir / f"{sw_id}.webp", quality=90)

    # 6. Strings-top layer (strings over pickguard + pickups so strings ALWAYS sit on top!)
    # Synthesize 6 crisp, continuous anti-aliased metallic strings across the pickguard & pickup zone
    # for ALL 6 models (Strat & Tele) so all 6 strings align cleanly to every bridge saddle over both
    # light and dark pickguards without ever breaking into dashes or losing the 3 treble strings.
    st_rgba = np.zeros((H, W, 4), dtype=np.uint8)
    fb_ys = np.where(masks["fretboard"])[0]
    y_start = int(fb_ys.max()) - 1 if len(fb_ys) > 0 else (872 if model.startswith("tele-") else 891)
    y_end = 1138 if (model == "tele-deluxe" or model.startswith("strat-")) else 1132
    valid_zone = masks["pickguard"] | dilate_mask(masks["pickups"], 2)
    if model.startswith("tele-"):
        y_ref_top, y_ref_mid = 852.0, 990.0
        x_top = [346.0, 358.3, 371.0, 383.8, 396.3, 409.0]
        x_mid = [344.2, 357.3, 370.8, 384.2, 397.6, 411.0]
    else:
        y_ref_top, y_ref_mid = 867.0, 1027.0
        x_top = [345.0, 358.0, 371.0, 384.0, 397.0, 409.5]
        x_mid = [343.0, 356.5, 370.3, 384.0, 398.0, 411.8]
    radii = [0.95, 0.85, 0.74, 0.62, 0.54, 0.48]
    acc_rgb = np.zeros((H, W, 3), dtype=np.float32)
    acc_a = np.zeros((H, W), dtype=np.float32)
    ys_grid = np.arange(y_start, min(H, y_end), dtype=np.float32)[:, None]
    xs_grid = np.arange(338, 418, dtype=np.float32)[None, :]
    t_y = (ys_grid - y_ref_top) / (y_ref_mid - y_ref_top)
    for s_idx in range(6):
        cx = x_top[s_idx] + (x_mid[s_idx] - x_top[s_idx]) * t_y
        rad = radii[s_idx]
        # Subtle dark drop shadow (+1.3px right) for visibility over white/cream pickguards
        dist_sh = np.abs(xs_grid - (cx + 1.3))
        sh_cov = np.clip(1.0 - np.maximum(0.0, dist_sh - rad * 0.4) / (rad + 0.9), 0.0, 1.0)
        sh_a = sh_cov * 0.36
        # Dark metallic edge + bright steel core for visibility over both black & white guards
        dist_c = np.abs(xs_grid - cx)
        edge_cov = np.clip(1.0 - np.maximum(0.0, dist_c - rad * 0.55) / (rad * 0.85 + 0.55), 0.0, 1.0)
        core_cov = np.clip(1.0 - dist_c / (rad * 0.75 + 0.35), 0.0, 1.0)
        sl_a = acc_a[y_start:min(H, y_end), 338:418]
        sl_rgb = acc_rgb[y_start:min(H, y_end), 338:418]
        sl_rgb[:] = sl_rgb * (1.0 - sh_a[:, :, None]) + np.array([18.0, 20.0, 24.0]) * sh_a[:, :, None]
        sl_a[:] = np.clip(sl_a + sh_a * (1.0 - sl_a), 0.0, 1.0)
        str_a = edge_cov * 0.92
        tone = 155.0 + 82.0 * core_cov  # 155 steel rim -> 237 bright highlight
        str_col = np.stack([tone * 0.98, tone * 0.99, np.minimum(255.0, tone * 1.02)], axis=2)
        sl_rgb[:] = sl_rgb * (1.0 - str_a[:, :, None]) + str_col * str_a[:, :, None]
        sl_a[:] = np.clip(sl_a + str_a * (1.0 - sl_a), 0.0, 1.0)

    acc_a *= valid_zone.astype(np.float32)
    st_rgba[:, :, :3] = np.clip(acc_rgb, 0, 255).astype(np.uint8)
    st_rgba[:, :, 3] = np.clip(acc_a * 255.0, 0, 255).astype(np.uint8)
    save_webp_rgba(st_rgba, out_dir / "strings-top.webp", quality=92)

    # Compute exact pickguard bounding box (outer silhouette) for manifest
    pg_outer = masks["pg_outer"]
    ys, xs = np.where(pg_outer)
    pg_box = {
        "x": int(xs.min()),
        "y": int(ys.min()),
        "width": int(xs.max() - xs.min() + 1),
        "height": int(ys.max() - ys.min() + 1),
    }

    return {
        "model": model,
        "width": W,
        "height": H,
        "baseImage": f"/assets/{model}.jpg",
        "bodyMask": f"/layers/{model}/body-mask.png",
        "bodyShading": f"/layers/{model}/body-shading.webp",
        "pickguardMask": f"/layers/{model}/pickguard-mask.png",
        "pickguardShading": f"/layers/{model}/pickguard-shading.webp",
        "stringsTop": f"/layers/{model}/strings-top.webp",
        "pickguardBox": pg_box,
        "bodyFinishes": {fid: f"/layers/{model}/body/{fid}.webp" for fid in BODY_FINISH_SPECS},
        "fretboards": {wid: f"/layers/{model}/fretboard/{wid}.webp" for wid in FRETBOARD_SPECS},
        "hardware": {hid: f"/layers/{model}/hardware/{hid}.webp" for hid in HARDWARE_FINISHES},
        "pickups": {sid: f"/layers/{model}/pickups/{sid}.webp" for sid in PLASTIC_SWATCHES},
        "knobs": {sid: f"/layers/{model}/knobs/{sid}.webp" for sid in PLASTIC_SWATCHES},
        "switch": {sid: f"/layers/{model}/switch/{sid}.webp" for sid in PLASTIC_SWATCHES},
    }


def save_mask_verification() -> None:
    cw, ch = 480, 664
    sheet = Image.new("RGB", (cw * 3, ch * 2), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    colors = {
        "body": (240, 60, 60, 110),
        "pickguard": (40, 200, 80, 130),
        "fretboard": (50, 90, 240, 110),
        "pickups": (255, 190, 0, 175),
        "knobs": (230, 40, 230, 185),
        "switch": (0, 220, 220, 200),
        "hardware": (100, 100, 120, 120),
    }
    for idx, m in enumerate(MODELS):
        masks = build_model_masks(m)
        im = Image.open(ASSETS_DIR / f"{m}.jpg").convert("RGBA")
        for k, col in colors.items():
            ov = np.zeros((H, W, 4), dtype=np.uint8)
            ov[masks[k]] = col
            im = Image.alpha_composite(im, Image.fromarray(ov))
        crop = im.convert("RGB").crop((140, 680, 620, 1344))
        r, c = divmod(idx, 3)
        sheet.paste(crop, (c * cw, r * ch))
        draw.text((c * cw + 10, r * ch + 10), f"{m} (pg={masks['pickguard'].sum()} px)", fill=(0, 0, 0))
    sheet.save("/tmp/verify_all6_masks.png")
    print("Saved /tmp/verify_all6_masks.png")


def run_stage_layers() -> Dict[str, Any]:
    t0 = time.time()
    manifest: Dict[str, Any] = {
        "version": 1,
        "stageWidth": W,
        "stageHeight": H,
        "models": {},
    }
    for m in MODELS:
        tm = time.time()
        manifest["models"][m] = render_model_layers(m)
        print(f"  [layers] {m:14s} done in {time.time() - tm:.1f}s")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = DATA_DIR / "stage-layers.json"
    if manifest_path.exists():
        try:
            with open(manifest_path) as f:
                existing = json.load(f)
            if "pickguardTemplates" in existing:
                manifest["pickguardTemplates"] = existing["pickguardTemplates"]
        except Exception:
            pass
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"All 6 model layer stacks built in {time.time() - t0:.1f}s -> public/data/stage-layers.json")
    return manifest


# ---------------------------------------------------------------------------
# Stage 3: Pre-process ALL 810 Real Pickguard Photos into Aligned Overlays
# ---------------------------------------------------------------------------


def _inpaint_holes_nearest(rgb: np.ndarray, valid: np.ndarray, target: np.ndarray) -> np.ndarray:
    """
    Smooth 2D isotropic multi-scale harmonic inpainting for pixels in `target & ~valid`.
    Eliminates 1D directional barcode streaks and hard vertical seams while running in ~3ms.
    """
    need = target & (~valid)
    if not need.any() or not valid.any():
        return rgb.copy()

    h, w = rgb.shape[:2]
    # Step 1: Multi-scale isotropic Gaussian/box pyramid push-pull initialization
    # Gives an instant, smooth 2D harmonic fill across holes of any size.
    f_rgb = rgb.astype(np.float32)
    f_w = valid.astype(np.float32)

    pyr_rgb = [f_rgb * f_w[:, :, None]]
    pyr_w = [f_w]
    ch, cw = h, w
    while min(ch, cw) > 8:
        nh, nw = max(4, (ch + 1) // 2), max(4, (cw + 1) // 2)
        pr = pyr_rgb[-1]
        pw = pyr_w[-1]
        # Pad if odd
        if ch % 2 == 1:
            pr = np.concatenate([pr, pr[-1:, :, :]], axis=0)
            pw = np.concatenate([pw, pw[-1:, :]], axis=0)
        if cw % 2 == 1:
            pr = np.concatenate([pr, pr[:, -1:, :]], axis=1)
            pw = np.concatenate([pw, pw[:, -1:]], axis=1)
        pr_ds = pr[0::2, 0::2] + pr[1::2, 0::2] + pr[0::2, 1::2] + pr[1::2, 1::2]
        pw_ds = pw[0::2, 0::2] + pw[1::2, 0::2] + pw[0::2, 1::2] + pw[1::2, 1::2]
        pyr_rgb.append(pr_ds)
        pyr_w.append(pw_ds)
        ch, cw = nh, nw

    # Coarsest level: normalize by weight, fill any zero-weight pixels with global valid median
    med = np.median(f_rgb[valid], axis=0).astype(np.float32)
    cur_w = pyr_w[-1]
    cur_rgb = np.where(cur_w[:, :, None] > 1e-4, pyr_rgb[-1] / np.maximum(cur_w[:, :, None], 1e-4), med[None, None, :])

    # Pull back up the pyramid with bilinear upsampling
    for lvl in range(len(pyr_rgb) - 2, -1, -1):
        th_l, tw_l = pyr_w[lvl].shape
        up = np.zeros((th_l, tw_l, 3), dtype=np.float32)
        for c in range(3):
            up[:, :, c] = np.array(
                Image.fromarray(np.clip(cur_rgb[:, :, c], 0, 255).astype(np.uint8), mode="L").resize(
                    (tw_l, th_l), Image.BILINEAR
                ),
                dtype=np.float32,
            )
        w_l = pyr_w[lvl]
        has_l = w_l > 1e-4
        cur_rgb = np.where(has_l[:, :, None], pyr_rgb[lvl] / np.maximum(w_l[:, :, None], 1e-4), up)

    # Step 2: 24 iterations of isotropic 8-neighbor Jacobi harmonic relaxation inside `need`
    out = np.where(valid[:, :, None], f_rgb, cur_rgb)
    # Pad by 1 pixel for fast vectorized 8-neighbor stencil
    for _ in range(24):
        p = np.pad(out, ((1, 1), (1, 1), (0, 0)), mode="edge")
        avg = (
            0.20 * (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:])
            + 0.05 * (p[:-2, :-2] + p[:-2, 2:] + p[2:, :-2] + p[2:, 2:])
        )
        out = np.where(need[:, :, None], avg, out)

    return np.clip(out, 0, 255).astype(np.uint8)


def _rgb_grad(rgb: np.ndarray) -> np.ndarray:
    """Fast max-channel RGB edge magnitude."""
    f = rgb.astype(np.float32)
    gx = np.abs(np.diff(f, axis=1, prepend=f[:, :1, :])).max(axis=2)
    gy = np.abs(np.diff(f, axis=0, prepend=f[:1, :, :])).max(axis=2)
    return np.maximum(gx, gy)


def _extract_material_texture(
    rgb: np.ndarray,
    valid_mask: np.ndarray,
    tmpl_alpha_u8: np.ndarray,
    name: str = "",
) -> np.ndarray:
    """
    Build a clean, artifact-free pickguard material fill of shape (th, tw, 3)
    from `rgb[valid_mask]`, preserving genuine pearloid/tortoise/sparkle pattern
    when present or rendering realistic subtle ply sheen for solid materials.
    """
    th, tw = tmpl_alpha_u8.shape
    name_l = name.lower()
    is_patterned_name = any(
        k in name_l
        for k in [
            "pearl", "tort", "sparkle", "glitter", "abalone", "paisley",
            "wood", "floral", "camo", "leopard", "check", "stripe", "leather",
            "burl", "marble", "anodized", "brushed", "relic", "aged pearl",
        ]
    )
    ys, xs = np.where(valid_mask)
    if len(ys) < 40:
        # Fallback: sample central 30% excluding pure white/black extremes
        h, w = rgb.shape[:2]
        cy0, cy1 = int(h * 0.35), int(h * 0.65)
        cx0, cx1 = int(w * 0.35), int(w * 0.65)
        patch = rgb[cy0:cy1, cx0:cx1]
        med = np.median(patch.reshape(-1, 3), axis=0).astype(np.float32)
        return np.broadcast_to(np.clip(med, 0, 255).astype(np.uint8), (th, tw, 3)).copy()

    vals = rgb[valid_mask].astype(np.float32)
    # For solid light-colored OEM guards (White/Parchment/Mint/Cream/Eggshell) in plastic bags,
    # sample the 75th percentile brightness (avoids dark grey bag shadows) while staying authentic.
    is_light_solid = (not is_patterned_name) and any(
        k in name_l for k in ["white", "parchment", "cream", "mint", "eggshell", "ivory", "vintage"]
    )
    if is_light_solid:
        # Reject dark grey/shadow pixels inside valid_mask before taking median
        lum_v = vals.mean(axis=1)
        bright_vals = vals[lum_v >= np.percentile(lum_v, 55)]
        med = np.median(bright_vals, axis=0) if len(bright_vals) > 20 else np.median(vals, axis=0)
    else:
        med = np.median(vals, axis=0)
    std_all = float(np.std(vals))

    # Find largest clean rectangular interior patch inside valid_mask
    core = erode_mask(valid_mask, 4)
    if core.sum() < 40:
        core = valid_mask
    cys, cxs = np.where(core)
    cy_med = int(np.median(cys))
    cx_med = int(np.median(cxs))

    best_patch = None
    best_area = 0
    h, w = rgb.shape[:2]
    for half in (48, 36, 28, 20, 14):
        y0, y1 = max(0, cy_med - half), min(h, cy_med + half)
        x0, x1 = max(0, cx_med - half), min(w, cx_med + half)
        sub_m = valid_mask[y0:y1, x0:x1]
        if sub_m.size > 0 and float(sub_m.mean()) > 0.90:
            best_patch = rgb[y0:y1, x0:x1]
            best_area = sub_m.size
            break

    # Only tile when the material is genuinely patterned (tortoise, pearloid, sparkle, etc.)
    if is_patterned_name and best_patch is not None and std_all >= 12.0 and best_area >= 400:
        p00 = best_patch
        p01 = best_patch[:, ::-1, :]
        p10 = best_patch[::-1, :, :]
        p11 = best_patch[::-1, ::-1, :]
        tile = np.concatenate(
            [np.concatenate([p00, p01], axis=1), np.concatenate([p10, p11], axis=1)],
            axis=0,
        )
        rep_y = (th // tile.shape[0]) + 2
        rep_x = (tw // tile.shape[1]) + 2
        tiled = np.tile(tile, (rep_y, rep_x, 1))[:th, :tw, :]
        return tiled

    # Solid OEM material (White, Parchment, Aged White, Mint Green, Cream, Gold, Black):
    # Clean studio-lit tone + subtle directional sheen + micro-grain (zero plastic bag glare!)
    out = np.zeros((th, tw, 3), dtype=np.float32)
    out[:, :, :] = med[None, None, :]
    yy, xx = np.mgrid[0:th, 0:tw].astype(np.float32)
    sheen = 1.0 + 0.022 * ((0.5 - xx / max(tw, 1)) + (0.5 - yy / max(th, 1)))
    rng = np.random.default_rng(int(med.sum()) % 10000)
    micro = rng.normal(0.0, 1.0, (th, tw, 1)).astype(np.float32)
    out = out * sheen[:, :, None] + micro
    return np.clip(out, 0, 255).astype(np.uint8)


def _detect_fender_header_card(rgb: np.ndarray) -> np.ndarray:
    """Detect red-and-white Fender retail blister-pack header card in top-left."""
    h, w, _ = rgb.shape
    Y, X = np.ogrid[:h, :w]
    rf = rgb[:, :, 0].astype(np.float32)
    gf = rgb[:, :, 1].astype(np.float32)
    bf = rgb[:, :, 2].astype(np.float32)
    in_zone = (Y < int(h * 0.48)) & (X < int(w * 0.65))
    is_red = in_zone & (rf > 125.0) & ((rf - gf) > 32.0) & ((rf - bf) > 32.0)
    if int(is_red.sum()) < 35:
        return np.zeros((h, w), dtype=np.bool_)
    rys, rxs = np.where(is_red)
    # Expand bounding box to cover the white cardboard header strip behind the red logo
    hy0 = 0
    hy1 = min(h, int(rys.max()) + max(10, int(h * 0.06)))
    hx0 = 0
    hx1 = min(w, int(rxs.max()) + max(14, int(w * 0.08)))
    mask = np.zeros((h, w), dtype=np.bool_)
    mask[hy0:hy1, hx0:hx1] = True
    return mask


def _segment_pickguard_candidates(
    rgb: np.ndarray,
    alpha_in: Optional[np.ndarray],
    brand: str,
    tmpl_key: str = "strat",
    name: str = "",
    pg_id: str = "",
    aux_masks: Optional[Dict[str, Any]] = None,
) -> List[Tuple[str, np.ndarray, np.ndarray, float]]:
    """
    Generate candidate (strategy_name, fg_raw, fg_solid, iou_bonus) foreground masks.
    The caller scores every candidate against the canonical template across all
    orientations + flips and picks the highest-IoU silhouette.
    """
    h, w, _ = rgb.shape
    cands: List[Tuple[str, np.ndarray, np.ndarray, float]] = []

    def _add(sname: str, fg_raw: np.ndarray, bonus: float = 0.0, fill: bool = True) -> None:
        fg_c = keep_largest_cc(fg_raw, min_size=180)
        ratio = float(fg_c.mean())
        if not (0.04 <= ratio <= 0.92):
            return
        fg_s = fill_holes(fg_c) if fill else fg_c
        if 0.05 <= float(fg_s.mean()) <= 0.94:
            cands.append((sname, fg_c, fg_s, bonus))

    # 0. Real alpha transparency in source image
    if alpha_in is not None and float((alpha_in < 128).mean()) > 0.08:
        fg = keep_largest_cc(alpha_in >= 128, min_size=100)
        if float(fg.mean()) > 0.05:
            cands.append(("src_alpha", fg, fill_holes(fg), 0.06))
            return cands

    # Border statistics (6px strip around all 4 edges)
    b_top = rgb[:6, :, :].reshape(-1, 3)
    b_bot = rgb[-6:, :, :].reshape(-1, 3)
    b_lft = rgb[:, :6, :].reshape(-1, 3)
    b_rgt = rgb[:, -6:, :].reshape(-1, 3)
    borders = np.concatenate([b_top, b_bot, b_lft, b_rgt], axis=0).astype(np.float32)
    bg_med = np.median(borders, axis=0)
    bg_std = float(np.std(borders))

    rf = rgb[:, :, 0].astype(np.float32)
    gf = rgb[:, :, 1].astype(np.float32)
    bf = rgb[:, :, 2].astype(np.float32)
    lum = (rf + gf + bf) / 3.0
    chroma = np.maximum(np.maximum(rf, gf), bf) - np.minimum(np.minimum(rf, gf), bf)
    dist_bg = np.sqrt((rf - bg_med[0]) ** 2 + (gf - bg_med[1]) ** 2 + (bf - bg_med[2]) ** 2)
    grad = _rgb_grad(rgb)

    # 1. Axetreme Creations shared Photoshop mockup templates (exact pixel-variance masks!)
    if brand == "Axetreme Creations" and aux_masks:
        if tmpl_key == "strat" and "axetreme_strat" in aux_masks:
            if np.allclose(bg_med, [78, 73, 71], atol=12) or pg_id == "axetreme-creations-wc-99968":
                m_raw = np.array(
                    Image.fromarray(aux_masks["axetreme_strat"]["raw"], mode="L").resize((w, h), Image.NEAREST)
                ) > 127
                m_sol = np.array(
                    Image.fromarray(aux_masks["axetreme_strat"]["solid"], mode="L").resize((w, h), Image.NEAREST)
                ) > 127
                cands.append(("axetreme_psd_strat", m_raw, m_sol, 0.25))
                return cands
        if tmpl_key == "tele-ss" and "axetreme_tele" in aux_masks:
            if np.allclose(bg_med, [193, 145, 84], atol=14):
                m_raw = np.array(
                    Image.fromarray(aux_masks["axetreme_tele"]["raw"], mode="L").resize((w, h), Image.NEAREST)
                ) > 127
                m_sol = np.array(
                    Image.fromarray(aux_masks["axetreme_tele"]["solid"], mode="L").resize((w, h), Image.NEAREST)
                ) > 127
                cands.append(("axetreme_psd_tele", m_raw, m_sol, 0.25))
                return cands

    # 1b. Carmedon shared wood-table Photoshop mockup templates (exact pixel-variance masks!)
    if brand == "Carmedon" and aux_masks:
        carm_key = f"carmedon_{tmpl_key}_{w}x{h}"
        if carm_key in aux_masks:
            m_raw = aux_masks[carm_key]["raw"] > 127
            m_sol = aux_masks[carm_key]["solid"] > 127
            cands.append((f"carm_psd_{w}x{h}", m_raw, m_sol, 0.30))
            return cands

    if brand == "Carmedon":
        # Wood table planks: warm brown (R > G > B). NEVER strip ~is_wood from the interior!
        is_wood = (
            (rf > gf + 2.0)
            & (gf > bf + 2.0)
            & ((rf - bf) >= 12.0)
            & ((rf - bf) <= 85.0)
            & (lum < 215.0)
            & (chroma < 88.0)
        )
        # Candidate 1: Edge-guarded tight flood (stops cleanly at crisp bevel of black/dark guards!)
        bg1 = _np_border_flood(((dist_bg < 28.0) | is_wood) & (grad < 16.0), max_iters=160)
        _add("carm_edge_tight", ~bg1, bonus=0.03)
        # Candidate 2: Edge-guarded medium flood
        bg2 = _np_border_flood(((dist_bg < 38.0) | is_wood) & (grad < 24.0), max_iters=160)
        _add("carm_edge_med", ~bg2, bonus=0.02)
        # Candidate 3: Classic border-connected wood + tighter dist (no edge barrier)
        bg3 = _np_border_flood((dist_bg < 36.0) | is_wood, max_iters=160)
        _add("carm_classic", ~bg3, bonus=0.0)
        # Candidate 4: Pure color-distance without is_wood (for brown/tortoise/wood guards on dark table)
        bg4 = _np_border_flood((dist_bg < 26.0) & (grad < 14.0), max_iters=160)
        _add("carm_nowood", ~bg4, bonus=0.01)
        return cands

    if brand == "Fender":
        header_mask = _detect_fender_header_card(rgb)
        is_green_bg = (gf > rf + 16.0) & (gf > bf + 16.0) & (gf > 60.0)
        has_green_border = float(is_green_bg[:8, :].mean() + is_green_bg[-8:, :].mean()) > 0.08
        is_pure_white_bg = float(bg_med.min()) > 238.0 and bg_std < 18.0
        if has_green_border:
            # Explicit green-screen chroma key (Silver Sparkle Hybrid Glass/Glitter & Laminated Rosewood)
            bg_gr = _np_border_flood((dist_bg < 48.0) | is_green_bg, max_iters=160)
            fg_gr = (~bg_gr) & (~dilate_mask(is_green_bg, 2))
            _add("fender_greenscreen", fg_gr, bonus=0.10)
        if is_pure_white_bg:
            # W1: Strict near-white border flood (preserves white/parchment/mint/eggshell guards!)
            bg_w1 = _np_border_flood((dist_bg < 7.0) & (lum > 246.0), max_iters=160)
            _add("fender_white_strict", ~bg_w1, bonus=0.04)
            # W2: Edge-closed contour for white-on-white guards with faint bevels
            edges = (grad > 4.5) | (dist_bg > 6.5)
            closed = erode_mask(fill_holes(dilate_mask(edges, 2)), 2)
            _add("fender_white_edge", closed, bonus=0.03)
            # W3: Medium white flood + light shadow strip (for darker guards with soft shadow on white)
            bg_w3 = _np_border_flood((dist_bg < 22.0) | ((chroma < 14.0) & (lum > 205.0) & (grad < 16.0)), max_iters=160)
            _add("fender_white_med", ~bg_w3, bonus=0.02)
        else:
            # Colored or grey studio backdrop
            bg_f1 = _np_border_flood(((dist_bg < 16.0) & (grad < 10.0)) | header_mask | is_green_bg, max_iters=160)
            _add("fender_bag_edge", (~bg_f1) & (~header_mask) & (~is_green_bg), bonus=0.03)
            bg_f2 = _np_border_flood((dist_bg < 28.0) | header_mask | is_green_bg, max_iters=160)
            _add("fender_border_med", (~bg_f2) & (~header_mask) & (~is_green_bg), bonus=0.02)
            edges = (grad > 9.0) & (~header_mask) & (~is_green_bg)
            closed = erode_mask(fill_holes(dilate_mask(edges, 3)), 3) & (~header_mask)
            _add("fender_edge_closed", closed, bonus=0.01)
            b_lum = borders.mean(axis=1)
            lum_lo = float(np.percentile(b_lum, 5)) - 22.0
            lum_hi = float(np.percentile(b_lum, 95)) + 28.0
            is_grey_bg = (chroma < 20.0) & (lum >= lum_lo) & (lum <= lum_hi)
            thresh = max(36.0, min(58.0, bg_std * 2.0))
            bg_f4 = _np_border_flood((dist_bg < thresh) | header_mask | is_grey_bg | is_green_bg, max_iters=160)
            _add("fender_classic_grey", (~bg_f4) & (~header_mask), bonus=0.0)
        return cands

    if brand == "Decoboom":
        b_chroma = borders.max(axis=1) - borders.min(axis=1)
        med_b_chroma = float(np.median(b_chroma))
        # D0: Radial neutral-grey studio backdrop + cast shadow removal (stops dead at crisp guard bevel/edge!)
        if med_b_chroma < 26.0:
            b_lum = borders.mean(axis=1)
            lum_hi = float(np.percentile(b_lum, 95)) + 36.0
            cy0, cy1 = int(h * 0.35), int(h * 0.65)
            cx0, cx1 = int(w * 0.35), int(w * 0.65)
            center_lum = float(np.median(lum[cy0:cy1, cx0:cx1]))
            # Flood smooth neutral-grey studio backdrop AND darker cast shadows (down to lum=0!)
            # stopping cleanly at the sharp bevel/rim (grad >= 15) or bright white bevel (lum > lum_hi)
            is_smooth_grey_or_shadow = (chroma < 18.0) & (lum <= min(215.0, lum_hi)) & (grad < 15.0)
            bg_d0 = _np_border_flood((dist_bg < 26.0) | is_smooth_grey_or_shadow, max_iters=220)
            _add("deco_radial_shadow", ~dilate_mask(bg_d0, 1), bonus=0.06)

            # D0c: Dark-guard on brighter radial-grey studio backdrop (center_lum < 65):
            # Radial studio light brightens grey backdrop up to lum~185 near guard; flood ALL neutral grey >= 48!
            if center_lum < 75.0:
                is_radial_grey = (chroma < 20.0) & (lum >= 46.0) & (lum <= 195.0)
                bg_d0c = _np_border_flood((dist_bg < 30.0) | is_radial_grey, max_iters=240)
                _add("deco_dark_on_grey", ~dilate_mask(bg_d0c, 2), bonus=0.08)

            # D0b: Slightly stricter gradient stop (for low-contrast matte dark guards on grey backdrop)
            is_smooth_grey_strict = (chroma < 16.0) & (lum <= min(210.0, lum_hi)) & (grad < 11.0)
            bg_d0b = _np_border_flood((dist_bg < 22.0) | is_smooth_grey_strict, max_iters=220)
            _add("deco_radial_strict", ~bg_d0b, bonus=0.05)

        # D1: Pastel / colored studio backdrop + cast shadow removal via chromaticity match
        if med_b_chroma >= 12.0:
            bg_rg = float(bg_med[0] - bg_med[1])
            bg_gb = float(bg_med[1] - bg_med[2])
            chr_diff = np.abs((rf - gf) - bg_rg) + np.abs((gf - bf) - bg_gb)
            is_pastel_or_shadow = (chr_diff < 24.0) & (grad < 15.0) & (dist_bg < 85.0)
            bg_p1 = _np_border_flood((dist_bg < 26.0) | is_pastel_or_shadow, max_iters=220)
            _add("deco_pastel_shadow", ~dilate_mask(bg_p1, 1), bonus=0.06)

        # D2: Edge-guarded border-color flood
        bg_d1 = _np_border_flood((dist_bg < 24.0) & (grad < 14.0), max_iters=180)
        _add("deco_edge_tight", ~bg_d1, bonus=0.02)
        # D3: Medium border-color flood
        bg_d2 = _np_border_flood(dist_bg < 36.0, max_iters=180)
        _add("deco_border_med", ~bg_d2, bonus=0.01)
        # D4: Pure-white backdrop edge-closed contour
        if float(bg_med.min()) > 232.0:
            edges = (grad > 5.0) | (dist_bg > 7.0)
            closed = erode_mask(fill_holes(dilate_mask(edges, 2)), 2)
            _add("deco_white_edge", closed, bonus=0.02)
        return cands

    if brand in ("Quick Guards", "Allparts"):
        # Strip soft neutral-grey drop shadow on pure-white studio backgrounds (Allparts PG-0552/0554/PRiMO, QG Mint)
        if float(bg_med.min()) > 232.0:
            cy0, cy1 = int(h * 0.35), int(h * 0.65)
            cx0, cx1 = int(w * 0.35), int(w * 0.65)
            center_lum = float(np.median(lum[cy0:cy1, cx0:cx1]))
            # Light guards (white/mint/cream/parchment) need higher shadow floor so we don't eat the guard!
            shadow_floor = 195.0 if center_lum > 180.0 else 135.0
            is_drop_shadow = (chroma < 16.0) & (lum > shadow_floor) & (grad < 18.0)
            bg_ns = _np_border_flood((dist_bg < 18.0) | is_drop_shadow, max_iters=180)
            _add("ap_white_noshadow", ~dilate_mask(bg_ns, 1), bonus=0.06)

        bg_q1 = _np_border_flood((dist_bg < 20.0) & (grad < 12.0), max_iters=140)
        _add("qg_edge_tight", ~bg_q1, bonus=0.02)
        thresh = 30.0 if bg_med.mean() > 220 else 28.0
        bg_q2 = _np_border_flood(dist_bg < thresh, max_iters=140)
        _add("qg_classic", ~bg_q2, bonus=0.01)
        if float(bg_med.min()) > 235.0:
            edges = (grad > 5.0) | (dist_bg > 6.5)
            closed = erode_mask(fill_holes(dilate_mask(edges, 2)), 2)
            _add("qg_white_edge", closed, bonus=0.01)
        return cands

    # Axetreme Creations non-template items & any other brand
    bg_o1 = _np_border_flood((dist_bg < 24.0) & (grad < 14.0), max_iters=160)
    _add("other_edge", ~bg_o1, bonus=0.02)
    bg_o2 = _np_border_flood(dist_bg < 32.0, max_iters=160)
    _add("other_border", ~bg_o2, bonus=0.01)
    if float(bg_med.min()) > 232.0:
        edges = (grad > 5.0) | (dist_bg > 6.5)
        closed = erode_mask(fill_holes(dilate_mask(edges, 2)), 2)
        _add("other_white_edge", closed, bonus=0.02)
    # Targeted mounted-guitar cutout helpers for Axetreme special replicas:
    if brand == "Axetreme Creations":
        # Alligator (grey monochrome guitar, white/green/brass pickguard)
        if pg_id == "axetreme-creations-wc-5069":
            fg_al = (lum > 185.0) | (chroma > 28.0)
            _add("axe_alligator", fg_al, bonus=0.05)
        # Saville Theatre (red guitar body, white/psychedelic pickguard)
        elif pg_id == "axetreme-creations-wc-5179":
            is_red_body = (rf > 110.0) & ((rf - gf) > 45.0) & ((rf - bf) > 45.0)
            bg_sv = _np_border_flood((dist_bg < 40.0) | is_red_body | (lum < 75.0), max_iters=160)
            _add("axe_saville", ~bg_sv, bonus=0.05)
    return cands


def _segment_pickguard_fg(rgb: np.ndarray, alpha_in: Optional[np.ndarray], brand: str) -> Tuple[np.ndarray, bool]:
    """Backwards-compatible wrapper returning the first candidate mask (used by audit scripts)."""
    cands = _segment_pickguard_candidates(rgb, alpha_in, brand)
    if cands:
        return cands[0][1], True
    return np.ones(rgb.shape[:2], dtype=np.bool_), False


def _fit_mask_to_template_iou(fg_rot: np.ndarray, tmpl_small: np.ndarray) -> Tuple[float, Tuple[int, int, int, int]]:
    """Compute IoU between bbox-cropped `fg_rot` (resized to template small size) and `tmpl_small`."""
    ys, xs = np.where(fg_rot)
    if len(ys) < 30:
        return 0.0, (0, 0, 1, 1)
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    crop = fg_rot[y0:y1, x0:x1]
    th, tw = tmpl_small.shape
    # Preserve aspect ratio check — penalize wildly wrong aspect ratios
    src_ar = (x1 - x0) / max(y1 - y0, 1)
    dst_ar = tw / max(th, 1)
    ar_pen = min(src_ar / dst_ar, dst_ar / src_ar)
    if ar_pen < 0.55:
        return 0.0, (x0, y0, x1, y1)
    resized = np.array(
        Image.fromarray((crop.astype(np.uint8) * 255), mode="L").resize((tw, th), Image.NEAREST)
    ) > 127
    inter = int((resized & tmpl_small).sum())
    union = int((resized | tmpl_small).sum())
    iou = (inter / max(union, 1)) * (0.7 + 0.3 * ar_pen)
    return float(iou), (x0, y0, x1, y1)


def _search_best_alignment(
    fg_solid: np.ndarray,
    tmpl_outer_small: np.ndarray,
    coarse_angles: List[int],
    allow_flip: bool = True,
    force_flip: bool = False,
    fine_refine: bool = True,
) -> Tuple[float, float, bool, Tuple[int, int, int, int]]:
    """
    Search rotations + optional horizontal flip against `tmpl_outer_small` (64px tall).
    Downscales `fg_solid` to max 160px for 16x faster rotation search, then computes
    the exact full-res rotated bbox for the winning orientation.
    Returns (best_iou, best_angle, use_hflip, best_bbox).
    """
    fh, fw = fg_solid.shape
    scale = min(1.0, 160.0 / max(fh, fw))
    sw, sh = max(24, int(round(fw * scale))), max(24, int(round(fh * scale)))
    fg_im_full = Image.fromarray((fg_solid.astype(np.uint8) * 255), mode="L")
    fg_im_orig = fg_im_full.resize((sw, sh), Image.NEAREST) if scale < 1.0 else fg_im_full
    fg_im_flip = fg_im_orig.transpose(Image.FLIP_LEFT_RIGHT)

    def _eval_im(im_mask: Image.Image) -> Tuple[float, float]:
        b_iou = 0.0
        b_ang = 0.0
        for ang in coarse_angles:
            rot_fg = np.array(im_mask.rotate(ang, expand=True, resample=Image.NEAREST)) > 127
            iou, _ = _fit_mask_to_template_iou(rot_fg, tmpl_outer_small)
            if iou > b_iou:
                b_iou = iou
                b_ang = float(ang)
        if fine_refine and b_iou > 0.35:
            base_a = int(round(b_ang))
            for ang in range(base_a - 4, base_a + 5):
                rot_fg = np.array(im_mask.rotate(ang, expand=True, resample=Image.NEAREST)) > 127
                iou, _ = _fit_mask_to_template_iou(rot_fg, tmpl_outer_small)
                if iou > b_iou:
                    b_iou = iou
                    b_ang = float(ang)
        return b_iou, b_ang

    def _exact_bbox(use_flip: bool, ang: float) -> Tuple[int, int, int, int]:
        im_f = fg_im_full.transpose(Image.FLIP_LEFT_RIGHT) if use_flip else fg_im_full
        rot_fg = np.array(im_f.rotate(ang, expand=True, resample=Image.NEAREST)) > 127
        ys, xs = np.where(rot_fg)
        if len(ys) < 10:
            return (0, 0, rot_fg.shape[1], rot_fg.shape[0])
        return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)

    if force_flip:
        fiou, fang = _eval_im(fg_im_flip)
        return fiou, fang, True, _exact_bbox(True, fang)

    niou, nang = _eval_im(fg_im_orig)
    if not allow_flip:
        return niou, nang, False, _exact_bbox(False, nang)

    fiou, fang = _eval_im(fg_im_flip)
    if fiou > niou + 0.08 and fiou >= 0.65:
        return fiou, fang, True, _exact_bbox(True, fang)
    return niou, nang, False, _exact_bbox(False, nang)


def _process_one_pickguard(args: Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]) -> Dict[str, Any]:
    """Worker function to process a single pickguard photo into an aligned transparent WebP overlay."""
    item, templates_meta, aux_masks = args
    pg_id = item["id"]
    brand = item["brand"]
    name = item.get("name", "")
    name_l = name.lower()
    compat = item.get("compatibleModels", [])

    # Choose canonical template
    if any(m.startswith("strat") for m in compat):
        tmpl_key = "strat"
    elif "tele-deluxe" in compat:
        tmpl_key = "tele-deluxe"
    elif "tele-ss" in compat:
        tmpl_key = "tele-ss"
    elif "tele-thinline" in compat:
        tmpl_key = "tele-thinline"
    else:
        tmpl_key = "tele-ss"

    tmeta = templates_meta[tmpl_key]
    tw, th = tmeta["width"], tmeta["height"]
    tmpl_alpha_u8 = tmeta["alpha_u8"]  # (th, tw) uint8
    tmpl_bool = tmpl_alpha_u8 > 20
    tmpl_outer_small = tmeta["outer_small"]  # (64, ~50) bool for fast IoU
    pickup_zone = tmeta.get("pickup_zone")

    src_path = PUBLIC_DIR / item["imageUrl"].lstrip("/")
    brand_slug = src_path.parent.name
    out_rel = f"/pickguards-overlay/{brand_slug}/{pg_id}.webp"
    out_path = PG_OVERLAY_DIR / brand_slug / f"{pg_id}.webp"

    if not src_path.exists():
        return {"id": pg_id, "ok": False, "error": f"missing {src_path}"}

    im = Image.open(src_path)
    alpha_in = np.array(im.split()[-1]) if im.mode in ("RGBA", "LA") else None
    rgb_orig = np.array(im.convert("RGB"))

    # Downscale very large source photos to max 640px for fast, clean segmentation
    oh, ow = rgb_orig.shape[:2]
    if max(oh, ow) > 640:
        scale = 640.0 / max(oh, ow)
        nw, nh = max(32, int(round(ow * scale))), max(32, int(round(oh * scale)))
        rgb_work = np.array(Image.fromarray(rgb_orig).resize((nw, nh), Image.LANCZOS))
        alpha_work = (
            np.array(Image.fromarray(alpha_in).resize((nw, nh), Image.BILINEAR))
            if alpha_in is not None
            else None
        )
    else:
        rgb_work = rgb_orig
        alpha_work = alpha_in

    is_lefty_name = any(k in name_l for k in ["left-handed", "left handed", "left hand", "lefty"])

    # Candidate angle sets (always include cardinal 0/90/-90/180 + brand tilts)
    if brand == "Carmedon":
        coarse_angles = [90, 88, 92, 86, 94, 0, -90, 180]
    elif brand == "Fender":
        coarse_angles = list(range(-55, 56, 5)) + [-90, 90, 180, -85, 85, -95, 95]
    elif brand in ("Quick Guards", "Allparts"):
        coarse_angles = [0, -2, 2, -4, 4, 90, -90, 180]
    elif brand == "Axetreme Creations":
        coarse_angles = list(range(-50, 55, 5)) + [90, -90, 180]
    else:
        coarse_angles = [0, -5, 5, -10, 10, 90, -90, 180, 40, -40]

    cands = _segment_pickguard_candidates(
        rgb_work, alpha_work, brand, tmpl_key=tmpl_key, name=name, pg_id=pg_id, aux_masks=aux_masks
    )

    best_score = -1.0
    best_iou = 0.0
    best_angle = 0.0
    best_flip = False
    best_bbox = (0, 0, rgb_work.shape[1], rgb_work.shape[0])
    best_fg_raw = None
    best_strategy = "none"

    # Special handling for '69 / '72 Thinline guards on our upper-body tele-thinline mask:
    # A real '69 Thinline guard has an extra lower-right control-plate wing that our tele-thinline
    # stage does not cover (our stage has a separate chrome control plate). Aligning the upper 70%
    # of a '69 Thinline guard preserves its exact proportions & artwork!
    is_thinline_69 = tmpl_key == "tele-thinline" and ("69" in name_l or "thinline" in name_l) and ("72" not in name_l)
    is_thinline_72 = tmpl_key == "tele-thinline" and "72" in name_l

    for sname, fg_raw, fg_solid, bonus in cands:
        if is_thinline_69:
            # Evaluate upright (0° / ±3°) upper 72% crop against tele-thinline
            ys_s, xs_s = np.where(fg_solid)
            if len(ys_s) >= 40:
                sy0, sy1 = int(ys_s.min()), int(ys_s.max()) + 1
                sx0, sx1 = int(xs_s.min()), int(xs_s.max()) + 1
                sh_cut = int(sy0 + (sy1 - sy0) * 0.72)
                fg_upper = fg_solid.copy()
                fg_upper[sh_cut:, :] = False
                iou, ang, uflip, bbox = _search_best_alignment(
                    fg_upper,
                    tmpl_outer_small,
                    [0, -3, 3, -6, 6, 90, -90],
                    allow_flip=True,
                    force_flip=is_lefty_name,
                    fine_refine=True,
                )
            else:
                iou, ang, uflip, bbox = 0.0, 0.0, False, (0, 0, 1, 1)
        else:
            iou, ang, uflip, bbox = _search_best_alignment(
                fg_solid,
                tmpl_outer_small,
                coarse_angles,
                allow_flip=True,
                force_flip=is_lefty_name,
                fine_refine=True,
            )

        score = iou + bonus
        if score > best_score:
            best_score = score
            best_iou = iou
            best_angle = ang
            best_flip = uflip
            best_bbox = bbox
            best_fg_raw = fg_raw
            best_strategy = sname

    # Decide rendering mode:
    # 1) '72 Thinline solid/pearloid/tortoise -> clean material texture mapped into tele-thinline
    # 2) Quick Guards Hybrid Anodized Gold Tele if silhouette doesn't match tele-ss -> texture-mapped
    # 3) High-confidence aligned cutout (best_iou >= 0.56, or >= 0.45 for PSD templates / Thinline '69)
    # 4) Clean material texture fallback for bagged/white-on-white Fender OEM guards (never mounted-crop!)
    # 5) Mounted-on-white-Tele Decoboom upright crop (excluding maple neck & white body border)
    # 6) Smart mounted-crop fallback for any remaining mounted-guitar shot
    min_cutout_iou = 0.44 if (best_strategy.startswith("axetreme_psd") or is_thinline_69) else (0.50 if brand == "Decoboom" else 0.56)
    if brand == "Fender":
        # Preserve real grain on wood/sparkle/tortoise/leather guards (including green-screen shots)
        min_cutout_iou = 0.48 if (best_strategy == "fender_greenscreen" or any(k in name_l for k in ["rosewood", "sparkle", "tort", "pearl", "leather", "gold"])) else 0.60

    use_texture_fill = False
    if is_thinline_72 and best_fg_raw is not None:
        use_texture_fill = True
    elif pg_id == "quick-guards-4906532896812" and best_iou < 0.72 and best_fg_raw is not None:
        use_texture_fill = True

    fill_target = dilate_mask(tmpl_bool, 3)

    if (not use_texture_fill) and best_fg_raw is not None and best_iou >= min_cutout_iou:
        # For Decoboom, fill interior holes on the foreground mask so white/cream areas (Eames Dots,
        # Streamline Cream/White/Pearloid) are NEVER erased as background!
        fg_for_warp = fill_holes(best_fg_raw) if brand == "Decoboom" else best_fg_raw

        rgb_src_im = Image.fromarray(rgb_work)
        fg_src_im = Image.fromarray((fg_for_warp.astype(np.uint8) * 255), mode="L")
        if best_flip:
            rgb_src_im = rgb_src_im.transpose(Image.FLIP_LEFT_RIGHT)
            fg_src_im = fg_src_im.transpose(Image.FLIP_LEFT_RIGHT)

        rgb_rot_im = rgb_src_im.rotate(best_angle, expand=True, resample=Image.BICUBIC)
        fg_rot_im = fg_src_im.rotate(best_angle, expand=True, resample=Image.NEAREST)

        x0, y0, x1, y1 = best_bbox
        # Slight inward crop to trim studio shadow / bevel halos (keep small on Carmedon so text isn't clipped!)
        trim_frac = (
            0.020
            if brand in ("Fender", "Decoboom")
            else (0.008 if brand == "Carmedon" else (0.012 if brand in ("Allparts", "Quick Guards") else 0.010))
        )
        pad_x = max(1, int((x1 - x0) * trim_frac)) if trim_frac > 0 else 0
        pad_y = max(1, int((y1 - y0) * trim_frac)) if trim_frac > 0 else 0
        crop_box = (
            min(x1 - 2, x0 + pad_x),
            min(y1 - 2, y0 + pad_y),
            max(x0 + 2, x1 - pad_x),
            max(y0 + 2, y1 - pad_y),
        )
        warped_rgb = np.array(rgb_rot_im.crop(crop_box).resize((tw, th), Image.LANCZOS))
        warped_fg = np.array(fg_rot_im.crop(crop_box).resize((tw, th), Image.NEAREST)) > 127

        # Erode ONLY the outer contour (not interior pickup slots on Carmedon!) so text/art stays crisp
        erode_r = (
            1
            if best_strategy.startswith("carm_psd")
            else (2 if best_strategy.startswith("axetreme_psd") else (3 if brand in ("Allparts", "Decoboom", "Fender") else 2))
        )
        if best_strategy.startswith("carm_psd"):
            # Keep interior slots exact (erode 1px only) so CALIFORNIA REPUBLIC & flags aren't eaten
            clean_fg = erode_mask(warped_fg, 1)
        else:
            clean_fg = erode_mask(warped_fg, erode_r)
        if clean_fg.sum() < 50:
            clean_fg = warped_fg

        # Compute source border background color for interior slot/hole cleanup
        b_src = np.concatenate(
            [
                rgb_work[:6, :, :].reshape(-1, 3),
                rgb_work[-6:, :, :].reshape(-1, 3),
                rgb_work[:, :6, :].reshape(-1, 3),
                rgb_work[:, -6:, :].reshape(-1, 3),
            ],
            axis=0,
        ).astype(np.float32)
        src_bg_med = np.median(b_src, axis=0)

        wr = warped_rgb[:, :, 0].astype(np.float32)
        wg = warped_rgb[:, :, 1].astype(np.float32)
        wb = warped_rgb[:, :, 2].astype(np.float32)
        wlum = (wr + wg + wb) / 3.0
        wchr = np.maximum(np.maximum(wr, wg), wb) - np.minimum(np.minimum(wr, wg), wb)

        # Carmedon: only strip wood-table pixels strictly inside the inner pickup slot (not 8px dilated!)
        if brand == "Carmedon" and pickup_zone is not None:
            tight_pu = erode_mask(pickup_zone, 5)
            w_wood = (
                (wr > wg + 2.0)
                & (wg > wb + 2.0)
                & ((wr - wb) >= 12.0)
                & ((wr - wb) <= 85.0)
                & (wlum < 215.0)
                & (wchr < 88.0)
            )
            if float(w_wood[clean_fg].mean()) < 0.42:
                clean_fg = clean_fg & (~(w_wood & tight_pu))

        # Allparts / Quick Guards / Axetreme flat-lay Tele: strip pure-white interior pickup cavity & screw holes
        if brand in ("Allparts", "Quick Guards", "Axetreme Creations") and pickup_zone is not None:
            if float(wlum[clean_fg].mean()) < 210.0 and float(src_bg_med.min()) > 225.0:
                clean_fg = clean_fg & (~((wlum > 224.0) & (wchr < 18.0) & pickup_zone))

        # Fender: strip green-screen rim AND interior background-matching pickup/screw holes
        if brand == "Fender" and clean_fg.sum() > 200:
            w_green = (wg > wr + 14.0) & (wg > wb + 14.0) & (wg > 55.0)
            if w_green.any():
                clean_fg = clean_fg & (~dilate_mask(w_green, 2))
            # Strip white/background-colored interior pickup slots & screw holes on non-white guards
            is_white_guard = any(k in name_l for k in ["white", "parchment", "cream", "eggshell", "ivory"])
            if (not is_white_guard) and float(src_bg_med.min()) > 225.0:
                w_white_hole = (wlum > 225.0) & (wchr < 18.0)
                clean_fg = clean_fg & (~dilate_mask(w_white_hole, 1))
            core = erode_mask(clean_fg, 8)
            if core.sum() > 80:
                med_c = np.median(warped_rgb[core].astype(np.float32), axis=0)
                std_c = float(np.std(warped_rgb[core].astype(np.float32)))
                if std_c < 35.0:
                    w_dist = np.sqrt(((warped_rgb.astype(np.float32) - med_c[None, None, :]) ** 2).sum(axis=2))
                    clean_fg = clean_fg & (w_dist < max(40.0, std_c * 2.5))

        # Decoboom: strip any residual neutral-grey studio backdrop band along outer rim of dark guards
        if brand == "Decoboom" and clean_fg.sum() > 200:
            inner_core = erode_mask(tmpl_bool, 12) & clean_fg
            if inner_core.sum() > 100 and float(np.median(wlum[inner_core])) < 48.0:
                outer_rim = tmpl_bool & (~erode_mask(tmpl_bool, 14))
                # Neutral grey (lum 48..172, chroma < 18) touching the outer edge on a dark guard is studio backdrop
                rim_grey = outer_rim & (wlum >= 48.0) & (wlum <= 172.0) & (wchr < 18.0)
                if rim_grey.any():
                    clean_fg = clean_fg & (~dilate_mask(rim_grey, 2))

        final_rgb = _inpaint_holes_nearest(warped_rgb, clean_fg, fill_target)
        mode_used = "aligned-cutout"

    elif use_texture_fill or brand == "Fender":
        # Clean material texture extraction (zero red header card, zero grey studio table, zero white-on-white erasure!)
        h_w, w_w = rgb_work.shape[:2]
        if use_texture_fill and best_fg_raw is not None:
            valid_tex = erode_mask(best_fg_raw, 4)
        else:
            header_mask = _detect_fender_header_card(rgb_work)
            Y_w, X_w = np.ogrid[:h_w, :w_w]
            rf_w = rgb_work[:, :, 0].astype(np.float32)
            gf_w = rgb_work[:, :, 1].astype(np.float32)
            bf_w = rgb_work[:, :, 2].astype(np.float32)
            lum_w = (rf_w + gf_w + bf_w) / 3.0
            # Exclude red header card, outer 18% frame borders, and pure #FFFFFF studio voids
            inner = (Y_w >= int(h_w * 0.22)) & (Y_w <= int(h_w * 0.84)) & (X_w >= int(w_w * 0.18)) & (X_w <= int(w_w * 0.84))
            is_red = (rf_w > 125.0) & ((rf_w - gf_w) > 30.0) & ((rf_w - bf_w) > 30.0)
            not_pure_white = lum_w < 252.0
            # Sample border background color to avoid sampling studio grey backdrop if guard differs
            b_all = np.concatenate(
                [rgb_work[:6, :, :].reshape(-1, 3), rgb_work[-6:, :, :].reshape(-1, 3)], axis=0
            ).astype(np.float32)
            bg_m = np.median(b_all, axis=0)
            dist_b = np.sqrt(((rgb_work.astype(np.float32) - bg_m[None, None, :]) ** 2).sum(axis=2))
            valid_tex = inner & (~header_mask) & (~is_red) & not_pure_white & (dist_b > 8.0)
            if int(valid_tex.sum()) < 200:
                valid_tex = inner & (~header_mask) & (~is_red) & not_pure_white
            if int(valid_tex.sum()) < 80:
                valid_tex = inner & (~header_mask) & (~is_red)
        final_rgb = _extract_material_texture(rgb_work, valid_tex, tmpl_alpha_u8, name=name)
        mode_used = "texture-mapped"

    elif brand == "Decoboom" and tmpl_key == "tele-ss":
        # Upright mounted-on-white-Tele Decoboom studio photos (neck at top, white body rim on right)
        rgb_src_im = Image.fromarray(rgb_work)
        if is_lefty_name:
            rgb_src_im = rgb_src_im.transpose(Image.FLIP_LEFT_RIGHT)
        rw, rh = rgb_src_im.size
        # Tight crop around the upright Tele pickguard on Decoboom's standard close-up framing
        crop_box = (int(rw * 0.08), int(rh * 0.10), int(rw * 0.84), int(rh * 0.94))
        warped_rgb = np.array(rgb_src_im.crop(crop_box).resize((tw, th), Image.LANCZOS))
        # Mask out maple fretboard at top-center & chrome/dark bridge at bottom-left, then inpaint cleanly
        wr = warped_rgb[:, :, 0].astype(np.float32)
        wg = warped_rgb[:, :, 1].astype(np.float32)
        wb = warped_rgb[:, :, 2].astype(np.float32)
        Yt, Xt = np.ogrid[:th, :tw]
        is_maple_neck = (Yt < int(th * 0.34)) & (Xt >= int(tw * 0.22)) & (Xt <= int(tw * 0.56)) & (wr > 155) & (wg > 120) & ((wr - wb) > 35)
        clean_fg = tmpl_bool & (~dilate_mask(is_maple_neck, 3))
        if pickup_zone is not None:
            # Inpaint the mounted pickup slot too
            clean_fg = clean_fg & (~erode_mask(pickup_zone, 2))
        if clean_fg.sum() < 100:
            clean_fg = tmpl_bool
        final_rgb = _inpaint_holes_nearest(warped_rgb, clean_fg, tmpl_bool)
        mode_used = "mounted-aligned"

    elif brand == "Axetreme Creations" and pg_id in ("axetreme-creations-wc-78497", "axetreme-creations-wc-90554") and aux_masks and "axetreme_tele" in aux_masks:
        # Brad Paisley & Joe Strummer diagonal Tele replicas: align using Axetreme Tele mockup mask
        m_raw = np.array(
            Image.fromarray(aux_masks["axetreme_tele"]["raw"], mode="L").resize((rgb_work.shape[1], rgb_work.shape[0]), Image.NEAREST)
        ) > 127
        m_sol = np.array(
            Image.fromarray(aux_masks["axetreme_tele"]["solid"], mode="L").resize((rgb_work.shape[1], rgb_work.shape[0]), Image.NEAREST)
        ) > 127
        iou, ang, uflip, bbox = _search_best_alignment(m_sol, tmpl_outer_small, list(range(-55, 56, 5)), allow_flip=False)
        rgb_rot_im = Image.fromarray(rgb_work).rotate(ang, expand=True, resample=Image.BICUBIC)
        fg_rot_im = Image.fromarray((m_raw.astype(np.uint8) * 255), mode="L").rotate(ang, expand=True, resample=Image.NEAREST)
        x0, y0, x1, y1 = bbox
        warped_rgb = np.array(rgb_rot_im.crop((x0, y0, x1, y1)).resize((tw, th), Image.LANCZOS))
        warped_fg = erode_mask(np.array(fg_rot_im.crop((x0, y0, x1, y1)).resize((tw, th), Image.NEAREST)) > 127, 2)
        final_rgb = _inpaint_holes_nearest(warped_rgb, warped_fg if warped_fg.sum() > 80 else tmpl_bool, tmpl_bool)
        best_iou = iou
        best_angle = ang
        mode_used = "aligned-cutout"

    elif brand == "Axetreme Creations" and pg_id == "axetreme-creations-wc-96144":
        # George Harrison Rocky Strat: upright full-body Strat photo -> tight pickguard crop
        rw, rh = rgb_work.shape[1], rgb_work.shape[0]
        crop_box = (int(rw * 0.25), int(rh * 0.14), int(rw * 0.87), int(rh * 0.90))
        final_rgb = np.array(Image.fromarray(rgb_work).crop(crop_box).resize((tw, th), Image.LANCZOS))
        mode_used = "mounted-aligned"

    else:
        # Fallback for any remaining mounted-on-guitar shot (Carmedon rotates +90°, Axetreme +40°)
        ang = 90.0 if brand == "Carmedon" else (40.0 if brand == "Axetreme Creations" else 0.0)
        rgb_src_im = Image.fromarray(rgb_work)
        if is_lefty_name:
            rgb_src_im = rgb_src_im.transpose(Image.FLIP_LEFT_RIGHT)
        rgb_rot_im = rgb_src_im.rotate(ang, expand=True, resample=Image.BICUBIC)
        rw, rh = rgb_rot_im.size
        cw = int(rw * 0.50)
        ch = int(cw * (th / max(tw, 1)))
        if ch > int(rh * 0.62):
            ch = int(rh * 0.62)
            cw = int(ch * (tw / max(th, 1)))
        cx, cy = rw // 2, rh // 2
        crop_box = (max(0, cx - cw // 2), max(0, cy - ch // 2), min(rw, cx + cw // 2), min(rh, cy + ch // 2))
        final_rgb = np.array(rgb_rot_im.crop(crop_box).resize((tw, th), Image.LANCZOS))
        mode_used = "mounted-crop"

    out_rgba = np.zeros((th, tw, 4), dtype=np.uint8)
    out_rgba[:, :, :3] = final_rgb
    # Fully opaque across dilated template so stage pickguardMask does all anti-aliased edge clipping
    # with zero double-alpha halo and zero transparent interior bleed.
    out_rgba[:, :, 3] = np.where(dilate_mask(tmpl_bool, 2), 255, tmpl_alpha_u8).astype(np.uint8)
    save_webp_rgba(out_rgba, out_path, quality=88)

    return {
        "id": pg_id,
        "ok": True,
        "overlayImageUrl": out_rel,
        "overlayTemplate": tmpl_key,
        "mode": mode_used,
        "strategy": best_strategy,
        "angle": round(best_angle, 1),
        "flip": best_flip,
        "iou": round(best_iou, 3),
    }


def _build_axetreme_aux_masks(pgs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Derive exact pixel-variance masks for Axetreme Creations' shared Strat & Tele PSD mockups."""
    strat_imgs: List[np.ndarray] = []
    tele_imgs: List[np.ndarray] = []
    for p in pgs:
        if p.get("brand") != "Axetreme Creations":
            continue
        sp = PUBLIC_DIR / p["imageUrl"].lstrip("/")
        if not sp.exists():
            continue
        im = Image.open(sp).convert("RGB").resize((500, 500), Image.BILINEAR)
        arr = np.array(im, dtype=np.float32)
        borders = np.concatenate(
            [
                arr[:6, :, :].reshape(-1, 3),
                arr[-6:, :, :].reshape(-1, 3),
                arr[:, :6, :].reshape(-1, 3),
                arr[:, -6:, :].reshape(-1, 3),
            ],
            axis=0,
        )
        med = np.median(borders, axis=0)
        compat = p.get("compatibleModels", [])
        if any(m.startswith("strat") for m in compat) and np.allclose(med, [78, 73, 71], atol=10):
            strat_imgs.append(arr)
        elif (not any(m.startswith("strat") for m in compat)) and np.allclose(med, [193, 145, 84], atol=12):
            tele_imgs.append(arr)

    aux: Dict[str, Any] = {}
    for key, stack in [("axetreme_strat", strat_imgs), ("axetreme_tele", tele_imgs)]:
        if len(stack) >= 3:
            st = np.stack(stack, axis=0)
            std_map = st.std(axis=0).max(axis=2)
            raw = std_map > 10.0
            # Keep main pickguard contour (ignore tiny stray reflection pixels outside guard)
            solid = fill_holes(keep_largest_cc(dilate_mask(raw, 2), min_size=1000))
            raw_clean = raw & solid
            aux[key] = {
                "raw": (raw_clean.astype(np.uint8) * 255),
                "solid": (solid.astype(np.uint8) * 255),
            }
            print(f"  [aux-mask] {key}: derived from {len(stack)} photos ({int(raw_clean.sum())} px)")
    # Also derive exact pixel-variance masks for Carmedon's shared wood-table PSD templates
    # (135 Strat 600x400, 6 Strat 600x550, 132 Tele 600x600)
    carm_groups: Dict[str, List[np.ndarray]] = {}
    for p in pgs:
        if p.get("brand") != "Carmedon":
            continue
        sp = PUBLIC_DIR / p["imageUrl"].lstrip("/")
        if not sp.exists():
            continue
        im = Image.open(sp).convert("RGB")
        cw, ch = im.size
        compat = p.get("compatibleModels", [])
        tkey = "strat" if any(m.startswith("strat") for m in compat) else "tele-ss"
        gkey = f"carmedon_{tkey}_{cw}x{ch}"
        if len(carm_groups.get(gkey, [])) < 30:
            carm_groups.setdefault(gkey, []).append(np.array(im, dtype=np.float32))

    for gkey, stack in carm_groups.items():
        if len(stack) >= 4:
            st = np.stack(stack, axis=0)
            std_map = st.std(axis=0).max(axis=2)
            # Only trust as a shared PSD template if >50% of image is static wood background (std < 6)
            if float((std_map < 6.0).mean()) > 0.50:
                raw = std_map > 12.0
                solid = fill_holes(keep_largest_cc(dilate_mask(raw, 1), min_size=1000))
                raw_clean = raw & solid
                aux[gkey] = {
                    "raw": (raw_clean.astype(np.uint8) * 255),
                    "solid": (solid.astype(np.uint8) * 255),
                }
                print(f"  [aux-mask] {gkey}: derived from {len(stack)} photos ({int(raw_clean.sum())} px)")
    return aux


def build_canonical_templates() -> Dict[str, Any]:
    """Build canonical pickguard templates (outer silhouette + anti-aliased alpha + pickup zone) for all 4 pickguard shapes."""
    tmpl_models = {
        "strat": "strat-hh",
        "tele-ss": "tele-ss",
        "tele-thinline": "tele-thinline",
        "tele-deluxe": "tele-deluxe",
    }
    templates: Dict[str, Any] = {}
    for key, m in tmpl_models.items():
        masks = build_model_masks(m)
        pg_outer = masks["pg_outer"]
        ys, xs = np.where(pg_outer)
        x0, x1 = int(xs.min()), int(xs.max()) + 1
        y0, y1 = int(ys.min()), int(ys.max()) + 1
        sub = pg_outer[y0:y1, x0:x1]
        alpha_f = blur_float(sub.astype(np.float32), 0.8)
        alpha_u8 = np.clip(alpha_f * 255.0, 0, 255).astype(np.uint8)
        # Canonical pickup/knob/switch cutout zone inside template coordinates (dilated 8px)
        pu_sub = masks["pickups"][y0:y1, x0:x1]
        pickup_zone = dilate_mask(pu_sub, 8)
        # Small 64px-tall mask for ultra-fast IoU angle search
        sh, sw = sub.shape
        small_h = 64
        small_w = max(16, int(round(sw * (small_h / max(sh, 1)))))
        outer_small = (
            np.array(
                Image.fromarray((sub.astype(np.uint8) * 255), mode="L").resize((small_w, small_h), Image.NEAREST)
            )
            > 127
        )
        templates[key] = {
            "x": x0,
            "y": y0,
            "width": x1 - x0,
            "height": y1 - y0,
            "alpha_u8": alpha_u8,
            "outer_small": outer_small,
            "pickup_zone": pickup_zone,
        }
    return templates


def run_stage_pickguards(only_brand: Optional[str] = None) -> None:
    t0 = time.time()
    templates = build_canonical_templates()

    with open(DATA_DIR / "pickguards.json") as f:
        pgs = json.load(f)

    aux_masks = _build_axetreme_aux_masks(pgs)
    target_pgs = [p for p in pgs if p["brand"] == only_brand] if only_brand else pgs
    print(f"Processing {len(target_pgs)} pickguards across {os.cpu_count() or 4} workers...")
    tasks = [(item, templates, aux_masks) for item in target_pgs]
    results: Dict[str, Dict[str, Any]] = {}
    done = 0
    with ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as ex:
        futs = [ex.submit(_process_one_pickguard, t) for t in tasks]
        for fut in as_completed(futs):
            res = fut.result()
            results[res["id"]] = res
            done += 1
            if done % 100 == 0 or done == len(target_pgs):
                print(f"  [pickguards] {done}/{len(target_pgs)} processed ({time.time() - t0:.1f}s)")

    # Update pickguards.json with overlayImageUrl and overlayTemplate (preserving imageUrl!)
    ok_cnt = 0
    mode_counts: Dict[str, int] = {}
    by_brand_modes: Dict[str, Dict[str, int]] = {}
    for item in pgs:
        r = results.get(item["id"])
        if r and r.get("ok"):
            ok_cnt += 1
            item["overlayImageUrl"] = r["overlayImageUrl"]
            item["overlayTemplate"] = r["overlayTemplate"]
            m = r["mode"]
            mode_counts[m] = mode_counts.get(m, 0) + 1
            b = item["brand"]
            by_brand_modes.setdefault(b, {})
            by_brand_modes[b][m] = by_brand_modes[b].get(m, 0) + 1

    with open(DATA_DIR / "pickguards.json", "w") as f:
        json.dump(pgs, f, indent=2)

    # Save per-item processing diagnostics for QC verification
    with open("/tmp/pickguard_build_stats.json", "w") as f:
        json.dump(results, f, indent=2)

    # Also save template stageBoxes into stage-layers.json
    sl_path = DATA_DIR / "stage-layers.json"
    if sl_path.exists():
        with open(sl_path) as f:
            sl = json.load(f)
        sl["pickguardTemplates"] = {
            k: {"x": v["x"], "y": v["y"], "width": v["width"], "height": v["height"]}
            for k, v in templates.items()
        }
        with open(sl_path, "w") as f:
            json.dump(sl, f, indent=2)

    print(f"Pickguards complete: {ok_cnt}/{len(target_pgs)} OK in {time.time() - t0:.1f}s.")
    print(f"  Overall modes: {mode_counts}")
    for b, mc in sorted(by_brand_modes.items()):
        print(f"    {b:20s}: {mc}")


# ---------------------------------------------------------------------------
# Stage 4: Full Composite Test Renders & Brand Alignment Audit Sheet
# ---------------------------------------------------------------------------


def compose_guitar(
    model: str,
    body_finish: str,
    fretboard: str,
    pickguard_id: str,
    pickup_color: str = "white",
    knob_color: str = "white",
    switch_color: str = "white",
    hardware_finish: str = "chrome",
) -> Image.Image:
    """Composite a full photorealistic guitar strictly from pre-processed static layers (zero API!)."""
    with open(DATA_DIR / "stage-layers.json") as f:
        manifest = json.load(f)
    with open(DATA_DIR / "pickguards.json") as f:
        pgs = {p["id"]: p for p in json.load(f)}

    m = manifest["models"][model]
    canvas = Image.open(PUBLIC_DIR / m["baseImage"].lstrip("/")).convert("RGBA")

    # 1. Body finish layer
    body_im = Image.open(PUBLIC_DIR / m["bodyFinishes"][body_finish].lstrip("/")).convert("RGBA")
    canvas.alpha_composite(body_im)

    # 2. Fretboard layer
    fb_im = Image.open(PUBLIC_DIR / m["fretboards"][fretboard].lstrip("/")).convert("RGBA")
    canvas.alpha_composite(fb_im)

    # 3. Pickguard overlay clipped to model's pickguard mask + pickguard shading
    pg_item = pgs.get(pickguard_id)
    if pg_item and pg_item.get("overlayImageUrl"):
        ov_im = Image.open(PUBLIC_DIR / pg_item["overlayImageUrl"].lstrip("/")).convert("RGBA")
        tkey = pg_item.get("overlayTemplate", "strat" if model.startswith("strat") else "tele-ss")
        tbox = manifest["pickguardTemplates"][tkey]
        # Place onto full stage canvas at tbox (x, y)
        pg_stage = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        if ov_im.size != (tbox["width"], tbox["height"]):
            ov_im = ov_im.resize((tbox["width"], tbox["height"]), Image.LANCZOS)
        pg_stage.paste(ov_im, (tbox["x"], tbox["y"]))
        # Clip cleanly to model's exact pickguard mask (excludes pickups, knobs, switch, neck heel!)
        pg_mask = np.array(Image.open(PUBLIC_DIR / m["pickguardMask"].lstrip("/")).convert("RGBA"))[:, :, 3]
        pg_arr = np.array(pg_stage)
        pg_arr[:, :, 3] = ((pg_arr[:, :, 3].astype(np.uint16) * pg_mask.astype(np.uint16)) // 255).astype(np.uint8)
        canvas.alpha_composite(Image.fromarray(pg_arr, mode="RGBA"))

    # 4. Pickguard bevel/screw shading
    pg_sh = Image.open(PUBLIC_DIR / m["pickguardShading"].lstrip("/")).convert("RGBA")
    canvas.alpha_composite(pg_sh)

    # 5. Hardware, Pickups, Knobs, Switch, Strings ON TOP of pickguard!
    hw_im = Image.open(PUBLIC_DIR / m["hardware"][hardware_finish].lstrip("/")).convert("RGBA")
    canvas.alpha_composite(hw_im)

    pu_im = Image.open(PUBLIC_DIR / m["pickups"][pickup_color].lstrip("/")).convert("RGBA")
    canvas.alpha_composite(pu_im)

    kn_im = Image.open(PUBLIC_DIR / m["knobs"][knob_color].lstrip("/")).convert("RGBA")
    canvas.alpha_composite(kn_im)

    sw_im = Image.open(PUBLIC_DIR / m["switch"][switch_color].lstrip("/")).convert("RGBA")
    canvas.alpha_composite(sw_im)

    st_im = Image.open(PUBLIC_DIR / m["stringsTop"].lstrip("/")).convert("RGBA")
    canvas.alpha_composite(st_im)

    return canvas.convert("RGB")


def run_stage_composites() -> None:
    with open(DATA_DIR / "pickguards.json") as f:
        pgs = json.load(f)

    def find_pg(brand: str, substr: str, model_prefix: str = "") -> str:
        for p in pgs:
            if p["brand"] == brand and substr.lower() in p["name"].lower():
                if not model_prefix or any(m.startswith(model_prefix) for m in p["compatibleModels"]):
                    return p["id"]
        for p in pgs:
            if p["brand"] == brand and (not model_prefix or any(m.startswith(model_prefix) for m in p["compatibleModels"])):
                return p["id"]
        return pgs[0]["id"]

    tests = [
        (
            "/tmp/composite_test_1_strat_sss_sunburst_mcfly.png",
            dict(
                model="strat-sss",
                body_finish="3t-sunburst",
                fretboard="rosewood",
                pickguard_id=find_pg("Carmedon", "McFly 1", "strat"),
                pickup_color="aged-white",
                knob_color="aged-white",
                switch_color="aged-white",
                hardware_finish="chrome",
            ),
        ),
        (
            "/tmp/composite_test_2_strat_sss_surfgreen_decoboom.png",
            dict(
                model="strat-sss",
                body_finish="surf-green",
                fretboard="maple",
                pickguard_id=find_pg("Decoboom", "Atomic Age", "strat"),
                pickup_color="cream",
                knob_color="cream",
                switch_color="cream",
                hardware_finish="chrome",
            ),
        ),
        (
            "/tmp/composite_test_3_strat_hss_black_quickguards_gold.png",
            dict(
                model="strat-hss",
                body_finish="black",
                fretboard="ebony",
                pickguard_id=find_pg("Quick Guards", "Gold", "strat"),
                pickup_color="black",
                knob_color="black",
                switch_color="black",
                hardware_finish="gold",
            ),
        ),
        (
            "/tmp/composite_test_4_tele_ss_butterscotch_fender_black.png",
            dict(
                model="tele-ss",
                body_finish="butterscotch",
                fretboard="maple",
                pickguard_id=find_pg("Fender", "Black", "tele-ss"),
                pickup_color="black",
                knob_color="chrome",
                switch_color="black",
                hardware_finish="chrome",
            ),
        ),
        (
            "/tmp/composite_test_5_tele_thinline_lpb_decoboom.png",
            dict(
                model="tele-thinline",
                body_finish="lake-placid-blue",
                fretboard="roasted-maple",
                pickguard_id=find_pg("Decoboom", "", "tele-thinline"),
                pickup_color="black",
                knob_color="chrome",
                switch_color="black",
                hardware_finish="chrome",
            ),
        ),
        (
            "/tmp/composite_test_6_tele_deluxe_dakota_gold.png",
            dict(
                model="tele-deluxe",
                body_finish="dakota-red",
                fretboard="rosewood",
                pickguard_id=find_pg("Decoboom", "", "tele-deluxe"),
                pickup_color="gold",
                knob_color="black",
                switch_color="black",
                hardware_finish="gold",
            ),
        ),
    ]

    for out_path, kwargs in tests:
        im = compose_guitar(**kwargs)
        im.save(out_path)
        print(f"  [composite] saved {out_path} (pg={kwargs['pickguard_id']})")

    # Also build a 6-brand pickguard alignment audit sheet (raw vs aligned overlay)
    brands = ["Carmedon", "Fender", "Decoboom", "Quick Guards", "Axetreme Creations", "Allparts"]
    tw, th = 160, 180
    sheet = Image.new("RGB", (tw * 6, th * len(brands)), (235, 235, 235))
    draw = ImageDraw.Draw(sheet)
    for r, b in enumerate(brands):
        items = [p for p in pgs if p["brand"] == b and p.get("overlayImageUrl")]
        strats = [p for p in items if any(m.startswith("strat") for m in p["compatibleModels"])]
        teles = [p for p in items if any(m.startswith("tele") for m in p["compatibleModels"])]
        picks = (strats[:3] + teles[:3])[:6]
        if len(picks) < 6:
            picks = (picks + [p for p in items if p not in picks])[:6]
        for c, p in enumerate(picks):
            ov = Image.open(PUBLIC_DIR / p["overlayImageUrl"].lstrip("/")).convert("RGBA")
            # Checkerboard / neutral sage background so white & black pickguards both pop!
            bg = Image.new("RGBA", ov.size, (150, 175, 165, 255))
            bg.alpha_composite(ov)
            thumb = bg.convert("RGB")
            thumb.thumbnail((tw - 8, th - 22), Image.LANCZOS)
            sheet.paste(thumb, (c * tw + (tw - thumb.width) // 2, r * th + 18 + (th - 22 - thumb.height) // 2))
            draw.text((c * tw + 4, r * th + 2), f"{b[:8]}:{p['overlayTemplate']}", fill=(20, 20, 20))
    sheet.save("/tmp/pickguard_audit_sheet.png")
    print("  [audit] saved /tmp/pickguard_audit_sheet.png")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", default="all", choices=["masks", "layers", "pickguards", "composites", "all"])
    parser.add_argument("--brand", default=None, help="Optional brand filter for --stage pickguards")
    args = parser.parse_args()
    if args.stage == "masks":
        save_mask_verification()
    elif args.stage == "layers":
        run_stage_layers()
    elif args.stage == "pickguards":
        run_stage_pickguards(only_brand=args.brand)
    elif args.stage == "composites":
        run_stage_composites()
    elif args.stage == "all":
        save_mask_verification()
        run_stage_layers()
        run_stage_pickguards()
        run_stage_composites()


if __name__ == "__main__":
    main()
