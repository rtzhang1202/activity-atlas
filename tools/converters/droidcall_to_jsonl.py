#!/usr/bin/env python3
"""
Converter for DroidCall (`mllmTeam/DroidCall` / `UbiquitousLearning/DroidCall`) -> ActivityAtlas v1.0 JSONL.

Provenance & License Notice (per research/04-学术成果深挖.md & 05-社区数据资产深挖.md):
- Upstream repo:    https://github.com/UbiquitousLearning/DroidCall
- HuggingFace data: https://huggingface.co/datasets/mllmTeam/DroidCall
- Paper:            arXiv:2412.00402
- Upstream license: Apache-2.0 (verified on HuggingFace dataset card; commercially friendly)
- Confidence tier:  Medium (`0.65` for standard Android OS implicit Intents pending target-device verification).

Supports both:
- Real HuggingFace `annotated_api.jsonl` / GitHub `data/api.jsonl` (`{name, description, arguments}`)
- Optional `DroidCall_test.jsonl` / `instructions.jsonl` for mining English trigger phrases into `aliases[]`
- Direct custom `api.jsonl` with explicit `intent_action` & `parameters` keys.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

DEFAULT_UPSTREAM_REPO = "https://huggingface.co/datasets/mllmTeam/DroidCall"
DEFAULT_UPSTREAM_LICENSE = "Apache-2.0"
DEFAULT_IMPORTED_AT = "2026-11-28T00:00:00Z"
COLLECTOR_NAME = "droidcall_to_jsonl"

_SHELL_UNSAFE_RE = re.compile(r"(;|&&|\|\||\||`|\$\(|\n|\r)")

# Standard Android Settings sub-screens exposed by DroidCall's `open_settings(setting_type)`
OPEN_SETTINGS_VARIANTS: list[tuple[str, str, str, list[str]]] = [
    ("general", "android.settings.SETTINGS", "系统设置首页", ["系统设置", "设置", "general settings", "open settings"]),
    ("wireless", "android.settings.WIRELESS_SETTINGS", "无线和网络设置", ["无线网络设置", "网络设置", "wireless settings"]),
    ("airplane_mode", "android.settings.AIRPLANE_MODE_SETTINGS", "飞行模式设置", ["飞行模式", "airplane mode", "flight mode"]),
    ("wifi", "android.settings.WIFI_SETTINGS", "Wi-Fi 设置", ["无线网络", "连wifi", "wifi settings"]),
    ("apn", "android.settings.APN_SETTINGS", "APN 接入点设置", ["接入点设置", "apn settings", "移动网络接入点"]),
    ("bluetooth", "android.settings.BLUETOOTH_SETTINGS", "蓝牙设置", ["蓝牙", "打开蓝牙", "bluetooth settings"]),
    ("date", "android.settings.DATE_SETTINGS", "日期和时间设置", ["时间设置", "日期设置", "date and time settings"]),
    ("locale", "android.settings.LOCALE_SETTINGS", "语言设置", ["语言和地区", "切换语言", "locale settings", "language settings"]),
    ("input_method", "android.settings.INPUT_METHOD_SETTINGS", "输入法设置", ["键盘设置", "输入法", "input method settings"]),
    ("display", "android.settings.DISPLAY_SETTINGS", "显示和亮度设置", ["屏幕亮度", "显示设置", "display settings"]),
    ("security", "android.settings.SECURITY_SETTINGS", "安全与隐私设置", ["安全设置", "security settings"]),
    ("location", "android.settings.LOCATION_SOURCE_SETTINGS", "位置信息设置", ["定位设置", "GPS设置", "location settings"]),
    ("internal_storage", "android.settings.INTERNAL_STORAGE_SETTINGS", "存储空间设置", ["存储设置", "内部存储", "storage settings"]),
    ("memory_card", "android.settings.MEMORY_CARD_SETTINGS", "存储卡设置", ["SD卡设置", "memory card settings"]),
]

# Mapping from DroidCall canonical function names to Android Intent spec + bilingual metadata
DROIDCALL_INTENT_MAP: dict[str, dict[str, Any]] = {
    "ACTION_SET_ALARM": {
        "package": "android.system",
        "action": "android.intent.action.SET_ALARM",
        "label": "设置闹钟",
        "aliases": ["闹钟", "定闹钟", "新建闹钟", "set alarm", "naozhong"],
        "category": "system.clock",
        "extra_keys": {
            "EXTRA_HOUR": ("android.intent.extra.alarm.HOUR", "int"),
            "EXTRA_MINUTES": ("android.intent.extra.alarm.MINUTES", "int"),
            "EXTRA_MESSAGE": ("android.intent.extra.alarm.MESSAGE", "string"),
            "EXTRA_VIBRATE": ("android.intent.extra.alarm.VIBRATE", "boolean"),
            "EXTRA_SKIP_UI": ("android.intent.extra.alarm.SKIP_UI", "boolean"),
            "EXTRA_RINGTONE": ("android.intent.extra.alarm.RINGTONE", "string"),
        },
        "am_cmd": 'am start -a android.intent.action.SET_ALARM --ei android.intent.extra.alarm.HOUR {hour} --ei android.intent.extra.alarm.MINUTES {minutes}',
    },
    "ACTION_SET_TIMER": {
        "package": "android.system",
        "action": "android.intent.action.SET_TIMER",
        "label": "设置倒计时",
        "aliases": ["计时器", "倒计时", "定时器", "set timer", "daojishi"],
        "category": "system.clock",
        "extra_keys": {
            "duration": ("android.intent.extra.alarm.LENGTH", "int"),
            "EXTRA_MESSAGE": ("android.intent.extra.alarm.MESSAGE", "string"),
            "EXTRA_SKIP_UI": ("android.intent.extra.alarm.SKIP_UI", "boolean"),
        },
        "am_cmd": "am start -a android.intent.action.SET_TIMER --ei android.intent.extra.alarm.LENGTH {seconds}",
    },
    "ACTION_SHOW_ALARMS": {
        "package": "android.system",
        "action": "android.intent.action.SHOW_ALARMS",
        "label": "查看闹钟列表",
        "aliases": ["闹钟列表", "所有闹钟", "查看闹钟", "show alarms"],
        "category": "system.clock",
        "am_cmd": "am start -a android.intent.action.SHOW_ALARMS",
    },
    "ACTION_INSERT_EVENT": {
        "package": "android.system",
        "action": "android.intent.action.INSERT",
        "data_uri": "content://com.android.calendar/events",
        "label": "新建日历日程",
        "aliases": ["新建日程", "添加日程", "日历事件", "日历提醒", "create calendar event", "insert event"],
        "category": "system.calendar",
        "extra_keys": {
            "TITLE": ("title", "string"),
            "DESCRIPTION": ("description", "string"),
            "EVENT_LOCATION": ("eventLocation", "string"),
            "EXTRA_EVENT_ALL_DAY": ("allDay", "boolean"),
            "EXTRA_EVENT_BEGIN_TIME": ("beginTime", "long"),
            "EXTRA_EVENT_END_TIME": ("endTime", "long"),
        },
        "am_cmd": 'am start -a android.intent.action.INSERT -d "content://com.android.calendar/events" --es title "{title}"',
    },
    "ACTION_IMAGE_CAPTURE": {
        "package": "android.system",
        "action": "android.media.action.IMAGE_CAPTURE",
        "label": "相机拍照",
        "aliases": ["拍照", "拍照片", "打开相机拍照", "image capture", "take photo"],
        "category": "media.camera",
        "am_cmd": "am start -a android.media.action.IMAGE_CAPTURE",
    },
    "ACTION_VIDEO_CAPTURE": {
        "package": "android.system",
        "action": "android.media.action.VIDEO_CAPTURE",
        "label": "相机录像",
        "aliases": ["录像", "拍视频", "录制视频", "video capture", "record video"],
        "category": "media.camera",
        "am_cmd": "am start -a android.media.action.VIDEO_CAPTURE",
    },
    "INTENT_ACTION_STILL_IMAGE_CAMERA": {
        "package": "android.system",
        "action": "android.media.action.STILL_IMAGE_CAMERA",
        "label": "打开相机（静态拍照模式）",
        "aliases": ["相机", "打开相机", "拍照模式", "still image camera"],
        "category": "media.camera",
        "am_cmd": "am start -a android.media.action.STILL_IMAGE_CAMERA",
    },
    "INTENT_ACTION_VIDEO_CAMERA": {
        "package": "android.system",
        "action": "android.media.action.VIDEO_CAMERA",
        "label": "打开相机（摄像模式）",
        "aliases": ["摄像机", "视频拍摄", "录像模式", "video camera"],
        "category": "media.camera",
        "am_cmd": "am start -a android.media.action.VIDEO_CAMERA",
    },
    "ACTION_CREATE_DOCUMENT": {
        "package": "android.system",
        "action": "android.intent.action.CREATE_DOCUMENT",
        "label": "新建系统文档",
        "aliases": ["创建文件", "新建文档", "create document"],
        "category": "system.files",
        "extra_keys": {
            "initial_name": ("android.intent.extra.TITLE", "string"),
        },
        "am_cmd": 'am start -a android.intent.action.CREATE_DOCUMENT -t "{mime_type}" --es android.intent.extra.TITLE "{initial_name}"',
    },
    "ACTION_OPEN_DOCUMENT": {
        "package": "android.system",
        "action": "android.intent.action.OPEN_DOCUMENT",
        "label": "打开系统文件选择器",
        "aliases": ["打开文件", "选择文档", "文件选择", "open document"],
        "category": "system.files",
        "extra_keys": {
            "allow_multiple": ("android.intent.extra.ALLOW_MULTIPLE", "boolean"),
        },
        "am_cmd": 'am start -a android.intent.action.OPEN_DOCUMENT -t "*/*"',
    },
    "ACTION_GET_CONTENT": {
        "package": "android.system",
        "action": "android.intent.action.GET_CONTENT",
        "label": "选择本地文件/媒体",
        "aliases": ["选取文件", "选择图片", "选择附件", "get content"],
        "category": "system.files",
        "extra_keys": {
            "allow_multiple": ("android.intent.extra.ALLOW_MULTIPLE", "boolean"),
        },
        "am_cmd": 'am start -a android.intent.action.GET_CONTENT -t "{mime_type}"',
    },
    "ACTION_GET_RINGTONE": {
        "package": "android.system",
        "action": "android.intent.action.RINGTONE_PICKER",
        "label": "选择系统铃声",
        "aliases": ["铃声选择", "更换铃声", "ringtone picker"],
        "category": "system.settings",
        "am_cmd": "am start -a android.intent.action.RINGTONE_PICKER",
    },
    "ACTION_PICK": {
        "package": "android.system",
        "action": "android.intent.action.PICK",
        "data_uri": "content://com.android.contacts/contacts",
        "label": "选择联系人",
        "aliases": ["挑选联系人", "通讯录选择", "pick contact"],
        "category": "system.contacts",
        "am_cmd": 'am start -a android.intent.action.PICK -t vnd.android.cursor.dir/contact',
    },
    "ACTION_INSERT_CONTACT": {
        "package": "android.system",
        "action": "android.intent.action.INSERT",
        "data_uri": "content://com.android.contacts/contacts",
        "label": "新建联系人",
        "aliases": ["添加联系人", "保存联系人", "通讯录新建", "insert contact", "create contact"],
        "category": "system.contacts",
        "extra_keys": {
            "name": ("name", "string"),
            "phone": ("phone", "string"),
            "email": ("email", "string"),
        },
        "am_cmd": 'am start -a android.intent.action.INSERT -t vnd.android.cursor.dir/contact --es name "{name}" --es phone "{phone}"',
    },
    "ACTION_EDIT_CONTACT": {
        "package": "android.system",
        "action": "android.intent.action.EDIT",
        "data_uri": "{contact_uri}",
        "label": "编辑联系人",
        "aliases": ["修改联系人", "更新联系人", "edit contact"],
        "category": "system.contacts",
        "am_cmd": 'am start -a android.intent.action.EDIT -d "{contact_uri}"',
    },
    "ACTION_VIEW_CONTACT": {
        "package": "android.system",
        "action": "android.intent.action.VIEW",
        "data_uri": "{contact_uri}",
        "label": "查看联系人详情",
        "aliases": ["查看联系人", "联系人信息", "view contact"],
        "category": "system.contacts",
        "am_cmd": 'am start -a android.intent.action.VIEW -d "{contact_uri}"',
    },
    "dial": {
        "package": "android.system",
        "action": "android.intent.action.DIAL",
        "data_uri": "tel:{phone_number}",
        "label": "拨号盘拨打电话",
        "aliases": ["打电话", "拨号", "拨打电话", "dial phone", "call"],
        "category": "system.phone",
        "am_cmd": 'am start -a android.intent.action.DIAL -d "tel:{phone_number}"',
    },
    "send_email": {
        "package": "android.system",
        "action": "android.intent.action.SENDTO",
        "data_uri": "mailto:{to}",
        "label": "发送电子邮件",
        "aliases": ["发邮件", "写邮件", "电子邮件", "send email", "compose email"],
        "category": "system.communication",
        "extra_keys": {
            "subject": ("android.intent.extra.SUBJECT", "string"),
            "body": ("android.intent.extra.TEXT", "string"),
        },
        "am_cmd": 'am start -a android.intent.action.SENDTO -d "mailto:{to}" --es android.intent.extra.SUBJECT "{subject}" --es android.intent.extra.TEXT "{body}"',
    },
    "send_message": {
        "package": "android.system",
        "action": "android.intent.action.SENDTO",
        "data_uri": "smsto:{phone_number}",
        "label": "发送短信",
        "aliases": ["发短信", "短信", "send sms", "send message"],
        "category": "system.communication",
        "extra_keys": {
            "body": ("sms_body", "string"),
        },
        "am_cmd": 'am start -a android.intent.action.SENDTO -d "smsto:{phone_number}" --es sms_body "{body}"',
    },
    "search_location": {
        "package": "android.system",
        "action": "android.intent.action.VIEW",
        "data_uri": "geo:0,0?q={query}",
        "label": "地图搜索地点",
        "aliases": ["地图搜索", "查地址", "位置搜索", "导航地点", "search location", "show map"],
        "category": "navigation.search",
        "am_cmd": 'am start -a android.intent.action.VIEW -d "geo:0,0?q={query}"',
    },
    "web_search": {
        "package": "android.system",
        "action": "android.intent.action.WEB_SEARCH",
        "label": "系统网页搜索",
        "aliases": ["网页搜索", "浏览器搜索", "搜索网页", "web search"],
        "category": "system.search",
        "extra_keys": {
            "query": ("query", "string"),
        },
        "am_cmd": 'am start -a android.intent.action.WEB_SEARCH --es query "{query}"',
    },
}

# Pure data-query helpers in DroidCall that are NOT Android Activity launch Intents
SKIP_NON_LAUNCH_APIS = {"get_contact_info", "get_contact_info_from_uri"}


def _normalize_type(raw_type: str) -> str:
    low = raw_type.lower()
    if "bool" in low:
        return "boolean"
    if "int" in low:
        return "int"
    if "float" in low or "double" in low:
        return "float"
    if "long" in low:
        return "long"
    return "string"


def mine_instruction_aliases(instructions_path: Path | None, max_per_tool: int = 3) -> dict[str, list[str]]:
    """Extract concise unique trigger phrases from DroidCall instructions/test JSONL."""
    if not instructions_path or not instructions_path.exists():
        return {}
    by_tool: dict[str, list[str]] = defaultdict(list)
    for line in instructions_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            row = json.loads(s)
        except json.JSONDecodeError:
            continue
        query = (row.get("query") or row.get("instruction") or "").strip()
        if not query or len(query) > 64:
            continue
        answers = row.get("answers") or []
        if len(answers) != 1:
            continue
        tool_name = (answers[0].get("name") or row.get("tool") or "").strip()
        if not tool_name:
            continue
        if len(by_tool[tool_name]) < max_per_tool and query not in by_tool[tool_name]:
            by_tool[tool_name].append(query)
    return dict(by_tool)


def build_record(
    rec_id: str,
    pkg: str,
    label: str,
    aliases: list[str],
    category: str,
    description: str,
    action: str,
    data_uri: str | None,
    extras: list[dict[str, Any]],
    am_cmd: str,
    upstream_repo: str,
    upstream_license: str,
    updated_at: str,
    confidence: float = 0.65,
) -> dict[str, Any]:
    app_names = ["系统设置", "设置", "Settings"] if pkg == "com.android.settings" else ["Android 系统", "系统工具", "Android System"]
    return {
        "schema_version": "1.0",
        "id": rec_id,
        "package": pkg,
        "activity": None,
        "component": None,
        "app_names": app_names,
        "label": label,
        "aliases": list(dict.fromkeys(a for a in aliases if a and a != label)),
        "category": category,
        "description": description,
        "post_launch_hint": "",
        "action_type": "intent",
        "intent": {
            "action": action,
            "data_uri_template": data_uri,
            "flags": ["FLAG_ACTIVITY_NEW_TASK"],
            "extras": extras,
            "am_command_template": am_cmd,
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
        "confidence": confidence,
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
        },
    }


def convert_droidcall(
    api_jsonl: Path,
    output_dir: Path,
    instructions_jsonl: Path | None = None,
    upstream_repo: str = DEFAULT_UPSTREAM_REPO,
    upstream_license: str = DEFAULT_UPSTREAM_LICENSE,
    updated_at: str = DEFAULT_IMPORTED_AT,
) -> dict[str, Any]:
    mined_aliases = mine_instruction_aliases(instructions_jsonl)
    by_pkg: dict[str, dict[str, dict[str, Any]]] = {}
    skipped_non_launch = 0

    for line in api_jsonl.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        raw = json.loads(s)
        name = (raw.get("name") or "").strip()
        if not name:
            continue
        if name in SKIP_NON_LAUNCH_APIS:
            skipped_non_launch += 1
            continue

        # Special expansion: open_settings -> 14 standard Android settings screens
        if name == "open_settings":
            for setting_key, action, label, zh_aliases in OPEN_SETTINGS_VARIANTS:
                rec_id = f"com.android.settings#droidcall_{setting_key}"
                rec = build_record(
                    rec_id=rec_id,
                    pkg="com.android.settings",
                    label=label,
                    aliases=[*zh_aliases, f"open_settings {setting_key}"],
                    category="system.settings",
                    description=f"通过 Android 标准隐式 Intent `{action}` 打开{label}（来源：DroidCall open_settings）。",
                    action=action,
                    data_uri=None,
                    extras=[],
                    am_cmd=f"am start -a {action}",
                    upstream_repo=upstream_repo,
                    upstream_license=upstream_license,
                    updated_at=updated_at,
                    confidence=0.65,
                )
                by_pkg.setdefault("com.android.settings", {})[rec_id] = rec
            continue

        # Known DroidCall system API or custom schema with explicit `intent_action`
        spec = DROIDCALL_INTENT_MAP.get(name)
        raw_args = raw.get("arguments") or raw.get("parameters") or {}
        first_doc_line = (raw.get("description") or raw.get("docstring") or "").strip().splitlines()[0] if (raw.get("description") or raw.get("docstring")) else ""

        if spec:
            pkg = spec["package"]
            action = spec["action"]
            data_uri = spec.get("data_uri")
            label = spec["label"]
            aliases = [*spec["aliases"], name.lower().replace("_", " ")]
            aliases.extend(mined_aliases.get(name, []))
            category = spec["category"]
            am_cmd = spec["am_cmd"]
            extra_map = spec.get("extra_keys") or {}
            extras: list[dict[str, Any]] = []
            for arg_name, arg_meta in raw_args.items():
                if not isinstance(arg_meta, dict):
                    continue
                if arg_name in extra_map:
                    ex_key, ex_type = extra_map[arg_name]
                    in_loc = "extra"
                elif data_uri and f"{{{arg_name}}}" in data_uri:
                    ex_key = arg_name
                    ex_type = _normalize_type(str(arg_meta.get("type") or "str"))
                    in_loc = "uri"
                else:
                    continue
                extras.append(
                    {
                        "key": ex_key,
                        "in": in_loc,
                        "type": ex_type,
                        "required": bool(arg_meta.get("required", False)),
                        "default": arg_meta.get("default"),
                        "description": (arg_meta.get("description") or "").strip().splitlines()[0]
                        if arg_meta.get("description")
                        else f"Parameter {arg_name}",
                    }
                )
            rec_id = f"{pkg}#droidcall_{name.lower()}"
            desc = f"{label}（Android Intent `{action}`）。{first_doc_line}".strip()
        elif raw.get("intent_action"):
            pkg = (raw.get("package") or "android.system").strip()
            action = str(raw["intent_action"]).strip()
            data_uri = raw.get("data_uri")
            label = name.replace("_", " ").title()
            aliases = [name, *mined_aliases.get(name, [])]
            category = "system.intent"
            extras = []
            cmd_parts = [f"am start -a {action}"]
            for arg_name, arg_meta in raw_args.items():
                if not isinstance(arg_meta, dict):
                    continue
                ex_key = str(arg_meta.get("extra_key") or arg_name)
                ex_type = _normalize_type(str(arg_meta.get("type") or "str"))
                extras.append(
                    {
                        "key": ex_key,
                        "in": "extra",
                        "type": ex_type,
                        "required": bool(arg_meta.get("required", False)),
                        "default": arg_meta.get("default"),
                        "description": str(arg_meta.get("description") or arg_name),
                    }
                )
                if arg_meta.get("required"):
                    flag = {"int": "--ei", "long": "--el", "boolean": "--ez", "float": "--ef"}.get(ex_type, "--es")
                    cmd_parts.append(f'{flag} {ex_key} "{{{arg_name}}}"' if flag == "--es" else f"{flag} {ex_key} {{{arg_name}}}")
            am_cmd = " ".join(cmd_parts)
            rec_id = f"{pkg}#droidcall_{name.lower()}"
            desc = first_doc_line or f"Android Intent `{action}`."
        else:
            skipped_non_launch += 1
            continue

        if _SHELL_UNSAFE_RE.search(am_cmd):
            skipped_non_launch += 1
            continue

        rec = build_record(
            rec_id=rec_id,
            pkg=pkg,
            label=label,
            aliases=aliases,
            category=category,
            description=desc,
            action=action,
            data_uri=data_uri,
            extras=extras,
            am_cmd=am_cmd,
            upstream_repo=upstream_repo,
            upstream_license=upstream_license,
            updated_at=updated_at,
            confidence=0.65,
        )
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
        "packages_written": len(written_files),
        "records_written": total_records,
        "skipped_non_launch": skipped_non_launch,
        "files": written_files,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Convert DroidCall JSONL to ActivityAtlas v1.0 JSONL.")
    parser.add_argument("--api-jsonl", type=Path, required=True, help="Path to DroidCall annotated_api.jsonl / api.jsonl")
    parser.add_argument("--instructions-jsonl", type=Path, default=None, help="Optional DroidCall_test.jsonl / instructions.jsonl for alias mining")
    parser.add_argument("--output-dir", type=Path, required=True, help="Output directory for <package>.jsonl shards")
    parser.add_argument("--source-repo", default=DEFAULT_UPSTREAM_REPO)
    parser.add_argument("--license", default=DEFAULT_UPSTREAM_LICENSE)
    parser.add_argument("--imported-at", default=DEFAULT_IMPORTED_AT)
    args = parser.parse_args(argv)

    summary = convert_droidcall(
        api_jsonl=args.api_jsonl,
        output_dir=args.output_dir,
        instructions_jsonl=args.instructions_jsonl,
        upstream_repo=args.source_repo,
        upstream_license=args.license,
        updated_at=args.imported_at,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
