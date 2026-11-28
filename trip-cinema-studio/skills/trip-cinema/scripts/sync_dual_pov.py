#!/usr/bin/env python3
"""Dual-POV audio cross-correlation & simultaneous transient (clink/cheers) synchronizer (v0.3.0).

Modes:
  Pair mode:
    python3 scripts/sync_dual_pov.py --clip-a <path> --clip-b <path> [--max-lag 15.0] [--out ./work/dual_pov_sync.json]
  Manifest mode:
    python3 scripts/sync_dual_pov.py --manifest ./work/manifest.json [--cluster dual_pov_001] [--max-lag 15.0] [--out ./work/dual_pov_sync.json]

Decodes 8 kHz mono 16-bit PCM via FFmpeg (with direct WAV fallback), extracts 10 ms (100 Hz)
RMS energy + high-pass onset flux envelopes, and computes normalized cross-correlation
(using NumPy when available, or fast pure-Python array/math fallback otherwise).

Sign convention:
  `sync_offset_sec` is how much to shift clip B relative to clip A so that:
      t_clip_a = t_clip_b + sync_offset_sec
  Positive `sync_offset_sec` (+1.50s) means clip B started 1.50s AFTER clip A.
"""

from __future__ import annotations

import argparse
import array
import json
import math
import subprocess
import wave
from pathlib import Path
from typing import Any

SAMPLE_RATE = 8000
FRAME_HOP = 80  # 10 ms at 8000 Hz => 100 Hz envelope
ENV_HZ = SAMPLE_RATE / FRAME_HOP  # 100.0


