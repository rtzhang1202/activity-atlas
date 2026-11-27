# ActivityAtlas Schema v1.0 & Execution Reference

> This reference is loaded on demand (Level 3 progressive disclosure). Do not preload for routine queries.

## 1. JSONL Record Schema (v1.0)

Source-of-truth files live at `data/packages/<package>.jsonl` (one compact JSON object per line, sorted lexicographically by `id`).

```json
{
  "schema_version": "1.0",
  "id": "com.tencent.mm/.plugin.scanner.ui.BaseScanUI",
  "package": "com.tencent.mm",
  "activity": ".plugin.scanner.ui.BaseScanUI",
  "component": "com.tencent.mm/.plugin.scanner.ui.BaseScanUI",
  "app_names": ["微信", "WeChat"],
  "label": "扫一扫",
  "aliases": ["微信扫一扫", "扫码", "扫描二维码", "scan qr", "saoyisao", "sys"],
  "category": "utility.scanner",
  "description": "直接拉起微信相机扫码界面，可用于扫二维码、条形码或核销码。",
  "post_launch_hint": "进入后相机自动取景，如需从相册选图可点击右下角相册图标。",
  "action_type": "activity",
  "intent": {
    "action": null,
    "data_uri_template": null,
    "flags": ["FLAG_ACTIVITY_NEW_TASK"],
    "extras": [],
    "am_command_template": "am start -n com.tencent.mm/.plugin.scanner.ui.BaseScanUI"
  },
  "deep_link": null,
  "exported": false,
  "requires_privilege": "adb_or_shizuku",
  "compatibility": {
    "region": "CN",
    "android_api_min": 29,
    "app_version_min": "8.0.0",
    "app_version_max": null,
    "verified_versions": ["8.0.50", "8.0.54"],
    "preconditions": ["logged_in", "camera_permission"]
  },
  "confidence": 0.94,
  "provenance": {
    "source": "community",
    "collector": "keypilot-seed",
    "updatedAt": "2026-11-20T14:30:00Z",
    "verified_count": 23,
    "failure_count": 1,
    "contributors": ["keypilot-sync"]
  }
}
```

### Field Specification

| Field | Type | Required | Notes |
| :--- | :--- | :---: | :--- |
| `schema_version` | `string` | Yes | `"1.0"` |
| `id` | `string` | Yes | Canonical unique ID: `<pkg>/.<Cls>` for activities, or `<pkg>#<variant>` for deep links / multi-variant containers |
| `package` | `string` | Yes | Android `packageName`; must match filename `<package>.jsonl` |
| `activity` | `string\|null` | No | Shorthand `.ClassName` or full class name if outside package |
| `component` | `string\|null` | No | Canonical `<package>/<activity>` |
| `app_names` | `string[]` | Yes | Localized app names (`["微信", "WeChat"]`) |
| `label` | `string` | Yes | Primary concise Chinese/English display label |
| `aliases` | `string[]` | Yes | Synonyms, colloquial phrases, pinyin, English terms |
| `category` | `string` | No | Dot-separated taxonomy (e.g. `utility.scanner`, `finance.payment`, `navigation.route`, `system.settings`) |
| `description` | `string` | No | Optional concise explanation of the landing screen / page capability (aligned with AtlasCollector `atlas-collector-0.1` export `description` field) |
| `post_launch_hint` | `string` | No | Optional "After firing:" hint (inspired by GUI-Hopper) |
| `action_type` | `enum` | Yes | `"activity"` \| `"deeplink"` \| `"intent"` |
| `intent` | `object` | Yes | `{action, data_uri_template, flags[], extras[], am_command_template}` |
| `deep_link` | `string\|null` | No | URI / URI template when `action_type == "deeplink"` |
| `exported` | `bool\|null` | No | `true`, `false`, or `null` (unknown) |
| `requires_privilege` | `enum` | Yes | `"none"` \| `"adb_or_shizuku"` \| `"root"` \| `"unknown"` |
| `compatibility` | `object` | No | `{region, android_api_min, app_version_min, app_version_max, verified_versions[], preconditions[]}` |
| `confidence` | `float` | Yes | `[0.0, 1.0]` — T0: `>=0.90`, T1: `0.75–0.89`, T2 unverified candidate: `<=0.60` |
| `provenance` | `object` | Yes | `{source, collector, updatedAt, verified_count, failure_count, contributors[], upstream_repo?, upstream_license?}` |

