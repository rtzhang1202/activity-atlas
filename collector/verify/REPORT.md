# AtlasCollector 真机端到端验证报告

- **验证时间**：`2026-11-28 01:45` (CST)
- **测试设备**：Nothing Phone (3) (`A024`, ADB 序列号 `00019157L001724`, Android 17 / API 37, `1260x2800`)
- **安装包**：`collector/release/AtlasCollector.apk`
  - Package: `io.github.rtzhang.atlascollector`
  - Label: `图谱采集` (`versionCode=1`, `versionName=0.1.0`)
  - SHA-256: `da83e5b3a55d1966e68e9a088091911c3018b2e7cfd1537e74360fecc8a0b4cb`
  - 签名验证：`apksigner verify` 通过（APK Signature Scheme v2 + v3）
  - 零 ROOT 静态与 DEX 审计：`0` 处 `Runtime.exec` / `ProcessBuilder` / `su` / `/system/bin/sh` / Xposed 调用
- **安全与操作铁律确认**：全程 `0` 次 `pm disable`，未触碰 bootloader，所有点击坐标均从 `uiautomator dump` 或 `dumpsys window` 实时解析，无盲点；测试结束后自动恢复原输入法与悬浮窗权限，并完整保留设备原有无障碍服务。

---

## 1. 功能验证矩阵

| # | 验证项 | 结果 | 关键证据 |
| :-: | :--- | :-: | :--- |
| 1 | 首次启动权限引导页（无障碍 + 悬浮窗均未授） | **PASS** | `01_onboarding.png` — 展示「首次使用 · 权限引导」及「去开启」「去授权」引导按钮 |
| 2 | 授予悬浮窗 + 无障碍服务后状态实时就绪 | **PASS** | `02_permissions_ready.png` — 卡片切换为「采集权限就绪 / 全部就绪」，胶囊出现 |
| 3 | 打开系统设置，悬浮胶囊实时识别并显示短名 | **PASS** | `03_capsule_settings.png` — `logcat` 记录 `com.android.settings/.homepage.SettingsHomepageActivity (设置) -> settings:SettingsHomepageActivity`，胶囊贴边显示 `settings:SettingsHomepageAct...`（在 Android 12+ `HIDE_NON_SYSTEM_OVERLAY_WINDOWS` 设置页仍稳定可见） |
| 4 | 点击悬浮胶囊弹出采集表单，验证自动填报与只读复制 | **PASS** | `04_capture_sheet_settings.png` — 自动填报 `所属应用=设置`、`包名=com.android.settings`、`Activity 完整组件=com.android.settings/.homepage.SettingsHomepageActivity` |
| 5 | 填写条目 #1（含功能名、描述、别名、下拉选择 `入口`）并保存 | **PASS** | `04c_capture_sheet_settings_filled.png`、`05_saved_flash_settings.png` — 弹出 Toast「已保存：系统设置主页」且悬浮胶囊绿色短闪「已保存 · 系统设置主页 ✓」 |
| 6 | 切换至微信，验证悬浮胶囊实时跳变 | **PASS** | `06_capsule_wechat.png` — `logcat` 记录 `com.tencent.mm/.ui.LauncherUI (微信) -> mm:LauncherUI`，胶囊实时跳变为 `mm:LauncherUI` |
| 7 | 点击微信页悬浮胶囊并保存条目 #2 | **PASS** | `07_capture_sheet_wechat.png`、`07b_capture_sheet_wechat_filled.png` — 自动填报 `微信 / com.tencent.mm / com.tencent.mm/.ui.LauncherUI`，填写功能名/描述/别名并保存 |
| 8 | 本地采集库列表页展示（计数、搜索栏、时间戳、编辑/单条导出/删除） | **PASS** | `08_library_2_entries.png` — 显示 `2 条 · 2 个应用`，完整呈现两条记录的类型标签、时间戳、组件名、描述与别名 |
| 9 | 全量导出 JSONL 到 `Documents/AtlasCollector/` 并 `adb pull` 验内容 | **PASS** | `09_export_result.png`、`pulled_export.jsonl` — 文件保存至 `/sdcard/Documents/AtlasCollector/atlas_export_20261128_014545.jsonl`，含全部 10+ 契约字段且 `source="user"`、`collector="atlas-collector-0.1"`，提供「分享（微信/邮件）」按钮 |
| 10 | 撤销悬浮窗权限，胶囊自动消失并弹出提示 | **PASS** | `10_overlay_revoked.png` — `dumpsys window` 确认悬浮窗已被移除，弹出 Toast「悬浮窗权限已撤销，采集胶囊已自动隐藏」，主界面顶部显示红色恢复提醒卡片 |
| 11 | `collector_import.py` 合并入 `data/user_overrides.jsonl` 并重建索引 | **PASS** | `processed=2, added=2, total_overrides=3, rebuilt_index=true`，`atlas_query.py get` 成功命中并展示 `description`，`tests/test_smoke.py`（7/7）与 `tests/test_collector_import.py`（2/2）全通过 |

