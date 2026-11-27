#!/usr/bin/env python3
"""
Converter for Google `google/mobile-actions` (FunctionGemma official dataset) -> ActivityAtlas v1.0 JSONL.

Provenance & License Notice (per research/05-社区数据资产深挖.md):
- HuggingFace data: https://huggingface.co/datasets/google/mobile-actions
- Upstream license: CC-BY-4.0 (attribution preserved)
- Streams `dataset.jsonl` (25.7 MB) to extract Android OS system tool JSON Schemas and mine
  high-signal natural-language trigger phrases into `aliases[]`.
- Note: `turn_on_flashlight` and `turn_off_flashlight` are Android CameraManager hardware APIs
  without a standard `am start` Activity Intent and are therefore skipped with counts reported.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

DEFAULT_UPSTREAM_REPO = "https://huggingface.co/datasets/google/mobile-actions"
DEFAULT_UPSTREAM_LICENSE = "CC-BY-4.0"
DEFAULT_IMPORTED_AT = "2026-11-28T00:00:00Z"
COLLECTOR_NAME = "mobile_actions_to_jsonl"

TOOL_TO_INTENT: dict[str, dict[str, Any]] = {
    "open_wifi_settings": {
        "package": "com.android.settings",
        "action": "android.settings.WIFI_SETTINGS",
        "data_uri": None,
        "label": "Wi-Fi 设置",
        "aliases": ["打开Wi-Fi设置", "无线网络设置", "open wifi settings", "wifi settings"],
        "category": "system.settings",
        "am_cmd": "am start -a android.settings.WIFI_SETTINGS",
        "param_map": {},
    },
    "create_calendar_event": {
        "package": "android.system",
        "action": "android.intent.action.INSERT",
        "data_uri": "content://com.android.calendar/events",
        "label": "新建日历日程",
        "aliases": ["创建日程", "添加日历事件", "create calendar event"],
        "category": "system.calendar",
        "am_cmd": 'am start -a android.intent.action.INSERT -d "content://com.android.calendar/events" --es title "{title}"',
        "param_map": {
            "title": ("title", "extra", "string"),
            "datetime": ("beginTime", "extra", "string"),
        },
    },
    "show_map": {
        "package": "android.system",
        "action": "android.intent.action.VIEW",
        "data_uri": "geo:0,0?q={query}",
        "label": "地图查看位置",
        "aliases": ["打开地图", "地图显示位置", "show map", "map location"],
        "category": "navigation.search",
        "am_cmd": 'am start -a android.intent.action.VIEW -d "geo:0,0?q={query}"',
        "param_map": {
            "query": ("query", "uri", "string"),
        },
    },
    "send_email": {
        "package": "android.system",
        "action": "android.intent.action.SENDTO",
        "data_uri": "mailto:{to}",
        "label": "发送电子邮件",
        "aliases": ["发邮件", "发送邮件", "send email"],
        "category": "system.communication",
        "am_cmd": 'am start -a android.intent.action.SENDTO -d "mailto:{to}" --es android.intent.extra.SUBJECT "{subject}" --es android.intent.extra.TEXT "{body}"',
        "param_map": {
            "to": ("to", "uri", "string"),
            "subject": ("android.intent.extra.SUBJECT", "extra", "string"),
            "body": ("android.intent.extra.TEXT", "extra", "string"),
        },
    },
    "create_contact": {
        "package": "android.system",
        "action": "android.intent.action.INSERT",
        "data_uri": "content://com.android.contacts/contacts",
        "label": "新建联系人",
        "aliases": ["添加联系人", "创建联系人", "create contact"],
        "category": "system.contacts",
        "am_cmd": 'am start -a android.intent.action.INSERT -t vnd.android.cursor.dir/contact --es name "{first_name} {last_name}" --es phone "{phone_number}" --es email "{email}"',
        "param_map": {
            "first_name": ("name", "extra", "string"),
            "phone_number": ("phone", "extra", "string"),
            "email": ("email", "extra", "string"),
        },
    },
}

HARDWARE_ONLY_TOOLS = {"turn_on_flashlight", "turn_off_flashlight"}


def convert_mobile_actions(
    input_jsonl: Path,
    output_dir: Path,
    max_aliases_per_tool: int = 5,
    upstream_repo: str = DEFAULT_UPSTREAM_REPO,
    upstream_license: str = DEFAULT_UPSTREAM_LICENSE,
    updated_at: str = DEFAULT_IMPORTED_AT,
) -> dict[str, Any]:
    tool_schemas: dict[str, dict[str, Any]] = {}
    mined_utterances: dict[str, list[str]] = defaultdict(list)
    rows_scanned = 0

    with input_jsonl.open("r", encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s:
                continue
            rows_scanned += 1
            row = json.loads(s)
            if not tool_schemas:
                for t in row.get("tools") or []:
                    fn = t.get("function") or t
                    fname = fn.get("name")
                    if fname:
                        tool_schemas[fname] = fn

            # Extract concise user utterance paired with a single tool call
            messages = row.get("messages") or []
            user_text = ""
            called_tools: list[str] = []
            for m in messages:
                role = m.get("role")
                if role == "user" and not user_text:
                    user_text = str(m.get("content") or "").strip()
                elif role == "assistant":
                    for tc in m.get("tool_calls") or []:
                        fn = tc.get("function") or {}
                        if fn.get("name"):
                            called_tools.append(fn["name"])
            if user_text and len(user_text) <= 48 and len(called_tools) == 1:
                tname = called_tools[0]
                if tname in TOOL_TO_INTENT and len(mined_utterances[tname]) < max_aliases_per_tool:
                    if user_text not in mined_utterances[tname]:
                        mined_utterances[tname].append(user_text)

    by_pkg: dict[str, dict[str, dict[str, Any]]] = {}
    skipped_hardware = [t for t in sorted(tool_schemas.keys()) if t in HARDWARE_ONLY_TOOLS]

    for tname, spec in TOOL_TO_INTENT.items():
        fn = tool_schemas.get(tname) or {}
        props = ((fn.get("parameters") or {}).get("properties")) or {}
        req_set = set((fn.get("parameters") or {}).get("required") or [])

        extras: list[dict[str, Any]] = []
        for pname, (ex_key, in_loc, ex_type) in spec["param_map"].items():
            pmeta = props.get(pname) or {}
            extras.append(
                {
                    "key": ex_key,
                    "in": in_loc,
                    "type": ex_type,
                    "required": pname in req_set,
                    "default": None,
                    "description": str(pmeta.get("description") or pname),
                }
            )

        pkg = spec["package"]
        rec_id = f"{pkg}#mobile_actions_{tname}"
        aliases = list(dict.fromkeys([*spec["aliases"], *mined_utterances.get(tname, [])]))
        app_names = ["系统设置", "设置", "Settings"] if pkg == "com.android.settings" else ["Android 系统", "系统工具", "Android System"]
        rec = {
            "schema_version": "1.0",
            "id": rec_id,
            "package": pkg,
            "activity": None,
            "component": None,
            "app_names": app_names,
            "label": spec["label"],
            "aliases": [a for a in aliases if a != spec["label"]],
            "category": spec["category"],
            "description": f"{spec['label']}（{fn.get('description') or tname}；来源：google/mobile-actions）。",
            "post_launch_hint": "",
            "action_type": "intent",
            "intent": {
                "action": spec["action"],
                "data_uri_template": spec["data_uri"],
                "flags": ["FLAG_ACTIVITY_NEW_TASK"],
                "extras": extras,
                "am_command_template": spec["am_cmd"],
            },
            "deep_link": None,
            "exported": True,
            "requires_privilege": "none",
            "compatibility": {
                "region": "GLOBAL",
                "android_api_min": 21,
                "app_version_min": None,
                "app_version_max": None,
                "verified_versions": [],
                "preconditions": [],
            },
            "confidence": 0.65,
            "provenance": {
                "source": "dataset_mined",
                "source_repo": upstream_repo,
                "license": upstream_license,
                "collector": COLLECTOR_NAME,
                "importedAt": updated_at,
                "updatedAt": updated_at,
                "verified_count": 0,
                "failure_count": 0,
                "contributors": [COLLECTOR_NAME],
                "upstream_repo": upstream_repo,
                "upstream_license": upstream_license,
                "attribution": "Derived from Google mobile-actions dataset (CC-BY-4.0).",
            },
        }
        by_pkg.setdefault(pkg, {})[rec_id] = rec

    output_dir.mkdir(parents=True, exist_ok=True)
    written_files: list[str] = []
    total_records = 0
    for pkg in sorted(by_pkg.keys()):
        out_file = output_dir / f"{pkg}.jsonl"
        recs = [by_pkg[pkg][k] for k in sorted(by_pkg[pkg].keys())]
        with out_file.open("w", encoding="utf-8") as f:
            for rec in recs:
                f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
        written_files.append(str(out_file))
        total_records += len(recs)

    return {
        "upstream_repo": upstream_repo,
        "upstream_license": upstream_license,
        "rows_scanned": rows_scanned,
        "packages_written": len(written_files),
        "records_written": total_records,
        "skipped_hardware_only_tools": skipped_hardware,
        "files": written_files,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Convert google/mobile-actions JSONL to ActivityAtlas v1.0 JSONL.")
    parser.add_argument("--input", type=Path, required=True, help="Path to mobile-actions dataset.jsonl")
    parser.add_argument("--output-dir", type=Path, required=True, help="Output directory for <package>.jsonl shards")
    parser.add_argument("--source-repo", default=DEFAULT_UPSTREAM_REPO)
    parser.add_argument("--license", default=DEFAULT_UPSTREAM_LICENSE)
    parser.add_argument("--imported-at", default=DEFAULT_IMPORTED_AT)
    args = parser.parse_args(argv)

    summary = convert_mobile_actions(
        input_jsonl=args.input,
        output_dir=args.output_dir,
        upstream_repo=args.source_repo,
        upstream_license=args.license,
        updated_at=args.imported_at,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
