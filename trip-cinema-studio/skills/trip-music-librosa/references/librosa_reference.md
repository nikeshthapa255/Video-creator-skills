# librosa reference for Trip Cinema Studio

Upstream repository: [github.com/librosa/librosa](https://github.com/librosa/librosa)
Official documentation: [librosa.org/doc/latest](https://librosa.org/doc/latest/)
Recommended install: `pip install librosa soundfile` (targets `librosa >= 0.10`, compatible with NumPy 2.0 and SciPy FFT backends).

## Core API cheat sheet

| Module and function | What it computes | How Trip Cinema Studio uses it |
| :--- | :--- | :--- |
| `librosa.load(path, sr=22050, mono=True)` | Loads audio as a normalized `float32` mono waveform. | Standard analysis entry point. Keep `sr=22050` for analysis; render final audio with FFmpeg at `48 kHz` stereo. |
| `librosa.effects.hpss(y, margin=(1.0, 2.0))` | Splits audio into `(y_harmonic, y_percussive)` via median spectrogram filtering. | Run once per track: feed `y_percussive` into beat/onset tracking and `y_harmonic` into key/chroma matching. |
| `librosa.beat.beat_track(y=y_perc, sr=sr)` | Dynamic-programming tempo (`BPM`) and discrete beat frame indices. | Builds `beats_sec` and `downbeats_sec` in `./work/beat_map.json` for bar-synced cuts. |
| `librosa.beat.plp(onset_envelope=oenv, sr=sr)` | Predominant Local Pulse curve for tempo-varying or live acoustic music. | Fallback when a folk/acoustic track drifts in tempo and fixed-BPM beat tracking loses phase. |
| `librosa.feature.rhythm.tempo(onset_envelope=oenv, sr=sr)` | Global or local tempo estimation (replaces deprecated `librosa.beat.tempo`). | Verifies track BPM against Style Pack `pacing_rules.target_bpm_label` without running full beat DP. |
| `librosa.onset.onset_strength(y=y_perc, sr=sr)` | Spectral-flux novelty envelope peaking on percussive attacks. | Drives beat tracking, PLP, and rhythmic energy curves. |
| `librosa.onset.onset_detect(onset_envelope=oenv, sr=sr, backtrack=True)` | Exact note/drum attack frames, backtracked to local energy minima. | Pinpoints sharp hits (`strong_onsets_sec`) for `kinetic_montage` speed-ramp apexes and `0.28s` `whip_pan_*` cuts. |
| `librosa.feature.chroma_cqt(y=y_harm, sr=sr)` | 12-pitch-class Constant-Q chromagram. | Feeds Krumhansl-Schmuckler major/minor key estimation and Camelot wheel code (`estimated_key`, `camelot_code`). |
| `librosa.feature.chroma_cens(y=y_harm, sr=sr)` | Energy-normalized, locally smoothed chroma robust to dynamics and timbre. | Best feature for structural segmentation (`agglomerative`), loop matching (`recurrence_matrix`), and bridge similarity (`cross_similarity`). |
| `librosa.feature.rms(y=y)` | Short-time root-mean-square energy envelope. | Detects sharp energy drops (`energy_drops_sec`) and labels quiet vs. peak song sections. |
| `librosa.feature.spectral_centroid(y=y, sr=sr)` | Spectral brightness over time. | Separates mellow acoustic holds from bright climax sections during pacing design. |
| `librosa.util.sync(data, beat_frames, aggregate=np.median)` | Aggregates frame features onto beat intervals. | Compresses feature matrices to beat resolution so segmentation and similarity matrices run in milliseconds on 2-vCPU hosts. |
| `librosa.decompose.nn_filter(S_mag, aggregate=np.median, metric="cosine")` | Nearest-neighbor background filter separating repeating accompaniment from foreground vocals. | Refines `vocal_density_curve` and `instrumental_windows` for tracks with heavy midrange instruments. |
| `librosa.segment.agglomerative(X_sync, k)` | Contiguous hierarchical clustering into `k` musical sections. | Detects intro, verse, build, chorus/drop, and outro phrase boundaries in `./work/music_structure.json`. |
| `librosa.segment.cross_similarity(X_a, X_b, metric="cosine", mode="affinity")` | Frame-to-frame harmonic similarity between two separate tracks. | Scores candidate `(cut_a, start_b)` handoff bars in `./work/bridge_candidates.json`. |
| `librosa.segment.recurrence_matrix(X_sync, metric="cosine", mode="affinity", sym=True)` | Self-similarity matrix across beats within one track. | Finds matching internal splice bars in `./work/loop_plan.json` to extend or shorten a track onto its real ending. |
| `librosa.effects.time_stretch(y, rate=r)` / `librosa.effects.pitch_shift(y, sr=sr, n_steps=n)` | Phase-vocoder tempo or pitch adjustment. | Emergency bridge alignment only (`rate` within `0.94..1.06`, `n_steps` within `-1..+1`). |

## Mapping librosa outputs to Trip Cinema Studio artifacts

| Analysis artifact | Produced by | Consumed by | EDL and review impact |
| :--- | :--- | :--- | :--- |
| `./work/beat_map.json` | `bgm_analyzer.py analyze` | `trip-director`, `lint_edl.py`, `plan-music-director` | Provides `bpm`, `beats_sec`, `downbeats_sec`, `camelot_code`, `compatible_camelot_codes`, and `instrumental_windows`. |
| `./work/music_structure.json` | `librosa_music_lab.py structure` | `bgm-scout`, `trip-director`, `plan-music-director` | Maps musical `sections[]` (`intro`, `dialogue_pocket`, `climax_drop`, `outro_resolve`) and `strong_onsets_sec` to chapters and speed ramps. |
| `./work/bridge_candidates.json` | `librosa_music_lab.py find-bridge` | `bgm-scout`, `plan-music-director` | Supplies ranked `(cut_a_sec, start_b_sec)` and ready-to-run `bgm_analyzer.py stitch-preview` commands. |
| `./work/loop_plan.json` | `librosa_music_lab.py loop-points` | `trip-director`, `plan-music-director` | Supplies beat-aligned `(jump_from_sec, jump_to_sec)` splice bars to match film duration while preserving the real musical ending. |
| `./work/bgm_bridge_preview.mp3` | `bgm_analyzer.py stitch-preview` | Gate 3 user, `plan-music-director` (`view_file`) | Auditionable 30s 48 kHz MP3 crossfade bridge checked before rendering. |

## Reusable Python recipes

### 1. HPSS-first beat grid and section boundaries

```python
import librosa
import numpy as np

y, sr = librosa.load("./work/bgm_candidates/track.mp3", sr=22050, mono=True)
y_harm, y_perc = librosa.effects.hpss(y, margin=(1.0, 2.0))

tempo, beat_frames = librosa.beat.beat_track(y=y_perc, sr=sr)
bpm = float(np.asarray(tempo).reshape(-1)[0])
beat_times = librosa.frames_to_time(beat_frames, sr=sr)

chroma = librosa.feature.chroma_cens(y=y_harm, sr=sr)
mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=13)
X_sync = np.vstack([
    librosa.util.sync(chroma, beat_frames, aggregate=np.median),
    librosa.util.sync(mfcc, beat_frames, aggregate=np.mean),
])
bounds = librosa.segment.agglomerative(X_sync, k=6)
section_times = [round(float(beat_times[min(b, len(beat_times) - 1)]), 2) for b in bounds]
```

### 2. Repeating-background vs. foreground-vocal energy (`nn_filter`)

```python
import librosa
import numpy as np

y, sr = librosa.load("./work/bgm_candidates/track.mp3", sr=22050, mono=True)
S_full = np.abs(librosa.stft(y, n_fft=2048, hop_length=512))
S_bg = librosa.decompose.nn_filter(
    S_full, aggregate=np.median, metric="cosine",
    width=int(librosa.time_to_frames(2.0, sr=sr, hop_length=512)),
)
S_bg = np.minimum(S_full, S_bg)
mask_v = librosa.util.softmask(S_full - S_bg, 10 * S_bg, power=2)
S_foreground = mask_v * S_full  # Vocal/lead prominence for speech-pocket checks
```

## Version and performance notes (v0.10 / v0.11+)

- **Tempo scalar unpacking**: Starting in `librosa 0.10`, `librosa.beat.beat_track()` returns `tempo` as a 1-element NumPy array (`np.ndarray`) instead of a Python `float`. Always unwrap with `float(np.asarray(tempo).reshape(-1)[0])`.
- **Deprecated APIs to avoid**: Use `librosa.feature.rhythm.tempo` instead of `librosa.beat.tempo`. Do not assume `audioread` is installed in `librosa >= 0.10`; install `soundfile` and decode `.m4a`/`.aac` through FFmpeg to a temporary WAV when needed (`librosa_music_lab.py` handles this automatically).
- **2-vCPU speed budget**: Keep `sr=22050`, `hop_length=512`, `mono=True`, run `hpss` once per track, and synchronize features onto `beat_frames` via `librosa.util.sync` before calling `agglomerative`, `recurrence_matrix`, or `cross_similarity`. A 3-minute track analyzes in ~2-5 seconds on 2 vCPUs.
