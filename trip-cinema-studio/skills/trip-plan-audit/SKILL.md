---
name: trip-plan-audit
description: Run the Phase 4B 6-Persona Pre-Render Plan Review Board before Gate 4 and rendering, then execute Phase 5 4-Persona Post-Render QA Sign-Off and write the structured JSON qa_passed.flag verified by hooks/qa_stop_guard.sh.
---

# Trip plan audit and QA sign-off (Phase 4B and Phase 5)

Run Phase 4B on `./work/edl.json` before Gate 4 and rendering. It takes 60 to 90 seconds at `$0` render cost and catches story flaws, BGM clashes, bad portrait frames, and dialogue errors before encoding a single video segment. After rendering, run Phase 5 to sign off across 4 post-render personas.

## Phase 4B prep: lint and generate audition clips

Complete these three steps before launching the 6-persona board:

1. **Pass deterministic EDL lint**:
   ```bash
   python3 ../trip-cinema/scripts/lint_edl.py \
     --edl ./work/edl.json \
     --manifest ./work/manifest.json \
     --beat-map ./work/beat_map.json \
     --gates-state ./work/gates_state.json
   ```
   Fix all hard errors (`dynamic_layout` slot ARs, speed-aware tile spans, `max_action_trope_repeats`, `sfx_policy` bans, `expression_flags` on non-bloopers, privacy exclusions) and review any `silent_talking` warnings.

2. **Render 30s BGM transition bridge previews**:
   For each track handoff in `./work/edl.json`, generate an auditionable 48 kHz MP3:
   ```bash
   python3 ../trip-cinema/scripts/bgm_analyzer.py stitch-preview \
     --track-a <track_a> --track-b <track_b> \
     --cut-a <sec> --start-b <sec> \
     --out ./work/bgm_bridge_preview_01.mp3
   ```

3. **Extract 3 to 6s playable dialogue and closing clips**:
   For every `sonic_postcard: true` shot, every `blooper: true` shot, and the closing video shot, trim a lightweight playable clip into `./work/pre_audit_clips/<shot_id>.mp4` so the Dialogue Auditor can listen directly with `view_file`:
   ```bash
   ffmpeg -y -ss <in_sec> -t <dur> -i <source_path> \
     -vf "scale=-2:480" -c:v libx264 -preset ultrafast -crf 28 \
     -c:a aac -ar 48000 -ac 2 ./work/pre_audit_clips/<shot_id>.mp4
   ```

## Phase 4B: 6-persona pre-render plan review board

Spawn all 6 agents in parallel. Use `inherit` (or `pro`) for editorial judgment personas and `flash` for structured extraction and technical auditing:

| Persona agent | Recommended tier | Audit scope |
| :--- | :--- | :--- |
| [plan-storyteller.md](../../agents/plan-storyteller.md) | `inherit` / `pro` | Story arc, motif setup/payoff, climax music alignment, warm anti-shouting ending, scenic fatigue. |
| [plan-music-director.md](../../agents/plan-music-director.md) | `inherit` / `pro` | Camelot compatibility, vocal density vs. speech, `sfx_policy`, listens to 30s bridge MP3s via `view_file`. |
| [plan-portrait-guardian.md](../../agents/plan-portrait-guardian.md) | `inherit` / `pro` | Inspects thumbnails of every human close-up, cast card, and cameo tile for expression, EXIF rotation, and trope caps. |
| [plan-continuity-checker.md](../../agents/plan-continuity-checker.md) | `flash` | Chronology, GPS order, signboard OCR match, collage wardrobe continuity, chapter subtitle promises, static collage spacing. |
| [plan-motion-designer.md](../../agents/plan-motion-designer.md) | `flash` | Borderless collage variety, PiP corner clearance, Dual-POV clink alignment and `strip_fg_width`, slot ARs, transition speeds. |
| [plan-dialogue-auditor.md](../../agents/plan-dialogue-auditor.md) | `flash` | Listens via `view_file` to `./work/pre_audit_clips/*.mp4` for cutoffs, director cues, factual slips, muted `silent_talking`, and shouting endings. |

Apply every `REVISE` diff to `./work/edl.json`, re-run `lint_edl.py`, and confirm zero unresolved blockers before presenting Gate 4 and starting render.

## Phase 5: 4-persona post-render QA sign-off

1. **Extract QA artifacts**:
   ```bash
   python3 ../trip-cinema/scripts/render_trip.py \
     --extract-qa ./output/trip_cinema.mp4 \
     --edl ./work/edl.json \
     --work-dir ./work
   ```
   (On macOS without FFmpeg, run `macos_extract_qa.jxa` per [platform_macos.md](../trip-cinema/references/platform_macos.md).)

2. **Run technical QA inspection ([trip-qa-critic.md](../../agents/trip-qa-critic.md))**:
   Open 100% of `./work/qa/qa_video_alignment.jpg`, `qa_chapter_cards.jpg`, `qa_collages.jpg`, `qa_transitions.jpg`, `qa_metrics.json`, `qa_sheet_*.jpg`, `end_frame_check.jpg`, and every `<=60s` chunk with `view_file`. Verify in `qa_metrics.json`:
   - `flagged_count == 0` and `drift_flag` is `false` (`abs(drift_ms) <= 250`)
   - `audio_sample_rate_hz == 48000`
   - `integrated_lufs` near `-14.0`, `true_peak_dbtp <= -1.0`, `lra_lu` near `9`, and `audio_flags` empty
   - `end_frame_luma` matches the intended closing settle (no accidental mid-frame black drop or blown-out flash)

3. **Spawn all 4 post-render review personas in parallel**:
   - [review-director.md](../../agents/review-director.md): story arc, motif payoffs, pacing, warm ending, zero slideshow SFX.
   - [review-cinematographer.md](../../agents/review-cinematographer.md): HDR-to-SDR cohesion, 3D LUT continuity, borderless dynamic collage framing, Dual-POV clink sync, PiP clearance, bell-curve `light_leak`.
   - [review-family-member.md](../../agents/review-family-member.md): Gate 1 privacy audit, portrait dignity, single head-turn restraint, cameo purity, inclusive warmth.
   - [review-audio-director.md](../../agents/review-audio-director.md): listens to every `<=60s` chunk for BGM bridge musicality, dialogue clarity, ducking smoothness, zero clicks/pops, zero jarring SFX, and broadcast telemetry.

4. **Resolve all `REVISE` notes and write `./work/qa_passed.flag`**:
   If any persona returns `REVISE`, edit `./work/edl.json`, re-render with `--reuse-cache`, and re-extract QA media. Write `./work/qa_passed.flag` as valid JSON only after the newest MP4 and `qa_metrics.json` pass every check and all 4 personas return `"PASS"`. [qa_stop_guard.sh](../../hooks/qa_stop_guard.sh) blocks delivery unless the JSON is newer than the newest MP4 and contains all four `"PASS"` verdicts:

   ```json
   {
     "master_mp4": "./output/trip_cinema.mp4",
     "verified_at": "2026-11-28T19:00:00Z",
     "verdicts": {
       "director": "PASS",
       "cinematographer": "PASS",
       "family_member": "PASS",
       "audio_director": "PASS"
     }
   }
   ```