---

## 2. 真机导出文件实测内容（`pulled_export.jsonl`）

从真机 `/sdcard/Documents/AtlasCollector/atlas_export_20261128_014545.jsonl` 拉回的原始 UTF-8 JSONL 内容：

```json
{"package":"com.tencent.mm","activity":".ui.LauncherUI","component":"com.tencent.mm/.ui.LauncherUI","app_name":"微信","label":"微信主页","description":"微信主界面入口，包含聊天、通讯录、发现与我","aliases":["微信","WeChat","wx"],"type":"activity","source":"user","collector":"atlas-collector-0.1","updatedAt":"2026-11-27T17:45:39Z"}
{"package":"com.android.settings","activity":".homepage.SettingsHomepageActivity","component":"com.android.settings/.homepage.SettingsHomepageActivity","app_name":"设置","label":"系统设置主页","description":"Android 系统设置主界面，可进入网络、蓝牙、显示与无障碍设置","aliases":["设置","系统设置","settings"],"type":"入口","source":"user","collector":"atlas-collector-0.1","updatedAt":"2026-11-27T17:45:20Z"}
```

---

## 3. `collector_import.py` 导入与查询验证输出

```text
python tools/converters/collector_import.py --input collector/verify/pulled_export.jsonl
-> processed=2, added=2, updated=0, skipped=0, total_overrides=3
-> rebuilt_index=true, sqlite_entry_count=607, sqlite_package_count=169
-> sqlite_sha256=49931c5a9b8a7268e3fff41329f4d189edebfccdd93c75d301da1a28da68dbd4

python scripts/atlas_query.py get com.android.settings/.homepage.SettingsHomepageActivity --format text
-> [user] 系统设置主页 (com.android.settings/.homepage.SettingsHomepageActivity)
     type=activity exported=True priv=none conf=0.95
     cmd: am start -n com.android.settings/.homepage.SettingsHomepageActivity
     desc: Android 系统设置主界面，可进入网络、蓝牙、显示与无障碍设置

python scripts/atlas_query.py get com.tencent.mm/.ui.LauncherUI --format text
-> [user] 微信主页 (com.tencent.mm/.ui.LauncherUI)
     type=activity exported=True priv=none conf=0.96
     cmd: am start -n com.tencent.mm/.ui.LauncherUI
     desc: 微信主界面入口，包含聊天、通讯录、发现与我
```

---

## 4. 真机调试期间发现并闭环修复的问题

1. **Android 17 `DecorView` 初始化时机**：首次运行在 `onCreate()` 中先于 `setContentView()` 调用 `getWindow().getInsetsController()` 触发 `NullPointerException`；已调整为 `setContentView()` 之后调用并在 `AtlasTheme.applyEdgeToEdge()` 中先确保 `w.getDecorView()` 初始化。
2. **Android 12+ 系统设置隐藏普通悬浮窗**：`com.android.settings` 声明了 `HIDE_NON_SYSTEM_OVERLAY_WINDOWS` 会屏蔽 `TYPE_APPLICATION_OVERLAY`；已在 `FloatingCapsuleController` 中对 `AccessibilityService` 上下文采用官方非 ROOT `TYPE_ACCESSIBILITY_OVERLAY`（同时继续严格校验 `SYSTEM_ALERT_WINDOW` 权限与撤销自动隐藏），确保在系统设置页也能稳定采集。
3. **长类名贴边防裁切与重连态保持**：为胶囊添加 `OnLayoutChangeListener` 在文本长度动态变化时自动贴右边距 `10dp`，并将 `captureSheetOpen` 提升为静态状态以避免无障碍重连时误显示胶囊。
