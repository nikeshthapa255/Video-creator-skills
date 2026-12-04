#!/usr/bin/env python3
"""Unified music analysis, harmonic bridge, loop planning, and preview engine powered by librosa.

Single source of truth for Trip Cinema Studio Gate 3 / Phase 4A / Phase 4B music workflows
using upstream librosa (https://github.com/librosa/librosa). `../trip-cinema/scripts/bgm_analyzer.py`
delegates directly to this script for backward compatibility.

Subcommands:
  analyze         Single-pass HPSS + beat/downbeat tracking + Camelot key + 2s vocal density +
                  instrumental windows + agglomerative song sections + percussive onsets -> `beat_map.json`.
                  Falls back to a lightweight FFmpeg duration/bandpass estimator if librosa is not installed.
  structure       Alias for `analyze` (defaults output to `./work/music_structure.json`).
  find-bridge     Score Camelot compatibility, tempo ratio, and dense beat-synced chroma similarity
                  between Track A and Track B; optionally renders the top 30s MP3 preview (`--render-preview`).
  stitch-preview  Render a 30s 48 kHz stereo MP3 crossfade bridge audition via FFmpeg.
  loop-points     Find beat-aligned self-similar splice bars to extend or shorten a track onto its real ending.
  catalog         Emit CC0 track candidates and `gemini-api music` (`lyria-3.5`) preview commands.
"""

from __future__ import annotations

import argparse
import array
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

CC0_CATALOG: list[dict[str, Any]] = [
    {
        "id": "cc0_golden_horizon",
        "title": "Golden Horizon (Acoustic Indie Folk)",
        "license": "CC0 / Public Domain",
        "source_hint": "FreePD / Pixabay Audio / Musopen",
        "approx_bpm": 108,
        "mood": "warm, nostalgic, sunlit roadtrip",
        "cost_usd": 0.0,
    },
    {
        "id": "cc0_coastal_drift",
        "title": "Coastal Drift (Ambient Downtempo)",
        "license": "CC0 / Public Domain",
        "source_hint": "FreePD / Incompetech CC0",
        "approx_bpm": 92,
        "mood": "reflective, airy, scenic landscapes",
        "cost_usd": 0.0,
    },
    {
        "id": "cc0_city_pulse",
        "title": "City Pulse (Upbeat Electronic)",
        "license": "CC0 / Public Domain",
        "source_hint": "FreePD / YouTube Audio Library (No Attribution)",
        "approx_bpm": 120,
        "mood": "energetic, street markets, transitions",
        "cost_usd": 0.0,
    },
]

LYRIA_PRESETS: list[dict[str, Any]] = [
    {
        "id": "lyria_warm_acoustic",
        "model": "lyria-3.5",
        "cli_example": (
            'gemini-api music --model lyria-3.5 --prompt '
            '"Warm instrumental acoustic guitar and soft felt piano, nostalgic travel film score, 104 BPM, no vocals" '
            '--output ./work/bgm_lyria_warm.wav'
        ),
        "estimated_cost_usd": 0.08,
        "mood": "warm, human, acoustic",
    },
    {
        "id": "lyria_cinematic_ambient",
        "model": "lyria-3.5",
        "cli_example": (
            'gemini-api music --model lyria-3.5 --prompt '
            '"Cinematic indie travel score with swelling strings, analog synth pad, and crisp percussion drop at 30s, 112 BPM, instrumental" '
            '--output ./work/bgm_lyria_cinematic.wav'
        ),
        "estimated_cost_usd": 0.08,
        "mood": "epic vistas, dynamic build",
    },
]

# Pitch classes (0..11 = C..B), Camelot wheel, and Krumhansl-Schmuckler tonal profiles
PITCH_NAMES_MAJOR = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
PITCH_NAMES_MINOR = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]
CAMELOT_MAJOR = ["8B", "3B", "10B", "5B", "12B", "7B", "2B", "9B", "4B", "11B", "6B", "1B"]
CAMELOT_MINOR = ["5A", "12A", "7A", "2A", "9A", "4A", "11A", "6A", "1A", "8A", "3A", "10A"]
KS_MAJOR_PROFILE = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
KS_MINOR_PROFILE = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]


def _try_import_librosa() -> tuple[Any, Any] | None:
    try:
        import librosa  # type: ignore
        import numpy as np  # type: ignore

        return librosa, np
    except ImportError:
        return None


def _require_librosa() -> tuple[Any, Any]:
    mods = _try_import_librosa()
    if mods is None:
        print(
            "Error: librosa and numpy are required for this command.\n"
            "Install with: pip install librosa soundfile",
            file=sys.stderr,
        )
        raise SystemExit(1)
    return mods


def compatible_camelot_codes(code: str) -> list[str]:
    """Return harmonically compatible Camelot codes: same, -1, +1, and relative A/B."""
    if not code or len(code) < 2:
        return []
    letter = code[-1].upper()
    try:
        num = int(code[:-1])
    except ValueError:
        return [code]
    if letter not in {"A", "B"} or not (1 <= num <= 12):
        return [code]
    prev_n = 12 if num == 1 else num - 1
    next_n = 1 if num == 12 else num + 1
    rel = "A" if letter == "B" else "B"
    return [f"{num}{letter}", f"{prev_n}{letter}", f"{next_n}{letter}", f"{num}{rel}"]


