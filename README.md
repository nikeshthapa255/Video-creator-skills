# Video-creator-skills

Antigravity skills and plugins for video production:

- **`viral-animated-shorts/` (v4.3):** End-to-end animated Shorts (`30-55s`, `9:16`) and long-form multi-act animated episodes (`3-15+ min`, `9:16` vertical micro-dramas or `16:9` horizontal YouTube commentary and stories) from Stage 0 likeness checks to `-14 LUFS` (`TP <= -1.0 dBTP`, `+faststart`, BT.709) mastered delivery in minimal `<slug>/` folders.
- **`trip-cinema-studio/` (Antigravity Plugin, v0.3.1):** Turns local folders, file lists, Google Drive folders, or Google Photos shared albums of raw trip photos and 80%-video 4K clips into a `16:9` cinematic travel film (or `9:16` teaser, `-14 LUFS`, `48 kHz`) using a main runbook plus four focused sub-skills (`trip-deep-discovery`, `trip-modern-craft`, `trip-music-librosa`, `trip-plan-audit`), 16 specialized agents (6-lens Motif Scouts, 6-persona pre-render Plan Review Board, 4-persona post-render QA), 5 borderless dynamic collage templates, librosa beat/phrase/Camelot/bridge music intelligence, and cached 2-vCPU rendering.
- **`clear-natural-english/`:** Keeps narration, YouTube metadata, and docs plain and free of AI filler.

## Modes and use cases

`viral-animated-shorts/` separates three orthogonal settings inside `shot_plan.json` so you can combine any format with any render engine and art style:

1. **Video format (`video_format` + `aspect_ratio`):** Short (`9:16`), Long-Form Vertical Micro-Drama (`9:16`), or Long-Form YouTube Episode (`16:9`).
2. **Production mode (`production_mode`):** **Mode B (`keyframe_motion`)**, **Mode A (`omni_video`)**, or **Hybrid (`hybrid`)**.
3. **Art style (`mode`):** `2d_stickman_in_3d` for fast commentary and comedy, or `stylized_3d` for cinema and drama.

### Video formats and use cases

| Format (`video_format` + `aspect_ratio`) | Best use cases | Runtime and shot budget | Pacing, hooks, and audio | Captions and ending | Packaging deliverables |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Short-Form (`short`, `9:16`)** | Daily breaking news, tech commentary, comedy skits, channel discovery (YouTube Shorts, Reels, TikTok) | `30-55s` (`95-115` words, `10-14` shots, hard cap `59.0s`) | Cold open at `0:00`, motion in `0-0.5s`, `<= 3.5s` avg shot; single voice (`+10%` default rate, `--trim-silence`), retrieved or procedural BGM | Burned-in kinetic `86px` (`<= 18` chars, `MarginV=420`, `+/-2.5 deg` tilt); `replay_loop` (`loop_bridge` + dual-anchor Shot 1) | `<slug>/` folder: `<slug>-short.mp4`, `< 2 MB` `9:16` `thumbnail.png`, linted `packaging.md` |
| **Long-Form Vertical Micro-Drama (`long_form`, `9:16`)** | Serialized binge dramas (palace/thriller/romance episodes for TikTok Series, Reels, Shorts feeds) | `3-8 min` (`4-5` Acts, `750-1,100` words, `80-120` shots) | Cold open at `0:00` + re-hook every `25-45s`, `~3.2-3.6s` avg shot; multi-voice `voice_cast` (`+13%..+18%`), Act-aware BGM (`palace_drama` / `epic_story`) | Speaker-accented kinetic or `clean_subtitle` (`9:16`); serialized `cliffhanger` (`dual_anchor_loop: false`) | `<slug>/` folder + `README_series_bible.md` (Ep 2+ continuity), `chapters.txt` |
| **Long-Form YouTube Episode (`long_form`, `16:9`)** | High-RPM AdSense commentary, daily news briefings, animated documentaries, deep-dive explainers | `3-15+ min` (`3-6` Chapters; `140-170 WPM` commentary, monologue `<= 15s`) | `0-5s` title/thumbnail payoff, `pre_audit_lint.py` + Stage 1.5 LGTM gate, Anchor vs. Skeptic dual hosts (`+11%..+14%`, `--trim-silence` `< 18%` pause share), `--chapters-moods` BGM, Tech/UI SFX | **Soft `captions.srt` CC recommended** (`caption_style: "none"`), or static `clean_subtitle` (`62px`, `MarginV=116`, `max_chars=36`, `tilt=0`); zero-zoompan `tpad` `static_hold` charts/End-Screen | `<slug>/` folder: `<slug>-episode.mp4`, `< 2 MB` `16:9` `thumbnail.png`, front-loaded `packaging.md`, `episode_context.md`, `chapters.txt` |

