#!/usr/bin/env python3
"""
Deterministic merger & deduplicator for ActivityAtlas v1.0 sharded JSONL packages
and `data/packages_index.json` (including Open-AutoGLM 168 APP_PACKAGES integration).

Merge rules:
- Canonical dedup keys:
  1. Activity components: normalized `<package>/.<SubClass>` (or `<package>/<other.Class>`).
  2. Standard Intents: `(package, intent.action, intent.data_uri_template)` — also matches
     existing component-backed intent entries (e.g. Wi-Fi Settings seed) sharing the same action.
  3. Deep links: `(package, deep_link)`.
- Label precedence: `user` > curated `community` (semantic) > `dataset_mined` (semantic, CJK preferred) > bare entry.
- Preserves union of `aliases` (including displaced labels) and `app_names`, highest `confidence`,
  richest `description`/`post_launch_hint`, and complete `provenance{source_repo, license, collector, importedAt}`
  plus `merged_sources[]` & license attributions (MIT / SATA 2.0 / Apache-2.0 / CC-BY-4.0).
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Any

DEFAULT_IMPORTED_AT = "2026-11-28T00:00:00Z"
_SAFE_PKG_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")

SOURCE_PRIORITY = {
    "user": 4,
    "community": 3,
    "agent_explored": 2,
    "dataset_mined": 1,
}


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


def is_bare_label(rec: dict[str, Any]) -> bool:
    lbl = (rec.get("label") or "").strip()
    if not lbl:
        return True
    if lbl in (rec.get("package"), rec.get("activity"), rec.get("component"), rec.get("deep_link"), rec.get("id")):
        return True
    if "://" in lbl:
        return True
    return False


def record_rank(rec: dict[str, Any]) -> tuple[int, int, int, float]:
    prov = rec.get("provenance") or {}
    src = prov.get("source") or "dataset_mined"
    src_rank = SOURCE_PRIORITY.get(src, 1)
    semantic_rank = 0 if is_bare_label(rec) else 1
    cjk_rank = 1 if _CJK_RE.search(rec.get("label") or "") else 0
    conf = float(rec.get("confidence") or 0.0)
    return (src_rank, semantic_rank, cjk_rank, conf)


def ensure_full_provenance(rec: dict[str, Any], imported_at: str) -> dict[str, Any]:
    out = dict(rec)
    prov = dict(out.get("provenance") or {})
    source = prov.get("source") or "community"
    collector = prov.get("collector") or "manual"
    updated_at = str(prov.get("updatedAt") or imported_at)
    source_repo = prov.get("source_repo") or prov.get("upstream_repo") or "local:ActivityAtlas-seed"
    lic = prov.get("license") or prov.get("upstream_license") or "MIT"
    imp_at = str(prov.get("importedAt") or updated_at or imported_at)

    prov["source"] = source
    prov["source_repo"] = source_repo
    prov["license"] = lic
    prov["collector"] = collector
    prov["importedAt"] = imp_at
    prov["updatedAt"] = updated_at
    prov["upstream_repo"] = source_repo
    prov["upstream_license"] = lic
    prov.setdefault("verified_count", 0)
    prov.setdefault("failure_count", 0)
    prov.setdefault("contributors", [collector])
    out["provenance"] = prov
    return out


def merge_two_records(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Merge two duplicate records, honoring label/source precedence and preserving alias union."""
    if record_rank(b) > record_rank(a):
        primary, secondary = dict(b), dict(a)
    else:
        primary, secondary = dict(a), dict(b)

    # Merge aliases (preserving order, including secondary label if distinct)
    aliases: list[str] = []
    seen_alias: set[str] = set()
    primary_label = (primary.get("label") or "").strip()

    def add_alias(val: str) -> None:
        v = val.strip()
        if not v or v == primary_label:
            return
        low = v.lower()
        if low not in seen_alias:
            seen_alias.add(low)
            aliases.append(v)

    for item in primary.get("aliases") or []:
        if isinstance(item, str):
            add_alias(item)
    if secondary.get("label"):
        add_alias(str(secondary["label"]))
    for item in secondary.get("aliases") or []:
        if isinstance(item, str):
            add_alias(item)
    primary["aliases"] = aliases[:24]

    # Merge app_names union
    app_names: list[str] = []
    seen_app: set[str] = set()
    for src_rec in (primary, secondary):
        for nm in src_rec.get("app_names") or []:
            if isinstance(nm, str) and nm.strip() and nm.strip().lower() not in seen_app:
                seen_app.add(nm.strip().lower())
                app_names.append(nm.strip())
    primary["app_names"] = app_names or [primary["package"]]

    # Highest confidence
    primary["confidence"] = round(max(float(primary.get("confidence") or 0.0), float(secondary.get("confidence") or 0.0)), 4)

    # Prefer non-empty description / post_launch_hint / extras
    if not primary.get("description") and secondary.get("description"):
        primary["description"] = secondary["description"]
    if not primary.get("post_launch_hint") and secondary.get("post_launch_hint"):
        primary["post_launch_hint"] = secondary["post_launch_hint"]
    if primary.get("intent") and secondary.get("intent"):
        if not primary["intent"].get("extras") and secondary["intent"].get("extras"):
            primary["intent"] = dict(primary["intent"])
            primary["intent"]["extras"] = secondary["intent"]["extras"]

    # Merge provenance cleanly without losing upstream license/attribution
    p_prov = dict(primary.get("provenance") or {})
    s_prov = dict(secondary.get("provenance") or {})

    contribs = list(dict.fromkeys([*(p_prov.get("contributors") or []), *(s_prov.get("contributors") or [])]))
    p_prov["contributors"] = contribs

    merged_sources = list(p_prov.get("merged_sources") or [])
    existing_pairs = {(m.get("source_repo"), m.get("collector")) for m in merged_sources if isinstance(m, dict)}
    sec_entry = {
        "source_repo": s_prov.get("source_repo"),
        "license": s_prov.get("license"),
        "collector": s_prov.get("collector"),
        "importedAt": s_prov.get("importedAt"),
    }
    if sec_entry["source_repo"] != p_prov.get("source_repo") or sec_entry["collector"] != p_prov.get("collector"):
        key = (sec_entry["source_repo"], sec_entry["collector"])
        if key not in existing_pairs:
            merged_sources.append(sec_entry)
    for m in s_prov.get("merged_sources") or []:
        if isinstance(m, dict):
            key = (m.get("source_repo"), m.get("collector"))
            if key not in existing_pairs:
                existing_pairs.add(key)
                merged_sources.append(m)
    if merged_sources:
        p_prov["merged_sources"] = merged_sources

    # Preserve attributions (especially SATA 2.0 / MIT / CC-BY-4.0)
    attributions = []
    for att in (p_prov.get("attribution"), s_prov.get("attribution")):
        if isinstance(att, str) and att.strip() and att.strip() not in attributions:
            attributions.append(att.strip())
    if attributions:
        p_prov["attribution"] = " | ".join(attributions)

    # Merge snapshot_refs if present
    snaps = sorted(set(p_prov.get("snapshot_refs") or []) | set(s_prov.get("snapshot_refs") or []))[:3]
    if snaps:
        p_prov["snapshot_refs"] = snaps

    primary["provenance"] = p_prov
    return primary


