# ActivityAtlas

**ActivityAtlas** 是一个面向移动端 GUI Agent Harness（Hermes / Mobilerun / OpenClaw / ClosePaw）与 Android 自动化工具（KeyPilot）的 **Android Activity / Intent / Deep Link 语义知识库**。

通过把「自然语言功能意图（如“微信扫一扫”“支付宝付款码”“高德路线规划”）」映射为一步直达的 `am start` 命令与权限契约，让手机端 Agent 绕过多步视觉点击，显著降低延迟与 Token 消耗。

---

## 架构总览（双层分离架构 × Agent Skill 渐进式披露）

> 架构选型定案详见 [research/01-数据库形态调研.md](../research/01-数据库形态调研.md)。

```mermaid
flowchart LR
    subgraph Source["真源层 (Git 协作 · 按包分片)"]
        A["data/packages/&lt;pkg&gt;.jsonl<br/>Schema v1.0 · 按 id 排序"]
        B["data/packages_index.json<br/>包名 ↔ 应用名索引"]
        C["data/community_labels.json<br/>KeyPilot 兼容种子"]
    end

    subgraph Build["确定性构建管线 (build/atlas_build.py)"]
        D["Schema & Shell 安全校验<br/>中文预分词 (词元+2-gram+拼音首字母)"]
    end

    subgraph Runtime["运行层 (Skill / 端侧只读查询)"]
        E["skill/SKILL.md<br/>渐进式披露入口"]
        F["data/atlas.sqlite<br/>只读 SQLite + FTS5 (unicode61)"]
        G["data/user_overrides.jsonl<br/>本地最高优先级覆盖层"]
        H["scripts/atlas_query.py<br/>Top-3 紧凑 JSON (~220 tokens)"]
    end

    A --> D
    B --> D
    D --> F
    E -.指导按需调用.-> H
    F --> H
    G --> H
```

### 核心设计原则
1. **Git 真源与运行索引解耦**：Git 仅维护按包名分片的纯文本 `data/packages/<package>.jsonl`（行级 Diff 极简、无二进制合并冲突）；运行期由 `build/atlas_build.py` 确定性编译为单文件只读 `data/atlas.sqlite`（同输入同 SHA-256）。
2. **零外部依赖运行**：构建、查询与冒烟测试均仅依赖 Python 3.10+ 标准库（`sqlite3` + FTS5）；通过构建期中文预分词（领域词元 + CJK 2-gram + GBK 拼音首字母 + camelCase 切分）+ 原生 `unicode61`，无需任何外部 C 分词扩展。
3. **三层优先级覆盖**：`data/user_overrides.jsonl`（用户/KeyPilot 本机标注，`source="user"`）**>** 编译索引 `data/atlas.sqlite`（`source="community"` / `agent_explored` / `dataset_mined`）。
4. **原生兼容 KeyPilot**：双向兼容 KeyPilot `{component: {label, source, updatedAt}}` 格式，自动归一化 `pkg/.Cls` 与 `pkg/pkg.Cls`。

---

## 目录结构

