#!/usr/bin/env python3
"""
[SKELETON] Converter for AutoShare official `.intent` JSON files -> ActivityAtlas v1.0 JSONL.

Provenance & License Notice (per research/05-社区数据资产深挖.md):
- Upstream source: https://joaoapps.com/autoshare/intents/ (109 public `.intent` JSON files)
- Upstream license: Publicly shared without explicit SPDX license.
  IMPORTANT: Do NOT copy upstream prose descriptions verbatim into commercial releases;
  re-verify each Intent on Android and regenerate normalized descriptions/aliases.

Expected Input Format (`.intent` pure JSON file):
{
  "target": "Activity" | "Broadcast" | "Service",
  "appname": "Evernote",
  "name": "New Note",
  "package": "com.evernote",
  "class": "com.evernote.ui.MainActivity",
  "action": "com.evernote.action.CREATE_NEW_NOTE",
  "mimetype": "text/plain",
  "data": "",
  "categories": ["android.intent.category.DEFAULT"],
  "extras": [
    {
      "type": "String" | "Int" | "Long" | "Boolean" | "Float" | "StringArray",
      "key": "android.intent.extra.TITLE",
      "name": "Title",
      "description": "Note title",
      "default": ""
    }
  ]
}

TODOs for implementation:
1. [ ] Fetch or read local directory of downloaded `*.intent` files (`--input-dir`).
2. [ ] Filter `target == "Activity"` (skip Broadcast/Service or map separately in v1.1).
3. [ ] Map AutoShare `extras[].type` (`String`/`Int`/`Long`/`Boolean`/`Float`) to ActivityAtlas
       typed `intent.extras[]` and synthesize safe `am_command_template` with `--es/--ei/--el/--ez/--ef`.
4. [ ] Normalize `package`/`class` into `<pkg>/.<Cls>` component shorthand and shard into `<pkg>.jsonl`.
5. [ ] Emit `confidence=0.60`, `source="dataset_mined"`, and provenance fields pending real-device verification.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROVENANCE = {
    "upstream_repo": "https://joaoapps.com/autoshare/intents/",
    "upstream_license": "UNSPECIFIED-PUBLIC-SHARE (re-verify and rewrite descriptions before release)",
    "collector": "autoshare_to_jsonl",
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="[SKELETON] Convert AutoShare .intent JSON files to ActivityAtlas JSONL.")
    parser.add_argument("--input-dir", type=Path, required=True, help="Directory containing downloaded *.intent JSON files")
    parser.add_argument("--output-dir", type=Path, required=True, help="Output directory for <package>.jsonl shards")
    _ = parser.parse_args(argv)
    raise NotImplementedError(
        f"autoshare_to_jsonl is a v0.1 skeleton. See module docstring for input format & TODOs. Provenance: {PROVENANCE}"
    )


if __name__ == "__main__":
    sys.exit(main())