### Production modes (`production_mode`) and prerequisites

| Production mode | How it renders shots | Prerequisites and API keys | Relative cost and speed | Audio and timing control | Best fit |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Mode B: `keyframe_motion`** *(Default)* | Generates `9:16` or `16:9` keyframes from locked 3-panel turnaround/state/location sheets, then animates each still with 2x-supersampled FFmpeg camera presets (`animate_shot_v2.py`) | **Zero paid video API keys.** Requires `ffmpeg`, `ffprobe`, `python3`, Pillow (`PIL`), `edge-tts` (or own VO WAV), image generator (`image-generator` subagent or `gemini-api image`); `numpy` optional (faster BGM/SFX) | Lowest cost; fast and parallelizable across Acts (`--act`, `--workers`) | Exact audio-first frame lock (`<= 1` frame drift across 5+ min); full multi-voice `voice_cast` | Daily Shorts, 3-15 min explainers, and 90+ shot serialized dramas on a budget |
| **Mode A: `omni_video`** | Generates fluid character animation directly with Gemini Omni 1.2 Flash (`360p` draft -> QA & in-place edits -> `1080p` final) | `ffmpeg`, `ffprobe`, `python3`, Pillow (`PIL`), **`GEMINI_API_KEY`** + `gemini-api` CLI (or `google-genai` Python SDK) | Highest compute/API cost; slower on 60+ shots | `native_omni` (keep generated dialogue) OR `tts_plus_bgm` (`--strip-audio` + VO stem) | 30-55s showcase Shorts where fluid character acting and physical comedy drive the video |
| **Hybrid (`hybrid`)** | Mixes Mode A (`omni_video`) on 6-10 hero/hook/climax shots with Mode B (`keyframe_motion`) on dialogue, narration, and insert shots via per-shot `shots[].production_mode` | All Mode B prerequisites **plus** `GEMINI_API_KEY` + `gemini-api` CLI / `google-genai` SDK | Balanced ROI (spend video gen only on hooks and Act climaxes) | Shared audio-first `voiceover.wav` (strip Mode A audio, trim to exact `shot_timings.json` duration, run `animate_shot_v2.py --skip-omni`) | Flagship 3-15 min YouTube episodes and Episode 1 drama pilots |

## Mode selection and pipeline flowcharts

### 1. Choosing a mode and checking prerequisites

```mermaid
flowchart TD
    Start["Start New Video Project"] --> Format{"Target runtime and platform?"}

    Format -->|"30-55s Shorts / Reels / TikTok"| Short["Short-Form Mode (short, 9:16)"]
    Format -->|"3-8 min Serialized Vertical Drama"| LF9["Long-Form Micro-Drama (long_form, 9:16)"]
    Format -->|"3-15+ min YouTube Channel"| LF16["Long-Form YouTube (long_form, 16:9)"]

    Short --> BaseCheck["Base Prerequisites: ffmpeg, ffprobe, python3, Pillow"]
    LF9 --> BaseCheck
    LF16 --> BaseCheck

    BaseCheck --> KeyCheck{"GEMINI_API_KEY and gemini-api available?"}

    KeyCheck -->|"No (Default Fallback)"| ModeB["Mode B: keyframe_motion (Needs: edge-tts + image-generator)"]
    KeyCheck -->|"Yes: Full animated Short"| ModeA["Mode A: omni_video (Needs: GEMINI_API_KEY + gemini-api)"]
    KeyCheck -->|"Yes: Best ROI for 3-15 min"| Hybrid["Hybrid Mode (Needs: Mode B tools + GEMINI_API_KEY)"]

    ModeB --> VoiceCheck{"Voiceover source?"}
    Hybrid --> VoiceCheck
    VoiceCheck -->|"Zero-cost single or multi-voice"| EdgeTTS["edge-tts via tts_and_captions_v2.py"]
    VoiceCheck -->|"Human mic or ElevenLabs WAV"| BYO["External WAV + srt_to_ass.py"]
    ModeA --> OmniAudio{"Audio mode?"}
    OmniAudio -->|"Native Omni dialogue"| NativeA["native_omni (pass none for VO in Stage 6)"]
    OmniAudio -->|"Audio-first pacing"| EdgeTTS
```

### 2. How each mode flows end-to-end (Stage 0 to Stage 6)

