#!/usr/bin/env python3
"""
Convert URL Scheme collections into ActivityAtlas v1.0 sharded JSONL (`action_type="deeplink"` or `"intent"`).

Provenance & Compliance (per research/05-社区数据资产深挖.md):
- Markdown mode: https://github.com/tofrankie/url-scheme-collection (MIT License)
- JSON mode:     https://github.com/b1tzer/url-schemes-collection (Apache-2.0 License)
- Filters out iOS/macOS/desktop-only sections, deprecated strikethrough entries, and iOS-only prefixes.
- Emits unverified deep link candidates at low confidence (`0.48` for Markdown lists, `0.52` for
  structured JSON with explicit Android package_name, `0.62` for standard `android.settings.*` Intents)
  pending Android `am start -a VIEW -d <uri>` real-device verification.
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
DEFAULT_IMPORTED_AT = "2026-11-28T00:00:00Z"
COLLECTOR_NAME = "url_scheme_to_jsonl"

IOS_ONLY_PREFIXES = (
    "prefs:",
    "app-prefs:",
    "shortcuts:",
    "clock-",
    "calshow:",
    "mobilenotes:",
    "photos-redirect:",
    "itms-apps:",
    "itms-ui:",
    "applestore:",
    "macappstore:",
    "iosamap:",
    "vscode:",
    "cursor:",
    "raycast:",
    "shadowrocket:",
    "clash:",
    "people:",
    "message:",
    "http://",
    "https://",
)

NON_ANDROID_SECTIONS = {
    "ios",
    "macos",
    "vs code",
    "vscode",
    "cursor",
    "raycast",
    "clashx",
    "shadowrocket",
    "shortcuts",
    "apple",
    "license",
    "📝 license",
}

# Common CN & global app name -> Android package mapping for Markdown lists lacking explicit package_name
APP_NAME_TO_PACKAGE: dict[str, str] = {
    "微信": "com.tencent.mm",
    "wechat": "com.tencent.mm",
    "企业微信": "com.tencent.wework",
    "支付宝": "com.eg.android.AlipayGphone",
    "alipay": "com.eg.android.AlipayGphone",
    "高德地图": "com.autonavi.minimap",
    "高德": "com.autonavi.minimap",
    "百度地图": "com.baidu.BaiduMap",
    "腾讯地图": "com.tencent.map",
    "淘宝": "com.taobao.taobao",
    "哔哩哔哩": "tv.danmaku.bili",
    "b站": "tv.danmaku.bili",
    "bilibili": "tv.danmaku.bili",
    "美团": "com.sankuai.meituan",
    "京东": "com.jingdong.app.mall",
    "拼多多": "com.xunmeng.pinduoduo",
    "抖音": "com.ss.android.ugc.aweme",
    "快手": "com.smile.gifmaker",
    "小红书": "com.xingin.xhs",
    "微博": "com.sina.weibo",
    "知乎": "com.zhihu.android",
    "网易云音乐": "com.netease.cloudmusic",
    "qq 音乐": "com.tencent.qqmusic",
    "qq音乐": "com.tencent.qqmusic",
    "qq": "com.tencent.mobileqq",
    "米家": "com.xiaomi.smarthome",
    "稀土掘金": "im.juejin.android",
    "掘金": "im.juejin.android",
    "简书": "com.jianshu.haruki",
    "obsidian": "md.obsidian",
    "chrome": "com.android.chrome",
    "slack": "com.Slack",
    "钉钉": "com.alibaba.android.rimet",
    "飞书": "com.ss.android.lark",
    "滴滴": "com.sdu.didi.psnger",
    "滴滴打车": "com.sdu.didi.psnger",
    "酷安": "com.coolapk.market",
    "应用宝": "com.tencent.android.qqdownloader",
    "华为应用市场": "com.huawei.appmarket",
    "harmonyos 应用市场": "com.huawei.appmarket",
    "vivo 应用商店": "com.bbk.appstore",
    "oppo 应用商店": "com.heytap.market",
    "荣耀应用商店": "com.hihonor.appmarket",
    "魅族应用商店": "com.meizu.mstore",
    "三星应用商店": "com.sec.android.app.samsungapps",
}

# Known upstream package_name typo overrides (e.g. b1tzer Pinduoduo had com.xiaohongshu)
UPSTREAM_PKG_FIXES: dict[tuple[str, str], str] = {
    ("拼多多", "com.xiaohongshu"): "com.xunmeng.pinduoduo",
}

SCHEME_TO_PACKAGE: dict[str, str] = {
    "weixin": "com.tencent.mm",
    "wechat": "com.tencent.mm",
    "wxwork": "com.tencent.wework",
    "alipayqr": "com.eg.android.AlipayGphone",
    "alipays": "com.eg.android.AlipayGphone",
    "alipay": "com.eg.android.AlipayGphone",
    "androidamap": "com.autonavi.minimap",
    "amapuri": "com.autonavi.minimap",
    "baidumap": "com.baidu.BaiduMap",
    "qqmap": "com.tencent.map",
    "taobao": "com.taobao.taobao",
    "tbopen": "com.taobao.taobao",
    "openapp.jdmobile": "com.jingdong.app.mall",
    "pinduoduo": "com.xunmeng.pinduoduo",
    "bilibili": "tv.danmaku.bili",
    "imeituan": "com.sankuai.meituan",
    "meituan": "com.sankuai.meituan",
    "snssdk1128": "com.ss.android.ugc.aweme",
    "douyin": "com.ss.android.ugc.aweme",
    "kwai": "com.smile.gifmaker",
    "xhsdiscover": "com.xingin.xhs",
    "xiaohongshu": "com.xingin.xhs",
    "sinaweibo": "com.sina.weibo",
    "zhihu": "com.zhihu.android",
    "qqmusic": "com.tencent.qqmusic",
    "orpheus": "com.netease.cloudmusic",
    "mqq": "com.tencent.mobileqq",
    "mihome": "com.xiaomi.smarthome",
    "snssdk2606": "im.juejin.android",
    "jianshu": "com.jianshu.haruki",
    "obsidian": "md.obsidian",
    "chrome": "com.android.chrome",
    "googlechrome": "com.android.chrome",
    "slack": "com.Slack",
    "dingtalk": "com.alibaba.android.rimet",
    "lark": "com.ss.android.lark",
    "diditaxi": "com.sdu.didi.psnger",
    "coolmarket": "com.coolapk.market",
    "tmast": "com.tencent.android.qqdownloader",
    "appmarket": "com.huawei.appmarket",
    "hiapplink": "com.huawei.appmarket",
    "vivomarket": "com.bbk.appstore",
    "samsungapps": "com.sec.android.app.samsungapps",
}

_HEADING_RE = re.compile(r"^#{2,4}\s+(.+?)\s*$")
_URI_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^\s`\"'<>（）]+)")
_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")
_SAFE_PKG_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")


def sanitize_uri_for_shell(uri: str) -> str:
    """Percent-encode shell metacharacters inside URI so am_command_template stays injection-safe."""
    s = uri.strip().replace("\r", "").replace("\n", "")
    for ch, repl in (
        (";", "%3B"),
        ("|", "%7C"),
        ("`", "%60"),
        ("$(", "%24("),
        ('"', "%22"),
    ):
        s = s.replace(ch, repl)
    return s


def is_ios_only(uri: str) -> bool:
    low = uri.strip().lower()
    return any(low.startswith(p) for p in IOS_ONLY_PREFIXES)


def is_non_android_section(heading: str) -> bool:
    h = heading.strip().lower()
    if h in NON_ANDROID_SECTIONS:
        return True
    return any(tok in h for tok in ("ios", "macos", "apple", "shadowrocket", "clashx", "raycast", "vs code", "cursor"))


def infer_package(app_name: str, uri: str, label: str = "") -> str:
    # Check longer/more-specific names first (e.g. "企业微信" before "微信")
    for text in (label, app_name):
        low = text.strip().lower()
        if not low:
            continue
        for k in sorted(APP_NAME_TO_PACKAGE.keys(), key=len, reverse=True):
            if k in low:
                return APP_NAME_TO_PACKAGE[k]
    scheme = uri.split("://", 1)[0].lower()
    return SCHEME_TO_PACKAGE.get(scheme, f"unknown.{scheme}")


def make_variant_slug(seed_str: str, prefix: str = "dl") -> str:
    digest = hashlib.sha1(seed_str.encode("utf-8")).hexdigest()[:8]
    return f"{prefix}_{digest}"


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
    confidence: float = 0.48,
) -> dict[str, Any]:
    clean_uri = sanitize_uri_for_shell(uri)
    rec_id = f"{pkg}#{make_variant_slug(clean_uri)}"
    full_label = label if (not app_name or app_name == pkg or label.startswith(app_name)) else f"{app_name}{label}"
    extras = extract_uri_extras(clean_uri)
    am_cmd = (
        f'am start -a android.intent.action.VIEW -d "{clean_uri}"'
        if pkg.startswith("unknown.") or not _SAFE_PKG_RE.match(pkg)
        else f'am start -a android.intent.action.VIEW -d "{clean_uri}" {pkg}'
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
            "data_uri_template": clean_uri,
            "flags": [],
            "extras": extras,
            "am_command_template": am_cmd,
        },
        "deep_link": clean_uri,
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


def build_intent_record(
    pkg: str,
    app_name: str,
    label: str,
    action: str,
    data_uri_template: str | None,
    description: str,
    upstream_repo: str,
    upstream_license: str,
    updated_at: str,
    confidence: float = 0.62,
) -> dict[str, Any]:
    clean_action = action.strip()
    clean_data = sanitize_uri_for_shell(data_uri_template) if data_uri_template else None
    rec_id = f"{pkg}#{make_variant_slug(f'{clean_action}|{clean_data or ''}', prefix='intent')}"
    extras = extract_uri_extras(clean_data) if clean_data else []
    am_cmd = f"am start -a {clean_action}"
    if clean_data:
        am_cmd += f' -d "{clean_data}"'
    return {
        "schema_version": "1.0",
        "id": rec_id,
        "package": pkg,
        "activity": None,
        "component": None,
        "app_names": [app_name] if app_name else [pkg],
        "label": label,
        "aliases": [clean_action.split(".")[-1].lower().replace("_", " ")],
        "category": "system.settings" if pkg == "com.android.settings" else "system.intent",
        "description": description or f"通过 Android 标准隐式 Intent {clean_action} 打开{label}。",
        "post_launch_hint": "",
        "action_type": "intent",
        "intent": {
            "action": clean_action,
            "data_uri_template": clean_data,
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


def parse_markdown_schemes(text: str) -> list[dict[str, Any]]:
    """Return parsed records from Markdown tables or bullet lists (filtering iOS/macOS & deprecated lines)."""
    rows: list[dict[str, Any]] = []
    current_app = ""
    skip_section = False
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        hm = _HEADING_RE.match(s)
        if hm:
            heading = re.sub(r"[`*_]", "", hm.group(1)).strip()
            skip_section = is_non_android_section(heading)
            current_app = heading
            continue
        if skip_section:
            continue
        # Skip explicitly deprecated / strikethrough lines
        if "~~" in s or "已失效" in s:
            continue
        um = _URI_RE.search(s)
        if not um:
            continue
        uri = um.group(1).rstrip(")|,.`")
        if is_ios_only(uri):
            continue

        # Parse table row: | label | `uri` | desc |
        if s.startswith("|"):
            cells = [c.strip().strip("`") for c in s.strip("|").split("|")]
            label = cells[0] if cells else current_app
            desc = cells[2] if len(cells) >= 3 else ""
        else:
            # Parse bullet row: - 扫一扫：`weixin://scanqrcode`
            before = s[: um.start()].lstrip("-*• ").rstrip(":：-` ")
            label = before or current_app or uri.split("://", 1)[0]
            desc = ""

        # Under generic headings like "应用商店", the bullet label itself identifies the app
        app_hint = label if current_app in ("应用商店", "Lists", "📚 Lists") else current_app
        pkg = infer_package(app_hint, uri, label=label if current_app == "应用商店" else "")
        rows.append(
            {
                "kind": "deeplink",
                "pkg": pkg,
                "app_name": app_hint or pkg,
                "label": label,
                "uri": uri,
                "desc": desc,
                "confidence": 0.48,
            }
        )
    return rows


def _combine_scheme_param(scheme: str, param: str) -> str:
    p = param.strip()
    if "://" in p:
        uri = p
    else:
        uri = f"{scheme}{p}"
    # If URI ends with '=' (e.g. 'userinfo?uid='), attach a placeholder '{value}'
    if uri.endswith("="):
        key = re.findall(r"([A-Za-z0-9_]+)=$", uri)
        pname = key[0] if key else "value"
        uri = f"{uri}{{{pname}}}"
    elif uri.endswith("/") and not uri.endswith("://"):
        # e.g. 'zhihu://question/' -> 'zhihu://question/{id}'
        seg = uri.rstrip("/").rsplit("/", 1)[-1]
        pname = f"{seg}_id" if seg.isidentifier() else "id"
        uri = f"{uri}{{{pname}}}"
    return uri


def parse_json_schemes(text: str) -> list[dict[str, Any]]:
    """Support b1tzer/url-schemes-collection JSON structure (android_schemes.json & app_schemes.json)."""
    data = json.loads(text)
    if isinstance(data, list):
        items = data
    else:
        items = (
            data.get("android_system")
            or data.get("common_apps")
            or data.get("schemes")
            or data.get("apps")
            or []
        )
    rows: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        scheme = (item.get("scheme") or item.get("uri") or item.get("deep_link") or "").strip()
        if not scheme or is_ios_only(scheme):
            continue
        app_name = (item.get("app_name") or item.get("app") or "").strip()
        raw_pkg = (
            item.get("android_package_name")
            or item.get("package_name")
            or item.get("package")
            or infer_package(app_name, scheme)
        ).strip()
        pkg = UPSTREAM_PKG_FIXES.get((app_name, raw_pkg), raw_pkg)
        base_desc = (item.get("description") or "").strip()
        params = item.get("parameters") or []

        # Case 1: Android Settings standard intent actions (android.settings.*)
        if scheme.startswith("android.settings."):
            if scheme.endswith(".") and params:
                for p in params:
                    if not isinstance(p, dict):
                        continue
                    act_suffix = (p.get("param") or "").strip()
                    pdesc = (p.get("description") or act_suffix).strip()
                    if not act_suffix:
                        continue
                    rows.append(
                        {
                            "kind": "intent",
                            "pkg": "com.android.settings",
                            "app_name": "系统设置",
                            "label": pdesc,
                            "action": f"{scheme}{act_suffix}",
                            "data_uri": None,
                            "desc": f"打开 Android {pdesc}（{scheme}{act_suffix}）。",
                            "confidence": 0.62,
                        }
                    )
            else:
                rows.append(
                    {
                        "kind": "intent",
                        "pkg": "com.android.settings",
                        "app_name": "系统设置",
                        "label": app_name or scheme.rsplit(".", 1)[-1],
                        "action": scheme,
                        "data_uri": None,
                        "desc": base_desc or f"打开 Android {app_name}（{scheme}）。",
                        "confidence": 0.62,
                    }
                )
            continue

        # Case 2: App details settings (`package:`)
        if scheme == "package:":
            rows.append(
                {
                    "kind": "intent",
                    "pkg": "com.android.settings",
                    "app_name": "系统设置",
                    "label": app_name or "应用详情设置",
                    "action": "android.settings.APPLICATION_DETAILS_SETTINGS",
                    "data_uri": "package:{package_name}",
                    "desc": base_desc or "打开指定包名的 Android 应用详情设置页。",
                    "confidence": 0.62,
                }
            )
            continue

        # Case 3: System URI schemes (tel://, sms://, geo:, content://)
        if scheme in ("tel://", "sms://"):
            proto = scheme.rstrip("/")
            rows.append(
                {
                    "kind": "deeplink",
                    "pkg": pkg,
                    "app_name": app_name or pkg,
                    "label": f"{app_name}（指定号码）",
                    "uri": f"{proto}{{phone_number}}",
                    "desc": base_desc,
                    "confidence": 0.55,
                }
            )
            continue
        if scheme == "geo:":
            rows.append(
                {
                    "kind": "deeplink",
                    "pkg": pkg,
                    "app_name": app_name or pkg,
                    "label": f"{app_name}搜索位置",
                    "uri": "geo:0,0?q={query}",
                    "desc": base_desc or "在地图应用中搜索指定地点。",
                    "confidence": 0.55,
                }
            )
            continue

        # Case 4: App URL schemes with sub-route parameters
        emitted_sub = False
        if isinstance(params, list) and params:
            for p in params:
                if not isinstance(p, dict):
                    continue
                pval = (p.get("param") or "").strip()
                pdesc = (p.get("description") or "").strip()
                if not pval or pval in ("dl/",):
                    continue
                # Skip placeholder-only Chinese text params like "电话号码"
                if re.search(r"[\u4e00-\u9fff]", pval) and "://" not in pval and "=" not in pval:
                    continue
                full_uri = _combine_scheme_param(scheme, pval)
                if is_ios_only(full_uri):
                    continue
                sub_label = pdesc or pval
                rows.append(
                    {
                        "kind": "deeplink",
                        "pkg": pkg,
                        "app_name": app_name or pkg,
                        "label": sub_label,
                        "uri": full_uri,
                        "desc": f"{app_name}：{pdesc}" if pdesc else base_desc,
                        "confidence": 0.52,
                    }
                )
                emitted_sub = True

        if not emitted_sub:
            rows.append(
                {
                    "kind": "deeplink",
                    "pkg": pkg,
                    "app_name": app_name or pkg,
                    "label": item.get("name") or app_name or scheme,
                    "uri": scheme,
                    "desc": base_desc,
                    "confidence": 0.52,
                }
            )
    return rows


def convert_url_schemes(
    input_path: Path,
    output_dir: Path,
    upstream_repo: str = DEFAULT_UPSTREAM_REPO,
    upstream_license: str = DEFAULT_UPSTREAM_LICENSE,
    updated_at: str = DEFAULT_IMPORTED_AT,
) -> dict[str, Any]:
    raw = input_path.read_text(encoding="utf-8")
    if input_path.suffix.lower() == ".json":
        parsed = parse_json_schemes(raw)
    else:
        parsed = parse_markdown_schemes(raw)

    by_pkg: dict[str, dict[str, dict[str, Any]]] = {}
    for item in parsed:
        pkg = item["pkg"]
        if item["kind"] == "intent":
            rec = build_intent_record(
                pkg=pkg,
                app_name=item["app_name"],
                label=item["label"],
                action=item["action"],
                data_uri_template=item.get("data_uri"),
                description=item["desc"],
                upstream_repo=upstream_repo,
                upstream_license=upstream_license,
                updated_at=updated_at,
                confidence=item["confidence"],
            )
        else:
            rec = build_deeplink_record(
                pkg=pkg,
                app_name=item["app_name"],
                label=item["label"],
                uri=item["uri"],
                description=item["desc"],
                upstream_repo=upstream_repo,
                upstream_license=upstream_license,
                updated_at=updated_at,
                confidence=item["confidence"],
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
    parser.add_argument("--imported-at", default=DEFAULT_IMPORTED_AT)
    args = parser.parse_args(argv)

    summary = convert_url_schemes(
        input_path=args.input,
        output_dir=args.output_dir,
        upstream_repo=args.source_repo,
        upstream_license=args.license,
        updated_at=args.imported_at,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