```text
ActivityAtlas/
├── build/
│   └── atlas_build.py          # JSONL -> 确定性 SQLite + FTS5 构建器
├── collector/                  # AtlasCollector 零 ROOT Android 悬浮采集器
│   ├── app/                    # 纯 SDK Java 源码（AccessibilityService + 悬浮胶囊）
│   ├── build.sh                # 确定性纯 SDK 构建脚本
│   ├── release/                # 预编译签名 APK 及 SHA-256
│   └── verify/                 # 真机端到端验证报告与代表性截图
├── data/
│   ├── SOURCES.md              # 外部数据来源与许可证合规存档
│   ├── packages/<pkg>.jsonl    # 按包名分片的 Git 真源（Schema v1.0，169 包 / 607 条）
│   ├── packages_index.json     # 应用名 ↔ 包名总表（221 包）
│   ├── community_labels.json   # KeyPilot keypilot.labels.v1 种子名单
│   └── user_overrides.jsonl    # 本机覆盖层（高优先级）
├── scripts/
│   └── atlas_query.py          # 零依赖 CLI 查询入口（search/list/get/feedback）
├── skill/
│   ├── SKILL.md                # Hermes / Agent Skills 渐进式披露入口
│   └── references/schema.md    # Schema v1.0 与权限/参数参考文档
├── tools/converters/           # 外部数据资产转换器与采集导入工具（均带 provenance 标注）
│   ├── gkd_to_jsonl.py         # [可运行] GKD JSON5 -> JSONL (MIT / SATA 2.0)
│   ├── url_scheme_to_jsonl.py  # [可运行] URL Scheme MD/JSON -> JSONL (MIT / Apache-2.0)
│   ├── autoshare_to_jsonl.py   # [可运行] AutoShare .intent JSON 转换器
│   ├── droidcall_to_jsonl.py   # [可运行] DroidCall Apache-2.0 转换器
│   ├── mobile_actions_to_jsonl.py # [可运行] Google Mobile Actions CC-BY-4.0 转换器
│   ├── mobileviews_to_jsonl.py # [骨架] MobileViews MIT 转换器
│   ├── merge_packages.py       # [可运行] 跨源去重合并与包名索引回填
│   ├── collector_import.py     # [可运行] AtlasCollector 导出 JSONL 导入器
│   ├── keypilot_sync.py        # [可运行] KeyPilot 双向同步与 PR 脱敏
│   └── samples/                # 离线转换器测试样例
├── tests/
│   ├── test_smoke.py           # 纯标准库端到端构建+查询+转换器冒烟测试
│   └── test_collector_import.py # AtlasCollector 导入合并与安全校验测试
├── docs/
│   ├── README.md               # 本项目架构说明
│   ├── CONTRIBUTING.md         # 社区贡献与 CI 合并流程
│   └── EXPORT-FORMAT.md        # AtlasCollector 导出 JSONL 契约规范
└── research/                   # 01–05 前期调研报告
```

---

## 快速开始

### 1. 构建只读 SQLite + FTS5 索引
```bash
python build/atlas_build.py
```
产出 `data/atlas.sqlite` 与 `data/manifest.json`（均在 `.gitignore` 中，不作为 Git 真源提交）。

### 2. 查询示例（CLI）
```bash
# 语义模糊查（支持中文短词、2-gram、拼音首字母、英文别名）
python scripts/atlas_query.py search "扫一扫" --limit 3
python scripts/atlas_query.py search "扫一扫" --format text
python scripts/atlas_query.py search "sys" --pkg com.tencent.mm

# 按包名列活动
python scripts/atlas_query.py list
python scripts/atlas_query.py list --pkg com.tencent.mm --compact

# 按组件精确反查（自动归一化 pkg/.Cls 与 pkg/pkg.Cls）
python scripts/atlas_query.py get "com.tencent.mm/.plugin.scanner.ui.BaseScanUI"
```

### 3. 运行离线冒烟测试
```bash
python tests/test_smoke.py
```

### 4. 转换外部开源数据样例
```bash
# GKD 订阅 JSON5 -> 分片 JSONL
python tools/converters/gkd_to_jsonl.py \
  --input tools/converters/samples/gkd_sample.json5 \
  --output-dir tmp_out/gkd

# URL Scheme Markdown -> 分片 JSONL
python tools/converters/url_scheme_to_jsonl.py \
  --input tools/converters/samples/url_schemes_sample.md \
  --output-dir tmp_out/schemes
```

---

## 下一步路线图与 6 大自研攻关点

结合 [research/02-采集方案调研.md](../research/02-采集方案调研.md) 第六节，v0.1 骨架之后的重点自研空白包括：
1. **Gap 1**：单 Activity 多页面容器（WebView/Fragment/Flutter）的参数发现与 `#variant` 变体建模（Xposed `execStartActivity` 抓包泛化）。
2. **Gap 2**：无参试开启“假成功 / 静默失效 / 破坏性操作”自动判别探针状态机（Probe Verifier）。
3. **Gap 3**：KeyPilot 移动端“10 秒悬浮确认闭环” UX（静态预过滤 + 悬浮胶囊 + AI 3 候选点选）。
4. **Gap 4**：国产超级 App 的高强度混淆、热更新与反爬/风控对抗策略。
5. **Gap 5**：中文移动端功能语义归一化与口语别名扩展体系（Taxonomy + 规范名收敛）。
6. **Gap 6**：基于 Manifest Diff 的跨 App 版本漂移检测与增量自愈管线。
