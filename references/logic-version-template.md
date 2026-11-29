# logic_version 不可变变更留档模板（唯一模板）

当重要选择仍影响现行规则，或有须独立保存的审计、恢复及唯一依据时，用本模板记录在项目根
`logic_version/records/`。机器 ID 固定为 `VER-YYYYMMDD-NNN`；文件 slug 固定为
`logic_version-YYYYMMDD-NNN-<scope>`。由关联CHG追踪的未完成文件是草稿，尚未归档；完成清理并定稿后语义内容不可静默改写（INV-003：
唯一合法变更是受管理 hook 对 `after_commit` 占位符的一次性回填，RULE-013）。

本文件是决策记录字段名的**唯一权威来源**（RULE-009）：`scripts/create_ver.py`
从下方"快速模板"生成记录，`scripts/validate.py` 按同一字段名校验。曾存在的
`logic-version-git-template.md` 已并入本文件（2026-08-16，见 VER-20260816-005）。

**核心原则**：
- **代码变化交给 Git** - 不在此记录代码快照
- **文字说明记录修改** - 改了什么、必要理由、取舍与验证结果
- **现行规则归入 readme** - 本记录仅供留档；日常修改的历史读取边界见 RULE-003
- **通过 commit hash 关联** - 文档 ↔ 代码双向追溯
- **默认 compact** - 不复制旧 readme、源码、运行数据、逐轮全文或大附件；旧版本由 Git 历史承接

---

## 快速模板

