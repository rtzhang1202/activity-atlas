#!/usr/bin/env python3
"""
Convert GKD community subscription JSON5 (e.g., ganlinte/GKD-subscription, Adpro-Team/GKD_subscription)
into ActivityAtlas v1.0 sharded JSONL candidate files.

Provenance & Compliance (per research/05-社区数据资产深挖.md):
- Default upstream: https://github.com/ganlinte/GKD-subscription (MIT License)
- Optional upstream: https://github.com/Adpro-Team/GKD_subscription (SATA 2.0; requires Star & attribution)
- DO NOT import unlicensed repos (e.g. AIsouler/GKD_subscription, Lin-arm/GKD_subscription).
- GKD activityIds are observed on real Android devices; entries with snapshotUrls receive
  medium-high confidence (0.74) and entries without snapshotUrls receive 0.68, still below
  T0/T1 cold-start-verified seeds (>=0.85) pending direct `am start` verification.

Zero external dependencies: includes a lightweight stdlib JSON5 preprocessor.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

DEFAULT_UPSTREAM_REPO = "https://github.com/ganlinte/GKD-subscription"
DEFAULT_UPSTREAM_LICENSE = "MIT"
DEFAULT_IMPORTED_AT = "2026-11-28T00:00:00Z"
COLLECTOR_NAME = "gkd_to_jsonl"

_SAFE_PKG_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")
_SHELL_UNSAFE_RE = re.compile(r"(;|&&|\|\||\||`|\$\(|\n|\r|\s)")

# Default keywords identifying pure ad/splash/popup/permission-prompt rule groups to skip
DEFAULT_SKIP_GROUP_KEYWORDS = (
    "广告",
    "弹窗",
    "青少年模式",
    "更新提示",
    "评价提示",
    "通知提示",
    "定位提示",
    "权限提示",
    "权限申请",
    "定位权限",
    "通知权限",
    "好评",
    "评分",
    "推广",
    "横幅",
    "浮窗",
    "悬浮窗",
    "默认浏览器提示",
)


def strip_json5_to_json(text: str) -> str:
    """
    Convert common JSON5 constructs into strict JSON without corrupting string literals:
    - Single-line `//` and multi-line `/* ... */` comments
    - Single-quoted strings -> double-quoted strings
    - Unquoted object keys -> double-quoted keys
    - Trailing commas before `}` or `]`
    """
    out: list[str] = []
    i = 0
    n = len(text)
    in_str: str | None = None

    # Pass 1: strip comments and normalize single-quoted strings to double-quoted
    while i < n:
        ch = text[i]
        if in_str:
            if ch == "\\" and i + 1 < n:
                nxt = text[i + 1]
                if in_str == "'" and nxt == "'":
                    out.append("'")
                elif in_str == "'" and nxt == '"':
                    out.append('\\"')
                else:
                    out.append(ch)
                    out.append(nxt)
                i += 2
                continue
            if ch == in_str:
                out.append('"')
                in_str = None
                i += 1
                continue
            if in_str == "'" and ch == '"':
                out.append('\\"')
            else:
                out.append(ch)
            i += 1
            continue

        # Not inside string
        if ch in ('"', "'"):
            in_str = ch
            out.append('"')
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] not in ("\n", "\r"):
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(ch)
        i += 1

    stage1 = "".join(out)

    # Pass 2: quote unquoted JS object keys (outside strings)
    token_re = re.compile(r'"(?:\\.|[^"\\])*"|([{\[,]\s*)([A-Za-z_$][A-Za-z0-9_$-]*)(\s*:)')

    def _quote_key(m: re.Match[str]) -> str:
        if m.group(1) is None:
            return m.group(0)
        return f'{m.group(1)}"{m.group(2)}"{m.group(3)}'

    stage2 = token_re.sub(_quote_key, stage1)

    # Pass 3: strip trailing commas outside strings
    trailing_re = re.compile(r'"(?:\\.|[^"\\])*"|(,)(\s*[}\]])')

    def _strip_comma(m: re.Match[str]) -> str:
        if m.group(1) is None:
            return m.group(0)
        return m.group(2)

    return trailing_re.sub(_strip_comma, stage2)


def parse_json5(text: str) -> Any:
    return json.loads(strip_json5_to_json(text))


def normalize_activity(pkg: str, act: str) -> tuple[str, str]:
    a = act.strip()
    if a.startswith(pkg + "/"):
        a = a[len(pkg) + 1 :]
    if a.startswith(pkg + "."):
        a = a[len(pkg) :]
    elif not a.startswith(".") and "." not in a:
        a = "." + a
    return a, f"{pkg}/{a}"


def extract_activity_ids(obj: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    raw = obj.get("activityIds")
    if isinstance(raw, str) and raw.strip():
        ids.append(raw.strip())
    elif isinstance(raw, list):
        ids.extend(x.strip() for x in raw if isinstance(x, str) and x.strip())
    return ids


def should_skip_group(group_name: str, include_ads: bool) -> bool:
    if include_ads:
        return False
    return any(kw in group_name for kw in DEFAULT_SKIP_GROUP_KEYWORDS)


def clean_group_suffix(group_name: str) -> str:
    cleaned = re.sub(r"^(功能类|局部类|其他类|弹窗类|权限提示|分段类|未分类)[-—–:\s]+", "", group_name).strip()
    return cleaned or group_name.strip()


def clean_group_label(app_name: str, group_name: str) -> str:
    cleaned = clean_group_suffix(group_name)
    if app_name and not cleaned.startswith(app_name):
        return f"{app_name}{cleaned}"
    return cleaned


def build_attribution(upstream_repo: str, upstream_license: str) -> str:
    if "SATA" in upstream_license.upper():
        return (
            f"Derived from {upstream_repo} under {upstream_license} "
            "(Copyright © 2024 Adpro <adpro_qwq@qq.com>; Star And Thank Author attribution preserved)."
        )
    if "MIT" in upstream_license.upper():
        return f"Derived from {upstream_repo} under {upstream_license} License (copyright attribution preserved)."
    return f"Derived from {upstream_repo} ({upstream_license})."


def convert_gkd(
    input_path: Path,
    output_dir: Path,
    upstream_repo: str = DEFAULT_UPSTREAM_REPO,
    upstream_license: str = DEFAULT_UPSTREAM_LICENSE,
    include_ads: bool = False,
    updated_at: str = DEFAULT_IMPORTED_AT,
) -> dict[str, Any]:
    data = parse_json5(input_path.read_text(encoding="utf-8"))
    apps = data.get("apps") or []
    sub_version = data.get("version")

    # Aggregate by (pkg, component)
    by_pkg: dict[str, dict[str, dict[str, Any]]] = {}
    skipped_invalid = 0

    for app in apps:
        pkg = (app.get("id") or "").strip()
        app_name = (app.get("name") or pkg).strip()
        if not pkg or not _SAFE_PKG_RE.match(pkg):
            skipped_invalid += 1
            continue

        for group in app.get("groups") or []:
            gname = (group.get("name") or "").strip()
            gdesc = (group.get("desc") or "").strip()
            if not gname or should_skip_group(gname, include_ads):
                continue

            act_ids = extract_activity_ids(group)
            snapshots: list[str] = []
            raw_g_snaps = group.get("snapshotUrls")
            if isinstance(raw_g_snaps, str):
                snapshots.append(raw_g_snaps)
            elif isinstance(raw_g_snaps, list):
                snapshots.extend(s for s in raw_g_snaps if isinstance(s, str))

            rules = group.get("rules") or []
            if isinstance(rules, dict):
                rules = [rules]
            for rule in rules:
                if isinstance(rule, dict):
                    act_ids.extend(extract_activity_ids(rule))
                    snaps = rule.get("snapshotUrls")
                    if isinstance(snaps, str):
                        snapshots.append(snaps)
                    elif isinstance(snaps, list):
                        snapshots.extend(s for s in snaps if isinstance(s, str))

            for raw_act in dict.fromkeys(act_ids):
                if _SHELL_UNSAFE_RE.search(raw_act):
                    skipped_invalid += 1
                    continue
                act, comp = normalize_activity(pkg, raw_act)
                if _SHELL_UNSAFE_RE.search(comp):
                    skipped_invalid += 1
                    continue

                pkg_map = by_pkg.setdefault(pkg, {})
                suffix = clean_group_suffix(gname)
                label = clean_group_label(app_name, gname)
                has_snaps = bool(snapshots)
                # Real-device observed GKD activityIds: medium-high confidence (0.74 with snapshot, 0.68 without)
                conf = 0.74 if has_snaps else 0.68

                if comp not in pkg_map:
                    aliases: list[str] = []
                    for cand in (suffix, gname):
                        if cand and cand != label and cand not in aliases:
                            aliases.append(cand)
                    pkg_map[comp] = {
                        "schema_version": "1.0",
                        "id": comp,
                        "package": pkg,
                        "activity": act,
                        "component": comp,
                        "app_names": [app_name] if app_name != pkg else [pkg],
                        "label": label,
                        "aliases": aliases,
                        "category": "gkd.candidate",
                        "description": gdesc or f"从 GKD 真机规则组「{gname}」抽取的页面 Activity（待 am start 冷启动验活）。",
                        "post_launch_hint": "",
                        "action_type": "activity",
                        "intent": {
                            "action": None,
                            "data_uri_template": None,
                            "flags": ["FLAG_ACTIVITY_NEW_TASK"],
                            "extras": [],
                            "am_command_template": f"am start -n {comp}",
                        },
                        "deep_link": None,
                        "exported": None,
                        "requires_privilege": "unknown",
                        "compatibility": {
                            "region": "CN",
                            "android_api_min": None,
                            "app_version_min": None,
                            "app_version_max": None,
                            "verified_versions": [],
                            "preconditions": ["unverified_cold_start"],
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
                            "upstream_version": sub_version,
                            "attribution": build_attribution(upstream_repo, upstream_license),
                            "snapshot_refs": sorted(set(snapshots))[:3],
                        },
                    }
                else:
                    existing = pkg_map[comp]
                    for cand in (label, suffix, gname):
                        if cand and cand != existing["label"] and cand not in existing["aliases"]:
                            existing["aliases"].append(cand)
                    if conf > existing["confidence"]:
                        existing["confidence"] = conf
                    if snapshots:
                        merged_snaps = sorted(set(existing["provenance"]["snapshot_refs"]) | set(snapshots))[:3]
                        existing["provenance"]["snapshot_refs"] = merged_snaps

    output_dir.mkdir(parents=True, exist_ok=True)
    total_records = 0
    written_files: list[str] = []
    for pkg in sorted(by_pkg.keys()):
        records = [by_pkg[pkg][k] for k in sorted(by_pkg[pkg].keys())]
        out_file = output_dir / f"{pkg}.jsonl"
        with out_file.open("w", encoding="utf-8") as f:
            for rec in records:
                f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
        written_files.append(str(out_file))
        total_records += len(records)

    return {
        "upstream_repo": upstream_repo,
        "upstream_license": upstream_license,
        "upstream_version": sub_version,
        "packages_written": len(written_files),
        "records_written": total_records,
        "skipped_invalid": skipped_invalid,
        "files": written_files,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Convert GKD JSON5 subscription to ActivityAtlas v1.0 JSONL.")
    parser.add_argument("--input", type=Path, required=True, help="Path to GKD .json5 / .json file")
    parser.add_argument("--output-dir", type=Path, required=True, help="Output directory for <package>.jsonl shards")
    parser.add_argument("--source-repo", default=DEFAULT_UPSTREAM_REPO, help="Upstream repository URL for provenance")
    parser.add_argument("--license", default=DEFAULT_UPSTREAM_LICENSE, help="Upstream SPDX license for provenance")
    parser.add_argument("--imported-at", default=DEFAULT_IMPORTED_AT, help="ISO-8601 UTC import timestamp")
    parser.add_argument("--include-ads", action="store_true", help="Include ad/splash rule groups (filtered by default)")
    args = parser.parse_args(argv)

    summary = convert_gkd(
        input_path=args.input,
        output_dir=args.output_dir,
        upstream_repo=args.source_repo,
        upstream_license=args.license,
        include_ads=args.include_ads,
        updated_at=args.imported_at,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
