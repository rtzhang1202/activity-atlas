#!/usr/bin/env python3
"""
Converter for AutoShare official `.intent` JSON files -> ActivityAtlas v1.0 sharded JSONL.

Provenance & License Notice (per research/05-社区数据资产深挖.md):
- Upstream source: https://joaoapps.com/autoshare/intents/ (public `.intent` JSON collection)
- Upstream license: UNSPECIFIED-PUBLIC-SHARE (publicly shared without explicit SPDX license).
  Compliance rule: We extract only factual Android Intent identifiers (`package`, `class`, `action`,
  `mimetype`, `data`, extra keys/types) and synthesize clean normalized technical descriptions
  rather than copying upstream prose descriptions verbatim.
- Confidence tier: Medium (`0.62` for explicit `package/class` Activity components, `0.58` for
  implicit Activity Intent actions), pending Android device verification.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

DEFAULT_UPSTREAM_REPO = "https://joaoapps.com/autoshare/intents/"
DEFAULT_UPSTREAM_LICENSE = "UNSPECIFIED-PUBLIC-SHARE"
DEFAULT_IMPORTED_AT = "2026-11-28T00:00:00Z"
COLLECTOR_NAME = "autoshare_to_jsonl"

_SAFE_PKG_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")
_SHELL_UNSAFE_RE = re.compile(r"(;|&&|\|\||\||`|\$\(|\n|\r)")

TYPE_MAP: dict[str, tuple[str, str]] = {
    "string": ("string", "--es"),
    "stringarray": ("string", "--esa"),
    "int": ("int", "--ei"),
    "integer": ("int", "--ei"),
    "long": ("long", "--el"),
    "boolean": ("boolean", "--ez"),
    "bool": ("boolean", "--ez"),
    "float": ("float", "--ef"),
    "double": ("float", "--ef"),
}

# Bilingual Chinese alias hints for common system/Android intent keywords
ZH_KEYWORD_ALIASES: list[tuple[str, list[str]]] = [
    ("settings", ["设置", "系统设置"]),
    ("data usage", ["流量设置", "数据用量", "移动数据设置"]),
    ("wifi", ["Wi-Fi设置", "无线网络"]),
    ("bluetooth", ["蓝牙设置"]),
    ("alarm", ["闹钟", "设置闹钟"]),
    ("timer", ["计时器", "倒计时"]),
    ("email", ["发邮件", "发送邮件", "电子邮件"]),
    ("mail", ["发邮件", "邮件"]),
    ("photo", ["拍照", "相机"]),
    ("camera", ["相机", "拍照"]),
    ("video", ["录像", "拍视频"]),
    ("calendar", ["日历", "新建日程", "日程"]),
    ("event", ["日程", "新建日程"]),
    ("search", ["搜索"]),
    ("voice", ["语音搜索"]),
    ("music", ["音乐", "播放音乐"]),
    ("translate", ["翻译"]),
    ("uninstall", ["卸载应用", "卸载"]),
    ("browse", ["浏览器", "打开网页"]),
    ("url", ["打开网页"]),
    ("note", ["笔记", "新建笔记"]),
    ("calling", ["通话设置", "电话设置"]),
    ("location", ["位置设置", "定位设置"]),
]


def load_intent_json(path: Path) -> dict[str, Any] | None:
    """Parse an AutoShare .intent JSON file, tolerating trailing junk bytes via raw_decode."""
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    if not text:
        return None
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass
    # Fallback: decode first valid JSON object (handles extra trailing braces/data)
    start = text.find("{")
    if start >= 0:
        try:
            obj, _ = json.JSONDecoder().raw_decode(text[start:])
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def normalize_component(pkg: str | None, cls: str | None) -> tuple[str | None, str | None]:
    if not pkg or not cls:
        return None, None
    c = cls.strip()
    if c.startswith(pkg + "."):
        c = c[len(pkg) :]
    elif not c.startswith(".") and "." not in c:
        c = "." + c
    return c, f"{pkg}/{c}"


def infer_package(raw_pkg: str | None, raw_cls: str | None, action: str | None, appname: str | None) -> str:
    if raw_pkg and _SAFE_PKG_RE.match(raw_pkg.strip()):
        return raw_pkg.strip()
    if raw_cls and "." in raw_cls:
        parts = raw_cls.strip().split(".")
        if len(parts) >= 3:
            cand = ".".join(parts[:3])
            if _SAFE_PKG_RE.match(cand):
                return cand
    act = (action or "").strip()
    if act.startswith("android.settings."):
        return "com.android.settings"
    if act.startswith("com.google.android.googlequicksearchbox."):
        return "com.google.android.googlequicksearchbox"
    if act.startswith("com.evernote."):
        return "com.evernote"
    if act.startswith("com.urbandroid.sleep."):
        return "com.urbandroid.sleep"
    if act.startswith("com.spotify."):
        return "com.spotify.music"
    if act.startswith("com.shazam."):
        return "com.shazam.android"
    if appname:
        low = appname.strip().lower()
        if "settings" in low:
            return "com.android.settings"
    return "android.system"


def sanitize_shell_token(val: str) -> str:
    s = val.strip().replace("\r", "").replace("\n", "")
    for ch, repl in ((";", "%3B"), ("|", "%7C"), ("`", ""), ("$(", ""), ('"', "")):
        s = s.replace(ch, repl)
    return s


def map_extras(raw_extras: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """Map AutoShare extras[] into ActivityAtlas typed extras[] and safe am CLI flag fragments."""
    mapped: list[dict[str, Any]] = []
    cmd_flags: list[str] = []
    if not isinstance(raw_extras, list):
        return mapped, cmd_flags

    seen_keys: set[str] = set()
    for ex in raw_extras:
        if not isinstance(ex, dict):
            continue
        key = sanitize_shell_token(str(ex.get("key") or ""))
        if not key or key in seen_keys:
            continue
        seen_keys.add(key)

        raw_type = str(ex.get("type") or "String").strip().lower()
        atlas_type, am_flag = TYPE_MAP.get(raw_type, ("string", "--es"))
        param_name = str(ex.get("name") or key.rsplit(".", 1)[-1]).strip()
        default_val = ex.get("default")
        if default_val == "":
            default_val = None

        mapped.append(
            {
                "key": key,
                "in": "extra",
                "type": atlas_type,
                "required": False,
                "default": default_val,
                "description": f"Android Intent extra `{key}` ({param_name}).",
            }
        )
        slug = re.sub(r"[^A-Za-z0-9_]", "_", param_name.lower()).strip("_") or "val"
        if atlas_type == "string":
            cmd_flags.append(f'{am_flag} {key} "{{{slug}}}"')
        else:
            cmd_flags.append(f"{am_flag} {key} {{{slug}}}")

    return mapped, cmd_flags


def infer_zh_aliases(appname: str, name: str, action: str | None) -> list[str]:
    hay = f"{appname} {name} {action or ''}".lower()
    aliases: list[str] = []
    for kw, zh_list in ZH_KEYWORD_ALIASES:
        if kw in hay:
            for z in zh_list:
                if z not in aliases:
                    aliases.append(z)
    return aliases


def convert_autoshare_dir(
    input_dir: Path,
    output_dir: Path,
    upstream_repo: str = DEFAULT_UPSTREAM_REPO,
    upstream_license: str = DEFAULT_UPSTREAM_LICENSE,
    updated_at: str = DEFAULT_IMPORTED_AT,
) -> dict[str, Any]:
    files = sorted(input_dir.glob("*.intent"))
    by_pkg: dict[str, dict[str, dict[str, Any]]] = {}
    stats = {
        "files_scanned": len(files),
        "skipped_non_activity": 0,
        "skipped_invalid": 0,
    }

    for fp in files:
        obj = load_intent_json(fp)
        if not obj:
            stats["skipped_invalid"] += 1
            continue
        target = str(obj.get("target") or "").strip()
        if target.lower() != "activity":
            stats["skipped_non_activity"] += 1
            continue

        raw_pkg = (obj.get("package") or "").strip() or None
        raw_cls = (obj.get("class") or "").strip() or None
        action = sanitize_shell_token(str(obj.get("action") or "")) or None
        data_uri = sanitize_shell_token(str(obj.get("data") or "")) or None
        mimetype = sanitize_shell_token(str(obj.get("mimetype") or "")) or None
        appname = str(obj.get("appname") or "").strip()
        name = str(obj.get("name") or obj.get("id") or fp.stem).strip()

        if not raw_cls and not action and not data_uri:
            stats["skipped_invalid"] += 1
            continue

        pkg = infer_package(raw_pkg, raw_cls, action, appname)
        act, comp = normalize_component(pkg if raw_pkg else None, raw_cls)

        if comp and _SHELL_UNSAFE_RE.search(comp):
            stats["skipped_invalid"] += 1
            continue

        extras, _ = map_extras(obj.get("extras"))

        # Build clean, safe am_command_template
        cmd_parts = ["am start"]
        if comp:
            cmd_parts.append(f"-n {comp}")
        if action:
            cmd_parts.append(f"-a {action}")
        if data_uri:
            cmd_parts.append(f'-d "{data_uri}"')
        if mimetype:
            cmd_parts.append(f"-t {mimetype}")
        if not comp and raw_pkg and _SAFE_PKG_RE.match(raw_pkg):
            cmd_parts.append(raw_pkg)
        am_cmd = " ".join(cmd_parts)
        if _SHELL_UNSAFE_RE.search(am_cmd):
            stats["skipped_invalid"] += 1
            continue

        action_type = "activity" if comp and not action else "intent"
        if comp:
            rec_id = comp
            conf = 0.62
        else:
            slug_seed = f"{pkg}|{action or ''}|{data_uri or ''}|{mimetype or ''}|{fp.stem}"
            slug = hashlib.sha1(slug_seed.encode("utf-8")).hexdigest()[:8]
            rec_id = f"{pkg}#autoshare_{slug}"
            conf = 0.58

        # Build concise label without copying upstream prose descriptions
        if appname and appname.lower() not in ("autoshare", "image") and appname.lower() not in name.lower():
            label = f"{appname}: {name}"
        else:
            label = name

        aliases = [name] if name != label else []
        if action:
            short_act = action.rsplit(".", 1)[-1].lower().replace("_", " ")
            if short_act and short_act not in aliases:
                aliases.append(short_act)
        for zh in infer_zh_aliases(appname, name, action):
            if zh not in aliases:
                aliases.append(zh)

        # Normalized technical description synthesized from structured fields only (no verbatim upstream prose)
        extra_keys = [e["key"].rsplit(".", 1)[-1] for e in extras[:4]]
        target_desc = comp or action or data_uri or fp.stem
        desc = f"Launch Android Activity intent ({target_desc}) for {label}."
        if extra_keys:
            desc += f" Supports extras: {', '.join(extra_keys)}."

        app_names = [appname] if appname and appname.lower() != "autoshare" else ([pkg] if pkg != "android.system" else ["Android System", "系统"])

        rec = {
            "schema_version": "1.0",
            "id": rec_id,
            "package": pkg,
            "activity": act,
            "component": comp,
            "app_names": app_names,
            "label": label,
            "aliases": aliases,
            "category": "system.settings" if pkg == "com.android.settings" else ("system.intent" if pkg == "android.system" else "autoshare.intent"),
            "description": desc,
            "post_launch_hint": "",
            "action_type": action_type,
            "intent": {
                "action": action,
                "data_uri_template": data_uri,
                "flags": ["FLAG_ACTIVITY_NEW_TASK"],
                "extras": extras,
                "am_command_template": am_cmd,
            },
            "deep_link": None,
            "exported": True if action else None,
            "requires_privilege": "none" if action else "unknown",
            "compatibility": {
                "region": "GLOBAL",
                "android_api_min": 21,
                "app_version_min": None,
                "app_version_max": None,
                "verified_versions": [],
                "preconditions": ["unverified_autoshare_intent"],
            },
            "confidence": conf,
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
                "upstream_file": fp.name,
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
        "packages_written": len(written_files),
        "records_written": total_records,
        **stats,
        "files": written_files,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Convert AutoShare .intent JSON files to ActivityAtlas v1.0 JSONL.")
    parser.add_argument("--input-dir", type=Path, required=True, help="Directory containing downloaded *.intent JSON files")
    parser.add_argument("--output-dir", type=Path, required=True, help="Output directory for <package>.jsonl shards")
    parser.add_argument("--source-repo", default=DEFAULT_UPSTREAM_REPO)
    parser.add_argument("--license", default=DEFAULT_UPSTREAM_LICENSE)
    parser.add_argument("--imported-at", default=DEFAULT_IMPORTED_AT)
    args = parser.parse_args(argv)

    summary = convert_autoshare_dir(
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        upstream_repo=args.source_repo,
        upstream_license=args.license,
        updated_at=args.imported_at,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
