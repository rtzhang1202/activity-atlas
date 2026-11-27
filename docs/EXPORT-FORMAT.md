# AtlasCollector Export Format Contract (v0.1)

This document specifies the JSONL export contract produced by **AtlasCollector** (`io.github.rtzhang.atlascollector`, label 「图谱采集」) and consumed by `tools/converters/collector_import.py` to update **ActivityAtlas** (`Schema v1.0`).

---

## 1. File Format & Storage Location

- **Format**: UTF-8 (no BOM) **JSON Lines (`.jsonl`)** — one compact JSON object per line, separated by `\n` (LF).
- **On-device Export Path**:
  - Public Documents directory: `/sdcard/Documents/AtlasCollector/`
    - Full export: `atlas_export_YYYYMMDD_HHmmss.jsonl`
    - Single-entry export: `atlas_single_YYYYMMDD_HHmmss.jsonl`
  - App-private share staging directory: `<appFilesDir>/exports/` served via `ExportFileProvider` (`content://io.github.rtzhang.atlascollector.export/...`) for `Intent.ACTION_SEND` sharing (WeChat, Email, Telegram, Files, etc.) with `FLAG_GRANT_READ_URI_PERMISSION`.
- **Non-root Guarantee**: AtlasCollector collects foreground `packageName` + `className` solely through Android `AccessibilityService` (`TYPE_WINDOW_STATE_CHANGED`) and `PackageManager`. Zero `root`, `su`, or shell calls exist in the app.

---

## 2. Exported JSONL Record Specification

### Example Line

```json
{"package":"com.tencent.mm","activity":".plugin.scanner.ui.BaseScanUI","component":"com.tencent.mm/.plugin.scanner.ui.BaseScanUI","app_name":"微信","label":"扫一扫","description":"直接打开微信相机扫码页面，支持二维码与条形码","aliases":["微信扫一扫","扫码","sys"],"type":"activity","source":"user","collector":"atlas-collector-0.1","updatedAt":"2026-11-28T01:45:00Z"}
```

### Field Table

| Field | Type | Required | Description |
| :--- | :--- | :---: | :--- |
| `package` | `string` | Yes | Android `packageName` (e.g. `com.tencent.mm`). |
| `activity` | `string` | Yes | Canonical Activity class name. Uses shorthand `.SubClass` when the class resides under `<package>.`, or full class name otherwise. |
| `component` | `string` | No (emitted) | Canonical `<package>/<activity>` string (e.g. `com.tencent.mm/.plugin.scanner.ui.BaseScanUI`). Recomputed by importer if omitted. |
| `app_name` | `string` | Yes | Localized application label resolved from `PackageManager` (falls back to `package` if unavailable). |
| `label` | `string` | Yes | Primary human-entered page/feature name (non-empty, trimmed). |
| `description` | `string` | No (emitted) | Optional concise explanation of the page function (empty string `""` if left blank). Aligns with Schema v1.0 optional `description`. |
| `aliases` | `string[]` | Yes | Array of synonym strings parsed from comma-separated user input (supports both ASCII `,` and Chinese `，`). Empty array `[]` if none. |
| `type` | `enum` | Yes | Collector entry type: `"activity"` \| `"deeplink"` \| `"入口"` (importer also accepts `"entry"` and `"intent"`). |
| `deep_link` | `string` | No | Optional URI / URI template when `type == "deeplink"`. Omitted or `null` when unused. |
| `source` | `string` | Yes | Fixed `"user"` for user-authored captures. |
| `collector` | `string` | Yes | Fixed `"atlas-collector-0.1"` identifying app & format version. |
| `updatedAt` | `string` | Yes | ISO-8601 UTC timestamp (`YYYY-MM-DDTHH:MM:SSZ`) of creation or last edit. |

---

## 3. Mapping to ActivityAtlas Schema v1.0

`tools/converters/collector_import.py` normalizes each exported line into a `data/user_overrides.jsonl` record compatible with `scripts/atlas_query.py` and `build/atlas_build.py`:

| AtlasCollector Field | ActivityAtlas Override / Schema v1.0 Field | Transformation |
| :--- | :--- | :--- |
| `package` + `activity` | `id`, `package`, `activity`, `component` | Normalized to canonical `<pkg>/.<SubClass>` (or `<pkg>/<OtherClass>`). |
| `app_name` | `app_names` | Wrapped into `["<app_name>"]` (merged with existing `app_names` if updating). |
| `label` | `label` | Trimmed string; required non-empty. |
| `description` | `description` | Preserved verbatim (optional). |
| `aliases` | `aliases` | Deduplicated string array. |
| `type == "activity"` | `action_type: "activity"` | Generates `am start -n <component>`. |
| `type == "deeplink"` | `action_type: "deeplink"` | Uses `deep_link` (if present) for `am start -a android.intent.action.VIEW -d "<uri>" <pkg>`. |
| `type == "入口"` / `"entry"` | `action_type: "activity"`, `category: "app.entry"`, `exported: true` | Preserves `collector_type: "入口"` and marks entry point as launchable. |
| `source` | `source` (`"user"`) | Highest precedence in `atlas_query.py` over community SQLite rows. |
| `collector` | `collector` (`"atlas-collector-0.1"`) | Preserved for provenance tracking. |
| `updatedAt` | `updatedAt` | ISO-8601 UTC string used for conflict resolution. |

### Security Validation

- Shell metacharacters (`;`, `&&`, `||`, `|`, `` ` ``, `$(`, newlines) in generated `am_command_template` or `deep_link` are rejected at import time, matching `build/atlas_build.py`.

---

## 4. Duplicate Merge Strategies (`collector_import.py`)

Records are deduplicated by canonical `id` (`<package>/<normalized_activity>`):

| Strategy (`--strategy`) | Behavior on Duplicate `id` |
| :--- | :--- |
| `newest` *(default)* | Compares `updatedAt` (ISO-8601 or epoch ms). The newer record's `label`, `type`, and non-empty `description` win; `aliases` and `app_names` are union-merged; if `label` changes, the older `label` is retained in `aliases` so existing queries keep working. |
| `overwrite` | Incoming record replaces the existing record (still preserving `source: "user"`). |
| `keep-existing` | Keeps the existing `user_overrides.jsonl` record unchanged and skips the incoming duplicate. |
| `merge-fields` | Keeps existing `label`, fills empty `description`/`deep_link`, and union-merges `aliases` and `app_names`. |

---

## 5. Import Workflow

```bash
# Merge exported JSONL into data/user_overrides.jsonl and rebuild data/atlas.sqlite
python tools/converters/collector_import.py --input path/to/atlas_export_20261128_014500.jsonl

# Preview without modifying files
python tools/converters/collector_import.py --input export.jsonl --dry-run

# Specify duplicate merge policy
python tools/converters/collector_import.py --input export.jsonl --strategy newest
```
