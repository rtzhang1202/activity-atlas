#!/usr/bin/env python3
"""
ActivityAtlas deterministic SQLite + FTS5 index builder.

Compiles sharded Git source-of-truth JSONL files under `data/packages/*.jsonl`
into a single read-only runtime index (`data/atlas.sqlite`) + `data/manifest.json`.

Design goals (per research/01-数据库形态调研.md):
- Zero third-party runtime dependencies (pure Python 3.10+ stdlib).
- Build-time Chinese pre-tokenization (word tokens + CJK 2-grams + pinyin initials
  + English/camelCase tokens) indexed with native SQLite FTS5 `unicode61`.
- Strict Schema v1.0 & shell-injection validation on `am_command_template`.
- Byte-for-byte deterministic SQLite output (same inputs => identical SHA-256).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

BUILDER_VERSION = "0.1.0"
SCHEMA_VERSION = "1.0"

# Forbidden shell metacharacters in am_command_template to prevent command injection.
SHELL_INJECTION_RE = re.compile(r"(;|&&|\|\||\||`|\$\(|\n|\r)")

# Valid enumerations
VALID_ACTION_TYPES = {"activity", "deeplink", "intent"}
VALID_PRIVILEGES = {"none", "adb_or_shizuku", "root", "unknown"}

# GB2312 Level-1 Hanzi pinyin initial boundary table (sorted strictly by pinyin in GBK).
# Covers all 3,755 common Chinese characters deterministically with zero external deps.
_GBK_PINYIN_BOUNDARIES: list[tuple[int, str]] = [
    (0xB0A1, "a"),
    (0xB0C5, "b"),
    (0xB2C1, "c"),
    (0xB4EE, "d"),
    (0xB6EA, "e"),
    (0xB7A2, "f"),
    (0xB8C1, "g"),
    (0xB9FE, "h"),
    (0xBBF7, "j"),
    (0xBFA6, "k"),
    (0xC0AC, "l"),
    (0xC2E8, "m"),
    (0xC4C3, "n"),
    (0xC5B6, "o"),
    (0xC5BE, "p"),
    (0xC6DA, "q"),
    (0xC8BB, "r"),
    (0xC8F6, "s"),
    (0xCBFA, "t"),
    (0xCDDA, "w"),
    (0xCEF4, "x"),
    (0xD1B9, "y"),
    (0xD4D1, "z"),
]

# Built-in domain lexicon for deterministic Chinese word segmentation (max-forward matching).
# Keeps zero external dependencies while producing clean word-level tokens alongside 2-grams.
_DOMAIN_LEXICON: frozenset[str] = frozenset(
    {
        "扫一扫",
        "扫描二维码",
        "扫二维码",
        "二维码",
        "条形码",
        "核销码",
        "付款码",
        "收款码",
        "收付款",
        "乘车码",
        "健康码",
        "微信",
        "支付宝",
        "高德地图",
        "高德",
        "百度地图",
        "美团",
        "淘宝",
        "京东",
        "拼多多",
        "抖音",
        "小红书",
        "哔哩哔哩",
        "网易云音乐",
        "微博",
        "知乎",
        "滴滴",
        "路线规划",
        "导航",
        "打车",
        "外卖",
        "订单",
        "搜索",
        "设置",
        "系统设置",
        "无线网络",
        "网络设置",
        "通知历史",
        "通知历史记录",
        "相机",
        "拍照",
        "照相机",
        "相册",
        "首页",
        "主页",
        "消息",
        "聊天",
        "朋友圈",
        "收藏",
        "钱包",
        "支付",
        "账单",
        "扫码",
        "深链",
        "打开",
        "启动",
        "历史",
        "记录",
        "语音",
        "向商家付款",
        "微信支付",
        "支付宝扫一扫",
        "微信扫一扫",
        "微信付款码",
        "支付宝付款码",
    }
)
_MAX_WORD_LEN = max(len(w) for w in _DOMAIN_LEXICON)

_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_ASCII_WORD_RE = re.compile(r"[A-Za-z0-9]+")
_CAMEL_SPLIT_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z]|\d|\b)|[A-Z]?[a-z]+|\d+")


def hanzi_pinyin_initial(ch: str) -> str:
    """Return the lowercase pinyin initial (a-z) for a GBK Level-1 Chinese char, or ''."""
    try:
        raw = ch.encode("gbk")
    except UnicodeEncodeError:
        return ""
    if len(raw) != 2:
        return ""
    code = (raw[0] << 8) | raw[1]
    if code < 0xB0A1 or code > 0xD7F9:
        return ""
    initial = "a"
    for boundary, letter in _GBK_PINYIN_BOUNDARIES:
        if code >= boundary:
            initial = letter
        else:
            break
    return initial


def segment_cjk_run(run: str) -> list[str]:
    """Deterministic max-forward-matching Chinese segmentation + CJK 2-grams."""
    tokens: list[str] = []
    # Whole run as a token if concise
    if len(run) <= 8:
        tokens.append(run)

    # Max forward matching with built-in domain lexicon
    i = 0
    n = len(run)
    while i < n:
        matched = None
        max_j = min(n, i + _MAX_WORD_LEN)
        for j in range(max_j, i + 1, -1):
            cand = run[i:j]
            if cand in _DOMAIN_LEXICON:
                matched = cand
                break
        if matched:
            tokens.append(matched)
            i += len(matched)
        else:
            i += 1

    # CJK 2-grams (guarantees recall for arbitrary 2-char queries like 扫码/付款/通知)
    if n == 1:
        tokens.append(run)
    else:
        for k in range(n - 1):
            tokens.append(run[k : k + 2])

    return tokens


def pinyin_initials_for_run(run: str) -> list[str]:
    """Generate pinyin initial acronyms for a CJK run and its lexicon sub-words."""
    out: list[str] = []
    full = "".join(hanzi_pinyin_initial(ch) for ch in run)
    if len(full) >= 2:
        out.append(full)

    # Also compute initials for matched sub-words (e.g., 微信扫一扫 -> wx, sys)
    i = 0
    n = len(run)
    while i < n:
        matched = None
        for j in range(min(n, i + _MAX_WORD_LEN), i + 1, -1):
            cand = run[i:j]
            if cand in _DOMAIN_LEXICON:
                matched = cand
                break
        if matched:
            sub = "".join(hanzi_pinyin_initial(ch) for ch in matched)
            if len(sub) >= 2:
                out.append(sub)
            i += len(matched)
        else:
            i += 1
    return out


def pretokenize_texts(texts: list[str]) -> str:
    """
    Build space-separated pre-tokenized search string for SQLite FTS5 `unicode61`:
    - Chinese lexicon word tokens + CJK 2-grams
    - Pinyin initials for Chinese phrases & words
    - Lowercased ASCII words + camelCase splits (e.g. BaseScanUI -> base scan ui)
    Deduplicated while preserving deterministic order.
    """
    seen: set[str] = set()
    ordered: list[str] = []

    def add(tok: str) -> None:
        t = tok.strip().lower()
        if t and t not in seen:
            seen.add(t)
            ordered.append(t)

    for text in texts:
        if not text:
            continue
        # 1. CJK runs: words + 2-grams + pinyin initials
        for match in _CJK_RUN_RE.finditer(text):
            run = match.group(0)
            for tok in segment_cjk_run(run):
                add(tok)
            for ini in pinyin_initials_for_run(run):
                add(ini)

        # 2. ASCII / alphanumeric tokens + camelCase splits
        for match in _ASCII_WORD_RE.finditer(text):
            word = match.group(0)
            add(word)
            parts = _CAMEL_SPLIT_RE.findall(word)
            if len(parts) > 1:
                for p in parts:
                    if len(p) >= 2:
                        add(p)

    return " ".join(ordered)


def normalize_component(component: str | None, package: str | None = None) -> tuple[str | None, str | None, str | None]:
    """
    Normalize Android component name to canonical shorthand `<package>/.<SubClass>`
    when the class lives under `<package>.`, keeping `<package>/<other.Class>` otherwise.
    Returns (package, activity, component).
    """
    if not component:
        return package, None, None
    comp = component.strip().replace("\\/", "/")
    if "/" not in comp:
        return package, comp, f"{package}/{comp}" if package else comp
    pkg, cls = comp.split("/", 1)
    pkg = pkg.strip()
    cls = cls.strip()
    if cls.startswith(pkg + "."):
        cls = cls[len(pkg) :]  # keep leading dot
    return pkg, cls, f"{pkg}/{cls}"


def normalize_record(raw: dict[str, Any], pkg_index: dict[str, Any]) -> dict[str, Any]:
    """
    Normalize and validate an ActivityAtlas v1.0 record (also accepting Report-01
    `launch` nesting or minimal KeyPilot `{component, label, source, updatedAt}`).
    """
    rec = dict(raw)

    # Support legacy Report-01 `launch` block by mapping into `action_type` + `intent`
    if "launch" in rec and "intent" not in rec:
        launch = rec.get("launch") or {}
        rec.setdefault("action_type", launch.get("type", "activity"))
        rec["intent"] = {
            "action": launch.get("action"),
            "data_uri_template": launch.get("data_uri_template"),
            "flags": launch.get("flags") or [],
            "extras": launch.get("extras") or [],
            "am_command_template": launch.get("am_command_template"),
        }
        rec.setdefault("deep_link", launch.get("data_uri_template") if rec["action_type"] == "deeplink" else None)
        rec.setdefault("exported", launch.get("exported"))
        rec.setdefault("requires_privilege", launch.get("requires_privilege", "unknown"))

    pkg, act, comp = normalize_component(rec.get("component"), rec.get("package"))
    if not pkg:
        raise ValueError(f"Record missing package: {raw}")

    rec_id = rec.get("id") or comp
    if not rec_id:
        raise ValueError(f"Record missing both id and component: {raw}")
    if "/" in rec_id and "#" not in rec_id:
        _, _, norm_id = normalize_component(rec_id, pkg)
        rec_id = norm_id or rec_id

    label = (rec.get("label") or "").strip()
    if not label:
        raise ValueError(f"Record {rec_id} missing non-empty label")

    action_type = rec.get("action_type") or ("deeplink" if rec.get("deep_link") else "activity")
    if action_type not in VALID_ACTION_TYPES:
        raise ValueError(f"Record {rec_id} has invalid action_type: {action_type}")

    intent = dict(rec.get("intent") or {})
    deep_link = rec.get("deep_link") or intent.get("data_uri_template")
    if action_type == "deeplink" and deep_link and not intent.get("data_uri_template"):
        intent["data_uri_template"] = deep_link

    am_cmd = intent.get("am_command_template")
    if not am_cmd:
        if action_type == "deeplink" and deep_link:
            am_cmd = f'am start -a android.intent.action.VIEW -d "{deep_link}" {pkg}'
        elif action_type == "intent" and intent.get("action"):
            am_cmd = f'am start -a {intent["action"]}'
        elif comp:
            am_cmd = f"am start -n {comp}"
    if am_cmd and SHELL_INJECTION_RE.search(am_cmd):
        raise ValueError(f"Unsafe shell metacharacters detected in am_command_template for {rec_id}: {am_cmd}")
    intent["am_command_template"] = am_cmd
    intent.setdefault("action", "android.intent.action.VIEW" if action_type == "deeplink" else None)
    intent.setdefault("data_uri_template", deep_link)
    intent.setdefault("flags", [])
    intent.setdefault("extras", [])

    exported = rec.get("exported")
    if exported not in (True, False, None):
        if str(exported).lower() == "unknown":
            exported = None
        else:
            raise ValueError(f"Record {rec_id} invalid exported value: {exported}")

    priv = rec.get("requires_privilege")
    if not priv:
        if exported is True or action_type == "deeplink":
            priv = "none"
        elif exported is False:
            priv = "adb_or_shizuku"
        else:
            priv = "unknown"
    if priv not in VALID_PRIVILEGES:
        raise ValueError(f"Record {rec_id} invalid requires_privilege: {priv}")

    prov = dict(rec.get("provenance") or {})
    source = prov.get("source") or rec.get("source") or "community"
    collector = prov.get("collector") or rec.get("collector") or "manual"
    updated_at = prov.get("updatedAt") or prov.get("updated_at") or rec.get("updatedAt") or ""
    updated_at_str = str(updated_at)

    confidence = rec.get("confidence")
    if confidence is None:
        confidence = prov.get("confidence", 0.60)
    confidence = float(confidence)
    if not (0.0 <= confidence <= 1.0):
        raise ValueError(f"Record {rec_id} confidence out of [0, 1]: {confidence}")

    prov["source"] = source
    prov["collector"] = collector
    prov["updatedAt"] = updated_at_str
    prov.setdefault("verified_count", 0)
    prov.setdefault("failure_count", 0)
    prov.setdefault("contributors", [])

    pkg_meta = (pkg_index.get("packages") or {}).get(pkg) or {}
    app_names = rec.get("app_names") or pkg_meta.get("app_names") or [pkg]
    aliases = rec.get("aliases") or []
    compatibility = dict(rec.get("compatibility") or {})
    compatibility.setdefault("region", pkg_meta.get("region", "CN"))
    compatibility.setdefault("verified_versions", [])
    compatibility.setdefault("preconditions", [])

    return {
        "schema_version": str(rec.get("schema_version") or SCHEMA_VERSION),
        "id": rec_id,
        "package": pkg,
        "activity": act,
        "component": comp,
        "app_names": list(app_names),
        "label": label,
        "aliases": list(aliases),
        "category": rec.get("category") or pkg_meta.get("category") or "uncategorized",
        "description": rec.get("description") or "",
        "post_launch_hint": rec.get("post_launch_hint") or "",
        "action_type": action_type,
        "intent": intent,
        "deep_link": deep_link,
        "exported": exported,
        "requires_privilege": priv,
        "compatibility": compatibility,
        "confidence": confidence,
        "provenance": prov,
    }


def load_source_records(packages_dir: Path, packages_index_path: Path | None) -> tuple[list[dict[str, Any]], dict[str, Any], str]:
    """
    Load all sharded JSONL files under `packages_dir` deterministically.
    Returns (sorted_records, packages_index_dict, canonical_source_sha256).
    """
    pkg_index: dict[str, Any] = {"schema_version": SCHEMA_VERSION, "packages": {}}
    if packages_index_path and packages_index_path.exists():
        pkg_index = json.loads(packages_index_path.read_text(encoding="utf-8"))

    jsonl_files = sorted(p for p in packages_dir.glob("*.jsonl") if p.is_file())
    if not jsonl_files:
        raise FileNotFoundError(f"No *.jsonl files found under {packages_dir}")

    hasher = hashlib.sha256()
    if packages_index_path and packages_index_path.exists():
        hasher.update(b"packages_index.json\n")
        hasher.update(json.dumps(pkg_index, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        hasher.update(b"\n")

    records_by_id: dict[str, dict[str, Any]] = {}
    for fp in jsonl_files:
        hasher.update(fp.name.encode("utf-8") + b"\n")
        for lineno, line in enumerate(fp.read_text(encoding="utf-8").splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                raw = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON in {fp.name}:{lineno}: {exc}") from exc
            norm = normalize_record(raw, pkg_index)
            expected_pkg = fp.stem
            if norm["package"] != expected_pkg:
                raise ValueError(
                    f"Sharding violation in {fp.name}:{lineno}: record package '{norm['package']}' != '{expected_pkg}'"
                )
            if norm["id"] in records_by_id:
                raise ValueError(f"Duplicate id '{norm['id']}' in {fp.name}:{lineno}")
            records_by_id[norm["id"]] = norm
            canonical_line = json.dumps(norm, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            hasher.update(canonical_line.encode("utf-8") + b"\n")

    sorted_records = [records_by_id[k] for k in sorted(records_by_id.keys())]
    return sorted_records, pkg_index, hasher.hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_sqlite(
    packages_dir: Path,
    output_sqlite: Path,
    packages_index_path: Path | None = None,
    manifest_path: Path | None = None,
) -> dict[str, Any]:
    """Build deterministic SQLite + FTS5 database and optional manifest.json."""
    records, pkg_index, source_sha256 = load_source_records(packages_dir, packages_index_path)

    output_sqlite.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_sqlite.with_suffix(output_sqlite.suffix + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    conn = sqlite3.connect(str(tmp_path))
    try:
        conn.execute("PRAGMA journal_mode = DELETE;")
        conn.execute("PRAGMA synchronous = FULL;")
        conn.execute("PRAGMA page_size = 4096;")
        conn.execute("PRAGMA temp_store = MEMORY;")

        conn.executescript(
            """
            CREATE TABLE meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE packages (
                package TEXT PRIMARY KEY,
                app_names_json TEXT NOT NULL,
                category TEXT,
                region TEXT,
                entry_count INTEGER NOT NULL
            );

            CREATE TABLE activities (
                id TEXT PRIMARY KEY,
                package TEXT NOT NULL,
                activity TEXT,
                component TEXT,
                app_names_json TEXT NOT NULL,
                label TEXT NOT NULL,
                aliases_json TEXT NOT NULL,
                category TEXT,
                description TEXT,
                post_launch_hint TEXT,
                action_type TEXT NOT NULL,
                intent_json TEXT NOT NULL,
                am_command_template TEXT,
                deep_link TEXT,
                exported INTEGER,
                requires_privilege TEXT NOT NULL,
                compatibility_json TEXT NOT NULL,
                confidence REAL NOT NULL,
                source TEXT NOT NULL,
                collector TEXT,
                updated_at TEXT,
                provenance_json TEXT NOT NULL,
                search_tokens TEXT NOT NULL,
                raw_json TEXT NOT NULL
            );

            CREATE INDEX idx_activities_package ON activities(package);
            CREATE INDEX idx_activities_component ON activities(component);
            CREATE INDEX idx_activities_action_type ON activities(action_type);

            CREATE VIRTUAL TABLE activities_fts USING fts5(
                id UNINDEXED,
                package UNINDEXED,
                label_tokens,
                alias_tokens,
                app_tokens,
                meta_tokens,
                tokenize = 'unicode61 remove_diacritics 2'
            );
            """
        )

        # Aggregate packages deterministically
        pkg_counts: dict[str, int] = {}
        pkg_app_names: dict[str, list[str]] = {}
        latest_updated_at = ""
        for rec in records:
            pkg = rec["package"]
            pkg_counts[pkg] = pkg_counts.get(pkg, 0) + 1
            pkg_app_names.setdefault(pkg, rec["app_names"])
            u = rec["provenance"].get("updatedAt") or ""
            if u > latest_updated_at:
                latest_updated_at = u

        idx_packages = pkg_index.get("packages") or {}
        for pkg in sorted(pkg_counts.keys()):
            pmeta = idx_packages.get(pkg) or {}
            app_names = pmeta.get("app_names") or pkg_app_names.get(pkg) or [pkg]
            conn.execute(
                "INSERT INTO packages (package, app_names_json, category, region, entry_count) VALUES (?, ?, ?, ?, ?)",
                (
                    pkg,
                    json.dumps(app_names, ensure_ascii=False, separators=(",", ":")),
                    pmeta.get("category", "uncategorized"),
                    pmeta.get("region", "CN"),
                    pkg_counts[pkg],
                ),
            )

        for rec in records:
            label_tokens = pretokenize_texts([rec["label"]])
            alias_tokens = pretokenize_texts(rec["aliases"])
            app_tokens = pretokenize_texts(rec["app_names"] + [rec["package"]])
            meta_tokens = pretokenize_texts(
                [
                    rec["description"],
                    rec["category"],
                    rec["activity"] or "",
                    rec["deep_link"] or "",
                ]
            )
            combined_tokens = " ".join(t for t in (label_tokens, alias_tokens, app_tokens, meta_tokens) if t)

            exported_int = None if rec["exported"] is None else (1 if rec["exported"] else 0)
            raw_json = json.dumps(rec, sort_keys=True, ensure_ascii=False, separators=(",", ":"))

            conn.execute(
                """
                INSERT INTO activities (
                    id, package, activity, component, app_names_json, label, aliases_json,
                    category, description, post_launch_hint, action_type, intent_json,
                    am_command_template, deep_link, exported, requires_privilege,
                    compatibility_json, confidence, source, collector, updated_at,
                    provenance_json, search_tokens, raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec["id"],
                    rec["package"],
                    rec["activity"],
                    rec["component"],
                    json.dumps(rec["app_names"], ensure_ascii=False, separators=(",", ":")),
                    rec["label"],
                    json.dumps(rec["aliases"], ensure_ascii=False, separators=(",", ":")),
                    rec["category"],
                    rec["description"],
                    rec["post_launch_hint"],
                    rec["action_type"],
                    json.dumps(rec["intent"], sort_keys=True, ensure_ascii=False, separators=(",", ":")),
                    rec["intent"].get("am_command_template"),
                    rec["deep_link"],
                    exported_int,
                    rec["requires_privilege"],
                    json.dumps(rec["compatibility"], sort_keys=True, ensure_ascii=False, separators=(",", ":")),
                    rec["confidence"],
                    rec["provenance"]["source"],
                    rec["provenance"]["collector"],
                    rec["provenance"]["updatedAt"],
                    json.dumps(rec["provenance"], sort_keys=True, ensure_ascii=False, separators=(",", ":")),
                    combined_tokens,
                    raw_json,
                ),
            )

            conn.execute(
                """
                INSERT INTO activities_fts (id, package, label_tokens, alias_tokens, app_tokens, meta_tokens)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (rec["id"], rec["package"], label_tokens, alias_tokens, app_tokens, meta_tokens),
            )

        meta_rows = [
            ("builder_version", BUILDER_VERSION),
            ("entry_count", str(len(records))),
            ("latest_updated_at", latest_updated_at),
            ("package_count", str(len(pkg_counts))),
            ("schema_version", SCHEMA_VERSION),
            ("source_sha256", source_sha256),
        ]
        conn.executemany("INSERT INTO meta (key, value) VALUES (?, ?)", meta_rows)

        # Optimize FTS5 segments and VACUUM for deterministic page layout
        conn.execute("INSERT INTO activities_fts(activities_fts) VALUES('optimize');")
        conn.commit()
        conn.execute("VACUUM;")
        conn.commit()
    finally:
        conn.close()

    os.replace(tmp_path, output_sqlite)
    sqlite_sha256 = sha256_file(output_sqlite)

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "builder_version": BUILDER_VERSION,
        "entry_count": len(records),
        "package_count": len(pkg_counts),
        "latest_updated_at": latest_updated_at,
        "source_sha256": source_sha256,
        "sqlite_file": output_sqlite.name,
        "sqlite_bytes": output_sqlite.stat().st_size,
        "sqlite_sha256": sqlite_sha256,
    }

    if manifest_path:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    return manifest


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Build deterministic ActivityAtlas SQLite + FTS5 runtime index.")
    parser.add_argument(
        "--packages-dir",
        type=Path,
        default=repo_root / "data" / "packages",
        help="Directory containing sharded <package>.jsonl source files",
    )
    parser.add_argument(
        "--packages-index",
        type=Path,
        default=repo_root / "data" / "packages_index.json",
        help="Optional packages_index.json metadata file",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=repo_root / "data" / "atlas.sqlite",
        help="Output SQLite database path",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=repo_root / "data" / "manifest.json",
        help="Output manifest JSON path (pass '' to skip)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    manifest_path = args.manifest if str(args.manifest).strip() else None
    manifest = build_sqlite(
        packages_dir=args.packages_dir,
        output_sqlite=args.output,
        packages_index_path=args.packages_index,
        manifest_path=manifest_path,
    )
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
