# Trip Cinema Studio rules (v0.3.0)

Follow these rules whenever `trip-cinema-studio` is active:

## 1. Raw media immutability

- Never delete, overwrite, rename, or move the user's original raw photos, videos, or audio files.
- Write all proxies (`./work/photo_proxies_2x/`), compiled 3D LUTs (`./work/luts/`), video stills (`./work/video_stills/`), contact sheets, manifests, intermediate renders, and final exports inside `./work/` or `./output/`.

## 2. Human face, portrait dignity, and authenticity safety

- Never run generative Image-to-Video (I2V) on photos or shots containing real human faces (`has_human_closeup: true`). Use deterministic 2x to 4x supersampled FFmpeg Ken Burns motion or 2.5D depth parallax on human subjects.
- Reserve generative I2V (for example, `gemini-omni-1.2-flash`) only for user-approved, non-human scenic hero stills within the approved `$` cost cap.
- Never invent dates, GPS coordinates, altitudes, camera settings, or place names; read them directly from EXIF metadata, `manifest.json`, or verified signboard OCR (`signboard_text`, `verified_altitude_m`).
- Keep portraits with `expression_flags` (`eyes_closed`, `half_blink`, `tongue_out`, `unflattering_bg`) out of non-blooper hero shots and `cast_intro` cards, and stay within `pacing_rules.max_action_trope_repeats` (`1` or `2`).

## 3. Phase 1B deep motif discovery and 4-gate interactive approval

Run Phase 1A enrichment (Dual-POV clustering, `sync_dual_pov.py`, selective local Whisper via `transcribe_clips.py` or `view_file` fallback, signboard OCR) and the Phase 1B 6-lens [motif-scout.md](../agents/motif-scout.md) swarm into `./work/motifs.json` before Gate 1. Do not start final rendering until the user approves all four gates:

1. **Gate 1 (Chapters, motifs, VIPs, and privacy bans)**: Present numbered contact sheets, video strips, chapters, Dual-POV pairings, dialogue highlights, discovered motifs, VIP faces, and privacy prompts; persist `locked_by_user: true`, `excluded_by_user: true`, `excluded_ids`, `excluded_paths`, and `forbidden_video_ranges`.
2. **Gate 2 (Style-Pack carousel and optional Gate 2B cinema grades)**: Present four `1280x720` composite Style Preview Cards from real footage, toggles (`trip_wrapped`, `cast_intro`, `blooper_title`, 30s `9:16` teaser), and optional Gate 2B 6-look controlled-exposure grade variants (`--grade-variants`, `YMIN < 30`, `YMAX <= 235`).
3. **Gate 3 (Harmonic BGM and pacing)**: Present BPM-matched candidates with Camelot codes, `instrumental_windows`, and 30s `stitch-preview` bridge MP3s for multi-track joins. No voiceover.
4. **Gate 4 (Audited EDL v2.0 storyboard and cost cap)**: Present the shot plan and exact `$` cost cap (`$0` when local-only) only AFTER Phase 4B completes.

## 4. Phase 4B 6-persona pre-render plan review gate and `sfx_policy`

- Before Gate 4 and rendering, run `lint_edl.py --gates-state ./work/gates_state.json`, render 30s BGM stitch previews and 3 to 6s playable clips for every `sonic_postcard`, `blooper`, and closing shot, and run all 6 pre-render personas in parallel per [trip-plan-audit/SKILL.md](../skills/trip-plan-audit/SKILL.md): `plan-storyteller`, `plan-music-director`, `plan-continuity-checker`, `plan-portrait-guardian`, `plan-motion-designer`, and `plan-dialogue-auditor`. Resolve every `REVISE` diff and re-lint before rendering.
- Honor `audio.sfx_policy` in `styles/<style_id>.json`: `"minimal_prestige"` (`cinema_doc`, `editorial_bento`, `super8_nostalgia`) blocks whoosh, shutter, riser, and sub-drop slideshow SFX while allowing opening ident stings.
- Every `chapter_title` card must pair prestige typography over a blurred, vignetted hero `backdrop_path` from that chapter, never flat black slides.

## 5. Disk-backed state, 4-persona post-render QA, and stop-hook contract

- Persist all state on disk in `./work/` (`manifest.json`, `dialogue_index.json`, `dual_pov_sync.json`, `motifs.json`, `gates_state.json`, `beat_map.json`, `edl.json`) so handoffs never lose user decisions.
- Deliver a standalone **16:9 horizontal cinematic MP4** (1080p or 4K, `-14 LUFS`, `LRA=9`, `48 kHz`, `TP=-1.2`). Do not export NLE timelines (`.otio`, `.fcpxml`).
- Extract QA inspection media with `--extract-qa --edl` and inspect 100% of `qa_video_alignment.jpg`, `qa_chapter_cards.jpg`, `qa_collages.jpg`, `qa_transitions.jpg`, `qa_metrics.json`, `qa_sheet_*.jpg`, `end_frame_check.jpg`, and every `<=60s` chunk via `view_file`.
- Before delivery or upload, run all 4 post-render QA personas in parallel (`review-director`, `review-cinematographer`, `review-family-member`, `review-audio-director`) and resolve every `REVISE` note.
- Write `./work/qa_passed.flag` as structured JSON containing `"PASS"` for all four verdicts (`director`, `cinematographer`, `family_member`, `audio_director`) only after the newest rendered MP4 and fresh `./work/qa/qa_metrics.json` confirm `flagged_count == 0`, `drift_flag != true`, and `audio_sample_rate_hz == 48000` (enforced by [qa_stop_guard.sh](../hooks/qa_stop_guard.sh)).