```mermaid
flowchart TD
    S0["Stage 0: research_characters.py + --verify (Inspect & lock real people and mascots)"]
    S1["Stage 1: Script + shot_plan.json (--lint-plan --strict-slop; Stage 1.5 LGTM for 16:9)"]
    S2A["Stage 2a: 3-Panel Turnaround Sheets + State Variants (1D) + Location Plates (1E)"]
    S2B["Stage 2b: Audio-First Stems (tts_and_captions_v2.py + make_bgm.py + sfx_engine.py)"]

    S0 --> S1 --> S2A --> S2B --> Router{"production_mode"}

    Router -->|"Mode A (omni_video)"| A3["Stage 3A: Upload sheets & render 360p Omni drafts"]
    A3 --> A4["Stage 4A: extract_qa_frames.sh + in-place Omni edits"]
    A4 --> A5["Stage 5A: Re-render approved shots at 1080p"]

    Router -->|"Mode B (keyframe_motion)"| B3["Stage 3B: Generate 9:16 or 16:9 keyframes (quota-capped waves)"]
    B3 --> B4["Stage 4B: Visual QA vs turnaround, state & location sheets"]
    B4 --> B5["Stage 5B: animate_shot_v2.py (2x zoompan, static_hold, global frame lock)"]

    Router -->|"Hybrid (hybrid)"| H3["Stage 3H: Generate keyframes first; anchor Mode A hero shots to scenes/shot_XXX.png"]
    H3 --> H4["Stage 4H: Strip Mode A audio & trim to shot_timings.json; run animate_shot_v2.py --skip-omni"]
    H4 --> H5["Stage 5H: Unified 3-digit clips/ (001_shot_001.mp4 .. NNN)"]

    A5 --> S6["Stage 6: assemble_short.sh (-14 LUFS) + make_thumbnail.py (< 2 MB) + <slug>/ delivery folder"]
    B5 --> S6
    H5 --> S6

    S6 --> QASplit{"Runtime > 90s or file > 80 MB?"}
    QASplit -->|"No (Short-Form)"| QAShort["Watch final_short.mp4 directly with audio via view_file"]
    QASplit -->|"Yes (Long-Form)"| QALong["split_qa_segments.sh -> 60s chunks + screenshots + per-min LUFS; write episode_context.md or README_series_bible.md"]
```

## Skills included

### `viral-animated-shorts/` (v4.3)

Seven-stage pipeline (Stage 0 to Stage 6) with a top-of-file progressive-disclosure routing table in [viral-animated-shorts/SKILL.md](./viral-animated-shorts/SKILL.md):

- **Stage 0 portrait verification (`research_characters.py`, Templates 1A-1E):** Splits `reference_downloaded` from `likeness_verified`, lists newly downloaded portraits under `uninspected_entities`, and locks visually inspected traits via `--verify <id> --traits "..."`.
- **Preflight TTS, slop, pacing, silence-trimming, and pre-audit linting (`tts_and_captions_v2.py`, `pre_audit_lint.py`):** Built-in `--trim-silence` (`15ms` lead / `70ms` trail / `30ms` loop + WordBoundary shift + `pause_share_pct` `< 18%` audit), `140-170 WPM` / `+11%..+14%` 16:9 commentary bands, `render_mode` and `tactile_sfx` forwarding, plus `< 0.2s` deterministic checks in `pre_audit_lint.py` (`HEX_LEAK`, `ASCII_ARROW`, `ACT_LABEL`, `MONOLOGUE_OVER_15S`, `SUB_STACK`, `SAFEZONE_9x16`, `CAPTION_BAND_COLLISION`, and shared `[TTS_ABBREV_RISK]`).
- **Aspect-ratio captions (`tts_and_captions_v2.py`, `srt_to_ass.py`):** `9:16` uses `86px` Fun Kinetic ASS (`MarginV=420`, `max_chars=18`, `+/-2.5 deg` tilt); `16:9` uses `captions.srt` CC (`caption_style: "none"`) or static `clean_subtitle` (`62px`, `MarginV=116`, `max_chars=36`, `tilt=0`).
- **Multi-bed Act BGM and 26 calibrated SFX cues (`make_bgm.py`, `retrieve_music.py`, `sfx_engine.py`):** Auto-scans `$SHARED_DIR/music/`, forwards `--bpm` (`epic_story` default `106 BPM`) and `--chapters-moods` (`0.8s qsin` crossfade with linear `-22 LUFS` slice norm preserving `drop_out` dips), includes 6 soft-calibrated Tech/UI documentary cues, and wires `ambience_bed` into `shot_timings.json`.
- **Fast 2-vCPU animation and `16:9` commentary/Playwright playbook (`animate_shot_v2.py`, `references/long_form_guide.md`):** Zero-zoompan `tpad` fast path on `static_hold`, auto `1x` `veryfast` gentle `16:9` dollies (`--supersample 1|2`), BT.709 color tags, `time_base=1/15360`, `workers <= 2`, deterministic SVG `uid_prefix` + `JPEG q=92` Playwright piping guidance, and `episode_context.md` continuity.
- **Stick-style production, IRE color science, and MrBeast thumbnail engineering (`references/stick_style_production_guide.md`, `references/color_science_and_youtube_algo.md`, `references/thumbnail_engineering_mrbeast.md`, `make_thumbnail.py`):** Channel-agnostic guides covering deterministic SVG rigs (`NO_HELD_PROPS_CONFIRMED`, `suit_mode`, 6-band FFT), `18%-35%` IRE studio contrast, `0:00-0:13` cold opens, 3-Short funnels, and automated `make_thumbnail.py` luma gates (`0.35-0.75`), 0-word Concept C (`--headline ""`), `--no-scrim`, and `--preview-bg both` Dark/Light strips.
- **Linear-loudnorm assembly, thumbnails, and minimal `<slug>/` delivery (`assemble_short.sh`, `make_thumbnail.py`, `references/batch_and_delivery.md`):** Parameterized `SHORTS_DUCK_RELEASE_MS=220` and `SHORTS_TARGET_TP=-1.5` (linear loudnorm keeping post-AAC `TP <= -1.0 dBTP`), BT.709 tags, `-movflags +faststart`, `< 2 MB` safe-zone thumbnails, Topic Coordinator + Flash Worker hierarchy, quota-aware wave caps, 4-dimension dedup, and a 24-column production log.

