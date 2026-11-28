#!/usr/bin/env python3
"""Multilingual speech transcription, dialogue tone classification, and audio-hazard scanner (v0.3.0).

Selects ONLY candidate speech/sonic-postcard videos from `./work/manifest.json`
(default: `audio_profile == "speech_laughter"` plus any video with non-empty
`sonic_postcard_candidates`).

Backend tier:
  1. `faster_whisper` (`WhisperModel(model, device="cpu", compute_type="int8")`, multilingual auto-detect)
  2. `openai-whisper` Python library or `whisper` CLI
  3. Graceful zero-crash fallback when neither is installed: emits `./work/dialogue_index.json`
     with `"status": "whisper_unavailable"`, `"install_hint": "pip install faster-whisper"`,
     and `"candidate_speech_clips"` so agents know exactly which clips to audition directly.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any


# ---- Dialogue Tone Patterns (ordered by specificity) ----

TOAST_RE = re.compile(
    r"\b(?:cheers|bottoms\s+up|salud|kanpai|prost|sk[aå]l|clink|here'?s\s+to|a\s+toast|toast\s+to)\b",
    re.IGNORECASE,
)

SIGN_OFF_RE = re.compile(
    r"\b(?:over\s+and\s+out|signing\s+off|that'?s\s+a\s+wrap|see\s+you\s+(?:next\s+time|guys|soon|later)|"
    r"thank\s+you(?:\s+(?:so\s+much|all|everyone|guys))?[.!\s]*$|bye\s+(?:everyone|guys|all)|goodbye|peace\s+out|"
    r"until\s+next\s+time|namaste\s+everyone)\b",
    re.IGNORECASE,
)

RALLYING_CRY_RE = re.compile(
    r"\b(?:(?:i|we)\s+got\s+this|let'?s\s+go+|lets\s+go+|come\s+on\b|keep\s+going|push\s+through|"
    r"we\s+can\s+do\s+(?:this|it)|almost\s+there|never\s+give\s+up|let'?s\s+do\s+this|one\s+more\s+step|"
    r"bistari|chalo\b|all\s+the\s+way)\b",
    re.IGNORECASE,
)

CELEBRATION_RE = re.compile(
    r"\b(?:woohoo+|woo+|yay+|hooray|we\s+made\s+it|we\s+did\s+it|made\s+it\s+to|finally\s+here|"
    r"summit|base\s+camp|boom\b|happy\s+(?:birthday|anniversary)|congratulations|unbelievable|incredible|"
    r"oh\s+my\s+god\s+we)\b",
    re.IGNORECASE,
)

LAUGHTER_RE = re.compile(
    r"(?:\[(?:laughter|laughing|giggles?)\]|\((?:laughter|laughing|giggles?)\)|"
    r"\b(?:ha(?:ha)+|he(?:he)+|hahaha+|lmao|rofl|lol)\b)",
    re.IGNORECASE,
)


# ---- Audio Hazard Patterns ----

DIRECTOR_CUE_EXPLICIT_RE = re.compile(
    r"\b(?:(?:one|1)[\s,.-]+(?:two|2)[\s,.-]+(?:three|3)(?:[\s,.-]+go)?|"
    r"(?:three|3)[\s,.-]+(?:two|2)[\s,.-]+(?:one|1)(?:[\s,.-]+go)?|"
    r"(?:two|2)[\s,.-]+(?:three|3)[\s,.-]+go|"
    r"ready[\s,.-]+(?:set[\s,.-]+)?go|"
    r"(?:are\s+you|is\s+it)\s+recording|"
    r"press\s+record|stop\s+recording|hit\s+record|"
    r"take\s+(?:one|two|three|four|\d+)|"
    r"camera\s+rolling|rolling\s+now|and\s+action)\b",
    re.IGNORECASE,
)

DIRECTOR_CUE_SHORT_RE = re.compile(
    r"^(?:ok(?:ay)?[\s,]+|now[\s,]+|wait[\s,]+|and[\s,]+)*"
    r"(?:start|action|ready|go|rolling|cut|recording)(?:[\s,]+now)?[.!?\s]*$",
    re.IGNORECASE,
)

SCOLD_OR_SHOUT_RE = re.compile(
    r"\b(?:shut\s+up|stop\s+it|stop\s+filming|don'?t\s+film|don'?t\s+record|put\s+the\s+camera\s+down|"
    r"turn\s+it\s+off|get\s+out\s+of\s+the\s+way|what\s+(?:are\s+you\s+doing|the\s+(?:hell|fuck))|"
    r"hurry\s+up|move\s+out\s+of|you\s+idiot|stupid|wtf|damn\s+it|bullshit|fuck(?:ing)?|shit)\b",
    re.IGNORECASE,
)

IMPERIAL_ALT_RE = re.compile(
    r"\b(\d{1,2},?\d{3}|\d+(?:\.\d+)?\s*(?:hundred|thousand)?)\s*(?:feet|ft)\b",
    re.IGNORECASE,
)

METRIC_ALT_RE = re.compile(
    r"\b(\d{1,2},?\d{3})\s*(?:m|mtrs?|meters?|metres?)\b",
    re.IGNORECASE,
)


def classify_segment_tone(text: str) -> str:
    """Classify a single transcript utterance into one of 6 documentary tones."""
    cleaned = (text or "").strip()
    if not cleaned:
        return "speech"
    if TOAST_RE.search(cleaned):
        return "toast"
    if SIGN_OFF_RE.search(cleaned):
        return "sign_off"
    if RALLYING_CRY_RE.search(cleaned):
        return "rallying_cry"
    if CELEBRATION_RE.search(cleaned):
        return "celebration"
    if LAUGHTER_RE.search(cleaned):
        return "laughter"
    return "speech"


def detect_segment_hazards(
    text: str,
    start_sec: float = 0.0,
    end_sec: float = 0.0,
    clip_meta: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Detect director cues, scolding/shouting, or altitude unit mismatches in a spoken segment."""
    cleaned = (text or "").strip()
    if not cleaned:
        return []

    hazards: list[dict[str, Any]] = []
    words = re.findall(r"[A-Za-z0-9']+", cleaned)

    # 1. Director cue ("Start.", "two, three, go", "Action!", "Ready?", "Are you recording?")
    if DIRECTOR_CUE_EXPLICIT_RE.search(cleaned) or DIRECTOR_CUE_SHORT_RE.match(cleaned):
        hazards.append(
            {
                "start_sec": round(float(start_sec), 3),
                "end_sec": round(float(end_sec), 3),
                "text": cleaned,
                "hazard": "director_cue",
                "reason": "Camera cue or countdown spoken on mic; trim before/after cue in EDL.",
            }
        )
    elif len(words) <= 3 and any(w.lower() in {"start", "action", "ready"} for w in words):
        # Short 1-3 word setup phrase containing start/action/ready
        if not any(w.lower() in {"let's", "lets", "we", "i"} for w in words):
            hazards.append(
                {
                    "start_sec": round(float(start_sec), 3),
                    "end_sec": round(float(end_sec), 3),
                    "text": cleaned,
                    "hazard": "director_cue",
                    "reason": "Short cue phrase detected; verify whether to trim from sonic postcard.",
                }
            )

    # 2. Scold or harsh shout
    alpha_words = [w for w in words if any(ch.isalpha() for ch in w)]
    all_caps_shout = (
        len(alpha_words) >= 3
        and all(w.isupper() for w in alpha_words)
        and "!" in cleaned
        and classify_segment_tone(cleaned) not in {"rallying_cry", "celebration", "toast"}
    )
    if SCOLD_OR_SHOUT_RE.search(cleaned) or all_caps_shout:
        hazards.append(
            {
                "start_sec": round(float(start_sec), 3),
                "end_sec": round(float(end_sec), 3),
                "text": cleaned,
                "hazard": "scold_or_shout",
                "reason": "Harsh exclamation, camera-off scold, or shouting detected; audit before using nat audio.",
            }
        )

    # 3. Unit mismatch (imperial "feet" / "ft" spoken on a metric trip or contradicting clip elevation)
    imp_match = IMPERIAL_ALT_RE.search(cleaned)
    if imp_match:
        clip_alt_m = None
        if clip_meta:
            clip_alt_m = clip_meta.get("verified_altitude_m") or clip_meta.get("altitude_m")
        detail = f"Imperial elevation unit '{imp_match.group(0)}' spoken"
        if clip_alt_m is not None:
            detail += f" (clip metadata altitude is {clip_alt_m:.0f} m)"
        detail += "; check against metric graphic cards or misspoken units."
        hazards.append(
            {
                "start_sec": round(float(start_sec), 3),
                "end_sec": round(float(end_sec), 3),
                "text": cleaned,
                "hazard": "unit_mismatch",
                "reason": detail,
            }
        )
    elif clip_meta:
        # Also flag large numeric discrepancy if clip has verified_altitude_m and speaker states a very different meter altitude
        ver_alt = clip_meta.get("verified_altitude_m")
        m_match = METRIC_ALT_RE.search(cleaned)
        if ver_alt is not None and m_match:
            try:
                spoken_m = float(m_match.group(1).replace(",", ""))
                if abs(spoken_m - float(ver_alt)) >= 500.0:
                    hazards.append(
                        {
                            "start_sec": round(float(start_sec), 3),
                            "end_sec": round(float(end_sec), 3),
                            "text": cleaned,
                            "hazard": "unit_mismatch",
                            "reason": f"Spoken altitude {spoken_m:.0f}m differs from verified signboard altitude {float(ver_alt):.0f}m.",
                        }
                    )
            except ValueError:
                pass

    return hazards


