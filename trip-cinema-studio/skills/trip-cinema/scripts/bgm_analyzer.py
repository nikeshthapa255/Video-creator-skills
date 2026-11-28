#!/usr/bin/env python3
"""BGM beat/downbeat/energy/harmonic/vocal analyzer, bridge previewer, and Gate 3 track catalog helper (v0.3.0).

Subcommands:
  analyze         Extract BPM, beats, downbeats, energy drops, musical key + Camelot code,
                  vocal density curve (2s resolution), and low-vocal instrumental windows to `beat_map.json`.
                  Tiered backends:
                    - Beats: `beat_this` -> `librosa` -> pure-Python spectral-flux fallback
                    - Key & vocals: `librosa` -> `numpy` FFT -> pure-Python Goertzel chroma + FFmpeg bandpass RMS
  stitch-preview  Render a 30s (configurable) 48 kHz stereo MP3 crossfade bridge preview between
                  two BGM tracks for Gate 3 auditioning.
  catalog         Emit open-source/CC0 track candidates + `gemini-api music` (`lyria-3.5`) preview metadata.
"""

from __future__ import annotations

import argparse
import array
import json
import math
import struct
import subprocess
import tempfile
import wave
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

# Pitch classes indexed 0..11 = C, C#, D, Eb, E, F, F#, G, Ab, A, Bb, B
PITCH_NAMES_MAJOR = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
PITCH_NAMES_MINOR = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]

# Standard Camelot wheel mapping indexed by tonic pitch class 0..11
CAMELOT_MAJOR = ["8B", "3B", "10B", "5B", "12B", "7B", "2B", "9B", "4B", "11B", "6B", "1B"]
CAMELOT_MINOR = ["5A", "12A", "7A", "2A", "9A", "4A", "11A", "6A", "1A", "8A", "3A", "10A"]

# Krumhansl-Schmuckler tonal hierarchy profiles (starting at tonic)
KS_MAJOR_PROFILE = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
KS_MINOR_PROFILE = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]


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
    prev_num = 12 if num == 1 else num - 1
    next_num = 1 if num == 12 else num + 1
    rel_letter = "A" if letter == "B" else "B"
    return [f"{num}{letter}", f"{prev_num}{letter}", f"{next_num}{letter}", f"{num}{rel_letter}"]


def _pearson_corr_12(x: list[float], y: list[float]) -> float:
    mx = sum(x) / 12.0
    my = sum(y) / 12.0
    num = sum((a - mx) * (b - my) for a, b in zip(x, y))
    dx = sum((a - mx) ** 2 for a in x)
    dy = sum((b - my) ** 2 for b in y)
    denom = math.sqrt(dx * dy)
    return (num / denom) if denom > 1e-12 else 0.0


def _estimate_key_from_chroma(chroma: list[float]) -> dict[str, Any]:
    """Match a 12-pitch-class chroma vector against Krumhansl-Schmuckler major/minor profiles."""
    total = sum(chroma)
    if len(chroma) != 12 or total <= 1e-9:
        return {
            "estimated_key": "C major",
            "camelot_code": "8B",
            "key_confidence": 0.0,
            "compatible_camelot_codes": compatible_camelot_codes("8B"),
        }

    norm = [c / total for c in chroma]
    scored: list[tuple[float, str, str]] = []
    for tonic in range(12):
        rot = [norm[(tonic + i) % 12] for i in range(12)]
        r_maj = _pearson_corr_12(rot, KS_MAJOR_PROFILE)
        scored.append((r_maj, f"{PITCH_NAMES_MAJOR[tonic]} major", CAMELOT_MAJOR[tonic]))
        r_min = _pearson_corr_12(rot, KS_MINOR_PROFILE)
        scored.append((r_min, f"{PITCH_NAMES_MINOR[tonic]} minor", CAMELOT_MINOR[tonic]))

    scored.sort(key=lambda t: t[0], reverse=True)
    best_r, best_key, best_cam = scored[0]
    second_r = scored[1][0] if len(scored) > 1 else 0.0
    margin = max(0.0, best_r - second_r)
    confidence = max(0.0, min(1.0, 0.65 * max(0.0, best_r) + 0.35 * min(1.0, margin * 4.0)))
    return {
        "estimated_key": best_key,
        "camelot_code": best_cam,
        "key_confidence": round(confidence, 3),
        "compatible_camelot_codes": compatible_camelot_codes(best_cam),
    }


