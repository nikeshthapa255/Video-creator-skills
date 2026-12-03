# YouTube thumbnail engineering guide (MrBeast / Watch-Time meta)

Channel-agnostic specification for high-CTR and high-Watch-Time YouTube thumbnails (`16:9` `1920x1080` and `9:16` `1080x1920`), paired directly with `scripts/make_thumbnail.py`.

## 1. Core strategy and Watch-Time principles

Synthesized from MrBeast, lead thumbnail strategist Chucky Appleby, Paddy Galloway, and ViewStats benchmarks:

1. **One single promise (Title + Thumbnail + first 10s):** Treat title, thumbnail, and frames `0:00-0:10` as one contract. YouTube **Test & Compare** optimizes for **Watch Time**, not raw clickbait CTR; thumbnails that over-promise or mismatch Frame 1 trigger early bounce-offs and lose tests.
2. **Rule of 3 ("Limit your Lamborghinis"):** Cap every thumbnail at **at most 3 focal elements**:
   - One oversized, expressive foreground subject
   - One unmistakable central object or visual conflict
   - One clean, atmospheric backdrop
   Never build multi-box SaaS dashboards, flowchart arrows, or crowded badge collages.
3. **`0.3s` glance and `160x90px` mobile squint test:** Over 70% of YouTube views occur on 5-6.7" mobile screens (plus living-room TV previews). Shrink every candidate to `160x90px`; if the luminance shapes and narrative conflict do not read in `< 0.4s` without squinting at small labels, simplify the frame.
4. **Closed-mouth Watch-Time meta:** Default to genuine closed-mouth facial tension (`mouth_state="closed"`: grimace, skeptical smirk, stunned silence) over open-O shock faces. Large-scale YouTube Test & Compare runs show open-O shock expressions underperform on Watch Time because viewers read them as exaggerated clickbait `[Empirical Benchmark]`.
5. **Foreground scale (`2.15-2.25x`) and gaze-line directing:** Size foreground hosts to `~55%-85%` of frame height (`bust_crop=True`). Aim eye pupils (`side_left` / `side_right` offset, never horizontal `scaleX(-1)` mirroring that flips asymmetrical hair or outfits) and bare pointing hands (`NO_HELD_PROPS_CONFIRMED = True`) straight at the central conflict, or lock eye contact directly down the lens.
6. **Zero title-word duplication and 0-word curiosity benchmark:** Never repeat words already in the video title (`BANNED_TITLE_WORDS` check). Keep text to `0-2` giant words (or one huge number such as `12 FPS`), and include **one pure 0-word visual curiosity concept** (`--headline ""` in `make_thumbnail.py`) in every 3-way test.

## 2. Luminance, safe zones, and automated QA gates

Enforce these numeric gates in `scripts/make_thumbnail.py` and HTML/Playwright thumbnail builders before delivery:

1. **Target brightness (`0.35 <= mean_luma <= 0.75`):**
   - Thumbnails below `~25%` mean luminance turn into muddy dark tiles at `160x90px` and bleed into YouTube Dark Mode (`#0F0F0F`). `[Empirical Benchmark]`: early dark-scrim builds measured `16.2%-22.0%` mean luma (`6.7%-15.7%` median) and failed mobile squint tests until lifted into `38%-62%`.
   - Maintain `>= 3:1` subject-to-ground value contrast. When rendering over pre-lit studio or sunset plates, pass `--no-scrim` in `make_thumbnail.py` so the default gradient overlay does not crush midtones.
   - Use `--min-luma 0.35 --max-luma 0.75 --strict-luma` in automated thumbnail pipelines to fail builds outside the target band.
2. **Dual-theme `160x90px` feed audit (`--preview-bg both`):**
   - Render the `160x90px` mobile preview side-by-side on **both** YouTube Dark Mode (`#0F0F0F`) and Light Mode (`#FFFFFF`) canvases with a simulated bottom-right duration pill so edge bleed or low-contrast frames show up before upload.
3. **Platform safe zones and automated DOM/asset checks:**
   - **`16:9` (`1920x1080`):** Keep the bottom-right duration pill zone (`x >= 1560 && y >= 890`) 100% clear of `.fg-el` and foreground host bounds. Keep `>= 24px` separation between distinct `.fg-el` bounding boxes.
   - **`9:16` (`1080x1920`):** Clamp top text at or below `y=308px` (clearing top 15% `288px` Shorts chrome) and lower text above `y=1220px` (clearing bottom 35% UI).
   - **File cap and text hygiene:** Enforce `< 1.95 MB` (`< 2.0 MB` YouTube upload cap), `NO_HELD_PROPS_CONFIRMED = True`, and zero `HEX_LEAK` or `ASCII_ARROW` DOM text leaks.
4. **True A/B/C Test & Compare diversity:** Pit **3 distinct psychological hooks** against each other rather than 3 color or copy tweaks of one layout:
   - **Concept A (Character Shock + Scale):** Giant close-up `Host A / Anchor` reacting in warm/high-contrast key light to a dramatic midground failure or event (`0-2` giant words).
   - **Concept B (Visceral Proof / Conflict):** High-contrast split reality showing measurable proof (such as a `12 FPS` stuttered screen) next to `Host B / Skeptical Analyst` giving a closed-mouth skeptical reaction (`0-2` words + 1 huge stat).
   - **Concept C (0-Word Visual Curiosity):** Pure visual tension (`--headline ""`) using unmistakable symbolic conflict (for example, locked chains, red strike bars, or shattered props) with zero reading required.

## 3. CLI reference (`scripts/make_thumbnail.py`)

```sh
# 16:9 pre-lit hero frame with 0-word Concept C, strict luminance gate, and dual Dark/Light 160px strip:
python3 scripts/make_thumbnail.py \
  --image <project_dir>/scenes/thumb_c_raw.png \
  --headline "" --aspect 16:9 --no-scrim \
  --min-luma 0.35 --max-luma 0.75 --strict-luma \
  --mobile-preview <project_dir>/qa/thumb_c_160px.png --preview-bg both \
  --out <deliverables_root>/<slug>/thumbnail_c.png
```
