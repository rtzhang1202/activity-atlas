# ActivityAtlas

Android `Activity / Intent / Deep Link → 语义功能` 开放知识库，采用 **「按包分片 JSONL 真源 + 确定性 SQLite(FTS5) 运行索引 + Agent Skill 渐进式披露」** 架构，服务于手机端 GUI Agent Harness（Hermes / Mobilerun / ClosePaw）及 KeyPilot 生态。

- 详细架构说明与快速开始：[docs/README.md](docs/README.md)
- 社区贡献与 PR/CI 合并流程：[docs/CONTRIBUTING.md](docs/CONTRIBUTING.md)
- Hermes / Agent Skill 入口：[skill/SKILL.md](skill/SKILL.md)
- Schema v1.0 契约参考：[skill/references/schema.md](skill/references/schema.md)

## Quick Start

```bash
python build/atlas_build.py
python scripts/atlas_query.py search "扫一扫" --limit 3
python tests/test_smoke.py
```