def _extract_instrumental_windows(
    vocal_curve: list[dict[str, float]],
    step_sec: float = 2.0,
    total_duration: float | None = None,
    threshold: float = 0.48,
) -> list[dict[str, Any]]:
    """Group contiguous low-vocal-density bins into instrumental windows for bridges & sonic postcards."""
    if not vocal_curve:
        return []

    densities = [float(pt["density"]) for pt in vocal_curve]
    eff_thresh = threshold
    if not any(d <= eff_thresh for d in densities):
        # Fallback for dense mid-range tracks: pick lowest 30% quartile if under 0.68
        s_dens = sorted(densities)
        q30 = s_dens[int(0.30 * (len(s_dens) - 1))]
        if q30 <= 0.68:
            eff_thresh = q30 + 0.02

    windows: list[dict[str, Any]] = []
    run_start: float | None = None
    run_vals: list[float] = []
    run_end: float = 0.0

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
    """Decode audio stream to mono 16-bit signed LE PCM via FFmpeg with optional audio filter."""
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


def _analyze_harmonic_vocal_librosa(audio_path: Path) -> dict[str, Any] | None:
    """Tier 1 harmonic + vocal analysis using librosa chroma_cqt and STFT vocal-band ratio."""
    try:
        import librosa  # type: ignore
        import numpy as np  # type: ignore

        y, sr = librosa.load(str(audio_path), sr=22050, mono=True)
        duration = float(len(y) / sr) if sr else 0.0
        if len(y) < 1024:
            return None

        chroma_mat = librosa.feature.chroma_cqt(y=y, sr=sr)
        chroma_vec = [float(v) for v in np.mean(chroma_mat, axis=1)]
        key_info = _estimate_key_from_chroma(chroma_vec)

        # 2-second vocal density curve from 300-3400 Hz STFT energy ratio + modulation
        n_fft = 2048
        hop = 512
        mag = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop))
        freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
        vocal_mask = (freqs >= 300.0) & (freqs <= 3400.0)
        full_e = np.sqrt(np.mean(mag * mag, axis=0) + 1e-12)
        voc_e = np.sqrt(np.mean(mag[vocal_mask] * mag[vocal_mask], axis=0) + 1e-12)
        times = librosa.frames_to_time(np.arange(mag.shape[1]), sr=sr, hop_length=hop)

        step = 2.0
        curve: list[dict[str, float]] = []
        t = 0.0
        while t < duration - 1e-6:
            mask_t = (times >= t) & (times < t + step)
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
            curve.append({"t_sec": round(t, 2), "density": round(dens, 3)})
            t += step

        return {
            "harmonic_backend": "librosa",
            **key_info,
            "vocal_density_curve": curve,
            "instrumental_windows": _extract_instrumental_windows(curve, step_sec=step, total_duration=duration),
        }
    except Exception:  # noqa: BLE001
        return None


