# Linux and cross-platform commands (Python + FFmpeg)

Read this guide when `uname -s` is `Linux` or when running the Python + FFmpeg stack on any host. Run commands from `skills/trip-cinema/` (or prefix `scripts/` with the installed skill path) while storing all working files in `./work/`.

## Phase 0: Preflight and media ingestion

Check installed binaries (`ffmpeg`, `ffprobe`, `exiftool`, Pillow, optional `faster-whisper`/`whisper`, optional `remotion`):

```bash
python3 scripts/preflight.py
```

Resolve input media before Phase 1A:

- **Local folder or file list**: pass directly via `--input-dir <path>` or `--file-list <file>`.
- **Google Drive folder URL**: download read-only copies into `./work/raw_drive/` with the `gdrive` plugin.
- **Google Photos shared album URL**:
  1. Fetch the shared album HTML and save each item's ID, base URL, and capture timestamp into `./work/album_index.json`.
  2. Download full-resolution originals into `./work/raw_gphotos/` by appending `=d` to photo URLs and `=dv` to video URLs (never thumbnails).
  3. Pass `--album-index ./work/album_index.json` to `ingest_trip.py` so stripped download dates reconcile automatically before Gate 1.

## Phase 1A and Phase 1B: Deep discovery, Dual-POV sync, Whisper, and motifs

Generate `./work/manifest.json`, `1800x360` video timeline strips (`./work/clip_strips/`), upright `3x3` photo sheets (`./work/contact_sheets/`), Dual-POV `sync_clusters[]`, and optional signboard OCR (`signboard_text`, `verified_altitude_m`):

```bash
python3 scripts/ingest_trip.py \
  --input-dir <path> \
  --work-dir ./work \
  --video-strips \
  --album-index ./work/album_index.json \
  --ocr-signboards
```

Omit `--album-index` if not using Google Photos. Use `--batch-start <idx> --batch-end <idx>` for large video trips (60 to 150 clips) or `--eps-km 15 --eps-hours 8` to tune ST-DBSCAN chapters.

Run Dual-POV audio cross-correlation (`sync_offset_sec`, `peak_clink_sec`) and selective local Whisper dialogue/hazard transcription (`dialogue_segments[]`, `audio_hazards[]`):

```bash
python3 scripts/sync_dual_pov.py --manifest ./work/manifest.json --out ./work/dual_pov_sync.json
python3 scripts/transcribe_clips.py --manifest ./work/manifest.json --out ./work/manifest.json --index-out ./work/dialogue_index.json
```

For a single manual pair, run `scripts/sync_dual_pov.py --clip-a <A> --clip-b <B>`. If Whisper is not installed, `transcribe_clips.py` writes candidate `speech_laughter` clips to `./work/dialogue_index.json` so you can audition them directly with `view_file`.

Follow [../../trip-deep-discovery/SKILL.md](../../trip-deep-discovery/SKILL.md) to run parallel [media-triage-worker.md](../../../agents/media-triage-worker.md) batches (with `expression_flags` and `action_trope`) and the 6-lens [motif-scout.md](../../../agents/motif-scout.md) swarm into `./work/motifs.json`. After Gate 1 approval, persist `locked_by_user`, `excluded_by_user`, brackets, and privacy bans (`excluded_ids`, `excluded_paths`, `forbidden_video_ranges`) into `./work/manifest.json` and `./work/gates_state.json`.

## Phase 2: Gate 2 style-pack carousel and optional Gate 2B cinema grades

Render four `1280x720` composite Style Preview Cards from real trip hero and portrait media (HLG and PQ HDR frames decode upright in Rec.709):

```bash
python3 scripts/generate_look_previews.py \
  --style-ids cinema_doc,kinetic_montage,analog_scrapbook,super8_nostalgia \
  --styles-dir styles \
  --hero <hero_photo_or_video> \
  --portrait-a <portrait_a_photo_or_video> \
  --portrait-b <portrait_b_photo_or_video> \
  --trip-title "<Trip Title>" \
  --out-dir ./work/style_previews
```

If hero/portrait paths are omitted, pass `--manifest ./work/manifest.json` to auto-select upright non-excluded media. For optional Gate 2B custom cinema grading across 6 controlled-exposure looks (`kodak_2383_free_solo`, `14_peaks_alpine_cinema`, `himalayan_emerald_gold`, `fuji_eterna_mist`, `natgeo_vivid_true`, `nordic_slate_prestige`) with 2x2 test cards and `signalstats` (`YMIN < 30`, `YMAX <= 235`):

```bash
python3 scripts/generate_look_previews.py \
  --grade-variants \
  --manifest ./work/manifest.json \
  --out-dir ./work/color_grades
```

