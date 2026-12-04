---
name: trip-cinema
description: >-
  Turn a local folder, file list, or Google Drive folder of raw trip photos and
  80%-video 4K clips into a finished 16:9 (or 9:16 teaser) styled cinematic MP4
  (-14 LUFS, 48 kHz, no voiceover) with 7 declarative Style Packs, deep
  discovery and 6-lens motif scouting, borderless dynamic collages, 6-persona
  pre-render plan review, 4-gate interactive approval, and 4-persona multimodal QA.
---

# Trip Cinema Studio runbook (v0.3.1)

Produce a standalone 16:9 horizontal cinematic MP4 (1080p or 4K, `-14 LUFS`, `LRA=9`, `48 kHz`, `TP=-1.2`, no voiceover) or an optional 9:16 vertical teaser (`1080x1920`, `aspect_profile: "9:16"`) from raw trip media. Never modify raw media; keep all working files in `./work/`.

## Platform, sub-skill, and reference routing (read only what applies)

Check `uname -s` first and read only the matching platform guide before Phase 0. Load each sub-skill or reference file only when you reach its phase.

| Condition or phase | File to read |
| :--- | :--- |
| Linux host or cross-platform Python + FFmpeg stack | [references/platform_linux.md](./references/platform_linux.md) |
| macOS host using zero-dependency Apple-signed JXA | [references/platform_macos.md](./references/platform_macos.md) |
| Phase 1A and 1B deep discovery, Dual-POV sync, Whisper, OCR, 6-lens motifs | [../trip-deep-discovery/SKILL.md](../trip-deep-discovery/SKILL.md) |
| Gate 2B cinema grades, Phase 4A dynamic collages, editorial cards, `sfx_policy` | [../trip-modern-craft/SKILL.md](../trip-modern-craft/SKILL.md) |
| Gate 3, Phase 4A, and Phase 4B BGM analysis, Camelot bridges, phrases, and loops (`librosa`) | [../trip-music-librosa/SKILL.md](../trip-music-librosa/SKILL.md) |
| Phase 4B 6-persona pre-render board and Phase 5 4-persona post-render QA | [../trip-plan-audit/SKILL.md](../trip-plan-audit/SKILL.md) |
| Gate 3 BGM sourcing (CC0, Lyria 3.5, local track) | [references/bgm_sources.md](./references/bgm_sources.md) |
| Authoring or checking `./work/edl.json` (EDL v2.0) | [references/edl_schema.json](./references/edl_schema.json) |
| Custom FFmpeg filters (HLG vs. PQ HDR, vidstab, 3D LUTs, loudnorm) | [references/ffmpeg_recipes.md](./references/ffmpeg_recipes.md) |

## Declarative style packs (`styles/*.json`)

Every film uses one preset under `styles/<style_id>.json` (validated by [styles/style_schema.json](./styles/style_schema.json)) setting palette, typography, grade, layouts, transitions, `max_consecutive_photos`, `pacing_rules.max_action_trope_repeats` (`1` or `2`), and `audio.sfx_policy`:

