---
name: trip-modern-craft
description: Apply Trip Cinema Studio v0.3.0 modern editorial craft during Gate 2/2B, Gate 3, and Phase 4A, including 5 borderless living-bokeh dynamic collages, prestige graphic cards, 6 controlled-exposure color grades, Camelot harmonic BGM bridges, sfx_policy restraint, and fast 2-vCPU render caching.
---

# Trip modern craft (Gate 2B, Gate 3, and Phase 4A)

Read this sub-skill when selecting color looks at Gate 2B, stitching multi-track BGM at Gate 3, or authoring modern borderless collages and prestige graphic cards in `./work/edl.json` during Phase 4A.

## Five borderless dynamic collage templates (`dynamic_collages.py`)

Prefer borderless living-bokeh layouts over flat-bordered boxes when pairing portraits or Dual-POV angles. `render_trip.py` dispatches `dynamic_layout` automatically through [dynamic_collages.py](../trip-cinema/scripts/dynamic_collages.py).

| `dynamic_layout` | Composition and best fit | Native tile AR and required parameters |
| :--- | :--- | :--- |
| `ambient_editorial_diptych` | Two vertical clips or stills floating over darkened moving bokeh. Fits side-by-side portraits or before/after moments. | 2 portrait tiles (`9:16` / `3:4`). Supports `badge_text` and per-tile `speed`, `render_in_sec`, `y_crop_range`, `center_shift_x`. |
| `ambient_bento_kinetic` | Staggered 2 to 4 tile kinetic bento grid over ambient bokeh. Fits food crawls, architecture details, and market bursts. | Match each slot AR (`<=1.85x`). Supports `badge_text`, per-tile `speed`, `render_in_sec`, `y_crop_range`, `center_shift_x`. |
| `pip_floating_story` | Full-bleed landscape establishing video with a rounded floating portrait inset. Fits scenic travel plus reaction POV. | Tile 0 landscape, Tile 1 portrait. Set `pip_corner` (`bottom_right` or `bottom_left`) clear of faces and signboards. |
| `cinema_split_top_bottom` | Synchronized horizontal split screen for Dual-POV pairings (cheers, toasts, shared reactions). | 2 landscape or wide-cropped clips. Set `bottom_enter_delay_sec`, `clink_time_sec` (from `./work/dual_pov_sync.json`), and `strip_fg_width`. |
| `dynamic_triptych_motion` | Three borderless moving vertical panels with staggered entrance over ambient bokeh. Fits trail strides and action triplets. | 3 portrait tiles (`9:16` / `3:4`). Supports per-tile `speed`, `render_in_sec`, `y_crop_range`, `center_shift_x`. |

Example `dynamic_layout` shot pattern in `./work/edl.json` (`render_in_sec` optionally overrides the video seek start when fine-tuning clink sync):

```json
{
  "shot_id": "S018",
  "chapter_id": "ch_02",
  "media_type": "video",
  "layout": "split_2up_video",
  "dynamic_layout": "cinema_split_top_bottom",
  "duration_sec": 4.2,
  "bottom_enter_delay_sec": 0.45,
  "clink_time_sec": 2.15,
  "strip_fg_width": 1380,
  "badge_text": "DUAL POV · TEA HOUSE",
  "tiles": [
    {"source_path": "./work/raw/camA.mp4", "media_type": "video", "in_sec": 4.0, "out_sec": 8.4, "speed": 1.0, "y_crop_range": [0.10, 0.90], "center_shift_x": 0},
    {"source_path": "./work/raw/camB.mp4", "media_type": "video", "in_sec": 5.3, "out_sec": 9.8, "render_in_sec": 5.55, "speed": 0.95, "y_crop_range": [0.10, 0.90], "center_shift_x": 40}
  ]
}
```

Collage restraint rules:
- Never place two static collages back to back; separate collages with full-bleed motion shots.
- Avoid dissolves between two collages; join them with a hard `cut` or a crisp `0.28s` `whip_pan_*`.
- Keep repeated tropes such as `head_turn_reveal` within the Style Pack's `pacing_rules.max_action_trope_repeats` (`1` or `2`).

## Prestige editorial graphic cards

`render_trip.py` includes upgraded editorial card renderers that pull typography and palette from `styles/<style_id>.json`:
- `chapter_title`: viewfinder corner brackets, eyebrow pill, refined title over a softly blurred slow-zooming hero `backdrop_path` (never flat black).
- `cast_intro`: asymmetric split card pairing an upright, clean portrait with name, nickname, and role.
- `route_map`: dark topographic route map with animated path progress and verified `elevation_profile` sparkline.
- `trip_wrapped`: translucent glass stat tiles displaying verified EXIF and GPS metrics only (omit metrics under 30% coverage).
- Opening and closing polish: optional prismatic opening ident and dusk end credits with warm fade settle.

## Gate 2B: 6 controlled-exposure cinema grades

When the user wants a custom film look beyond the Style Pack default, render 2x2 comparison cards across 6 controlled-exposure looks:

```bash
python3 ../trip-cinema/scripts/generate_look_previews.py \
  --grade-variants \
  --manifest ./work/manifest.json \
  --out-dir ./work/color_grades
```

Available grades: `kodak_2383_free_solo`, `14_peaks_alpine_cinema`, `himalayan_emerald_gold`, `fuji_eterna_mist`, `natgeo_vivid_true`, and `nordic_slate_prestige`. Each test card logs FFmpeg `signalstats` (`YAVG`, `YMIN`, `YMAX`, `SATAVG`) targeting `YMIN < 30` and `YMAX <= 235` so shadows stay grounded and skies do not clip.

## Camelot harmonic BGM bridges and `sfx_policy`

1. Run `scripts/bgm_analyzer.py analyze` on each candidate track to read `estimated_key`, `camelot_code`, `compatible_camelot_codes`, `vocal_density_curve`, and `instrumental_windows`.
2. When stitching two tracks across chapters, pair only tracks whose `camelot_code` appears in the other track's `compatible_camelot_codes` (same code, +/-1 step, or relative major/minor). Place `sonic_postcard` dialogue inside `instrumental_windows` so vocals never fight speech.
3. Render a 30s 48 kHz bridge audition and listen via `view_file` at Gate 3 and Phase 4B:
   ```bash
   python3 ../trip-cinema/scripts/bgm_analyzer.py stitch-preview \
     --track-a <track_a> --track-b <track_b> \
     --cut-a <sec> --start-b <sec> \
     --out ./work/bgm_bridge_preview.mp3
   ```
4. Enforce `audio.sfx_policy` from `styles/<style_id>.json`:
   - `"minimal_prestige"` (`cinema_doc`, `editorial_bento`, `super8_nostalgia`): blocks whoosh, shutter, riser, and sub-drop slideshow SFX while allowing opening ident stings.
   - `"accented_opt_in"` (`analog_scrapbook`, `wes_postcard`, `kinetic_montage`, `sitcom_cast`): allows opted-in SFX cues synced to cuts.

## Transition craft and 2-vCPU render optimizations

`render_trip.py` applies smooth `fade` blends (never stippled `dissolve`), bell-curve `light_leak` swells, crisp `0.28s` `whip_pan_*`, and `-ar 48000 -ac 2` audio mastering with `TP=-1.2` loudnorm (`-14 LUFS`, `LRA=9`). On constrained 2-vCPU boxes, `render_trip.py` caches `2560px` photo proxies in `./work/photo_proxies_2x/`, compiles 16-bit `33^3` `.cube` 3D LUTs in `./work/luts/`, and supports resumable `.sha256` cut-aligned segment caching with `--reuse-cache` and `--stop-after-seg N`.
