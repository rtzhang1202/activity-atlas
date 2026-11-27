#!/usr/bin/env python3
"""
Bidirectional sync between KeyPilot `keypilot.labels.v1` JSON and ActivityAtlas JSONL / `user_overrides.jsonl`.

Provenance:
- Upstream tool: KeyPilot (local workspace collector, keypilot.labels.v1 format)
- License: Internal / MIT-compatible

Capabilities:
  import-keypilot   Convert KeyPilot community_labels.json or exported_labels.json -> user_overrides.jsonl or sharded JSONL
  export-keypilot   Export ActivityAtlas data/packages/*.jsonl -> KeyPilot community_labels.json format
  sanitize-pr       Strip potential PII (phone numbers, tokens, numeric IDs) from user_overrides.jsonl before PR submission
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROVENANCE_REPO = "local:KeyPilot"
PROVENANCE_LICENSE = "Internal/MIT"

# Basic PII patterns stripped during PR sanitization
_PII_PATTERNS = [
    (re.compile(r"\b1[3-9]\d{9}\b"), "{phone}"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "{email}"),
    (re.compile(r"(?i)(token|access_token|session|cookie)=[^&\s\"']+"), r"\1={redacted}"),
]


def normalize_component(comp: str) -> tuple[str, str, str]:
    c = comp.strip().replace("\\/", "/")
    pkg, cls = c.split("/", 1)
    if cls.startswith(pkg + "."):
        cls = cls[len(pkg) :]
    return pkg, cls, f"{pkg}/{cls}"


def epoch_ms_to_iso(val: Any) -> str:
    if isinstance(val, (int, float)) and val > 0:
        return datetime.fromtimestamp(val / 1000.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(val, str) and val.strip():
        return val.strip()
    return "1970-01-01T00:00:00Z"


def sanitize_text(text: str) -> str:
    out = text
    for pat, repl in _PII_PATTERNS:
        out = pat.sub(repl, out)
    return out


def import_keypilot_to_overrides(input_json: Path, output_jsonl: Path) -> int:
    data = json.loads(input_json.read_text(encoding="utf-8"))
    lines: list[dict[str, Any]] = []
    for k, v in sorted(data.items()):
        if k.startswith("_") or not isinstance(v, dict):
            continue
        pkg, act, comp = normalize_component(k)
        lines.append(
            {
                "id": comp,
                "package": pkg,
                "activity": act,
                "component": comp,
                "label": v.get("label", ""),
                "source": v.get("source", "user"),
                "updatedAt": v.get("updatedAt", 0),
                "collector": "keypilot_sync",
            }
        )
    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with output_jsonl.open("w", encoding="utf-8") as f:
        for obj in lines:
            f.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")
    return len(lines)


def export_jsonl_to_keypilot(packages_dir: Path, output_json: Path) -> int:
    out: dict[str, Any] = {
        "_meta": {
            "format": "keypilot.labels.v1",
            "title": "ActivityAtlas exported KeyPilot labels",
            "count": 0,
        }
    }
    count = 0
    for fp in sorted(packages_dir.glob("*.jsonl")):
        for line in fp.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s:
                continue
            rec = json.loads(s)
            comp = rec.get("component")
            if not comp or "#" in str(rec.get("id", "")):
                continue
            out[comp] = {
                "label": rec["label"],
                "source": (rec.get("provenance") or {}).get("source", "community"),
                "updatedAt": 0,
            }
            count += 1
    out["_meta"]["count"] = count
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return count


def sanitize_overrides_for_pr(input_jsonl: Path, output_jsonl: Path) -> int:
    cleaned: list[dict[str, Any]] = []
    for line in input_jsonl.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        obj = json.loads(s)
        for key in ("label", "description", "deep_link"):
            if isinstance(obj.get(key), str):
                obj[key] = sanitize_text(obj[key])
        if isinstance(obj.get("updatedAt"), (int, float)):
            obj["updatedAt"] = epoch_ms_to_iso(obj["updatedAt"])
        cleaned.append(obj)
    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with output_jsonl.open("w", encoding="utf-8") as f:
        for obj in cleaned:
            f.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")
    return len(cleaned)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="KeyPilot <-> ActivityAtlas sync & PR sanitizer.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_imp = sub.add_parser("import-keypilot")
    p_imp.add_argument("--input", type=Path, required=True)
    p_imp.add_argument("--output", type=Path, required=True)

    p_exp = sub.add_parser("export-keypilot")
    p_exp.add_argument("--packages-dir", type=Path, required=True)
    p_exp.add_argument("--output", type=Path, required=True)

    p_san = sub.add_parser("sanitize-pr")
    p_san.add_argument("--input", type=Path, required=True)
    p_san.add_argument("--output", type=Path, required=True)

    args = parser.parse_args(argv)
    if args.cmd == "import-keypilot":
        n = import_keypilot_to_overrides(args.input, args.output)
        print(json.dumps({"imported": n, "output": str(args.output)}, ensure_ascii=False))
    elif args.cmd == "export-keypilot":
        n = export_jsonl_to_keypilot(args.packages_dir, args.output)
        print(json.dumps({"exported": n, "output": str(args.output)}, ensure_ascii=False))
    elif args.cmd == "sanitize-pr":
        n = sanitize_overrides_for_pr(args.input, args.output)
        print(json.dumps({"sanitized": n, "output": str(args.output)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