def _estimate_key(chroma_vec: list[float]) -> dict[str, Any]:
    total = sum(chroma_vec)
    if len(chroma_vec) != 12 or total <= 1e-9:
        return {
            "estimated_key": "C major",
            "camelot_code": "8B",
            "key_confidence": 0.0,
            "compatible_camelot_codes": compatible_camelot_codes("8B"),
        }

    norm = [c / total for c in chroma_vec]

    def _corr(a: list[float], b: list[float]) -> float:
        ma = sum(a) / 12.0
        mb = sum(b) / 12.0
        num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
        den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
        return num / den if den > 1e-12 else 0.0

    scored: list[tuple[float, str, str]] = []
    for tonic in range(12):
        rot = [norm[(tonic + i) % 12] for i in range(12)]
        scored.append((_corr(rot, KS_MAJOR_PROFILE), f"{PITCH_NAMES_MAJOR[tonic]} major", CAMELOT_MAJOR[tonic]))
        scored.append((_corr(rot, KS_MINOR_PROFILE), f"{PITCH_NAMES_MINOR[tonic]} minor", CAMELOT_MINOR[tonic]))

    scored.sort(key=lambda t: t[0], reverse=True)
    best_r, best_key, best_cam = scored[0]
    second_r = scored[1][0] if len(scored) > 1 else 0.0
    conf = max(0.0, min(1.0, 0.65 * max(0.0, best_r) + 0.35 * min(1.0, max(0.0, best_r - second_r) * 4.0)))
    return {
        "estimated_key": best_key,
        "camelot_code": best_cam,
        "key_confidence": round(conf, 3),
        "compatible_camelot_codes": compatible_camelot_codes(best_cam),
    }


def _extract_instrumental_windows(
    vocal_curve: list[dict[str, float]],
    step_sec: float = 2.0,
    total_duration: float | None = None,
    threshold: float = 0.48,
) -> list[dict[str, Any]]:
    """Group contiguous low-vocal-density bins into speech-safe instrumental windows."""
    if not vocal_curve:
        return []
    densities = [float(pt["density"]) for pt in vocal_curve]
    eff_thresh = threshold
    if not any(d <= eff_thresh for d in densities):
        s_dens = sorted(densities)
        q30 = s_dens[int(0.30 * (len(s_dens) - 1))]
        if q30 <= 0.68:
            eff_thresh = q30 + 0.02

    windows: list[dict[str, Any]] = []
    run_start: float | None = None
    run_vals: list[float] = []
    run_end = 0.0

    for idx, pt in enumerate(vocal_curve):
        t0 = float(pt["t_sec"])
        t1 = (
            float(vocal_curve[idx + 1]["t_sec"])
            if idx + 1 < len(vocal_curve)
            else (total_duration if (total_duration and total_duration > t0) else t0 + step_sec)
        )
        d = float(pt["density"])
        if d <= eff_thresh:
            if run_start is None:
                run_start = t0
                run_vals = [d]
            else:
                run_vals.append(d)
            run_end = t1
        else:
            if run_start is not None and (run_end - run_start) >= step_sec * 0.75:
                windows.append(
                    {
                        "start_sec": round(run_start, 2),
                        "end_sec": round(run_end, 2),
                        "duration_sec": round(run_end - run_start, 2),
                        "avg_vocal_density": round(sum(run_vals) / len(run_vals), 3),
                    }
                )
            run_start = None
            run_vals = []

    if run_start is not None and (run_end - run_start) >= step_sec * 0.75:
        windows.append(
            {
                "start_sec": round(run_start, 2),
                "end_sec": round(run_end, 2),
                "duration_sec": round(run_end - run_start, 2),
                "avg_vocal_density": round(sum(run_vals) / len(run_vals), 3),
            }
        )
    return windows