## Phase 3: Harmonic BGM analysis, librosa structure, and bridge previews

Spawn [bgm-scout.md](../../../agents/bgm-scout.md) or check [bgm_sources.md](./bgm_sources.md). Analyze every candidate for BPM, downbeats, `estimated_key`, `camelot_code`, `compatible_camelot_codes`, `vocal_density_curve`, and `instrumental_windows`:

```bash
python3 scripts/bgm_analyzer.py analyze --input <track_path> --output ./work/beat_map.json
```

When `librosa` is installed (`pip install librosa soundfile`), follow [../../trip-music-librosa/SKILL.md](../../trip-music-librosa/SKILL.md) to segment song phrases, pinpoint percussive onsets for speed ramps, rank bar-aligned multi-track bridges, or plan musical loops:

```bash
python3 ../trip-music-librosa/scripts/librosa_music_lab.py structure --input <track_path> --out ./work/music_structure.json
python3 ../trip-music-librosa/scripts/librosa_music_lab.py find-bridge --track-a <track_a> --track-b <track_b> --out ./work/bridge_candidates.json
```

For multi-track cuts, render a 30s 48 kHz bridge preview and listen via `view_file`:

```bash
python3 scripts/bgm_analyzer.py stitch-preview \
  --track-a <track_a> --track-b <track_b> \
  --cut-a <sec> --start-b <sec> \
  --out ./work/bgm_bridge_preview.mp3
```

## Phase 4A and Phase 4B: Deterministic EDL lint and pre-render plan audit

Validate `./work/edl.json` before Phase 4B and Gate 4:

```bash
python3 scripts/lint_edl.py \
  --edl ./work/edl.json \
  --manifest ./work/manifest.json \
  --beat-map ./work/beat_map.json \
  --gates-state ./work/gates_state.json
```

`lint_edl.py` enforces `dynamic_layout` native slot aspect ratios and speed-aware tile spans (`speed`, `render_in_sec`), `pacing_rules.max_action_trope_repeats`, `sfx_policy` (`minimal_prestige` blocks whoosh/shutter/riser/sub_drop while allowing opening ident stings), `expression_flags` on non-bloopers, `silent_talking` warnings, speed-ramp `S_req` and `>=50fps`, `>=0.4s` transition handles, `locked_by_user` pins, and Gate 1 privacy bans. Complete the 6-persona Phase 4B board per [../../trip-plan-audit/SKILL.md](../../trip-plan-audit/SKILL.md) before Gate 4.

## Phase 5: Cached render, parallel QA extraction, and 4-persona sign-off

Render with parallel workers, `2560px` photo proxies (`./work/photo_proxies_2x/`), compiled 16-bit `33^3` `.cube` 3D LUTs (`./work/luts/`), `-ar 48000 -ac 2` `TP=-1.2` loudnorm, and `.sha256` cut-aligned segment caching:

```bash
python3 scripts/render_trip.py \
  --edl ./work/edl.json \
  --output ./output/trip_cinema.mp4 \
  --work-dir ./work \
  --workers 4 \
  --reuse-cache
```

On constrained 2-vCPU environments, use `--workers 2` and optional `--stop-after-seg N` to checkpoint long renders and resume without re-encoding cached segments.

Extract fast parallel QA inspection media immediately after rendering:

```bash
python3 scripts/render_trip.py \
  --extract-qa ./output/trip_cinema.mp4 \
  --edl ./work/edl.json \
  --work-dir ./work
```

Outputs under `./work/qa/`:
1. `qa_video_alignment.jpg`: 100% of video clip mid-frames.
2. `qa_chapter_cards.jpg`: 100% of graphic cards (`route_map` sampled at 86%).
3. `qa_collages.jpg`: `960x540` cells for every multi-tile and `dynamic_layout` shot.
4. `qa_transitions.jpg`: 3-frame `[PRE | MID | POST]` strips for every non-cut transition.
5. `qa_metrics.json`: per-shot `signalstats`, `flagged_count`, `drift_flag`, `end_frame_luma`, `audio_sample_rate_hz`, `integrated_lufs`, `true_peak_dbtp`, `lra_lu`, and `audio_flags`.
6. `qa_sheet_*.jpg`, `end_frame_check.jpg`, and `<=60s` `qa_chunk_*.mp4` review clips.

Inspect all QA outputs via `view_file`, complete the 4-persona review panel (`director`, `cinematographer`, `family_member`, `audio_director`), and write the structured JSON `./work/qa_passed.flag` per [../../trip-plan-audit/SKILL.md](../../trip-plan-audit/SKILL.md) before delivery.
