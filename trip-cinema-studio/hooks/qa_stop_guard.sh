#!/usr/bin/env bash
set -euo pipefail

# Stop hook guard: prevents premature stop if a final render exists in ./work/ or ./output/
# without recorded QA verification, while respecting continuationActive to avoid loops.

INPUT="$(cat)"
if [[ -z "${INPUT// }" ]] || ! command -v jq >/dev/null 2>&1; then
  echo '{}'
  exit 0
fi

CONTINUATION_ACTIVE="$(printf '%s' "$INPUT" | jq -r '.continuationActive // false' 2>/dev/null || echo "false")"
if [[ "$CONTINUATION_ACTIVE" == "true" ]]; then
  echo '{}'
  exit 0
fi

TERM_REASON="$(printf '%s' "$INPUT" | jq -r '.terminationReason // "NO_TOOL_CALL"' 2>/dev/null || echo "NO_TOOL_CALL")"
if [[ "$TERM_REASON" != "NO_TOOL_CALL" ]]; then
  echo '{}'
  exit 0
fi

CWD="$(printf '%s' "$INPUT" | jq -r '.cwd // "."' 2>/dev/null || echo ".")"
QA_FLAG="${CWD}/work/qa_passed.flag"

shopt -s nullglob
CANDIDATES=(
  "${CWD}/output/"*.mp4
  "${CWD}/work/"*master*.mp4
  "${CWD}/work/final_trip.mp4"
  "${CWD}/work/trip_master_1080p.mp4"
  "${CWD}/work/trip_master_4k.mp4"
  "${CWD}/output/trip_cinema.mp4"
  "${CWD}/output/final_trip.mp4"
)
shopt -u nullglob

NEWEST_MP4=""
for mp4 in "${CANDIDATES[@]}"; do
  [[ -f "$mp4" ]] || continue
  if [[ -z "$NEWEST_MP4" || "$mp4" -nt "$NEWEST_MP4" ]]; then
    NEWEST_MP4="$mp4"
  fi
done

if [[ -z "$NEWEST_MP4" ]]; then
  echo '{}'
  exit 0
fi

if [[ ! -f "$QA_FLAG" ]]; then
  jq -nc --arg mp4 "$NEWEST_MP4" \
    '{decision:"continue",reason:("A rendered MP4 exists (" + $mp4 + "), but ./work/qa_passed.flag is missing. Run render_trip.py --extract-qa --edl (or macos_extract_qa.jxa), inspect qa_video_alignment.jpg, qa_chapter_cards.jpg, qa_collages.jpg, qa_transitions.jpg, qa_metrics.json, qa_sheet_*.jpg, and <=60s chunks, complete the 4-persona review panel (director, cinematographer, family_member, audio_director), and write ./work/qa_passed.flag once verified.")}'
  exit 0
fi

if [[ "$NEWEST_MP4" -nt "$QA_FLAG" ]]; then
  jq -nc --arg mp4 "$NEWEST_MP4" \
    '{decision:"continue",reason:("Rendered MP4 (" + $mp4 + ") is newer than ./work/qa_passed.flag (stale QA sign-off). Re-run --extract-qa --edl, re-inspect all QA artifacts and <=60s chunks, complete the 4-persona review panel, and update ./work/qa_passed.flag once verified.")}'
  exit 0
fi

# When qa_passed.flag is valid JSON with .verdicts, require all 4 post-render personas to equal "PASS"
if jq -e 'type == "object" and (.verdicts | type == "object")' "$QA_FLAG" >/dev/null 2>&1; then
  VERDICT_ISSUES="$(jq -r '
    ["director", "cinematographer", "family_member", "audio_director"] as $req
    | [ $req[] as $p | (.verdicts[$p] // "MISSING") as $v | select($v != "PASS") | ($p + "=" + ($v | tostring)) ]
    | join(", ")
  ' "$QA_FLAG" 2>/dev/null || echo "")"
  if [[ -n "$VERDICT_ISSUES" ]]; then
    jq -nc --arg mp4 "$NEWEST_MP4" --arg issues "$VERDICT_ISSUES" \
      '{decision:"continue",reason:("QA sign-off in ./work/qa_passed.flag for " + $mp4 + " is incomplete or failed: " + $issues + ". All 4 post-render verdicts (director, cinematographer, family_member, audio_director) must equal \"PASS\" before stopping.")}'
    exit 0
  fi
fi

# Inspect ./work/qa_metrics.json (or ./work/qa/qa_metrics.json) when present
QA_METRICS=""
for cand_m in "${CWD}/work/qa_metrics.json" "${CWD}/work/qa/qa_metrics.json"; do
  [[ -f "$cand_m" ]] || continue
  if [[ -z "$QA_METRICS" || "$cand_m" -nt "$QA_METRICS" ]]; then
    QA_METRICS="$cand_m"
  fi
done

if [[ -n "$QA_METRICS" ]]; then
  if [[ "$NEWEST_MP4" -nt "$QA_METRICS" ]]; then
    jq -nc --arg mp4 "$NEWEST_MP4" --arg qm "$QA_METRICS" \
      '{decision:"continue",reason:("Rendered MP4 (" + $mp4 + ") is newer than " + $qm + " (stale QA metrics). Re-run render_trip.py --extract-qa --edl to refresh qa_metrics.json before stopping.")}'
    exit 0
  fi

  FLAGGED_COUNT="$(jq -r '.summary.flagged_count // 0' "$QA_METRICS" 2>/dev/null || echo "0")"
  DRIFT_FLAG="$(jq -r '.drift_flag // false' "$QA_METRICS" 2>/dev/null || echo "false")"
  SAMPLE_RATE="$(jq -r 'if .audio_sample_rate_hz == null then "" else (.audio_sample_rate_hz | tostring) end' "$QA_METRICS" 2>/dev/null || echo "")"

  METRIC_ISSUES=()
  if [[ "$FLAGGED_COUNT" =~ ^[0-9]+$ ]] && (( FLAGGED_COUNT > 0 )); then
    METRIC_ISSUES+=("summary.flagged_count=${FLAGGED_COUNT} (>0)")
  fi
  if [[ "$DRIFT_FLAG" == "true" ]]; then
    METRIC_ISSUES+=("drift_flag=true")
  fi
  if [[ -n "$SAMPLE_RATE" && "$SAMPLE_RATE" != "48000" ]]; then
    METRIC_ISSUES+=("audio_sample_rate_hz=${SAMPLE_RATE} (expected 48000)")
  fi

  if (( ${#METRIC_ISSUES[@]} > 0 )); then
    JOINED_ISSUES="$(IFS='; '; printf '%s' "${METRIC_ISSUES[*]}")"
    jq -nc --arg qm "$QA_METRICS" --arg issues "$JOINED_ISSUES" \
      '{decision:"continue",reason:("Broadcast QA telemetry check failed in " + $qm + ": " + $issues + ". Fix the flagged visual/audio/sync issues, re-render, re-run --extract-qa --edl, and re-verify before stopping.")}'
    exit 0
  fi
fi

echo '{}'