def parse_open_autoglm_apps(apps_py_path: Path) -> dict[str, list[str]]:
    """Safely parse `APP_PACKAGES` dict from Open-AutoGLM `apps.py` using Python AST."""
    tree = ast.parse(apps_py_path.read_text(encoding="utf-8"))
    app_packages: dict[str, str] = {}
    for node in tree.body:
        target_name = None
        value_node = None
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target_name = node.target.id
            value_node = node.value
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            target_name = node.targets[0].id
            value_node = node.value
        if target_name == "APP_PACKAGES" and value_node is not None:
            parsed = ast.literal_eval(value_node)
            if isinstance(parsed, dict):
                app_packages = {str(k).strip(): str(v).strip() for k, v in parsed.items() if k and v}
            break

    by_pkg: dict[str, list[str]] = {}
    for app_name, pkg in app_packages.items():
        if not _SAFE_PKG_RE.match(pkg):
            continue
        names = by_pkg.setdefault(pkg, [])
        if app_name not in names:
            names.append(app_name)
    return by_pkg, len(app_packages)


def infer_region(app_names: list[str], pkg: str) -> str:
    if pkg.startswith(("com.android.", "com.google.", "android.")):
        return "GLOBAL"
    if any(_CJK_RE.search(n) for n in app_names):
        return "CN"
    return "GLOBAL"


