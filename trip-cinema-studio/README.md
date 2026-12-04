# Trip Cinema Studio (v0.3.1)

An Antigravity plugin that turns a local folder, explicit file list, Google Drive folder, or Google Photos shared album of raw trip photos and **80%-video 4K clips** into a standalone **16:9 horizontal cinematic MP4** (or optional **9:16 vertical teaser**, `-14 LUFS`, `LRA=9`, `48 kHz`, `TP=-1.2`, no voiceover).

## What changed in v0.3.1

- **Unified `trip-music-librosa` sub-skill ([librosa](https://github.com/librosa/librosa))**: Consolidates all Gate 3 music analysis, Camelot key matching, vocal-free speech pockets, phrase segmentation, `cross_similarity` bridge finding, 30s `stitch-preview` rendering, `recurrence_matrix` loop planning, and `catalog` into a single-pass CLI ([librosa_music_lab.py](./skills/trip-music-librosa/scripts/librosa_music_lab.py)) documented in [trip-music-librosa](./skills/trip-music-librosa/SKILL.md) and [librosa_reference.md](./skills/trip-music-librosa/references/librosa_reference.md). Shrinks `bgm_analyzer.py` to a thin compatibility wrapper (~37 lines) and removes duplicated Gate 3 bridge instructions from `trip-modern-craft`.

## What changed in v0.3.0

- **Four progressive-disclosure sub-skills**: `skills/trip-cinema/SKILL.md` routes agents by phase to [trip-deep-discovery](./skills/trip-deep-discovery/SKILL.md) (Phase 1A/1B), [trip-modern-craft](./skills/trip-modern-craft/SKILL.md) (Gate 2B, Gate 3 bridges, Phase 4A collages), [trip-music-librosa](./skills/trip-music-librosa/SKILL.md) (Gate 3/Phase 4A/4B `librosa` music structure, onsets, bridges, and loops), and [trip-plan-audit](./skills/trip-plan-audit/SKILL.md) (Phase 4B pre-render board and Phase 5 QA) alongside the Linux and macOS platform guides.
- **Phase 1A deep discovery and Phase 1B 6-lens motif scouting**: `ingest_trip.py` adds Dual-POV `sync_clusters[]` (`<=20s` cross-camera or `<=90s` retake/upgrade), `--album-index` date reconciliation, and optional `--ocr-signboards` (`signboard_text`, `verified_altitude_m`). `sync_dual_pov.py` cross-correlates 8 kHz audio envelopes (`sync_offset_sec`, `peak_clink_sec`), `transcribe_clips.py` runs selective local Whisper (with `view_file` fallback) to capture `dialogue_segments[]` and `audio_hazards[]`, and 6 parallel [motif-scout.md](./agents/motif-scout.md) workers mine rituals, bookends, warm endings, cast/pet cameos, extracted 4K stills, and overlooked gems into `./work/motifs.json`.
- **Modern borderless craft and Gate 2B cinema grades**: `dynamic_collages.py` renders 5 borderless living-bokeh templates (`ambient_editorial_diptych`, `ambient_bento_kinetic`, `pip_floating_story`, `cinema_split_top_bottom`, `dynamic_triptych_motion`). `generate_look_previews.py --grade-variants` offers 6 controlled-exposure looks (`YMIN < 30`, `YMAX <= 235`), and `render_trip.py` upgrades editorial cards with viewfinder brackets, eyebrow pills, asymmetric split cast cards, dark topo elevation maps, translucent Trip Wrapped glass tiles, dusk end credits, and an optional prismatic opening ident.
- **Camelot harmonic BGM bridges and `sfx_policy` restraint**: `bgm_analyzer.py analyze` adds `estimated_key`, `camelot_code`, `compatible_camelot_codes`, `vocal_density_curve`, and `instrumental_windows`, while `bgm_analyzer.py stitch-preview` renders 30s 48 kHz MP3 bridge auditions. Style Packs enforce `audio.sfx_policy` (`minimal_prestige` vs. `accented_opt_in`) and `pacing_rules.max_action_trope_repeats`.
- **Phase 4B 6-persona pre-render plan review board**: Before Gate 4 and rendering (`~60-90s`, `$0` render cost), 6 specialized personas (`plan-storyteller`, `plan-music-director`, `plan-continuity-checker`, `plan-portrait-guardian`, `plan-motion-designer`, `plan-dialogue-auditor`) audit story arcs, 30s BGM bridges, chronology, portrait expressions, collage geometry, and 3 to 6s dialogue/closing clips.
- **Fast 2-vCPU rendering and 4-persona post-render QA**: `render_trip.py` replaces stippled dissolves with smooth `fade`, uses bell-curve `light_leak` and `0.28s` `whip_pan_*`, caches `2560px` photo proxies and compiled 16-bit `33^3` `.cube` 3D LUTs, supports `--stop-after-seg N` resumable `.sha256` segments, and runs fast parallel `--extract-qa --edl` emitting `end_frame_luma`, `48 kHz`, LUFS/TP/LRA, and `audio_flags` into `qa_metrics.json`. Adding [review-audio-director.md](./agents/review-audio-director.md) completes the 4-persona JSON `qa_passed.flag` checked by `hooks/qa_stop_guard.sh`.

## Production workflow (v0.3.0)

```mermaid
flowchart TD
    P0["Phase 0: Preflight and input resolution"] --> P1A["Phase 1A: Video strips, Dual-POV sync, Whisper, OCR, Triage"]
    P1A --> P1B["Phase 1B: 6-Lens Motif Scout swarm -> motifs.json"]
    P1B --> G1["Gate 1: Approve chapters, motifs, VIPs, privacy bans"]
    G1 --> G2["Gate 2: 4-Card Style Pack carousel (+ optional Gate 2B 6 cinema grades)"]
    G2 --> G3["Gate 3: Camelot harmonic BGM + 30s stitch-preview bridges"]
    G3 --> P4A["Phase 4A: EDL v2.0 + dynamic collages + lint_edl.py"]
    P4A --> P4B["Phase 4B: 6-Persona Pre-Render Plan Review Board ($0 render cost)"]
    P4B --> G4["Gate 4: Audited storyboard and cost cap approval"]
    G4 --> P5["Phase 5: Cached 3D LUT render + telemetry QA + 4-Persona Sign-Off"]
    P5 --> FLAG["Structured JSON qa_passed.flag -> Final 16:9 MP4 delivery"]
```

## Core capabilities

- **7 Declarative Style Packs (`styles/*.json`)**: `cinema_doc`, `analog_scrapbook`, `wes_postcard`, `kinetic_montage`, `editorial_bento`, `super8_nostalgia`, and `sitcom_cast`.
- **Safety and authenticity**: Read-only raw media (`hooks/raw_media_guard.sh`), zero generative I2V on `has_human_closeup: true`, verified EXIF and OCR signboard stats only, deterministic Gate 1 privacy bans (`excluded_ids`, `excluded_paths`, `forbidden_video_ranges`), and portrait expression hygiene (`expression_flags`).
- **Two execution stacks**: Linux/cross-platform Python + FFmpeg ([platform_linux.md](./skills/trip-cinema/references/platform_linux.md)) and zero-dependency Apple-signed macOS JXA ([platform_macos.md](./skills/trip-cinema/references/platform_macos.md)).

## Installation

Install directly from GitHub with the Antigravity CLI:

```bash
agy plugin install https://github.com/nikeshthapa255/Video-creator-skills
```

Or install from a local clone:

```bash
agy plugin install ./trip-cinema-studio
```

## Prerequisites

- **Linux / cross-platform stack**: `python3`, `ffmpeg` and `ffprobe` (`zscale`/`tonemap`, optional `vidstab`), Pillow, `exiftool`, optional `librosa` + `soundfile` (for `trip-music-librosa` beat/phrase/bridge/loop analysis), optional `faster-whisper` or `whisper` (for local dialogue transcription), and optional `node`/`npx` (for Remotion cards).
- **macOS native stack**: Apple-signed `osascript -l JavaScript` (`AVFoundation`, `CoreImage`, `Vision`, `AppKit`, `/usr/bin/afconvert`), optionally paired with Python 3 for linting and enrichment.
- **Optional plugins**: `gdrive` (Google Drive download/upload) and `gemini-api` (`lyria-3.5` BGM previews and approved non-human scenic I2V).

Run preflight discovery at any time:

```bash
python3 skills/trip-cinema/scripts/preflight.py
```

## Architecture

```text
trip-cinema-studio/
├── plugin.json                         # v0.3.0 plugin manifest
├── hooks.json
├── hooks/
│   ├── raw_media_guard.sh              # PreToolUse: protects raw media from writes
│   └── qa_stop_guard.sh                # Stop: verifies 4-persona JSON qa_passed.flag + qa_metrics.json
├── rules/
│   └── AGENTS.md                       # Always-on safety, 4-gate HITL, Phase 4B, and QA rules
├── agents/                             # 16 specialist and review personas
│   ├── trip-ingestor.md                # Phase 1A/1B ingestion, Dual-POV sync, Whisper, OCR
│   ├── media-triage-worker.md          # Parallel strip triage, expression_flags, action_trope
│   ├── motif-scout.md                  # Phase 1B 6-lens discovery worker
│   ├── bgm-scout.md                    # Gate 3 Camelot BGM scouting and 30s bridge previews
│   ├── trip-director.md                # Gate 2/2B, Gate 3, Phase 4A EDL v2.0, Phase 4B lead
│   ├── plan-storyteller.md             # Phase 4B: story arc, motifs, climax, warm ending
│   ├── plan-music-director.md          # Phase 4B: Camelot codes, vocals, sfx_policy, bridge MP3s
│   ├── plan-continuity-checker.md      # Phase 4B: chronology, OCR altitudes, wardrobe, subtitles
│   ├── plan-portrait-guardian.md       # Phase 4B: expressions, EXIF cast cards, head-turn cap
│   ├── plan-motion-designer.md         # Phase 4B: borderless collages, PiP, Dual-POV clink sync
│   ├── plan-dialogue-auditor.md        # Phase 4B: listens to 3-6s dialogue, blooper, ending clips
│   ├── trip-qa-critic.md               # Phase 5: visual sheets, qa_metrics.json, JSON flag
│   ├── review-director.md              # Phase 5: story arc, motif payoffs, pacing, zero SFX
│   ├── review-cinematographer.md       # Phase 5: 3D LUTs, HDR, dynamic collages, light leaks
│   ├── review-family-member.md         # Phase 5: privacy bans, portrait dignity, cameo purity
│   └── review-audio-director.md        # Phase 5: <=60s audio listening, bridges, 48 kHz / -14 LUFS
└── skills/                             # 5 progressive-disclosure skills
    ├── trip-cinema/
    │   ├── SKILL.md                    # Main v0.3.1 runbook with routing table
    │   ├── styles/                     # style_schema.json + 7 Style Packs (sfx_policy, trope caps)
    │   ├── scripts/                    # ingest_trip.py, sync_dual_pov.py, transcribe_clips.py,
    │   │   │                           # bgm_analyzer.py, generate_look_previews.py,
    │   │   │                           # dynamic_collages.py, lint_edl.py, render_trip.py, preflight.py
    │   │   └── macos_native/           # Zero-dependency macOS JXA engine + lib/*.js
    │   ├── remotion_template/          # Style-aware ChapterTitle, TripRouteMap, TripWrappedCard
    │   └── references/                 # platform_linux.md, platform_macos.md, edl_schema.json,
    │                                   # ffmpeg_recipes.md, remotion_templates.md, bgm_sources.md
    ├── trip-deep-discovery/
    │   └── SKILL.md                    # Sub-skill #1: Phase 1A + Phase 1B deep discovery runbook
    ├── trip-modern-craft/
    │   └── SKILL.md                    # Sub-skill #2: Dynamic collages, cards, Gate 2B, sfx_policy
    ├── trip-music-librosa/
    │   ├── SKILL.md                    # Sub-skill #3: Unified librosa music, bridges, and loops
    │   ├── references/
    │   │   └── librosa_reference.md    # Upstream librosa v0.10/v0.11+ API & artifact reference
    │   └── scripts/
    │       └── librosa_music_lab.py    # Single music CLI: analyze, find-bridge, stitch-preview, loop-points, catalog
    └── trip-plan-audit/
        └── SKILL.md                    # Sub-skill #4: Phase 4B 6-persona board + Phase 5 4-persona QA
```