| `style_id` | Look, layouts, and `sfx_policy` | Cadence and transitions | Best fit |
| :--- | :--- | :--- | :--- |
| `cinema_doc` | Natural cinema grade, viewfinder serif cards, dark topo route map; `minimal_prestige`. | 70-95 BPM; 2.0-5.5s holds, max 2 photos; J/L bridges, smooth fades, sonic postcards. | Cultural journeys, mountain treks, heritage trips. |
| `analog_scrapbook` | Warm kraft canvas, tilted Polaroids (`polaroid_stack`), typewriter stamps; `accented_opt_in`. | 95-115 BPM; 1.5-3.5s holds, max 6 photos; paper wipes and shutter flashes. | City food crawls, friend getaways, photo-heavy trips. |
| `wes_postcard` | Symmetrical pastel frames, Futura Bold Roman-numeral cards; `accented_opt_in`. | 110-130 BPM; 1.2-3.0s cuts, max 4 photos; crisp 0.28s whip-pans. | Rail journeys, hill stations, boutique hotels, architecture. |
| `kinetic_montage` | High-contrast grade, optional 2.39:1 matte, `dynamic_triptych_motion`; `accented_opt_in`. | 120-145 BPM; 0.4-2.4s bursts, cubic speed ramps; 0.28s whip-pans and zoom punches. | 80%-video treks, road trips, festivals, 30s `9:16` teasers. |
| `editorial_bento` | Quiet-luxury linen canvas, borderless `ambient_bento_kinetic`, EXIF pills; `minimal_prestige`. | 80-105 BPM; 2.8-4.8s holds, max 5 photos; smooth architectural fades. | Design and culinary cities, honeymoons, photography trips. |
| `super8_nostalgia` | Warm highlights, lifted blacks, halation, `super8_frame`, date stamp; `minimal_prestige`. | 85-110 BPM; 2.0-3.8s holds; film burns and bell-curve light leaks. | Beach holidays, family reunions, candid kids trips. |
| `sitcom_cast` | Bright daylight tones, asymmetric `cast_intro` cards, blooper stinger; `accented_opt_in`. | 115-135 BPM; 1.1-2.6s montage; flash cuts and preserved laughter. | Family vacations, friend-group holidays, road trips. |

## Phase 0: Preflight and input resolution

1. Run tool discovery per your platform guide (`platform_linux.md` or `platform_macos.md`).
2. Resolve the media source: local folder, file list, Google Drive folder (`gdrive` plugin into `./work/raw_drive/`), or Google Photos shared album (`=d`/`=dv` originals into `./work/raw_gphotos/` plus `./work/album_index.json`).
3. Confirm budget mode: `$0` local-only (deterministic motion, dynamic collages, speed ramps) or Hybrid (adds optional `gemini-omni-1.2-flash` I2V only on user-approved non-human scenic hero stills).

## Phase 1: Deep discovery (1A), 6-lens motifs (1B), and Gate 1

Follow [../trip-deep-discovery/SKILL.md](../trip-deep-discovery/SKILL.md):

1. **Phase 1A**: Run `ingest_trip.py --video-strips` (with optional `--album-index` and `--ocr-signboards`) to build `1800x360` strips, photo sheets, Dual-POV `sync_clusters[]`, and verified signboard altitudes. Run `sync_dual_pov.py` for clink offsets and `transcribe_clips.py` for selective local Whisper dialogue and `audio_hazards[]` (`director_cue`, `scold_or_shout`, `unit_mismatch`).
2. **Parallel triage**: Spawn [media-triage-worker.md](../../agents/media-triage-worker.md) batches (15 to 20 strips each) to capture golden `[in_sec, out_sec]` brackets, `has_human_closeup`, `focal_anchor`, `expression_flags`, and `action_trope` tags.
3. **Phase 1B**: Spawn the 6-lens [motif-scout.md](../../agents/motif-scout.md) swarm (`rituals_toasts`, `callbacks_bookends`, `best_ending`, `cast_pets_cameos`, `video_frame_stills`, `unused_golden_gems`) and merge into `./work/motifs.json`.
4. **Gate 1 artifact** (`UserFacing: true`, `RequestFeedback: true`): Present chapters, unverified dates, shortlisted strips/sheets, Dual-POV pairings, dialogue highlights, motifs, VIP faces, and privacy exclusion prompts. Wait for approval, then persist `locked_by_user`, `excluded_by_user`, brackets, and `excluded_ids`/`excluded_paths`/`forbidden_video_ranges` to `./work/manifest.json` and `./work/gates_state.json`.

## Phase 2: Gate 2 style-pack carousel and optional Gate 2B cinema grades

1. Pick the 4 best-fit Style Packs and render four `1280x720` Style Preview Cards from real hero and portrait media (decoded upright in Rec.709).
2. Present the **Gate 2 artifact** (`UserFacing: true`, `RequestFeedback: true`) with the 4 cards and toggles for `trip_wrapped`, `cast_intro`, `blooper_title`, and a 30s `9:16` teaser.
3. **Optional Gate 2B**: If the user wants custom cinema grading beyond the Style Pack default, run `generate_look_previews.py --grade-variants` per [../trip-modern-craft/SKILL.md](../trip-modern-craft/SKILL.md) to compare 6 controlled-exposure looks (`YMIN < 30`, `YMAX <= 235`). Save selections to `./work/gates_state.json`.