def _decode_pcm_8khz_mono(media_path: Path) -> tuple[array.array, int]:
    """Decode audio stream to 8 kHz mono 16-bit signed LE PCM via FFmpeg (or direct WAV fallback)."""
    if not media_path.is_file():
        raise FileNotFoundError(f"Media file not found: {media_path}")

    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(media_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(SAMPLE_RATE),
        "-f",
        "s16le",
        "pipe:1",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=60, check=False)
        pcm = proc.stdout or b""
        if proc.returncode == 0 and len(pcm) >= 4:
            n_bytes = (len(pcm) // 2) * 2
            samples = array.array("h")
            samples.frombytes(pcm[:n_bytes])
            return samples, SAMPLE_RATE
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass

    # Pure-Python WAV fallback when ffmpeg is absent
    if media_path.suffix.lower() == ".wav":
        with wave.open(str(media_path), "rb") as wf:
            n_ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        if sw != 2:
            raise RuntimeError("Pure-Python WAV fallback only supports 16-bit PCM WAV.")
        raw_arr = array.array("h")
        raw_arr.frombytes(raw[: (len(raw) // 2) * 2])
        if n_ch == 1:
            return raw_arr, sr
        mono = array.array("h")
        for i in range(0, len(raw_arr), n_ch):
            chunk = raw_arr[i : i + n_ch]
            mono.append(int(sum(chunk) / len(chunk)))
        return mono, sr

    raise RuntimeError(f"Could not decode audio stream from {media_path} (ffmpeg required for non-WAV inputs).")


def _compute_envelopes_pure(samples: array.array, sr: int) -> tuple[list[float], list[float], list[float], float]:
    """Compute 10 ms (100 Hz) RMS energy, high-pass RMS, and high-pass onset flux envelopes."""
    n = len(samples)
    if n == 0 or sr <= 0:
        return [], [], [], 0.0

    hop = max(1, int(round(sr / ENV_HZ)))
    n_frames = n // hop
    if n_frames == 0:
        return [], [], [], n / float(sr)

    rms_env: list[float] = []
    hp_rms_env: list[float] = []
    inv_scale = 1.0 / 32768.0
    prev_x = samples[0] * inv_scale

    for f in range(n_frames):
        base = f * hop
        end = base + hop
        sq_sum = 0.0
        hp_sq_sum = 0.0
        for idx in range(base, end):
            x = samples[idx] * inv_scale
            hp = x - 0.92 * prev_x
            prev_x = x
            sq_sum += x * x
            hp_sq_sum += hp * hp
        rms_env.append(math.sqrt(sq_sum / hop))
        hp_rms_env.append(math.sqrt(hp_sq_sum / hop))

    onset_env: list[float] = [0.0] * n_frames
    if n_frames > 0:
        onset_env[0] = hp_rms_env[0]
        for f in range(1, n_frames):
            diff = hp_rms_env[f] - hp_rms_env[f - 1]
            onset_env[f] = diff if diff > 0.0 else 0.0

    return rms_env, hp_rms_env, onset_env, round(n / float(sr), 3)


def _zscore_list(vals: list[float]) -> list[float]:
    n = len(vals)
    if n == 0:
        return []
    mean = sum(vals) / n
    var = sum((v - mean) ** 2 for v in vals) / n
    std = math.sqrt(var)
    if std < 1e-9:
        return [0.0] * n
    inv_std = 1.0 / std
    return [(v - mean) * inv_std for v in vals]


def _pearson_overlap_pure(a: list[float], b: list[float], lag: int, min_overlap: int) -> float:
    """Compute zero-mean normalized cross-correlation aligning a[k + lag] with b[k]."""
    na, nb = len(a), len(b)
    k_start = max(0, -lag)
    k_end = min(nb, na - lag)
    ov = k_end - k_start
    if ov < min_overlap:
        return -1.0

    sum_a = 0.0
    sum_b = 0.0
    for k in range(k_start, k_end):
        sum_a += a[k + lag]
        sum_b += b[k]
    mean_a = sum_a / ov
    mean_b = sum_b / ov

    num = 0.0
    den_a = 0.0
    den_b = 0.0
    for k in range(k_start, k_end):
        da = a[k + lag] - mean_a
        db = b[k] - mean_b
        num += da * db
        den_a += da * da
        den_b += db * db
    denom = math.sqrt(den_a * den_b)
    if denom < 1e-12:
        return 0.0
    return num / denom


def _correlate_pure_python(
    feat_a: list[float],
    feat_b: list[float],
    max_lag_frames: int,
) -> tuple[float, float]:
    """Find best lag (in 10 ms frames, with parabolic sub-frame refinement) and correlation score."""
    na, nb = len(feat_a), len(feat_b)
    min_ov = max(10, min(50, int(0.35 * min(na, nb))))
    lag_min = max(-max_lag_frames, -(nb - min_ov))
    lag_max = min(max_lag_frames, na - min_ov)
    if lag_min > lag_max:
        return 0.0, 0.0

    num_lags = lag_max - lag_min + 1
    est_ops = num_lags * min(na, nb)

    scores: dict[int, float] = {}
    if est_ops <= 2_500_000:
        for lag in range(lag_min, lag_max + 1):
            scores[lag] = _pearson_overlap_pure(feat_a, feat_b, lag, min_ov)
    else:
        # Coarse 5x max+mean pooled pass (50 ms bins) so sharp clinks are never missed
        stride = 5
        ca = [max(feat_a[i : i + stride]) for i in range(0, na - stride + 1, stride)]
        cb = [max(feat_b[i : i + stride]) for i in range(0, nb - stride + 1, stride)]
        c_min_ov = max(4, min_ov // stride)
        c_lag_min = max(-max_lag_frames // stride - 1, -(len(cb) - c_min_ov))
        c_lag_max = min(max_lag_frames // stride + 1, len(ca) - c_min_ov)
        coarse_ranked: list[tuple[float, int]] = []
        for clag in range(c_lag_min, c_lag_max + 1):
            sc = _pearson_overlap_pure(ca, cb, clag, c_min_ov)
            coarse_ranked.append((sc, clag))
        coarse_ranked.sort(reverse=True)
        top_centers = [clag * stride for _, clag in coarse_ranked[:18]]
        # Always include lag=0 region too
        top_centers.append(0)
        for center in top_centers:
            for lag in range(max(lag_min, center - 15), min(lag_max, center + 15) + 1):
                if lag not in scores:
                    scores[lag] = _pearson_overlap_pure(feat_a, feat_b, lag, min_ov)

    best_lag = max(scores, key=lambda l: scores[l])
    best_score = scores[best_lag]

    # Ensure neighbors exist for parabolic interpolation
    for nb_lag in (best_lag - 1, best_lag + 1):
        if lag_min <= nb_lag <= lag_max and nb_lag not in scores:
            scores[nb_lag] = _pearson_overlap_pure(feat_a, feat_b, nb_lag, min_ov)

    refined_lag = float(best_lag)
    if (best_lag - 1) in scores and (best_lag + 1) in scores:
        y_l = scores[best_lag - 1]
        y_0 = scores[best_lag]
        y_r = scores[best_lag + 1]
        denom = (y_l - 2.0 * y_0 + y_r)
        if abs(denom) > 1e-9:
            delta = 0.5 * (y_l - y_r) / denom
            if -0.5 <= delta <= 0.5:
                refined_lag = best_lag + delta

    return refined_lag, max(-1.0, min(1.0, best_score))


def _correlate_numpy(
    feat_a: list[float],
    feat_b: list[float],
    max_lag_frames: int,
) -> tuple[float, float]:
    """Fast vectorized normalized cross-correlation using NumPy."""
    import numpy as np  # type: ignore

    a = np.asarray(feat_a, dtype=np.float64)
    b = np.asarray(feat_b, dtype=np.float64)
    na, nb = len(a), len(b)
    min_ov = max(10, min(50, int(0.35 * min(na, nb))))
    lag_min = max(-max_lag_frames, -(nb - min_ov))
    lag_max = min(max_lag_frames, na - min_ov)
    if lag_min > lag_max:
        return 0.0, 0.0

    best_lag = 0
    best_score = -1.0
    scores: dict[int, float] = {}
    for lag in range(lag_min, lag_max + 1):
        k_start = max(0, -lag)
        k_end = min(nb, na - lag)
        if k_end - k_start < min_ov:
            continue
        sa = a[k_start + lag : k_end + lag]
        sb = b[k_start:k_end]
        da = sa - sa.mean()
        db = sb - sb.mean()
        denom = float(np.sqrt(np.dot(da, da) * np.dot(db, db)))
        sc = float(np.dot(da, db) / denom) if denom > 1e-12 else 0.0
        scores[lag] = sc
        if sc > best_score:
            best_score = sc
            best_lag = lag

    refined_lag = float(best_lag)
    if (best_lag - 1) in scores and (best_lag + 1) in scores:
        y_l, y_0, y_r = scores[best_lag - 1], scores[best_lag], scores[best_lag + 1]
        denom = y_l - 2.0 * y_0 + y_r
        if abs(denom) > 1e-9:
            delta = 0.5 * (y_l - y_r) / denom
            if -0.5 <= delta <= 0.5:
                refined_lag = best_lag + delta
    return refined_lag, max(-1.0, min(1.0, best_score))


def _find_peak_clink(
    onset_a: list[float],
    hp_rms_a: list[float],
    onset_b: list[float],
    hp_rms_b: list[float],
    lag_int: int,
) -> tuple[float | None, float | None, float]:
    """Find sharpest simultaneous high-pass transient peak in both aligned clips."""
    na, nb = len(onset_a), len(onset_b)
    k_start = max(0, -lag_int)
    k_end = min(nb, na - lag_int)
    if k_end <= k_start:
        return None, None, 0.0

    max_oa = max(onset_a) if onset_a else 0.0
    max_ob = max(onset_b) if onset_b else 0.0
    max_ha = max(hp_rms_a) if hp_rms_a else 0.0
    max_hb = max(hp_rms_b) if hp_rms_b else 0.0
    if max(max_oa, max_ha) < 1e-4 or max(max_ob, max_hb) < 1e-4:
        return None, None, 0.0

    inv_oa = 1.0 / max(max_oa, 1e-6)
    inv_ob = 1.0 / max(max_ob, 1e-6)
    inv_ha = 1.0 / max(max_ha, 1e-6)
    inv_hb = 1.0 / max(max_hb, 1e-6)

    best_k = -1
    best_val = 0.0
    sim_vals: list[float] = []
    for k in range(k_start, k_end):
        ta = 0.80 * (onset_a[k + lag_int] * inv_oa) + 0.20 * (hp_rms_a[k + lag_int] * inv_ha)
        tb = 0.80 * (onset_b[k] * inv_ob) + 0.20 * (hp_rms_b[k] * inv_hb)
        val = math.sqrt(max(0.0, ta) * max(0.0, tb))
        sim_vals.append(val)
        if val > best_val:
            best_val = val
            best_k = k

    if best_k < 0 or best_val < 0.05:
        return None, None, 0.0

    peak_a_sec = round((best_k + lag_int) / ENV_HZ, 3)
    peak_b_sec = round(best_k / ENV_HZ, 3)
    return peak_a_sec, peak_b_sec, round(min(1.0, best_val), 3)


def sync_clip_pair(
    clip_a: Path,
    clip_b: Path,
    max_lag_sec: float = 15.0,
) -> dict[str, Any]:
    """Synchronize two audio/video clips and detect sharpest simultaneous clink/transient peak."""
    samples_a, sr_a = _decode_pcm_8khz_mono(clip_a)
    samples_b, sr_b = _decode_pcm_8khz_mono(clip_b)

    rms_a, hp_a, onset_a, dur_a = _compute_envelopes_pure(samples_a, sr_a)
    rms_b, hp_b, onset_b, dur_b = _compute_envelopes_pure(samples_b, sr_b)

    z_rms_a, z_on_a = _zscore_list(rms_a), _zscore_list(onset_a)
    z_rms_b, z_on_b = _zscore_list(rms_b), _zscore_list(onset_b)

    feat_a = [0.45 * r + 0.55 * o for r, o in zip(z_rms_a, z_on_a)]
    feat_b = [0.45 * r + 0.55 * o for r, o in zip(z_rms_b, z_on_b)]

    max_lag_frames = max(1, int(round(max_lag_sec * ENV_HZ)))

    backend = "pure-python"
    try:
        import numpy as _np  # noqa: F401  # type: ignore

        refined_lag, corr_score = _correlate_numpy(feat_a, feat_b, max_lag_frames)
        backend = "numpy"
    except ImportError:
        refined_lag, corr_score = _correlate_pure_python(feat_a, feat_b, max_lag_frames)

    sync_offset_sec = round(refined_lag / ENV_HZ, 3)
    lag_int = int(round(refined_lag))

    peak_a_sec, peak_b_sec, peak_strength = _find_peak_clink(onset_a, hp_a, onset_b, hp_b, lag_int)

    if corr_score >= 0.55:
        confidence = "high"
    elif corr_score >= 0.25:
        confidence = "medium"
    else:
        confidence = "low"

    return {
        "backend": backend,
        "clip_a": str(clip_a.resolve()),
        "clip_b": str(clip_b.resolve()),
        "duration_a_sec": dur_a,
        "duration_b_sec": dur_b,
        "sync_offset_sec": sync_offset_sec,
        "offset_interpretation": (
            "t_clip_a = t_clip_b + sync_offset_sec "
            "(positive means clip B starts later than clip A; delay clip B audio/video by +sync_offset_sec to align)"
        ),
        "correlation_score": round(corr_score, 4),
        "confidence": confidence,
        "peak_clink_sec": peak_a_sec,
        "peak_clink_clip_a_sec": peak_a_sec,
        "peak_clink_clip_b_sec": peak_b_sec,
        "peak_clink_strength": peak_strength,
    }


def sync_manifest_clusters(
    manifest_path: Path,
    cluster_filter: str | None = None,
    max_lag_sec: float = 15.0,
) -> dict[str, Any]:
    """Run Dual-POV audio synchronization across sync_clusters in manifest.json."""
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assets_by_id = {str(a.get("id")): a for a in manifest.get("assets", []) if a.get("id")}
    clusters: list[dict[str, Any]] = manifest.get("sync_clusters") or []
    if cluster_filter:
        clusters = [c for c in clusters if c.get("cluster_id") == cluster_filter]

    synced_clusters: list[dict[str, Any]] = []
    for cl in clusters:
        cl_id = cl.get("cluster_id")
        rec_pair = cl.get("recommended_pair") or (cl.get("member_ids") or [])[:2]
        if len(rec_pair) < 2:
            continue
        anchor_id = rec_pair[0]
        anchor = assets_by_id.get(anchor_id)
        if not anchor or not anchor.get("source_path"):
            continue
        anchor_path = Path(str(anchor["source_path"])).expanduser()
        if not anchor_path.is_file():
            continue

        # Sync primary recommended partner and any extra members against anchor
        member_ids = cl.get("member_ids") or rec_pair
        ordered_partners = [rec_pair[1]] + [mid for mid in member_ids if mid not in {anchor_id, rec_pair[1]}]
        pair_results: list[dict[str, Any]] = []
        for pid in ordered_partners:
            partner = assets_by_id.get(pid)
            if not partner or not partner.get("source_path"):
                continue
            partner_path = Path(str(partner["source_path"])).expanduser()
            if not partner_path.is_file():
                continue
            try:
                res = sync_clip_pair(anchor_path, partner_path, max_lag_sec=max_lag_sec)
                pair_results.append(
                    {
                        "anchor_id": anchor_id,
                        "partner_id": pid,
                        "is_recommended_pair": pid == rec_pair[1],
                        **res,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                pair_results.append(
                    {
                        "anchor_id": anchor_id,
                        "partner_id": pid,
                        "is_recommended_pair": pid == rec_pair[1],
                        "error": str(exc),
                    }
                )

        primary = pair_results[0] if pair_results else {}
        synced_clusters.append(
            {
                "cluster_id": cl_id,
                "anchor_id": anchor_id,
                "recommended_pair": rec_pair,
                "sync_offset_sec": primary.get("sync_offset_sec"),
                "correlation_score": primary.get("correlation_score"),
                "confidence": primary.get("confidence"),
                "peak_clink_sec": primary.get("peak_clink_sec"),
                "pairs": pair_results,
            }
        )

    return {
        "schema_version": "1.0",
        "mode": "manifest",
        "manifest": str(manifest_path.resolve()),
        "cluster_filter": cluster_filter,
        "synced_cluster_count": len(synced_clusters),
        "clusters": synced_clusters,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Synchronize Dual-POV clips via 8 kHz PCM RMS + high-pass onset cross-correlation."
    )
    parser.add_argument("--clip-a", help="Reference clip A path (pair mode).")
    parser.add_argument("--clip-b", help="Partner clip B path (pair mode).")
    parser.add_argument("--manifest", help="Path to ./work/manifest.json (manifest mode).")
    parser.add_argument("--cluster", default=None, help="Optional single cluster_id to sync in manifest mode (e.g. dual_pov_001).")
    parser.add_argument("--max-lag", type=float, default=15.0, help="Maximum lag search window in seconds (default: 15.0).")
    parser.add_argument("--out", default="./work/dual_pov_sync.json", help="Output JSON report path (default: ./work/dual_pov_sync.json).")
    args = parser.parse_args()

    out_path = Path(args.out).expanduser().resolve()

    if args.clip_a and args.clip_b:
        res = sync_clip_pair(
            Path(args.clip_a).expanduser().resolve(),
            Path(args.clip_b).expanduser().resolve(),
            max_lag_sec=args.max_lag,
        )
        payload: dict[str, Any] = {
            "schema_version": "1.0",
            "mode": "pair",
            **res,
        }
    elif args.manifest:
        payload = sync_manifest_clusters(
            Path(args.manifest).expanduser().resolve(),
            cluster_filter=args.cluster,
            max_lag_sec=args.max_lag,
        )
    else:
        raise SystemExit("Error: Provide either (--clip-a and --clip-b) OR --manifest.")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