### `trip-cinema-studio/` (Antigravity Plugin, v0.3.1)

Full Antigravity plugin (`plugin.json`, `hooks.json`, `rules/AGENTS.md`, 16 `agents/*.md`, and 5 modular skills under `skills/`) with progressive-disclosure routing in [trip-cinema-studio/skills/trip-cinema/SKILL.md](./trip-cinema-studio/skills/trip-cinema/SKILL.md). See [trip-cinema-studio/README.md](./trip-cinema-studio/README.md) for setup, workflow diagram, and full file tree:

- **Four specialized sub-skills (`trip-deep-discovery`, `trip-modern-craft`, `trip-music-librosa`, `trip-plan-audit`):** Keep the main runbook compact while routing agents to deep discovery (`ingest_trip.py` Dual-POV clustering and signboard OCR, `sync_dual_pov.py` clink cross-correlation, `transcribe_clips.py` selective Whisper dialogue/hazards, 6-lens `motif-scout.md`), modern craft (5 borderless `dynamic_collages.py` templates, prestige editorial cards, Gate 2B 6-look `--grade-variants`, Camelot key/vocal-density `bgm_analyzer.py` + 30s `stitch-preview`, `sfx_policy: minimal_prestige`), **`librosa` music intelligence** (`trip-music-librosa`, referencing [github.com/librosa/librosa](https://github.com/librosa/librosa) with `librosa_reference.md` and `librosa_music_lab.py` for HPSS beat/onset grids, phrase segmentation, `cross_similarity` bridge ranking, and `recurrence_matrix` loop/ending splices), and pre/post-render audits.
- **6-persona pre-render Plan Review Board (Phase 4B) and 4-persona post-render QA (Phase 5):** Six pre-render reviewers (`plan-storyteller`, `plan-music-director`, `plan-continuity-checker`, `plan-portrait-guardian`, `plan-motion-designer`, `plan-dialogue-auditor`) audit story arcs, 30s BGM bridges, playable dialogue/ending clips, portraits, and collage motion before rendering; four post-render personas (adding `review-audio-director`) sign a structured JSON `qa_passed.flag` verified alongside `qa_metrics.json` (`48 kHz`, `-14 LUFS`, `flagged_count == 0`) by `hooks/qa_stop_guard.sh`.
- **Fast 2-vCPU renderer and EDL v2.0 linter (`render_trip.py`, `dynamic_collages.py`, `lint_edl.py`):** Separate HLG vs. PQ Rec.709 decode, optical `fade` and bell-curve `light_leak`, `2560px` photo proxies, 16-bit `33^3` `.cube` 3D LUTs, resumable cut-aligned segment caching (`--stop-after-seg`), speed-aware dynamic-slot/trope/`sfx_policy`/`expression_flags`/privacy linting, and fast parallel `--extract-qa --edl`.

### `clear-natural-english/`

Writes, rewrites, reviews, and edits English prose so it reads easily on the first pass and stays free of AI slop. Use it standalone for emails, docs, updates, proposals, and READMEs, or alongside `viral-animated-shorts/` for voiceover lines, YouTube titles, descriptions, and pinned comments. Includes concrete before-and-after examples in `clear-natural-english/references/patterns-and-examples.md`.

## Production scripts (`viral-animated-shorts/scripts/`)

| Script | Stage | Purpose |
| :--- | :--- | :--- |
| `research_characters.py` | Stage 0 | Pure-stdlib character and mascot verifier (local registry, `--user-ref`, Wikipedia REST API portrait cache, `uninspected_entities` tracking, and `--verify <id> --traits`). |
| `pre_audit_lint.py` | Stage 1.5 & 3 | Zero-LLM `< 0.2s` deterministic linter catching `HEX_LEAK`, `ASCII_ARROW`, `ACT_LABEL`, `MONOLOGUE_OVER_15S`, `SUB_STACK`, `SAFEZONE_9x16`, and `CAPTION_BAND_COLLISION` across `shot_plan.json`, rendered HTML, and Playwright bounding boxes. |
| `tts_and_captions_v2.py` | Stage 1 & 2 | Lints narration, metadata (`--lint-metadata`), prompt hygiene, SFX tone, and `140-170 WPM` / `+15%` pacing; synthesizes single-voice or multi-voice `edge-tts` with `--trim-silence` + `pause_share_pct` audit and `render_mode`/`tactile_*`/`ambience_bed` forwarding; writes `shot_timings.json`, `chapters.txt`, `captions.ass`, and `captions.srt`. |
| `srt_to_ass.py` | Stage 6 | Converts `.srt` files into zero-overlap ASS captions for `9:16` (`86px`, `max-chars 18`, `margin-v 420`) or `16:9` (`62px`, `max-chars 36`, `margin-v 116`, `tilt 0`, `clean_subtitle`). |
| `sfx_engine.py` | Stage 2 | RMS-calibrated procedural SFX renderer (`sfx_track.wav`) with 26 comedy, Tech/UI documentary, and cinematic/drama cues, 3-variant caching, `sfx_pan`, and auto-wired `ambience_bed` room-tone beds. |
| `retrieve_music.py` | Stage 2 | Fetches instrumental BGM tracks (`10.5 kHz` acoustic-safe LP) across all 8 moods, auto-scans `$SHARED_DIR/music/`, and forwards `--timings`, `--bpm`, and `--chapters-moods` to `make_bgm.py`. |
| `make_bgm.py` | Stage 2 | Synthesizes procedural BGM (`dramatic_news`, `cinematic_tension`, `miami_pop`, `retro_drive`, `tech_pulse`, `comedy_quirk`, `palace_drama`, `epic_story` at `106 BPM`) plus `--chapters-moods` multi-bed `0.8s qsin` crossfades. |
| `animate_shot_v2.py` | Stage 3 | Animates `9:16` or `16:9` keyframes with global cumulative frame lock, zero-zoompan `tpad` `static_hold`, auto `1x` `veryfast` gentle `16:9` moves (`--supersample`), BT.709 tags, `1/15360` timescale, and `workers <= 2` default. |
| `extract_qa_frames.sh` | Stage 4 | Extracts `f_frame0`, `f_start`, `f_mid`, `f_peak`, and `f_end` (`-sseof -0.05`, plus previous shot's end frame) for per-shot frame QA. |
| `assemble_short.sh` | Stage 6 | Verifies zero `CAPTION_OVERLAP`, fast-path `-c copy` concats matching `9:16` or `16:9` clips with BT.709 tags, mixes 3 stems in lossless 24-bit PCM (`SHORTS_DUCK_RELEASE_MS=220`, `SHORTS_TARGET_TP=-1.5` linear loudnorm), adds `-movflags +faststart`, and verifies post-norm `-14 LUFS`. |
| `split_qa_segments.sh` | Stage 6 | Slices long-form MP4s (`> 90s` / `> 80 MB`) into lossless 60-second `qa_min*.mp4` chunks (`< 100 MB` each), extracts 10 screenshots, reports full + per-segment LUFS, and writes validated YouTube `chapters.txt`. |
| `make_thumbnail.py` | Stage 6 | Cross-platform YouTube cover/thumbnail builder (`9:16` and `16:9`) with safe-zone text clamping, fast scrim gradients, `< 2 MB` auto-cap, `--right-image` split canvas, and `--mobile-preview` 160px legibility check. |

