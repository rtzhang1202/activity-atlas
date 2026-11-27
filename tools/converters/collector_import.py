#!/usr/bin/env python3
"""
Merge AtlasCollector exported JSONL files into ActivityAtlas `data/user_overrides.jsonl`
and rebuild `data/atlas.sqlite` + `data/manifest.json`.

Design:
- Pure Python 3.10+ stdlib (zero third-party runtime dependencies).
- Aligns with docs/EXPORT-FORMAT.md and ActivityAtlas Schema v1.0 (skill/references/schema.md).
- Normalizes component names (`pkg/pkg.Sub` -> `pkg/.Sub`).
- Maps collector `type` (`activity` | `deeplink` | `入口` / `entry`) -> Schema v1.0 `action_type`.
- Enforces the same shell-injection guard as `build/atlas_build.py`.
- Supports deterministic duplicate merge strategies: `newest` (default), `overwrite`,
  `keep-existing`, and `merge-fields`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "build"))

import atlas_build  # noqa: E402

SHELL_INJECTION_RE = re.compile(r"(;|&&|\|\||\||`|\$\(|\n|\r)")
STRATEGIES = ("newest", "overwrite", "keep-existing", "merge-fields")


def normalize_component(
    package: str | None,
    activity: str | None,
    component: str | None = None,
) -> tuple[str, str, str]:
    """Return canonical (package, activity, component) tuple."""
    pkg = (package or "").strip()
    act = (activity or "").strip()
    comp = (component or "").strip().replace("\\/", "/")

    if comp and "/" in comp:
        c_pkg, c_act = comp.split("/", 1)
        if not pkg:
            pkg = c_pkg.strip()
        if not act:
            act = c_act.strip()

    if "/" in act:
        a_pkg, a_cls = act.split("/", 1)
        if not pkg:
            pkg = a_pkg.strip()
        act = a_cls.strip()

    if pkg and act.startswith(pkg + "."):
        act = act[len(pkg) :]

    canon_comp = f"{pkg}/{act}" if (pkg and act) else (comp or pkg)
    return pkg, act, canon_comp


def parse_timestamp_epoch(val: Any) -> float:
    """Parse ISO-8601 UTC string or epoch ms/s into comparable UTC epoch seconds."""
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        v = float(val)
        # Heuristic: > 1e11 is epoch milliseconds (e.g. KeyPilot 1795713240179)
        return v / 1000.0 if v > 1e11 else v
    s = str(val).strip()
    if not s:
        return 0.0
    if s.isdigit():
        return parse_timestamp_epoch(int(s))
    try:
        iso = s[:-1] + "+00:00" if s.endswith("Z") else s
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return 0.0


def format_iso_utc(val: Any) -> str:
    """Normalize timestamp value to ISO-8601 UTC string when possible."""
    if isinstance(val, str) and val.strip():
        return val.strip()
    epoch = parse_timestamp_epoch(val)
    if epoch > 0:
        return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def merge_unique_strings(*lists: list[str] | None) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for seq in lists:
        if not seq:
            continue
        for item in seq:
            s = str(item).strip()
            if s and s not in seen:
                seen.add(s)
                out.append(s)
    return out


def normalize_collector_record(raw: dict[str, Any]) -> dict[str, Any]:
    """Convert an AtlasCollector exported JSONL object into an ActivityAtlas user_override record."""
    pkg, act, comp = normalize_component(
        raw.get("package"),
        raw.get("activity"),
        raw.get("component") or raw.get("id"),
    )
    if not pkg or not act:
        raise ValueError(f"Collector record missing package or activity: {raw}")

    label = str(raw.get("label") or "").strip()
    if not label:
        raise ValueError(f"Collector record {comp} missing non-empty label")

    description = str(raw.get("description") or "").strip()

    # app_name (collector flat) or app_names (Schema v1.0)
    app_names_raw = raw.get("app_names")
    if isinstance(app_names_raw, list):
        app_names = merge_unique_strings(app_names_raw)
    else:
        app_name = str(raw.get("app_name") or "").strip()
        app_names = [app_name] if app_name else [pkg]

    raw_aliases = raw.get("aliases")
    if isinstance(raw_aliases, str):
        aliases = merge_unique_strings(re.split(r"[,，、]", raw_aliases))
    elif isinstance(raw_aliases, list):
        aliases = merge_unique_strings(raw_aliases)
    else:
        aliases = []

    raw_type = str(raw.get("type") or raw.get("action_type") or "activity").strip()
    deep_link = str(raw.get("deep_link") or "").strip() or None

    collector_type: str | None = None
    category = raw.get("category")
    exported = raw.get("exported")
    requires_privilege = raw.get("requires_privilege")

    if raw_type.lower() == "deeplink":
        action_type = "deeplink"
        if deep_link:
            am_cmd = f'am start -a android.intent.action.VIEW -d "{deep_link}" {pkg}'
            requires_privilege = requires_privilege or "none"
        else:
            am_cmd = f"am start -n {comp}"
    elif raw_type in ("入口", "entry", "Entry", "ENTRY"):
        action_type = "activity"
        collector_type = "入口"
        category = category or "app.entry"
        if exported is None:
            exported = True
        requires_privilege = requires_privilege or "none"
        am_cmd = f"am start -n {comp}"
    elif raw_type.lower() == "intent":
        action_type = "intent"
        am_cmd = f"am start -n {comp}"
    else:
        action_type = "activity"
        am_cmd = f"am start -n {comp}"

    if deep_link and SHELL_INJECTION_RE.search(deep_link):
        raise ValueError(f"Unsafe shell metacharacters in deep_link for {comp}: {deep_link}")
    if SHELL_INJECTION_RE.search(am_cmd):
        raise ValueError(f"Unsafe shell metacharacters in am_command_template for {comp}: {am_cmd}")

    source = str(raw.get("source") or "user").strip() or "user"
    collector = str(raw.get("collector") or "atlas-collector-0.1").strip() or "atlas-collector-0.1"
    updated_at = format_iso_utc(raw.get("updatedAt") or raw.get("updated_at"))

    rec: dict[str, Any] = {
        "id": comp,
        "package": pkg,
        "activity": act,
        "component": comp,
        "app_names": app_names,
        "label": label,
        "description": description,
        "aliases": aliases,
        "action_type": action_type,
        "intent": {
            "action": "android.intent.action.VIEW" if (action_type == "deeplink" and deep_link) else None,
            "data_uri_template": deep_link,
            "flags": ["FLAG_ACTIVITY_NEW_TASK"],
            "extras": [],
            "am_command_template": am_cmd,
        },
        "source": source,
        "collector": collector,
        "updatedAt": updated_at,
    }
    if category:
        rec["category"] = category
    if deep_link:
        rec["deep_link"] = deep_link
    if exported is not None:
        rec["exported"] = exported
    if requires_privilege:
        rec["requires_privilege"] = requires_privilege
    if collector_type:
        rec["collector_type"] = collector_type
    return rec


def normalize_existing_override(raw: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Preserve existing `user_overrides.jsonl` records (KeyPilot flat or full override) while normalizing ID."""
    raw_id = raw.get("id") or raw.get("component")
    if not raw_id:
        raise ValueError(f"Existing override missing id/component: {raw}")
    if "/" in str(raw_id) and "#" not in str(raw_id):
        pkg, act, comp = normalize_component(raw.get("package"), raw.get("activity"), str(raw_id))
        norm_id = comp
    else:
        pkg, act, comp = normalize_component(raw.get("package"), raw.get("activity"), raw.get("component"))
        norm_id = str(raw_id)

    entry = dict(raw)
    entry["id"] = norm_id
    if pkg:
        entry["package"] = pkg
    if act:
        entry["activity"] = act
    if comp and "/" in comp:
        entry["component"] = comp
    return norm_id, entry


