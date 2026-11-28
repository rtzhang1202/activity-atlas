# ActivityAtlas

ActivityAtlas is an open **Android Activity / Intent / Deep Link semantic knowledge base** and non-root collection toolkit designed for mobile GUI Agent harnesses (such as Hermes, Mobilerun, OpenClaw, and ClosePaw) as well as Android shortcut tools (such as KeyPilot).

By mapping natural-language intents (for example, "微信扫一扫", "支付宝付款码", "高德路线规划", or system settings pages) to direct `am start` commands with privilege metadata and typed parameters, ActivityAtlas enables mobile agents to jump straight to target screens instead of performing brittle multi-step GUI navigation, reducing execution steps, latency, and token consumption.

---

## Overview and Dataset Scale (v0.1)

- **Curated Entries**: **607** deduplicated records across **169** Android packages (`data/packages/*.jsonl`).
- **Package Index**: **221** packages indexed in `data/packages_index.json` with localized Chinese/English names.
- **Zero-Dependency Runtime**: Pure Python 3.10+ standard library (`sqlite3` + FTS5). Build-time Chinese pre-tokenization (domain lexicon + CJK 2-grams + GBK pinyin initials + camelCase splitting) works out of the box without third-party C extensions.
- **Deterministic Index Builds**: Identical JSONL inputs produce byte-for-byte identical `data/atlas.sqlite` files (verified by SHA-256).
- **Non-Root Collection Tooling**: Includes **AtlasCollector** (`io.github.rtzhang.atlascollector`), a standalone floating-capsule Android companion app using `AccessibilityService` with zero root/su/Xposed dependencies.

---

## Architecture

ActivityAtlas decouples its Git-friendly plain-text source of truth from its compiled read-only runtime index and supports progressive disclosure for LLM agents (~200 tokens per lookup).

```mermaid
flowchart LR
    subgraph Source["Source of Truth (Git, Sharded by Package)"]
        A["data/packages/&lt;pkg&gt;.jsonl<br/>Schema v1.0, sorted by id"]
        B["data/packages_index.json<br/>App name &lt;-&gt; package index"]
        C["data/community_labels.json<br/>KeyPilot seed labels"]
    end

    subgraph Build["Deterministic Build (build/atlas_build.py)"]
        D["Schema &amp; Shell-Safety Audit<br/>CJK + Pinyin Pre-tokenization"]
    end

    subgraph Runtime["Runtime Query &amp; Agent Skill"]
        E["skill/SKILL.md<br/>Progressive disclosure entry"]
        F["data/atlas.sqlite<br/>Read-only SQLite + FTS5"]
        G["data/user_overrides.jsonl<br/>Local highest-priority layer"]
        H["scripts/atlas_query.py<br/>Compact Top-K JSON (~200 tokens)"]
    end

    subgraph Collector["Non-Root On-Device Collection"]
        I["AtlasCollector APK<br/>AccessibilityService + Floating Capsule"]
        J["tools/converters/collector_import.py<br/>Deduplicate &amp; rebuild index"]
    end

    A --> D
    B --> D
    D --> F
    E -. invokes on demand .-> H
    F --> H
    G --> H
    I -- "JSONL export" --> J
    J --> G
    J -. rebuild .-> F
```

Override precedence at query time:

`data/user_overrides.jsonl` (`source="user"`) **>** compiled `data/atlas.sqlite` (`community` / `agent_explored` / `dataset_mined`).

---

## Quick Start

### 1. Build the Deterministic SQLite Index

```bash
python build/atlas_build.py
```

This validates all package shards under `data/packages/*.jsonl` against Schema v1.0 and shell-injection guards, then compiles `data/atlas.sqlite` and `data/manifest.json` (both excluded from Git via `.gitignore`).

### 2. Query Entries via CLI

