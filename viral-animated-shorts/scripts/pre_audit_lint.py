#!/usr/bin/env python3
"""Deterministic pre-render audit linter for shot plans, HTML overlays, and bounding boxes.

Checks 7 deterministic quality & hygiene rules before rendering:
  1. [HEX_LEAK] / [DOM_HEX_LEAK]: raw #RRGGBB CSS hex strings in plan display/visual fields
     (visual_prompt, spatial_layout, chart_spec, on_screen_text, chapter_ribbon) or HTML text nodes.
  2. [ASCII_ARROW] / [DOM_ASCII_ARROW]: literal '->' (excluding HTML comments '-->') in display/visual
     strings or HTML text nodes (use natural phrasing or Unicode '→' in rendered math/code cards).
  3. [ACT_LABEL] / [DOM_ACT_LABEL]: banned '\\bACT\\s*[1-5]\\b' in visual strings or HTML text nodes.
  4. [MONOLOGUE_OVER_15S]: consecutive same-speaker streak > 15.0s in dual-host 16:9 plans
     (approximates duration by expanding multi-digit numbers ~2.2x when duration_sec is absent).
  5. [SUB_STACK]: tactile_sfx == 'sub_impact' paired with sfx_type in ('sub_whoosh', 'soft_thud')
     within 0.30s.
  6. [SAFEZONE_9x16] and [CAPTION_BAND_COLLISION] when --bbox-json is provided.
  7. [TTS_ABBREV_RISK]: unmapped lowercase ambiguous abbreviations (reps, fig/figs, approx, gov, dept)
     in dialogue_or_vo without a tts_text override or tts_pronunciations mapping (shared via tts_and_captions_v2.py).

Examples:
  python3 pre_audit_lint.py --plan shot_plan.json
  python3 pre_audit_lint.py --plan shot_plan.json --html-dir overlays/ --bbox-json bboxes.json
  python3 pre_audit_lint.py shot_plan.json --json
"""

from __future__ import annotations

import argparse
from html.parser import HTMLParser
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from tts_and_captions_v2 import check_tts_abbrev_risks  # noqa: E402

HEX_RE = re.compile(r"#[0-9A-Fa-f]{6}\b")
ASCII_ARROW_RE = re.compile(r"(?<!-)--?>|(?<!-)->")
# More specifically: literal '->' that is NOT part of '-->'
LITERAL_ARROW_RE = re.compile(r"(?<!-)->")
ACT_LABEL_RE = re.compile(r"\bACT\s*[1-5]\b", flags=re.IGNORECASE)
MULTI_DIGIT_RE = re.compile(r"\b\d{2,}\b")

VISUAL_AND_DISPLAY_KEYS = (
    "visual_prompt",
    "spatial_layout",
    "chart_spec",
    "on_screen_text",
    "chapter_ribbon",
)


