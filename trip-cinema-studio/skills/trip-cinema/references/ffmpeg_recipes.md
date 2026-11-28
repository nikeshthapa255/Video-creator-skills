# FFmpeg recipes for Trip Cinema Studio

All recipes target 16:9 horizontal Rec.709 MP4 (`yuv420p`, `1920x1080` or `3840x2160`) with `-14 LUFS`, `LRA=9` audio mastering.

## 1. HDR-to-SDR Rec.709 conversion (HLG vs. PQ)

Probe `color_transfer` with `ffprobe` before choosing a filter. Smartphone 10-bit HDR clips (iPhone Dolby Vision Profile 8.4, Pixel, Samsung) usually use HLG (`arib-std-b67`), while HDR10 cameras and mastered HDR files use PQ (`smpte2084`).

### 1a. HLG (`arib-std-b67`) smartphone footage

Convert BT.2020 HLG directly to Rec.709 primaries and matrix with mild gamma/brightness shaping:

```bash
zscale=pin=bt2020:min=bt2020nc:p=bt709:m=bt709:r=tv,format=yuv420p,eq=gamma=0.95:brightness=-0.02
```

**Warning:** Never apply PQ Mobius tone-mapping (`t=linear:npl=100,tonemap=mobius`) to `arib-std-b67` HLG clips. Treating scene-referred HLG as 10,000-nit PQ lifts blacks above `YMIN=40` and whitewashes every clip against SDR photos.

### 1b. PQ (`smpte2084`) HDR10 footage

Use explicit `tin=smpte2084` Mobius tone-mapping only when `ffprobe` confirms `color_transfer=smpte2084`:

```bash
zscale=tin=smpte2084:pin=bt2020:min=bt2020nc:t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=mobius:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p
```

## 2. Two-pass video stabilization (`vidstab`)

Run stabilization on handheld walking or panning clips (`stabilize: true`) before speed ramps and layout framing:

```bash
# Pass 1: Detect motion vectors
ffmpeg -i input.mov -vf "vidstabdetect=shakiness=5:accuracy=15:result=./work/transforms.trf" -f null -
# Pass 2: Apply smoothing transform
ffmpeg -i input.mov -vf "vidstabtransform=input=./work/transforms.trf:smoothing=15:zoom=0:optzoom=1,unsharp=5:5:0.8:3:3:0.4" -an -c:v libx264 -crf 18 out_stab.mp4
```

## 3. Supersampled Ken Burns (`zoompan`) anchored to `focal_anchor`

Upscale `2x` before `zoompan` to stop sub-pixel shimmer on stills, and emit video-only intermediates (`-an -frames:v`) with exact frame counts:

```bash
# 1080p at 30fps, 4.0s (120 frames), 3840x2160 supersampled input
ffmpeg -i photo.jpg -vf "scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160:x='max(0,min(iw-ow,iw*0.500-ow/2))':y='max(0,min(ih-oh,ih*0.350-oh/2))',setsar=1,zoompan=z='min(1.15,1.0+0.15*on/120)':x='max(0,min(iw-iw/zoom,(iw-iw/zoom)*0.500))':y='max(0,min(ih-ih/zoom,(ih-ih/zoom)*0.350))':d=120:s=1920x1080:fps=30,format=yuv420p" -an -r 30 -frames:v 120 -c:v libx264 -crf 18 shot_kb.mp4
```

Replace `0.500` and `0.350` with `focal_anchor` (`[x, y]`) so faces and landmarks stay centered.

## 4. Vertical `9:16` assets in `16:9`

- `split_diptych_pair` / `split_2up_video`: place two portrait clips side-by-side (`955x1080` each with gutter) via `hstack`, cropping around each tile's `focal_anchor`.
- `blurred_bg_pillarbox`:
  ```bash
  [0:v]split=2[bg0][fg0];
  [bg0]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,gblur=sigma=28,eq=brightness=-0.16[bg];
  [fg0]scale=-2:1080:force_original_aspect_ratio=decrease[fg];
  [bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p
  ```

## 5. Subtle temporal film grain

Add temporal noise to prevent gradient banding and blend mixed cameras:

```bash
noise=c0s=8:c0f=t+u
```

## 6. Transitions, bell-curve light leaks, and frame-locked timing

- Render every intermediate `shot_NNN.mp4` video-only (`-an -frames:v <N> -video_track_timescale 90000`) and probe actual clip durations before computing `xfade` offsets.
- Prefer hard cuts on beats (`beat_map.json`).
- **Use `transition=fade`, never `transition=dissolve`**: FFmpeg's `xfade=transition=fade` produces a clean optical cross-dissolve. FFmpeg's `transition=dissolve` uses a random pixel-stippling mask that adds harsh grain noise mid-transition. Map EDL `dissolve`, `xfade_dissolve`, `flash_cut`, `light_leak`, and `film_burn` to `fade`.
- Keep directional whip pans snappy at `0.28s` (`smoothleft`, `smoothright`, `smoothup`, `smoothdown`). Avoid `zoomin` (which can flash neutral gray on some builds; use `smoothup` or `fade` instead), `fadewhite` whiteouts, and abrupt 1-frame `boxblur` gates.
- Split long timelines into cut-aligned segments (10 to 15 shots) with SHA-256 sidecars (`timeline_segments/seg_NNN.sha256`), then join them with `ffmpeg -f concat -safe 0 -i concat_list.txt -c copy`.