## Phase 3: Harmonic music selection and Gate 3

1. Gather 3 to 4 candidates matching `target_bpm_label` and `music_genre_hint` via [bgm-scout.md](../../agents/bgm-scout.md) or [references/bgm_sources.md](./references/bgm_sources.md).
2. Follow [../trip-music-librosa/SKILL.md](../trip-music-librosa/SKILL.md) and run `../trip-music-librosa/scripts/librosa_music_lab.py analyze` (or its `bgm_analyzer.py analyze` wrapper) in one pass to get BPM, downbeats, `estimated_key`, `camelot_code`, `compatible_camelot_codes`, `vocal_density_curve`, `instrumental_windows`, `sections[]`, and `strong_onsets_sec`. For multi-track cuts, run `find-bridge --render-preview ./work/bgm_bridge_preview.mp3` (and `loop-points` if extending or trimming a track).
3. Present the **Gate 3 BGM picker artifact** (`UserFacing: true`, `RequestFeedback: true`) with auditionable previews and bridge MP3s. No voiceover. Wait for approval.

## Phase 4: EDL v2.0 craft (4A), 6-persona pre-render board (4B), and Gate 4

1. **Phase 4A**: Author `./work/edl.json` per [references/edl_schema.json](./references/edl_schema.json) and [../trip-modern-craft/SKILL.md](../trip-modern-craft/SKILL.md): wave pacing, beat sync, `>=50fps` speed ramps (`<=10-20%` of videos), 5 borderless `dynamic_layout` templates (`ambient_editorial_diptych`, `ambient_bento_kinetic`, `pip_floating_story`, `cinema_split_top_bottom`, `dynamic_triptych_motion`), prestige editorial cards, 4-track J/L audio inside `instrumental_windows`, `sfx_policy` restraint, `max_action_trope_repeats` cap, and zero I2V on `has_human_closeup: true`.
2. **Deterministic lint**: Run `lint_edl.py --edl ./work/edl.json --manifest ./work/manifest.json --beat-map ./work/beat_map.json --gates-state ./work/gates_state.json` and fix every error.
3. **Phase 4B (before Gate 4 and render)**: Follow [../trip-plan-audit/SKILL.md](../trip-plan-audit/SKILL.md). Render 30s BGM stitch MP3s and 3 to 6s clips for every `sonic_postcard`, `blooper`, and closing shot, then spawn all 6 pre-render `plan-*.md` personas in parallel. Resolve every `REVISE` diff and re-lint.
4. **Gate 4 artifact** (`UserFacing: true`, `RequestFeedback: true`): Present the audited shot plan, motif payoffs, and exact cost cap (`$0` in local mode). Wait for approval.

## Phase 5: Cached render, telemetry QA, and 4-persona sign-off

1. Render the master MP4 per your platform guide (`render_trip.py` with `--workers`, `--reuse-cache`, optional `--stop-after-seg N`, `2560px` photo proxies, and compiled 3D LUTs; or macOS JXA batches).
2. Run `--extract-qa --edl` and follow [../trip-plan-audit/SKILL.md](../trip-plan-audit/SKILL.md) to inspect 100% of QA sheets, collages, transitions, `qa_metrics.json` (`flagged_count == 0`, `drift_flag != true`, `audio_sample_rate_hz == 48000`, `integrated_lufs`, `true_peak_dbtp`, `end_frame_luma`, `audio_flags`), and every `<=60s` chunk via `view_file`.
3. Spawn all 4 post-render review personas (`review-director`, `review-cinematographer`, `review-family-member`, `review-audio-director`) in parallel. Resolve all `REVISE` notes, re-render with `--reuse-cache`, and write the structured JSON `./work/qa_passed.flag` only when all four verdicts equal `"PASS"`.
