#!/usr/bin/env python3
"""
Convert URL Scheme collections into ActivityAtlas v1.0 sharded JSONL (`action_type="deeplink"`).

Provenance & Compliance (per research/05-社区数据资产深挖.md):
- Markdown mode: https://github.com/tofrankie/url-scheme-collection (MIT License)
- JSON mode:     https://github.com/b1tzer/url-schemes-collection (Apache-2.0 License)
- Filters out iOS-only prefixes (`prefs:`, `App-Prefs:`, `shortcuts:`, `clock-`).
- Emits T2 unverified candidates (`confidence=0.60`) pending Android `am start -a VIEW -d <uri>` verification.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

DEFAULT_UPSTREAM_REPO = "https://github.com/tofrankie/url-scheme-collection"
DEFAULT_UPSTREAM_LICENSE = "MIT"
COLLECTOR_NAME = "url_scheme_to_jsonl"

IOS_ONLY_PREFIXES = ("prefs:", "app-prefs:", "shortcuts:", "clock-", "calshow:", "mobilenotes:", "photos-redirect:")

# Common CN app name -> Android package mapping for Markdown lists lacking explicit package_name
APP_NAME_TO_PACKAGE: dict[str, str] = {
    "微信": "com.tencent.mm",
    "wechat": "com.tencent.mm",
    "支付宝": "com.eg.android.AlipayGphone",
    "alipay": "com.eg.android.AlipayGphone",
    "高德地图": "com.autonavi.minimap",
    "高德": "com.autonavi.minimap",
    "淘宝": "com.taobao.taobao",
    "哔哩哔哩": "tv.danmaku.bili",
    "b站": "tv.danmaku.bili",
    "bilibili": "tv.danmaku.bili",
    "美团": "com.sankuai.meituan",
    "京东": "com.jingdong.app.mall",
    "抖音": "com.ss.android.ugc.aweme",
    "小红书": "com.xingin.xhs",
    "微博": "com.sina.weibo",
    "知乎": "com.zhihu.android",
    "网易云音乐": "com.netease.cloudmusic",
}

_HEADING_RE = re.compile(r"^#{2,4}\s+(.+?)\s*$")
_URI_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^\s`\"'<>]+)")
_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")


def is_ios_only(uri: str) -> bool:
    low = uri.strip().lower()
    return any(low.startswith(p) for p in IOS_ONLY_PREFIXES)


def infer_package(app_name: str, uri: str) -> str:
    low_name = app_name.strip().lower()
    for k, pkg in APP_NAME_TO_PACKAGE.items():
        if k in low_name:
            return pkg
    scheme = uri.split("://", 1)[0].lower()
    scheme_map = {
        "weixin": "com.tencent.mm",
        "wechat": "com.tencent.mm",
        "alipayqr": "com.eg.android.AlipayGphone",
        "alipays": "com.eg.android.AlipayGphone",
        "androidamap": "com.autonavi.minimap",
        "amapuri": "com.autonavi.minimap",
        "taobao": "com.taobao.taobao",
        "bilibili": "tv.danmaku.bili",
        "imeituan": "com.sankuai.meituan",
        "snssdk1128": "com.ss.android.ugc.aweme",
        "xhsdiscover": "com.xingin.xhs",
        "zhihu": "com.zhihu.android",
    }
    return scheme_map.get(scheme, f"unknown.{scheme}")


def make_variant_slug(uri: str) -> str:
    digest = hashlib.sha1(uri.encode("utf-8")).hexdigest()[:8]
    return f"dl_{digest}"


def extract_uri_extras(uri: str) -> list[dict[str, Any]]:
    extras: list[dict[str, Any]] = []
    for name in dict.fromkeys(_PLACEHOLDER_RE.findall(uri)):
        extras.append(
            {
                "key": name,
                "in": "uri",
                "type": "string",
                "required": True,
                "description": f"URL 模板参数 {name}（需 URL 编码）",
            }
        )
    return extras


def build_deeplink_record(
    pkg: str,
    app_name: str,
    label: str,
    uri: str,
    description: str,
    upstream_repo: str,
    upstream_license: str,
    updated_at: str,
) -> dict[str, Any]:
    rec_id = f"{pkg}#{make_variant_slug(uri)}"
    full_label = label if (not app_name or label.startswith(app_name)) else f"{app_name}{label}"
    extras = extract_uri_extras(uri)
    am_cmd = (
        f'am start -a android.intent.action.VIEW -d "{uri}"'
        if pkg.startswith("unknown.")
        else f'am start -a android.intent.action.VIEW -d "{uri}" {pkg}'
    )
    return {
        "schema_version": "1.0",
        "id": rec_id,
        "package": pkg,
        "activity": None,
        "component": None,
        "app_names": [app_name] if app_name else [pkg],
        "label": full_label,
        "aliases": [label] if label != full_label else [],
        "category": "deeplink.candidate",
        "description": description or f"通过 URL Scheme 打开{full_label}（待 Android 真机验活）。",
        "post_launch_hint": "",
        "action_type": "deeplink",
        "intent": {
            "action": "android.intent.action.VIEW",
            "data_uri_template": uri,
            "flags": [],
            "extras": extras,
            "am_command_template": am_cmd,
        },
        "deep_link": uri,
        "exported": True,
        "requires_privilege": "none",
        "compatibility": {
            "region": "CN",
            "android_api_min": 26,
            "app_version_min": None,
            "app_version_max": None,
            "verified_versions": [],
            "preconditions": ["unverified_android_deeplink"],
        },
        "confidence": 0.60,
        "provenance": {
            "source": "dataset_mined",
            "collector": COLLECTOR_NAME,
            "updatedAt": updated_at,
            "verified_count": 0,
            "failure_count": 0,
            "contributors": [COLLECTOR_NAME],
            "upstream_repo": upstream_repo,
            "upstream_license": upstream_license,
        },
    }


def parse_markdown_schemes(text: str) -> list[tuple[str, str, str, str, str]]:
    """Return list of (pkg, app_name, label, uri, description) from Markdown tables or bullet lists."""
    rows: list[tuple[str, str, str, str, str]] = []
    current_app = ""
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        hm = _HEADING_RE.match(s)
        if hm:
            current_app = re.sub(r"[`*_]", "", hm.group(1)).strip()
            continue
        um = _URI_RE.search(s)
        if not um:
            continue
        uri = um.group(1).rstrip(")|,.")
        if is_ios_only(uri):
            continue

        # Parse table row: | label | `uri` | desc |
        if s.startswith("|"):
            cells = [c.strip().strip("`") for c in s.strip("|").split("|")]
            label = cells[0] if cells else current_app
            desc = cells[2] if len(cells) >= 3 else ""
        else:
            # Parse bullet row: - 扫一扫: `weixin://scanqrcode`
            before = s[: um.start()].lstrip("-*• ").rstrip(":：-` ")
            label = before or current_app or uri.split("://", 1)[0]
            desc = ""

        pkg = infer_package(current_app, uri)
        rows.append((pkg, current_app or pkg, label, uri, desc))
    return rows


def parse_json_schemes(text: str) -> list[tuple[str, str, str, str, str]]:
    """Support b1tzer/url-schemes-collection JSON structure."""
    data = json.loads(text)
    items = data if isinstance(data, list) else data.get("schemes") or data.get("apps") or []
    rows: list[tuple[str, str, str, str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        uri = (item.get("scheme") or item.get("uri") or item.get("deep_link") or "").strip()
        if not uri or is_ios_only(uri):
            continue
        app_name = (item.get("app_name") or item.get("app") or "").strip()
        pkg = (item.get("package_name") or item.get("package") or infer_package(app_name, uri)).strip()
        label = (item.get("name") or item.get("description") or app_name or uri).strip()
        desc = (item.get("description") or "").strip()
        rows.append((pkg, app_name or pkg, label, uri, desc))
    return rows


def convert_url_schemes(
    input_path: Path,
    output_dir: Path,
    upstream_repo: str = DEFAULT_UPSTREAM_REPO,
    upstream_license: str = DEFAULT_UPSTREAM_LICENSE,
    updated_at: str = "2026-11-28T00:00:00Z",
) -> dict[str, Any]:
    raw = input_path.read_text(encoding="utf-8")
    if input_path.suffix.lower() == ".json":
        parsed = parse_json_schemes(raw)
    else:
        parsed = parse_markdown_schemes(raw)

    by_pkg: dict[str, dict[str, dict[str, Any]]] = {}
    for pkg, app_name, label, uri, desc in parsed:
        rec = build_deeplink_record(
            pkg=pkg,
            app_name=app_name,
            label=label,
            uri=uri,
            description=desc,
            upstream_repo=upstream_repo,
            upstream_license=upstream_license,
            updated_at=updated_at,
        )
        by_pkg.setdefault(pkg, {})[rec["id"]] = rec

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
        "files": written_files,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Convert URL Scheme Markdown/JSON into ActivityAtlas v1.0 JSONL.")
    parser.add_argument("--input", type=Path, required=True, help="Path to Markdown or JSON URL scheme file")
    parser.add_argument("--output-dir", type=Path, required=True, help="Output directory for <package>.jsonl shards")
    parser.add_argument("--source-repo", default=DEFAULT_UPSTREAM_REPO)
    parser.add_argument("--license", default=DEFAULT_UPSTREAM_LICENSE)
    args = parser.parse_args(argv)

    summary = convert_url_schemes(
        input_path=args.input,
        output_dir=args.output_dir,
        upstream_repo=args.source_repo,
        upstream_license=args.license,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