def classify_segments(
    raw_segments: list[dict[str, Any]],
    clip_meta: dict[str, Any] | None = None,
    default_language: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Classify a list of raw transcript segments into `(dialogue_segments, audio_hazards)`."""
    dialogue_segments: list[dict[str, Any]] = []
    audio_hazards: list[dict[str, Any]] = []

    for seg in raw_segments:
        text = str(seg.get("text") or "").strip()
        if not text:
            continue
        start_sec = round(float(seg.get("start_sec", seg.get("start", 0.0))), 3)
        end_sec = round(float(seg.get("end_sec", seg.get("end", start_sec))), 3)
        lang = seg.get("language") or default_language
        tone = classify_segment_tone(text)
        dialogue_segments.append(
            {
                "start_sec": start_sec,
                "end_sec": end_sec,
                "text": text,
                "tone": tone,
                "language": lang,
            }
        )
        audio_hazards.extend(
            detect_segment_hazards(text, start_sec=start_sec, end_sec=end_sec, clip_meta=clip_meta)
        )

    return dialogue_segments, audio_hazards


def _detect_whisper_backend() -> str:
    """Return available transcription backend: `faster_whisper`, `openai_whisper`, `whisper_cli`, or `none`."""
    if importlib.util.find_spec("faster_whisper") is not None:
        return "faster_whisper"
    if importlib.util.find_spec("whisper") is not None:
        return "openai_whisper"
    try:
        proc = subprocess.run(["whisper", "--help"], capture_output=True, timeout=5, check=False)
        if proc.returncode == 0:
            return "whisper_cli"
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass
    return "none"


def _select_candidate_clips(
    assets: list[dict[str, Any]],
    audio_profiles: set[str],
    max_clips: int,
) -> list[dict[str, Any]]:
    """Select ONLY videos matching `audio_profile` OR carrying non-empty `sonic_postcard_candidates`."""
    candidates: list[dict[str, Any]] = []
    for asset in assets:
        if asset.get("media_type") != "video":
            continue
        if asset.get("excluded_by_user"):
            continue
        prof = str(asset.get("audio_profile") or "").strip().lower()
        has_sonic = bool(asset.get("sonic_postcard_candidates"))
        if prof in audio_profiles or has_sonic:
            candidates.append(asset)

    if len(candidates) > max_clips:
        candidates.sort(
            key=lambda a: (
                0 if a.get("locked_by_user") else 1,
                0 if a.get("sonic_postcard_candidates") else 1,
                a.get("index", 999999),
            )
        )
        candidates = candidates[:max_clips]
        candidates.sort(key=lambda a: a.get("index", 999999))
    return candidates


def _build_candidate_record(asset: dict[str, Any]) -> dict[str, Any]:
    peaks = asset.get("audio_peak_timestamps") or []
    sonic = asset.get("sonic_postcard_candidates") or []
    peak_str = ", ".join(f"{t:.1f}s" for t in peaks[:3]) if peaks else "n/a"
    return {
        "id": asset.get("id"),
        "video_code": asset.get("video_code"),
        "filename": asset.get("filename"),
        "source_path": asset.get("source_path"),
        "chapter_id": asset.get("chapter_id"),
        "duration_sec": asset.get("duration_sec"),
        "audio_profile": asset.get("audio_profile"),
        "audio_peak_timestamps": peaks,
        "sonic_postcard_candidates": sonic,
        "audition_hint": (
            f"Audition speech peaks ({peak_str}) directly via view_file or install faster-whisper for batch transcription."
        ),
    }


def _transcribe_file_faster_whisper(model_obj: Any, media_path: Path) -> tuple[list[dict[str, Any]], str | None]:
    try:
        segs, info = model_obj.transcribe(str(media_path), language=None, vad_filter=True)
    except Exception:  # noqa: BLE001
        segs, info = model_obj.transcribe(str(media_path), language=None, vad_filter=False)
    lang = getattr(info, "language", None)
    raw: list[dict[str, Any]] = []
    for s in segs:
        txt = str(getattr(s, "text", "") or "").strip()
        if txt:
            raw.append(
                {
                    "start_sec": float(getattr(s, "start", 0.0)),
                    "end_sec": float(getattr(s, "end", 0.0)),
                    "text": txt,
                    "language": lang,
                }
            )
    return raw, lang


def _transcribe_file_openai_whisper(model_obj: Any, media_path: Path) -> tuple[list[dict[str, Any]], str | None]:
    res = model_obj.transcribe(str(media_path), fp16=False)
    lang = res.get("language")
    raw: list[dict[str, Any]] = []
    for s in res.get("segments") or []:
        txt = str(s.get("text") or "").strip()
        if txt:
            raw.append(
                {
                    "start_sec": float(s.get("start", 0.0)),
                    "end_sec": float(s.get("end", 0.0)),
                    "text": txt,
                    "language": lang,
                }
            )
    return raw, lang


def _transcribe_file_whisper_cli(model_name: str, media_path: Path) -> tuple[list[dict[str, Any]], str | None]:
    with tempfile.TemporaryDirectory(prefix="trip_whisper_cli_") as tmp_s:
        tmp_dir = Path(tmp_s)
        proc = subprocess.run(
            [
                "whisper",
                str(media_path),
                "--model",
                model_name,
                "--output_format",
                "json",
                "--output_dir",
                str(tmp_dir),
                "--fp16",
                "False",
            ],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        if proc.returncode != 0:
            return [], None
        json_files = sorted(tmp_dir.glob("*.json"))
        if not json_files:
            return [], None
        data = json.loads(json_files[0].read_text(encoding="utf-8"))
        lang = data.get("language")
        raw: list[dict[str, Any]] = []
        for s in data.get("segments") or []:
            txt = str(s.get("text") or "").strip()
            if txt:
                raw.append(
                    {
                        "start_sec": float(s.get("start", 0.0)),
                        "end_sec": float(s.get("end", 0.0)),
                        "text": txt,
                        "language": lang,
                    }
                )
        return raw, lang


def transcribe_manifest(
    manifest_path: Path,
    model_name: str = "small",
    audio_profile_filter: str = "speech_laughter",
    max_clips: int = 80,
    out_manifest_path: Path | None = None,
    index_out_path: Path | None = None,
) -> dict[str, Any]:
    """Transcribe candidate speech clips, classify dialogue/hazards, and emit dialogue_index.json."""
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assets: list[dict[str, Any]] = manifest.get("assets", [])

    profiles = {p.strip().lower() for p in audio_profile_filter.split(",") if p.strip()}
    if not profiles:
        profiles = {"speech_laughter"}

    selected = _select_candidate_clips(assets, profiles, max_clips=max_clips)
    candidate_records = [_build_candidate_record(a) for a in selected]

    # Ensure fields exist cleanly on all selected video clips
    for asset in selected:
        asset.setdefault("dialogue_segments", [])
        asset.setdefault("audio_hazards", [])

    backend = _detect_whisper_backend()

    out_m = out_manifest_path or manifest_path
    out_idx = index_out_path or (manifest_path.parent / "dialogue_index.json")

    if backend == "none":
        summary = manifest.setdefault("summary", {})
        summary["transcription_status"] = "whisper_unavailable"
        summary["transcribed_clips_count"] = 0
        summary["audio_hazards_count"] = sum(len(a.get("audio_hazards") or []) for a in assets)

        out_m.parent.mkdir(parents=True, exist_ok=True)
        out_m.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

        dialogue_index = {
            "schema_version": "1.0",
            "status": "whisper_unavailable",
            "backend": "none",
            "model": model_name,
            "install_hint": "pip install faster-whisper",
            "audio_profile_filter": sorted(profiles),
            "selected_clip_count": len(candidate_records),
            "candidate_speech_clips": candidate_records,
            "transcribed_clips": [],
            "highlights_by_tone": {
                "rallying_cry": [],
                "toast": [],
                "sign_off": [],
                "celebration": [],
                "laughter": [],
            },
            "hazards": [],
        }
        out_idx.parent.mkdir(parents=True, exist_ok=True)
        out_idx.write_text(json.dumps(dialogue_index, indent=2) + "\n", encoding="utf-8")
        return dialogue_index

    # Load selected backend model once
    fw_model = None
    ow_model = None
    if backend == "faster_whisper":
        from faster_whisper import WhisperModel  # type: ignore

        fw_model = WhisperModel(model_name, device="cpu", compute_type="int8")
    elif backend == "openai_whisper":
        import whisper  # type: ignore

        ow_model = whisper.load_model(model_name)

    transcribed_clips: list[dict[str, Any]] = []
    highlights_by_tone: dict[str, list[dict[str, Any]]] = {
        "rallying_cry": [],
        "toast": [],
        "sign_off": [],
        "celebration": [],
        "laughter": [],
    }
    all_hazards: list[dict[str, Any]] = []

    for asset in selected:
        src = Path(str(asset.get("source_path") or "")).expanduser()
        if not src.is_file():
            continue
        raw_segs: list[dict[str, Any]] = []
        detected_lang: str | None = None
        try:
            if backend == "faster_whisper" and fw_model is not None:
                raw_segs, detected_lang = _transcribe_file_faster_whisper(fw_model, src)
            elif backend == "openai_whisper" and ow_model is not None:
                raw_segs, detected_lang = _transcribe_file_openai_whisper(ow_model, src)
            elif backend == "whisper_cli":
                raw_segs, detected_lang = _transcribe_file_whisper_cli(model_name, src)
        except Exception:  # noqa: BLE001
            raw_segs, detected_lang = [], None

        dlg_segs, haz_list = classify_segments(raw_segs, clip_meta=asset, default_language=detected_lang)
        asset["dialogue_segments"] = dlg_segs
        asset["audio_hazards"] = haz_list
        if detected_lang:
            asset["detected_language"] = detected_lang

        transcribed_clips.append(
            {
                "id": asset.get("id"),
                "video_code": asset.get("video_code"),
                "filename": asset.get("filename"),
                "chapter_id": asset.get("chapter_id"),
                "language": detected_lang,
                "dialogue_segments": dlg_segs,
                "audio_hazards": haz_list,
            }
        )

        for seg in dlg_segs:
            tone = seg["tone"]
            if tone in highlights_by_tone:
                highlights_by_tone[tone].append(
                    {
                        "id": asset.get("id"),
                        "video_code": asset.get("video_code"),
                        "filename": asset.get("filename"),
                        **seg,
                    }
                )
        for hz in haz_list:
            all_hazards.append(
                {
                    "id": asset.get("id"),
                    "video_code": asset.get("video_code"),
                    "filename": asset.get("filename"),
                    **hz,
                }
            )

    summary = manifest.setdefault("summary", {})
    summary["transcription_status"] = "ok"
    summary["transcribed_clips_count"] = len(transcribed_clips)
    summary["audio_hazards_count"] = len(all_hazards)

    out_m.parent.mkdir(parents=True, exist_ok=True)
    out_m.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    dialogue_index = {
        "schema_version": "1.0",
        "status": "ok",
        "backend": backend,
        "model": model_name,
        "audio_profile_filter": sorted(profiles),
        "selected_clip_count": len(candidate_records),
        "transcribed_clip_count": len(transcribed_clips),
        "candidate_speech_clips": candidate_records,
        "transcribed_clips": transcribed_clips,
        "highlights_by_tone": highlights_by_tone,
        "hazards": all_hazards,
    }
    out_idx.parent.mkdir(parents=True, exist_ok=True)
    out_idx.write_text(json.dumps(dialogue_index, indent=2) + "\n", encoding="utf-8")
    return dialogue_index


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Transcribe candidate speech clips in manifest.json and classify dialogue tones and audio hazards."
    )
    parser.add_argument("--manifest", required=True, help="Path to ./work/manifest.json.")
    parser.add_argument("--model", default="small", help="Whisper model size (default: small).")
    parser.add_argument(
        "--audio-profile",
        default="speech_laughter",
        help="Comma-separated audio_profile filter (default: speech_laughter; always includes sonic_postcard_candidates).",
    )
    parser.add_argument("--max-clips", type=int, default=80, help="Maximum clips to transcribe (default: 80).")
    parser.add_argument(
        "--out",
        default=None,
        help="Output path for updated manifest.json (default: updates --manifest in place).",
    )
    parser.add_argument(
        "--index-out",
        default=None,
        help="Output path for dialogue_index.json (default: <manifest_dir>/dialogue_index.json).",
    )
    args = parser.parse_args()

    manifest_p = Path(args.manifest).expanduser().resolve()
    out_m = Path(args.out).expanduser().resolve() if args.out else manifest_p
    out_idx = Path(args.index_out).expanduser().resolve() if args.index_out else (manifest_p.parent / "dialogue_index.json")

    result = transcribe_manifest(
        manifest_path=manifest_p,
        model_name=args.model,
        audio_profile_filter=args.audio_profile,
        max_clips=args.max_clips,
        out_manifest_path=out_m,
        index_out_path=out_idx,
    )
    summary = {
        "status": result["status"],
        "backend": result["backend"],
        "selected_clip_count": result["selected_clip_count"],
        "hazards_count": len(result.get("hazards") or []),
        "index_out": str(out_idx),
        "manifest_out": str(out_m),
    }
    if result.get("install_hint"):
        summary["install_hint"] = result["install_hint"]
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
