# macOS native commands (zero-dependency Apple-signed JXA)

Read this guide when `uname -s` is `Darwin` and you want zero third-party binaries or Apple Silicon hardware Rec.709 decoding (`AVAssetReaderVideoCompositionOutput` for 4K HDR HLG and Dolby Vision). Scripts under `scripts/macos_native/` run via `osascript -l JavaScript` using Apple-signed `AVFoundation`, `CoreImage`, `Vision`, and `AppKit`. When `python3` and `ffmpeg` are also available on the Mac, combine the JXA video steps with the optional Python discovery, lint, and QA scripts below.

## Phase 0: Preflight and media ingestion

- If `python3` and `ffmpeg` are absent on the Mac, skip `scripts/preflight.py` and run the JXA scripts directly.
- For Google Drive folder URLs, download read-only copies into `./work/raw_drive/` with the `gdrive` plugin first.
- For Google Photos shared albums, save `./work/album_index.json` alongside `=d`/`=dv` downloads in `./work/raw_gphotos/` so stripped download dates reconcile before Gate 1.

## Phase 1A and Phase 1B: Timeline strips, enrichment, and motifs (`nice -n 15`)

Run JXA video strip generation in exiting batches of 12 to 15 clips under `nice -n 15` so peak memory stays bounded on Apple Silicon:

```bash
# Step 1: Fast metadata index (7-tier date waterfall, 60fps slow-mo, HDR, upright size, GPS)
nice -n 15 osascript -l JavaScript scripts/macos_native/macos_video_strips.jxa \
  --input-dir <path> --work-dir ./work --index-only

# Step 2: Render 1800x360 video timeline strips in batches of 12-15 clips (repeat per batch)
nice -n 15 osascript -l JavaScript scripts/macos_native/macos_video_strips.jxa \
  --manifest ./work/manifest_v2.json --out-dir ./work/clip_strips --batch-start 0 --batch-end 15

# Step 3: Render upright 3x3 numbered photo contact sheets (#P001...)
nice -n 15 osascript -l JavaScript scripts/macos_native/macos_video_strips.jxa \
  --photos-only --manifest ./work/manifest_v2.json --out-dir ./work/photo_sheets
```

Audio profiling uses `/usr/bin/afconvert` (8 kHz mono PCM RMS bar) to flag `speech_laughter` `[SONIC POSTCARD]` peaks and `wind_hazard` mute zones.

If `python3` is installed, run the Phase 1A enrichment scripts on `./work/manifest_v2.json` (or symlink/copy to `./work/manifest.json`) for Dual-POV clink sync and selective local Whisper dialogue/hazard extraction:

```bash
python3 scripts/sync_dual_pov.py --manifest ./work/manifest_v2.json --out ./work/dual_pov_sync.json
python3 scripts/transcribe_clips.py --manifest ./work/manifest_v2.json --out ./work/manifest_v2.json --index-out ./work/dialogue_index.json
```

If `python3` is absent, cluster timestamps manually from `manifest_v2.json` (`<=20s` cross-camera Dual-POV) and audition candidate `speech_laughter` clips directly with `view_file`. Complete parallel triage (`expression_flags`, `action_trope`) and the Phase 1B 6-lens [motif-scout.md](../../../agents/motif-scout.md) swarm per [../../trip-deep-discovery/SKILL.md](../../trip-deep-discovery/SKILL.md). After Gate 1 approval, persist pins, brackets, and privacy bans (`excluded_ids`, `excluded_paths`, `forbidden_video_ranges`) to `./work/manifest_v2.json` and `./work/gates_state.json`.

## Phase 2: Gate 2 style-pack carousel and optional Gate 2B cinema grades

Render four `1280x720` Style Preview Cards from real hero and portrait photos or videos:

```bash
osascript -l JavaScript scripts/macos_native/macos_style_previews.jxa \
  --styles-dir styles \
  --style-ids cinema_doc,kinetic_montage,analog_scrapbook,super8_nostalgia \
  --hero <hero_photo_or_video> \
  --portrait-a <portrait_a_photo_or_video> \
  --portrait-b <portrait_b_photo_or_video> \
  --trip-title "<Trip Title>" \
  --out-dir ./work/style_previews
```

If `python3` and `ffmpeg` are installed and the user requests Gate 2B custom cinema grading, run `python3 scripts/generate_look_previews.py --grade-variants --manifest ./work/manifest_v2.json --out-dir ./work/color_grades` per [../../trip-modern-craft/SKILL.md](../../trip-modern-craft/SKILL.md).

