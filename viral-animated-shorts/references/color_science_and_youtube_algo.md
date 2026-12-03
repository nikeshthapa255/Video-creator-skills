# Color science, viewer ergonomics, and YouTube algorithm playbook

Reusable studio lighting math, mobile/Dark-Mode viewer ergonomics, and retention-driven scripting rules for `16:9` commentary, news, explainers, and serialized animation.

## 1. The mobile + Dark-Mode viewing paradox and IRE luminance zones

1. **Audience ergonomics `[Empirical Benchmark]`:** `70%-80%+` of YouTube sessions happen on 5-6.7" mobile screens (often at `30%-50%` indoor brightness under ambient glare), while `80%-83%` of users browse and watch in Dark Mode (`#0F0F0F`), rising to `87%-90%+` in evening sessions.
2. **Why both luminance extremes fail:**
   - **Crushed dark voids (`< 10%` IRE, such as `#04070D` at `~2.7%` IRE):** Compression banding and daytime screen reflections collapse dark suits and `9px` ink outlines into a flat muddy block.
   - **Glaring full-screen white (`> 85%` IRE):** Large bright white walls force rapid pupil constriction and eye fatigue in Dark Mode, hurting longer-session retention.
3. **Broadcast sweet spots:**
   - **Option 1 — "Lit Modern Broadcast Studio" (`18%-35%` ambient IRE):** Slate-cobalt walls (`#1B2A44` outer vignette `16%` IRE, `#2D4466` wall `26%` IRE, `#334E68` columns `29%` IRE, `#3E5C84` radial key wash `35%` IRE) + warm studio practicals (`#FDE68A` glow / `#F59E0B` amber accents) + frosted-glass desk (`#47668A`) + `#F8FAFC` receipt cards (`#1E293B` ink). Comfortable in Dark Mode and sharp in daytime mobile viewing.
   - **Option 2 — "Balanced Daylight Newsroom" (`45%-65%` architectural IRE):** Mid-slate architectural walls (`#64748B` -> `#7C8FA6` -> `#94A3B8`) + soft frosted accent panels (`#CBD5E1`, `83%` IRE) + deep slate desk grounding (`#1E293B`).

## 2. WCAG figure-ground contrast math and 60-30-10 lighting

For white-head / dark-wardrobe stick rigs (`#FFFFFF` head, `9px` `#0B0F17` outer ink stroke at `5.8%` IRE, `#151C28` dark blazer at `10.7%` IRE), backdrop luminance governs silhouette legibility:

| Element vs. backdrop | Pitch-black void (`#04070D`, `2.7%` IRE) | Option 1: Lit Studio (`#2D4466-#3E5C84`, `26%-35%` IRE) | Option 2: Daylight Newsroom (`#7C8FA6-#CBD5E1`, `55%-83%` IRE) |
| :--- | :--- | :--- | :--- |
| **`#0B0F17` 9px ink outline** (`5.8%` IRE) | `1.05:1` (invisible merge) | `1.95:1` to `2.66:1` (clear dark edge) | `7.70:1` to `12.69:1` (razor-sharp ink edge) |
| **`#151C28` dark blazer** (`10.7%` IRE) | `1.18:1` (merges; requires heavy neon rim) | `1.73:1` to `2.36:1` (`3:1+` with subtle rim) | `6.40:1` to `11.51:1` (crisp editorial suit pop) |
| **`#FFFFFF` host head** (`100%` IRE) | `20.17:1` ("floating white head" defect) | `9.86:1` to `7.45:1` (ideal broadcast pop) | `2.21:1` to `1.48:1` (relies on `9px` `#0B0F17` ink stroke) |
| **Off-white receipt cards** (`#F8FAFC`) | Harsh blinding pop-in | Illuminated broadcast desk monitor feel | Native clean editorial paper feel |

**60-30-10 warm/cool separation:**
- **60%** cool recessive architectural backdrop (`5600K-6500K` slate-cobalt or mid-slate) so background planes recede naturally.
- **30%** anchor desk, midground panels, and clean UI surfaces.
- **10%** warm key and accent highlights (`3200K-3800K` amber/gold/yellow/cyan) pulling `Host A / Anchor`, `Host B / Skeptical Analyst`, and `#F8FAFC` receipt cards forward. Reduce aggressive neon rim opacity by `~30%` (`0.55-0.70`) when using Option 1, because the lit backdrop already supplies natural silhouette separation.

## 3. YouTube retention, scripting, and algorithm playbook

1. **`0:00-0:13` irony-first cold open:** Open mid-premise on the core contradiction in Sentence 1 and land an ironic twist by `0:13`. Never start with *"Welcome to..."*, channel logos, or throat-clearing before the hook lands.
2. **Setup -> twist -> 3-8 word sting cadence:**
   - Keep factual setups brisk (`10-18` words from `Host A / Anchor`).
   - Follow with a dry `3-8` word deadpan reality check or understatement from `Host B / Skeptical Analyst` (or a narrator cutaway) instead of cramming setup, joke, and legal disclaimer into one 45-word sentence.
   - Use `0.08-0.10s` intra-beat gaps vs. `0.30-0.50s` topic-pivot breaths (`pause_share_pct < 18%`).
   - Cut robotic signposts (*"Story #2"*, *"Moving on to..."*); bridge topics with a `6-12` word thematic callback or a hard cold-cut after a `0.3s` breath on the sting.
   - Paraphrase weak corporate or legal defenses with dry literalism alongside the verified caveat, and replace hype adjectives (*"crazy"*, *"unbelievable"*) with colliding facts.
3. **Plain-English job before proper noun:** Always explain what an unfamiliar acronym or protocol *does* in `4-8` plain words before naming it (for example, *"the robocall-blocking STIR/SHAKEN protocol"*).
4. **Balanced 4-pillar story mix (multi-story news/commentary):** Rotate four distinct story pillars per episode to widen browse appeal and feed distinct Shorts clips:
   - *Viral / Quirky Hook* (immediate curiosity lead)
   - *Major Platform / Consumer Tech* (broad search + mainstream relevance)
   - *Gaming / Creator Culture* (high community comment velocity)
   - *Security / Policy Stakes* (institutional or real-world consequence)
5. **Mandatory 3-Short Related-Video growth funnel:** Slice 3 standalone `9:16` Shorts (`< 59s` each, zero extra TTS or 3D plate cost when reusing main-episode stems and worlds) and point viewers back to the `16:9` master episode via a clear `RELATED VIDEO` CTA band above bottom YouTube Shorts UI chrome (`y <= 1220px`).
6. **A/B/C Test & Compare + 2-Wave Verification Councils:**
   - Ship 3 psychologically distinct thumbnails per `16:9` episode (`references/thumbnail_engineering_mrbeast.md`).
   - Run a **2-Wave Verification Council**: **Wave 1 (Pre-TTS)** checks primary-source freshness, slop, WPM (`140-170`), and `pre_audit_lint.py` (`[TTS_ABBREV_RISK]`, `[HEX_LEAK]`, `[MONOLOGUE_OVER_15S]`); **Wave 2 (Post-TTS)** mandates a full audio listen (`view_file` or chunked `qa_segments/`) to catch neural TTS abbreviation expansions (such as `reps -> representatives`), pronunciation drift, and SFX/punchline sync.
