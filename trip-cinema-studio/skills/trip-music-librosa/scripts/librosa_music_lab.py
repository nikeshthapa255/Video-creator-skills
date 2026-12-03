#!/usr/bin/env python3
"""Music structure, harmonic bridge, and seamless loop planner powered by librosa.

Complements `../trip-cinema/scripts/bgm_analyzer.py` for Trip Cinema Studio
(Gate 3, Phase 4A, Phase 4B) using upstream librosa (https://github.com/librosa/librosa).

Subcommands:
  structure    Segment a track into beat-aligned phrases (intro, verse, dialogue_pocket,
               climax_drop, outro_resolve) plus strong percussive onsets and energy drops.
  find-bridge  Score Camelot compatibility, tempo ratio, and beat-synced chroma similarity
               between Track A and Track B, emitting ranked stitch-preview commands.
  loop-points  Find beat-aligned self-similar splice bars to extend or shorten a track
               to a target film duration while keeping its natural ending cadence.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

# Pitch classes and Camelot mappings matching bgm_analyzer.py verbatim
PITCH_NAMES_MAJOR = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
PITCH_NAMES_MINOR = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]
CAMELOT_MAJOR = ["8B", "3B", "10B", "5B", "12B", "7B", "2B", "9B", "4B", "11B", "6B", "1B"]
CAMELOT_MINOR = ["5A", "12A", "7A", "2A", "9A", "4A", "11A", "6A", "1A", "8A", "3A", "10A"]
KS_MAJOR_PROFILE = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
KS_MINOR_PROFILE = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]


def _import_librosa() -> tuple[Any, Any]:
    try:
        import librosa  # type: ignore
        import numpy as np  # type: ignore

        return librosa, np
    except ImportError as exc:
        print(
            "Error: librosa and numpy are required for librosa_music_lab.py.\n"
            "Install with: pip install librosa soundfile\n"
            "Fallback: use ../trip-cinema/scripts/bgm_analyzer.py analyze (supports numpy/pure-Python).",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc


def _load_mono_audio(audio_path: Path, sr: int = 22050) -> tuple[Any, int]:
    """Load audio via librosa; fall back to FFmpeg temp WAV for containers soundfile cannot read (e.g. M4A/AAC)."""
    librosa, _np = _import_librosa()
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


def _compatible_camelot(code: str) -> list[str]:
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
            "compatible_camelot_codes": _compatible_camelot("8B"),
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
        "compatible_camelot_codes": _compatible_camelot(best_cam),
    }


def _extract_core_features(audio_path: Path, sr: int = 22050, hop: int = 512) -> dict[str, Any]:
    """Single-pass HPSS + beat tracking + beat-synced chroma/MFCC/RMS/vocal prominence."""
    librosa, np = _import_librosa()
    y, sr = _load_mono_audio(audio_path, sr=sr)
    duration = float(len(y) / sr) if sr else 0.0
    if len(y) < hop * 4:
        raise ValueError(f"Audio track too short for analysis ({duration:.2f}s): {audio_path}")

    y_harm, y_perc = librosa.effects.hpss(y, margin=(1.0, 2.0))
    oenv = librosa.onset.onset_strength(y=y_perc, sr=sr, hop_length=hop)
    tempo_raw, beat_frames = librosa.beat.beat_track(onset_envelope=oenv, sr=sr, hop_length=hop)
    bpm = float(np.asarray(tempo_raw).reshape(-1)[0]) if np.asarray(tempo_raw).size else 0.0

    # Ensure at least 4 anchor frames even on ambient beatless tracks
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

    # Approximate 300-3400 Hz vocal-band ratio for speech-pocket classification
    mag = np.abs(librosa.stft(y, n_fft=2048, hop_length=hop))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)
    voc_mask = (freqs >= 300.0) & (freqs <= 3400.0)
    full_e = np.sqrt(np.mean(mag * mag, axis=0) + 1e-12)
    voc_e = np.sqrt(np.mean(mag[voc_mask] * mag[voc_mask], axis=0) + 1e-12)
    voc_ratio = np.clip(voc_e / np.maximum(full_e, 1e-6), 0.0, 1.0)[None, :]

    beat_chroma = librosa.util.sync(chroma_cens, beat_frames, aggregate=np.median)
    beat_mfcc = librosa.util.sync(mfcc, beat_frames, aggregate=np.mean)
    beat_rms = librosa.util.sync(rms, beat_frames, aggregate=np.mean)[0]
    beat_voc = librosa.util.sync(voc_ratio, beat_frames, aggregate=np.mean)[0]

    # Sync returns len(beat_frames) + 1 columns; trim to len(beat_times)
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
    strong_onsets = [round(float(t), 3) for t in librosa.frames_to_time(onset_frames, sr=sr, hop_length=hop)]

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
        "duration_sec": round(duration, 3),
        "bpm": round(bpm, 2),
        "beat_times": beat_times,
        "downbeat_times": downbeat_times,
        "beat_chroma": beat_chroma,
        "beat_mfcc": beat_mfcc,
        "beat_rms": beat_rms,
        "beat_voc": beat_voc,
        "strong_onsets_sec": strong_onsets,
        "energy_drops_sec": drops[:10],
        **key_info,
    }


def cmd_structure(audio_path: Path, n_sections: int, out_path: Path) -> dict[str, Any]:
    librosa, np = _import_librosa()
    feat = _extract_core_features(audio_path)
    beat_times = feat["beat_times"]
    n_b = len(beat_times)
    k = max(2, min(n_sections, max(2, n_b // 4)))

    # Normalize MFCCs so chroma and timbre contribute evenly to agglomerative boundaries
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

        if avg_e <= q35:
            e_label = "calm"
        elif avg_e >= q72:
            e_label = "peak"
        else:
            e_label = "medium"

        if idx == 0 and (t_end - t_start) <= 35.0:
            role = "intro"
        elif idx == len(bound_beats) - 1:
            role = "outro_resolve"
        elif e_label == "peak":
            role = "climax_drop"
        elif avg_v <= 0.48 and e_label != "peak":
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

    result = {
        "source_path": str(audio_path.resolve()),
        "librosa_version": str(getattr(librosa, "__version__", "unknown")),
        "duration_sec": feat["duration_sec"],
        "bpm": feat["bpm"],
        "estimated_key": feat["estimated_key"],
        "camelot_code": feat["camelot_code"],
        "key_confidence": feat["key_confidence"],
        "compatible_camelot_codes": feat["compatible_camelot_codes"],
        "beat_count": int(n_b),
        "downbeat_count": int(len(feat["downbeat_times"])),
        "sections": sections,
        "energy_drops_sec": feat["energy_drops_sec"],
        "strong_onsets_sec": feat["strong_onsets_sec"],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def cmd_find_bridge(
    track_a: Path,
    track_b: Path,
    min_cut_a: float,
    max_start_b: float,
    crossfade: float,
    top_k: int,
    out_path: Path,
) -> dict[str, Any]:
    librosa, np = _import_librosa()
    fa = _extract_core_features(track_a)
    fb = _extract_core_features(track_b)

    camelot_compatible = fb["camelot_code"] in fa["compatible_camelot_codes"]
    bpm_a = max(fa["bpm"], 1e-6)
    bpm_b = max(fb["bpm"], 1e-6)
    # Account for double/half-time tempo relations
    ratios = [bpm_b / bpm_a, (bpm_b * 2.0) / bpm_a, (bpm_b * 0.5) / bpm_a]
    best_ratio = min(ratios, key=lambda r: abs(r - 1.0))
    tempo_diff_pct = round(abs(best_ratio - 1.0) * 100.0, 2)

    # Beat-synced cosine affinity between Track A (rows = data_ref) and Track B (cols = data).
    # librosa.segment.cross_similarity(data, data_ref) returns shape (n_ref, n), so R[ia, jb] = (A[ia], B[jb]).
    sim = librosa.segment.cross_similarity(
        fb["beat_chroma"],
        fa["beat_chroma"],
        k=fa["beat_chroma"].shape[1],
        metric="cosine",
        mode="affinity",
    )

    # Compare 4-bar (16-beat) or 2-bar (8-beat) downbeat candidate windows
    win_beats = 8
    cand_a = [
        i
        for i in range(0, len(fa["beat_times"]) - win_beats, 4)
        if float(fa["beat_times"][i]) >= min_cut_a
        and float(fa["beat_times"][i]) <= max(min_cut_a + 1.0, fa["duration_sec"] - crossfade - 2.0)
    ]
    cand_b = [
        j
        for j in range(0, len(fb["beat_times"]) - win_beats, 4)
        if float(fb["beat_times"][j]) <= max_start_b
        and float(fb["beat_times"][j]) <= max(1.0, fb["duration_sec"] - crossfade - 6.0)
    ]
    if not cand_a:
        cand_a = [max(0, len(fa["beat_times"]) // 2)]
    if not cand_b:
        cand_b = [0]

    rms_a_max = float(np.max(fa["beat_rms"])) + 1e-6
    rms_b_max = float(np.max(fb["beat_rms"])) + 1e-6

    scored: list[dict[str, Any]] = []
    for ia in cand_a:
        ea = float(np.mean(fa["beat_rms"][ia : ia + win_beats])) / rms_a_max
        va = float(np.mean(fa["beat_voc"][ia : ia + win_beats]))
        for jb in cand_b:
            eb = float(np.mean(fb["beat_rms"][jb : jb + win_beats])) / rms_b_max
            vb = float(np.mean(fb["beat_voc"][jb : jb + win_beats]))
            # Diagonal mean affinity across the crossfade bar window
            diag = [float(sim[ia + d, jb + d]) for d in range(win_beats) if ia + d < sim.shape[0] and jb + d < sim.shape[1]]
            harm_sim = sum(diag) / max(1, len(diag))
            energy_match = 1.0 - min(1.0, abs(ea - eb))
            # Prefer lower vocal clutter across the crossfade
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
                        f"python3 ../trip-cinema/scripts/bgm_analyzer.py stitch-preview "
                        f"--track-a \"{track_a}\" --track-b \"{track_b}\" "
                        f"--cut-a {cut_a_sec} --start-b {start_b_sec} "
                        f"--crossfade {crossfade:.1f} --out ./work/bgm_bridge_preview.mp3"
                    ),
                }
            )

    scored.sort(key=lambda item: item["score"], reverse=True)
    # Deduplicate candidates within 6s of a higher-ranked bridge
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
            "Exceeds the +/-6% phase-vocoder guardrail; bridge through a calm ambient pad or swap Track B."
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
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def cmd_loop_points(audio_path: Path, target_duration: float, top_k: int, out_path: Path) -> dict[str, Any]:
    librosa, np = _import_librosa()
    feat = _extract_core_features(audio_path)
    dur = feat["duration_sec"]
    beat_times = feat["beat_times"]
    n_b = len(beat_times)

    mode = "exact"
    delta = target_duration - dur
    if delta > 2.0:
        mode = "extend_loop"
    elif delta < -2.0:
        mode = "shorten_to_ending"

    rec = librosa.segment.recurrence_matrix(
        feat["beat_chroma"], k=max(1, n_b - 1), metric="cosine", mode="affinity", sym=True, self=False
    )
    rms_max = float(np.max(feat["beat_rms"])) + 1e-6

    candidates: list[dict[str, Any]] = []
    win_beats = 8
    # Search bar-aligned jump pairs (i -> j) where jumping changes total duration by ~delta
    for i in range(8, max(9, n_b - win_beats), 4):
        ti = float(beat_times[i])
        for j in range(4, max(5, n_b - win_beats), 4):
            if i == j:
                continue
            tj = float(beat_times[j])
            # Jumping backward (tj < ti) adds (ti - tj) seconds; jumping forward (tj > ti) removes (tj - ti) seconds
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


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Analyze song sections, rank harmonic bridges, and plan seamless loops with librosa."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_st = sub.add_parser("structure", help="Segment a track into beat-aligned sections plus onsets and energy drops.")
    p_st.add_argument("--input", "-i", required=True, help="Path to local MP3/WAV/M4A track.")
    p_st.add_argument("--sections", "-k", type=int, default=6, help="Target section count (default: 6).")
    p_st.add_argument("--out", "-o", default="./work/music_structure.json", help="Output JSON path.")

    p_br = sub.add_parser("find-bridge", help="Rank Camelot-compatible, beat-aligned bridge points between two tracks.")
    p_br.add_argument("--track-a", required=True, help="Outgoing Track A path.")
    p_br.add_argument("--track-b", required=True, help="Incoming Track B path.")
    p_br.add_argument("--min-cut-a", type=float, default=30.0, help="Earliest cut timestamp in Track A (default: 30s).")
    p_br.add_argument("--max-start-b", type=float, default=60.0, help="Latest entry timestamp in Track B (default: 60s).")
    p_br.add_argument("--crossfade", type=float, default=3.0, help="Crossfade duration in seconds (default: 3.0).")
    p_br.add_argument("--top-k", type=int, default=3, help="Number of top candidates to return (default: 3).")
    p_br.add_argument("--out", "-o", default="./work/bridge_candidates.json", help="Output JSON path.")

    p_lp = sub.add_parser("loop-points", help="Find self-similar beat-aligned splice bars to extend or shorten a track.")
    p_lp.add_argument("--input", "-i", required=True, help="Path to local MP3/WAV/M4A track.")
    p_lp.add_argument("--target-duration", type=float, required=True, help="Desired final track duration in seconds.")
    p_lp.add_argument("--top-k", type=int, default=3, help="Number of top splice candidates to return (default: 3).")
    p_lp.add_argument("--out", "-o", default="./work/loop_plan.json", help="Output JSON path.")

    args = parser.parse_args()

    if args.command == "structure":
        res = cmd_structure(Path(args.input).expanduser().resolve(), args.sections, Path(args.out).resolve())
        print(
            json.dumps(
                {
                    "bpm": res["bpm"],
                    "estimated_key": res["estimated_key"],
                    "camelot_code": res["camelot_code"],
                    "sections_count": len(res["sections"]),
                    "energy_drops_sec": res["energy_drops_sec"],
                    "output": str(Path(args.out).resolve()),
                },
                indent=2,
            )
        )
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
        )
        print(
            json.dumps(
                {
                    "camelot_compatible": res["camelot_compatible"],
                    "tempo_diff_pct": res["tempo_diff_pct"],
                    "warnings": res["warnings"],
                    "top_bridge": res["top_bridges"][0] if res["top_bridges"] else None,
                    "output": str(Path(args.out).resolve()),
                },
                indent=2,
            )
        )
        return 0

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


if __name__ == "__main__":
    raise SystemExit(main())
