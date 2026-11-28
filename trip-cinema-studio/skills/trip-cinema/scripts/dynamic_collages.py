#!/usr/bin/env python3
"""Modern Borderless Dynamic Collage Engine for trip-cinema-studio (v0.3.0).

Renders 1920x1080 (or target width x height) borderless, living-bokeh dynamic
collage MP4 clips using pure Pillow + FFmpeg pipes (zero numpy required), piping
composited RGB frames through the active Style Pack 3D .cube LUT / look_vf and
temporal film grain so color and texture match standard FFmpeg shots 100%.

Templates:
  1. ambient_editorial_diptych  — Living bokeh backdrop + 2 offset glass-rimmed cards
  2. ambient_bento_kinetic      — Living bokeh backdrop + asymmetric 2-4 tile kinetic bento
  3. pip_floating_story         — 100% full-bleed scenic/video plate + floating portrait PiP
  4. cinema_split_top_bottom    — Dual-POV horizontal split + blurred wings + clink gold bloom
  5. dynamic_triptych_motion    — 3 vertical filmstrips with opposing up/down/up slide-ins
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import threading
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps


DYNAMIC_COLLAGE_LAYOUTS: tuple[str, ...] = (
    "ambient_editorial_diptych",
    "ambient_bento_kinetic",
    "pip_floating_story",
    "cinema_split_top_bottom",
    "dynamic_triptych_motion",
)

HLG_TO_SDR_ZSCALE = (
    "zscale=pin=bt2020:min=bt2020nc:p=bt709:m=bt709:r=tv,"
    "format=yuv420p,eq=gamma=0.95:brightness=-0.02"
)
PQ_TO_SDR_MOBIUS = (
    "zscale=tin=smpte2084:pin=bt2020:min=bt2020nc:t=linear:npl=100,"
    "format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=mobius:desat=0,"
    "zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
)

_RESAMPLE_LANCZOS = getattr(Image, "Resampling", Image).LANCZOS
_RESAMPLE_BICUBIC = getattr(Image, "Resampling", Image).BICUBIC
_RESAMPLE_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR


def _clamp(val: float, lo: float, hi: float) -> float:
    return lo if val < lo else (hi if val > hi else val)


def _ease_out_cubic(u: float) -> float:
    u = _clamp(u, 0.0, 1.0)
    inv = 1.0 - u
    return 1.0 - inv * inv * inv


def _ease_in_out_quad(u: float) -> float:
    u = _clamp(u, 0.0, 1.0)
    return 2.0 * u * u if u < 0.5 else 1.0 - ((-2.0 * u + 2.0) ** 2) / 2.0


def _hex_to_rgb(hex_str: str, fallback: tuple[int, int, int] = (212, 175, 55)) -> tuple[int, int, int]:
    cleaned = str(hex_str or "").strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(c * 2 for c in cleaned)
    if len(cleaned) != 6:
        return fallback
    try:
        return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
    except ValueError:
        return fallback


def _parse_focal_anchor(raw: Any, default_y: float = 0.5) -> tuple[float, float]:
    fx, fy = 0.5, default_y
    if isinstance(raw, (list, tuple)) and len(raw) >= 2:
        try:
            fx, fy = float(raw[0]), float(raw[1])
        except (TypeError, ValueError):
            fx, fy = 0.5, default_y
    elif isinstance(raw, dict):
        try:
            fx = float(raw.get("x", 0.5))
            fy = float(raw.get("y", default_y))
        except (TypeError, ValueError):
            fx, fy = 0.5, default_y
    return _clamp(fx, 0.05, 0.95), _clamp(fy, 0.05, 0.95)


def _probe_video_color_info(path: Path) -> dict[str, Any]:
    default_info: dict[str, Any] = {
        "is_hdr": False,
        "color_transfer": "",
        "color_profile": "SDR_Rec709",
    }
    if not path.is_file():
        return default_info
    proc = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", str(path)],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return default_info
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return default_info
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    transfer = (v.get("color_transfer") or "").lower()
    if transfer == "arib-std-b67":
        profile = "HDR_HLG"
    elif transfer == "smpte2084":
        profile = "HDR_PQ"
    else:
        profile = "SDR_Rec709"
    return {
        "is_hdr": profile in {"HDR_HLG", "HDR_PQ"},
        "color_transfer": transfer,
        "color_profile": profile,
    }


def _hdr_to_sdr_prefix(path: Path, avail_filters: set[str], tile_hint: dict[str, Any] | None = None) -> str:
    info = _probe_video_color_info(path)
    transfer = str(info.get("color_transfer") or "").lower()
    profile = str(info.get("color_profile") or "")
    hint_profile = str((tile_hint or {}).get("color_profile") or "")
    hint_is_hdr = bool((tile_hint or {}).get("is_hdr", False))

    if not transfer and hint_profile in {"HDR_HLG", "HDR_PQ"}:
        profile = hint_profile

    if transfer == "smpte2084" or profile == "HDR_PQ":
        if "zscale" in avail_filters and "tonemap" in avail_filters:
            return PQ_TO_SDR_MOBIUS + ","
        if "zscale" in avail_filters:
            return "zscale=pin=bt2020:min=bt2020nc:p=bt709:m=bt709:r=tv,format=yuv420p,eq=gamma=0.92:brightness=-0.03,"
        return "format=yuv420p,eq=gamma=0.92:brightness=-0.03,"

    if transfer == "arib-std-b67" or profile == "HDR_HLG" or bool(info.get("is_hdr")) or hint_is_hdr:
        if "zscale" in avail_filters:
            return HLG_TO_SDR_ZSCALE + ","
        return "format=yuv420p,eq=gamma=0.95:brightness=-0.02,"

    return ""


def _ensure_upright_photo(src_path: Path, proxy_dir: Path | None, max_dim: int = 2560) -> Path:
    """Return a cached 2560px upright proxy if source exceeds max_dim, else src_path."""
    if proxy_dir is None or not src_path.is_file():
        return src_path
    try:
        st = src_path.stat()
        key = hashlib.sha256(
            f"{src_path.resolve()}|{st.st_mtime_ns}|{st.st_size}|{max_dim}".encode("utf-8")
        ).hexdigest()[:16]
        proxy_dir.mkdir(parents=True, exist_ok=True)
        cand_jpg = proxy_dir / f"{src_path.stem}_{key}.jpg"
        if cand_jpg.is_file() and cand_jpg.stat().st_size > 0:
            return cand_jpg
        with Image.open(src_path) as im:
            im_t = ImageOps.exif_transpose(im)
            if max(im_t.width, im_t.height) <= max_dim:
                return src_path
            im_rgb = im_t.convert("RGB")
            im_rgb.thumbnail((max_dim, max_dim), _RESAMPLE_LANCZOS)
            tmp_out = proxy_dir / f".tmp_{os.getpid()}_{threading.get_ident()}_{key}.jpg"
            im_rgb.save(tmp_out, format="JPEG", quality=95, subsampling=0)
            os.replace(tmp_out, cand_jpg)
            return cand_jpg
    except Exception:  # noqa: BLE001
        return src_path


def _load_sans_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/System/Library/Fonts/HelveticaNeue.ttc",
        "/System/Library/Fonts/SFNS.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    ]
    for fp in candidates:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _safe_alpha_paste(dst: Image.Image, src_rgba: Image.Image, x: int, y: int) -> None:
    """Alpha-composite src_rgba onto dst at arbitrary (x, y), clipping cleanly at canvas edges."""
    dw, dh = dst.size
    sw, sh = src_rgba.size
    if x >= dw or y >= dh or x + sw <= 0 or y + sh <= 0:
        return
    sx0 = max(0, -x)
    sy0 = max(0, -y)
    dx0 = max(0, x)
    dy0 = max(0, y)
    cw = min(sw - sx0, dw - dx0)
    ch = min(sh - sy0, dh - dy0)
    if cw <= 0 or ch <= 0:
        return
    if sx0 == 0 and sy0 == 0 and cw == sw and ch == sh:
        patch = src_rgba
    else:
        patch = src_rgba.crop((sx0, sy0, sx0 + cw, sy0 + ch))
    dst.alpha_composite(patch, dest=(dx0, dy0))


def _safe_masked_paste(dst: Image.Image, src_rgb: Image.Image, mask_l: Image.Image, x: int, y: int) -> None:
    """Paste RGB image onto RGBA canvas using L-mode rounded mask, clipping cleanly at edges."""
    dw, dh = dst.size
    sw, sh = src_rgb.size
    if x >= dw or y >= dh or x + sw <= 0 or y + sh <= 0:
        return
    sx0 = max(0, -x)
    sy0 = max(0, -y)
    dx0 = max(0, x)
    dy0 = max(0, y)
    cw = min(sw - sx0, dw - dx0)
    ch = min(sh - sy0, dh - dy0)
    if cw <= 0 or ch <= 0:
        return
    if sx0 == 0 and sy0 == 0 and cw == sw and ch == sh:
        dst.paste(src_rgb, (dx0, dy0), mask_l)
    else:
        box = (sx0, sy0, sx0 + cw, sy0 + ch)
        dst.paste(src_rgb.crop(box), (dx0, dy0), mask_l.crop(box))


class _CardChrome:
    """Precomputed rounded mask, dual-tier soft drop shadow, and champagne-gold glass rim."""

    def __init__(
        self,
        w: int,
        h: int,
        radius: int,
        accent_rgb: tuple[int, int, int] = (212, 175, 55),
        shadow_pad: int = 44,
    ) -> None:
        self.w = w
        self.h = h
        self.radius = max(4, min(radius, min(w, h) // 4))
        self.shadow_pad = shadow_pad

        # 2x supersampled rounded mask for silky anti-aliased corners
        m2 = Image.new("L", (w * 2, h * 2), 0)
        md = ImageDraw.Draw(m2)
        md.rounded_rectangle([0, 0, w * 2 - 1, h * 2 - 1], radius=self.radius * 2, fill=255)
        self.mask = m2.resize((w, h), _RESAMPLE_LANCZOS)

        # Dual-tier drop shadow: wide soft ambient + crisp close contact shadow
        sw = w + shadow_pad * 2
        sh = h + shadow_pad * 2
        amb = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        ad = ImageDraw.Draw(amb)
        ad.rounded_rectangle(
            [shadow_pad - 2, shadow_pad + 14, shadow_pad + w + 2, shadow_pad + h + 18],
            radius=self.radius + 2,
            fill=(0, 0, 0, 138),
        )
        amb = amb.filter(ImageFilter.GaussianBlur(radius=22))

        contact = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        cd = ImageDraw.Draw(contact)
        cd.rounded_rectangle(
            [shadow_pad + 1, shadow_pad + 5, shadow_pad + w - 1, shadow_pad + h + 6],
            radius=self.radius,
            fill=(0, 0, 0, 150),
        )
        contact = contact.filter(ImageFilter.GaussianBlur(radius=7))
        amb.alpha_composite(contact)
        self.shadow = amb

        # Champagne-gold hairline glass rim (2x anti-aliased)
        r2 = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
        rd = ImageDraw.Draw(r2)
        rd.rounded_rectangle(
            [1, 1, w * 2 - 2, h * 2 - 2],
            radius=self.radius * 2,
            outline=(*accent_rgb, 155),
            width=4,
        )
        rd.rounded_rectangle(
            [4, 4, w * 2 - 5, h * 2 - 5],
            radius=max(2, self.radius * 2 - 3),
            outline=(255, 246, 220, 56),
            width=2,
        )
        self.rim = r2.resize((w, h), _RESAMPLE_LANCZOS)

    def draw_card(self, canvas: Image.Image, card_rgb: Image.Image, x: int, y: int) -> None:
        _safe_alpha_paste(canvas, self.shadow, x - self.shadow_pad, y - self.shadow_pad)
        _safe_masked_paste(canvas, card_rgb, self.mask, x, y)
        _safe_alpha_paste(canvas, self.rim, x, y)


def _render_frosted_pill(
    text: str,
    canvas_h: int,
    accent_rgb: tuple[int, int, int] = (212, 175, 55),
) -> Image.Image:
    """Render sleek frosted-glass dark milestone pill (`• HIMALAYA · 2,900 M`)."""
    scale = canvas_h / 1080.0
    font_size = max(12, int(round(17 * scale)))
    font = _load_sans_font(font_size)
    label = str(text).strip().upper()
    if label.startswith("•") or label.startswith("·"):
        label = label[1:].strip()

    # Draw with generous horizontal tracking (spaced characters look crisp & prestige)
    tracking = max(1, int(round(1.6 * scale)))
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    char_widths: list[int] = []
    max_h = font_size
    for ch in label:
        bb = probe.textbbox((0, 0), ch, font=font)
        cw = max(2, bb[2] - bb[0])
        ch_h = bb[3] - bb[1]
        char_widths.append(cw)
        if ch_h > max_h:
            max_h = ch_h
    text_w = sum(char_widths) + tracking * max(0, len(label) - 1)

    pad_x = max(12, int(round(16 * scale)))
    pad_y = max(7, int(round(9 * scale)))
    dot_r = max(2, int(round(3.2 * scale)))
    dot_gap = max(8, int(round(10 * scale)))

    pill_w = pad_x + dot_r * 2 + dot_gap + text_w + pad_x
    pill_h = max(28, max_h + pad_y * 2)
    rad = max(5, int(round(8 * scale)))

    img = Image.new("RGBA", (pill_w, pill_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(
        [0, 0, pill_w - 1, pill_h - 1],
        radius=rad,
        fill=(12, 14, 20, 202),
        outline=(*accent_rgb, 128),
        width=max(1, int(round(1.5 * scale))),
    )
    # Subtle glass top highlight
    d.line([(rad, 1), (pill_w - rad, 1)], fill=(255, 250, 235, 42), width=1)

    # Gold milestone dot
    cx = pad_x + dot_r
    cy = pill_h // 2
    d.ellipse([cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r], fill=(*accent_rgb, 245))

    # Tracked label text
    tx = pad_x + dot_r * 2 + dot_gap
    ref_bb = d.textbbox((0, 0), "H", font=font)
    ty = (pill_h - (ref_bb[3] - ref_bb[1])) // 2 - ref_bb[1]
    for ch, cw in zip(label, char_widths):
        d.text((tx, ty), ch, font=font, fill=(244, 241, 234, 242))
        tx += cw + tracking
    return img


def _scale_rgba_alpha(img: Image.Image, alpha_mult: float) -> Image.Image:
    if alpha_mult >= 0.995:
        return img
    if alpha_mult <= 0.005:
        return Image.new("RGBA", img.size, (0, 0, 0, 0))
    r, g, b, a = img.split()
    a = a.point(lambda v: int(v * alpha_mult))
    return Image.merge("RGBA", (r, g, b, a))


def _make_living_bokeh(
    frame_rgb: Image.Image,
    width: int,
    height: int,
    dim_alpha: float = 0.56,
    bg_rgb: tuple[int, int, int] = (10, 12, 17),
) -> Image.Image:
    """Fast silky living bokeh backdrop (~3ms/frame via 1/6th-res blur + warm dark scrim)."""
    small_w = max(96, width // 6)
    small_h = max(54, height // 6)
    small = frame_rgb.resize((small_w, small_h), _RESAMPLE_BILINEAR)
    blurred = small.filter(ImageFilter.GaussianBlur(radius=6.0))
    # Slightly enrich saturation before dimming so warm/emerald tones glow softly behind cards
    blurred = ImageEnhance.Color(blurred).enhance(1.15)
    scrim = Image.new("RGB", (small_w, small_h), bg_rgb)
    darkened = Image.blend(blurred, scrim, _clamp(dim_alpha, 0.25, 0.80))
    return darkened.resize((width, height), _RESAMPLE_BILINEAR).convert("RGBA")


def _crop_cover_anchored(
    img: Image.Image,
    tw: int,
    th: int,
    fx: float,
    fy: float,
    zoom: float = 1.0,
    pan_dx: float = 0.0,
    pan_dy: float = 0.0,
    y_crop_range: tuple[float, float] | None = None,
    center_shift_x_norm: float = 0.0,
    resample: int = _RESAMPLE_BICUBIC,
) -> Image.Image:
    """Cover-crop img to (tw, th) anchored around (fx, fy) with optional zoom, pan, and y_crop_range."""
    iw, ih = img.size
    y_top = 0.0
    y_bot = float(ih)
    if y_crop_range is not None:
        y0, y1 = y_crop_range
        y0 = _clamp(y0, 0.0, 0.90)
        y1 = _clamp(y1, y0 + 0.10, 1.0)
        y_top = ih * y0
        y_bot = ih * y1
    eff_h = max(1.0, y_bot - y_top)

    target_ar = tw / max(1.0, float(th))
    src_ar = iw / eff_h
    if src_ar >= target_ar:
        base_ch = eff_h
        base_cw = base_ch * target_ar
    else:
        base_cw = float(iw)
        base_ch = base_cw / target_ar

    z = max(1.0, zoom)
    cw = max(4.0, base_cw / z)
    ch = max(4.0, base_ch / z)

    cx = iw * _clamp(fx + pan_dx - center_shift_x_norm, 0.0, 1.0)
    cy = y_top + eff_h * _clamp(fy + pan_dy, 0.0, 1.0)

    x0 = _clamp(cx - cw * 0.5, 0.0, max(0.0, iw - cw))
    y0_px = _clamp(cy - ch * 0.5, y_top, max(y_top, y_bot - ch))

    crop_box = (x0, y0_px, x0 + cw, y0_px + ch)
    return img.resize((tw, th), resample=resample, box=crop_box)


class _TileStream:
    """Unified frame source for both still photos (overscanned Ken Burns) and live videos (FFmpeg RGB pipe)."""

    def __init__(
        self,
        tile: dict[str, Any],
        target_w: int,
        target_h: int,
        fps: int,
        dur_sec: float,
        n_frames: int,
        avail_filters: set[str],
        proxy_dir: Path | None,
        kb_mode: str = "zoom_in",
        y_crop_range: tuple[float, float] | None = None,
        center_shift_x_px: float = 0.0,
    ) -> None:
        self.tile = tile
        self.target_w = target_w
        self.target_h = target_h
        self.fps = fps
        self.dur_sec = dur_sec
        self.n_frames = n_frames
        self.kb_mode = kb_mode
        self.y_crop_range = y_crop_range
        self.center_shift_x_px = center_shift_x_px

        self.media_type = str(tile.get("media_type", "photo")).lower()
        self.src_path = Path(str(tile["source_path"])).expanduser()
        is_human = bool(tile.get("has_human_closeup", False))
        self.fx, self.fy = _parse_focal_anchor(tile.get("focal_anchor"), default_y=0.35 if is_human else 0.5)

        self.proc: subprocess.Popen[bytes] | None = None
        self.photo_base: Image.Image | None = None
        self.last_frame: Image.Image | None = None
        self.frame_bytes = target_w * target_h * 3

        if self.media_type == "photo":
            eff_src = _ensure_upright_photo(self.src_path, proxy_dir=proxy_dir, max_dim=2560)
            with Image.open(eff_src) as im:
                im_up = ImageOps.exif_transpose(im).convert("RGB")
                # Pre-fit to 1.14x overscan around focal_anchor ONCE so per-frame Ken Burns is silky & fast
                over_w = int(round(target_w * 1.14))
                over_h = int(round(target_h * 1.14))
                shift_norm = center_shift_x_px / max(1.0, float(target_w)) * 0.5
                self.photo_base = _crop_cover_anchored(
                    im_up,
                    over_w,
                    over_h,
                    self.fx,
                    self.fy,
                    zoom=1.0,
                    y_crop_range=y_crop_range,
                    center_shift_x_norm=shift_norm,
                    resample=_RESAMPLE_LANCZOS,
                )
        else:
            self._open_video_pipe(avail_filters)

    def _open_video_pipe(self, avail_filters: set[str]) -> None:
        t_start = float(self.tile.get("render_in_sec", self.tile.get("in_sec", 0.0)))
        t_speed = _clamp(float(self.tile.get("speed", 1.0)), 0.2, 8.0)
        src_span = self.dur_sec * t_speed + 0.65

        hdr_prefix = _hdr_to_sdr_prefix(self.src_path, avail_filters, tile_hint=self.tile)
        vf_parts: list[str] = []
        if hdr_prefix:
            vf_parts.append(hdr_prefix.rstrip(","))

        if self.y_crop_range is not None:
            y0, y1 = self.y_crop_range
            y0 = _clamp(y0, 0.0, 0.90)
            y1 = _clamp(y1, y0 + 0.10, 1.0)
            vf_parts.append(f"crop=iw:ih*{y1 - y0:.4f}:0:ih*{y0:.4f}")

        shift_norm = _clamp(self.center_shift_x_px / max(1.0, float(self.target_w)) * 0.5, -0.25, 0.25)
        adj_fx = _clamp(self.fx - shift_norm, 0.05, 0.95)
        vf_parts.append(
            f"scale={self.target_w}:{self.target_h}:force_original_aspect_ratio=increase,"
            f"crop={self.target_w}:{self.target_h}:"
            f"x='max(0,min(iw-ow,iw*{adj_fx:.3f}-ow/2))':"
            f"y='max(0,min(ih-oh,ih*{self.fy:.3f}-oh/2))'"
        )
        vf_parts.append("setsar=1")
        if abs(t_speed - 1.0) > 1e-3:
            vf_parts.append(f"setpts=(PTS-STARTPTS)/{t_speed:.6f}")
        else:
            vf_parts.append("setpts=PTS-STARTPTS")
        vf_parts.append(f"fps={self.fps}")
        vf_parts.append("format=rgb24")

        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{max(0.0, t_start):.4f}",
            "-t",
            f"{src_span:.4f}",
            "-i",
            str(self.src_path),
            "-vf",
            ",".join(vf_parts),
            "-an",
            "-sn",
            "-dn",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def read_frame(self, frame_idx: int) -> Image.Image:
        u = frame_idx / max(1.0, float(self.n_frames - 1))
        if self.media_type == "photo" and self.photo_base is not None:
            pw, ph = self.photo_base.size
            # Smooth gentle Ken Burns inside the 1.14x overscanned photo buffer
            if self.kb_mode == "zoom_out":
                scale = 1.09 - 0.08 * u
                dx, dy = 0.0, 0.0
            elif self.kb_mode == "pan_right":
                scale = 1.05
                dx = -0.025 + 0.05 * u
                dy = 0.0
            elif self.kb_mode == "pan_left":
                scale = 1.05
                dx = 0.025 - 0.05 * u
                dy = 0.0
            elif self.kb_mode == "drift_up":
                scale = 1.04 + 0.04 * u
                dx = 0.0
                dy = 0.02 - 0.04 * u
            elif self.kb_mode == "drift_down":
                scale = 1.08 - 0.04 * u
                dx = 0.0
                dy = -0.02 + 0.04 * u
            else:
                # Subtle zoom_in
                scale = 1.01 + 0.08 * u
                dx, dy = 0.0, 0.0

            cw = pw / scale
            ch = ph / scale
            cx = pw * (0.5 + dx)
            cy = ph * (0.5 + dy)
            x0 = _clamp(cx - cw * 0.5, 0.0, max(0.0, pw - cw))
            y0 = _clamp(cy - ch * 0.5, 0.0, max(0.0, ph - ch))
            frame = self.photo_base.resize((self.target_w, self.target_h), _RESAMPLE_BICUBIC, box=(x0, y0, x0 + cw, y0 + ch))
            self.last_frame = frame
            return frame

        # Live video pipe read with clean EOF hold-last-frame protection
        if self.proc is not None and self.proc.stdout is not None:
            raw = self.proc.stdout.read(self.frame_bytes)
            if len(raw) == self.frame_bytes:
                frame = Image.frombytes("RGB", (self.target_w, self.target_h), raw)
                self.last_frame = frame
                return frame

        if self.last_frame is not None:
            return self.last_frame
        return Image.new("RGB", (self.target_w, self.target_h), (14, 16, 22))

    def close(self) -> None:
        if self.proc is not None:
            try:
                if self.proc.stdout:
                    self.proc.stdout.close()
                if self.proc.stderr:
                    self.proc.stderr.close()
            except OSError:
                pass
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
            self.proc = None


def _extract_tiles(shot: dict[str, Any]) -> list[dict[str, Any]]:
    raw_tiles = shot.get("tiles")
    if isinstance(raw_tiles, list) and len(raw_tiles) >= 2:
        return [dict(t) for t in raw_tiles]
    if shot.get("source_path") and shot.get("pair_source_path"):
        mt = str(shot.get("media_type", "photo")).lower()
        return [
            {
                "source_path": shot["source_path"],
                "media_type": mt,
                "in_sec": float(shot.get("in_sec", 0.0)),
                "focal_anchor": shot.get("focal_anchor"),
                "has_human_closeup": bool(shot.get("has_human_closeup", False)),
            },
            {
                "source_path": shot["pair_source_path"],
                "media_type": mt,
                "in_sec": float(shot.get("in_sec", 0.0)),
                "has_human_closeup": bool(shot.get("has_human_closeup", False)),
            },
        ]
    raise ValueError(f"Dynamic collage shot {shot.get('shot_id')!r} requires >=2 tiles or pair_source_path.")


def _parse_y_crop_range(raw: Any) -> tuple[float, float] | None:
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        try:
            y0, y1 = float(raw[0]), float(raw[1])
            if 0.0 <= y0 < y1 <= 1.0:
                return (y0, y1)
        except (TypeError, ValueError):
            pass
    return None


def _make_feathered_strip_mask(w: int, h: int, feather_px: int = 36) -> Image.Image:
    """Create horizontal feathered alpha mask so cinema_split foreground blends into blurred wings."""
    f = max(4, min(feather_px, w // 6))
    row = Image.new("L", (w, 1), 255)
    px = row.load()
    for i in range(f):
        val = int(round(255.0 * _ease_in_out_quad((i + 0.5) / float(f))))
        px[i, 0] = val
        px[w - 1 - i, 0] = val
    return row.resize((w, h), _RESAMPLE_BILINEAR)


def _make_seam_glow_column(glow_h: int, accent_rgb: tuple[int, int, int]) -> Image.Image:
    """Create 1px-wide vertical Gaussian luminous warm-gold glow profile for fast per-frame horizontal stretch."""
    col = Image.new("RGBA", (1, glow_h), (0, 0, 0, 0))
    px = col.load()
    mid = (glow_h - 1) / 2.0
    sigma = glow_h * 0.20
    for y in range(glow_h):
        d = abs(y - mid)
        g = math.exp(-0.5 * (d / max(1.0, sigma)) ** 2)
        hot = math.exp(-0.5 * (d / max(1.0, glow_h * 0.045)) ** 2)
        r = int(_clamp(accent_rgb[0] + (255 - accent_rgb[0]) * hot * 0.85, 0, 255))
        gr = int(_clamp(accent_rgb[1] + (248 - accent_rgb[1]) * hot * 0.85, 0, 255))
        b = int(_clamp(accent_rgb[2] + (210 - accent_rgb[2]) * hot * 0.85, 0, 255))
        a = int(_clamp(235 * (0.65 * g + 0.35 * hot), 0, 245))
        px[0, y] = (r, gr, b, a)
    return col


def _build_tail_vf(
    look_vf: str,
    grain_vf: str,
    shot: dict[str, Any],
    dur: float,
    style_pack: dict[str, Any],
    width: int,
    height: int,
) -> str:
    parts = [p for p in (look_vf, grain_vf) if p]
    ratio = float((style_pack.get("textures") or {}).get("letterbox_ratio") or 0.0)
    if ratio > 1.85 and width > height:
        active_h = int(round(width / ratio))
        bar_h = max(0, (height - active_h) // 2)
        if bar_h >= 4:
            parts.append(f"drawbox=x=0:y=0:w={width}:h={bar_h}:color=black:t=fill")
            parts.append(f"drawbox=x=0:y={height - bar_h}:w={width}:h={bar_h}:color=black:t=fill")
    fade_in = float(shot.get("fade_in") or 0.0)
    fade_out = float(shot.get("fade_out") or 0.0)
    if fade_in > 0.01:
        parts.append(f"fade=t=in:st=0:d={min(fade_in, dur * 0.45):.3f}")
    if fade_out > 0.01:
        fd = min(fade_out, dur * 0.45)
        parts.append(f"fade=t=out:st={max(0.0, dur - fd):.3f}:d={fd:.3f}")
    parts.append("format=yuv420p")
    return ",".join(parts)


def render_dynamic_collage_shot(
    shot: dict[str, Any],
    out_clip: Path,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    look_vf: str = "",
    grain_vf: str = "",
    style_pack: dict[str, Any] | None = None,
    avail_filters: set[str] | None = None,
    proxy_dir: Path | None = None,
    dry_run: bool = False,
) -> list[str]:
    """Render a borderless dynamic collage MP4 shot matching active Style Pack grade and grain."""
    template = str(shot.get("dynamic_layout") or shot.get("layout") or "ambient_editorial_diptych").lower()
    if template not in DYNAMIC_COLLAGE_LAYOUTS:
        raise ValueError(f"Unsupported dynamic_layout {template!r}; expected one of {DYNAMIC_COLLAGE_LAYOUTS}.")

    dur = max(0.2, float(shot.get("duration_sec") or 3.0))
    n_frames = max(2, int(round(dur * fps)))
    width = width & ~1
    height = height & ~1
    sp = style_pack or {}
    pal = sp.get("palette") or {}
    accent_rgb = _hex_to_rgb(pal.get("accent", "#D4AF37"), fallback=(212, 175, 55))
    bg_rgb = _hex_to_rgb(pal.get("bg", "#0F1115"), fallback=(12, 14, 19))
    filters_set = avail_filters if avail_filters is not None else {"zscale", "tonemap", "lut3d", "noise"}

    tail_vf = _build_tail_vf(look_vf, grain_vf, shot, dur, sp, width, height)
    enc_cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(fps),
        "-i",
        "pipe:0",
        "-vf",
        tail_vf,
        "-an",
        "-r",
        str(fps),
        "-frames:v",
        str(n_frames),
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-video_track_timescale",
        "90000",
        str(out_clip),
    ]

    if dry_run:
        return [
            "python3",
            str(Path(__file__).resolve()),
            "--layout",
            template,
            "--duration",
            f"{dur:.3f}",
            "--output",
            str(out_clip),
        ]

    tiles = _extract_tiles(shot)
    scale_x = width / 1920.0
    scale_y = height / 1080.0
    card_radius = max(10, int(round(18 * scale_y)))
    badge_text = str(shot.get("badge_text") or "").strip()
    pill_img = _render_frosted_pill(badge_text, height, accent_rgb=accent_rgb) if badge_text else None

    streams: list[_TileStream] = []
    out_clip.parent.mkdir(parents=True, exist_ok=True)
    enc_proc: subprocess.Popen[bytes] | None = None

    try:
        # ---- Template geometry & stream setup ----
        if template == "ambient_editorial_diptych":
            use_tiles = tiles[:2]
            margin_x = int(round(48 * scale_x))
            gap_x = int(round(32 * scale_x))
            card_w = ((width - margin_x * 2 - gap_x) // 2) & ~1
            card_h = int(round(height * 0.855)) & ~1
            base_y0 = int(round((height - card_h) * 0.36))
            base_y1 = int(round((height - card_h) * 0.64))
            x0 = margin_x
            x1 = margin_x + card_w + gap_x
            chromes = [
                _CardChrome(card_w, card_h, card_radius, accent_rgb=accent_rgb),
                _CardChrome(card_w, card_h, card_radius, accent_rgb=accent_rgb),
            ]
            kb_modes = ("zoom_in", "zoom_out")
            for idx, tile in enumerate(use_tiles):
                streams.append(
                    _TileStream(tile, card_w, card_h, fps, dur, n_frames, filters_set, proxy_dir, kb_mode=kb_modes[idx])
                )
            pill_pos = (x0 + int(round(22 * scale_x)), base_y0 + card_h - (pill_img.height if pill_img else 0) - int(round(22 * scale_y)))

        elif template == "ambient_bento_kinetic":
            use_tiles = tiles[:4]
            n_t = len(use_tiles)
            margin_x = int(round(46 * scale_x))
            margin_y = int(round(44 * scale_y))
            gap = int(round(26 * scale_x))
            slots: list[tuple[int, int, int, int, float, tuple[int, int], str]] = []
            # Tuple: (x, y, w, h, enter_delay_sec, (dx_start, dy_start), kb_mode)
            if n_t == 2:
                w0 = int(round((width - margin_x * 2 - gap) * 0.54)) & ~1
                w1 = (width - margin_x * 2 - gap - w0) & ~1
                ch = (height - margin_y * 2) & ~1
                slots = [
                    (margin_x, margin_y, w0, ch, 0.0, (-48, 22), "zoom_in"),
                    (margin_x + w0 + gap, margin_y, w1, ch, 0.14, (48, -22), "zoom_out"),
                ]
            elif n_t == 3:
                left_w = int(round((width - margin_x * 2 - gap) * 0.505)) & ~1
                right_w = (width - margin_x * 2 - gap - left_w) & ~1
                full_h = (height - margin_y * 2) & ~1
                half_h = ((full_h - gap) // 2) & ~1
                bot_h = full_h - half_h - gap
                slots = [
                    (margin_x, margin_y, left_w, full_h, 0.0, (-42, 34), "zoom_in"),
                    (margin_x + left_w + gap, margin_y, right_w, half_h, 0.14, (54, -18), "pan_right"),
                    (margin_x + left_w + gap, margin_y + half_h + gap, right_w, bot_h, 0.28, (54, 34), "zoom_out"),
                ]
            else:
                cw = ((width - margin_x * 2 - gap) // 2) & ~1
                ch = ((height - margin_y * 2 - gap) // 2) & ~1
                slots = [
                    (margin_x, margin_y, cw, ch, 0.0, (-40, -24), "zoom_in"),
                    (margin_x + cw + gap, margin_y, cw, ch, 0.10, (40, -24), "pan_left"),
                    (margin_x, margin_y + ch + gap, cw, ch, 0.20, (-40, 24), "pan_right"),
                    (margin_x + cw + gap, margin_y + ch + gap, cw, ch, 0.30, (40, 24), "zoom_out"),
                ]

            chromes = [_CardChrome(s[2], s[3], card_radius, accent_rgb=accent_rgb) for s in slots]
            for idx, (tile, sl) in enumerate(zip(use_tiles, slots)):
                streams.append(
                    _TileStream(tile, sl[2], sl[3], fps, dur, n_frames, filters_set, proxy_dir, kb_mode=sl[6])
                )
            s0 = slots[0]
            pill_pos = (s0[0] + int(round(22 * scale_x)), s0[1] + s0[3] - (pill_img.height if pill_img else 0) - int(round(22 * scale_y)))

        elif template == "pip_floating_story":
            use_tiles = tiles[:2]
            pip_corner = str(shot.get("pip_corner") or "bottom_right").lower()
            pip_w = int(round(width * 0.232)) & ~1
            pip_h = int(round(pip_w * 4.0 / 3.0)) & ~1
            pip_h = min(pip_h, int(round(height * 0.56)) & ~1)
            pad_x = int(round(58 * scale_x))
            pad_y = int(round(52 * scale_y))
            if pip_corner == "bottom_left":
                pip_x = pad_x
                pill_pos = (
                    width - pad_x - (pill_img.width if pill_img else 0),
                    height - pad_y - (pill_img.height if pill_img else 0),
                )
            else:
                pip_x = width - pad_x - pip_w
                pill_pos = (
                    pad_x,
                    height - pad_y - (pill_img.height if pill_img else 0),
                )
            pip_y = height - pad_y - pip_h
            pip_chrome = _CardChrome(pip_w, pip_h, card_radius, accent_rgb=accent_rgb, shadow_pad=48)
            streams.append(
                _TileStream(use_tiles[0], width, height, fps, dur, n_frames, filters_set, proxy_dir, kb_mode="zoom_in")
            )
            streams.append(
                _TileStream(use_tiles[1], pip_w, pip_h, fps, dur, n_frames, filters_set, proxy_dir, kb_mode="zoom_out")
            )

        elif template == "cinema_split_top_bottom":
            use_tiles = tiles[:2]
            split_y = (height // 2) & ~1
            bot_h = height - split_y
            raw_fg_w = int(shot.get("strip_fg_width") or 1380)
            fg_w = int(round(raw_fg_w * scale_x)) & ~1
            fg_w = max(320, min(width, fg_w))
            fg_x0 = (width - fg_w) // 2

            feather_mask_top = _make_feathered_strip_mask(fg_w, split_y, feather_px=max(24, int(round(44 * scale_x))))
            feather_mask_bot = _make_feathered_strip_mask(fg_w, bot_h, feather_px=max(24, int(round(44 * scale_x))))
            glow_h = max(36, int(round(68 * scale_y)))
            glow_col = _make_seam_glow_column(glow_h, accent_rgb=accent_rgb)

            bottom_delay = max(0.0, float(shot.get("bottom_enter_delay_sec") or 0.0))
            clink_time = shot.get("clink_time_sec")
            clink_t_f = float(clink_time) if clink_time is not None else None

            for idx, (tile, sh_h) in enumerate(zip(use_tiles, (split_y, bot_h))):
                yr = _parse_y_crop_range(tile.get("y_crop_range"))
                csx = float(tile.get("center_shift_x") or 0.0) * scale_x
                streams.append(
                    _TileStream(
                        tile,
                        fg_w,
                        sh_h,
                        fps,
                        dur,
                        n_frames,
                        filters_set,
                        proxy_dir,
                        kb_mode="zoom_in" if idx == 0 else "zoom_out",
                        y_crop_range=yr,
                        center_shift_x_px=csx,
                    )
                )
            pill_pos = (int(round(42 * scale_x)), int(round(32 * scale_y)))

        else:
            # dynamic_triptych_motion
            use_tiles = tiles[:3]
            n_t = len(use_tiles)
            margin_x = int(round(48 * scale_x))
            gap_x = int(round(28 * scale_x))
            card_w = ((width - margin_x * 2 - gap_x * (n_t - 1)) // n_t) & ~1
            card_h = int(round(height * 0.875)) & ~1
            base_y = (height - card_h) // 2
            trip_slots: list[tuple[int, int, float, int, str]] = []
            # (x, rest_y, enter_delay, slide_dy_start, kb_mode)
            dirs = (1, -1, 1)  # up (starts below +dy), down (starts above -dy), up
            kb_seq = ("drift_up", "drift_down", "drift_up")
            for idx in range(n_t):
                sx = margin_x + idx * (card_w + gap_x)
                stagger_y = int(round((12 if idx == 1 else -6) * scale_y))
                trip_slots.append((sx, base_y + stagger_y, idx * 0.09, dirs[idx % 3] * int(round(88 * scale_y)), kb_seq[idx % 3]))
            chromes = [_CardChrome(card_w, card_h, card_radius, accent_rgb=accent_rgb) for _ in trip_slots]
            for idx, (tile, sl) in enumerate(zip(use_tiles, trip_slots)):
                streams.append(
                    _TileStream(tile, card_w, card_h, fps, dur, n_frames, filters_set, proxy_dir, kb_mode=sl[4])
                )
            pill_pos = (
                trip_slots[0][0] + int(round(20 * scale_x)),
                trip_slots[0][1] + card_h - (pill_img.height if pill_img else 0) - int(round(20 * scale_y)),
            )

        # ---- Launch FFmpeg encoder pipe ----
        enc_proc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert enc_proc.stdin is not None

        # Cache static bokeh when bokeh source tile is a still photo (saves ~3ms/frame!)
        static_bokeh_base: Image.Image | None = None
        bokeh_src_idx = 0 if template != "dynamic_triptych_motion" else (1 if len(streams) >= 2 else 0)

        # ---- Frame-by-frame compositing loop ----
        for f_idx in range(n_frames):
            t_sec = f_idx / float(fps)
            frames = [st.read_frame(f_idx) for st in streams]

            if template == "pip_floating_story":
                canvas = frames[0].convert("RGBA")
                ent = _ease_out_cubic((t_sec - 0.08) / 0.44)
                dy = int(round((1.0 - ent) * 64.0 * scale_y))
                pip_chrome.draw_card(canvas, frames[1], pip_x, pip_y + dy)

            elif template == "cinema_split_top_bottom":
                canvas = Image.new("RGBA", (width, height), (*bg_rgb, 255))

                # Top half: darkened blurred anamorphic wings + feathered sharp foreground strip
                top_bg = (
                    frames[0]
                    .resize((max(96, width // 6), max(48, split_y // 6)), _RESAMPLE_BILINEAR)
                    .filter(ImageFilter.GaussianBlur(radius=6.0))
                )
                top_bg = Image.blend(top_bg, Image.new("RGB", top_bg.size, bg_rgb), 0.50).resize(
                    (width, split_y), _RESAMPLE_BILINEAR
                )
                canvas.paste(top_bg, (0, 0))
                canvas.paste(frames[0], (fg_x0, 0), feather_mask_top)

                # Bottom half: slide-up reveal after bottom_enter_delay_sec over soft ambient bokeh
                bot_ambient = (
                    frames[0]
                    .resize((max(96, width // 6), max(48, bot_h // 6)), _RESAMPLE_BILINEAR)
                    .filter(ImageFilter.GaussianBlur(radius=7.0))
                )
                bot_ambient = Image.blend(bot_ambient, Image.new("RGB", bot_ambient.size, bg_rgb), 0.68).resize(
                    (width, bot_h), _RESAMPLE_BILINEAR
                )
                canvas.paste(bot_ambient, (0, split_y))

                if t_sec >= bottom_delay:
                    ent = 1.0 if bottom_delay <= 0.001 else _ease_out_cubic((t_sec - bottom_delay) / 0.36)
                    slide_y = int(round((1.0 - ent) * bot_h * 0.42))
                    bot_strip = Image.new("RGBA", (width, bot_h), (0, 0, 0, 0))
                    bot_bg = (
                        frames[1]
                        .resize((max(96, width // 6), max(48, bot_h // 6)), _RESAMPLE_BILINEAR)
                        .filter(ImageFilter.GaussianBlur(radius=6.0))
                    )
                    bot_bg = Image.blend(bot_bg, Image.new("RGB", bot_bg.size, bg_rgb), 0.50).resize(
                        (width, bot_h), _RESAMPLE_BILINEAR
                    )
                    bot_strip.paste(bot_bg, (0, 0))
                    bot_strip.paste(frames[1], (fg_x0, 0), feather_mask_bot)
                    if ent < 0.995:
                        bot_strip = _scale_rgba_alpha(bot_strip, ent)
                    _safe_alpha_paste(canvas, bot_strip, 0, split_y + slide_y)

                # Luminous warm-gold horizontal hairline bloom across split seam
                if clink_t_f is not None:
                    peak = math.exp(-(((t_sec - clink_t_f) / 0.42) ** 2))
                    bloom = 0.24 + 0.76 * peak
                else:
                    peak = math.sin(math.pi * _clamp(t_sec / max(0.4, dur), 0.0, 1.0))
                    bloom = 0.26 + 0.34 * peak

                scaled_col = _scale_rgba_alpha(glow_col, bloom)
                glow_band = scaled_col.resize((width, glow_h), _RESAMPLE_BILINEAR)
                _safe_alpha_paste(canvas, glow_band, 0, split_y - glow_h // 2)

                # Crisp champagne hairline core right at the seam
                line_draw = ImageDraw.Draw(canvas)
                core_a = int(_clamp(155 + 95 * bloom, 0, 255))
                line_draw.line([(0, split_y), (width, split_y)], fill=(255, 242, 198, core_a), width=max(2, int(round(2.5 * scale_y))))

            else:
                # Living blurred-scene bokeh backdrop (ambient_editorial_diptych, ambient_bento_kinetic, dynamic_triptych_motion)
                if streams[bokeh_src_idx].media_type == "photo":
                    if static_bokeh_base is None:
                        static_bokeh_base = _make_living_bokeh(frames[bokeh_src_idx], int(width * 1.08), int(height * 1.08), dim_alpha=0.58, bg_rgb=bg_rgb)
                    # Subtle living bokeh breathing drift
                    u = f_idx / max(1.0, float(n_frames - 1))
                    bw, bh = static_bokeh_base.size
                    ox = int(round((bw - width) * (0.2 + 0.6 * u)))
                    oy = int(round((bh - height) * (0.5 + 0.25 * math.sin(u * math.pi))))
                    canvas = static_bokeh_base.crop((ox, oy, ox + width, oy + height)).copy()
                else:
                    canvas = _make_living_bokeh(frames[bokeh_src_idx], width, height, dim_alpha=0.58, bg_rgb=bg_rgb)

                if template == "ambient_editorial_diptych":
                    e0 = _ease_out_cubic(t_sec / 0.42)
                    e1 = _ease_out_cubic((t_sec - 0.13) / 0.42)
                    dy0 = int(round((1.0 - e0) * 58.0 * scale_y))
                    dy1 = int(round((1.0 - e1) * -58.0 * scale_y))
                    chromes[0].draw_card(canvas, frames[0], x0, base_y0 + dy0)
                    chromes[1].draw_card(canvas, frames[1], x1, base_y1 + dy1)

                elif template == "ambient_bento_kinetic":
                    for idx, sl in enumerate(slots):
                        sx, sy, _, _, delay_s, (dx_s, dy_s), _ = sl
                        ent = _ease_out_cubic((t_sec - delay_s) / 0.40)
                        ox = int(round((1.0 - ent) * dx_s * scale_x))
                        oy = int(round((1.0 - ent) * dy_s * scale_y))
                        chromes[idx].draw_card(canvas, frames[idx], sx + ox, sy + oy)

                else:
                    # dynamic_triptych_motion
                    for idx, sl in enumerate(trip_slots):
                        sx, ry, delay_s, slide_dy, _ = sl
                        ent = _ease_out_cubic((t_sec - delay_s) / 0.42)
                        oy = int(round((1.0 - ent) * slide_dy))
                        chromes[idx].draw_card(canvas, frames[idx], sx, ry + oy)

            # Optional frosted-glass milestone pill (smooth 0.32s entrance)
            if pill_img is not None:
                pill_a = _ease_out_cubic((t_sec - 0.12) / 0.32)
                if pill_a > 0.02:
                    _safe_alpha_paste(canvas, _scale_rgba_alpha(pill_img, pill_a), pill_pos[0], pill_pos[1])

            enc_proc.stdin.write(canvas.convert("RGB").tobytes())

        enc_proc.stdin.close()
        stderr_bytes = enc_proc.stderr.read() if enc_proc.stderr else b""
        rc = enc_proc.wait(timeout=300)
        if rc != 0 or not out_clip.is_file() or out_clip.stat().st_size == 0:
            raise RuntimeError(
                f"Dynamic collage FFmpeg encode failed (layout={template}, rc={rc}):\n"
                f"{stderr_bytes.decode('utf-8', errors='replace')}"
            )
    finally:
        for st in streams:
            st.close()
        if enc_proc is not None and enc_proc.poll() is None:
            try:
                if enc_proc.stdin and not enc_proc.stdin.closed:
                    enc_proc.stdin.close()
            except OSError:
                pass
            enc_proc.kill()
            enc_proc.wait(timeout=5)

    return enc_cmd


def _infer_media_type(path_str: str) -> str:
    ext = Path(path_str).suffix.lower()
    if ext in {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}:
        return "video"
    return "photo"


def main() -> int:
    parser = argparse.ArgumentParser(description="Standalone Dynamic Collage Engine CLI for trip-cinema-studio (v0.3.0).")
    parser.add_argument("--shot-json", help="Path to a JSON file defining a single shot dict.")
    parser.add_argument("--layout", choices=DYNAMIC_COLLAGE_LAYOUTS, default="ambient_editorial_diptych")
    parser.add_argument("--tiles", nargs="*", help="List of tile photo/video paths (when not using --shot-json).")
    parser.add_argument("--duration", type=float, default=3.0, help="Output duration in seconds.")
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--badge", default="", help="Optional frosted pill badge_text.")
    parser.add_argument("--pip-corner", choices=["bottom_right", "bottom_left"], default="bottom_right")
    parser.add_argument("--bottom-enter-delay", type=float, default=0.0)
    parser.add_argument("--clink-time", type=float, default=None)
    parser.add_argument("--strip-fg-width", type=int, default=1380)
    parser.add_argument("--look-vf", default="", help="Optional FFmpeg look/LUT filter.")
    parser.add_argument("--grain-vf", default="", help="Optional FFmpeg grain filter.")
    parser.add_argument("--proxy-dir", default="", help="Optional photo proxy directory.")
    parser.add_argument("--output", "-o", required=True, help="Output MP4 path.")
    args = parser.parse_args()

    if args.shot_json:
        shot = json.loads(Path(args.shot_json).expanduser().read_text(encoding="utf-8"))
        if not shot.get("dynamic_layout"):
            shot["dynamic_layout"] = args.layout
    else:
        if not args.tiles or len(args.tiles) < 2:
            raise SystemExit("Error: Provide --shot-json or at least 2 paths via --tiles.")
        shot = {
            "shot_id": "cli_collage",
            "dynamic_layout": args.layout,
            "duration_sec": args.duration,
            "badge_text": args.badge or None,
            "pip_corner": args.pip_corner,
            "bottom_enter_delay_sec": args.bottom_enter_delay,
            "clink_time_sec": args.clink_time,
            "strip_fg_width": args.strip_fg_width,
            "tiles": [
                {"source_path": p, "media_type": _infer_media_type(p), "in_sec": 0.0}
                for p in args.tiles
            ],
        }

    proxy_dir = Path(args.proxy_dir).expanduser().resolve() if args.proxy_dir else None
    out_path = Path(args.output).expanduser().resolve()
    cmd = render_dynamic_collage_shot(
        shot=shot,
        out_clip=out_path,
        width=args.width,
        height=args.height,
        fps=args.fps,
        look_vf=args.look_vf,
        grain_vf=args.grain_vf,
        proxy_dir=proxy_dir,
    )
    print(json.dumps({"status": "rendered", "layout": shot.get("dynamic_layout"), "output": str(out_path), "encoder_cmd": cmd}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