def dedup_and_merge_all(
    base_dir: Path,
    stage_dirs: list[Path],
    output_dir: Path,
    packages_index_path: Path,
    open_autoglm_apps_path: Path | None = None,
    imported_at: str = DEFAULT_IMPORTED_AT,
) -> dict[str, Any]:
    # Load existing packages_index.json
    pkg_index: dict[str, Any] = {"schema_version": "1.0", "packages": {}}
    if packages_index_path.exists():
        pkg_index = json.loads(packages_index_path.read_text(encoding="utf-8"))
    idx_pkgs: dict[str, dict[str, Any]] = dict(pkg_index.get("packages") or {})

    autoglm_pairs = 0
    autoglm_unique_pkgs = 0
    if open_autoglm_apps_path and open_autoglm_apps_path.exists():
        ag_by_pkg, autoglm_pairs = parse_open_autoglm_apps(open_autoglm_apps_path)
        autoglm_unique_pkgs = len(ag_by_pkg)
        for pkg, names in ag_by_pkg.items():
            entry = dict(idx_pkgs.get(pkg) or {})
            existing_names = list(entry.get("app_names") or [])
            seen_lower = {x.lower() for x in existing_names}
            for nm in names:
                if nm.lower() not in seen_lower:
                    seen_lower.add(nm.lower())
                    existing_names.append(nm)
            entry["app_names"] = existing_names
            entry.setdefault("category", "uncategorized")
            entry.setdefault("region", infer_region(existing_names, pkg))
            idx_pkgs[pkg] = entry

    # Ensure android.system is indexed
    idx_pkgs.setdefault(
        "android.system",
        {
            "app_names": ["Android 系统", "系统工具", "Android System"],
            "category": "system.intent",
            "region": "GLOBAL",
        },
    )

    # Read all records from base_dir first, then each stage_dir
    source_dirs = [base_dir, *stage_dirs]
    by_pkg_records: dict[str, list[dict[str, Any]]] = {}
    input_counts: dict[str, int] = {}

    for sdir in source_dirs:
        if not sdir.exists():
            continue
        cnt = 0
        for fp in sorted(sdir.glob("*.jsonl")):
            for line in fp.read_text(encoding="utf-8").splitlines():
                s = line.strip()
                if not s:
                    continue
                rec = json.loads(s)
                pkg = (rec.get("package") or fp.stem).strip()
                if not _SAFE_PKG_RE.match(pkg):
                    continue
                rec["package"] = pkg
                if rec.get("component"):
                    _, act, comp = normalize_component(rec["component"], pkg)
                    rec["activity"] = act
                    rec["component"] = comp
                    if "#" not in str(rec.get("id") or ""):
                        rec["id"] = comp
                rec = ensure_full_provenance(rec, imported_at)
                by_pkg_records.setdefault(pkg, []).append(rec)
                cnt += 1
        input_counts[str(sdir)] = cnt

    # Merge & deduplicate per package
    merged_by_pkg: dict[str, list[dict[str, Any]]] = {}
    total_before = 0
    total_after = 0
    merges_performed = 0

    for pkg in sorted(by_pkg_records.keys()):
        recs = by_pkg_records[pkg]
        total_before += len(recs)

        # Dedup maps within package
        by_id: dict[str, dict[str, Any]] = {}
        comp_to_id: dict[str, str] = {}
        deeplink_to_id: dict[str, str] = {}
        intent_to_id: dict[tuple[str, str], str] = {}

        for rec in recs:
            comp = rec.get("component")
            dl = rec.get("deep_link") if rec.get("action_type") == "deeplink" else None
            intent = rec.get("intent") or {}
            act_name = intent.get("action") if rec.get("action_type") == "intent" else None
            data_uri = (intent.get("data_uri_template") or "").strip() if act_name else ""

            target_id: str | None = None
            if comp and comp in comp_to_id:
                target_id = comp_to_id[comp]
            elif dl and dl.strip() in deeplink_to_id:
                target_id = deeplink_to_id[dl.strip()]
            elif act_name and (act_name, data_uri) in intent_to_id:
                target_id = intent_to_id[(act_name, data_uri)]
            elif rec["id"] in by_id:
                target_id = rec["id"]

            if target_id is not None:
                merged = merge_two_records(by_id[target_id], rec)
                # If winner changed ID, re-key cleanly
                new_id = merged["id"]
                if new_id != target_id:
                    del by_id[target_id]
                by_id[new_id] = merged
                if merged.get("component"):
                    comp_to_id[merged["component"]] = new_id
                if merged.get("deep_link") and merged.get("action_type") == "deeplink":
                    deeplink_to_id[merged["deep_link"].strip()] = new_id
                m_int = merged.get("intent") or {}
                if merged.get("action_type") == "intent" and m_int.get("action"):
                    intent_to_id[(m_int["action"], (m_int.get("data_uri_template") or "").strip())] = new_id
                merges_performed += 1
            else:
                rid = rec["id"]
                by_id[rid] = rec
                if comp:
                    comp_to_id[comp] = rid
                if dl:
                    deeplink_to_id[dl.strip()] = rid
                if act_name:
                    intent_to_id[(act_name, data_uri)] = rid

        # Enrich app_names from packages_index and update packages_index with discovered app names
        pmeta = dict(idx_pkgs.get(pkg) or {})
        idx_names = list(pmeta.get("app_names") or [])
        seen_idx = {n.lower() for n in idx_names}
        final_recs = [by_id[k] for k in sorted(by_id.keys())]
        for rec in final_recs:
            for nm in rec.get("app_names") or []:
                if nm and nm != pkg and nm.lower() not in seen_idx:
                    seen_idx.add(nm.lower())
                    idx_names.append(nm)
        if idx_names:
            pmeta["app_names"] = idx_names
            pmeta.setdefault("category", final_recs[0].get("category") or "uncategorized")
            pmeta.setdefault("region", infer_region(idx_names, pkg))
            idx_pkgs[pkg] = pmeta
            # Propagate enriched app_names to records
            for rec in final_recs:
                rec_names = list(rec.get("app_names") or [])
                seen_r = {n.lower() for n in rec_names}
                for nm in idx_names:
                    if nm.lower() not in seen_r:
                        seen_r.add(nm.lower())
                        rec_names.append(nm)
                rec["app_names"] = rec_names[:8]

        merged_by_pkg[pkg] = final_recs
        total_after += len(final_recs)

    # Write output JSONL shards cleanly (remove stale shards not in merged_by_pkg? Keep only merged_by_pkg)
    output_dir.mkdir(parents=True, exist_ok=True)
    for pkg, recs in merged_by_pkg.items():
        out_fp = output_dir / f"{pkg}.jsonl"
        with out_fp.open("w", encoding="utf-8") as f:
            for rec in recs:
                f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")

    # Write enriched packages_index.json deterministically
    sorted_idx = {
        "schema_version": "1.0",
        "_meta": {
            "updatedAt": imported_at,
            "sources": [
                "local:ActivityAtlas-seed",
                "https://github.com/zai-org/Open-AutoGLM (Apache-2.0, APP_PACKAGES 168 mappings)",
                "Aggregated app_names from imported data/packages/*.jsonl shards",
            ],
            "total_indexed_packages": len(idx_pkgs),
        },
        "packages": {k: idx_pkgs[k] for k in sorted(idx_pkgs.keys())},
    }
    packages_index_path.write_text(
        json.dumps(sorted_idx, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    return {
        "input_counts": input_counts,
        "total_records_before_merge": total_before,
        "total_records_after_merge": total_after,
        "merges_performed": merges_performed,
        "total_packages_with_jsonl": len(merged_by_pkg),
        "total_indexed_packages": len(idx_pkgs),
        "open_autoglm_pairs_loaded": autoglm_pairs,
        "open_autoglm_unique_packages": autoglm_unique_pkgs,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Merge and deduplicate ActivityAtlas JSONL shards and packages_index.json.")
    parser.add_argument("--base-dir", type=Path, required=True, help="Existing base data/packages directory")
    parser.add_argument("--stage-dir", type=Path, action="append", default=[], help="Converted staging directory (repeatable)")
    parser.add_argument("--output-dir", type=Path, required=True, help="Destination data/packages directory")
    parser.add_argument("--packages-index", type=Path, required=True, help="Path to data/packages_index.json")
    parser.add_argument("--open-autoglm-apps", type=Path, default=None, help="Optional path to Open-AutoGLM apps.py")
    parser.add_argument("--imported-at", default=DEFAULT_IMPORTED_AT)
    args = parser.parse_args(argv)

    summary = dedup_and_merge_all(
        base_dir=args.base_dir,
        stage_dirs=args.stage_dir,
        output_dir=args.output_dir,
        packages_index_path=args.packages_index,
        open_autoglm_apps_path=args.open_autoglm_apps,
        imported_at=args.imported_at,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