### Typed `intent.extras[]` Entry

```json
{
  "key": "destination_name",
  "in": "uri",
  "type": "string",
  "required": true,
  "default": null,
  "description": "目的地名称（需 URL 编码）",
  "example": "北京南站"
}
```

- `in`: `"uri"` (placeholder inside `data_uri_template`) or `"extra"` (Android Intent extra passed via `am start`).
- `type` → `am start` flag mapping:
  - `string` → `--es <key> "<value>"`
  - `int` → `--ei <key> <value>`
  - `long` → `--el <key> <value>`
  - `boolean` → `--ez <key> <true|false>`
  - `float` → `--ef <key> <value>`

## 2. KeyPilot Bidirectional Compatibility

KeyPilot (`keypilot.labels.v1`) stores `{ "<component>": { "label": "...", "source": "user|community", "updatedAt": 1795713240179 } }`.

- **Component normalization**: `com.tencent.mm/com.tencent.mm.plugin.scanner.ui.BaseScanUI` and `com.tencent.mm/.plugin.scanner.ui.BaseScanUI` normalize to the same canonical key `com.tencent.mm/.plugin.scanner.ui.BaseScanUI`.
- **Override precedence**: `data/user_overrides.jsonl` (`source: "user"`) **>** compiled `data/atlas.sqlite` (`source: "community"` / `agent_explored` / `dataset_mined`).
- **Conversion helper**: Use `tools/converters/keypilot_sync.py` to import/export between KeyPilot JSON and ActivityAtlas JSONL.

## 3. Privilege Matrix

| `requires_privilege` | `exported` | Standard App / Accessibility | ADB / Shizuku | Root (`su -c`) |
| :--- | :---: | :---: | :---: | :---: |
| `none` | `true` | OK | OK | OK |
| `adb_or_shizuku` | `false` | `SecurityException` (fallback to GUI) | OK | OK |
| `root` | `false` (signature-protected) | Denied | Denied | OK |

## 4. Security Rules

- `am_command_template` MUST NOT contain shell metacharacters (`;`, `&&`, `||`, `|`, backticks, `$(`, newlines). `build/atlas_build.py` rejects any offending record at build time.
- Never commit personal tokens, phone numbers, account IDs, or private URLs into `data/packages/*.jsonl`.

## 5. AtlasCollector Export Compatibility

The non-root Android companion app **AtlasCollector** (`io.github.rtzhang.atlascollector`, collector id `atlas-collector-0.1`) exports user-captured pages as flat JSONL records aligned with Schema v1.0 (see `docs/EXPORT-FORMAT.md`).

- Use `tools/converters/collector_import.py` to merge exported JSONL files into `data/user_overrides.jsonl` (handling component normalization, `type` → `action_type` mapping, optional `description`, and duplicate merge policies) and rebuild `data/atlas.sqlite`.

## 6. Version History

| Version | Date | Summary |
| :--- | :--- | :--- |
| `1.0.1` | `2026-11-28` | Formalized optional `description` field alignment with AtlasCollector (`atlas-collector-0.1`) export contract (`docs/EXPORT-FORMAT.md`) and `tools/converters/collector_import.py` ingestion into `data/user_overrides.jsonl`. Backward-compatible with `schema_version: "1.0"`. |
| `1.0.0` | `2026-11-20` | Initial ActivityAtlas Schema v1.0 specification (JSONL sharded packages, FTS5 runtime index, KeyPilot bidirectional compatibility, privilege matrix, and shell-injection guard). |
