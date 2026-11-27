# ActivityAtlas 社区贡献与合并指南 (CONTRIBUTING)

欢迎向 ActivityAtlas 贡献经真机验证的 Android Activity / Intent / Deep Link 条目！

为确保多贡献者协作零冲突、杜绝敏感隐私泄露并保持运行索引体积精简，所有贡献统一遵循 **「本地采集 → 脱敏导出 → 分片 PR → CI 校验与确定性构建」** 流水线。

---

## 贡献全流程

```mermaid
flowchart LR
    U["1. 本地采集与验证<br/>KeyPilot / user_overrides.jsonl"] --> S["2. 脱敏导出<br/>keypilot_sync.py sanitize-pr"]
    S --> P["3. 写入分片真源<br/>data/packages/&lt;pkg&gt;.jsonl"]
    P --> PR["4. 提交 Pull Request"]
    PR --> CI["5. CI 自动化门禁<br/>Schema 校验 + Shell 安全审计 + 冒烟测试"]
    CI --> R["6. 合并 main &amp; Release<br/>确定性构建 atlas.sqlite + manifest.json"]
```

---

## 第一步：本地采集与验证（User Layer）

1. 通过 KeyPilot 或本机手动标注，将新发现的条目写入 `data/user_overrides.jsonl`（与社区只读索引物理隔离，立即生效）。
2. 若希望在提交前做本机验证，运行：
   ```bash
   python scripts/atlas_query.py search "<你的功能名>" --format text
   ```
3. **验证标准**：
   - **T0 金标（`confidence >= 0.90`）**：已在真机通过 `am start` 验证成功落地，且确认 `exported` 与 `requires_privilege` 准确无误。
   - **T2 外部转换候选（`confidence <= 0.60`）**：来自 GKD / URL Scheme / MobileViews 等自动化脚本导入、尚未逐条真机验活的条目，必须标注 `source: "dataset_mined"` 与 `preconditions: ["unverified_cold_start"]`，**禁止**伪造高置信度。

---

## 第二步：脱敏导出（强制要求）

在提交 PR 之前，**必须**清除任何个人隐私与账号参数样例（手机号、邮箱、订单号、Cookie/Token、真实姓名或私有 URL）：

```bash
python tools/converters/keypilot_sync.py sanitize-pr \
  --input data/user_overrides.jsonl \
  --output sanitized_overrides.jsonl
```

请人工复查导出结果：
- 参数化 URI 或 Extras 只允许使用泛化占位符（如 `{destination_name}`、`{keyword}`）与公共脱敏示例（如 `"北京南站"`）。
- `am_command_template` 严禁包含任何 Shell 注入元字符（`;`、`&&`、`||`、`|`、`` ` ``、`$()`）。

---

## 第三步：按包名分片写入真源

1. 将条目合并到对应的 `data/packages/<package>.jsonl` 文件中（例如微信条目仅写入 `data/packages/com.tencent.mm.jsonl`）。
2. 若引入全新包名，请同步在 `data/packages_index.json` 补充 `app_names`、`category` 与 `region`。
3. **规范化约束**：
   - 每行一条紧凑 JSON（Schema v1.0 见 [skill/references/schema.md](../skill/references/schema.md)）；
   - 同一文件内按 `id` 字典序升序排列；
   - `component` 统一使用 Android 规范简写 `<package>/.<SubClass>`；
   - 若数据来自第三方开源仓库，**必须**在 `provenance` 中填写 `upstream_repo` 与 `upstream_license`（严禁导入无开源许可证或标明禁止再分发的仓库，如 `AIsouler/GKD_subscription`）。
4. **不要提交编译产物**：`data/atlas.sqlite` 与 `data/manifest.json` 由 CI 自动构建，已在 `.gitignore` 中排除。

---

## 第四步：本地预检与提交 PR

提交 PR 前，请先在本地完整跑通构建与冒烟测试：

```bash
python build/atlas_build.py
python tests/test_smoke.py
```

PR 描述建议包含：
- 新增/修改的包名与条目数；
- 验证设备信息（Android 版本、目标 App 版本号、权限环境 `none` / `adb_or_shizuku` / `root`）；
- 若为外部资产批量导入，附上来源仓库链接与 SPDX 许可证说明。

---

## 第五步：CI 自动化门禁与冲突合并规则

合并到 `main` 分支前，CI 将自动执行以下检查：
1. **Schema v1.0 & 分片一致性校验**：`build/atlas_build.py` 校验必填字段、枚举合法性、`package == 文件名`、无重复 `id`。
2. **Shell 安全审计**：拦截包含危险元字符的 `am_command_template`。
3. **确定性构建验证**：连续两次执行 `atlas_build.py`，校验产物 `atlas.sqlite` 的 SHA-256 完全一致。
4. **语义合并策略**：
   - 同一 `id` 的多条验证记录合并 `verified_versions` 并集与 `aliases` 并集，累加 `verified_count`；
   - 同一 `component` 出现次要称呼差异时，优先收录进 `aliases[]` 而非覆盖主 `label`；
   - 合并后由 CI 自动构建发布新版 `atlas.sqlite` 与 `manifest.json`（含 `source_sha256` 与 `sqlite_sha256`）。
