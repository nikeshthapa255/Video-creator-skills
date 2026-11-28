#!/usr/bin/env python3
"""Gate 2 visual preview generator: v0.3.0 Gate 2B Color-Grade Variants + v0.2.0 4-Card Style-Pack Carousel + v0.1.0 fallback.

Modes:
  1. v0.3.0 Gate 2B Color-Grade Variants (`--grade-variants`):
     Decodes 4 upright Rec.709 (HLG/PQ-safe) reference frames (landscape, skin/portrait,
     highlights/sky, video frame), grades each with 6 controlled-exposure Netflix/cinema
     FFmpeg filter chains, measures real `signalstats` (`YAVG`, `YMIN`, `YMAX`, `SATAVG`,
     clipping guard `YMAX <= 240`), writes `look_<id>.json`, and renders `1920x1080`
     2x2 comparison cards `card_<id>.jpg` with header, palette swatches, and bottom telemetry bar.
  2. v0.2.0 Style-Pack Carousel (`--style-ids`):
     Reads `styles/<style_id>.json` and renders `1280x720` PNG Style-Pack preview cards.
  3. Legacy v0.1.0 fallback (no `--grade-variants` or `--style-ids`):
     Preserves legacy 4-look + vertical layout comparison strip output.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any


VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".m2ts", ".webm"}

HLG_TO_SDR_ZSCALE = (
    "zscale=pin=bt2020:min=bt2020nc:p=bt709:m=bt709:r=tv,"
    "format=yuv420p,eq=gamma=0.95:brightness=-0.02"
)
PQ_TO_SDR_MOBIUS = (
    "zscale=tin=smpte2084:pin=bt2020:min=bt2020nc:t=linear:npl=100,"
    "format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=mobius:desat=0,"
    "zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
)

LOOK_RECIPES: dict[str, dict[str, Any]] = {
    "warm_film": {
        "label": "Warm Film",
        "ffmpeg_vf": (
            "scale=960:540:force_original_aspect_ratio=increase,crop=960:540,"
            "eq=contrast=1.06:saturation=1.08:gamma=1.02,"
            "colorbalance=rs=0.06:gs=0.02:bs=-0.06:rm=0.04:bm=-0.04"
        ),
        "pil_matrix": (1.06, 1.01, 0.92),
        "pil_contrast": 1.08,
    },
    "moody_teal_orange": {
        "label": "Moody Teal-Orange",
        "ffmpeg_vf": (
            "scale=960:540:force_original_aspect_ratio=increase,crop=960:540,"
            "eq=contrast=1.12:saturation=1.04:brightness=-0.02,"
            "colorbalance=rs=-0.05:gs=0.01:bs=0.08:rh=0.07:gh=0.02:bh=-0.06"
        ),
        "pil_matrix": (0.98, 1.00, 1.04),
        "pil_contrast": 1.15,
    },
    "clean_natural": {
        "label": "Clean Natural",
        "ffmpeg_vf": (
            "scale=960:540:force_original_aspect_ratio=increase,crop=960:540,"
            "eq=contrast=1.03:saturation=1.03:gamma=1.0"
        ),
        "pil_matrix": (1.00, 1.00, 1.00),
        "pil_contrast": 1.03,
    },
    "soft_atmospheric": {
        "label": "Soft Atmospheric",
        "ffmpeg_vf": (
            "scale=960:540:force_original_aspect_ratio=increase,crop=960:540,"
            "eq=contrast=0.95:brightness=0.03:saturation=0.92:gamma=1.05,"
            "colorbalance=rs=0.03:gs=0.02:bs=0.04"
        ),
        "pil_matrix": (1.02, 1.01, 1.03),
        "pil_contrast": 0.94,
    },
}

# Built-in 6 controlled-exposure Gate 2B Netflix/cinema color grade variants
GRADE_VARIANT_PRESETS: list[dict[str, Any]] = [
    {
        "look_id": "kodak_2383_free_solo",
        "display_name": "Kodak 2383 Cinema Print",
        "inspiration": "Free Solo (2018) & Kodak 2383 35mm Release Print",
        "tagline": "Theatrical 35mm print density with controlled highlight roll-off, cyan-ink shadows, and organic warm skin glow.",
        "best_for": [
            "Hero mountain panoramas and high-altitude ridges",
            "Sunlit outdoor portraits with protected skin highlights",
            "Stone trails, colorful accents, and deep foliage",
        ],
        "palette_hex": ["#10161B", "#3C5250", "#8A7B63", "#D4A857", "#EAE2D0"],
        "ffmpeg_vf": (
            "curves=master='0/0.008 0.14/0.114 0.35/0.334 0.65/0.634 0.85/0.830 1/0.955':"
            "red='0/0.006 0.25/0.242 0.55/0.550 0.82/0.818 1/0.962':"
            "green='0/0.008 0.25/0.246 0.55/0.546 0.82/0.810 1/0.960':"
            "blue='0/0.015 0.22/0.226 0.55/0.534 0.82/0.790 1/0.948':interp=pchip,"
            "colorbalance=rs=-0.022:gs=0.008:bs=0.028:rm=0.012:gm=0.002:bm=-0.012:rh=0.016:gh=0.005:bh=-0.016:pl=1,"
            "selectivecolor=greens='0.12 -0.02 -0.06 0.06':reds='-0.03 0.02 0.04 0.02':blues='0.06 0.02 -0.04 0.04':correction_method=relative,"
            "vibrance=intensity=0.08:rbal=1.04:gbal=0.98:bbal=1.02,"
            "vignette=angle=PI/12"
        ),
        "pil_fallback": {"contrast": 1.07, "saturation": 1.04, "brightness": 0.98},
    },
    {
        "look_id": "14_peaks_alpine_cinema",
        "display_name": "14 Peaks Alpine Cinema",
        "inspiration": "14 Peaks & The Alpinist (Netflix)",
        "tagline": "Crisp alpine contrast with cool slate-blue shadows, protected natural skin warmth, and clean snow highlight roll-off.",
        "best_for": [
            "Mountain ridge and summit sequences",
            "Mixed trail portraits in harsh alpine sun",
            "High-contrast forest, waterfall, and glacier transitions",
        ],
        "palette_hex": ["#111514", "#494C3E", "#85836C", "#5589CC", "#BFBAA8"],
        "ffmpeg_vf": (
            "colortemperature=temperature=6350:mix=0.20:pl=0.85,"
            "curves=m='0/0 0.12/0.112 0.36/0.366 0.68/0.692 0.88/0.882 1/0.975':"
            "r='0/0 0.14/0.132 0.50/0.505 0.86/0.860 1/0.980':"
            "g='0/0 0.14/0.138 0.50/0.497 0.86/0.858 1/0.980':"
            "b='0/0.002 0.14/0.148 0.50/0.494 0.86/0.858 1/0.980',"
            "colorbalance=rs=-0.028:gs=-0.004:bs=0.032:rm=0.020:gm=-0.004:bm=-0.014:rh=0.002:gh=0.0:bh=0.010:pl=1,"
            "eq=contrast=1.05:saturation=0.96:gamma=1.02,"
            "vibrance=intensity=0.14:rbal=0.90:gbal=0.92:bbal=1.12,"
            "unsharp=5:5:0.25:5:5:0.0,"
            "vignette=angle=PI/10:mode=forward:dither=1"
        ),
        "pil_fallback": {"contrast": 1.06, "saturation": 0.96, "brightness": 1.00},
    },
    {
        "look_id": "himalayan_emerald_gold",
        "display_name": "Himalayan Emerald & Gold",
        "inspiration": "Our Planet & Sherpa Prestige Cinema",
        "tagline": "Deep cinema-jade forest foliage, warm antique-gold sunlight highlights, and crisp obsidian shadows.",
        "best_for": [
            "Dense forest canopies (taming harsh yellow-green mobile foliage)",
            "Golden-hour peaks, textiles, and warm architectural interiors",
            "Warm natural portraits in mixed outdoor light",
        ],
        "palette_hex": ["#142420", "#2A5643", "#C89B4F", "#4B7694", "#121518"],
        "ffmpeg_vf": (
            "selectivecolor=correction_method=relative:greens=0.88 -0.22 0.12 0.56:"
            "yellows=0.78 -0.04 -0.18 0.36:reds=-0.08 0.04 0.10 -0.02:"
            "blues=0.14 0.04 -0.14 0.05:cyans=0.18 -0.08 -0.08 0.04,"
            "huesaturation=colors=g:hue=36:saturation=-0.36:intensity=-0.22:strength=2.6,"
            "curves=master='0/0 0.06/0.042 0.24/0.228 0.56/0.595 0.85/0.882 1/0.985':"
            "r='0/0 0.24/0.232 0.72/0.750 1/0.990':"
            "g='0/0 0.24/0.244 0.72/0.722 1/0.974':"
            "b='0/0 0.24/0.236 0.72/0.684 1/0.926',"
            "colorbalance=rs=-0.022:gs=0.012:bs=0.012:rm=0.008:gm=0.002:bm=-0.010:rh=0.028:gh=0.012:bh=-0.034:pl=0,"
            "eq=contrast=1.04:saturation=0.95:gamma=1.02,"
            "vignette=angle=PI/5.2"
        ),
        "pil_fallback": {"contrast": 1.05, "saturation": 0.94, "brightness": 0.97},
    },
    {
        "look_id": "fuji_eterna_mist",
        "display_name": "Fuji Eterna Mist",
        "inspiration": "Fujifilm Eterna 250D & A24 Indie Documentaries",
        "tagline": "Velvety highlight roll-off, refined mossy greens, and understated nostalgic film warmth.",
        "best_for": [
            "Misty valleys, forest trails, and overcast mountain climbs",
            "Intimate human documentary portraits with gentle contrast",
            "Dreamy golden-hour travel essays",
        ],
        "palette_hex": ["#222927", "#4D5F55", "#9B9682", "#C9B08A", "#DFD8CA"],
        "ffmpeg_vf": (
            "curves=master='0/0.008 0.06/0.068 0.18/0.192 0.50/0.515 0.80/0.818 1/0.942':"
            "red='0/0.006 0.18/0.190 0.52/0.542 0.82/0.840 1/0.955':"
            "green='0/0.008 0.18/0.192 0.52/0.532 0.82/0.828 1/0.942':"
            "blue='0/0.015 0.18/0.198 0.52/0.515 0.82/0.802 1/0.918',"
            "selectivecolor=greens='0.26 0.10 -0.24 -0.04':yellows='0.10 0.02 -0.22 0.0':"
            "blues='0.10 0.05 -0.14 0.04':cyans='0.08 0.03 -0.10 0.02':reds='-0.05 0.02 0.06 -0.02',"
            "eq=saturation=0.83:contrast=0.97:gamma=1.01,"
            "colorbalance=rs=-0.012:gs=0.008:bs=0.018:rm=0.022:gm=0.005:bm=-0.018:rh=0.028:gh=0.012:bh=-0.030,"
            "vignette=angle=PI/8.5"
        ),
        "pil_fallback": {"contrast": 0.96, "saturation": 0.84, "brightness": 1.02},
    },
    {
        "look_id": "natgeo_vivid_true",
        "display_name": "NatGeo Vivid True",
        "inspiration": "National Geographic & BBC Earth Modern Documentaries",
        "tagline": "Clean neutral Rec.709 accuracy with luminous azure skies, true-to-life skin tones, and crisp micro-contrast.",
        "best_for": [
            "Blue-sky peaks, coastlines, and vivid natural landscapes",
            "True-to-life traveler portraits and dialogue clips",
            "Modern broadcast documentary finishing without color cast",
        ],
        "palette_hex": ["#131920", "#2F6B4F", "#3A84C8", "#D9A441", "#EEF0F2"],
        "ffmpeg_vf": (
            "curves=m='0/0.012 0.14/0.132 0.48/0.508 0.80/0.828 0.94/0.940 1/0.972':interp=pchip,"
            "colorbalance=rs=-0.004:gs=0.0:bs=0.006:rm=0.008:gm=0.002:bm=-0.004:rh=0.0:gh=0.0:bh=0.0:pl=1,"
            "selectivecolor=correction_method=relative:blues='0.08 -0.02 -0.12 -0.02':"
            "cyans='0.05 -0.02 -0.07 0.0':greens='0.05 -0.05 0.06 0.0':reds='0.0 0.01 0.02 -0.01',"
            "vibrance=intensity=0.20,"
            "unsharp=lx=3:ly=3:la=0.35:cx=3:cy=3:ca=0.0,"
            "vignette=angle=PI/12"
        ),
        "pil_fallback": {"contrast": 1.04, "saturation": 1.12, "brightness": 1.01},
    },
    {
        "look_id": "nordic_slate_prestige",
        "display_name": "Nordic Slate Prestige",
        "inspiration": "Everest (2015), Meru (2015), & Roger Deakins Prestige Thrillers",
        "tagline": "Cool slate-blue shadows, restrained alpine greens, and warm amber-gold skin and alpenglow highlights.",
        "best_for": [
            "Dramatic high-altitude ascents and moody coastlines",
            "Sculpted documentary portraits where warm skin pops against dark rock",
            "Dawn/dusk alpenglow and mist-heavy sequences",
        ],
        "palette_hex": ["#101620", "#273545", "#4D5C5D", "#B88A54", "#D5CFC4"],
        "ffmpeg_vf": (
            "curves=m='0/0.02 0.15/0.12 0.38/0.39 0.66/0.70 0.88/0.905 1/0.975',"
            "colorbalance=rs=-0.095:gs=-0.015:bs=0.115:rm=0.06:gm=0.012:bm=-0.045:rh=0.06:gh=0.02:bh=-0.065,"
            "selectivecolor=greens='0.40 0.08 -0.45 0.32':yellows='0.02 0.03 -0.22 0.14':blues='0.20 0.03 -0.24 0.12',"
            "eq=contrast=1.06:saturation=0.86:gamma=1.02,"
            "vignette=angle=PI/10"
        ),
        "pil_fallback": {"contrast": 1.06, "saturation": 0.86, "brightness": 0.99},
    },
]

BASELINE_GRADE_PRESET: dict[str, Any] = {
    "look_id": "cinema_doc_default",
    "display_name": "Cinema Doc Baseline (v0.2 Warm Film)",
    "inspiration": "Legacy Trip Cinema v0.2 Default Warm Film Baseline",
    "tagline": "Simple contrast + gentle warm shift baseline for A/B comparison against controlled film curves.",
    "best_for": ["A/B comparison against v0.3 controlled-exposure presets"],
    "palette_hex": ["#0F1115", "#3A404D", "#7A9E9F", "#D4AF37", "#F5F2EB"],
    "ffmpeg_vf": "eq=contrast=1.06:saturation=1.06:gamma=1.02,colorbalance=rs=0.05:gs=0.02:bs=-0.05:rm=0.03:bm=-0.03",
    "pil_fallback": {"contrast": 1.06, "saturation": 1.06, "brightness": 1.01},
}


def _has_ffmpeg() -> bool:
    try:
        proc = subprocess.run(["ffmpeg", "-version"], capture_output=True, timeout=5, check=False)
        return proc.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return False


def _probe_filters() -> set[str]:
    try:
        proc = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True, timeout=8, check=False)
        return set(re.findall(r"\b(zscale|tonemap)\b", proc.stdout or ""))
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return set()


def _probe_video_transfer_and_dur(path: Path) -> tuple[str, float]:
    """Return `(color_transfer, duration_sec)` for a video clip via ffprobe."""
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(path)],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return "", 2.0
        data = json.loads(proc.stdout)
        v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
        transfer = (v.get("color_transfer") or "").lower()
        dur_raw = v.get("duration") or (data.get("format") or {}).get("duration")
        dur = float(dur_raw) if dur_raw is not None else 2.0
        return transfer, max(0.2, dur)
    except Exception:  # noqa: BLE001
        return "", 2.0


def _hdr_decode_prefix(transfer: str, avail_filters: set[str]) -> str:
    if transfer == "smpte2084":
        if "zscale" in avail_filters and "tonemap" in avail_filters:
            return PQ_TO_SDR_MOBIUS + ","
        if "zscale" in avail_filters:
            return "zscale=pin=bt2020:min=bt2020nc:p=bt709:m=bt709:r=tv,format=yuv420p,eq=gamma=0.92:brightness=-0.03,"
        return "format=yuv420p,eq=gamma=0.92:brightness=-0.03,"
    if transfer == "arib-std-b67":
        if "zscale" in avail_filters:
            return HLG_TO_SDR_ZSCALE + ","
        return "format=yuv420p,eq=gamma=0.95:brightness=-0.02,"
    return ""


def _decode_upright_frame_pil(src: Path, avail_filters: set[str], use_ffmpeg: bool) -> Any:
    """Decode any photo OR video file to an upright Rec.709 RGB Pillow Image."""
    from PIL import Image, ImageOps  # type: ignore

    if src.suffix.lower() in VIDEO_EXTS:
        if not use_ffmpeg:
            raise RuntimeError(f"FFmpeg is required to decode video input for Style Preview: {src}")
        transfer, dur = _probe_video_transfer_and_dur(src)
        sample_t = min(max(0.0, dur - 0.1), max(0.0, min(dur * 0.35, 1.5)))
        hdr_prefix = _hdr_decode_prefix(transfer, avail_filters)
        vf = f"{hdr_prefix}format=rgb24"
        with tempfile.TemporaryDirectory(prefix="trip_prev_dec_") as tmp_s:
            out_png = Path(tmp_s) / "frame.png"
            proc = subprocess.run(
                [
                    "ffmpeg", "-y", "-ss", f"{sample_t:.3f}", "-i", str(src),
                    "-frames:v", "1", "-vf", vf, str(out_png),
                ],
                capture_output=True,
                timeout=30,
                check=False,
            )
            if proc.returncode != 0 or not out_png.is_file():
                raise RuntimeError(f"Failed to decode video frame from {src}: {proc.stderr.decode(errors='ignore')}")
            with Image.open(out_png) as im:
                return im.convert("RGB").copy()

    with Image.open(src) as img:
        return ImageOps.exif_transpose(img).convert("RGB").copy()


def _apply_style_grade_pil(img: Any, style_pack: dict[str, Any], use_ffmpeg: bool) -> Any:
    """Apply the Style Pack's FFmpeg color grade (with Pillow fallback) to an RGB Image."""
    from PIL import Image, ImageEnhance  # type: ignore

    grade = style_pack.get("color_grade") or {}
    ffmpeg_vf = str(grade.get("ffmpeg_vf") or "").strip()

    if use_ffmpeg and ffmpeg_vf:
        with tempfile.TemporaryDirectory(prefix="trip_prev_grade_") as tmp_s:
            tmp_dir = Path(tmp_s)
            in_png = tmp_dir / "in.png"
            out_png = tmp_dir / "out.png"
            img.save(in_png, format="PNG")
            proc = subprocess.run(
                [
                    "ffmpeg", "-y", "-i", str(in_png),
                    "-vf", f"{ffmpeg_vf},format=rgb24",
                    "-frames:v", "1", str(out_png),
                ],
                capture_output=True,
                timeout=20,
                check=False,
            )
            if proc.returncode == 0 and out_png.is_file():
                with Image.open(out_png) as graded:
                    return graded.convert("RGB").copy()

    ci = grade.get("coreimage") or {}
    out = img.copy()
    contrast = float(ci.get("contrast", 1.04))
    sat = float(ci.get("saturation", 1.04))
    bright = 1.0 + float(ci.get("brightness", 0.0))
    out = ImageEnhance.Contrast(out).enhance(max(0.5, min(1.8, contrast)))
    out = ImageEnhance.Color(out).enhance(max(0.2, min(1.8, sat)))
    out = ImageEnhance.Brightness(out).enhance(max(0.5, min(1.5, bright)))
    return out


