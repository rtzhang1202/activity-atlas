#!/usr/bin/env python3
"""
ActivityAtlas zero-dependency runtime query CLI.

Designed for LLM agent harnesses (Hermes / Mobilerun / OpenClaw / Termux) and
human developers. Reads the compiled read-only `data/atlas.sqlite` (FTS5 + B-Tree)
and overlays local `data/user_overrides.jsonl` (highest priority, KeyPilot-compatible).

Subcommands:
  search <query>     Semantic/fuzzy search (Chinese words, 2-grams, pinyin initials, English)
  list [--pkg PKG]   List packages or activities within a package
  get <component>    Exact lookup by id or component (auto-normalizes pkg/.Cls vs pkg/pkg.Cls)
  feedback <id>      Append ok/fail telemetry to user_overrides.jsonl
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Privilege ordering for optional filtering
PRIV_RANK = {"none": 0, "adb_or_shizuku": 1, "root": 2, "unknown": 1}

# Compact Chinese query tokenization (matches build/atlas_build.py pre-tokenization)
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_ASCII_WORD_RE = re.compile(r"[A-Za-z0-9]+")
_CAMEL_SPLIT_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z]|\d|\b)|[A-Z]?[a-z]+|\d+")


def normalize_component(component: str | None, package: str | None = None) -> tuple[str | None, str | None, str | None]:
    if not component:
        return package, None, None
    comp = component.strip().replace("\\/", "/")
    if "/" not in comp:
        return package, comp, f"{package}/{comp}" if package else comp
    pkg, cls = comp.split("/", 1)
    pkg = pkg.strip()
    cls = cls.strip()
    if cls.startswith(pkg + "."):
        cls = cls[len(pkg) :]
    return pkg, cls, f"{pkg}/{cls}"


def extract_query_tokens(query: str) -> list[str]:
    """
    Tokenize user query into FTS5-safe terms aligned with build-time pre-tokenization:
    - Whole CJK run + CJK 2-grams (so '扫一扫' -> ['扫一扫', '扫一', '一扫'])
    - Lowercased ASCII words + camelCase splits
    """
    seen: set[str] = set()
    tokens: list[str] = []

    def add(tok: str) -> None:
        t = tok.strip().lower()
        if t and t not in seen:
            seen.add(t)
            tokens.append(t)

    for m in _CJK_RUN_RE.finditer(query):
        run = m.group(0)
        if len(run) <= 8:
            add(run)
        if len(run) == 1:
            add(run)
        else:
            for i in range(len(run) - 1):
                add(run[i : i + 2])

    for m in _ASCII_WORD_RE.finditer(query):
        w = m.group(0)
        add(w)
        parts = _CAMEL_SPLIT_RE.findall(w)
        if len(parts) > 1:
            for p in parts:
                if len(p) >= 2:
                    add(p)

    return tokens


def load_user_overrides(overrides_path: Path | None) -> dict[str, dict[str, Any]]:
    """
    Load local user_overrides.jsonl (highest priority).
    Supports both full ActivityAtlas v1.0 records and KeyPilot flat lines:
      {"component": "com.tencent.mm/...", "label": "微信扫一扫", "source": "user", "updatedAt": ...}
    Later lines override earlier lines for the same normalized id.
    """
    overrides: dict[str, dict[str, Any]] = {}
    if not overrides_path or not overrides_path.exists():
        return overrides

    for line in overrides_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        try:
            obj = json.loads(s)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue

        raw_id = obj.get("id") or obj.get("component")
        if not raw_id:
            continue
        pkg, act, comp = normalize_component(obj.get("component") or (raw_id if "/" in raw_id else None), obj.get("package"))
        norm_id = comp if (comp and "#" not in str(raw_id)) else str(raw_id)
        if "/" in norm_id and "#" not in norm_id:
            _, _, norm_id = normalize_component(norm_id, pkg)
            norm_id = norm_id or str(raw_id)

        entry = dict(obj)
        entry["id"] = norm_id
        if pkg:
            entry["package"] = pkg
        if act:
            entry["activity"] = act
        if comp:
            entry["component"] = comp
        overrides[norm_id] = entry

    return overrides


def apply_override(base: dict[str, Any], ov: dict[str, Any]) -> dict[str, Any]:
    """Merge a user_overrides.jsonl record on top of a base SQLite record."""
    merged = dict(base)
    for field in ("label", "aliases", "description", "post_launch_hint", "action_type", "deep_link", "exported", "requires_privilege", "confidence"):
        if field in ov and ov[field] is not None:
            merged[field] = ov[field]
    if "intent" in ov and isinstance(ov["intent"], dict):
        intent = dict(merged.get("intent") or {})
        intent.update(ov["intent"])
        merged["intent"] = intent
        if intent.get("am_command_template"):
            merged["am_command_template"] = intent["am_command_template"]
    # Always reflect user override provenance
    merged["source"] = (ov.get("provenance") or {}).get("source") or ov.get("source") or "user"
    merged["updated_at"] = str(
        (ov.get("provenance") or {}).get("updatedAt")
        or ov.get("updatedAt")
        or merged.get("updated_at")
        or ""
    )
    if ov.get("label") and base.get("label") and ov["label"] != base["label"]:
        aliases = list(merged.get("aliases") or [])
        if base["label"] not in aliases:
            aliases.insert(0, base["label"])
        merged["aliases"] = aliases
    return merged


def override_only_to_record(ov: dict[str, Any]) -> dict[str, Any]:
    """Convert a standalone override (not yet in atlas.sqlite) into a queryable record."""
    pkg = ov.get("package") or ""
    comp = ov.get("component")
    action_type = ov.get("action_type") or ("deeplink" if ov.get("deep_link") else "activity")
    intent = dict(ov.get("intent") or {})
    am_cmd = intent.get("am_command_template") or (f"am start -n {comp}" if comp else "")
    exported = ov.get("exported")
    priv = ov.get("requires_privilege") or ("none" if exported is True else "adb_or_shizuku")
    return {
        "id": ov["id"],
        "package": pkg,
        "activity": ov.get("activity"),
        "component": comp,
        "app_names": ov.get("app_names") or [pkg],
        "label": ov.get("label") or ov["id"],
        "aliases": ov.get("aliases") or [],
        "category": ov.get("category") or "user_override",
        "description": ov.get("description") or "",
        "post_launch_hint": ov.get("post_launch_hint") or "",
        "action_type": action_type,
        "intent": intent,
        "am_command_template": am_cmd,
        "deep_link": ov.get("deep_link"),
        "exported": exported,
        "requires_privilege": priv,
        "compatibility": ov.get("compatibility") or {"preconditions": []},
        "confidence": float(ov.get("confidence", 0.95)),
        "source": (ov.get("provenance") or {}).get("source") or ov.get("source") or "user",
        "updated_at": str((ov.get("provenance") or {}).get("updatedAt") or ov.get("updatedAt") or ""),
    }


def row_to_record(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "package": row["package"],
        "activity": row["activity"],
        "component": row["component"],
        "app_names": json.loads(row["app_names_json"]),
        "label": row["label"],
        "aliases": json.loads(row["aliases_json"]),
        "category": row["category"],
        "description": row["description"],
        "post_launch_hint": row["post_launch_hint"],
        "action_type": row["action_type"],
        "intent": json.loads(row["intent_json"]),
        "am_command_template": row["am_command_template"],
        "deep_link": row["deep_link"],
        "exported": None if row["exported"] is None else bool(row["exported"]),
        "requires_privilege": row["requires_privilege"],
        "compatibility": json.loads(row["compatibility_json"]),
        "confidence": float(row["confidence"]),
        "source": row["source"],
        "updated_at": row["updated_at"],
    }


def compact_hit(rec: dict[str, Any], include_extra_meta: bool = False) -> dict[str, Any]:
    """
    Compact LLM-friendly hit representation (~55-65 tokens/hit, <= ~220 tokens for Top-3).
    """
    extras = (rec.get("intent") or {}).get("extras") or []
    params = [
        {
            "k": e["key"],
            "t": e.get("type", "string"),
            "req": bool(e.get("required", False)),
        }
        for e in extras
        if isinstance(e, dict) and "key" in e
    ]
    hit: dict[str, Any] = {
        "id": rec["id"],
        "label": rec["label"],
        "type": rec["action_type"],
        "am_cmd": rec["am_command_template"],
        "priv": rec["requires_privilege"],
        "conf": round(float(rec["confidence"]), 2),
        "source": rec["source"],
    }
    if params:
        hit["params"] = params
    if include_extra_meta:
        hit["pkg"] = rec["package"]
        hit["exported"] = rec["exported"]
        if rec.get("deep_link"):
            hit["deep_link"] = rec["deep_link"]
        preconds = (rec.get("compatibility") or {}).get("preconditions") or []
        if preconds:
            hit["pre"] = preconds
    return hit


def open_readonly_db(db_path: Path) -> sqlite3.Connection:
    if not db_path.exists():
        raise FileNotFoundError(
            f"SQLite index not found at {db_path}. Run `python build/atlas_build.py` first."
        )
    uri = f"file:{db_path.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def cmd_search(
    conn: sqlite3.Connection,
    overrides: dict[str, dict[str, Any]],
    query: str,
    pkg: str | None,
    limit: int,
    max_privilege: str | None,
) -> dict[str, Any]:
    tokens = extract_query_tokens(query)
    if not tokens:
        return {"query": query, "hits": [], "hint": "Empty query."}

    # Build FTS5 MATCH expression: quote each token to avoid FTS syntax errors
    fts_expr = " OR ".join(f'"{t.replace(chr(34), "")}"' for t in tokens)

    sql = """
        SELECT a.*,
               bm25(activities_fts, 0.0, 0.0, 6.0, 4.0, 3.0, 1.0) AS bm25_score
        FROM activities_fts
        JOIN activities a ON a.id = activities_fts.id
        WHERE activities_fts MATCH ?
    """
    params: list[Any] = [fts_expr]
    if pkg:
        sql += " AND a.package = ?"
        params.append(pkg)
    sql += " ORDER BY bm25_score ASC, a.confidence DESC, a.id ASC LIMIT ?"
    params.append(max(limit * 5, 20))

    rows = conn.execute(sql, params).fetchall()

    candidates: list[tuple[float, dict[str, Any]]] = []
    seen_ids: set[str] = set()
    q_lower = query.strip().lower()

    for row in rows:
        rec = row_to_record(row)
        bm25_val = float(row["bm25_score"])  # more negative = better match in SQLite FTS5
        if rec["id"] in overrides:
            rec = apply_override(rec, overrides[rec["id"]])
        seen_ids.add(rec["id"])

        # Priority boost: exact label/alias match + user override priority + confidence
        score = -bm25_val
        if q_lower == rec["label"].lower() or q_lower in rec["label"].lower():
            score += 8.0
        elif any(q_lower == a.lower() or q_lower in a.lower() for a in rec["aliases"]):
            score += 5.0
        if rec["source"] == "user":
            score += 3.0
        score += rec["confidence"] * 2.0
        candidates.append((score, rec))

    # Also check standalone user_overrides entries not yet present in sqlite (or matching updated label)
    for oid, ov in overrides.items():
        if oid in seen_ids:
            continue
        if pkg and ov.get("package") and ov.get("package") != pkg:
            continue
        rec = override_only_to_record(ov)
        haystack = " ".join([rec["label"], rec["description"], *rec["aliases"], *rec["app_names"], rec["id"]]).lower()
        if any(tok in haystack for tok in tokens):
            score = 12.0 + rec["confidence"] * 2.0
            candidates.append((score, rec))

    # Optional privilege filtering
    if max_privilege and max_privilege in PRIV_RANK:
        cap = PRIV_RANK[max_privilege]
        candidates = [(s, r) for s, r in candidates if PRIV_RANK.get(r["requires_privilege"], 1) <= cap]

    candidates.sort(key=lambda pair: (-pair[0], -pair[1]["confidence"], pair[1]["id"]))
    top_hits = [compact_hit(r) for _, r in candidates[:limit]]

    hint = "Fallback to GUI on SecurityException."
    if not top_hits:
        hint = "No hit; try broader keywords or `list --pkg <pkg>`."

    return {
        "query": query,
        "hits": top_hits,
        "hint": hint,
    }


def cmd_list(
    conn: sqlite3.Connection,
    overrides: dict[str, dict[str, Any]],
    pkg: str | None,
    limit: int,
    compact: bool,
) -> dict[str, Any]:
    if not pkg:
        rows = conn.execute(
            "SELECT package, app_names_json, category, region, entry_count FROM packages ORDER BY package ASC"
        ).fetchall()
        pkgs = [
            {
                "pkg": r["package"],
                "apps": json.loads(r["app_names_json"]),
                "count": r["entry_count"],
            }
            for r in rows
        ]
        return {"packages": pkgs, "total_packages": len(pkgs)}

    rows = conn.execute(
        "SELECT * FROM activities WHERE package = ? ORDER BY confidence DESC, id ASC LIMIT ?",
        (pkg, limit),
    ).fetchall()
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        rec = row_to_record(row)
        if rec["id"] in overrides:
            rec = apply_override(rec, overrides[rec["id"]])
        seen.add(rec["id"])
        if compact:
            items.append({"id": rec["id"], "label": rec["label"], "type": rec["action_type"], "priv": rec["requires_privilege"]})
        else:
            items.append(compact_hit(rec))

    for oid, ov in sorted(overrides.items()):
        if oid not in seen and ov.get("package") == pkg:
            rec = override_only_to_record(ov)
            if compact:
                items.append({"id": rec["id"], "label": rec["label"], "type": rec["action_type"], "priv": rec["requires_privilege"]})
            else:
                items.append(compact_hit(rec))

    return {"pkg": pkg, "count": len(items), "entries": items[:limit]}


def cmd_get(
    conn: sqlite3.Connection,
    overrides: dict[str, dict[str, Any]],
    target: str,
) -> dict[str, Any]:
    _, _, norm_comp = normalize_component(target) if "/" in target and "#" not in target else (None, None, target)
    lookup = norm_comp or target

    row = conn.execute(
        "SELECT * FROM activities WHERE id = ? OR component = ? LIMIT 1",
        (lookup, lookup),
    ).fetchone()

    if row:
        rec = row_to_record(row)
        if rec["id"] in overrides:
            rec = apply_override(rec, overrides[rec["id"]])
        return {
            "found": True,
            "entry": compact_hit(rec, include_extra_meta=True),
            "description": rec["description"],
            "post_launch_hint": rec["post_launch_hint"],
        }

    if lookup in overrides:
        rec = override_only_to_record(overrides[lookup])
        return {
            "found": True,
            "entry": compact_hit(rec, include_extra_meta=True),
            "description": rec["description"],
            "post_launch_hint": rec["post_launch_hint"],
        }

    return {"found": False, "target": target, "hint": "Component not found in atlas.sqlite or user_overrides.jsonl."}


def cmd_feedback(
    overrides_path: Path,
    target: str,
    status: str,
    app_version: str | None,
) -> dict[str, Any]:
    _, _, norm_comp = normalize_component(target) if "/" in target and "#" not in target else (None, None, target)
    norm_id = norm_comp or target
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    event = {
        "id": norm_id,
        "component": norm_comp if "/" in norm_id and "#" not in norm_id else None,
        "feedback_status": status,
        "app_version": app_version,
        "source": "user",
        "updatedAt": now_iso,
        "collector": "atlas_query_feedback",
    }
    overrides_path.parent.mkdir(parents=True, exist_ok=True)
    with overrides_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
    return {"recorded": True, "event": event, "path": str(overrides_path)}


def format_text(command: str, result: dict[str, Any]) -> str:
    lines: list[str] = []
    if command == "search":
        lines.append(f"Query: {result['query']} ({len(result['hits'])} hit(s))")
        for idx, h in enumerate(result["hits"], start=1):
            lines.append(
                f"  {idx}. [{h['source']}] {h['label']} ({h['id']}) | type={h['type']} priv={h['priv']} conf={h['conf']}"
            )
            lines.append(f"     cmd: {h['am_cmd']}")
            if h.get("params"):
                pstr = ", ".join(f"{p['k']}:{p['t']}{'*' if p['req'] else ''}" for p in h["params"])
                lines.append(f"     params: {pstr}")
        if result.get("hint"):
            lines.append(f"Hint: {result['hint']}")
    elif command == "list":
        if "packages" in result:
            lines.append(f"Packages ({result['total_packages']}):")
            for p in result["packages"]:
                lines.append(f"  - {p['pkg']} ({', '.join(p['apps'])}) : {p['count']} entries")
        else:
            lines.append(f"Package: {result['pkg']} ({result['count']} entries)")
            for e in result["entries"]:
                lines.append(f"  - {e['id']} | {e['label']} [{e['type']}, priv={e['priv']}]")
    elif command == "get":
        if not result.get("found"):
            lines.append(f"Not found: {result.get('target')}")
        else:
            e = result["entry"]
            lines.append(f"[{e['source']}] {e['label']} ({e['id']})")
            lines.append(f"  type={e['type']} exported={e['exported']} priv={e['priv']} conf={e['conf']}")
            lines.append(f"  cmd: {e['am_cmd']}")
            if result.get("description"):
                lines.append(f"  desc: {result['description']}")
            if result.get("post_launch_hint"):
                lines.append(f"  after: {result['post_launch_hint']}")
    else:
        lines.append(json.dumps(result, ensure_ascii=False, indent=2))
    return "\n".join(lines)


def default_paths() -> tuple[Path, Path]:
    script_dir = Path(__file__).resolve().parent
    # Support both repo layout (`scripts/atlas_query.py` -> `../data/`)
    # and standalone Skill layout (`activity-atlas/scripts/atlas_query.py` -> `../data/`)
    root = script_dir.parent
    return root / "data" / "atlas.sqlite", root / "data" / "user_overrides.jsonl"


def build_parser() -> argparse.ArgumentParser:
    default_db, default_ov = default_paths()
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db", type=Path, default=default_db, help="Path to atlas.sqlite")
    common.add_argument("--overrides", type=Path, default=default_ov, help="Path to user_overrides.jsonl")
    common.add_argument("--format", choices=("json", "text"), default="json", help="Output format")

    parser = argparse.ArgumentParser(description="Query ActivityAtlas SQLite index + user overrides.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_search = sub.add_parser("search", parents=[common], help="Semantic/fuzzy search across activities & deep links")
    p_search.add_argument("query", help="Natural language query, Chinese short phrase, pinyin initials, or English")
    p_search.add_argument("--pkg", default=None, help="Filter by Android package name")
    p_search.add_argument("--limit", type=int, default=3, help="Max results to return (default: 3)")
    p_search.add_argument(
        "--privilege",
        choices=("none", "adb_or_shizuku", "root"),
        default=None,
        help="Max privilege available in current harness",
    )

    p_list = sub.add_parser("list", parents=[common], help="List packages or entries in a package")
    p_list.add_argument("--pkg", default=None, help="Package name (omit to list all packages)")
    p_list.add_argument("--limit", type=int, default=50, help="Max entries to return")
    p_list.add_argument("--compact", action="store_true", help="Compact 1-line summary per entry")

    p_get = sub.add_parser("get", parents=[common], help="Exact lookup by component or id")
    p_get.add_argument("component", help="Component name or entry id (e.g. com.tencent.mm/.plugin.scanner.ui.BaseScanUI)")

    p_fb = sub.add_parser("feedback", parents=[common], help="Record ok/fail launch telemetry to user_overrides.jsonl")
    p_fb.add_argument("component", help="Component name or entry id")
    p_fb.add_argument("--status", choices=("ok", "fail"), required=True)
    p_fb.add_argument("--app-version", default=None)

    return parser


def main(argv: list[str] | None = None) -> int:
    # Ensure UTF-8 stdout on Windows consoles
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "feedback":
        result = cmd_feedback(args.overrides, args.component, args.status, args.app_version)
    else:
        overrides = load_user_overrides(args.overrides)
        conn = open_readonly_db(args.db)
        try:
            if args.command == "search":
                result = cmd_search(conn, overrides, args.query, args.pkg, args.limit, args.privilege)
            elif args.command == "list":
                result = cmd_list(conn, overrides, args.pkg, args.limit, args.compact)
            elif args.command == "get":
                result = cmd_get(conn, overrides, args.component)
            else:
                raise ValueError(f"Unsupported command: {args.command}")
        finally:
            conn.close()

    if args.format == "text":
        print(format_text(args.command, result))
    else:
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
