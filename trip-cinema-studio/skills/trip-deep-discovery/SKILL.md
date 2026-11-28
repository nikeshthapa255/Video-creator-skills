---
name: trip-deep-discovery
description: Run Phase 1A and Phase 1B deep discovery for Trip Cinema Studio, including Dual-POV clustering, audio clink cross-correlation, selective local Whisper transcription and hazard detection, signboard OCR, portrait hygiene tagging, and the 6-lens Motif Scout swarm.
---

# Trip deep discovery (Phase 1A and Phase 1B)

Run this sub-skill after Phase 0 input resolution to turn raw trip media into `./work/manifest.json`, `./work/dialogue_index.json`, `./work/dual_pov_sync.json`, `./work/motifs.json`, and `./work/video_stills/` before Gate 1. Never alter raw media or upload raw 4K clips to a VLM.

## Phase 1A: Deterministic ingestion and enrichment

1. **Generate video timeline strips, Dual-POV clusters, and signboard OCR**:
   ```bash
   python3 ../trip-cinema/scripts/ingest_trip.py \
     --input-dir <path> \
     --work-dir ./work \
     --video-strips \
     --album-index ./work/album_index.json \
     --ocr-signboards
   ```
   Omit `--album-index` for local or Drive folders. Use `--file-list <paths.txt>` instead of `--input-dir` when given explicit files.
   - **Dual-POV clustering**: `ingest_trip.py` tags overlapping clips with `sync_cluster` (`<=20s` across different cameras or contributors, or `<=90s` for retakes and higher-resolution upgrades) and writes top-level `sync_clusters[]` in `./work/manifest.json`.
   - **Signboard OCR**: `--ocr-signboards` extracts `signboard_text` and `verified_altitude_m` from trailhead, pass, and landmark frames so route maps and chapter subtitles use verified numbers.

2. **Cross-correlate Dual-POV audio pairs**:
   ```bash
   python3 ../trip-cinema/scripts/sync_dual_pov.py \
     --manifest ./work/manifest.json \
     --out ./work/dual_pov_sync.json
   ```
   To inspect a single candidate pair manually, run `sync_dual_pov.py --clip-a <clip_a> --clip-b <clip_b>`. The script compares 8 kHz mono audio envelopes and records `sync_offset_sec` and `peak_clink_sec` for synchronized `cinema_split_top_bottom` shots in Phase 4A.

3. **Harvest spoken dialogue and audio hazards**:
   ```bash
   python3 ../trip-cinema/scripts/transcribe_clips.py \
     --manifest ./work/manifest.json \
     --out ./work/manifest.json \
     --index-out ./work/dialogue_index.json
   ```
   This runs local `faster-whisper` or `whisper` only on clips classified as `speech_laughter`, saving `dialogue_segments[]` and `audio_hazards[]`:
   - `director_cue`: off-camera prompts such as "Start.", "Go now", or "Smile".
   - `scold_or_shout`: sharp yells or scolding that clash with warm pacing.
   - `unit_mismatch`: spoken unit errors (for example, saying "feet" while the verified signboard reads meters).
   - **Graceful fallback**: if local Whisper is unavailable, `transcribe_clips.py` writes a prioritized list of candidate `speech_laughter` clips in `./work/dialogue_index.json`. Audition the top candidates directly with `view_file` before Gate 1 or Phase 4B.

4. **Run parallel strip triage with portrait hygiene and trope tags**:
   Spawn parallel workers using [media-triage-worker.md](../../agents/media-triage-worker.md) (15 to 20 strips or 3 to 5 photo contact sheets per worker). Alongside golden `[in_sec, out_sec]` brackets, `[60fps SLOW-MO]`, `[SONIC POSTCARD]`, `[SHAKE]`, `[WIND]`, `has_human_closeup`, `focal_anchor`, and `blooper` flags, every worker must record:
   - `expression_flags`: `eyes_closed`, `half_blink`, `tongue_out`, or `unflattering_bg` on human close-ups so weak portrait frames stay out of hero shots and cast cards.
   - `action_trope`: repeated camera moves such as `head_turn_reveal` so the editor respects `pacing_rules.max_action_trope_repeats` (`1` or `2`).

## Phase 1B: 6-lens Motif Scout swarm

Once Phase 1A finishes, spawn 6 parallel workers using [motif-scout.md](../../agents/motif-scout.md), assigning one dedicated lens to each worker:

| Lens ID | What the worker mines | Primary output |
| :--- | :--- | :--- |
| `rituals_toasts` | Recurring food stops, chai/coffee pours, cheers clinks, and repeated group habits. | Ranked ritual thread plus Dual-POV clink pairs. |
| `callbacks_bookends` | Matching compositions, recurring landmarks, or start-to-end mirror shots across days. | Bookend pairs and callback payoff arcs. |
| `best_ending` | Warm closing shots audited by listening to candidate audio via `view_file`. | Top 3 closing clips free of shouting or abrupt farewells. |
| `cast_pets_cameos` | Clean solo and companion moments for every traveler, elder, child, and trip pet. | Subject-pure cast and cameo shortlist with `focal_anchor`. |
| `video_frame_stills` | Sharp frames pulled from 4K video clips when no clean still photo exists. | Saved PNG/JPG frames under `./work/video_stills/`. |
| `unused_golden_gems` | Delta pass over remaining strips and photo sheets missed during triage. | Overlooked hero or detail candidates to recover before Gate 1. |

Merge the 6 reports into `./work/motifs.json` before assembling the Gate 1 artifact.

## Handoff to Gate 1

Present the Gate 1 artifact (`UserFacing: true`, `RequestFeedback: true`) containing chapters, unverified dates, shortlisted strips and photo sheets, Dual-POV pairings, dialogue highlights, discovered motifs, VIP faces, borderline rejects, and privacy exclusion prompts. After user approval, write `locked_by_user: true`, `excluded_by_user: true`, brackets, and VIP notes into `./work/manifest.json`, and write `excluded_ids`, `excluded_paths`, and `forbidden_video_ranges` into `./work/gates_state.json`.