def _hex_rgb(hex_str: str, fallback: tuple[int, int, int] = (15, 17, 21)) -> tuple[int, int, int]:
    cleaned = str(hex_str or "").strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(c * 2 for c in cleaned)
    if len(cleaned) != 6:
        return fallback
    try:
        return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
    except ValueError:
        return fallback


def _is_light(rgb: tuple[int, int, int]) -> bool:
    return (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) > 145.0


def _load_font(size: int, kind: str = "sans") -> Any:
    """Resolve a clean system font across Linux and macOS."""
    from PIL import ImageFont  # type: ignore

    pools = {
        "serif": [
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
            "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
            "/System/Library/Fonts/Supplemental/Baskerville.ttc",
        ],
        "mono": [
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeMonoBold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeMono.ttf",
            "/System/Library/Fonts/Menlo.ttc",
        ],
        "sans": [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/System/Library/Fonts/HelveticaNeue.ttc",
            "/System/Library/Fonts/SFNS.ttf",
        ],
        "sans_reg": [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/System/Library/Fonts/HelveticaNeue.ttc",
        ],
    }
    for cand in pools.get(kind, pools["sans"]):
        if Path(cand).is_file():
            try:
                return ImageFont.truetype(cand, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _fit_cover_anchor(img: Any, tw: int, th: int, fx: float = 0.5, fy: float = 0.4) -> Any:
    """Resize and crop RGB image to cover (tw, th) anchored at (fx, fy)."""
    from PIL import Image  # type: ignore

    resample = getattr(Image, "Resampling", Image).LANCZOS
    iw, ih = img.size
    scale = max(tw / max(1, iw), th / max(1, ih))
    nw, nh = max(tw, int(round(iw * scale))), max(th, int(round(ih * scale)))
    resized = img.resize((nw, nh), resample)
    cx = int(round(nw * fx - tw / 2.0))
    cy = int(round(nh * fy - th / 2.0))
    cx = max(0, min(nw - tw, cx))
    cy = max(0, min(nh - th, cy))
    return resized.crop((cx, cy, cx + tw, cy + th))


def _paste_rounded(canvas: Any, img: Any, pos: tuple[int, int], radius: int = 0) -> None:
    from PIL import Image, ImageDraw  # type: ignore

    if radius <= 1:
        canvas.paste(img, pos)
        return
    mask = Image.new("L", img.size, 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle([0, 0, img.width - 1, img.height - 1], radius=radius, fill=255)
    canvas.paste(img, pos, mask)


def _render_style_preview_card(
    style_pack: dict[str, Any],
    hero_raw: Any,
    pa_raw: Any,
    pb_raw: Any,
    trip_title: str,
    out_path: Path,
    use_ffmpeg: bool,
) -> Path:
    """Render a 1280x720 Style-Pack Carousel PNG matching macos_style_previews.jxa layout."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter  # type: ignore

    w, h = 1280, 720
    footer_h = 56
    body_h = h - footer_h  # 664
    left_w = 768           # 60%
    right_w = w - left_w   # 512 (40%)

    pal = style_pack.get("palette") or {}
    typo = style_pack.get("typography") or {}
    tex = style_pack.get("textures") or {}
    lay = style_pack.get("layouts") or {}
    cards = style_pack.get("cards") or {}
    trans = style_pack.get("transitions") or {}
    pacing = style_pack.get("pacing_rules") or {}

    bg_rgb = _hex_rgb(pal.get("bg", "#0F1115"))
    surf_rgb = _hex_rgb(pal.get("surface", "#181B22"))
    txt_rgb = _hex_rgb(pal.get("text_primary", "#F5F2EB"))
    muted_rgb = _hex_rgb(pal.get("text_secondary", "#B9B2A3"))
    accent_rgb = _hex_rgb(pal.get("accent", "#D4AF37"))
    border_rgb = _hex_rgb(pal.get("border", "#2E333D"))

    hero_g = _apply_style_grade_pil(hero_raw, style_pack, use_ffmpeg)
    pa_g = _apply_style_grade_pil(pa_raw, style_pack, use_ffmpeg)
    pb_g = _apply_style_grade_pil(pb_raw, style_pack, use_ffmpeg)

    canvas = Image.new("RGBA", (w, h), (*bg_rgb, 255))

    # ---- Left 60% (768x664): Graded hero + styled title overlay ----
    frame_style = str(tex.get("frame_style") or "editorial_clean")
    letterbox_ratio = float(tex.get("letterbox_ratio") or 0.0)
    pad_l = 22 if frame_style == "postcard_matte" else 0
    hero_panel = _fit_cover_anchor(hero_g, left_w - 2 * pad_l, body_h - 2 * pad_l, fx=0.5, fy=0.45).convert("RGBA")

    # Subtle legibility gradient scrim over hero center/bottom
    scrim = Image.new("RGBA", hero_panel.size, (10, 12, 16, 78))
    hero_panel = Image.alpha_composite(hero_panel, scrim)
    canvas.alpha_composite(hero_panel, (pad_l, pad_l))

    draw = ImageDraw.Draw(canvas)

    if letterbox_ratio > 1.85:
        active_h = int(round(left_w / letterbox_ratio))
        bar_h = max(0, (body_h - active_h) // 2)
        if bar_h > 4:
            draw.rectangle([0, 0, left_w - 1, bar_h], fill=(8, 9, 12, 255))
            draw.rectangle([0, body_h - bar_h, left_w - 1, body_h - 1], fill=(8, 9, 12, 255))

    # Title typography based on Style Pack
    display_css = str(typo.get("display_css") or "").lower()
    disp_kind = "mono" if "mono" in display_css or "typewriter" in display_css else ("serif" if "serif" in display_css else "sans")
    f_eyebrow = _load_font(16, "mono" if disp_kind == "mono" else "sans")
    f_title = _load_font(48 if len(trip_title) <= 22 else 38, disp_kind)
    f_sub = _load_font(18, "sans_reg")

    eyebrow_txt = "CHAPTER I  ·  STYLE PREVIEW" if cards.get("use_roman_numerals") else "CHAPTER 01  ·  STYLE PREVIEW"
    title_txt = trip_title.upper() if typo.get("display_uppercase") else trip_title
    tagline_txt = str(style_pack.get("tagline") or "")[:64]

    # Subtle dark card backing when text_primary is light on bright photos, or light pill when style is light pop
    use_light_text = True
    title_fill = (250, 248, 243, 255) if use_light_text else (*txt_rgb, 255)
    sub_fill = (232, 227, 218, 235)

    def _center_left(y: int, text: str, font: Any, fill: tuple[int, int, int, int]) -> None:
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        x = max(24, int((left_w - tw) / 2))
        draw.text((x + 2, y + 2), text, font=font, fill=(0, 0, 0, 140))
        draw.text((x, y), text, font=font, fill=fill)

    draw.rectangle([24, 24, left_w - 24, body_h - 24], outline=(*accent_rgb, 110), width=2)
    _center_left(int(body_h * 0.36), eyebrow_txt, f_eyebrow, (*accent_rgb, 248))
    _center_left(int(body_h * 0.43), title_txt, f_title, title_fill)
    if cards.get("show_divider_rule", True):
        draw.line([(left_w // 2 - 84, int(body_h * 0.56)), (left_w // 2 + 84, int(body_h * 0.56))], fill=(*accent_rgb, 235), width=2)
    if tagline_txt:
        _center_left(int(body_h * 0.60), tagline_txt, f_sub, sub_fill)

    # Vertical separator between Left 60% and Right 40%
    draw.line([(left_w, 0), (left_w, body_h)], fill=(*border_rgb, 255), width=2)

    # ---- Right 40% (512x664): Portrait layout preview ----
    def_layout = str(lay.get("default_portrait_layout") or "split_diptych_pair")
    gutter = max(8, min(20, int(lay.get("gutter_px", 12))))
    radius = max(0, min(20, int(lay.get("corner_radius_px", 0))))
    rx0, ry0 = left_w + 18, 18
    rw, rh = right_w - 36, body_h - 36

    if def_layout == "polaroid_stack":
        # Two staggered tilted Polaroid prints on warm kraft/bg canvas
        for idx, (p_img, angle, dx, dy, cap) in enumerate(
            [(pa_g, -4.5, rx0 + 18, ry0 + 28, "DAY 01"), (pb_g, 4.0, rx0 + 178, ry0 + 205, "DAY 02")]
        ):
            cw, ch = 268, 356
            b = 16
            iw, ih = cw - 2 * b, 268
            card = Image.new("RGBA", (cw, ch), (250, 247, 242, 255))
            fit = _fit_cover_anchor(p_img, iw, ih, fx=0.5, fy=0.35).convert("RGBA")
            card.paste(fit, (b, b))
            cdraw = ImageDraw.Draw(card)
            cdraw.rectangle([0, 0, cw - 1, ch - 1], outline=(215, 206, 192, 255), width=2)
            cdraw.text((b + 4, b + ih + 22), cap, font=_load_font(16, "mono"), fill=(65, 58, 50, 255))
            rot = card.rotate(angle, resample=getattr(Image, "Resampling", Image).BICUBIC, expand=True)
            canvas.alpha_composite(rot, (dx, dy))
    elif def_layout == "bento_living_grid":
        # Asymmetric Bento: left tall portrait + right 2 stacked tiles with hairlines
        lw = int((rw - gutter) * 0.56)
        rw2 = rw - lw - gutter
        th = (rh - gutter) // 2
        bh = rh - th - gutter
        t0 = _fit_cover_anchor(pa_g, lw, rh, fx=0.5, fy=0.35)
        t1 = _fit_cover_anchor(pb_g, rw2, th, fx=0.5, fy=0.35)
        t2 = _fit_cover_anchor(hero_g, rw2, bh, fx=0.5, fy=0.5)
        _paste_rounded(canvas, t0, (rx0, ry0), radius=radius or 12)
        _paste_rounded(canvas, t1, (rx0 + lw + gutter, ry0), radius=radius or 12)
        _paste_rounded(canvas, t2, (rx0 + lw + gutter, ry0 + th + gutter), radius=radius or 12)
        draw.rounded_rectangle([rx0, ry0, rx0 + lw, ry0 + rh], radius=radius or 12, outline=(*border_rgb, 255), width=2)
        draw.rounded_rectangle([rx0 + lw + gutter, ry0, rx0 + rw, ry0 + th], radius=radius or 12, outline=(*border_rgb, 255), width=2)
        draw.rounded_rectangle([rx0 + lw + gutter, ry0 + th + gutter, rx0 + rw, ry0 + rh], radius=radius or 12, outline=(*border_rgb, 255), width=2)
    elif def_layout == "super8_frame":
        # Rounded Super 8 overscan matte + retro date stamp
        draw.rectangle([left_w + 2, 0, w, body_h], fill=(12, 10, 9, 255))
        gw, gh = rw - 24, int((rw - 24) * 1.12)
        gh = min(rh - 64, gh)
        gx, gy = rx0 + (rw - gw) // 2, ry0 + (rh - gh) // 2
        gate = _fit_cover_anchor(pa_g, gw, gh, fx=0.5, fy=0.35)
        _paste_rounded(canvas, gate, (gx, gy), radius=24)
        draw.rounded_rectangle([gx, gy, gx + gw, gy + gh], radius=24, outline=(*accent_rgb, 140), width=2)
        draw.text((gx + 18, gy + gh - 34), "SUPER 8  ·  18FPS", font=_load_font(15, "mono"), fill=(238, 152, 74, 240))
    elif def_layout == "triptych_3up_video":
        g3 = max(6, gutter // 2)
        cw = (rw - 2 * g3) // 3
        for idx, p_img in enumerate((pa_g, hero_g, pb_g)):
            tx = rx0 + idx * (cw + g3)
            tile = _fit_cover_anchor(p_img, cw, rh, fx=0.5, fy=0.35)
            _paste_rounded(canvas, tile, (tx, ry0), radius=radius)
    elif def_layout == "blurred_bg_pillarbox":
        bg = _fit_cover_anchor(pa_g, rw, rh, fx=0.5, fy=0.5).filter(ImageFilter.GaussianBlur(radius=20))
        bg = ImageEnhance.Brightness(bg).enhance(0.65)
        canvas.paste(bg, (rx0, ry0))
        fg_w = int(rh * 9 / 16)
        fg = _fit_cover_anchor(pa_g, min(rw - 24, fg_w), rh, fx=0.5, fy=0.35)
        canvas.paste(fg, (rx0 + (rw - fg.width) // 2, ry0))
    else:
        # split_2up_video / split_diptych_pair
        cw = (rw - gutter) // 2
        t0 = _fit_cover_anchor(pa_g, cw, rh, fx=0.5, fy=0.35)
        t1 = _fit_cover_anchor(pb_g, rw - cw - gutter, rh, fx=0.5, fy=0.35)
        _paste_rounded(canvas, t0, (rx0, ry0), radius=radius)
        _paste_rounded(canvas, t1, (rx0 + cw + gutter, ry0), radius=radius)
        if frame_style == "pop_sticker":
            draw.rounded_rectangle([rx0, ry0, rx0 + cw, ry0 + rh], radius=radius or 12, outline=(*accent_rgb, 255), width=4)
            draw.rounded_rectangle([rx0 + cw + gutter, ry0, rx0 + rw, ry0 + rh], radius=radius or 12, outline=(*border_rgb, 255), width=4)

    # Layout tag pill in top-right corner of right panel
    badge_txt = def_layout.replace("_", " ").upper()
    f_badge = _load_font(12, "mono")
    bb = draw.textbbox((0, 0), badge_txt, font=f_badge)
    bw, bh_t = (bb[2] - bb[0]) + 18, (bb[3] - bb[1]) + 10
    bx0, by0 = w - 26 - bw, 26
    draw.rounded_rectangle([bx0, by0, bx0 + bw, by0 + bh_t], radius=6, fill=(14, 16, 22, 215), outline=(*accent_rgb, 180), width=1)
    draw.text((bx0 + 9, by0 + 4), badge_txt, font=f_badge, fill=(246, 244, 238, 255))

    # ---- Footer (1280x56): Swatches, display name, BPM, and transition signature ----
    draw.rectangle([0, body_h, w, h], fill=(*surf_rgb, 255))
    draw.line([(0, body_h), (w, body_h)], fill=(*border_rgb, 255), width=2)

    footer_txt_rgb = (24, 24, 28) if _is_light(surf_rgb) else (246, 244, 238)
    footer_muted_rgb = (82, 78, 72) if _is_light(surf_rgb) else (182, 178, 170)

    swatches = pal.get("swatches") or [pal.get("bg", "#0F1115"), pal.get("accent", "#D4AF37")]
    sx = 22
    for sw in swatches[:5]:
        s_rgb = _hex_rgb(sw)
        draw.rounded_rectangle([sx, body_h + 14, sx + 28, body_h + 42], radius=5, fill=(*s_rgb, 255), outline=(*border_rgb, 255), width=1)
        sx += 34

    style_name = str(style_pack.get("display_name") or style_pack.get("style_id") or "Style Pack")
    style_id = str(style_pack.get("style_id") or "")
    f_name = _load_font(20, "sans")
    f_meta = _load_font(15, "mono")

    draw.text((sx + 14, body_h + 16), style_name, font=f_name, fill=(*footer_txt_rgb, 255))
    name_bb = draw.textbbox((sx + 14, body_h + 16), style_name, font=f_name)
    draw.text((name_bb[2] + 12, body_h + 20), f"[{style_id}]", font=f_meta, fill=(*accent_rgb, 255))

    bpm_lbl = str(pacing.get("target_bpm_label") or "80-110 BPM")
    trans_lbl = str(trans.get("signature_label") or "Cuts + Dissolves")
    right_meta = f"{bpm_lbl}  |  {trans_lbl}"
    rm_bb = draw.textbbox((0, 0), right_meta, font=f_meta)
    draw.text((w - 22 - (rm_bb[2] - rm_bb[0]), body_h + 20), right_meta, font=f_meta, fill=(*footer_muted_rgb, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, format="PNG")
    return out_path


# ---- Legacy v0.1.0 look helpers (preserved when --style-ids is omitted) ----

def _render_look_ffmpeg(src: Path, dst: Path, vf: str) -> bool:
    cmd = ["ffmpeg", "-y", "-i", str(src), "-vf", vf, "-frames:v", "1", "-q:v", "3", str(dst)]
    proc = subprocess.run(cmd, capture_output=True, timeout=20, check=False)
    return proc.returncode == 0 and dst.exists()


def _render_look_pil(src: Path, dst: Path, recipe: dict[str, Any]) -> bool:
    try:
        from PIL import Image, ImageEnhance, ImageOps  # type: ignore

        with Image.open(src) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")
            img = ImageOps.fit(img, (960, 540), method=Image.Resampling.LANCZOS)
            r_m, g_m, b_m = recipe["pil_matrix"]
            r, g, b = img.split()
            r = r.point(lambda v: min(255, int(v * r_m)))
            g = g.point(lambda v: min(255, int(v * g_m)))
            b = b.point(lambda v: min(255, int(v * b_m)))
            merged = Image.merge("RGB", (r, g, b))
            merged = ImageEnhance.Contrast(merged).enhance(recipe["pil_contrast"])
            merged.save(dst, quality=90)
        return True
    except Exception:  # noqa: BLE001
        return False


def _render_vertical_comparison(
    portrait_a: Path,
    portrait_b: Path,
    out_path: Path,
    use_ffmpeg: bool,
) -> bool:
    """Create a 2-up 16:9 strip comparing split_diptych_pair vs blurred_bg_pillarbox."""
    if use_ffmpeg:
        filter_complex = (
            "[0:v]scale=480:540:force_original_aspect_ratio=increase,crop=480:540[da];"
            "[1:v]scale=480:540:force_original_aspect_ratio=increase,crop=480:540[db];"
            "[da][db]hstack=inputs=2[diptych];"
            "[0:v]scale=960:540:force_original_aspect_ratio=increase,crop=960:540,gblur=sigma=24,eq=brightness=-0.12[bg];"
            "[0:v]scale=-2:540[fg];"
            "[bg][fg]overlay=(W-w)/2:(H-h)/2[pillar];"
            "[diptych][pillar]hstack=inputs=2[out]"
        )
        cmd = [
            "ffmpeg", "-y", "-i", str(portrait_a), "-i", str(portrait_b),
            "-filter_complex", filter_complex, "-map", "[out]",
            "-frames:v", "1", "-q:v", "3", str(out_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=25, check=False)
        if proc.returncode == 0 and out_path.exists():
            return True

    try:
        from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps  # type: ignore

        with Image.open(portrait_a) as ia, Image.open(portrait_b) as ib:
            a = ImageOps.exif_transpose(ia).convert("RGB")
            b = ImageOps.exif_transpose(ib).convert("RGB")

        strip = Image.new("RGB", (1920, 540), (16, 16, 20))
        strip.paste(ImageOps.fit(a, (478, 540)), (0, 0))
        strip.paste(ImageOps.fit(b, (478, 540)), (482, 0))

        bg = ImageOps.fit(a, (960, 540)).filter(ImageFilter.GaussianBlur(radius=18))
        bg = ImageEnhance.Brightness(bg).enhance(0.65)
        fg = a.copy()
        fg.thumbnail((960, 540))
        bg.paste(fg, ((960 - fg.width) // 2, (540 - fg.height) // 2))
        strip.paste(bg, (960, 0))

        draw = ImageDraw.Draw(strip)
        draw.rectangle([16, 16, 300, 48], fill=(12, 12, 16))
        draw.text((24, 24), "A: Split Diptych Pair", fill=(240, 240, 245))
        draw.rectangle([976, 16, 1300, 48], fill=(12, 12, 16))
        draw.text((984, 24), "B: Blurred BG Pillarbox", fill=(240, 240, 245))
        strip.save(out_path, quality=90)
        return True
    except Exception:  # noqa: BLE001
        return False


def _pick_from_manifest(
    manifest_path: Path,
    allow_videos: bool = True,
) -> tuple[Path | None, Path | None, Path | None]:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    raw_assets = [
        a for a in data.get("assets", [])
        if not a.get("excluded_by_user")
        and (allow_videos or a.get("media_type") == "photo")
        and a.get("source_path")
        and Path(str(a["source_path"])).expanduser().is_file()
    ]
    if not raw_assets:
        return None, None, None
    # Prefer user-pinned assets first, then photos/videos cleanly
    ordered = sorted(raw_assets, key=lambda a: (0 if a.get("locked_by_user") else 1, 0 if a.get("media_type") == "photo" else 1))
    landscapes = [Path(a["source_path"]).expanduser().resolve() for a in ordered if a.get("orientation") == "landscape"]
    portraits = [Path(a["source_path"]).expanduser().resolve() for a in ordered if a.get("orientation") == "portrait"]
    hero = landscapes[0] if landscapes else Path(ordered[0]["source_path"]).expanduser().resolve()
    pa = portraits[0] if portraits else hero
    pb = portraits[1] if len(portraits) > 1 else pa
    return hero, pa, pb


# ---- v0.3.0 Gate 2B Color-Grade Variants helpers ----

SIGNALSTATS_KV_RE = re.compile(r"lavfi\.signalstats\.([A-Z]+)=([0-9.\-]+)")


def _pick_grade_refs_from_manifest(
    manifest_path: Path,
) -> dict[str, Path | None]:
    """Auto-pick 4 diverse reference frames (landscape, skin, highlights, video) from manifest.json."""
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    assets = [
        a for a in data.get("assets", [])
        if not a.get("excluded_by_user")
        and a.get("source_path")
        and Path(str(a["source_path"])).expanduser().is_file()
    ]
    if not assets:
        return {"landscape": None, "skin": None, "highlights": None, "video": None}

    used: set[str] = set()

    def _pick(candidates: list[dict[str, Any]], allow_reuse: bool = False) -> Path | None:
        for a in candidates:
            sp = str(Path(str(a["source_path"])).expanduser().resolve())
            if allow_reuse or sp not in used:
                used.add(sp)
                return Path(sp)
        return None

    ordered = sorted(
        assets,
        key=lambda a: (0 if a.get("locked_by_user") else 1, a.get("index", 999999)),
    )
    photos = [a for a in ordered if a.get("media_type") == "photo"]
    videos = [a for a in ordered if a.get("media_type") == "video"]

    # 1. Landscape: prefer landscape photo (not human closeup), fallback any landscape, then first asset
    ref_landscape = (
        _pick([a for a in photos if a.get("orientation") == "landscape" and not a.get("has_human_closeup")])
        or _pick([a for a in ordered if a.get("orientation") == "landscape"])
        or _pick(ordered)
    )

    # 2. Skin / Portrait: prefer human closeup, then portrait photo/video, then mid-timeline shot
    mid_idx = len(ordered) // 2
    mid_ordered = ordered[mid_idx:] + ordered[:mid_idx]
    ref_skin = (
        _pick([a for a in ordered if a.get("has_human_closeup")])
        or _pick([a for a in photos if a.get("orientation") == "portrait"])
        or _pick([a for a in ordered if a.get("orientation") == "portrait"])
        or _pick(mid_ordered)
        or _pick(ordered, allow_reuse=True)
    )

    # 3. Highlights / Sky: prefer highest-altitude asset, else distinct later-trip landscape photo/video
    alt_sorted = sorted(
        ordered,
        key=lambda a: (
            0 if (a.get("verified_altitude_m") or a.get("altitude_m")) is not None else 1,
            -float(a.get("verified_altitude_m") or a.get("altitude_m") or 0.0),
            0 if a.get("orientation") == "landscape" else 1,
        ),
    )
    ref_highlights = (
        _pick([a for a in alt_sorted if (a.get("verified_altitude_m") or a.get("altitude_m")) is not None])
        or _pick([a for a in reversed(photos) if a.get("orientation") == "landscape"])
        or _pick(list(reversed(ordered)))
        or _pick(ordered, allow_reuse=True)
    )

    # 4. Video frame: prefer landscape video (high-res first), then any video, else distinct asset
    vid_sorted = sorted(
        videos,
        key=lambda a: (
            0 if a.get("orientation") == "landscape" else 1,
            -((a.get("width") or 0) * (a.get("height") or 0)),
        ),
    )
    ref_video = (
        _pick(vid_sorted)
        or _pick(vid_sorted, allow_reuse=True)
        or _pick(ordered)
        or _pick(ordered, allow_reuse=True)
    )

    return {
        "landscape": ref_landscape,
        "skin": ref_skin,
        "highlights": ref_highlights,
        "video": ref_video,
    }


def _estimate_signalstats_pil(img: Any) -> dict[str, float]:
    """Compute approximate TV-range Rec.709 Y/SAT signalstats via Pillow when FFmpeg is absent."""
    sample = img.convert("RGB").copy()
    sample.thumbnail((320, 180))
    get_px = getattr(sample, "get_flattened_data", None) or sample.getdata
    pixels = list(get_px())
    if not pixels:
        return {"YMIN": 16.0, "YLOW": 16.0, "YAVG": 128.0, "YHIGH": 235.0, "YMAX": 235.0, "SATAVG": 0.0, "SATMAX": 0.0}

    ys: list[float] = []
    sats: list[float] = []
    for r, g, b in pixels:
        # Rec.709 limited-range Y, Cb, Cr
        y = 16.0 + (0.182586 * r + 0.614231 * g + 0.062007 * b)
        cb = -0.100644 * r - 0.338572 * g + 0.439216 * b
        cr = 0.439216 * r - 0.398942 * g - 0.040274 * b
        sat = math.hypot(cb, cr)
        ys.append(y)
        sats.append(sat)

    ys.sort()
    n = len(ys)
    return {
        "YMIN": round(ys[0], 2),
        "YLOW": round(ys[int(0.10 * (n - 1))], 2),
        "YAVG": round(sum(ys) / n, 2),
        "YHIGH": round(ys[int(0.90 * (n - 1))], 2),
        "YMAX": round(ys[-1], 2),
        "SATAVG": round(sum(sats) / n, 2),
        "SATMAX": round(max(sats), 2),
    }


def _grade_frame_and_measure_signalstats(
    raw_img: Any,
    preset: dict[str, Any],
    use_ffmpeg: bool,
) -> tuple[Any, dict[str, float]]:
    """Apply preset ffmpeg_vf (or Pillow fallback) and return `(graded_rgb_image, signalstats_dict)`."""
    from PIL import Image, ImageEnhance  # type: ignore

    ffmpeg_vf = str(preset.get("ffmpeg_vf") or "").strip()
    if use_ffmpeg and ffmpeg_vf:
        with tempfile.TemporaryDirectory(prefix="trip_grade_var_") as tmp_s:
            tmp_dir = Path(tmp_s)
            in_png = tmp_dir / "in.png"
            out_png = tmp_dir / "out.png"
            # Pre-fit to 1280x720 max for fast deterministic grading and telemetry
            work = raw_img.copy()
            if max(work.size) > 1280:
                work.thumbnail((1280, 1280), getattr(Image, "Resampling", Image).LANCZOS)
            work.save(in_png, format="PNG")

            # Convert graded frame to Rec.709 TV-range yuv420p (matching MP4 delivery) before signalstats
            vf = f"{ffmpeg_vf},scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,signalstats,metadata=mode=print"
            proc = subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(in_png),
                    "-vf",
                    vf,
                    "-frames:v",
                    "1",
                    str(out_png),
                ],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode == 0 and out_png.is_file():
                stats: dict[str, float] = {}
                combined_log = (proc.stderr or "") + "\n" + (proc.stdout or "")
                for key, val_s in SIGNALSTATS_KV_RE.findall(combined_log):
                    if key in {"YMIN", "YLOW", "YAVG", "YHIGH", "YMAX", "UAVG", "VAVG", "SATAVG", "SATMAX", "BRNG"}:
                        try:
                            stats[key] = round(float(val_s), 2)
                        except ValueError:
                            pass
                with Image.open(out_png) as graded:
                    graded_rgb = graded.convert("RGB").copy()
                if "YAVG" not in stats or "YMAX" not in stats:
                    stats.update(_estimate_signalstats_pil(graded_rgb))
                return graded_rgb, stats

    # Pillow fallback if FFmpeg is unavailable or filter chain failed
    fb = preset.get("pil_fallback") or {}
    out = raw_img.copy()
    out = ImageEnhance.Contrast(out).enhance(float(fb.get("contrast", 1.04)))
    out = ImageEnhance.Color(out).enhance(float(fb.get("saturation", 1.00)))
    out = ImageEnhance.Brightness(out).enhance(float(fb.get("brightness", 1.00)))
    return out, _estimate_signalstats_pil(out)


def _render_grade_variant_card_1920x1080(
    look_index: int,
    preset: dict[str, Any],
    panels: list[tuple[str, str, Any, dict[str, float]]],
    agg_stats: dict[str, float],
    clipping_pass: bool,
    out_path: Path,
) -> Path:
    """Render a crisp 1920x1080 2x2 Gate 2B Color-Grade Comparison Card matching reference telemetry layout."""
    from PIL import Image, ImageDraw  # type: ignore

    w, h = 1920, 1080
    hdr_h = 56
    ftr_h = 54
    grid_h = h - hdr_h - ftr_h  # 970
    gap = 2
    cell_w = (w - gap) // 2     # 959
    cell_h = (grid_h - gap) // 2  # 484

    canvas = Image.new("RGBA", (w, h), (12, 14, 18, 255))
    draw = ImageDraw.Draw(canvas)

    # ---- Top Header Bar (1920x56) ----
    draw.rectangle([0, 0, w, hdr_h], fill=(12, 14, 18, 255))
    draw.line([(0, hdr_h - 1), (w, hdr_h - 1)], fill=(44, 48, 58, 255), width=1)

    display_name = str(preset.get("display_name") or preset.get("look_id") or "Grade Variant").upper()
    inspiration = str(preset.get("inspiration") or "")
    header_txt = f"LOOK {look_index}: {display_name}"
    if inspiration:
        header_txt += f"  |  Inspired by {inspiration}"

    f_hdr = _load_font(23, "sans")
    draw.text((28, 15), header_txt, font=f_hdr, fill=(244, 242, 236, 255))

    swatches = preset.get("palette_hex") or ["#111514", "#494C3E", "#85836C", "#5589CC", "#BFBAA8"]
    n_sw = min(5, len(swatches))
    sw_d = 26
    sw_gap = 10
    sx_start = w - 28 - n_sw * sw_d - max(0, n_sw - 1) * sw_gap
    sy0 = (hdr_h - sw_d) // 2
    for idx_s, sw_hex in enumerate(swatches[:5]):
        sx0 = sx_start + idx_s * (sw_d + sw_gap)
        rgb = _hex_rgb(sw_hex)
        draw.ellipse([sx0, sy0, sx0 + sw_d, sy0 + sw_d], fill=(*rgb, 255), outline=(140, 148, 162, 220), width=2)

    # ---- 2x2 Reference Grid ----
    f_pill = _load_font(14, "sans")
    f_mini = _load_font(13, "mono")
    coords = [
        (0, hdr_h, cell_w, cell_h),
        (cell_w + gap, hdr_h, w - (cell_w + gap), cell_h),
        (0, hdr_h + cell_h + gap, cell_w, grid_h - (cell_h + gap)),
        (cell_w + gap, hdr_h + cell_h + gap, w - (cell_w + gap), grid_h - (cell_h + gap)),
    ]

    for (cx, cy, cw, ch), (_slot_key, panel_label, graded_img, st) in zip(coords, panels[:4]):
        fy_anchor = 0.34 if "SKIN" in panel_label.upper() or "VIDEO" in panel_label.upper() else 0.48
        tile = _fit_cover_anchor(graded_img, cw, ch, fx=0.5, fy=fy_anchor).convert("RGBA")
        canvas.alpha_composite(tile, (cx, cy))

        # Top-left translucent label pill
        bb = draw.textbbox((0, 0), panel_label, font=f_pill)
        pw = (bb[2] - bb[0]) + 22
        ph = (bb[3] - bb[1]) + 12
        px0, py0 = cx + 14, cy + 12
        pill_overlay = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
        pdraw = ImageDraw.Draw(pill_overlay)
        pdraw.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=8, fill=(10, 12, 16, 195), outline=(210, 214, 222, 120), width=1)
        pdraw.text((11, 5), panel_label, font=f_pill, fill=(244, 242, 236, 255))
        canvas.alpha_composite(pill_overlay, (px0, py0))

        # Top-right compact per-frame telemetry pill
        mini_txt = f"Y[{st.get('YMIN', 0):.0f}/{st.get('YAVG', 0):.0f}/{st.get('YMAX', 0):.0f}] SAT[{st.get('SATAVG', 0):.1f}]"
        mbb = draw.textbbox((0, 0), mini_txt, font=f_mini)
        mw = (mbb[2] - mbb[0]) + 16
        mh = (mbb[3] - mbb[1]) + 10
        mx0, my0 = cx + cw - 14 - mw, cy + 12
        mini_ov = Image.new("RGBA", (mw, mh), (0, 0, 0, 0))
        mdraw = ImageDraw.Draw(mini_ov)
        mdraw.rounded_rectangle([0, 0, mw - 1, mh - 1], radius=6, fill=(10, 12, 16, 175), outline=(120, 160, 190, 110), width=1)
        mdraw.text((8, 4), mini_txt, font=f_mini, fill=(176, 214, 242, 245))
        canvas.alpha_composite(mini_ov, (mx0, my0))

    # Crisp 2px grid dividers
    draw.line([(cell_w, hdr_h), (cell_w, hdr_h + grid_h)], fill=(18, 22, 28, 255), width=2)
    draw.line([(0, hdr_h + cell_h), (w, hdr_h + cell_h)], fill=(18, 22, 28, 255), width=2)

    # ---- Bottom Telemetry Bar (1920x54) ----
    ftr_y = h - ftr_h
    draw.rectangle([0, ftr_y, w, h], fill=(11, 13, 17, 255))
    draw.line([(0, ftr_y), (w, ftr_y)], fill=(44, 48, 58, 255), width=1)

    f_tag = _load_font(17, "sans_reg")
    f_tel = _load_font(18, "mono")

    guard_tag = "PASS" if clipping_pass else "CLIP!"
    tel_txt = (
        f"AVG signalstats:  YAVG {agg_stats['YAVG']:.1f}  |  "
        f"YMIN {agg_stats['YMIN']:.0f}  |  YMAX {agg_stats['YMAX']:.0f}  |  "
        f"SATAVG {agg_stats['SATAVG']:.2f}  [{guard_tag}]"
    )
    tbb = draw.textbbox((0, 0), tel_txt, font=f_tel)
    tx = w - 28 - (tbb[2] - tbb[0])
    tel_color = (128, 196, 248, 255) if clipping_pass else (246, 122, 104, 255)
    draw.text((tx, ftr_y + 16), tel_txt, font=f_tel, fill=tel_color)

    tagline = str(preset.get("tagline") or "")
    max_tag_w = max(200, tx - 56)
    while len(tagline) > 12 and (draw.textbbox((0, 0), tagline, font=f_tag)[2]) > max_tag_w:
        tagline = tagline[:-4].rstrip() + "..."
    draw.text((28, ftr_y + 17), tagline, font=f_tag, fill=(216, 214, 206, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, format="JPEG", quality=92)
    return out_path


def _run_grade_variants(
    refs: dict[str, Path],
    out_dir: Path,
    use_ffmpeg: bool,
    avail_filters: set[str],
    variant_ids: list[str] | None = None,
    include_baseline: bool = False,
) -> dict[str, Any]:
    """Render Gate 2B controlled-exposure grade variant JSONs and 1920x1080 2x2 comparison cards."""
    out_dir.mkdir(parents=True, exist_ok=True)

    all_presets: list[dict[str, Any]] = list(GRADE_VARIANT_PRESETS)
    if include_baseline:
        all_presets.append(BASELINE_GRADE_PRESET)

    if variant_ids:
        preset_map = {p["look_id"]: p for p in (GRADE_VARIANT_PRESETS + [BASELINE_GRADE_PRESET])}
        selected_presets: list[dict[str, Any]] = []
        for vid in variant_ids:
            if vid not in preset_map:
                raise SystemExit(f"Error: Unknown grade variant ID '{vid}'. Valid IDs: {', '.join(preset_map)}")
            selected_presets.append(preset_map[vid])
    else:
        selected_presets = all_presets

    slot_specs = [
        ("ref_landscape", "LANDSCAPE & FOLIAGE", refs["landscape"]),
        ("ref_skin", "PORTRAIT & SKIN TONES", refs["skin"]),
        ("ref_highlights", "HIGHLIGHTS & SKY", refs["highlights"]),
        ("ref_video", "VIDEO FRAME", refs["video"]),
    ]

    # Decode each unique reference frame upright in Rec.709 (HLG/PQ-safe) once
    decoded_cache: dict[Path, Any] = {}
    decoded_slots: list[tuple[str, str, Path, Any]] = []
    for slot_key, base_label, ref_path in slot_specs:
        if ref_path not in decoded_cache:
            decoded_cache[ref_path] = _decode_upright_frame_pil(ref_path, avail_filters, use_ffmpeg)
        label = f"{base_label} ({ref_path.name[:24]})"
        decoded_slots.append((slot_key, label, ref_path, decoded_cache[ref_path]))

    variants_report: list[dict[str, Any]] = []
    for idx, preset in enumerate(selected_presets, start=1):
        look_id = preset["look_id"]
        panels: list[tuple[str, str, Any, dict[str, float]]] = []
        per_frame_stats: dict[str, dict[str, float]] = {}

        for slot_key, label, ref_path, raw_img in decoded_slots:
            graded_img, st = _grade_frame_and_measure_signalstats(raw_img, preset, use_ffmpeg=use_ffmpeg)
            panels.append((slot_key, label, graded_img, st))
            per_frame_stats[f"{slot_key}:{ref_path.name}"] = st

        yavgs = [p[3].get("YAVG", 0.0) for p in panels]
        ymins = [p[3].get("YMIN", 16.0) for p in panels]
        ymaxs = [p[3].get("YMAX", 235.0) for p in panels]
        satavgs = [p[3].get("SATAVG", 0.0) for p in panels]
        satmaxs = [p[3].get("SATMAX", 0.0) for p in panels]

        agg_stats = {
            "YAVG": round(sum(yavgs) / max(1, len(yavgs)), 2),
            "YMIN": round(min(ymins) if ymins else 16.0, 2),
            "YMAX": round(max(ymaxs) if ymaxs else 235.0, 2),
            "SATAVG": round(sum(satavgs) / max(1, len(satavgs)), 2),
            "SATMAX": round(max(satmaxs) if satmaxs else 0.0, 2),
        }
        clipping_guard_pass = agg_stats["YMAX"] <= 240.0
        black_floor_pass = agg_stats["YMIN"] < 30.0

        card_path = out_dir / f"card_{look_id}.jpg"
        _render_grade_variant_card_1920x1080(
            look_index=idx,
            preset=preset,
            panels=panels,
            agg_stats=agg_stats,
            clipping_pass=clipping_guard_pass,
            out_path=card_path,
        )

        look_payload = {
            "look_id": look_id,
            "display_name": preset["display_name"],
            "inspiration": preset["inspiration"],
            "tagline": preset["tagline"],
            "best_for": preset["best_for"],
            "palette_hex": preset["palette_hex"],
            "ffmpeg_vf": preset["ffmpeg_vf"],
            "reference_sources": {slot_key: str(ref_path) for slot_key, _, ref_path, _ in decoded_slots},
            "signalstats": {
                "average": agg_stats,
                "clipping_guard_ymax_le_240": clipping_guard_pass,
                "black_floor_guard_ymin_lt_30": black_floor_pass,
                "per_frame": per_frame_stats,
            },
            "card_path": str(card_path),
            "card_dimensions": {"width": 1920, "height": 1080},
        }
        look_json_path = out_dir / f"look_{look_id}.json"
        look_json_path.write_text(json.dumps(look_payload, indent=2) + "\n", encoding="utf-8")

        variants_report.append(
            {
                "look_id": look_id,
                "display_name": preset["display_name"],
                "look_json": str(look_json_path),
                "card_path": str(card_path),
                "width": 1920,
                "height": 1080,
                "signalstats_avg": agg_stats,
                "clipping_guard_ymax_le_240": clipping_guard_pass,
                "status": "ok",
            }
        )

    report = {
        "mode": "grade_variants",
        "renderer": "ffmpeg+pillow" if use_ffmpeg else "pillow-fallback",
        "reference_sources": {k: str(v) for k, v in refs.items()},
        "variant_count": len(variants_report),
        "variants": variants_report,
    }
    (out_dir / "grade_variants.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate Gate 2B Color-Grade Variants (--grade-variants), Gate 2A Style-Pack Carousel (--style-ids), or legacy look previews."
    )
    parser.add_argument(
        "--grade-variants",
        action="store_true",
        help="Run Gate 2B Color-Grade Variant mode rendering 6 controlled-exposure 1920x1080 comparison cards + signalstats JSONs.",
    )
    parser.add_argument(
        "--variant-ids",
        default=None,
        help="Optional comma-separated subset of grade variant IDs for --grade-variants (can include cinema_doc_default).",
    )
    parser.add_argument(
        "--include-baseline",
        action="store_true",
        help="Include optional baseline cinema_doc_default alongside the 6 built-in presets in --grade-variants mode.",
    )
    parser.add_argument("--ref-landscape", help="Explicit landscape/foliage reference photo or video for --grade-variants.")
    parser.add_argument("--ref-skin", help="Explicit portrait/skin-tone reference photo or video for --grade-variants.")
    parser.add_argument("--ref-highlights", help="Explicit bright highlights/snow/sky reference photo or video for --grade-variants.")
    parser.add_argument("--ref-video", help="Explicit video clip reference for --grade-variants.")
    parser.add_argument("--style-ids", help="Comma-separated Style Pack IDs (e.g. cinema_doc,sitcom_cast,kinetic_montage,analog_scrapbook).")
    parser.add_argument("--styles-dir", help="Directory containing <style_id>.json presets (default: ../styles).")
    parser.add_argument("--manifest", help="Path to ./work/manifest.json to auto-pick reference shots or hero/portrait media.")
    parser.add_argument("--hero", "--hero-image", dest="hero", help="Explicit hero photo or video path.")
    parser.add_argument("--portrait-a", help="First portrait photo or video path.")
    parser.add_argument("--portrait-b", help="Second portrait photo or video path.")
    parser.add_argument("--trip-title", default="Trip Cinema", help="Trip title printed on each Style Preview Card.")
    parser.add_argument("--out-dir", default=None, help="Output directory (default: ./work/color_grades, ./work/style_previews, or ./work/look_previews).")
    args = parser.parse_args()

    use_ffmpeg = _has_ffmpeg()
    avail_filters = _probe_filters() if use_ffmpeg else set()

    # ---- v0.3.0 Gate 2B Color-Grade Variants Mode ----
    if args.grade_variants:
        manifest_refs: dict[str, Path | None] = {"landscape": None, "skin": None, "highlights": None, "video": None}
        if args.manifest:
            manifest_refs = _pick_grade_refs_from_manifest(Path(args.manifest).expanduser().resolve())

        ref_landscape = Path(args.ref_landscape).expanduser().resolve() if args.ref_landscape else manifest_refs["landscape"]
        ref_skin = Path(args.ref_skin).expanduser().resolve() if args.ref_skin else manifest_refs["skin"]
        ref_highlights = Path(args.ref_highlights).expanduser().resolve() if args.ref_highlights else manifest_refs["highlights"]
        ref_video = Path(args.ref_video).expanduser().resolve() if args.ref_video else manifest_refs["video"]

        # Fall back cleanly across any provided reference or --hero so partial flags still succeed
        fallback_ref = next(
            (p for p in (ref_landscape, ref_skin, ref_highlights, ref_video, Path(args.hero).expanduser().resolve() if args.hero else None) if p and p.is_file()),
            None,
        )
        if fallback_ref is None:
            raise SystemExit("Error: Provide --manifest or at least one valid --ref-landscape / --ref-skin / --ref-highlights / --ref-video file.")

        refs_resolved = {
            "landscape": ref_landscape if (ref_landscape and ref_landscape.is_file()) else fallback_ref,
            "skin": ref_skin if (ref_skin and ref_skin.is_file()) else fallback_ref,
            "highlights": ref_highlights if (ref_highlights and ref_highlights.is_file()) else fallback_ref,
            "video": ref_video if (ref_video and ref_video.is_file()) else fallback_ref,
        }
        variant_ids = [v.strip() for v in args.variant_ids.split(",") if v.strip()] if args.variant_ids else None
        out_dir = Path(args.out_dir or "./work/color_grades").expanduser().resolve()
        report = _run_grade_variants(
            refs=refs_resolved,
            out_dir=out_dir,
            use_ffmpeg=use_ffmpeg,
            avail_filters=avail_filters,
            variant_ids=variant_ids,
            include_baseline=args.include_baseline,
        )
        print(json.dumps(report, indent=2))
        return 0

    hero = Path(args.hero).expanduser().resolve() if args.hero else None
    pa = Path(args.portrait_a).expanduser().resolve() if args.portrait_a else None
    pb = Path(args.portrait_b).expanduser().resolve() if args.portrait_b else None

    if args.manifest:
        m_hero, m_pa, m_pb = _pick_from_manifest(Path(args.manifest).expanduser().resolve(), allow_videos=bool(args.style_ids))
        hero = hero or m_hero
        pa = pa or m_pa
        pb = pb or m_pb

    if hero is None or not hero.exists():
        raise SystemExit("Error: Provide --hero / --hero-image or a valid --manifest with at least one media file.")

    pa = pa if (pa and pa.exists()) else hero
    pb = pb if (pb and pb.exists()) else pa

    # ---- v0.2.0 4-Card Style-Pack Carousel Mode ----
    if args.style_ids:
        style_ids = [s.strip() for s in args.style_ids.split(",") if s.strip()]
        if not style_ids:
            raise SystemExit("Error: --style-ids must specify at least one Style Pack ID.")
        styles_dir = (
            Path(args.styles_dir).expanduser().resolve()
            if args.styles_dir
            else (Path(__file__).resolve().parent.parent / "styles")
        )
        out_dir = Path(args.out_dir or "./work/style_previews").expanduser().resolve()
        out_dir.mkdir(parents=True, exist_ok=True)

        hero_img = _decode_upright_frame_pil(hero, avail_filters, use_ffmpeg)
        pa_img = _decode_upright_frame_pil(pa, avail_filters, use_ffmpeg)
        pb_img = _decode_upright_frame_pil(pb, avail_filters, use_ffmpeg)

        cards_out: list[dict[str, Any]] = []
        for sid in style_ids:
            sp_path = styles_dir / f"{sid}.json"
            if not sp_path.is_file():
                raise SystemExit(f"Error: Style pack JSON not found: {sp_path}")
            style_pack = json.loads(sp_path.read_text(encoding="utf-8"))
            card_path = out_dir / f"style_{sid}.png"
            _render_style_preview_card(
                style_pack=style_pack,
                hero_raw=hero_img,
                pa_raw=pa_img,
                pb_raw=pb_img,
                trip_title=args.trip_title,
                out_path=card_path,
                use_ffmpeg=use_ffmpeg,
            )
            cards_out.append(
                {
                    "style_id": sid,
                    "display_name": style_pack.get("display_name", sid),
                    "default_portrait_layout": (style_pack.get("layouts") or {}).get("default_portrait_layout"),
                    "target_bpm": (style_pack.get("pacing_rules") or {}).get("target_bpm_label"),
                    "path": str(card_path),
                    "width": 1280,
                    "height": 720,
                    "status": "ok",
                }
            )

        report = {
            "mode": "style_pack_carousel",
            "trip_title": args.trip_title,
            "hero_source": str(hero),
            "portrait_a_source": str(pa),
            "portrait_b_source": str(pb),
            "renderer": "ffmpeg+pillow" if use_ffmpeg else "pillow-fallback",
            "cards": cards_out,
        }
        (out_dir / "style_previews.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 0

    # ---- Legacy v0.1.0 Color-Look Fallback Mode ----
    out_dir = Path(args.out_dir or "./work/look_previews").expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    rendered_looks: list[dict[str, str]] = []
    for key, recipe in LOOK_RECIPES.items():
        dst = out_dir / f"look_{key}.jpg"
        ok = _render_look_ffmpeg(hero, dst, recipe["ffmpeg_vf"]) if use_ffmpeg else _render_look_pil(hero, dst, recipe)
        if not ok and use_ffmpeg:
            ok = _render_look_pil(hero, dst, recipe)
        rendered_looks.append(
            {
                "look_id": key,
                "label": recipe["label"],
                "path": str(dst) if ok else "",
                "status": "ok" if ok else "failed",
            }
        )

    comp_path = out_dir / "vertical_layout_comparison.jpg"
    comp_ok = _render_vertical_comparison(pa, pb, comp_path, use_ffmpeg)

    report = {
        "mode": "legacy_looks",
        "hero_source": str(hero),
        "renderer": "ffmpeg" if use_ffmpeg else "pillow-fallback",
        "looks": rendered_looks,
        "vertical_comparison": str(comp_path) if comp_ok else None,
    }
    (out_dir / "look_previews.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
