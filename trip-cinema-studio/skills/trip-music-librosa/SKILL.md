---
name: trip-music-librosa
description: >-
  Analyze and interact with background music in Trip Cinema Studio using librosa
  (https://github.com/librosa/librosa). Use during Gate 3, Phase 4A, Phase 4B,
  and Phase 5 to separate percussive beat grids, segment song phrases, find
  vocal-free speech pockets for sonic postcards, rank harmonically compatible
  multi-track bridge points, locate percussion onsets for speed ramps, and plan
  beat-aligned musical loops or ending splices.
---

# Trip music intelligence with librosa

Use [librosa](https://github.com/librosa/librosa) (Python library for music and audio analysis; docs at [librosa.org/doc/latest](https://librosa.org/doc/latest/)) through the unified CLI [scripts/librosa_music_lab.py](./scripts/librosa_music_lab.py) so cuts, chapter cards, speed ramps, multi-track bridges, and `sonic_postcard` dialogue align with the actual musical structure of the score.

`../trip-cinema/scripts/bgm_analyzer.py` is a thin compatibility wrapper that delegates directly to `scripts/librosa_music_lab.py`, so both paths run the exact same single-pass engine.

Read [references/librosa_reference.md](./references/librosa_reference.md) whenever you need exact v0.10/v0.11 function signatures, schema mappings, or custom Python recipes.

## Prerequisites and graceful fallback

Check whether `librosa` and `soundfile` are installed during Phase 0:

```bash
python3 ../trip-cinema/scripts/preflight.py
```

Look at `capabilities.librosa_ready`. If it is `false`, install `librosa` and `soundfile` (for fast WAV/FLAC/OGG/MP3 decoding without legacy `audioread`):

```bash
pip install librosa soundfile
```

If you cannot install `librosa` on the host, `librosa_music_lab.py analyze` (and `bgm_analyzer.py analyze`) falls back to an FFmpeg duration + 300-3400 Hz vocal-window estimator and prints a clear warning.

## Unified music workflows in Trip Cinema Studio

Store every JSON output and derived audio preview inside `./work/`. Never modify raw trip clips or user-supplied original audio files.

### 1. Single-pass beat, Camelot key, vocal pockets, onsets, and phrase structure (`analyze`)

One pass loads the track once, runs Harmonic-Percussive Source Separation (`librosa.effects.hpss`), tracks beats on the percussive stem (`librosa.beat.beat_track`), estimates Camelot key (`chroma_cqt` + Krumhansl-Schmuckler), maps 2s `vocal_density_curve` + `instrumental_windows`, segments song phrases (`agglomerative` on beat-synced `chroma_cens` + MFCCs), and flags `energy_drops_sec` and `strong_onsets_sec` (`onset_detect(backtrack=True)`):

```bash
python3 scripts/librosa_music_lab.py analyze \
  --input ./work/bgm_candidates/<track.mp3> \
  --sections 6 \
  --output ./work/beat_map.json
```

Use `./work/beat_map.json` during Gate 3 and Phase 4A to:
- Lock `chapter_title` and `route_map` cards to `downbeats_sec` and `sections[]` phrase starts (`intro`, `verse_or_travel`, `dialogue_pocket`, `climax_drop`, `outro_resolve`).
- Place `sonic_postcard` speech and laughter inside `instrumental_windows` with `-13` to `-15 dB` ducking (for dense midrange tracks, refine with `librosa.decompose.nn_filter` per [references/librosa_reference.md](./references/librosa_reference.md)).
- Align `kinetic_montage` / `wes_postcard` speed-ramp apexes and `0.28s` `whip_pan_*` cuts to `strong_onsets_sec` and `energy_drops_sec` (while honoring Style Pack `audio.sfx_policy`).

### 2. Multi-track harmonic bridge finder and 30s audition (`find-bridge` + `stitch-preview`)

Score every candidate bar-aligned `(cut_a, start_b)` join using Camelot compatibility, BPM ratio, and dense beat-synced `chroma_cens` `librosa.segment.cross_similarity`, and optionally render the top 30s 48 kHz MP3 preview in the same command:

```bash
python3 scripts/librosa_music_lab.py find-bridge \
  --track-a ./work/bgm_candidates/<track_a.mp3> \
  --track-b ./work/bgm_candidates/<track_b.mp3> \
  --min-cut-a 30 \
  --max-start-b 60 \
  --crossfade 3.0 \
  --render-preview ./work/bgm_bridge_preview.mp3 \
  --out ./work/bridge_candidates.json
```

To audition an alternate `(cut_a, start_b)` timestamp directly via FFmpeg:

```bash
python3 scripts/librosa_music_lab.py stitch-preview \
  --track-a ./work/bgm_candidates/<track_a.mp3> \
  --track-b ./work/bgm_candidates/<track_b.mp3> \
  --cut-a <cut_a_sec> --start-b <start_b_sec> \
  --out ./work/bgm_bridge_preview.mp3
```

Listen to every rendered preview via `view_file` at Gate 3 and Phase 4B.

### 3. Musical loop extension or ending-cadence trim (`loop-points`)

When a track is shorter than the film or too long for a 30s `9:16` teaser, find beat-aligned self-similar splice points using `librosa.segment.recurrence_matrix` on beat-synced `chroma_cens`:

```bash
python3 scripts/librosa_music_lab.py loop-points \
  --input ./work/bgm_candidates/<track.mp3> \
  --target-duration 150 \
  --out ./work/loop_plan.json
```

- **Extend** (`target > track_duration`): repeats a harmonically matching internal loop section so the score reaches `target_duration` and still lands on the real ending cadence.
- **Shorten** (`target < track_duration`): jumps from an early bar to a matching late bar so a 90s film or 30s teaser ends on the song's natural resolve rather than an abrupt fade-out.

### 4. CC0 and Lyria 3.5 starter catalog (`catalog`)

```bash
python3 scripts/librosa_music_lab.py catalog
```

## Guardrails

- **Protect raw files**: Read input audio read-only; write all JSON reports and derived audio into `./work/`.
- **Keep time/pitch nudges subtle**: If you match tempo or key between two tracks with `librosa.effects.time_stretch` or `librosa.effects.pitch_shift`, stay within `rate` `0.94` to `1.06` (`+/-6%`) and `n_steps` `-1` to `+1` semitone to avoid metallic phase-vocoder artifacts. Prefer choosing Camelot-compatible tracks first.
- **Separate analysis rate from delivery rate**: Analyze in mono at `sr=22050` (`float32`) for fast 2-vCPU runtime, then execute final audio edits and mastering with FFmpeg at `48 kHz` stereo (`-14 LUFS`, `LRA=9`, `TP=-1.2`).
- **Audition every edit**: Listen to every rendered bridge or loop splice via `view_file` before Gate 3 approval and Phase 4B sign-off.