class _TextNodeExtractor(HTMLParser):
    """Extract visible text nodes from HTML while ignoring <script>, <style>, and comments."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self.text_nodes: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if tag.lower() in ("script", "style"):
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in ("script", "style") and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and data and data.strip():
            self.text_nodes.append(data)


def _iter_strings(obj: Any, path: str = "") -> Iterable[Tuple[str, str]]:
    if isinstance(obj, str):
        if obj.strip():
            yield path, obj
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            yield from _iter_strings(item, f"{path}[{i}]")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            sub_path = f"{path}.{k}" if path else str(k)
            yield from _iter_strings(v, sub_path)


def _estimate_shot_duration_sec(shot: Dict[str, Any]) -> float:
    dur = shot.get("duration_sec")
    if isinstance(dur, (int, float)) and dur > 0:
        return float(dur)
    text = str(shot.get("dialogue_or_vo") or shot.get("tts_text") or "").strip()
    if not text:
        return 0.0
    words = text.split()
    expanded_count = 0.0
    for w in words:
        if MULTI_DIGIT_RE.search(w):
            expanded_count += 2.2
        else:
            expanded_count += 1.0
    # ~155 WPM (~2.58 words/sec) typical 16:9 commentary delivery
    return expanded_count / 2.58


def _is_dual_host_16x9(plan: Dict[str, Any], shots: List[Dict[str, Any]]) -> bool:
    aspect = str(plan.get("aspect_ratio") or "").strip()
    if aspect != "16:9":
        return False
    speakers = set()
    vc = plan.get("voice_cast")
    if isinstance(vc, dict):
        for k in vc:
            sk = str(k).strip().lower()
            if sk:
                speakers.add(sk)
    for sh in shots:
        sp = str(sh.get("speaker") or "").strip().lower()
        if sp:
            speakers.add(sp)
    return len(speakers) >= 2


def _extract_bbox_items(bbox_data: Any) -> List[Dict[str, Any]]:
    if isinstance(bbox_data, list):
        return [x for x in bbox_data if isinstance(x, dict)]
    if isinstance(bbox_data, dict):
        items: List[Dict[str, Any]] = []
        for key in ("boxes", "elements", "items", "detections", "regions"):
            val = bbox_data.get(key)
            if isinstance(val, list):
                items.extend(x for x in val if isinstance(x, dict))
        if items:
            return items
        for k, v in bbox_data.items():
            if isinstance(v, list):
                for entry in v:
                    if isinstance(entry, dict):
                        rec = dict(entry)
                        rec.setdefault("shot_id", k)
                        items.append(rec)
            elif isinstance(v, dict):
                rec = dict(v)
                rec.setdefault("name", k)
                items.append(rec)
        return items
    return []


def _parse_bbox_coords(item: Dict[str, Any]) -> Optional[Tuple[float, float, float, float]]:
    if isinstance(item.get("bbox"), (list, tuple)) and len(item["bbox"]) == 4:
        x1, y1, x2, y2 = (float(v) for v in item["bbox"])
        return x1, y1, x2, y2
    if all(k in item for k in ("x", "y", "width", "height")):
        x = float(item["x"])
        y = float(item["y"])
        return x, y, x + float(item["width"]), y + float(item["height"])
    if all(k in item for k in ("x", "y", "w", "h")):
        x = float(item["x"])
        y = float(item["y"])
        return x, y, x + float(item["w"]), y + float(item["h"])
    if all(k in item for k in ("left", "top", "right", "bottom")):
        return float(item["left"]), float(item["top"]), float(item["right"]), float(item["bottom"])
    if "top" in item and "bottom" in item:
        return 0.0, float(item["top"]), 1080.0, float(item["bottom"])
    if "y1" in item and "y2" in item:
        return float(item.get("x1", 0.0)), float(item["y1"]), float(item.get("x2", 1080.0)), float(item["y2"])
    return None


def lint_plan_and_html(
    plan_path: Path,
    html_dir: Optional[Path] = None,
    bbox_json: Optional[Path] = None,
) -> List[str]:
    """Run all 7 deterministic pre-render audit checks and return human-readable findings."""
    findings: List[str] = []
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    shots = plan.get("shots", []) or []

    # Checks 1, 2, 3 on top-level & per-shot display/visual fields
    plan_targets: List[Tuple[str, Any]] = []
    for k in VISUAL_AND_DISPLAY_KEYS:
        if k in plan and plan[k] is not None:
            plan_targets.append((f"plan.{k}", plan[k]))
    for idx, shot in enumerate(shots):
        sid = str(shot.get("shot_id") or f"shot_{idx + 1:03d}")
        for k in VISUAL_AND_DISPLAY_KEYS:
            if k in shot and shot[k] is not None:
                plan_targets.append((f"{sid}.{k}", shot[k]))

    for loc, val in plan_targets:
        for sub_path, text in _iter_strings(val, loc):
            m_hex = HEX_RE.search(text)
            if m_hex:
                findings.append(
                    f"[HEX_LEAK] {sub_path}: raw CSS hex '{m_hex.group(0)}' found in visual/display text"
                )
            if LITERAL_ARROW_RE.search(text):
                findings.append(
                    f"[ASCII_ARROW] {sub_path}: literal '->' found in visual/display text (replace with natural phrasing or Unicode arrow if appropriate)"
                )
            m_act = ACT_LABEL_RE.search(text)
            if m_act:
                findings.append(
                    f"[ACT_LABEL] {sub_path}: banned act label '{m_act.group(0)}' found in visual/display text"
                )

    # Checks 1, 2, 3 on HTML text nodes if --html-dir provided
    if html_dir is not None:
        if not html_dir.exists():
            findings.append(f"[HTML_DIR_MISSING] {html_dir}: directory does not exist")
        else:
            html_files = sorted(
                p for p in html_dir.rglob("*")
                if p.is_file() and p.suffix.lower() in (".html", ".htm")
            )
            for html_file in html_files:
                parser = _TextNodeExtractor()
                parser.feed(html_file.read_text(encoding="utf-8", errors="replace"))
                parser.close()
                rel = html_file.name
                for node_text in parser.text_nodes:
                    m_hex = HEX_RE.search(node_text)
                    if m_hex:
                        findings.append(
                            f"[DOM_HEX_LEAK] {rel}: raw CSS hex '{m_hex.group(0)}' leaked into visible HTML text node"
                        )
                    if LITERAL_ARROW_RE.search(node_text):
                        findings.append(
                            f"[DOM_ASCII_ARROW] {rel}: literal '->' found in visible HTML text node"
                        )
                    m_act = ACT_LABEL_RE.search(node_text)
                    if m_act:
                        findings.append(
                            f"[DOM_ACT_LABEL] {rel}: banned act label '{m_act.group(0)}' found in visible HTML text node"
                        )

    # Check 4: [MONOLOGUE_OVER_15S] consecutive same-speaker streak > 15.0s in dual-host 16:9 plans
    if _is_dual_host_16x9(plan, shots):
        cur_speaker = ""
        streak_dur = 0.0
        streak_shots: List[str] = []
        reported_streak = False
        for idx, shot in enumerate(shots):
            sid = str(shot.get("shot_id") or f"shot_{idx + 1:03d}")
            sp = str(shot.get("speaker") or "narrator").strip()
            dur = _estimate_shot_duration_sec(shot)
            if sp == cur_speaker:
                streak_dur += dur
                streak_shots.append(sid)
            else:
                if cur_speaker and streak_dur > 15.0 and not reported_streak:
                    findings.append(
                        f"[MONOLOGUE_OVER_15S] speaker '{cur_speaker}' runs {streak_dur:.2f}s (> 15.0s) across {', '.join(streak_shots)}"
                    )
                cur_speaker = sp
                streak_dur = dur
                streak_shots = [sid]
                reported_streak = False
            if streak_dur > 15.0 and not reported_streak:
                findings.append(
                    f"[MONOLOGUE_OVER_15S] speaker '{cur_speaker}' runs {streak_dur:.2f}s (> 15.0s) across {', '.join(streak_shots)}"
                )
                reported_streak = True

    # Check 5: [SUB_STACK] tactile_sfx == "sub_impact" + sfx_type in ("sub_whoosh", "soft_thud") within 0.30s
    cursor = 0.0
    sub_impact_events: List[Tuple[float, str]] = []
    sfx_sub_events: List[Tuple[float, str, str]] = []
    for idx, shot in enumerate(shots):
        sid = str(shot.get("shot_id") or f"shot_{idx + 1:03d}")
        shot_start = float(shot["start_sec"]) if isinstance(shot.get("start_sec"), (int, float)) else cursor
        dur = _estimate_shot_duration_sec(shot)
        post_gap = float(shot.get("post_gap_sec") or 0.0)
        tactile = str(shot.get("tactile_sfx") or "").strip().lower()
        sfx = str(shot.get("sfx_type") or "").strip().lower()
        if tactile == "sub_impact":
            t_tact = shot_start + float(shot.get("tactile_offset_sec") or 0.0)
            sub_impact_events.append((t_tact, sid))
        if sfx in ("sub_whoosh", "soft_thud"):
            t_sfx = shot_start + float(shot.get("sfx_offset_sec") or 0.0)
            sfx_sub_events.append((t_sfx, sid, sfx))
        cursor = shot_start + dur + max(0.0, post_gap)

    seen_stacks: set = set()
    for t_imp, sid_imp in sub_impact_events:
        for t_sfx, sid_sfx, sfx_name in sfx_sub_events:
            if abs(t_imp - t_sfx) <= 0.30:
                key = (sid_imp, sid_sfx, sfx_name)
                if key not in seen_stacks:
                    seen_stacks.add(key)
                    findings.append(
                        f"[SUB_STACK] {sid_imp} tactile_sfx='sub_impact' (@{t_imp:.2f}s) collides with {sid_sfx} sfx_type='{sfx_name}' (@{t_sfx:.2f}s, delta={abs(t_imp - t_sfx):.2f}s <= 0.30s)"
                    )

    # Check 6: [SAFEZONE_9x16] and [CAPTION_BAND_COLLISION] when --bbox-json is provided
    if bbox_json is not None:
        bbox_data = json.loads(bbox_json.read_text(encoding="utf-8"))
        for idx, item in enumerate(_extract_bbox_items(bbox_data)):
            coords = _parse_bbox_coords(item)
            if coords is None:
                continue
            _, top, _, bottom = coords
            role = str(item.get("role") or item.get("id") or item.get("name") or item.get("class") or item.get("type") or "").strip().lower()
            loc = str(item.get("shot_id") or f"bbox[{idx}]")
            label = role or loc
            if role in ("cta_arrow", "host_bust") and bottom > 1300.0:
                findings.append(
                    f"[SAFEZONE_9x16] {loc} ({label}): bottom={bottom:.1f} > 1300"
                )
            if role != "caption_scrim" and max(top, 1320.0) < min(bottom, 1515.0):
                findings.append(
                    f"[CAPTION_BAND_COLLISION] {loc} ({label}): box y=[{top:.1f}, {bottom:.1f}] intrudes into caption band y=[1320, 1515]"
                )

    # Check 7: [TTS_ABBREV_RISK] shared helper from tts_and_captions_v2.py
    for iss in check_tts_abbrev_risks(plan):
        findings.append(
            f"[{iss['code']}] {iss['shot_id']}: '{iss['match']}' -> '{iss['suggestion']}' ({iss['reason']})"
        )

    return findings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run deterministic v4.3 pre-render audit checks on shot_plan.json, HTML overlays, and bounding boxes."
    )
    parser.add_argument("plan_pos", nargs="?", default=None, help="Path to shot_plan.json (positional alternative to --plan).")
    parser.add_argument("--plan", default=None, help="Path to shot_plan.json.")
    parser.add_argument("--html-dir", default=None, help="Optional directory containing HTML overlay files to inspect.")
    parser.add_argument("--bbox-json", default=None, help="Optional JSON file containing 9:16 bounding boxes to audit.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    args = parser.parse_args()

    raw_plan = args.plan or args.plan_pos
    if not raw_plan:
        parser.error("Provide --plan <shot_plan.json> or positional <shot_plan.json>")

    plan_path = Path(raw_plan)
    if not plan_path.is_file():
        print(f"Error: plan file not found: {plan_path}", file=sys.stderr)
        return 1

    html_dir = Path(args.html_dir) if args.html_dir else None
    bbox_json = Path(args.bbox_json) if args.bbox_json else None
    if bbox_json is not None and not bbox_json.is_file():
        print(f"Error: bbox JSON file not found: {bbox_json}", file=sys.stderr)
        return 1

    findings = lint_plan_and_html(plan_path, html_dir=html_dir, bbox_json=bbox_json)
    if args.json:
        print(json.dumps({"passed": len(findings) == 0, "count": len(findings), "findings": findings}, indent=2))
    else:
        if findings:
            for item in findings:
                print(item)
            print(f"Pre-audit lint failed: {len(findings)} finding(s).", file=sys.stderr)
        else:
            print("Pre-audit lint passed: 0 findings.")

    return 0 if not findings else 1


if __name__ == "__main__":
    raise SystemExit(main())
