# ActivityAtlas 外部数据资产来源与许可证合规存档（SOURCES）

> **归档批次**：W1 外部成果资产首波整合入库  
> **拉取与导入日期**：`2026-11-28`（`importedAt: "2026-11-28T00:00:00Z"`）  
> **Schema 契约**：ActivityAtlas Schema v1.0（见 [skill/references/schema.md](../skill/references/schema.md)）  
> **合规原则**：严禁导入无显式开源协议或声明“仅供个人学习”的仓库（如 `AIsouler/GKD_subscription`、`Lin-arm/GKD_subscription`）；所有已导入条目均在 `provenance` 中写全 `{source_repo, license, collector, importedAt}`，并按许可证要求完整保留版权声明与署名。

---

## 一、首波导入来源明细总表

| # | 数据源 | 上游仓库 / 地址 | 许可证 | 拉取日期 | 转换产出条目数（包数） | 转换器 | 置信度分级 (`confidence`) | 备注 / 过滤策略 |
| :-: | :--- | :--- | :--- | :---: | :---: | :--- | :---: | :--- |
| **0** | **ActivityAtlas 内置种子** | `local:ActivityAtlas-seed`（含 KeyPilot 兼容种子） | **MIT** | 内置 | 11（5 包） | 手工精标 / `keypilot_sync.py` | `0.87–0.98`（T0/T1 已验活） | 最高优先级 `community` 语义基准 |
| **1a** | **GKD 订阅规则库（ganlinte）** | [github.com/ganlinte/GKD-subscription](https://github.com/ganlinte/GKD-subscription) (`dist/ganlin_gkd.json5`, v72) | **MIT** | 2026-11-28 | 63（32 包） | `tools/converters/gkd_to_jsonl.py` | `0.74`（含真机快照）/ `0.68`（无快照） | 过滤纯广告/弹窗/权限提示/评分/推广组，仅保留功能/业务页面真机观测 `activityIds` |
| **1b** | **GKD 订阅规则库（Adpro-Team）** | [github.com/Adpro-Team/GKD_subscription](https://github.com/Adpro-Team/GKD_subscription) (`dist/Adpro_gkd.json5`, v90) | **SATA-2.0** | 2026-11-28 | 211（127 包） | `tools/converters/gkd_to_jsonl.py` | `0.74`（含真机快照）/ `0.68`（无快照） | 过滤纯广告/弹窗/权限提示组；按 SATA 2.0 保留完整版权声明、项目 URL 与致谢署名；同组件与 `ganlinte` 合并去重 |
| **2a** | **中文 URL Scheme 合集（tofrankie）** | [github.com/tofrankie/url-scheme-collection](https://github.com/tofrankie/url-scheme-collection) (`README.md`) | **MIT** | 2026-11-28 | 247（24 包） | `tools/converters/url_scheme_to_jsonl.py` | `0.48`（未验活深链低分） | 自动剔除 iOS / macOS / 桌面端章节、`~~已失效~~` 条目与 iOS 专属前缀 |
| **2b** | **结构化 URL Scheme 合集（b1tzer）** | [github.com/b1tzer/url-schemes-collection](https://github.com/b1tzer/url-schemes-collection) (`android_schemes.json` + `app_schemes.json`) | **Apache-2.0** | 2026-11-28 | 82（31 包）<br>*(android: 24, app: 58)* | `tools/converters/url_scheme_to_jsonl.py` | `0.62`（`android.settings.*` Intent）/ `0.55`（系统 URI）/ `0.52`（App 深链） | 修正上游拼多多包名笔误（`com.xunmeng.pinduoduo`），过滤 iOS 专属 `iosamap://` |
| **3** | **AutoShare 官方 `.intent` 库** | [joaoapps.com/autoshare/intents/](https://joaoapps.com/autoshare/intents/) | **UNSPECIFIED-PUBLIC-SHARE** | 2026-11-28 | 30（13 包）<br>*(实拉 74/109 文件，跳过 39 条 Broadcast/Service)* | `tools/converters/autoshare_to_jsonl.py` | `0.62`（显式组件）/ `0.58`（隐式 Intent） | 仅抽取客观 Intent 字段（包名/类名/Action/Extra 键名与类型）并用自有模板重生成描述，不照搬上游散文；剩余 35 个文件因站点短时速率限制/SSL EOF 未拉取 |
| **4** | **DroidCall 数据集** | [huggingface.co/datasets/mllmTeam/DroidCall](https://huggingface.co/datasets/mllmTeam/DroidCall) (`annotated_api.jsonl` + `DroidCall_test.jsonl`) | **Apache-2.0** | 2026-11-28 | 35（2 包：`com.android.settings`, `android.system`） | `tools/converters/droidcall_to_jsonl.py` | `0.65`（标准 OS Intent 中分） | 展开 `open_settings` 为 14 个标准设置 Intent + 21 个系统通用 Intent；跳过 2 个非启动类数据查询函数 |
| **5** | **Open-AutoGLM 包名对照表** | [github.com/zai-org/Open-AutoGLM](https://github.com/zai-org/Open-AutoGLM) (`phone_agent/config/apps.py`) | **Apache-2.0** | 2026-11-28 | 168 映射对（86 唯一包名 → `data/packages_index.json`） | `tools/converters/merge_packages.py` | 索引元数据（不生成独立 Activity 条目） | 并入 `data/packages_index.json`（全库索引共 221 个包），并回填对应分片的 `app_names` |
| **6** | **Google Mobile Actions** | [huggingface.co/datasets/google/mobile-actions](https://huggingface.co/datasets/google/mobile-actions) (`dataset.jsonl`, 9,654 条轨迹) | **CC-BY-4.0** | 2026-11-28 | 5（2 包；全部与 seed / DroidCall 去重合并并扩充英文口语 `aliases`） | `tools/converters/mobile_actions_to_jsonl.py` | `0.65`（标准 OS Intent 中分） | 跳过 `turn_on_flashlight` / `turn_off_flashlight`（属 CameraManager 硬件 API，无标准 `am start` Intent） |

> **合并汇总**：转换前各源合计 **684** 条记录 → 经 `tools/converters/merge_packages.py` 跨源去重合并（共执行 **77** 次合并，保留 `aliases` 与 `app_names` 合集、`label` 优先级 `user > 带语义 community > 裸条目`）→ 最终入库 **607 条唯一记录**，覆盖 **169 个独立 Android 包**（`data/packages/*.jsonl`），`data/packages_index.json` 共索引 **221 个包**。

---

## 二、许可证合规声明与署名（Required Attributions）

### 1. GKD — MIT License (`ganlinte/GKD-subscription`)

```text
MIT License
Copyright (c) 2024 ganlinte
Project URL: https://github.com/ganlinte/GKD-subscription
```

- 已保留原始版权与许可声明；所有源自该仓库的条目均标注 `provenance.license = "MIT"` 与 `provenance.source_repo = "https://github.com/ganlinte/GKD-subscription"`。

### 2. GKD — Star And Thank Author License (SATA) Version 2.0 (`Adpro-Team/GKD_subscription`)

```text
The Star And Thank Author License (SATA), Version 2.0, April 2021
Copyright © 2024 Adpro (adpro_qwq@qq.com)
Project URL: https://github.com/Adpro-Team/GKD_subscription
```

- **特别致谢与合规履行**：衷心感谢 Adpro 及 Adpro-Team 社区维护并开源高质量国产 App GKD 规则库！本仓库严格保留上述 SATA 2.0 版权与项目 URL 声明，且所有源自或合并自该仓库的条目均在 `provenance.attribution` 中保留完整署名；使用本数据的开发者应依 SATA 2.0 条款为上游项目点 Star 并致谢作者。

### 3. URL Scheme Collections — MIT (`tofrankie`) & Apache-2.0 (`b1tzer`)

- **tofrankie/url-scheme-collection**：MIT License © Frankie (`https://github.com/tofrankie/url-scheme-collection`)。
- **b1tzer/url-schemes-collection**：Apache License 2.0 (`https://github.com/b1tzer/url-schemes-collection`)。

### 4. DroidCall & Open-AutoGLM — Apache License 2.0

- **mllmTeam/DroidCall** (`arXiv:2412.00402`, UbiquitousLearning / Peking University & BUPT)：Apache-2.0 (`https://huggingface.co/datasets/mllmTeam/DroidCall` / `https://github.com/UbiquitousLearning/DroidCall`)。
- **zai-org/Open-AutoGLM** (`APP_PACKAGES`)：Apache-2.0 (`https://github.com/zai-org/Open-AutoGLM`)。

### 5. Google Mobile Actions — CC-BY-4.0

- **google/mobile-actions**：Creative Commons Attribution 4.0 International (CC-BY-4.0), Google (`https://huggingface.co/datasets/google/mobile-actions`)。已按 CC-BY-4.0 保留出处署名并在合并记录的 `provenance.merged_sources` 与 `provenance.attribution` 中注明变更（映射为标准 Android `am start` Intent 并提取口语化别名）。

### 6. AutoShare Official Intents — UNSPECIFIED-PUBLIC-SHARE

- **AutoShare Intents** (`https://joaoapps.com/autoshare/intents/`)：上游网站公开共享 `.intent` JSON，但未声明明确 SPDX 协议。为规避文本版权风险，转换器 `tools/converters/autoshare_to_jsonl.py` **不复制上游散文描述**，仅提取客观 Android Intent 标识符（`package`、`class`、`action`、`mimetype`、`data` 与 extra 键名/类型）并用自有规范模板重新生成描述；面向商用发布前仍需经 Android 真机 `am start` 逐条复验。

### 7. 明确排除的资产（合规过滤）

- **`AIsouler/GKD_subscription`**、**`Lin-arm/GKD_subscription`**：无开源许可证且声明“仅供个人学习”，严格排除。
- **`vhesener/app-urls`**：实测上游仓库已 404，已剔除。
- **`UGrowAI/Mobile-Actions-Extended`**：含 `CC-BY-NC-4.0` 非商用条款，已排除。
