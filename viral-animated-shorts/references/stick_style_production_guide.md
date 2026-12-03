# Stick-style production guide (`2d_stickman_in_3d` and `html_playwright`)

Use this playbook when producing animated commentary, news, explainers, or comedy with programmatic 2D vector host rigs inside lit 3D worlds (`render_mode: "html_playwright"` or `"chart_programmatic"`).

## 1. Modular layered SVG host rig design

1. **Deterministic IDs (`uid_prefix`) for frame caching:** Never use global mutable counters such as `itertools.count()` inside SVG `<defs>`, gradients, or `<clipPath>` elements. Global counters mutate HTML on every frame and defeat digest caching. Key every ID deterministically (for example, `f"rig_{host}_{shot_id}_{pose}"`) and compute the cache key from quantized state (`sample_idx`, mouth, blink, pose) before building HTML so identical holds skip capture (`~50%` frame skip `[Empirical Benchmark]`).
2. **High-contrast silhouette contract:** Pair white or bright character heads (`#FFFFFF`) with a thick dark outer ink stroke (such as `9px` `#0B0F17`) and a subtle rim highlight (`0.55-0.70` opacity). Both dark-studio (`18%-35%` IRE) and daylight (`45%-65%` IRE) backdrops keep crisp head and shoulder separation.
3. **Bare-hand pose library and `NO_HELD_PROPS_CONFIRMED`:** Lock character rigs to bare-hand gestures (pointing, open palm, skeptical chin, thumbs-down, brace, wave) enforced by an explicit `NO_HELD_PROPS_CONFIRMED = True` rig assertion. Never let SVG or AI rigs hold props (laptops, phones, gavels), which triggers `EXTRA_LIMB` and edge clipping; place props on desks or midground cards instead.
4. **Flexible wardrobe wrappers (`suit_mode` pattern):** Layer alternate outfits (for example, casual creator hoodie vs. tailored dark blazer, collared shirt, and accent tie) as a non-breaking wrapper over the base rig so poses, `words[]` lip-sync hooks, eye gaze, and blink timers stay 100% compatible.
5. **Live 30fps `words[]` visemes, gaze offsets, and staggered blinks:**
   - Drive `closed` / `mid` / `open` mouth states directly from `shot_timings.json` `WordBoundary` timestamps via an in-place DOM hook (`window.setFrame(t)` or `window.__setTime(t, frameIdx)`).
   - Stagger blink timers across co-hosts (`Host A / Anchor` vs. `Host B / Skeptical Analyst`) so characters never blink in robotic unison.
   - Aim eye gaze toward props or co-hosts using an explicit pupil offset parameter (`eye_gaze_offset` clamped to `[-9.5, 9.5]` px, or `side_left` / `side_right` presets). Never mirror an entire host SVG with CSS `scaleX(-1)`, which flips asymmetrical hair, ties, or lapel details.
6. **Behind-the-desk studio staging:** Ground `bust_crop=True` hosts behind a physical or frosted-glass anchor desk (`scale=1.0`, clean chest/lap crop) instead of floating disembodied upper torsos in empty space.

## 2. Compositing 2D hosts, unblurred 3D worlds, receipts, and live data

1. **Unblurred character-free 3D worlds:** Generate empty 3D background plates (Template 1E or scene worlds) lit to `18%-35%` ambient IRE. Render them at `opacity: 1.0` with zero CSS `blur()` to preserve architectural depth, paired with subtle `1.00-1.06x` camera drift.
2. **`2.4x` primary-document receipt spotlights:** Render off-white paper or UI evidence cards (`#F8FAFC` paper, `#1E293B` ink, subtle drop shadow) containing verbatim primary-source pull-quotes, a source badge, and origin-targeted slow zoom (`ox`/`oy`) to prove claims visually without `TEXT_WARP`.
3. **Playwright 30fps moving charts and real-FFT equalizers:** Animate data callouts (`render_mode: "chart_programmatic"`) and an optional 6-band Hann FFT audio equalizer (`120 Hz-8 kHz`, driven by an exported `audio_envelope_30fps.json` with noise gate and `p95` RMS normalization) inside the persistent DOM canvas.

## 3. Empirical architecture benchmark `[Empirical Benchmark]`

Side-by-side 1080p/30fps (`bt709`, `-14.0 LUFS`, `0.000s` A/V sync) comparison across three reusable studio anchor architectures:

| Architecture | Strengths | Observed failure modes | Best use case |
| :--- | :--- | :--- | :--- |
| **Frozen 2.5D mouth-patch / puppet hybrids** | High initial character polish and rich surface textures | Boxy bent-elbow GLSL warp artifacts, asymmetric lip smudging on wide vowels, dark torso merge, narrow hand variety unless custom forearm sprites are pre-rendered | Stylized showcase teasers where pre-posed sprites are budgeted |
| **Mid-poly procedural / donor `.glb` 3D rigs** | True 360-degree cameras, ARKit-72 jaw/lip/beard deformation, dual Three.js + Blender EEVEE portability | Donor mesh seams expose torn chest/hem polygons, temple mesh bleed, ribbon hair, and pinched shoulders unless custom-sculpted once in Blender | Long-term 3D studio upgrades once custom-sculpted character meshes exist |
| **Live vector SVG stick rigs in lit 3D worlds** | `$0` per-episode rendering, zero mesh or GLSL distortion, crisp 30fps `WordBoundary` lip-sync, deterministic HTML caching, instant wardrobe swaps | Fixed 2D camera plane (mitigated by 3D world parallax, OTS framing, and `2.4x` receipt cutaways) | **Winner for daily automated news, commentary, and explainers** |

## 4. Cross-platform Windows and Linux Playwright / FFmpeg portability

Follow these rules so render scripts run identically on Linux containers and Windows 11 workstations:

1. **UTF-8 file I/O everywhere:** Always pass `encoding="utf-8"` on `Path.read_text()` and `Path.write_text()`. Windows defaults to `cp1252` and crashes on middle dots (`·`), Unicode arrows (`→`), or em dashes (`—`).
2. **`libass` and MSYS `/tmp` path safety on Windows:** Shell scripts under Git Bash/MSYS can fail on Windows drive-letter escaping in FFmpeg `ass=...` filters and `/tmp/...` scratch paths. When burning captions from Python on Windows, copy `captions.ass` into the working directory and run `subprocess.run(..., cwd=str(work_dir))` with `-vf ass=captions.ass`, and write `concat.txt` entries with `clip.resolve().as_posix()`.
3. **Playwright 30fps `image2pipe` stability:**
   - Use `sync_playwright()` (avoids Windows `ProactorEventLoop` async subprocess conflicts).
   - Load local templates via `html_path.resolve().as_uri()`.
   - Cap parallel Chromium workers at `min(2, os.cpu_count() or 1)` so 2-vCPU boxes do not thrash.
   - Attach fail-fast `pageerror` and `console.error` listeners.
   - Pipe `page.screenshot(type="jpeg", quality=92)` directly into FFmpeg `-f image2pipe -vcodec mjpeg -r 30` with `-video_track_timescale 15360` and `bt709` color tags.