### 6a. Smooth optical bell-curve `light_leak` / `film_burn`

Apply a frame-evaluated sine bell curve over the overlap window `[T0, T1]` (`D = T1 - T0`) instead of a stepped `colorbalance` toggle:

```bash
[m]eq=brightness='0.11*sin(PI*(t-T0)/D)':gamma_r='1+0.22*sin(PI*(t-T0)/D)':gamma_g='1+0.07*sin(PI*(t-T0)/D)':gamma_b='1-0.14*sin(PI*(t-T0)/D)':saturation='1+0.20*sin(PI*(t-T0)/D)':eval=frame:enable='between(t,T0,T1)'[out]
```

This swells smoothly into warm amber at the midpoint of the cross-fade and decays cleanly back to zero at both cut edges.

## 7. Fast 2-vCPU rendering: 16-bit `33^3` `.cube` 3D LUTs & `2560px` photo proxies

### 7a. Compiling multi-stage color grades to a 16-bit `33^3` `.cube` LUT

Complex Style Pack color chains (`curves`, `colorbalance`, `selectivecolor`, `vibrance`) run slowly per frame on CPU. Partition per-pixel color filters from trailing spatial filters (`vignette`, `unsharp`), pipe a single `1089x33` 16-bit `rgb48le` Hald lattice (`33x33x33` RGB cube, red fastest -> green -> blue) through FFmpeg once, write a standard `.cube` file (`LUT_3D_SIZE 33`) under `./work/luts/`, and grade every shot and dynamic collage with `lut3d`:

```bash
# Apply compiled 33^3 LUT + trailing spatial vignette
-vf "lut3d=file='./work/luts/grade_33_<hash>.cube':interp=trilinear,vignette=angle=PI/12,noise=c0s=6:c0f=t+u,format=yuv420p"
```

Using `lut3d` matches the raw FFmpeg filter chain within `< 1/255` mean error, speeds up shot encoding several-fold, and guarantees identical color across standard FFmpeg shots and Pillow-composited dynamic collages. Pass `--no-lut` to opt out.

### 7b. `2560px` upright photo proxies (`./work/photo_proxies_2x/`)

Decoding 24 to 33 MP camera JPEGs repeatedly for `2x`-supersampled Ken Burns and dynamic collages wastes CPU and memory on cloud VMs. Before rendering still shots, apply `ImageOps.exif_transpose` and `LANCZOS` resize any photo with `max(width, height) > 2560` into `./work/photo_proxies_2x/` (cached by original file `mtime_ns` and `size`, while shot cache keys always hash the original source file). Pass `--no-proxies` to read originals directly.

## 8. Two-pass `-14 LUFS`, `TP=-1.2`, locked `48 kHz` mastering

FFmpeg's `loudnorm` filter upsamples internally to `192 kHz` and outputs `192 kHz` audio unless you lock the output sample rate. Always pass `-ar 48000 -ac 2` on pass 2 so players, mobile devices, and TVs receive standard `48 kHz` stereo AAC, and target `TP=-1.2` for safe AAC encoding headroom:

```bash
# Pass 1: Measure integrated loudness and true peak
ffmpeg -i mixed.mp4 -af "loudnorm=I=-14:LRA=9:TP=-1.2:print_format=json" -f null -

# Pass 2: Apply linear normalization and lock 48 kHz stereo output
ffmpeg -i mixed.mp4 -c:v copy \
  -af "loudnorm=I=-14:LRA=9:TP=-1.2:measured_I=<I>:measured_LRA=<LRA>:measured_TP=<TP>:measured_thresh=<TH>:offset=<OFF>:linear=true" \
  -ar 48000 -ac 2 -c:a aac -b:a 256k -movflags +faststart final_trip.mp4
```

## 9. EDL-aware QA extraction and broadcast telemetry

Run `python3 scripts/render_trip.py --extract-qa ./output/trip_cinema.mp4 --edl ./work/edl.json --work-dir ./work` to extract all QA contact sheets, transition 3-frame strips, `960x540` collage checks, `<=60s` chunks (in parallel), and `qa_metrics.json` (including `end_frame_luma`, `audio_sample_rate_hz`, `integrated_lufs`, `true_peak_dbtp`, and `lra_lu`). Single-frame luma/saturation inspection uses:

```bash
ffmpeg -ss <sec> -i final_trip.mp4 -an -frames:v 1 -vf "signalstats,metadata=mode=print:file=-" -f null -
```
