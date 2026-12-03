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

Use [librosa](https://github.com/librosa/librosa) (Python library for music and audio analysis; docs at [librosa.org/doc/latest](https://librosa.org/doc/latest/)) alongside [bgm_analyzer.py](../trip-cinema/scripts/bgm_analyzer.py) so cuts, chapter cards, speed ramps, multi-track bridges, and `sonic_postcard` dialogue align with the actual musical structure of the score.

Read [references/librosa_reference.md](./references/librosa_reference.md) whenever you need exact v0.10/v0.11 function signatures, schema mappings, or custom Python recipes.

## Prerequisites and graceful fallback

Check whether `librosa` is installed during Phase 0:

```bash
python3 ../trip-cinema/scripts/preflight.py
```

Look at `capabilities.librosa_ready`. If it is `false`, install `librosa` and `soundfile` (for fast WAV/FLAC/OGG/MP3 decoding without legacy `audioread`):

```bash
pip install librosa soundfile
```

If you cannot install `librosa` on the host, fall back to `../trip-cinema/scripts/bgm_analyzer.py analyze`, which drops down automatically from `librosa` to `numpy-fft` and pure-Python Goertzel chroma plus FFmpeg bandpass RMS.

## Six music workflows in Trip Cinema Studio

Store every JSON output and derived audio preview inside `./work/`. Never modify raw trip clips or user-supplied original audio files.

### 1. Percussive beat, tempo curve, and downbeat tracking (Gate 3 and Phase 4A)

Ambient travel tracks often hide drums under lush guitars or synth pads. Run Harmonic-Percussive Source Separation (`librosa.effects.hpss`) first, then track beats on the percussive stem (`librosa.beat.beat_track` or `librosa.beat.plp` for drifting live acoustic tempos). Use the resulting `beats_sec` and `downbeats_sec` in `./work/beat_map.json` to lock major cuts and chapter cards to bar boundaries.

### 2. Song structure and phrase boundaries (`structure`)

Split candidate tracks into intro, travel verse, vocal/dialogue pocket, climax drop, and outro sections using beat-synchronized `chroma_cens` + MFCCs and `librosa.segment.agglomerative`:

```bash
python3 scripts/librosa_music_lab.py structure \
  --input ./work/bgm_candidates/<track.mp3> \
  --sections 6 \
  --out ./work/music_structure.json
```

Use `./work/music_structure.json` during Phase 4A to place `chapter_title` and `route_map` cards on real phrase starts, drop `kinetic_montage` bursts onto `climax_drop` sections, and land end credits on `outro_resolve` instead of fading mid-bar.

### 3. Harmonic key, Camelot matching, and vocal-free speech pockets

`bgm_analyzer.py analyze` uses `librosa.feature.chroma_cqt` against Krumhansl-Schmuckler major/minor profiles to emit `estimated_key`, `camelot_code`, and `compatible_camelot_codes`, plus `vocal_density_curve` and `instrumental_windows`.

When a track has dense midrange instrumentation and you need cleaner speech-pocket detection for `sonic_postcard` shots, separate repeating accompaniment from foreground vocals with `librosa.decompose.nn_filter` (see [references/librosa_reference.md](./references/librosa_reference.md)). Place spoken dialogue and laughter inside `instrumental_windows` with `-13` to `-15 dB` ducking so lyrics never fight voices.

### 4. Multi-track harmonic and beat-aligned bridge finder (`find-bridge`)

Before rendering a 30s bridge preview across two tracks, score every candidate bar-aligned `(cut_a, start_b)` join using Camelot compatibility, BPM ratio, and beat-synced `chroma_cens` `librosa.segment.cross_similarity`:

```bash
python3 scripts/librosa_music_lab.py find-bridge \
  --track-a ./work/bgm_candidates/<track_a.mp3> \
  --track-b ./work/bgm_candidates/<track_b.mp3> \
  --min-cut-a 30 \
  --max-start-b 60 \
  --crossfade 3.0 \
  --out ./work/bridge_candidates.json
```

Take the top candidate's `(cut_a_sec, start_b_sec)` and render an auditionable 48 kHz bridge MP3 with `bgm_analyzer.py stitch-preview` (then listen via `view_file` at Gate 3 and Phase 4B):

```bash
python3 ../trip-cinema/scripts/bgm_analyzer.py stitch-preview \
  --track-a ./work/bgm_candidates/<track_a.mp3> \
  --track-b ./work/bgm_candidates/<track_b.mp3> \
  --cut-a <cut_a_sec> --start-b <start_b_sec> \
  --out ./work/bgm_bridge_preview.mp3
```

### 5. Exact onsets and energy drops for speed ramps and whip-pans

`librosa_music_lab.py structure` emits `strong_onsets_sec` (from `librosa.onset.onset_detect(..., backtrack=True)` on `y_perc`) and `energy_drops_sec` (sharp RMS rises). Align `kinetic_montage` / `wes_postcard` speed-ramp apexes and `0.28s` `whip_pan_*` transitions to these timestamps, while still obeying the active Style Pack's `audio.sfx_policy` (`minimal_prestige` blocks slideshow SFX).

### 6. Musical loop extension or ending-cadence trim (`loop-points`)

When a track is shorter than the film or too long for a 30s `9:16` teaser, find beat-aligned self-similar splice points using `librosa.segment.recurrence_matrix` on beat-synced `chroma_cens`:

```bash
python3 scripts/librosa_music_lab.py loop-points \
  --input ./work/bgm_candidates/<track.mp3> \
  --target-duration 150 \
  --out ./work/loop_plan.json
```

- **Extend** (`target > track_duration`): repeats a harmonically matching internal loop section so the score reaches `target_duration` and still lands on the real ending cadence.
- **Shorten** (`target < track_duration`): jumps cleanly from an early bar to a matching late bar so a 90s film or 30s teaser ends on the song's natural resolve rather than an abrupt fade-out.

## Guardrails

- **Protect raw files**: Read input audio read-only; write all JSON reports and derived audio into `./work/`.
- **Keep time/pitch nudges subtle**: If you match tempo or key between two tracks with `librosa.effects.time_stretch` or `librosa.effects.pitch_shift`, stay within `rate` `0.94` to `1.06` (`+/-6%`) and `n_steps` `-1` to `+1` semitone to avoid metallic phase-vocoder artifacts. Prefer choosing Camelot-compatible tracks first.
- **Separate analysis rate from delivery rate**: Analyze in mono at `sr=22050` (`float32`) for fast 2-vCPU runtime, then execute final audio edits and mastering with FFmpeg at `48 kHz` stereo (`-14 LUFS`, `LRA=9`, `TP=-1.2`).
- **Audition every edit**: Listen to every rendered bridge or loop splice via `view_file` before Gate 3 approval and Phase 4B sign-off.
