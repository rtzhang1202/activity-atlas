#!/usr/bin/env python3
"""
[SKELETON] Converter for MobileViews (`mllmTeam/MobileViews`) -> ActivityAtlas v1.0 JSONL.

Provenance & License Notice (per research/04-学术成果深挖.md):
- HuggingFace data: https://huggingface.co/datasets/mllmTeam/MobileViews
- Paper:            arXiv:2409.14337 (600K–1.2M screens across 20K–30K Android apps)
- Upstream license: MIT License

Expected Input Format (`MobileViews_Apps_CompleteTraces`):
- Per-app trace directory containing DroidBot outputs:
  - `state_<timestamp>.json`: includes `foreground_activity` (or `package` + `activity`), `views[]`
  - `window_dump_<timestamp>.xml`: Android uiautomator XML hierarchy (ActionBar/Toolbar texts)
  - `screen_<timestamp>.jpg`: representative screenshot for optional VLM summarization

TODOs for implementation:
1. [ ] Stream-scan `state_*.json` shards and deduplicate unique `(package, activity)` pairs.
2. [ ] Extract top-bar title / prominent visible texts from `views[]` and `window_dump_*.xml`
       to form zero-cost baseline semantic candidates.
3. [ ] Filter out launcher/crash/SDK/ad activities using shared denylist rules (per research/02).
4. [ ] Optional pluggable VLM hook (`--vlm-provider`) to summarize representative `.jpg` screenshots
       into normalized `label`, `aliases`, `category`, and `description`.
5. [ ] Emit T2 unverified candidates (`source="dataset_mined"`, `confidence=0.55`,
       `preconditions=["unverified_cold_start"]`) because MobileViews traces do NOT prove cold-start
       launchability via `am start`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROVENANCE = {
    "upstream_repo": "https://huggingface.co/datasets/mllmTeam/MobileViews",
    "upstream_license": "MIT",
    "collector": "mobileviews_to_jsonl",
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="[SKELETON] Convert MobileViews traces to ActivityAtlas v1.0 JSONL.")
    parser.add_argument("--traces-dir", type=Path, required=True, help="Root directory of extracted MobileViews app traces")
    parser.add_argument("--output-dir", type=Path, required=True, help="Output directory for <package>.jsonl shards")
    parser.add_argument("--top-apps", type=int, default=200, help="Limit conversion to top N apps by trace coverage")
    _ = parser.parse_args(argv)
    raise NotImplementedError(
        f"mobileviews_to_jsonl is a v0.1 skeleton. See module docstring for input format & TODOs. Provenance: {PROVENANCE}"
    )


if __name__ == "__main__":
    sys.exit(main())