def merge_duplicate(
    existing: dict[str, Any],
    incoming: dict[str, Any],
    strategy: str,
) -> tuple[dict[str, Any], str]:
    """
    Merge `incoming` into `existing` according to `strategy`.
    Returns (merged_record, action) where action is 'updated' or 'skipped'.
    """
    if strategy == "keep-existing":
        return existing, "skipped"

    if strategy == "overwrite":
        return incoming, "updated"

    if strategy == "merge-fields":
        merged = dict(existing)
        merged["aliases"] = merge_unique_strings(existing.get("aliases"), incoming.get("aliases"))
        merged["app_names"] = merge_unique_strings(existing.get("app_names"), incoming.get("app_names"))
        if not (merged.get("description") or "").strip() and (incoming.get("description") or "").strip():
            merged["description"] = incoming["description"]
        if not merged.get("deep_link") and incoming.get("deep_link"):
            merged["deep_link"] = incoming["deep_link"]
        if not merged.get("action_type") and incoming.get("action_type"):
            merged["action_type"] = incoming["action_type"]
        if not merged.get("intent") and incoming.get("intent"):
            merged["intent"] = incoming["intent"]
        return merged, ("updated" if merged != existing else "skipped")

    # Default strategy: 'newest'
    existing_ts = parse_timestamp_epoch(
        (existing.get("provenance") or {}).get("updatedAt") or existing.get("updatedAt")
    )
    incoming_ts = parse_timestamp_epoch(incoming.get("updatedAt"))

    if incoming_ts >= existing_ts:
        merged = dict(existing)
        merged.update(incoming)
        old_label = (existing.get("label") or "").strip()
        new_label = (incoming.get("label") or "").strip()
        extra_aliases = [old_label] if (old_label and new_label and old_label != new_label) else []
        merged["aliases"] = merge_unique_strings(
            incoming.get("aliases"),
            existing.get("aliases"),
            extra_aliases,
        )
        merged["app_names"] = merge_unique_strings(
            incoming.get("app_names"),
            existing.get("app_names"),
        )
        if not (incoming.get("description") or "").strip() and (existing.get("description") or "").strip():
            merged["description"] = existing["description"]
        return merged, "updated"
    else:
        # Existing record is newer: keep primary label/type, only enrich missing description & aliases
        merged = dict(existing)
        merged["aliases"] = merge_unique_strings(existing.get("aliases"), incoming.get("aliases"))
        merged["app_names"] = merge_unique_strings(existing.get("app_names"), incoming.get("app_names"))
        if not (existing.get("description") or "").strip() and (incoming.get("description") or "").strip():
            merged["description"] = incoming["description"]
        return merged, ("updated" if merged != existing else "skipped")