```bash
# Fuzzy semantic search (Chinese terms, 2-grams, pinyin initials, English aliases)
python scripts/atlas_query.py search "扫一扫" --limit 3
python scripts/atlas_query.py search "扫一扫" --format text
python scripts/atlas_query.py search "sys" --pkg com.tencent.mm

# Filter by privilege level (none | adb_or_shizuku | root)
python scripts/atlas_query.py search "扫一扫" --pkg com.tencent.mm --privilege adb_or_shizuku

# List all supported packages or entries within one package
python scripts/atlas_query.py list
python scripts/atlas_query.py list --pkg com.tencent.mm --compact

# Exact component lookup (automatically normalizes pkg/.Cls and pkg/pkg.Cls)
python scripts/atlas_query.py get "com.tencent.mm/.plugin.scanner.ui.BaseScanUI"
```

### 3. Run Verification Tests

```bash
python tests/test_smoke.py
python tests/test_collector_import.py
```

### 4. Use as an Agent Skill

Point your agent harness to [skill/SKILL.md](skill/SKILL.md). Agents invoke `scripts/atlas_query.py` on demand rather than loading raw JSONL or SQLite files into context. Full schema and `am start` execution rules are documented in [skill/references/schema.md](skill/references/schema.md).

---

## AtlasCollector (Non-Root Android Collector)

**AtlasCollector** (`io.github.rtzhang.atlascollector`, app label `图谱采集`) is an open-source, zero-root Android companion app for capturing foreground Activity components and writing semantic labels directly on-device.

- **Zero-Root Architecture**: Uses Android `AccessibilityService` (`TYPE_WINDOW_STATE_CHANGED`) and `PackageManager` only. Zero `root`, `su`, shell execution, or Xposed hooks.
- **Floating Capsule UX**: Displays the current foreground `package/Activity` in a compact edge-snapped capsule (including over Android 12+ System Settings via `TYPE_ACCESSIBILITY_OVERLAY`), with one-tap capture sheet autofill (`app_name`, `package`, `component`).
- **Prebuilt APK & Verification**: Download `AtlasCollector.apk` from [GitHub Releases](../../releases) or use [collector/release/AtlasCollector.apk](collector/release/AtlasCollector.apk). End-to-end real-device verification evidence is archived in [collector/verify/REPORT.md](collector/verify/REPORT.md).

### Export and Import Workflow

1. **Capture on device**: Enable Accessibility and Overlay permissions in AtlasCollector, navigate to any target screen, tap the floating capsule, enter a human label, description, aliases, and type (`activity` / `deeplink` / `入口`), and save.
2. **Export JSONL**: Export all entries (or a single entry) to `/sdcard/Documents/AtlasCollector/atlas_export_YYYYMMDD_HHmmss.jsonl`, or share directly via Android system share sheet (`ExportFileProvider`). See [docs/EXPORT-FORMAT.md](docs/EXPORT-FORMAT.md) for the full contract.
3. **Import into ActivityAtlas**: Pull or transfer the exported `.jsonl` file and run the importer to merge into `data/user_overrides.jsonl` and rebuild `data/atlas.sqlite`:

```bash
# Preview changes without writing files
python tools/converters/collector_import.py --input path/to/atlas_export.jsonl --dry-run

# Merge into data/user_overrides.jsonl (default strategy: newest) and rebuild index
python tools/converters/collector_import.py --input path/to/atlas_export.jsonl --strategy newest
```

Supported duplicate merge strategies: `newest` (default), `overwrite`, `keep-existing`, `merge-fields`.

---

## Data Sources and Licensing

### Dual-License Policy

ActivityAtlas uses a **dual-license structure** separating source code from curated data entries:

1. **Source Code (MIT License)**: All build scripts, query CLIs, converters, tests, Skill definitions, and the AtlasCollector Android app source code are licensed under the **MIT License** (Copyright (c) 2026 rtzhang). See [LICENSE](LICENSE).
2. **Data Entries (`data/packages/*.jsonl` and `data/packages_index.json`)**: Governed by the respective upstream licenses and attribution obligations recorded in each entry's `provenance` metadata and archived in [data/SOURCES.md](data/SOURCES.md).

### Upstream Data Summary

