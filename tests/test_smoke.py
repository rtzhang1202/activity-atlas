#!/usr/bin/env python3
"""
ActivityAtlas v0.1 end-to-end smoke test suite (pure Python stdlib, no pytest required).

Run directly:
    python tests/test_smoke.py

Verifies:
1. Seed files exist and conform to KeyPilot & Schema v1.0 expectations.
2. `build/atlas_build.py` builds `atlas.sqlite` + `manifest.json` cleanly.
3. Deterministic build guarantee: two independent builds produce identical SQLite SHA-256.
4. `scripts/atlas_query.py search "扫一扫"` hits WeChat BaseScanUI in Top-3, returns compact
   JSON within ~220-token budget, and reflects `data/user_overrides.jsonl` precedence.
5. Chinese 2-gram ("扫码", "付款") and pinyin-initial ("sys", "fkm") recall works without
   any external SQLite extension.
6. `list`, `get` (both shorthand `.Cls` and full `pkg.Cls`), and `--format text` work.
7. Shell-injection guard in `atlas_build.py` rejects unsafe `am_command_template`.
8. Working converters (`gkd_to_jsonl.py` and `url_scheme_to_jsonl.py`) convert sample
   fixtures into valid Schema v1.0 JSONL with provenance metadata, and the output builds cleanly.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "build"))

import atlas_build  # noqa: E402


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


def estimate_tokens(text: str) -> int:
    """Conservative token estimate (~1.5 CJK chars/token or ~4 ASCII chars/token)."""
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    other = len(text) - cjk
    return int(cjk / 1.5 + other / 3.8) + 1


def test_seeds_present() -> None:
    comm_path = REPO_ROOT / "data" / "community_labels.json"
    ov_path = REPO_ROOT / "data" / "user_overrides.jsonl"
    pkg_dir = REPO_ROOT / "data" / "packages"
    assert comm_path.exists(), "Missing data/community_labels.json"
    assert ov_path.exists(), "Missing data/user_overrides.jsonl"
    comm = json.loads(comm_path.read_text(encoding="utf-8"))
    assert "com.tencent.mm/.plugin.scanner.ui.BaseScanUI" in comm, "KeyPilot seed missing WeChat BaseScanUI"
    assert list(pkg_dir.glob("*.jsonl")), "No sharded JSONL files in data/packages/"
    print("[PASS] 1. Seed files & KeyPilot compatibility verified")


def test_deterministic_build() -> tuple[Path, dict]:
    db_main = REPO_ROOT / "data" / "atlas.sqlite"
    manifest_main = REPO_ROOT / "data" / "manifest.json"
    out_text = run_cli(
        [
            str(REPO_ROOT / "build" / "atlas_build.py"),
            "--output",
            str(db_main),
            "--manifest",
            str(manifest_main),
        ]
    )
    m1 = json.loads(out_text)
    assert db_main.exists() and manifest_main.exists()

    with tempfile.TemporaryDirectory() as tmp:
        db_copy = Path(tmp) / "atlas_check.sqlite"
        m2 = atlas_build.build_sqlite(
            packages_dir=REPO_ROOT / "data" / "packages",
            output_sqlite=db_copy,
            packages_index_path=REPO_ROOT / "data" / "packages_index.json",
            manifest_path=None,
        )
        assert m1["sqlite_sha256"] == m2["sqlite_sha256"], (
            f"Non-deterministic build! {m1['sqlite_sha256']} != {m2['sqlite_sha256']}"
        )
        assert m1["source_sha256"] == m2["source_sha256"]

    print(
        f"[PASS] 2. Deterministic build verified (entries={m1['entry_count']}, "
        f"packages={m1['package_count']}, sqlite_sha256={m1['sqlite_sha256'][:16]}...)"
    )
    return db_main, m1


def test_query_scan_and_token_budget() -> None:
    raw = run_cli([str(REPO_ROOT / "scripts" / "atlas_query.py"), "search", "扫一扫", "--limit", "3"])
    res = json.loads(raw)
    hits = res["hits"]
    assert 1 <= len(hits) <= 3, f"Expected 1..3 hits, got {len(hits)}"

    ids = [h["id"] for h in hits]
    assert "com.tencent.mm/.plugin.scanner.ui.BaseScanUI" in ids, f"WeChat BaseScanUI not in Top-3: {ids}"

    # Verify user_overrides.jsonl took precedence for WeChat BaseScanUI
    wx_hit = next(h for h in hits if h["id"] == "com.tencent.mm/.plugin.scanner.ui.BaseScanUI")
    assert wx_hit["source"] == "user", f"Expected user override source, got {wx_hit['source']}"
    assert wx_hit["label"] == "微信扫一扫", f"Expected overridden label '微信扫一扫', got {wx_hit['label']}"

    est_toks = estimate_tokens(raw)
    assert est_toks <= 220, f"Compact JSON exceeded ~220 token budget: ~{est_toks} tokens ({len(raw)} chars)"
    print(f"[PASS] 3. Semantic query '扫一扫' hit BaseScanUI (source=user, ~{est_toks} tokens / {len(raw)} chars)")


def test_cjk_2gram_and_pinyin_initials() -> None:
    # 2-gram Chinese query
    r_2g = json.loads(run_cli([str(REPO_ROOT / "scripts" / "atlas_query.py"), "search", "扫码", "--limit", "3"]))
    assert any("Scan" in h["id"] or "scan" in h["id"] for h in r_2g["hits"]), f"2-gram '扫码' missed: {r_2g}"

    # Pinyin initial query (sys -> 扫一扫)
    r_py = json.loads(run_cli([str(REPO_ROOT / "scripts" / "atlas_query.py"), "search", "sys", "--limit", "3"]))
    assert any(h["id"] == "com.tencent.mm/.plugin.scanner.ui.BaseScanUI" for h in r_py["hits"]), (
        f"Pinyin initial 'sys' missed BaseScanUI: {r_py}"
    )

    # 2-char Chinese query '付款'
    r_pay = json.loads(run_cli([str(REPO_ROOT / "scripts" / "atlas_query.py"), "search", "付款", "--limit", "3"]))
    assert any("WalletOfflineCoinPurseUI" in h["id"] or "pay_code" in h["id"] for h in r_pay["hits"]), (
        f"2-char '付款' missed payment entries: {r_pay}"
    )
    print("[PASS] 4. CJK 2-gram ('扫码','付款') & pinyin-initial ('sys') recall verified")


def test_list_get_and_text_format() -> None:
    # list packages
    r_pkgs = json.loads(run_cli([str(REPO_ROOT / "scripts" / "atlas_query.py"), "list"]))
    assert r_pkgs["total_packages"] >= 5

    # list single package compact
    r_wx = json.loads(
        run_cli([str(REPO_ROOT / "scripts" / "atlas_query.py"), "list", "--pkg", "com.tencent.mm", "--compact"])
    )
    assert r_wx["count"] >= 3

    # get using FULL class name (KeyPilot exported_labels.json format) -> normalized lookup
    r_get = json.loads(
        run_cli(
            [
                str(REPO_ROOT / "scripts" / "atlas_query.py"),
                "get",
                "com.tencent.mm/com.tencent.mm.plugin.scanner.ui.BaseScanUI",
            ]
        )
    )
    assert r_get["found"] is True
    assert r_get["entry"]["id"] == "com.tencent.mm/.plugin.scanner.ui.BaseScanUI"
    assert r_get["entry"]["source"] == "user"

    # --format text
    txt = run_cli([str(REPO_ROOT / "scripts" / "atlas_query.py"), "search", "扫一扫", "--format", "text"])
    assert "BaseScanUI" in txt and "am start" in txt
    print("[PASS] 5. list / get (full-class normalization) / --format text verified")


def test_shell_injection_guard() -> None:
    bad_rec = {
        "schema_version": "1.0",
        "id": "com.evil/.Act",
        "package": "com.evil",
        "activity": ".Act",
        "component": "com.evil/.Act",
        "label": "恶意测试",
        "action_type": "activity",
        "intent": {"am_command_template": "am start -n com.evil/.Act; rm -rf /"},
        "confidence": 0.5,
        "provenance": {"source": "community", "collector": "test", "updatedAt": "2026-11-28T00:00:00Z"},
    }
    try:
        atlas_build.normalize_record(bad_rec, {})
    except ValueError as exc:
        assert "Unsafe shell metacharacters" in str(exc)
        print("[PASS] 6. Shell-injection guard in atlas_build.py verified")
        return
    raise AssertionError("Shell injection guard failed to reject unsafe am_command_template!")


def test_converters_end_to_end() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        gkd_out = tmp_path / "gkd"
        gkd_summary = json.loads(
            run_cli(
                [
                    str(REPO_ROOT / "tools" / "converters" / "gkd_to_jsonl.py"),
                    "--input",
                    str(REPO_ROOT / "tools" / "converters" / "samples" / "gkd_sample.json5"),
                    "--output-dir",
                    str(gkd_out),
                ]
            )
        )
        assert gkd_summary["records_written"] == 2, f"Expected 2 non-ad GKD records, got {gkd_summary}"
        assert gkd_summary["upstream_license"] == "MIT"

        # Verify converted GKD JSONL actually compiles through atlas_build.py!
        gkd_db = tmp_path / "gkd.sqlite"
        gkd_manifest = atlas_build.build_sqlite(packages_dir=gkd_out, output_sqlite=gkd_db)
        assert gkd_manifest["entry_count"] == 2

        # Verify URL Scheme converter
        url_out = tmp_path / "schemes"
        url_summary = json.loads(
            run_cli(
                [
                    str(REPO_ROOT / "tools" / "converters" / "url_scheme_to_jsonl.py"),
                    "--input",
                    str(REPO_ROOT / "tools" / "converters" / "samples" / "url_schemes_sample.md"),
                    "--output-dir",
                    str(url_out),
                ]
            )
        )
        # 2 Alipay + 1 Bilibili; iOS App-Prefs filtered out -> 3 records
        assert url_summary["records_written"] == 3, f"Expected 3 Android URL schemes, got {url_summary}"
        url_db = tmp_path / "schemes.sqlite"
        url_manifest = atlas_build.build_sqlite(packages_dir=url_out, output_sqlite=url_db)
        assert url_manifest["entry_count"] == 3

        # Verify AutoShare converter
        as_out = tmp_path / "autoshare"
        as_summary = json.loads(
            run_cli(
                [
                    str(REPO_ROOT / "tools" / "converters" / "autoshare_to_jsonl.py"),
                    "--input-dir",
                    str(REPO_ROOT / "tools" / "converters" / "samples" / "autoshare_sample"),
                    "--output-dir",
                    str(as_out),
                ]
            )
        )
        assert as_summary["records_written"] == 1, f"Expected 1 AutoShare record, got {as_summary}"
        as_db = tmp_path / "autoshare.sqlite"
        as_manifest = atlas_build.build_sqlite(packages_dir=as_out, output_sqlite=as_db)
        assert as_manifest["entry_count"] == 1

        # Verify DroidCall converter
        dc_out = tmp_path / "droidcall"
        dc_summary = json.loads(
            run_cli(
                [
                    str(REPO_ROOT / "tools" / "converters" / "droidcall_to_jsonl.py"),
                    "--api-jsonl",
                    str(REPO_ROOT / "tools" / "converters" / "samples" / "droidcall_sample.jsonl"),
                    "--output-dir",
                    str(dc_out),
                ]
            )
        )
        # 1 ACTION_SET_ALARM + 14 open_settings variants = 15 records
        assert dc_summary["records_written"] == 15, f"Expected 15 DroidCall records, got {dc_summary}"
        dc_db = tmp_path / "droidcall.sqlite"
        dc_manifest = atlas_build.build_sqlite(packages_dir=dc_out, output_sqlite=dc_db)
        assert dc_manifest["entry_count"] == 15

    print("[PASS] 7. Converters (gkd / url_scheme / autoshare / droidcall) + downstream build verified")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    test_seeds_present()
    test_deterministic_build()
    test_query_scan_and_token_budget()
    test_cjk_2gram_and_pinyin_initials()
    test_list_get_and_text_format()
    test_shell_injection_guard()
    test_converters_end_to_end()
    print("\nALL 7 SMOKE TESTS PASSED!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
