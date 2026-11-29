# Logic Version Index

## 索引控制

- history_format: 2
- history_root: logic_version/
- root_only: true
- allowed_children: records, index.md, working, decisions, backups, pending_cleanup
- last_updated: 2026-11-29
- owner: self

## 关于逻辑回档

本目录保存**当前 compact 修改事实与必要理由**；现行规则见所属 `logic_readme.md`，日常修改不加载此处历史。低于当前保留边界的旧记录从工作集移除，由 Git 历史承接：

**✅ 保存（轻量）：**
- 修改了什么及验证结果？
- 为什么做这个决策？
- 考虑过哪些方案（A/B/C）？
- 为什么选择当前方案？
- 影响了哪些消费者？
- 如何验证和回滚？

**❌ 不保存（避免膨胀）：**
- 完整代码快照
- 逐行代码 diff
- 详细实现细节
- 原始对话记录
- 思维推理过程

**目的**：保全当前决策事实，在明确要求查阅历史时提供短入口；不复制旧文档或大附件。

---

## 不可变决策记录

| version_id | version_slug | date | status | affected_scopes | linked_rule_ids | confirmed_revision | summary | path |
|---|---|---|---|---|---|---|---|---|
| VER-20261129-003 | logic_version-20261129-003-cleanup-retry | 2026-11-29 | effective | ., logic_domains/task-workflow, logic_domains/toolchain | RULE-015, RULE-020, RULE-025 | 1 | 删除受阻时列出具体路径，保全交付依据与勘误关系，恢复权限后可按原命令重试 | [记录](records/logic_version-20261129-003-cleanup-retry.md) |
| VER-20261129-002 | logic_version-20261129-002-decision-retention | 2026-11-29 | effective | ., logic_domains/document-governance, logic_domains/task-workflow, logic_domains/toolchain, logic_domains/git-pipeline | RULE-001, RULE-002, RULE-003, RULE-004, RULE-013, RULE-014, RULE-015, RULE-025, RULE-030 | 1 | 按持续用途建档，验证退役实现和测试，按真实引用与 Git 恢复情况精简历史 | [记录](records/logic_version-20261129-002-decision-retention.md) |
| VER-20261129-001 | logic_version-20261129-001-feature-test-exit | 2026-11-29 | effective | ., logic_domains/document-governance, logic_domains/task-workflow | RULE-030 | 1 | 写功能时记录退出判断，测试说明分别交代完成依据和材料去向 | [记录](records/logic_version-20261129-001-feature-test-exit.md) |
| VER-20261105-002 | logic_version-20261105-002-history-retention | 2026-11-05 | effective | ., logic_domains/document-governance, logic_domains/task-workflow, logic_domains/toolchain | RULE-002, RULE-003, RULE-015, RULE-022, RULE-025 | none | compact history keeps current rules and the newest decision entry; older records remain in Git history | [记录](records/logic_version-20261105-002-history-retention.md) |
| VER-20261105-001 | logic_version-20261105-001-material-minimization | 2026-11-05 | effective | ., logic_domains/task-workflow, logic_domains/document-governance, logic_domains/toolchain | RULE-020, RULE-022, RULE-025 | 1 | 读取与生成前判断必要性、已完成部分独立退出及只读保留范围提示 | [记录](records/logic_version-20261105-001-material-minimization.md) |
| VER-20261027-007 | logic_version-20261027-007-workflow-authorization-closure | 2026-10-27 | effective | ., logic_domains/task-workflow, logic_domains/git-pipeline | RULE-020, RULE-025 | 1 | 授权运行流程与任务正文、产物实际退出 | [记录](records/logic_version-20261027-007-workflow-authorization-closure.md) |
| VER-20261027-005 | logic_version-20261027-005-cleanup-commit-link | 2026-10-27 | correction | . | RULE-013 | none | 追加本地材料整理的真实提交关联，仅发布Recall正式文档 | [记录](records/logic_version-20261027-005-cleanup-commit-link.md) |
| VER-20261027-004 | logic_version-20261027-004-local-materials-cleanup | 2026-10-27 | correction | . | RULE-020, RULE-025 | 1 | 18份本地材料按3/7/8处置，追加证据位置，CLI66项通过 | [记录](records/logic_version-20261027-004-local-materials-cleanup.md) |
| VER-20261027-001 | logic_version-20261027-001-public-docs-clarity | 2026-10-27 | effective | . | RULE-019 | 1 | 公开文档以用途和上手为先，校正贡献指引，合并安全提醒并保留事实边界 | [记录](records/logic_version-20261027-001-public-docs-clarity.md) |
| VER-20261026-002 | logic_version-20261026-002-root-domain-slim | 2026-10-26 | effective | ., logic_domains/document-governance, logic_domains/task-workflow | RULE-016, RULE-018, RULE-020, RULE-022, RULE-025, RULE-026, RULE-027, RULE-029 | 1 | 七条完整规则下放，根必读成本减少约36%，规则唯一且按需路由 | [记录](records/logic_version-20261026-002-root-domain-slim.md) |
| VER-20261026-001 | logic_version-20261026-001-current-policy-archive-boundary | 2026-10-26 | effective | . | RULE-002, RULE-003, RULE-027 | 1 | 现行规则独立完整、历史仅留档；保留增量修改并及时更新任务进度 | [记录](records/logic_version-20261026-001-current-policy-archive-boundary.md) |
| VER-20261013-001 | logic_version-20261013-001-reliable-context | 2026-10-13 | effective | ., logic_domains/toolchain, logic_domains/git-pipeline | RULE-008, RULE-013, RULE-015, RULE-021, RULE-022, RULE-023, RULE-024, RULE-025 | 1 | 共享草稿口径、追加追溯、流程与阅读成本、Git诊断及Windows持续验证 | [记录](records/logic_version-20261013-001-reliable-context.md) |
| VER-20261013-002 | logic_version-20261013-002-worklog-schema-validation | 2026-10-13 | effective | ., logic_domains/toolchain | RULE-015, RULE-022 | none | 工作台账与历史格式追加校验，保留来源 SHA 与验证边界 | [记录](records/logic_version-20261013-002-worklog-schema-validation.md) |
| VER-20261012-002 | logic_version-20261012-002-six-improvements | 2026-10-12 | effective | ., logic_domains/toolchain, references/ | RULE-021, RULE-022, RULE-023, RULE-025 | 1 | 定位防误写、个人模板、阅读成本、收尾顺序、根文件路由和可运行实例一致 | [记录](records/logic_version-20261012-002-six-improvements.md) |
| VER-20260907-003 | logic_version-20260907-003-task-context | 2026-09-07 | effective | ., logic_domains/toolchain | RULE-014, RULE-018, RULE-022, RULE-027, RULE-028 | 1 | 任务上下文优先、下一步视图与派生公报 | [记录](records/logic_version-20260907-003-task-context.md) |
| VER-20260907-002 | logic_version-20260907-002-html-explainers | 2026-09-07 | effective | . | RULE-026 | 1 | 解释文档统一交付 explainers HTML | [记录](records/logic_version-20260907-002-html-explainers.md) |
| VER-20260808-001 | logic_version-20260808-001-recall-restructure | 2026-08-08 | closed | . | RULE-001, RULE-002, RULE-003, RULE-004 | 1 | Recall 系统结构重组：修复账本完整性、平行真源、反膨胀无强制点、状态机空洞 | [logic_version-20260808-001-recall-restructure.md](records/logic_version-20260808-001-recall-restructure.md) |
| VER-20260808-002 | logic_version-20260808-002-toolchain-hardening | 2026-08-08 | effective | ., scripts/, references/, logic_version/ | RULE-005, RULE-006, RULE-007, RULE-008, RULE-009 | 1 | 工具链与自审一致性加固：批处理错行、仓库误判、shell 注入、schema 漂移导致的静默失效、夹具污染审计 | [logic_version-20260808-002-toolchain-hardening.md](records/logic_version-20260808-002-toolchain-hardening.md) |
| VER-20260811-001 | logic_version-20260811-001-git-auto-sync | 2026-08-11 | effective | ., scripts/, tests/, references/ | RULE-010, RULE-011 | none | Git 自动同步：初始化默认配置、提交后 hook、显式脏工作区提交与手动 sync | [logic_version-20260811-001-git-auto-sync.md](records/logic_version-20260811-001-git-auto-sync.md) |
| VER-20260811-002 | logic_version-20260811-002-cli-interface-repair | 2026-08-11 | effective | ., scripts/, tests/, references/ | RULE-011, RULE-012 | none | CLI 胶水层接口修复：recall new 断裂、记录命名统一（RULE-012）、CHG 冲突检测失灵、脏工作区不阻断已提交历史同步 | [logic_version-20260811-002-cli-interface-repair.md](records/logic_version-20260811-002-cli-interface-repair.md) |
| VER-20260811-003 | logic_version-20260811-003-auto-save-sync | 2026-08-11 | effective | ., scripts/, tests/ | RULE-011, RULE-013 | none | 默认自动保存上传（recall.autoCommit，--manual 切手动）与决策记录 after_commit 自动回填、hook 递归防护 | [logic_version-20260811-003-auto-save-sync.md](records/logic_version-20260811-003-auto-save-sync.md) |
| VER-20260816-002 | logic_version-20260816-002-traceability-repair | 2026-08-16 | effective | ., references/, scripts/, tests/ | RULE-011, RULE-013, RULE-014, RULE-015 | none | 追溯链断裂修复：recall new 回填链路、自动保存文件清单与回填双通道、INT 编号统一、validate 三处对账与漂移哨兵 | [logic_version-20260816-002-traceability-repair.md](records/logic_version-20260816-002-traceability-repair.md) |
| VER-20260816-003 | logic_version-20260816-003-semantic-link | 2026-08-16 | effective | ., references/, scripts/, tests/ | RULE-014, RULE-015, RULE-016 | none | 需求↔架构语义链路补全：模块化项目接入流程、需求三字段归档搬入 VER、INT 代码锚点与 query intent 反向查询 | [logic_version-20260816-003-semantic-link.md](records/logic_version-20260816-003-semantic-link.md) |
| VER-20260816-004 | logic_version-20260816-004-handoff-hierarchy | 2026-08-16 | effective | ., references/, scripts/, tests/ | RULE-014, RULE-017, RULE-018 | none | 会话默认延续原则、层级化子 logic 文档（readme-only 登记拆分）与舍弃方案归档 | [logic_version-20260816-004-handoff-hierarchy.md](records/logic_version-20260816-004-handoff-hierarchy.md) |
| VER-20260831-002 | logic_version-20260831-002-arch-simplify | 2026-08-31 | effective | CLAUDE.md, SKILL.md, references/, scripts/, logic_change.md | RULE-008, RULE-014, RULE-019 | none | 自身 CLAUDE.md 裁剪为短路由、意图层维护深度按治理模式分档（personal 轻量档）、create_ver 编码防护对齐；Git 表面收缩与已确认规则冲突，立案 CHG-20260831-002 待决 | [logic_version-20260831-002-arch-simplify.md](records/logic_version-20260831-002-arch-simplify.md) |
| VER-20260904-004 | logic_version-20260904-004-audit-link-ledger-compat | 2026-09-04 | effective | logic_domains/toolchain, references/, scripts/, tests/ | RULE-021 | 1 | 审计器兼容消费项目写法：链接可达性剔除围栏与行内代码、空账本 active_changes 接受 0（与 none 同义）、领域坏链条目带 broken-link 前缀、logic-change/brief 模板状态枚举补 promoting、CI docs_impact 提示与 labeler 纳入 logic_domains/ | [logic_version-20260904-004-audit-link-ledger-compat.md](records/logic_version-20260904-004-audit-link-ledger-compat.md) |