def _analyze_harmonic_vocal_numpy(audio_path: Path) -> dict[str, Any] | None:
    """Tier 2 harmonic + vocal analysis using NumPy rfft chroma and 300-3400 Hz energy ratio."""
    try:
        import numpy as np  # type: ignore

        sr = 8000
        pcm = _decode_pcm_ffmpeg(audio_path, sample_rate=sr)
        if pcm is None and audio_path.suffix.lower() == ".wav":
            samples_f, sr = _read_wav_mono_samples(audio_path)
            y = np.asarray(samples_f, dtype=np.float64)
        elif pcm is not None:
            y = np.asarray(pcm, dtype=np.float64) / 32768.0
        else:
            return None

        duration = len(y) / float(sr) if sr else 0.0
        if len(y) < 1024:
            return None

        # Windowed FFT chroma across up to 32 evenly spaced 4096-sample frames
        frame_len = min(4096, len(y))
        win = np.hanning(frame_len)
        freqs = np.fft.rfftfreq(frame_len, d=1.0 / sr)
        valid_mask = (freqs >= 65.0) & (freqs <= 2100.0)
        valid_freqs = freqs[valid_mask]
        midi_bins = np.round(12.0 * np.log2(valid_freqs / 440.0) + 69.0).astype(int) % 12

        max_frames = 32
        if len(y) <= frame_len:
            starts = [0]
        else:
            n_frames = min(max_frames, max(1, len(y) // (frame_len // 2)))
            starts = np.linspace(0, len(y) - frame_len, n_frames, dtype=int).tolist()

        chroma = [0.0] * 12
        for st in starts:
            seg = y[st : st + frame_len] * win
            spec = np.abs(np.fft.rfft(seg))[valid_mask]
            for pc in range(12):
                chroma[pc] += float(np.sum(spec[midi_bins == pc]))

        key_info = _estimate_key_from_chroma(chroma)

        # 2s vocal density curve using 300-3400 Hz FFT band ratio + 100ms sub-frame modulation
        step = 2.0
        curve: list[dict[str, float]] = []
        sub_n = max(128, int(sr * 0.1))
        sub_win = np.hanning(sub_n)
        sub_freqs = np.fft.rfftfreq(sub_n, d=1.0 / sr)
        voc_mask = (sub_freqs >= 300.0) & (sub_freqs <= 3400.0)

        t = 0.0
        while t < duration - 1e-6:
            i0 = int(t * sr)
            i1 = min(len(y), int((t + step) * sr))
            seg = y[i0:i1]
            if len(seg) < sub_n:
                curve.append({"t_sec": round(t, 2), "density": 0.0})
                t += step
                continue
            full_rms = float(np.sqrt(np.mean(seg * seg)))
            if full_rms < 0.005:
                dens = 0.0
            else:
                voc_subs: list[float] = []
                full_subs: list[float] = []
                for k in range(0, len(seg) - sub_n + 1, sub_n):
                    sp = np.abs(np.fft.rfft(seg[k : k + sub_n] * sub_win)) ** 2
                    f_e = float(np.sqrt(np.sum(sp) + 1e-12))
                    v_e = float(np.sqrt(np.sum(sp[voc_mask]) + 1e-12))
                    full_subs.append(f_e)
                    voc_subs.append(v_e)
                v_arr = np.asarray(voc_subs, dtype=np.float64)
                f_arr = np.asarray(full_subs, dtype=np.float64)
                ratio = min(1.0, float(np.mean(v_arr) / max(float(np.mean(f_arr)), 1e-6)))
                cv = float(np.std(v_arr) / max(float(np.mean(v_arr)), 1e-6))
                gate = min(1.0, full_rms / 0.04)
                dens = min(1.0, max(0.0, ratio * (0.45 + 0.55 * min(1.0, cv / 0.45)) * gate))
            curve.append({"t_sec": round(t, 2), "density": round(dens, 3)})
            t += step

        return {
            "harmonic_backend": "numpy-fft",
            **key_info,
            "vocal_density_curve": curve,
            "instrumental_windows": _extract_instrumental_windows(curve, step_sec=step, total_duration=duration),
        }
    except Exception:  # noqa: BLE001
        return None


def _goertzel_chroma_pure(samples_f: list[float], sr: int) -> list[float]:
    """Compute 12-pitch-class chroma via Hann-windowed Goertzel across MIDI 36..89 (C2..F6)."""
    n_total = len(samples_f)
    if n_total < 256 or sr <= 0:
        return [0.0] * 12

    frame_len = min(4096, n_total)
    # Precompute Hann window
    denom_w = max(1, frame_len - 1)
    win = [0.5 * (1.0 - math.cos(2.0 * math.pi * i / denom_w)) for i in range(frame_len)]

    # Precompute Goertzel coefficients for MIDI 36 (C2=65.4Hz) through MIDI 89 (F6=1396.9Hz)
    nyquist = sr * 0.48
    note_specs: list[tuple[int, float]] = []
    for midi in range(36, 90):
        freq = 440.0 * (2.0 ** ((midi - 69) / 12.0))
        if freq < 60.0 or freq >= nyquist:
            continue
        omega = 2.0 * math.pi * freq / sr
        note_specs.append((midi % 12, 2.0 * math.cos(omega)))

    # Select up to 12 evenly spaced frames across the track
    max_frames = 12
    if n_total <= frame_len:
        starts = [0]
    else:
        n_frames = min(max_frames, max(1, n_total // frame_len))
        if n_frames == 1:
            starts = [(n_total - frame_len) // 2]
        else:
            step = (n_total - frame_len) / float(n_frames - 1)
            starts = [int(round(k * step)) for k in range(n_frames)]

    chroma = [0.0] * 12
    for st in starts:
        wframe = [samples_f[st + i] * win[i] for i in range(frame_len)]
        for pc, coeff in note_specs:
            s_prev = 0.0
            s_prev2 = 0.0
            for x in wframe:
                s = x + coeff * s_prev - s_prev2
                s_prev2 = s_prev
                s_prev = s
            power = s_prev2 * s_prev2 + s_prev * s_prev - coeff * s_prev * s_prev2
            if power > 0.0:
                chroma[pc] += math.sqrt(power)
    return chroma


def _analyze_harmonic_vocal_pure_python(audio_path: Path) -> dict[str, Any]:
    """Tier 3 pure-Python Goertzel 12-pitch-class chroma + FFmpeg 300-3400 Hz bandpass vocal density."""
    sr = 8000
    full_pcm = _decode_pcm_ffmpeg(audio_path, sample_rate=sr)
    band_pcm = _decode_pcm_ffmpeg(audio_path, sample_rate=sr, af="highpass=f=300,lowpass=f=3400")

    if full_pcm is not None:
        samples_f = [x / 32768.0 for x in full_pcm]
        band_f = [x / 32768.0 for x in band_pcm] if band_pcm is not None else None
    elif audio_path.suffix.lower() == ".wav":
        raw_f, wav_sr = _read_wav_mono_samples(audio_path)
        decim = max(1, int(round(wav_sr / 8000.0)))
        samples_f = raw_f[::decim]
        sr = max(1, wav_sr // decim)
        band_f = None
    else:
        return {
            "harmonic_backend": "pure-python-goertzel",
            "estimated_key": "C major",
            "camelot_code": "8B",
            "key_confidence": 0.0,
            "compatible_camelot_codes": compatible_camelot_codes("8B"),
            "vocal_density_curve": [],
            "instrumental_windows": [],
        }

    duration = len(samples_f) / float(sr) if sr else 0.0
    chroma = _goertzel_chroma_pure(samples_f, sr)
    key_info = _estimate_key_from_chroma(chroma)

    # Compute 2.0s vocal density curve via bandpass RMS / full-band RMS + 100ms modulation
    step = 2.0
    win_n = int(round(step * sr))
    sub_n = max(16, int(round(0.1 * sr)))
    curve: list[dict[str, float]] = []

    if band_f is None:
        # Pure-Python first-order difference approximation if ffmpeg bandpass unavailable
        band_f = [0.0] * len(samples_f)
        for i in range(1, len(samples_f)):
            band_f[i] = samples_f[i] - 0.80 * samples_f[i - 1]

    n_min = min(len(samples_f), len(band_f))
    t = 0.0
    idx = 0
    while idx < n_min:
        end = min(n_min, idx + win_n)
        seg_full = samples_f[idx:end]
        seg_band = band_f[idx:end]
        m = len(seg_full)
        if m == 0:
            break
        rms_full = math.sqrt(sum(x * x for x in seg_full) / m)
        rms_band = math.sqrt(sum(x * x for x in seg_band) / m)
        if rms_full < 0.005:
            dens = 0.0
        else:
            band_ratio = min(1.0, rms_band / max(rms_full, 1e-6))
            sub_rms: list[float] = []
            for k in range(0, m, sub_n):
                chunk = seg_band[k : k + sub_n]
                if chunk:
                    sub_rms.append(math.sqrt(sum(x * x for x in chunk) / len(chunk)))
            if len(sub_rms) >= 2:
                mean_sub = sum(sub_rms) / len(sub_rms)
                var_sub = sum((v - mean_sub) ** 2 for v in sub_rms) / len(sub_rms)
                cv = math.sqrt(var_sub) / max(mean_sub, 1e-6)
            else:
                cv = 0.0
            gate = min(1.0, rms_full / 0.04)
            dens = min(1.0, max(0.0, band_ratio * (0.45 + 0.55 * min(1.0, cv / 0.45)) * gate))

        curve.append({"t_sec": round(t, 2), "density": round(dens, 3)})
        idx += win_n
        t += step

    return {
        "harmonic_backend": "pure-python-goertzel",
        **key_info,
        "vocal_density_curve": curve,
        "instrumental_windows": _extract_instrumental_windows(curve, step_sec=step, total_duration=duration),
    }


def _analyze_harmonic_and_vocal(audio_path: Path) -> dict[str, Any]:
    """Run tiered harmonic key + vocal density analysis: librosa -> numpy -> pure-Python Goertzel."""
    res = _analyze_harmonic_vocal_librosa(audio_path)
    if res is None:
        res = _analyze_harmonic_vocal_numpy(audio_path)
    if res is None:
        res = _analyze_harmonic_vocal_pure_python(audio_path)
    return res


def _analyze_with_beat_this(audio_path: Path) -> dict[str, Any] | None:
    try:
        from beat_this.inference import File2Beats  # type: ignore

        file2beats = File2Beats(checkpoint_path="final0", device="cpu", dbn=False)
        beats, downbeats = file2beats(str(audio_path))
        beat_list = [round(float(b), 3) for b in beats]
        down_list = [round(float(d), 3) for d in downbeats]
        bpm = 0.0
        if len(beat_list) >= 2:
            diffs = [beat_list[i + 1] - beat_list[i] for i in range(len(beat_list) - 1)]
            avg_ibi = sum(diffs) / len(diffs)
            if avg_ibi > 0:
                bpm = round(60.0 / avg_ibi, 2)
        return {
            "backend": "beat_this",
            "bpm": bpm,
            "beats_sec": beat_list,
            "downbeats_sec": down_list,
            "energy_drops_sec": down_list[::4][:8],
        }
    except Exception:  # noqa: BLE001
        return None


def _analyze_with_librosa(audio_path: Path) -> dict[str, Any] | None:
    try:
        import librosa  # type: ignore
        import numpy as np  # type: ignore

        y, sr = librosa.load(str(audio_path), sr=22050, mono=True)
        duration = float(len(y) / sr) if sr else 0.0
        tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
        bpm_val = float(tempo[0]) if hasattr(tempo, "__len__") else float(tempo)
        beats = [round(float(t), 3) for t in librosa.frames_to_time(beat_frames, sr=sr)]
        downbeats = beats[::4]

        rms = librosa.feature.rms(y=y)[0]
        rms_times = librosa.frames_to_time(range(len(rms)), sr=sr)
        # Detect sharp upward energy jumps (drops) across ~1.5s windows
        drops: list[float] = []
        win = max(1, int(1.5 * sr / 512))
        if len(rms) > win * 2:
            diffs = [float(np.mean(rms[i : i + win]) - np.mean(rms[i - win : i])) for i in range(win, len(rms) - win)]
            mean_d = float(np.mean(diffs))
            std_d = float(np.std(diffs))
            thresh = mean_d + 1.75 * std_d
            last_drop = -10.0
            for idx, val in enumerate(diffs):
                t = float(rms_times[idx + win])
                if val > thresh and (t - last_drop) >= 8.0:
                    drops.append(round(t, 3))
                    last_drop = t

        return {
            "backend": "librosa",
            "duration_sec": round(duration, 3),
            "bpm": round(bpm_val, 2),
            "beats_sec": beats,
            "downbeats_sec": downbeats,
            "energy_drops_sec": drops[:10],
        }
    except Exception:  # noqa: BLE001
        return None


def _read_wav_mono_samples(wav_path: Path) -> tuple[list[float], int]:
    with wave.open(str(wav_path), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        sr = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if sampwidth != 2:
        raise ValueError("Only 16-bit PCM WAV supported in pure-Python fallback.")
    total_samples = len(raw) // 2
    ints = struct.unpack(f"<{total_samples}h", raw)
    mono: list[float] = []
    scale = 32768.0
    if n_channels == 1:
        mono = [x / scale for x in ints]
    else:
        for i in range(0, total_samples, n_channels):
            mono.append(sum(ints[i : i + n_channels]) / (n_channels * scale))
    return mono, sr


def _analyze_pure_python_fallback(audio_path: Path) -> dict[str, Any]:
    """Convert to 16-bit mono WAV via FFmpeg if needed, then estimate BPM & drops."""
    tmp_wav: Path | None = None
    wav_to_read = audio_path
    if audio_path.suffix.lower() != ".wav":
        _fd, tmp_name = tempfile.mkstemp(suffix=".wav")
        Path(tmp_name).unlink(missing_ok=True)
        tmp_wav = Path(tmp_name)
        proc = subprocess.run(
            ["ffmpeg", "-y", "-i", str(audio_path), "-ac", "1", "-ar", "11025", "-sample_fmt", "s16", str(tmp_wav)],
            capture_output=True,
            timeout=30,
            check=False,
        )
        if proc.returncode != 0 or not tmp_wav.exists():
            raise RuntimeError("Pure-Python fallback requires a .wav file or working ffmpeg.")
        wav_to_read = tmp_wav

    try:
        samples, sr = _read_wav_mono_samples(wav_to_read)
    finally:
        if tmp_wav and tmp_wav.exists():
            tmp_wav.unlink(missing_ok=True)

    duration = len(samples) / sr if sr else 0.0
    hop = max(1, int(sr * 0.02))  # 50 Hz envelope
    env: list[float] = []
    for i in range(0, len(samples), hop):
        chunk = samples[i : i + hop]
        rms = math.sqrt(sum(s * s for s in chunk) / len(chunk)) if chunk else 0.0
        env.append(rms)

    # Half-wave rectified onset flux
    flux = [max(0.0, env[i] - env[i - 1]) for i in range(1, len(env))]
    env_sr = sr / hop

    # Autocorrelation over 70..160 BPM
    best_bpm = 110.0
    best_score = -1.0
    for bpm in range(70, 161):
        lag = int(round((60.0 / bpm) * env_sr))
        if lag <= 0 or lag >= len(flux):
            continue
        score = sum(flux[i] * flux[i + lag] for i in range(len(flux) - lag))
        if score > best_score:
            best_score = score
            best_bpm = float(bpm)

    ibi = 60.0 / best_bpm
    # Find first strong onset in first 2 seconds to anchor beat grid
    first_win = min(len(flux), int(2.0 * env_sr))
    anchor_idx = max(range(first_win), key=lambda i: flux[i]) if first_win > 0 else 0
    anchor_sec = anchor_idx / env_sr

    beats: list[float] = []
    t = anchor_sec
    while t < duration:
        beats.append(round(t, 3))
        t += ibi
    downbeats = beats[::4]

    # Energy drops over 1.5s windows
    win = max(1, int(1.5 * env_sr))
    drops: list[float] = []
    if len(env) > win * 2:
        diffs = [
            (sum(env[i : i + win]) / win) - (sum(env[i - win : i]) / win)
            for i in range(win, len(env) - win)
        ]
        mean_d = sum(diffs) / len(diffs)
        var_d = sum((d - mean_d) ** 2 for d in diffs) / len(diffs)
        thresh = mean_d + 1.8 * math.sqrt(var_d)
        last_t = -10.0
        for idx, val in enumerate(diffs):
            cur_t = (idx + win) / env_sr
            if val > thresh and (cur_t - last_t) >= 8.0:
                drops.append(round(cur_t, 3))
                last_t = cur_t

    return {
        "backend": "pure-python-spectral-flux",
        "duration_sec": round(duration, 3),
        "bpm": round(best_bpm, 2),
        "beats_sec": beats,
        "downbeats_sec": downbeats,
        "energy_drops_sec": drops[:10],
    }


def analyze_bgm(audio_path: Path, output_path: Path) -> dict[str, Any]:
    """Run tiered beat, harmonic key, and vocal density extraction and write `beat_map.json`."""
    if not audio_path.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    result = _analyze_with_beat_this(audio_path)
    if result is None:
        result = _analyze_with_librosa(audio_path)
    if result is None:
        result = _analyze_pure_python_fallback(audio_path)

    if "duration_sec" not in result or result["duration_sec"] is None:
        result["duration_sec"] = _get_audio_duration_ffprobe(audio_path)

    harmonic_vocal = _analyze_harmonic_and_vocal(audio_path)

    payload = {
        "schema_version": "2.0",
        "source_audio": str(audio_path.resolve()),
        **result,
        **harmonic_vocal,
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
    """Generate a clean 48 kHz stereo MP3 bridge audition clip crossfading Track A -> Track B."""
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

    # Track A plays `pre_sec` up to `cut_a`, plus `half_xf` tail into the crossfade when available
    a_end = min(dur_a, max(0.5, cut_a + half_xf))
    a_start = max(0.0, a_end - (max(1.0, pre_sec) + half_xf))
    seg_a_dur = max(0.5, a_end - a_start)

    # Track B enters at `start_b` and plays `post_sec + half_xf` (compensating if A tail was clamped)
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
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(track_a),
        "-i",
        str(track_b),
        "-filter_complex",
        filter_complex,
        "-map",
        "[out]",
        "-c:a",
        "libmp3lame",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-ac",
        "2",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    if proc.returncode != 0 or not out_path.is_file():
        raise RuntimeError(f"FFmpeg stitch-preview failed: {proc.stderr.strip()}")

    actual_dur = _get_audio_duration_ffprobe(out_path)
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
        "duration_sec": actual_dur,
        "sample_rate": 48000,
        "channels": 2,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Analyze BGM beat/harmonic/vocal structure, render bridge previews, or emit Gate 3 catalog."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_an = sub.add_parser("analyze", help="Analyze a local audio file and write beat_map.json.")
    p_an.add_argument("--input", "-i", required=True, help="Path to MP3/WAV/M4A BGM file.")
    p_an.add_argument("--output", "-o", default="./work/beat_map.json", help="Output beat_map.json path.")

    p_st = sub.add_parser(
        "stitch-preview",
        help="Render a 30s 48 kHz stereo MP3 crossfade bridge preview between two BGM tracks.",
    )
    p_st.add_argument("--track-a", required=True, help="Path to outgoing BGM track A.")
    p_st.add_argument("--track-b", required=True, help="Path to incoming BGM track B.")
    p_st.add_argument("--cut-a", type=float, required=True, help="Exit timestamp (sec) in Track A.")
    p_st.add_argument("--start-b", type=float, required=True, help="Entry timestamp (sec) in Track B.")
    p_st.add_argument("--pre-sec", type=float, default=15.0, help="Seconds of Track A before bridge (default: 15.0).")
    p_st.add_argument("--post-sec", type=float, default=15.0, help="Seconds of Track B after bridge (default: 15.0).")
    p_st.add_argument("--crossfade", type=float, default=3.0, help="Crossfade duration in seconds (default: 3.0).")
    p_st.add_argument("--out", "-o", default="./work/bgm_bridge_preview.mp3", help="Output MP3 preview path.")

    p_cat = sub.add_parser("catalog", help="Output CC0 track candidates and Lyria 3.5 preview commands.")
    p_cat.add_argument("--output", "-o", help="Optional JSON file path to save catalog.")

    args = parser.parse_args()

    if args.command == "analyze":
        res = analyze_bgm(Path(args.input).expanduser().resolve(), Path(args.output).resolve())
        summary = {
            "backend": res["backend"],
            "harmonic_backend": res.get("harmonic_backend"),
            "bpm": res["bpm"],
            "duration_sec": res.get("duration_sec"),
            "estimated_key": res.get("estimated_key"),
            "camelot_code": res.get("camelot_code"),
            "key_confidence": res.get("key_confidence"),
            "compatible_camelot_codes": res.get("compatible_camelot_codes"),
            "beat_count": len(res["beats_sec"]),
            "downbeat_count": len(res["downbeats_sec"]),
            "energy_drops_sec": res["energy_drops_sec"],
            "vocal_curve_bins": len(res.get("vocal_density_curve") or []),
            "instrumental_windows_count": len(res.get("instrumental_windows") or []),
            "output": str(Path(args.output).resolve()),
        }
        print(json.dumps(summary, indent=2))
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

    catalog = {
        "cc0_candidates": CC0_CATALOG,
        "lyria_35_previews": LYRIA_PRESETS,
    }
    text = json.dumps(catalog, indent=2)
    if args.output:
        out_p = Path(args.output).resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