def _get_audio_duration_ffprobe(audio_path: Path) -> float | None:
    try:
        proc = subprocess.run(
            [
                "ffprobe",
                "-v",
                "quiet",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return round(float(proc.stdout.strip()), 3)
    except (FileNotFoundError, subprocess.TimeoutExpired, ValueError, OSError):
        pass
    return None


def _decode_pcm_ffmpeg(audio_path: Path, sample_rate: int = 8000, af: str | None = None) -> array.array | None:
    cmd = ["ffmpeg", "-v", "error", "-i", str(audio_path), "-vn"]
    if af:
        cmd.extend(["-af", af])
    cmd.extend(["-ac", "1", "-ar", str(sample_rate), "-f", "s16le", "pipe:1"])
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=60, check=False)
        pcm = proc.stdout or b""
        if proc.returncode == 0 and len(pcm) >= 4:
            arr = array.array("h")
            arr.frombytes(pcm[: (len(pcm) // 2) * 2])
            return arr
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass
    return None


def _load_mono_audio(audio_path: Path, sr: int = 22050) -> tuple[Any, int]:
    """Load audio via librosa; fall back to FFmpeg temp WAV for containers soundfile cannot read (e.g. M4A/AAC)."""
    librosa, _np = _require_librosa()
    if not audio_path.is_file():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    try:
        y, actual_sr = librosa.load(str(audio_path), sr=sr, mono=True)
        return y, int(actual_sr)
    except Exception:  # noqa: BLE001
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_wav = Path(tmp_dir) / "decoded.wav"
            proc = subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(audio_path),
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    str(sr),
                    "-c:a",
                    "pcm_s16le",
                    str(tmp_wav),
                ],
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            if proc.returncode != 0 or not tmp_wav.is_file():
                raise RuntimeError(
                    f"Could not decode {audio_path} with librosa or ffmpeg: {proc.stderr.strip()}"
                )
            y, actual_sr = librosa.load(str(tmp_wav), sr=sr, mono=True)
            return y, int(actual_sr)


def _extract_core_features(audio_path: Path, sr: int = 22050, hop: int = 512) -> dict[str, Any]:
    """Single-pass HPSS + beat tracking + chroma/MFCC/RMS + 2s vocal density curve."""
    librosa, np = _require_librosa()
    y, sr = _load_mono_audio(audio_path, sr=sr)
    duration = float(len(y) / sr) if sr else 0.0
    if len(y) < hop * 4:
        raise ValueError(f"Audio track too short for analysis ({duration:.2f}s): {audio_path}")

    y_harm, y_perc = librosa.effects.hpss(y, margin=(1.0, 2.0))
    oenv = librosa.onset.onset_strength(y=y_perc, sr=sr, hop_length=hop)
    tempo_raw, beat_frames = librosa.beat.beat_track(onset_envelope=oenv, sr=sr, hop_length=hop)
    bpm = float(np.asarray(tempo_raw).reshape(-1)[0]) if np.asarray(tempo_raw).size else 0.0

    if len(beat_frames) < 4:
        n_frames = oenv.shape[0]
        beat_frames = np.linspace(0, max(1, n_frames - 1), num=max(4, int(duration / 0.5)), dtype=int)

    beat_times = librosa.frames_to_time(beat_frames, sr=sr, hop_length=hop)
    downbeat_times = beat_times[::4]

    chroma_cqt = librosa.feature.chroma_cqt(y=y_harm, sr=sr, hop_length=hop)
    key_info = _estimate_key([float(v) for v in np.mean(chroma_cqt, axis=1)])

    chroma_cens = librosa.feature.chroma_cens(y=y_harm, sr=sr, hop_length=hop)
    mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=13, hop_length=hop)
    rms = librosa.feature.rms(y=y, hop_length=hop)

    # 300-3400 Hz STFT vocal-band energy ratio and 2-second vocal density curve
    mag = np.abs(librosa.stft(y, n_fft=2048, hop_length=hop))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)
    voc_mask = (freqs >= 300.0) & (freqs <= 3400.0)
    full_e = np.sqrt(np.mean(mag * mag, axis=0) + 1e-12)
    voc_e = np.sqrt(np.mean(mag[voc_mask] * mag[voc_mask], axis=0) + 1e-12)
    voc_ratio = np.clip(voc_e / np.maximum(full_e, 1e-6), 0.0, 1.0)[None, :]
    frame_times = librosa.frames_to_time(np.arange(mag.shape[1]), sr=sr, hop_length=hop)

    step = 2.0
    vocal_curve: list[dict[str, float]] = []
    t = 0.0
    while t < duration - 1e-6:
        mask_t = (frame_times >= t) & (frame_times < t + step)
        if np.any(mask_t):
            vf = voc_e[mask_t]
            ff = full_e[mask_t]
            mean_f = float(np.mean(ff))
            mean_v = float(np.mean(vf))
            if mean_f < 1e-4:
                dens = 0.0
            else:
                ratio = min(1.0, mean_v / max(mean_f, 1e-6))
                cv = float(np.std(vf) / max(mean_v, 1e-6))
                gate = min(1.0, mean_f / 0.02)
                dens = min(1.0, max(0.0, ratio * (0.45 + 0.55 * min(1.0, cv / 0.45)) * gate))
        else:
            dens = 0.0
        vocal_curve.append({"t_sec": round(t, 2), "density": round(dens, 3)})
        t += step

    beat_chroma = librosa.util.sync(chroma_cens, beat_frames, aggregate=np.median)
    beat_mfcc = librosa.util.sync(mfcc, beat_frames, aggregate=np.mean)
    beat_rms = librosa.util.sync(rms, beat_frames, aggregate=np.mean)[0]
    beat_voc = librosa.util.sync(voc_ratio, beat_frames, aggregate=np.mean)[0]

    n_b = len(beat_times)
    beat_chroma = beat_chroma[:, :n_b]
    beat_mfcc = beat_mfcc[:, :n_b]
    beat_rms = beat_rms[:n_b]
    beat_voc = beat_voc[:n_b]

    # Sharp percussive onsets (backtracked) for speed-ramp and whip-pan targeting
    onset_frames = librosa.onset.onset_detect(
        onset_envelope=oenv, sr=sr, hop_length=hop, backtrack=True, delta=0.18, wait=max(4, int(0.35 * sr / hop))
    )
    onset_strengths = oenv[onset_frames] if len(onset_frames) else np.array([])
    if len(onset_frames) > 24:
        top_idx = np.sort(np.argsort(onset_strengths)[-24:])
        onset_frames = onset_frames[top_idx]
    strong_onsets = [round(float(ts), 3) for ts in librosa.frames_to_time(onset_frames, sr=sr, hop_length=hop)]

    # Energy drops across ~1.5s RMS windows
    rms_1d = rms[0]
    rms_times = librosa.frames_to_time(np.arange(len(rms_1d)), sr=sr, hop_length=hop)
    win = max(1, int(1.5 * sr / hop))
    drops: list[float] = []
    if len(rms_1d) > win * 2:
        diffs = [float(np.mean(rms_1d[i : i + win]) - np.mean(rms_1d[i - win : i])) for i in range(win, len(rms_1d) - win)]
        thresh = float(np.mean(diffs) + 1.65 * np.std(diffs))
        last_t = -10.0
        for idx, val in enumerate(diffs):
            t_cur = float(rms_times[idx + win])
            if val > thresh and (t_cur - last_t) >= 8.0:
                drops.append(round(t_cur, 3))
                last_t = t_cur

    return {
        "librosa_version": str(getattr(librosa, "__version__", "unknown")),
        "duration_sec": round(duration, 3),
        "bpm": round(bpm, 2),
        "beat_times": beat_times,
        "downbeat_times": downbeat_times,
        "beat_chroma": beat_chroma,
        "beat_mfcc": beat_mfcc,
        "beat_rms": beat_rms,
        "beat_voc": beat_voc,
        "vocal_density_curve": vocal_curve,
        "instrumental_windows": _extract_instrumental_windows(vocal_curve, step_sec=step, total_duration=duration),
        "strong_onsets_sec": strong_onsets,
        "energy_drops_sec": drops[:10],
        **key_info,
    }


def _analyze_ffmpeg_fallback(audio_path: Path) -> dict[str, Any]:
    """Compact fallback when librosa is not installed: FFprobe duration + FFmpeg 300-3400 Hz vocal windows."""
    sr = 8000
    dur = _get_audio_duration_ffprobe(audio_path) or 60.0
    full_pcm = _decode_pcm_ffmpeg(audio_path, sample_rate=sr)
    band_pcm = _decode_pcm_ffmpeg(audio_path, sample_rate=sr, af="highpass=f=300,lowpass=f=3400")

    step = 2.0
    curve: list[dict[str, float]] = []
    if full_pcm is not None and band_pcm is not None:
        win_n = int(round(step * sr))
        n_min = min(len(full_pcm), len(band_pcm))
        dur = round(n_min / float(sr), 3)
        idx = 0
        t = 0.0
        while idx < n_min:
            end = min(n_min, idx + win_n)
            m = end - idx
            rf = math.sqrt(sum((full_pcm[k] / 32768.0) ** 2 for k in range(idx, end)) / m)
            rb = math.sqrt(sum((band_pcm[k] / 32768.0) ** 2 for k in range(idx, end)) / m)
            dens = min(1.0, rb / max(rf, 1e-6)) * min(1.0, rf / 0.04) if rf >= 0.005 else 0.0
            curve.append({"t_sec": round(t, 2), "density": round(dens, 3)})
            idx += win_n
            t += step

    # Uniform 108 BPM placeholder grid until librosa is installed
    bpm = 108.0
    ibi = 60.0 / bpm
    beats = [round(k * ibi, 3) for k in range(int(dur / ibi))]
    return {
        "schema_version": "2.1",
        "source_audio": str(audio_path.resolve()),
        "backend": "ffmpeg-fallback",
        "harmonic_backend": "unavailable",
        "warning": "librosa is not installed; install `pip install librosa soundfile` for accurate BPM, Camelot key, and sections.",
        "duration_sec": dur,
        "bpm": bpm,
        "beats_sec": beats,
        "downbeats_sec": beats[::4],
        "energy_drops_sec": beats[::32][:6],
        "strong_onsets_sec": [],
        "estimated_key": "C major",
        "camelot_code": "8B",
        "key_confidence": 0.0,
        "compatible_camelot_codes": compatible_camelot_codes("8B"),
        "vocal_density_curve": curve,
        "instrumental_windows": _extract_instrumental_windows(curve, step_sec=step, total_duration=dur),
        "sections": [],
    }


def analyze_bgm(audio_path: Path, output_path: Path, n_sections: int = 6) -> dict[str, Any]:
    """Run single-pass librosa beat, harmonic, vocal, onset, and section analysis and write JSON."""
    if not audio_path.is_file():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    mods = _try_import_librosa()
    if mods is None:
        payload = _analyze_ffmpeg_fallback(audio_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return payload

    librosa, np = mods
    feat = _extract_core_features(audio_path)
    beat_times = feat["beat_times"]
    n_b = len(beat_times)
    k = max(2, min(n_sections, max(2, n_b // 4)))

    mfcc_z = (feat["beat_mfcc"] - np.mean(feat["beat_mfcc"], axis=1, keepdims=True)) / (
        np.std(feat["beat_mfcc"], axis=1, keepdims=True) + 1e-6
    )
    stacked = np.vstack([feat["beat_chroma"] * 1.4, mfcc_z * 0.4])
    bound_beats = librosa.segment.agglomerative(stacked, k=k)
    bound_beats = sorted(set(int(b) for b in bound_beats if 0 <= int(b) < n_b))
    if not bound_beats or bound_beats[0] != 0:
        bound_beats = [0] + bound_beats

    rms_vals = feat["beat_rms"]
    q35 = float(np.percentile(rms_vals, 35))
    q72 = float(np.percentile(rms_vals, 72))
    max_rms = float(np.max(rms_vals)) if len(rms_vals) else 1.0

    sections: list[dict[str, Any]] = []
    for idx, b_start in enumerate(bound_beats):
        b_end = bound_beats[idx + 1] if idx + 1 < len(bound_beats) else n_b
        t_start = 0.0 if idx == 0 else float(beat_times[b_start])
        t_end = feat["duration_sec"] if idx + 1 == len(bound_beats) else float(beat_times[b_end])
        seg_rms = rms_vals[b_start:b_end]
        seg_voc = feat["beat_voc"][b_start:b_end]
        avg_e = float(np.mean(seg_rms)) if len(seg_rms) else 0.0
        avg_v = float(np.mean(seg_voc)) if len(seg_voc) else 0.0

        e_label = "calm" if avg_e <= q35 else ("peak" if avg_e >= q72 else "medium")
        if idx == 0 and (t_end - t_start) <= 35.0:
            role = "intro"
        elif idx == len(bound_beats) - 1:
            role = "outro_resolve"
        elif e_label == "peak":
            role = "climax_drop"
        elif avg_v <= 0.48:
            role = "dialogue_pocket"
        else:
            role = "verse_or_travel"

        sections.append(
            {
                "section_index": idx + 1,
                "start_sec": round(t_start, 2),
                "end_sec": round(t_end, 2),
                "duration_sec": round(max(0.0, t_end - t_start), 2),
                "beat_range": [int(b_start), int(b_end)],
                "avg_energy_norm": round(avg_e / max(max_rms, 1e-6), 3),
                "energy_label": e_label,
                "avg_vocal_ratio": round(avg_v, 3),
                "suggested_role": role,
            }
        )

    payload = {
        "schema_version": "2.1",
        "source_audio": str(audio_path.resolve()),
        "backend": "librosa",
        "harmonic_backend": "librosa",
        "librosa_version": feat["librosa_version"],
        "duration_sec": feat["duration_sec"],
        "bpm": feat["bpm"],
        "beats_sec": [round(float(t), 3) for t in beat_times],
        "downbeats_sec": [round(float(t), 3) for t in feat["downbeat_times"]],
        "energy_drops_sec": feat["energy_drops_sec"],
        "strong_onsets_sec": feat["strong_onsets_sec"],
        "estimated_key": feat["estimated_key"],
        "camelot_code": feat["camelot_code"],
        "key_confidence": feat["key_confidence"],
        "compatible_camelot_codes": feat["compatible_camelot_codes"],
        "vocal_density_curve": feat["vocal_density_curve"],
        "instrumental_windows": feat["instrumental_windows"],
        "sections": sections,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def stitch_preview(
    track_a: Path,
    track_b: Path,
    cut_a: float,
    start_b: float,
    out_path: Path,
    pre_sec: float = 15.0,
    post_sec: float = 15.0,
    crossfade: float = 3.0,
) -> dict[str, Any]:
    """Render a 30s 48 kHz stereo MP3 crossfade bridge preview between Track A and Track B via FFmpeg."""
    if not track_a.is_file():
        raise FileNotFoundError(f"Track A not found: {track_a}")
    if not track_b.is_file():
        raise FileNotFoundError(f"Track B not found: {track_b}")

    dur_a = _get_audio_duration_ffprobe(track_a)
    dur_b = _get_audio_duration_ffprobe(track_b)
    if dur_a is None or dur_b is None:
        raise RuntimeError("Could not probe audio durations via ffprobe.")

    xf_req = max(0.2, float(crossfade))
    half_xf = xf_req * 0.5
    a_end = min(dur_a, max(0.5, cut_a + half_xf))
    a_start = max(0.0, a_end - (max(1.0, pre_sec) + half_xf))
    seg_a_dur = max(0.5, a_end - a_start)

    b_start = max(0.0, min(max(0.0, dur_b - 0.5), start_b))
    missing_tail = max(0.0, (pre_sec + half_xf) - seg_a_dur)
    b_target_dur = max(1.0, post_sec) + half_xf + min(missing_tail, half_xf)
    b_end = min(dur_b, b_start + b_target_dur)
    seg_b_dur = max(0.5, b_end - b_start)

    xf = round(min(xf_req, seg_a_dur * 0.45, seg_b_dur * 0.45), 3)
    fade_in = min(0.4, seg_a_dur * 0.2)
    fade_out = min(0.6, seg_b_dur * 0.2)
    fade_out_st = max(0.0, seg_b_dur - fade_out)

    filter_complex = (
        f"[0:a]atrim=start={a_start:.3f}:end={a_end:.3f},asetpts=PTS-STARTPTS,"
        f"aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo,"
        f"afade=t=in:st=0:d={fade_in:.3f}[a0];"
        f"[1:a]atrim=start={b_start:.3f}:end={b_end:.3f},asetpts=PTS-STARTPTS,"
        f"aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo,"
        f"afade=t=out:st={fade_out_st:.3f}:d={fade_out:.3f}[a1];"
        f"[a0][a1]acrossfade=d={xf:.3f}:c1=tri:c2=tri[out]"
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(track_a), "-i", str(track_b),
            "-filter_complex", filter_complex,
            "-map", "[out]",
            "-c:a", "libmp3lame", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            str(out_path),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0 or not out_path.is_file():
        raise RuntimeError(f"FFmpeg stitch-preview failed: {proc.stderr.strip()}")

    return {
        "status": "ok",
        "output": str(out_path.resolve()),
        "track_a": str(track_a.resolve()),
        "track_b": str(track_b.resolve()),
        "track_a_window_sec": [round(a_start, 3), round(a_end, 3)],
        "track_b_window_sec": [round(b_start, 3), round(b_end, 3)],
        "cut_a_sec": round(cut_a, 3),
        "start_b_sec": round(b_start, 3),
        "crossfade_sec": xf,
        "bridge_center_in_preview_sec": round(max(0.0, seg_a_dur - xf * 0.5), 3),
        "duration_sec": _get_audio_duration_ffprobe(out_path),
        "sample_rate": 48000,
        "channels": 2,
    }


def cmd_find_bridge(
    track_a: Path,
    track_b: Path,
    min_cut_a: float,
    max_start_b: float,
    crossfade: float,
    top_k: int,
    out_path: Path,
    render_preview: Path | None = None,
) -> dict[str, Any]:
    librosa, np = _require_librosa()
    fa = _extract_core_features(track_a)
    fb = _extract_core_features(track_b)

    camelot_compatible = fb["camelot_code"] in fa["compatible_camelot_codes"]
    bpm_a = max(fa["bpm"], 1e-6)
    bpm_b = max(fb["bpm"], 1e-6)
    best_ratio = min([bpm_b / bpm_a, (bpm_b * 2.0) / bpm_a, (bpm_b * 0.5) / bpm_a], key=lambda r: abs(r - 1.0))
    tempo_diff_pct = round(abs(best_ratio - 1.0) * 100.0, 2)

    # librosa.segment.cross_similarity(data, data_ref) returns shape (n_ref, n), so R[ia, jb] = (A[ia], B[jb]).
    sim = librosa.segment.cross_similarity(
        fb["beat_chroma"],
        fa["beat_chroma"],
        k=fa["beat_chroma"].shape[1],
        metric="cosine",
        mode="affinity",
    )

    win_beats = 8
    cand_a = [
        i
        for i in range(0, len(fa["beat_times"]) - win_beats, 4)
        if float(fa["beat_times"][i]) >= min_cut_a
        and float(fa["beat_times"][i]) <= max(min_cut_a + 1.0, fa["duration_sec"] - crossfade - 2.0)
    ] or [max(0, len(fa["beat_times"]) // 2)]
    cand_b = [
        j
        for j in range(0, len(fb["beat_times"]) - win_beats, 4)
        if float(fb["beat_times"][j]) <= max_start_b
        and float(fb["beat_times"][j]) <= max(1.0, fb["duration_sec"] - crossfade - 6.0)
    ] or [0]

    rms_a_max = float(np.max(fa["beat_rms"])) + 1e-6
    rms_b_max = float(np.max(fb["beat_rms"])) + 1e-6

    scored: list[dict[str, Any]] = []
    for ia in cand_a:
        ea = float(np.mean(fa["beat_rms"][ia : ia + win_beats])) / rms_a_max
        va = float(np.mean(fa["beat_voc"][ia : ia + win_beats]))
        for jb in cand_b:
            eb = float(np.mean(fb["beat_rms"][jb : jb + win_beats])) / rms_b_max
            vb = float(np.mean(fb["beat_voc"][jb : jb + win_beats]))
            diag = [float(sim[ia + d, jb + d]) for d in range(win_beats) if ia + d < sim.shape[0] and jb + d < sim.shape[1]]
            harm_sim = sum(diag) / max(1, len(diag))
            energy_match = 1.0 - min(1.0, abs(ea - eb))
            vocal_clean = 1.0 - 0.5 * (va + vb)
            score = 0.55 * harm_sim + 0.25 * energy_match + 0.20 * vocal_clean
            cut_a_sec = round(float(fa["beat_times"][ia]), 2)
            start_b_sec = round(float(fb["beat_times"][jb]), 2)
            scored.append(
                {
                    "score": round(score, 4),
                    "cut_a_sec": cut_a_sec,
                    "start_b_sec": start_b_sec,
                    "crossfade_sec": round(crossfade, 2),
                    "harmonic_similarity": round(harm_sim, 3),
                    "energy_match": round(energy_match, 3),
                    "avg_bridge_vocal_ratio": round(0.5 * (va + vb), 3),
                    "stitch_preview_cmd": (
                        f"python3 scripts/librosa_music_lab.py stitch-preview "
                        f"--track-a \"{track_a}\" --track-b \"{track_b}\" "
                        f"--cut-a {cut_a_sec} --start-b {start_b_sec} "
                        f"--crossfade {crossfade:.1f} --out ./work/bgm_bridge_preview.mp3"
                    ),
                }
            )

    scored.sort(key=lambda item: item["score"], reverse=True)
    picked: list[dict[str, Any]] = []
    for item in scored:
        if any(abs(item["cut_a_sec"] - p["cut_a_sec"]) < 6.0 and abs(item["start_b_sec"] - p["start_b_sec"]) < 6.0 for p in picked):
            continue
        picked.append(item)
        if len(picked) >= top_k:
            break

    warnings: list[str] = []
    if not camelot_compatible:
        warnings.append(
            f"Camelot mismatch: Track A is {fa['camelot_code']} ({fa['estimated_key']}), "
            f"Track B is {fb['camelot_code']} ({fb['estimated_key']}); compatible targets: {fa['compatible_camelot_codes']}."
        )
    if tempo_diff_pct > 6.0:
        warnings.append(
            f"Tempo gap is {tempo_diff_pct}% ({fa['bpm']} vs {fb['bpm']} BPM). "
            "Exceeds the +/-6% phase-vocoder guardrail; bridge through a calm pad or swap Track B."
        )

    preview_info = None
    if render_preview is not None and picked:
        top = picked[0]
        preview_info = stitch_preview(
            track_a=track_a,
            track_b=track_b,
            cut_a=top["cut_a_sec"],
            start_b=top["start_b_sec"],
            out_path=render_preview,
            crossfade=crossfade,
        )

    result = {
        "track_a": {
            "path": str(track_a.resolve()),
            "duration_sec": fa["duration_sec"],
            "bpm": fa["bpm"],
            "estimated_key": fa["estimated_key"],
            "camelot_code": fa["camelot_code"],
            "compatible_camelot_codes": fa["compatible_camelot_codes"],
        },
        "track_b": {
            "path": str(track_b.resolve()),
            "duration_sec": fb["duration_sec"],
            "bpm": fb["bpm"],
            "estimated_key": fb["estimated_key"],
            "camelot_code": fb["camelot_code"],
        },
        "camelot_compatible": camelot_compatible,
        "tempo_diff_pct": tempo_diff_pct,
        "warnings": warnings,
        "top_bridges": picked,
        "rendered_preview": preview_info,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def cmd_loop_points(audio_path: Path, target_duration: float, top_k: int, out_path: Path) -> dict[str, Any]:
    librosa, np = _require_librosa()
    feat = _extract_core_features(audio_path)
    dur = feat["duration_sec"]
    beat_times = feat["beat_times"]
    n_b = len(beat_times)

    delta = target_duration - dur
    mode = "extend_loop" if delta > 2.0 else ("shorten_to_ending" if delta < -2.0 else "exact")

    rec = librosa.segment.recurrence_matrix(
        feat["beat_chroma"], k=max(1, n_b - 1), metric="cosine", mode="affinity", sym=True, self=False
    )
    rms_max = float(np.max(feat["beat_rms"])) + 1e-6

    candidates: list[dict[str, Any]] = []
    win_beats = 8
    for i in range(8, max(9, n_b - win_beats), 4):
        ti = float(beat_times[i])
        for j in range(4, max(5, n_b - win_beats), 4):
            if i == j:
                continue
            tj = float(beat_times[j])
            shift_sec = ti - tj
            if mode == "extend_loop" and shift_sec <= 8.0:
                continue
            if mode == "shorten_to_ending" and shift_sec >= -8.0:
                continue
            if mode == "exact" and abs(shift_sec) < 8.0:
                continue

            new_dur = dur + shift_sec
            dur_err = abs(new_dur - target_duration)
            if mode != "exact" and dur_err > max(12.0, abs(delta) * 0.35):
                continue

            diag = [float(rec[i + d, j + d]) for d in range(win_beats) if i + d < n_b and j + d < n_b]
            harm_sim = sum(diag) / max(1, len(diag))
            e_diff = abs(float(feat["beat_rms"][i]) - float(feat["beat_rms"][j])) / rms_max
            dur_fit = max(0.0, 1.0 - dur_err / 20.0)
            score = 0.55 * harm_sim + 0.25 * (1.0 - min(1.0, e_diff)) + 0.20 * dur_fit
            candidates.append(
                {
                    "score": round(score, 4),
                    "jump_from_sec": round(ti, 2),
                    "jump_to_sec": round(tj, 2),
                    "resulting_duration_sec": round(new_dur, 2),
                    "duration_error_sec": round(dur_err, 2),
                    "harmonic_similarity": round(harm_sim, 3),
                }
            )

    candidates.sort(key=lambda c: c["score"], reverse=True)
    picked: list[dict[str, Any]] = []
    for item in candidates:
        if any(abs(item["jump_from_sec"] - p["jump_from_sec"]) < 6.0 and abs(item["jump_to_sec"] - p["jump_to_sec"]) < 6.0 for p in picked):
            continue
        picked.append(item)
        if len(picked) >= top_k:
            break

    result = {
        "source_path": str(audio_path.resolve()),
        "source_duration_sec": dur,
        "target_duration_sec": round(target_duration, 2),
        "mode": mode,
        "bpm": feat["bpm"],
        "camelot_code": feat["camelot_code"],
        "splice_candidates": picked,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Unified librosa music analyzer, bridge finder, preview stitcher, and loop planner."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_an = sub.add_parser("analyze", help="Single-pass beat, Camelot key, vocal-window, onset, and section analysis.")
    p_an.add_argument("--input", "-i", required=True, help="Path to local MP3/WAV/M4A BGM file.")
    p_an.add_argument("--output", "--out", "-o", default="./work/beat_map.json", help="Output beat_map.json path.")
    p_an.add_argument("--sections", "-k", type=int, default=6, help="Target phrase section count (default: 6).")

    p_st = sub.add_parser("structure", help="Alias for analyze (defaults output to ./work/music_structure.json).")
    p_st.add_argument("--input", "-i", required=True, help="Path to local MP3/WAV/M4A BGM file.")
    p_st.add_argument("--out", "--output", "-o", default="./work/music_structure.json", help="Output JSON path.")
    p_st.add_argument("--sections", "-k", type=int, default=6, help="Target phrase section count (default: 6).")

    p_br = sub.add_parser("find-bridge", help="Rank Camelot-compatible, beat-aligned bridge points between two tracks.")
    p_br.add_argument("--track-a", required=True, help="Outgoing Track A path.")
    p_br.add_argument("--track-b", required=True, help="Incoming Track B path.")
    p_br.add_argument("--min-cut-a", type=float, default=30.0, help="Earliest cut timestamp in Track A (default: 30s).")
    p_br.add_argument("--max-start-b", type=float, default=60.0, help="Latest entry timestamp in Track B (default: 60s).")
    p_br.add_argument("--crossfade", type=float, default=3.0, help="Crossfade duration in seconds (default: 3.0).")
    p_br.add_argument("--top-k", type=int, default=3, help="Number of top candidates to return (default: 3).")
    p_br.add_argument("--render-preview", help="Optional MP3 path to immediately render the top bridge preview.")
    p_br.add_argument("--out", "--output", "-o", default="./work/bridge_candidates.json", help="Output JSON path.")

    p_sp = sub.add_parser("stitch-preview", help="Render a 30s 48 kHz stereo MP3 crossfade bridge preview via FFmpeg.")
    p_sp.add_argument("--track-a", required=True, help="Path to outgoing BGM track A.")
    p_sp.add_argument("--track-b", required=True, help="Path to incoming BGM track B.")
    p_sp.add_argument("--cut-a", type=float, required=True, help="Exit timestamp (sec) in Track A.")
    p_sp.add_argument("--start-b", type=float, required=True, help="Entry timestamp (sec) in Track B.")
    p_sp.add_argument("--pre-sec", type=float, default=15.0, help="Seconds of Track A before bridge (default: 15.0).")
    p_sp.add_argument("--post-sec", type=float, default=15.0, help="Seconds of Track B after bridge (default: 15.0).")
    p_sp.add_argument("--crossfade", type=float, default=3.0, help="Crossfade duration in seconds (default: 3.0).")
    p_sp.add_argument("--out", "--output", "-o", default="./work/bgm_bridge_preview.mp3", help="Output MP3 preview path.")

    p_lp = sub.add_parser("loop-points", help="Find self-similar beat-aligned splice bars to extend or shorten a track.")
    p_lp.add_argument("--input", "-i", required=True, help="Path to local MP3/WAV/M4A track.")
    p_lp.add_argument("--target-duration", type=float, required=True, help="Desired final track duration in seconds.")
    p_lp.add_argument("--top-k", type=int, default=3, help="Number of top splice candidates to return (default: 3).")
    p_lp.add_argument("--out", "--output", "-o", default="./work/loop_plan.json", help="Output JSON path.")

    p_cat = sub.add_parser("catalog", help="Output CC0 track candidates and Lyria 3.5 preview commands.")
    p_cat.add_argument("--output", "--out", "-o", help="Optional JSON file path to save catalog.")

    args = parser.parse_args(argv)

    if args.command in {"analyze", "structure"}:
        out_p = Path(args.output if args.command == "analyze" else args.out).resolve()
        res = analyze_bgm(Path(args.input).expanduser().resolve(), out_p, n_sections=args.sections)
        summary = {
            "backend": res["backend"],
            "harmonic_backend": res.get("harmonic_backend"),
            "bpm": res["bpm"],
            "duration_sec": res.get("duration_sec"),
            "estimated_key": res.get("estimated_key"),
            "camelot_code": res.get("camelot_code"),
            "key_confidence": res.get("key_confidence"),
            "compatible_camelot_codes": res.get("compatible_camelot_codes"),
            "beat_count": len(res.get("beats_sec") or []),
            "downbeat_count": len(res.get("downbeats_sec") or []),
            "sections_count": len(res.get("sections") or []),
            "energy_drops_sec": res.get("energy_drops_sec"),
            "vocal_curve_bins": len(res.get("vocal_density_curve") or []),
            "instrumental_windows_count": len(res.get("instrumental_windows") or []),
            "output": str(out_p),
        }
        if res.get("warning"):
            summary["warning"] = res["warning"]
        print(json.dumps(summary, indent=2))
        return 0

    if args.command == "find-bridge":
        res = cmd_find_bridge(
            track_a=Path(args.track_a).expanduser().resolve(),
            track_b=Path(args.track_b).expanduser().resolve(),
            min_cut_a=args.min_cut_a,
            max_start_b=args.max_start_b,
            crossfade=args.crossfade,
            top_k=args.top_k,
            out_path=Path(args.out).resolve(),
            render_preview=Path(args.render_preview).expanduser().resolve() if args.render_preview else None,
        )
        print(
            json.dumps(
                {
                    "camelot_compatible": res["camelot_compatible"],
                    "tempo_diff_pct": res["tempo_diff_pct"],
                    "warnings": res["warnings"],
                    "top_bridge": res["top_bridges"][0] if res["top_bridges"] else None,
                    "rendered_preview": res["rendered_preview"],
                    "output": str(Path(args.out).resolve()),
                },
                indent=2,
            )
        )
        return 0

    if args.command == "stitch-preview":
        res = stitch_preview(
            track_a=Path(args.track_a).expanduser().resolve(),
            track_b=Path(args.track_b).expanduser().resolve(),
            cut_a=args.cut_a,
            start_b=args.start_b,
            out_path=Path(args.out).expanduser().resolve(),
            pre_sec=args.pre_sec,
            post_sec=args.post_sec,
            crossfade=args.crossfade,
        )
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "loop-points":
        res = cmd_loop_points(
            audio_path=Path(args.input).expanduser().resolve(),
            target_duration=args.target_duration,
            top_k=args.top_k,
            out_path=Path(args.out).resolve(),
        )
        print(
            json.dumps(
                {
                    "mode": res["mode"],
                    "source_duration_sec": res["source_duration_sec"],
                    "target_duration_sec": res["target_duration_sec"],
                    "top_splice": res["splice_candidates"][0] if res["splice_candidates"] else None,
                    "output": str(Path(args.out).resolve()),
                },
                indent=2,
            )
        )
        return 0

    catalog = {"cc0_candidates": CC0_CATALOG, "lyria_35_previews": LYRIA_PRESETS}
    text = json.dumps(catalog, indent=2)
    if args.output:
        out_p = Path(args.output).resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