| Source | Upstream Repository | License | Role in v0.1 |
| :--- | :--- | :--- | :--- |
| ActivityAtlas Seeds | `local:ActivityAtlas-seed` (incl. KeyPilot seeds) | MIT | Curated baseline entries |
| GKD Subscription (ganlinte) | `ganlinte/GKD-subscription` | MIT | CN/mainstream app Activity IDs |
| GKD Subscription (Adpro-Team) | `Adpro-Team/GKD_subscription` | SATA-2.0 | CN app Activity IDs (full attribution retained) |
| URL Scheme Collection (tofrankie) | `tofrankie/url-scheme-collection` | MIT | CN app deep links |
| URL Schemes Collection (b1tzer) | `b1tzer/url-schemes-collection` | Apache-2.0 | Android system & app deep links |
| AutoShare Official Intents | `joaoapps.com/autoshare/intents/` | Public Share (objective fields only) | Structured Intent templates |
| DroidCall | `mllmTeam/DroidCall` | Apache-2.0 | Android system & settings Intents |
| Open-AutoGLM (`APP_PACKAGES`) | `zai-org/Open-AutoGLM` | Apache-2.0 | Chinese app name to package index |
| Google Mobile Actions | `google/mobile-actions` | CC-BY-4.0 | OS Intent English colloquial aliases |

Repositories without explicit open licenses or marked non-commercial / personal-study-only are strictly excluded. Full copyright notices, SATA-2.0 attributions, and filtering policies are maintained in [data/SOURCES.md](data/SOURCES.md).

---

## Contributing

Contributions of real-device verified Activity, Intent, and Deep Link entries are welcome. The standard workflow is:

1. **Capture and Verify**: Collect entries locally via AtlasCollector or KeyPilot into `data/user_overrides.jsonl` and verify with `scripts/atlas_query.py`.
2. **Sanitize**: Strip any personal tokens, phone numbers, account IDs, or private URLs using `tools/converters/keypilot_sync.py sanitize-pr`.
3. **Shard by Package**: Merge normalized Schema v1.0 entries into `data/packages/<package>.jsonl` (sorted by `id`). Do not commit `data/atlas.sqlite` or `data/manifest.json`.
4. **Validate and Open a PR**: Run `python build/atlas_build.py`, `python tests/test_smoke.py`, and `python tests/test_collector_import.py` before submitting.

See [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md) for complete submission guidelines, confidence tiers (T0/T1/T2), and merge policies.

---

## Repository Layout

```text
ActivityAtlas/
├── LICENSE                         # MIT License (code)
├── README.md                       # Project overview
├── build/
│   └── atlas_build.py              # Deterministic JSONL -> SQLite + FTS5 compiler
├── collector/
│   ├── app/                        # AtlasCollector Android source (pure SDK, zero Gradle)
│   ├── build.sh                    # Reproducible SDK build script (aapt2/javac/d8/apksigner)
│   ├── release/                    # Signed AtlasCollector.apk + SHA-256
│   └── verify/                     # Real-device E2E verification report & representative captures
├── data/
│   ├── SOURCES.md                  # Upstream data provenance & license compliance archive
│   ├── packages/<pkg>.jsonl        # Sharded Git source of truth (169 packages, 607 entries)
│   ├── packages_index.json         # App name <-> package index (221 packages)
│   ├── community_labels.json       # KeyPilot compatible seed labels
│   └── user_overrides.jsonl        # Local user override layer
├── docs/
│   ├── README.md                   # Extended architecture notes (Chinese)
│   ├── CONTRIBUTING.md             # Contribution & review workflow
│   └── EXPORT-FORMAT.md            # AtlasCollector v0.1 JSONL export contract
├── research/                       # Background design & ecosystem research reports (01-05)
├── scripts/
│   └── atlas_query.py              # Zero-dependency CLI query tool
├── skill/
│   ├── SKILL.md                    # Agent Skill progressive disclosure entry
│   └── references/schema.md        # Schema v1.0 & execution reference
├── tests/
│   ├── test_smoke.py               # Build, determinism, FTS5 & converter smoke tests
│   └── test_collector_import.py    # Collector import & merge strategy tests
└── tools/converters/               # Upstream ingestion, deduplication & KeyPilot/Collector sync
```
