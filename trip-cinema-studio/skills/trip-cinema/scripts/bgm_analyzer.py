#!/usr/bin/env python3
"""Backward-compatible wrapper delegating all BGM commands to `trip-music-librosa/scripts/librosa_music_lab.py`.

Preserves existing CLI paths (`analyze`, `stitch-preview`, `catalog`, `find-bridge`,
`loop-points`, `structure`) while keeping a single librosa music engine across the plugin.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

_LAB_PATH = Path(__file__).resolve().parents[2] / "trip-music-librosa" / "scripts" / "librosa_music_lab.py"


def _load_music_lab() -> Any:
    if not _LAB_PATH.is_file():
        raise FileNotFoundError(f"Expected librosa_music_lab.py at {_LAB_PATH}")
    spec = importlib.util.spec_from_file_location("trip_music_librosa_lab", _LAB_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load {_LAB_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_lab = _load_music_lab()
CC0_CATALOG = _lab.CC0_CATALOG
LYRIA_PRESETS = _lab.LYRIA_PRESETS
compatible_camelot_codes = _lab.compatible_camelot_codes
analyze_bgm = _lab.analyze_bgm
stitch_preview = _lab.stitch_preview
main = _lab.main

if __name__ == "__main__":
    raise SystemExit(main())
