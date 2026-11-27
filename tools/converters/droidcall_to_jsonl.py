#!/usr/bin/env python3
"""
[SKELETON] Converter for DroidCall (`UbiquitousLearning/DroidCall`) -> ActivityAtlas v1.0 JSONL.

Provenance & License Notice (per research/04-学术成果深挖.md & 05-社区数据资产深挖.md):
- Upstream repo:    https://github.com/UbiquitousLearning/DroidCall
- HuggingFace data: https://huggingface.co/datasets/mllmTeam/DroidCall
- Paper:            arXiv:2412.00402
- Upstream license: Apache-2.0 (verified on HuggingFace dataset card; commercially friendly)

Expected Input Format (`annotated_api.jsonl` / `api.jsonl` + `instructions.jsonl`):
- Each line in `api.jsonl` describes an Android system or 3P Intent function signature:
  {
    "name": "set_alarm",
    "intent_action": "android.intent.action.SET_ALARM",
    "package": "com.android.deskclock",  # optional for implicit system intents
    "parameters": {
      "hour": {"type": "int", "extra_key": "android.intent.extra.alarm.HOUR", "required": true},
      "minutes": {"type": "int", "extra_key": "android.intent.extra.alarm.MINUTES", "required": true},
      "message": {"type": "string", "extra_key": "android.intent.extra.alarm.MESSAGE", "required": false}
    },
    "docstring": "Set an alarm at a specified time."
  }
- `instructions.jsonl` supplies natural-language user utterances paired with function calls.

TODOs for implementation:
1. [ ] Parse `annotated_api.jsonl` / `api.jsonl` and map implicit Android system Intents to
       `action_type="intent"`, `exported=true`, `requires_privilege="none"`.
2. [ ] Map DroidCall parameter definitions into ActivityAtlas typed `intent.extras[]` (`in: "extra"`)
       and render validated `am_command_template` using `--es/--ei/--el/--ez/--ef`.
3. [ ] Aggregate high-frequency user utterances from `instructions.jsonl` into `aliases[]`
       (deduplicated & capped) to boost bilingual search recall.
4. [ ] Shard system-generic Intents under `android.system.jsonl` (or target package when pinned)
       with `confidence=0.65` pending Android 14/15 device verification.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROVENANCE = {
    "upstream_repo": "https://huggingface.co/datasets/mllmTeam/DroidCall",
    "upstream_license": "Apache-2.0",
    "collector": "droidcall_to_jsonl",
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="[SKELETON] Convert DroidCall JSONL to ActivityAtlas v1.0 JSONL.")
    parser.add_argument("--api-jsonl", type=Path, required=True, help="Path to DroidCall annotated_api.jsonl / api.jsonl")
    parser.add_argument("--instructions-jsonl", type=Path, default=None, help="Optional instructions.jsonl for alias mining")
    parser.add_argument("--output-dir", type=Path, required=True, help="Output directory for <package>.jsonl shards")
    _ = parser.parse_args(argv)
    raise NotImplementedError(
        f"droidcall_to_jsonl is a v0.1 skeleton. See module docstring for input format & TODOs. Provenance: {PROVENANCE}"
    )


if __name__ == "__main__":
    sys.exit(main())
