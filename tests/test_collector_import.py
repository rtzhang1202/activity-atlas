#!/usr/bin/env python3
"""
Unit & integration tests for `tools/converters/collector_import.py`
(pure Python stdlib, zero external deps).

Run:
    python tests/test_collector_import.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools" / "converters"))

import collector_import  # noqa: E402


def run_cli(args: list[str]) -> str:
    proc = subprocess.run(
        [sys.executable, *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return proc.stdout.strip()


def test_import_and_merge_strategies() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        ov_path = tmp_path / "user_overrides.jsonl"
        db_path = tmp_path / "atlas.sqlite"
        man_path = tmp_path / "manifest.json"

        # Seed existing KeyPilot override
        ov_path.write_text(
            json.dumps(
                {
                    "component": "com.tencent.mm/com.tencent.mm.plugin.scanner.ui.BaseScanUI",
                    "label": "微信扫一扫",
                    "source": "user",
                    "updatedAt": 1700000000000,
                    "collector": "keypilot-verify-activity-export",
                },
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )

        # Sample AtlasCollector export with activity, deeplink, 入口, and duplicate update
        exp1 = tmp_path / "atlas_export_1.jsonl"
        rows = [
            {
                "package": "com.tencent.mm",
                "activity": "com.tencent.mm.plugin.scanner.ui.BaseScanUI",
                "app_name": "微信",
                "label": "微信扫码",
                "description": "直接拉起微信相机扫码页",
                "aliases": ["扫码", "sys"],
                "type": "activity",
                "source": "user",
                "collector": "atlas-collector-0.1",
                "updatedAt": "2026-11-28T01:40:00Z",
            },
            {
                "package": "com.android.settings",
                "activity": ".SubSettings",
                "app_name": "设置",
                "label": "系统子设置页",
                "description": "Android 系统设置二级页面容器",
                "aliases": ["子设置", "settings"],
                "type": "入口",
                "source": "user",
                "collector": "atlas-collector-0.1",
                "updatedAt": "2026-11-28T01:41:00Z",
            },
            {
                "package": "com.eg.android.AlipayGphone",
                "activity": ".AlipayLogin",
                "app_name": "支付宝",
                "label": "支付宝扫一扫深链",
                "description": "通过 Scheme 拉起支付宝扫码",
                "aliases": ["支付宝扫码"],
                "type": "deeplink",
                "deep_link": "alipays://platformapi/startapp?appId=10000007",
                "source": "user",
                "collector": "atlas-collector-0.1",
                "updatedAt": "2026-11-28T01:42:00Z",
            },
        ]
        exp1.write_text(
            "\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows) + "\n",
            encoding="utf-8",
        )

        # 1. Default strategy: newest + rebuild index
        summary = collector_import.import_collector_files(
            input_paths=[exp1],
            overrides_path=ov_path,
            strategy="newest",
            dry_run=False,
            rebuild_index=True,
            output_sqlite=db_path,
            manifest_path=man_path,
        )
        assert summary["processed"] == 3
        assert summary["added"] == 2
        assert summary["updated"] == 1
        assert summary["total_overrides"] == 3
        assert summary["rebuilt_index"] is True
        assert db_path.exists() and man_path.exists()

        # Verify normalized component & preserved old label in aliases
        loaded = [json.loads(line) for line in ov_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        by_id = {r["id"]: r for r in loaded}

        wx = by_id["com.tencent.mm/.plugin.scanner.ui.BaseScanUI"]
        assert wx["label"] == "微信扫码"
        assert wx["description"] == "直接拉起微信相机扫码页"
        assert "微信扫一扫" in wx["aliases"] and "扫码" in wx["aliases"]
        assert wx["source"] == "user"

        st = by_id["com.android.settings/.SubSettings"]
        assert st["action_type"] == "activity"
        assert st["collector_type"] == "入口"
        assert st["exported"] is True
        assert st["requires_privilege"] == "none"

        ap = by_id["com.eg.android.AlipayGphone/.AlipayLogin"]
        assert ap["action_type"] == "deeplink"
        assert ap["deep_link"] == "alipays://platformapi/startapp?appId=10000007"
        assert "ACTION_VIEW" in ap["intent"]["action"] or "VIEW" in ap["intent"]["action"]

        # 2. Verify keep-existing skips duplicates
        s_keep = collector_import.import_collector_files(
            input_paths=[exp1],
            overrides_path=ov_path,
            strategy="keep-existing",
            rebuild_index=False,
        )
        assert s_keep["skipped"] == 3 and s_keep["added"] == 0 and s_keep["updated"] == 0

        # 3. Verify older record with newest strategy preserves newer label but merges new alias
        older = tmp_path / "older.jsonl"
        older.write_text(
            json.dumps(
                {
                    "package": "com.tencent.mm",
                    "activity": ".plugin.scanner.ui.BaseScanUI",
                    "app_name": "微信",
                    "label": "旧标题不应覆盖",
                    "description": "",
                    "aliases": ["旧别名合并"],
                    "type": "activity",
                    "source": "user",
                    "collector": "atlas-collector-0.1",
                    "updatedAt": "2025-01-01T00:00:00Z",
                },
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        s_old = collector_import.import_collector_files(
            input_paths=[older],
            overrides_path=ov_path,
            strategy="newest",
            rebuild_index=False,
        )
        assert s_old["updated"] == 1
        loaded2 = {
            r["id"]: r
            for r in (json.loads(line) for line in ov_path.read_text(encoding="utf-8").splitlines() if line.strip())
        }
        assert loaded2["com.tencent.mm/.plugin.scanner.ui.BaseScanUI"]["label"] == "微信扫码"
        assert "旧别名合并" in loaded2["com.tencent.mm/.plugin.scanner.ui.BaseScanUI"]["aliases"]

        # 4. Verify atlas_query.py finds imported entries + descriptions
        q_out = json.loads(
            run_cli(
                [
                    str(REPO_ROOT / "scripts" / "atlas_query.py"),
                    "get",
                    "com.android.settings/.SubSettings",
                    "--db",
                    str(db_path),
                    "--overrides",
                    str(ov_path),
                ]
            )
        )
        assert q_out["found"] is True
        assert q_out["entry"]["label"] == "系统子设置页"
        assert q_out["description"] == "Android 系统设置二级页面容器"

    print("[PASS] 1. collector_import.py merge strategies, type mapping, index rebuild & query verified")


def test_shell_injection_rejected() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        bad = tmp_path / "bad.jsonl"
        bad.write_text(
            json.dumps(
                {
                    "package": "com.evil",
                    "activity": ".Hack",
                    "app_name": "Evil",
                    "label": "Bad",
                    "type": "deeplink",
                    "deep_link": "evil://open; rm -rf /",
                    "source": "user",
                    "collector": "atlas-collector-0.1",
                    "updatedAt": "2026-11-28T01:45:00Z",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        try:
            collector_import.import_collector_files(
                input_paths=[bad],
                overrides_path=tmp_path / "ov.jsonl",
                rebuild_index=False,
            )
        except ValueError as exc:
            assert "Unsafe shell metacharacters" in str(exc)
            print("[PASS] 2. collector_import.py shell-injection guard verified")
            return
        raise AssertionError("Expected shell injection rejection!")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    test_import_and_merge_strategies()
    test_shell_injection_rejected()
    print("\nALL COLLECTOR IMPORT TESTS PASSED!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
