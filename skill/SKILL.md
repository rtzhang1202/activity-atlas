---
name: activity-atlas
description: Query Android Activity, Intent, and Deep Link shortcuts (`am start`) by Chinese/English semantic intent, package name, or component name. Use BEFORE multi-step GUI clicking on Android devices when jumping straight to an app feature (e.g. WeChat scan, Alipay pay code, Amap route, system settings).
---

# ActivityAtlas

ActivityAtlas maps Android app features to direct-launch `am start` commands (`activity`, `deeplink`, `intent`) with privilege metadata (`exported`, `requires_privilege`) and typed parameters.

**Progressive Disclosure Rule**: NEVER read `data/packages/*.jsonl` or `data/atlas.sqlite` directly into context. Always query on demand through `scripts/atlas_query.py` so each lookup costs ~200 tokens.

## When to Use

- User asks to open a specific in-app page or function on Android (e.g., “打开微信扫一扫”, “支付宝付款码”, “高德导航到北京南站”, “打开 Wi-Fi 设置”).
- You know the foreground `component` (from `dumpsys activity top`) and want its human semantic label (`get`).
- You want to inspect what direct shortcuts exist for a specific package (`list --pkg`).

**Skip** when performing intra-page UI interactions (scrolling, typing inside an already open screen, tapping dynamic feed items).

## Query Interface (Zero-Dependency CLI)

Run from the repository or skill root with Python 3:

```bash
# 1. Semantic / fuzzy search (Chinese words, 2-grams, pinyin initials, English; returns Top-3 compact JSON)
python scripts/atlas_query.py search "扫一扫" --limit 3
python scripts/atlas_query.py search "扫一扫" --pkg com.tencent.mm --privilege adb_or_shizuku

# 2. List all supported packages or entries in one package
python scripts/atlas_query.py list
python scripts/atlas_query.py list --pkg com.tencent.mm --compact

# 3. Exact lookup by component or id (normalizes pkg/.Cls and pkg/pkg.Cls)
python scripts/atlas_query.py get "com.tencent.mm/.plugin.scanner.ui.BaseScanUI"

# 4. Human-readable terminal output (optional)
python scripts/atlas_query.py search "付款码" --format text
```

## Execution & Fallback Policy

1. **Check `priv` & `exported` first**:
   - `priv == "none"` (or `type == "deeplink"`): safe to launch from standard Android / Accessibility / ADB environments.
   - `priv == "adb_or_shizuku"` (`exported == false`): requires ADB shell, Shizuku, or Root (`su -c am start ...`).
2. **Fill `params` safely**: URL-encode `{param}` placeholders in `deep_link` templates; use typed `am start` flags (`--es`, `--ei`, `--el`, `--ez`, `--ef`) for Intent extras. Never inject unescaped shell metacharacters.
3. **Fallback cleanly**: If `am start` returns `SecurityException`, `ActivityNotFoundException`, or foreground focus does not change, fall back to standard GUI navigation instead of retrying blindly.

## Deep Reference (Load Only When Needed)

- Full Schema v1.0, KeyPilot compatibility mapping, privilege matrix, and `am start` extras cheatsheet: read [references/schema.md](references/schema.md) only when authoring new entries, writing converters, or troubleshooting Intent flags.