需要独立留档的 `personal` 项目使用以下 compact 结构。普通执行按[晋升与关案](change-lifecycle.md#晋升与关案)收尾。
早建文件保持 `immutable: false`，创建后补关联 `change_id`、`proposal_revision` 和CHG中的同一 `version_slug`；关联的活跃CHG是草稿依据。清理事实齐备后设 `immutable: true` 并登记索引，才作为已归档记录。既有未标immutable的历史仍按已归档处理。
本块内不要嵌套 ``` 代码围栏：`scripts/create_ver.py` 以第一个独立的 ``` 行为块结束标记。

```markdown
# VER-YYYYMMDD-NNN: <变更标题>

## 记录控制

- version_id: VER-YYYYMMDD-NNN
- version_slug: logic_version-YYYYMMDD-NNN-<scope>
- status: effective
- immutable: false
- history_retention: compact
- date: YYYY-MM-DD
- change_id: none
- before_commit: <before-commit-hash>
- after_commit: _待填写_

## 为什么做这个决策？

**背景**：
<为什么需要这次修改？遇到了什么问题？用一段短摘要说明。>

**用户需求/反馈**：
<来自用户的具体诉求，引用原话或 issue>

**需求拆解（归档时从 CHG 原样搬入；无 CHG 的记录填 none）**：
- raw_request: <用户原始请求的稳定引用或一句忠实转述>
- decomposition: <拆解出的功能点/工作项>
- fit_analysis: <复用/替代/新增哪个 INT-*，插入哪条 FLOW-* 的哪一步，是否触碰 UXI-*>

## 决策过程

**方案 A**：<描述>（优点 / 缺点 / 复杂度：低-中-高；只保留影响决策的摘要）

**方案 B**：<描述>（优点 / 缺点 / 复杂度：低-中-高）

**选中方案与原因**：
<为什么选这个方案？权衡了什么？>

## 修订记录

<从 CHG 搬入已精简的修订表，合并任务保留merged_from及来源/原修订事实；保留轮次、日期、方案版本、原因与修改、涉及文件、结果/验证；无 CHG 填不适用，旧案缺记录如实说明，不补造。>

## 影响范围

**修改的文件/模块**：
- `path/to/file1.py` - 修改了什么

**破坏性变更**：是/否（如是，说明向后兼容策略）

## 验证方式

<如何验证这次修改成功？测试命令与结果。
代码差异用 git 查看：git show <commit>；git log --follow -- <file-path>>

## 回滚方式

<如何撤销：git revert <commit>，或说明配置回退步骤与回滚风险>

## 经验与教训

<可复用的原则与注意事项；没有填 none>

## 关联

- current_logic: logic_readme.md#RULE-XXX
- proposal_id: none
- code/tests: <相关文件>
```

---

## 使用指南

### 1. 创建决策记录

```bash
# 推荐：用 CLI 自动取号并按模板生成
recall new "添加暗色模式支持" "add-dark-mode"
# 从其他目录明确选目标（项目根须已存在logic_readme.md）
recall new "添加暗色模式支持" "add-dark-mode" --project /path/to/project

# 生成 logic_version/records/logic_version-20260808-001-add-dark-mode.md
```

### 2. 实施、验证与定稿

先按[晋升与关案](change-lifecycle.md#晋升与关案)更新现行制度、执行清理并把真实结果写入草稿；定稿VER与索引后删除已结束任务正文并核实退出。
提交时在 commit message 中引用决策记录（`Ref: logic_version/records/<filename>.md`）。
提交后无需手动操作：post-commit hook 解析 Ref 行（或同一提交内的规范命名记录），
把 `- after_commit: _待填写_` 占位符自动回填为提交哈希（RULE-013）。
`before_commit` 由 `recall new` 在创建时填入当时的 HEAD。

### 3. 归档议案

归档语义见 RULE-014/025/027（需求、修订过程与落选方案保全）；操作步骤见
[晋升与关案](change-lifecycle.md#晋升与关案)。

---

定稿后的 `after_commit: none` 保留交付时的事实。日常查证可从已有提交的 `Ref:`、改动内容与测试核对关联，详细步骤及独立勘误适用条件见[Git 追溯](git-sync.md#先交付后提交的追加追溯)。

## 字段说明（最小集）

### 必填字段

| 字段 | 说明 | 示例 |
|------|------|------|
| version_id | VER-YYYYMMDD-NNN 格式 | VER-20260808-001 |
| date | 归档日期 | 2026-08-08 |
| status | effective/rejected/cancelled/rolled-back/correction | effective |
| before_commit | 变更前基线 commit（recall new 自动填入） | b8db894 |
| after_commit | 实施提交的 hash（hook 自动回填 `_待填写_` 占位符） | beb24d6 |
| ## 为什么做这个决策？ | 为什么要改 | 用户反馈... |
| raw_request / decomposition / fit_analysis | 需求拆解三字段；有 CHG（change_id != none）时必须在归档时从 CHG 原样搬入，无 CHG 填 none | 见 logic-change-template.md |
| ## 影响范围 | 改了什么文件/功能 | 修改了样式系统 |
| ## 验证方式 | 如何验证修改成功 | 测试命令与结果 |
| ## 回滚方式 | 如何撤销 | git revert ... |

非生效状态（rejected/cancelled/rolled-back）的记录登记进 `logic_version/index.md`
即可，不进 `logic_readme.md` 的有效决策索引（validate 会对反向登记告警）。生效记录
登记 index.md 后，由相关规则行的"决策记录"列链接；宪法索引只滚动保留最近 3 条（RULE-002）。

### 可选字段

| 字段 | 说明 | 何时使用 |
|------|------|----------|
| change_id | 原始议案 ID | 高风险修改 |
| 决策过程 | 考虑了哪些方案，为什么选这个 | 有多个候选方案时 |
| 破坏性变更 | 是否不兼容 | API/数据结构变化 |
| 迁移步骤 | 如何升级 | 需要用户操作时 |
| 经验与教训 | 可复用的知识 | 有通用价值时 |

---

## 扩展 schema（collaborative/compliance 模式）

团队协作或正式审计场景在快速模板之上追加以下字段（分层见
[字段词汇分层](field-vocabulary.md)、[治理模式](governance-modes.md)）。

~~~markdown
# VER-YYYYMMDD-NNN: <变更标题>

## 记录控制

- version_id: VER-YYYYMMDD-NNN
- version_slug: logic_version-YYYYMMDD-NNN-<scope>
- status: effective | rejected | cancelled | rolled-back | correction
- immutable: true
- governance_mode: personal | collaborative
- governance_ref: <从根现行文档复制的 Git/PR/CI/审批/外部存档稳定引用>
- governance_evidence: <关闭时核验的控制证据；例如 pr:<ref>;ci:<run>;branch-protection:<ref>;approval:<ref>>
- governance_verification: verified | recorded | unavailable | not-applicable
- governance_verified_at: YYYY-MM-DD | none
- date: YYYY-MM-DD
- scope: <路径、契约、Schema 或用户行为；跨模块列全部 scope_path>
- affected_scopes: <全部 module_id/scope_path>
- authority_surfaces: <关闭时的精确 RULE/API/DB/FLAG/行为 ID>
- based_on: <关闭前重新核对的 policy + code/tree/release/snapshot 基线>
- changed_layers: <runtime-code/runtime-config/runtime-data/preprocess/test-fixture/generated/dependency/external>
- change_id: <CHG-ID 或 none>
- topic_id: <原 TOPIC-ID 或 none>
- topic_shared_context: <关闭时主题共享背景快照；topic_id=none 填 none>
- topic_shared_constraints: <主题共享约束快照；topic_id=none 填 none>
- topic_discussion_refs: <主题讨论来源稳定引用；topic_id=none 填 none>
- topic_final_conclusion: <主题关闭时最终结论；topic_id=none 填 none>
- changed_by: <最终实际修改人或代理；change_id 非 none 时必填>
- recall_route: simple | medium | high | none
- history_retention: compact | full（personal 默认 compact；full 需明确审计/恢复用途）
- runtime_state: <关闭时实际 not-implemented/implemented-unmerged/merged-not-deployed/deployed-guarded/deployed-active>
- runtime_environments: <关闭时实际环境；没有填 none>
- feature_flag: <关闭时开关状态；没有填 none>
- proposal_commit_or_blob: <包含最终议案正文的 Git commit/blob/issue 定位；change_id 非 none 时必填，无议案填 none>
- proposal_revision: <关闭时最终正整数版本；change_id 为 none 时填 none>
- decision_record: required | not-required
- decision_state: confirmed | not-confirmed | not-required
- confirmed_proposal_revision: <已确认版本或 none>
- decision_confirmed_by: none | <用户/角色/稳定代号>
- decision_ref: none | <user-confirmed:YYYY-MM-DD/issue/会议/外部决定引用>
- decision_confirmed_at: YYYY-MM-DD | none
- semantic_review_state: passed | failed | not-applicable
- semantic_reviewed_by: none | self | <实际审查人/代理>
- semantic_review_ref: none | <PR/commit/review/测试与运行证据引用>
- semantic_reviewed_at: YYYY-MM-DD | none
- before_commit: <提交/发布/校验值或 none>
- after_commit: <包含最终代码/现行制度的结果提交、PR merge、发布物或树校验值；不要求引用包含本记录自身的提交>
- supersedes: <VER/ADR/RULE ID 或 none>
- corrects: <被本记录纠正的 VER ID；非勘误填 none>

## 来源与意图提炼

- intent_source_refs: <从最终 CHG 复制的稳定来源引用；保留引用，不复制原始聊天或完整提示词>
- intent_digest: <从最终 CHG 复制的目标与成功状态提炼>
- intent_non_goals: <从最终 CHG 复制；没有明确时填 not-specified>
- intent_constraints: <从最终 CHG 复制；没有明确时填 not-specified>
- intent_acceptance: <从最终 CHG 复制；没有明确时填 not-specified>
- intent_status: confirmed | source-derived | inferred | mixed
- intent_distilled_by: <从最终 CHG 复制的责任信息>
- intent_distilled_at: YYYY-MM-DD
- intent_traceability: <INT-YYYYMMDD-NNN -> RULE-... -> test:<path#anchor> -> VER-YYYYMMDD-NNN；多个链用 ; 分隔>

## 决策确认与最终议案

- final_proposal_snapshot: embedded
- snapshot_source: <原 CHG-ID、proposal_revision 和最终正文定位；不能只链接已经移除的活跃议案>
- decision_confirmation: <确认了什么选项、哪个版本；未确认或不需要时说明原因>
- current_behavior: <关闭前真实行为、入口/数据流与证据>
- proposed_rule: <最终拟议并实际生效、拒绝或取消的规则>
- selected_option: <选中的 A/B/C 或拒绝/取消结论>
- alternatives_and_tradeoffs: <每个未选方案的收益、坏处、复杂度和未采用原因>
- decision_why: <可审计的必要理由，不写隐藏思维链>
- promoted_rule_ids: <本次写入/替代的 RULE-ID；没有填 none>
- scope_and_consumers: <跨模块范围、生产者、真实消费者、环境和证据>
- compatibility_and_exit: <旧状态证据、迁移/适配/开关策略、唯一权威源和退出条件>
- acceptance_and_rollback: <验收、测试、运行观察和回滚路径>

## 修订记录

<从同一 CHG 搬入修订表，沿用快速模板要求；合并任务保全merged_from及来源/原修订事实；只记录简短事实和决策变化，不附逐轮全文或失效临时路径。>

## 变更摘要

- before: <结束前的规则或行为>
- after: <结束后的实际规则或行为；被拒绝/取消时填 unchanged>
- why: <必要且可审计的原因摘要>
- result: <生效、拒绝、取消或回滚的结论>

## 影响与消费者

| impact_surface/artifact_layer | 生产者 | 消费者 | 环境 | 最终影响 | 证据 |
|---|---|---|---|---|---|
| backend/runtime-code | ... | ... | local/staging/prod | ... | ... |

## 兼容、迁移与回滚

- compatibility: ...
- migration: ...
- runtime_data_evidence: <前后 schema/计数/校验/重建结果或 none>
- backup_reference: <外部备份标识；compact 默认 none，不把大附件放入 Recall>
- rollback: ...
- rollback_or_restore_verified: yes | no | not-applicable + 证据
- temporary_structure_removed: yes | no | not-applicable
- logic_temp_cleanup: <删除 working 临时目录的路径、日期和结果，并注明台账处置件数（keep/delete）；没有填 none>
- remaining_deprecation_end: <仍有过渡规则时填写>

## 测试与审核

| test_level | case/command | baseline | post-change | result | evidence | reviewer/date |
|---|---|---|---|---|---|---|
| unit | ... | ... | ... | pass/fail/not-run:<reason> | ... | ... |

每行只填一个 `test_level`：unit、component、contract、integration、e2e、migration 或 runtime；多级验证拆成多行。

- semantic_review_conclusion: <代码、调用方、Schema、测试结果和运行证据的审查结论>
- runtime_observation: <部署或观察证据；不适用填 none>
- known_gaps: <未覆盖项和风险>

## 决策结论与经验

- selected_or_rejected_reason: <一段简短结论；详细权衡已在最终议案快照中保留>
- reusable_principle: <有价值时填写，必须带适用边界；否则 none>

## 关联

- current_logic: <根 logic_readme.md 的 RULE-ID/章节；关键规则必须直接链接本记录或关联 ADR>
- proposal_id: <原 CHG-ID 或 none>
- former_proposal_path: <议案生效前所在 logic_change.md；正文关闭后会被移除>
- immutable_record: <本文件自身的 version_id；ADR 只在需要长期独立约束时填写>
- decision_record_path: <logic_version/records/logic_version-...md>
- related_adr: <logic_version/decisions/ADR 路径或 none>
- code/tests: ...
- issue/commit/release: ...
~~~

## 维护规则

- 同一长期决策及必要的修订、验证归入同一记录。例行执行和反复验收的结果由现有任务或交付入口承接。
- `decision_record: required` 时，`decision_state: confirmed` 必须绑定 `proposal_revision`，并且代码语义审查必须 `passed`；未实施即拒绝/取消时可以标记 `not-confirmed` 或 `not-applicable`，但要在最终议案快照说明原因。
- `decision_record: required` 时，`intent_source_refs`、`intent_digest`、`intent_status`、`intent_distilled_by` 和 `intent_distilled_at` 必须可审计；`inferred` 或 `mixed` 不可写成用户已确认的要求。
- `governance_mode: personal` 允许 `semantic_reviewed_by: self`，按实际治理来源和已有验证注明可核事实。`collaborative` 的有效高风险记录保留非实施者的语义审查以及执行级 PR/CI/审批依据。
- `topic_id` 非 none 时，四个 `topic_*` 字段必须完整保存主题共享背景、约束、讨论来源和最终结论，不能只留下 TOPIC-ID。
- `intent_traceability` 使用稳定的 `INT -> RULE -> test -> VER` 四段链；它是复杂变更的追踪索引，不保存原始提示词或隐藏推理。
- `recall_route` 保留本次采用的分析深度。高风险记录应列出全部 `promoted_rule_ids`，使后续从现行规则可以反向找到本记录；普通局部改动可填 `none`。
- 有证据的重要事实更正或明确的独立审计要求可用 `status: correction`，由 `corrects` 指向定稿原件。追溯时保留所需的原件和更正。
- 这是 compact 变更留档，现行规则由所属 readme 完整表达；默认不保存旧源码、旧 README、运行数据或大附件副本。旧版本交给 Git；只有明确审计/恢复用途的 full 记录才进入根 `logic_version/backups/`，并写清退出条件。

## 已归档记录的格式补充

旧记录缺后来新增的标准章节或字段时，保留真实缺口。已有材料足以支持的新事实需要独立勘误，或明确的审计要求补充旧档时，可另建 `status: correction`、`immutable: true` 的记录，用 `corrects` 标识原件，并用 `corrected_record_sha256` 绑定原件字节。在单个 `recall-schema-supplement` 围栏中写有来源的补充内容。校验器核对勘误自身、唯一目标和原件指纹后，才将这些内容用于原件的格式检查。