def load_jsonl_paths(inputs: list[Path]) -> list[Path]:
    files: list[Path] = []
    for p in inputs:
        if p.is_dir():
            files.extend(sorted(f for f in p.glob("*.jsonl") if f.is_file()))
        elif p.is_file():
            files.append(p)
        else:
            raise FileNotFoundError(f"Input path does not exist: {p}")
    return files


def import_collector_files(
    input_paths: list[Path],
    overrides_path: Path,
    strategy: str = "newest",
    dry_run: bool = False,
    rebuild_index: bool = True,
    packages_dir: Path | None = None,
    packages_index_path: Path | None = None,
    output_sqlite: Path | None = None,
    manifest_path: Path | None = None,
) -> dict[str, Any]:
    if strategy not in STRATEGIES:
        raise ValueError(f"Unsupported strategy '{strategy}'. Choose from {STRATEGIES}")

    # 1. Load existing user_overrides.jsonl (preserving order/deduplicating by normalized id)
    overrides: dict[str, dict[str, Any]] = {}
    if overrides_path.exists():
        for lineno, line in enumerate(overrides_path.read_text(encoding="utf-8").splitlines(), start=1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            raw = json.loads(s)
            norm_id, norm_obj = normalize_existing_override(raw)
            overrides[norm_id] = norm_obj

    # 2. Read and merge all incoming AtlasCollector JSONL files
    files = load_jsonl_paths(input_paths)
    if not files:
        raise FileNotFoundError(f"No JSONL files found in {[str(p) for p in input_paths]}")

    added = 0
    updated = 0
    skipped = 0
    processed = 0

    for fp in files:
        for lineno, line in enumerate(fp.read_text(encoding="utf-8-sig").splitlines(), start=1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            try:
                raw = json.loads(s)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON in {fp}:{lineno}: {exc}") from exc
            incoming = normalize_collector_record(raw)
            processed += 1
            rec_id = incoming["id"]

            if rec_id not in overrides:
                overrides[rec_id] = incoming
                added += 1
            else:
                merged, action = merge_duplicate(overrides[rec_id], incoming, strategy)
                overrides[rec_id] = merged
                if action == "updated":
                    updated += 1
                else:
                    skipped += 1

    # 3. Write merged user_overrides.jsonl deterministically
    if not dry_run:
        overrides_path.parent.mkdir(parents=True, exist_ok=True)
        with overrides_path.open("w", encoding="utf-8", newline="\n") as f:
            for k in sorted(overrides.keys()):
                f.write(json.dumps(overrides[k], ensure_ascii=False, separators=(",", ":")) + "\n")

    # 4. Optionally rebuild ActivityAtlas SQLite + FTS5 runtime index
    manifest: dict[str, Any] | None = None
    if rebuild_index and not dry_run:
        pkg_dir = packages_dir or (REPO_ROOT / "data" / "packages")
        pkg_idx = packages_index_path or (REPO_ROOT / "data" / "packages_index.json")
        db_out = output_sqlite or (REPO_ROOT / "data" / "atlas.sqlite")
        man_out = manifest_path if manifest_path is not None else (REPO_ROOT / "data" / "manifest.json")
        manifest = atlas_build.build_sqlite(
            packages_dir=pkg_dir,
            output_sqlite=db_out,
            packages_index_path=pkg_idx,
            manifest_path=man_out,
        )

    result: dict[str, Any] = {
        "files_read": [str(f) for f in files],
        "strategy": strategy,
        "dry_run": dry_run,
        "processed": processed,
        "added": added,
        "updated": updated,
        "skipped": skipped,
        "total_overrides": len(overrides),
        "overrides_path": str(overrides_path),
        "rebuilt_index": bool(manifest is not None),
    }
    if manifest is not None:
        result["sqlite_entry_count"] = manifest["entry_count"]
        result["sqlite_package_count"] = manifest["package_count"]
        result["sqlite_sha256"] = manifest["sqlite_sha256"]
    return result


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Merge AtlasCollector exported JSONL into ActivityAtlas user_overrides.jsonl and rebuild index."
    )
    parser.add_argument(
        "--input",
        "-i",
        type=Path,
        nargs="+",
        required=True,
        help="One or more exported AtlasCollector .jsonl files (or directories containing .jsonl)",
    )
    parser.add_argument(
        "--overrides",
        type=Path,
        default=REPO_ROOT / "data" / "user_overrides.jsonl",
        help="Target user_overrides.jsonl path (default: data/user_overrides.jsonl)",
    )
    parser.add_argument(
        "--strategy",
        choices=STRATEGIES,
        default="newest",
        help="Duplicate merge strategy for identical canonical component id (default: newest)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate merge and print stats without writing files or rebuilding index",
    )
    parser.add_argument(
        "--no-rebuild",
        action="store_true",
        help="Skip rebuilding data/atlas.sqlite after updating user_overrides.jsonl",
    )
    parser.add_argument(
        "--packages-dir",
        type=Path,
        default=REPO_ROOT / "data" / "packages",
        help="Packages JSONL directory for index rebuild",
    )
    parser.add_argument(
        "--packages-index",
        type=Path,
        default=REPO_ROOT / "data" / "packages_index.json",
        help="Packages index JSON for index rebuild",
    )
    parser.add_argument(
        "--output-sqlite",
        type=Path,
        default=REPO_ROOT / "data" / "atlas.sqlite",
        help="Output SQLite path for index rebuild",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=REPO_ROOT / "data" / "manifest.json",
        help="Output manifest path for index rebuild",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parse_args(argv)
    summary = import_collector_files(
        input_paths=args.input,
        overrides_path=args.overrides,
        strategy=args.strategy,
        dry_run=args.dry_run,
        rebuild_index=not args.no_rebuild,
        packages_dir=args.packages_dir,
        packages_index_path=args.packages_index,
        output_sqlite=args.output_sqlite,
        manifest_path=args.manifest,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