## Phase 3 and Phase 4: Harmonic BGM, EDL lint, and 6-persona pre-render board

If `python3` is installed on macOS, run Camelot beat analysis, 30s bridge stitch previews, and deterministic EDL linting before Phase 4B and Gate 4:

```bash
python3 scripts/bgm_analyzer.py analyze --input <track_path> --output ./work/beat_map.json
python3 scripts/bgm_analyzer.py stitch-preview \
  --track-a <track_a> --track-b <track_b> \
  --cut-a <sec> --start-b <sec> \
  --out ./work/bgm_bridge_preview.mp3
python3 scripts/lint_edl.py \
  --edl ./work/edl.json \
  --manifest ./work/manifest_v2.json \
  --beat-map ./work/beat_map.json \
  --gates-state ./work/gates_state.json
```

If `python3` is unavailable, verify EDL v2.0 constraints manually against [edl_schema.json](./edl_schema.json) and `./work/gates_state.json` (privacy bans, `>=0.4s` handles, `<=1.85x` slot ARs, `sfx_policy`, `max_action_trope_repeats`, and `expression_flags`). Run the Phase 4B 6-persona pre-render plan review board per [../../trip-plan-audit/SKILL.md](../../trip-plan-audit/SKILL.md) before Gate 4 and rendering.

## Phase 5: Vision masks, cut-aligned batched render, lossless mux, and 4-persona QA

### 1. Optional Vision foreground masks (macOS 14+)

Extract alpha masks for 2 to 6 hero `text_behind_subject` or `cast_intro` stills:

```bash
osascript -l JavaScript scripts/macos_native/macos_extract_masks.jxa \
  --edl ./work/edl.json --out-dir ./work/masks
```

### 2. Batched video render (5 to 6 shots per exiting subprocess)

Keep every batch to 5 to 6 shots, snapping boundaries to `transition_out: "cut"` with a 1-second cooldown so peak RSS stays below `1.2 GB`. Note that `dynamic_layout` shots using `dynamic_collages.py` require the Python + FFmpeg renderer (`render_trip.py` with `--workers`, `--reuse-cache`, `--stop-after-seg N`); when using JXA only, stick to native JXA multi-tile layouts or pre-render bespoke collage MP4s via `rendered_card_path`:

```bash
nice -n 15 osascript -l JavaScript scripts/macos_native/macos_render_trip.jxa \
  --edl ./work/edl.json --start-shot 0 --end-shot 6 --video-only --output ./work/seg_01.mp4
sleep 1
nice -n 15 osascript -l JavaScript scripts/macos_native/macos_render_trip.jxa \
  --edl ./work/edl.json --start-shot 6 --end-shot 12 --video-only --output ./work/seg_02.mp4
```

### 3. Two-step lossless 4-track audio mux

Export the 4-track `NAT_A`/`NAT_B`/`BGM`/`SFX` mix (`AVAssetExportPresetAppleM4A`, 48 kHz stereo) and passthrough-mux all video segments (`AVAssetExportPresetPassthrough`):

```bash
nice -n 15 osascript -l JavaScript scripts/macos_native/macos_render_trip.jxa \
  --edl ./work/edl.json \
  --mux-segments ./work/seg_01.mp4,./work/seg_02.mp4 \
  --output ./output/trip_cinema.mp4
```

### 4. Extract QA media and run 4-persona sign-off

```bash
osascript -l JavaScript scripts/macos_native/macos_extract_qa.jxa \
  --input ./output/trip_cinema.mp4 \
  --edl ./work/edl.json \
  --out-dir ./work/qa
```

When `python3` and `ffmpeg` are installed on macOS, prefer `python3 scripts/render_trip.py --extract-qa ./output/trip_cinema.mp4 --edl ./work/edl.json --work-dir ./work` so `qa_collages.jpg`, `qa_transitions.jpg`, and `qa_metrics.json` (`flagged_count`, `drift_flag`, `end_frame_luma`, `audio_sample_rate_hz`, `integrated_lufs`, `true_peak_dbtp`, `lra_lu`, `audio_flags`) are generated for [qa_stop_guard.sh](../../../hooks/qa_stop_guard.sh). Complete the 4-persona QA panel (`director`, `cinematographer`, `family_member`, `audio_director`) and write the structured JSON `./work/qa_passed.flag` per [../../trip-plan-audit/SKILL.md](../../trip-plan-audit/SKILL.md).