**说明**：高风险变更完成后，在此创建 VER-* 记录行，并在 `records/` 目录中创建对应的 Markdown 文件。

---

## 读取策略

- 日常读取根 `logic_readme.md` 和根 `logic_change.md`，不默认读取本目录
- 当前规则只按链接读取 compact 记录；更旧记录由 Git 历史承接，只有任务明确要求查阅历史时才按 ID 恢复
- 历史记录是"回忆设计思路"的工具，不是日常审查对象

---

## 记录创建规则

哪条通道要不要建记录见 SKILL.md“按影响选择深度”表（RULE-004，此处不重述）。

**新增记录步骤**：

1. 在 `records/` 目录创建一份 compact `logic_version-YYYYMMDD-NNN-<scope>.md`
2. 在上方"不可变决策记录"表中添加当前保留索引行
3. 让相关规则行只链接该规则的最新 compact 记录；`recall compact` 预览并按授权清理低于边界的旧行和旧文件
4. 把 CHG 的需求拆解三字段搬入记录后再删除 CHG 条目（语义见 RULE-014，步骤见 references/change-lifecycle.md §7）

## 待清理文件

| task_id | original_path | path | archive | sha256 | reason | recorded_at | exit_condition |
|---|---|---|---|---|---|---|---|

## 旧副本的恢复位置

2026-10-27 清理 Recall 工具的旧文档/源码副本；此前已提交的 50 份文件可从 [GitHub 历史树](https://github.com/fuqiyue/recall/tree/f4da7f300988d649f9ab72da0f2954b2c4d03748/logic_version/backups) 恢复。查旧清单中的快照路径时，使用该提交的完整目录；不要把历史路径当作当前文件。

原路径仅保留 4 份被不可变记录直接引用的收据：skill-document-clarity-20261012 的 checks.json、manifest.json，以及 six-improvements-20261012、reliable-context-20261013 各自的 checks.json。它们是历史证据，不参与日常规则读取。worklog-schema-validation-20261013 的 10 份未上传材料，用户知悉无法从 GitHub 恢复后明确要求删除；旧清理记录描述其当时的保全状态。
