# 文档治理现行规则

只在处理本领域事项时读取；全局规则与意图在[根现行文档](../../logic_readme.md)。本文是下列规则的唯一现行定义，references 只提供字段与操作方法。

## 文档控制
- doc_id: LOGIC-RECALL-DOCUMENT-GOVERNANCE
- module_id: MOD-DOCUMENT-GOVERNANCE
- scope: logic_domains/document-governance
- scope_path: logic_domains/document-governance
- parent: ../../logic_readme.md
- parent_module_id: MOD-ROOT
- membership: in-system
- scope_type: domain
- layer: runtime-code
- module_doc_policy: readme-only
- status: active
- owner: self
- governance_mode: personal
- governance_ref: git:https://github.com/fuqiyue/recall@main
- governance_evidence: git:https://github.com/fuqiyue/recall@main
- governance_verification: recorded
- governance_verified_at: 2026-08-08
- effective_from: 2026-10-26
- last_verified: 2026-11-29
- review_trigger: interval:90d; event:document-model-change
- source_of_truth: logic_domains/document-governance/logic_readme.md
- source_decisions: 见规则决策列；当前 compact 记录见 ../../logic_version/index.md；更旧版本由 Git 历史承接
- intent_summary: 按需维护完整现行规则，控制根必读成本；渐进接入和可重建展示有明确边界
- intent_sources: INT-20260816-010, INT-20260816-011, INT-20260907-002, INT-20261129-001
- decision_validity: valid
- validity_evidence: user:2026-11-05（材料精简）、user:2026-11-29（功能与测试的退出判断）

## 范围登记与归属
- canonical_readme: logic_domains/document-governance/logic_readme.md
- canonical_change: none
- owned_paths: logic_domains/document-governance/, references/document-model.md, references/logic-readme-template.md, references/logic-domain-template.md, references/test-exit-template.md, references/field-vocabulary.md, references/governance-modes.md, references/project-onboarding.md, references/agent-entry-template.md, references/logic-version-template.md, references/logic-version-index-template.md, references/decision-record-template.md, references/backup-manifest-template.md, references/logic-vs-code-recall.md, references/recall-brief-template.md, references/explainers.md, explainers/, logic_version/
- child_policy: inherit
- data_owner: none
- registry_status: registered

## 当前制度
| rule_id | 规则等级 | 当前有效规则/行为 | why（仅一句可审计摘要） | 决策记录 | 决策依据 | 验证证据 | validity | last_reviewed | review_owner |
|---|---|---|---|---|---|---|---|---|---|
| RULE-016 | key | 接入先建根骨架、范围登记、至少一个领域及 INT/FLOW 访谈初稿。存量模块标 pending-docs，仅在新项目开始使用或用户单独要求时渐进补全；扫描意图标 code-derived，经用户确认才作实施依据。 | 避免全库扫描和未经确认的推断污染意图。 |[VER-20260816-003](../../logic_version/records/logic_version-20260816-003-semantic-link.md)| 用户确认；历史依据见决策记录 | references/project-onboarding.md + SKILL.md 接入章节 | valid | 2026-10-27 | Codex |
| RULE-022 | key | 材料读取与输出按本页“按问题读取与输出”执行；历史默认只读当前 compact 记录，不展开已移出工作集的旧正文。SKILL 保留关键入口、需求记录、三通道、边界、命令与按需参考；操作细节只存 references。规则分子条款，why 一句，事故叙事归 compact VER。 | 控制必读成本和历史占用，保持规则可引用。 |[VER-20261105-002](../../logic_version/records/logic_version-20261105-002-history-retention.md)| user:2026-11-05；原依据见决策记录 | SKILL.md; 文档模型; recall_audit; compact_history.py | valid | 2026-11-05 | Codex |
| RULE-026 | ordinary | 持久流程/架构/方案/状态说明用项目 explainers HTML，用户指定格式优先，简单问答不建页。标日期、来源及已核/未核边界；优先更新相关页，日期快照另标，计数按声明账本重算。登记为可重建交付物，不作平行制度或唯一决策位置。 | 提供可读展示并保持制度唯一。 |[VER-20260907-002](../../logic_version/records/logic_version-20260907-002-html-explainers.md)| user:2026-09-07 | references/explainers.md 与 explainers/ 实际产物 | valid | 2026-10-27 | Codex |
| RULE-030 | key | 记录功能与测试时明确服务对象、退出时机、依据和处置。功能下线或由另一入口接替时，关案须沿实际调用核对旧代码和测试的去向，操作见下文。 | 让维护者能验证退役是否完成，并留下仍有消费者的覆盖。 | [VER-20261129-002](../../logic_version/records/logic_version-20261129-002-decision-retention.md) | user:2026-11-29 | 功能/测试模板，workspace --closing | valid | 2026-11-29 | Codex |

### 按问题读取与输出（RULE-022）

根必读和命中领域现行规则的顺序保持。其余材料先明确要核实的问题，再按路径、符号或具体ID读取；相关任务先看摘要，目录归属或链接命中不等于需要展开所有材料。已经读过且未变的内容复用当前上下文，压缩后按现行入口重新接手。原文很大时先查字段、统计或相关片段；工具输出限制和分段大小按可读预算设置，截断后只补缺失部分，不反复输出整份数据。涉及完整性验证时遍历必要数据但只向模型返回摘要和异常，保留真实检查边界；精简不能省略关键规则、用户需求、失败与未决事项。

### 功能与测试的退出判断

- **写功能时**，在承载该功能的现行条款旁，用一句话说明它服务谁、什么变化会触发退出复核、用什么证据判断，以及核实后更新哪些入口。长期功能可以写“随受支持的导入格式保留，格式退役时核对最后一个调用方”，无需虚设到期日。
- **退役功能时**，沿产品入口、后台调用和脚本找到旧实现，再核对测试入口、共享样本和仍支持的旧数据。移除失去用途的实现及断言，改写已换入口的验收，验证当前行为；需保留的兼容代码写明消费者及下次复核依据。在原任务按[退役核对](../../references/workspace-tasks.md#退役核对)登记实际去向。同步更新规则、意图和导航；临时说明按根 RULE-003 和任务交付 RULE-025 退出。
- **准备测试时**，分别回答“什么结果说明这次验证结束”“这项回归测试还保护什么行为”“哪些数据仍被谁使用，到哪一步可清理”。简单验证写在现有任务中。需要跨轮复测或交接时，优先更新测试目录已有 README，缺少合适入口再按[建议模板](../../references/test-exit-template.md)写一份。
- **接手缺少说明的测试数据时**，从本次涉及的材料补记来源、现有用例或其他使用方，以及能否重建。归属未明的写清待核事实和下次复核事件。实际处置按[任务交付 RULE-020/025](../task-workflow/logic_readme.md)核对引用、既有保留约束和授权。

## 代码地图
| 路径/稳定锚点 | artifact_class/layer | contract_class | 职责 | 输入 | 输出 | 权威来源 | 可直接编辑 | 关联测试 |
|---|---|---|---|---|---|---|---|---|
| references/test-exit-template.md | source/runtime-code | public | 测试目的、结束和数据去向的可复用写法 | 测试目标与依赖 | 现有 README 或任务内的测试说明 | 本领域 RULE-030 | yes | route、模板示例走查 |
| references/document-model.md、logic-readme-template.md、logic-domain-template.md | source/runtime-code | public | 文档结构与根/领域拆分步骤 | 现行规则与范围 | 目录、模板 | 本领域及根规则；模板字段 | yes | audit/route |
| references/field-vocabulary.md、governance-modes.md、project-onboarding.md、agent-entry-template.md | source/runtime-code | public | 字段、治理、渐进接入与代理入口 | 真实项目来源 | 操作模板 | 所属readme；模板字段 | yes | tests/test_audit_logic_map.py |
| references/logic-version-template.md、logic-version-index-template.md、decision-record-template.md、backup-manifest-template.md | source/runtime-code | persisted | 变更留档字段与索引模板 | 已核验修改事实 | 留档格式 | 模板字段；根历史边界 | yes | tests/test_recall_cli.py |
| references/logic-vs-code-recall.md、recall-brief-template.md、explainers.md | source/runtime-code | internal | 回忆边界与展示操作 | 现行文档/真实证据 | 按需说明 | 根与本领域 | yes | audit |
| explainers/ | generated | internal | 可重建HTML展示 | 现行文档与运行证据 | 页面 | 对应来源 | yes | browser |
| logic_version/ | source/runtime-code | persisted | 索引当前保留的决策，更早版本由 Git 承接 | 已结束修改与验证 | records/index | 定稿记录及追加勘误 | index yes; records no | validate |

## 维护与验证
- 接入/拆域先读[项目接入](../../references/project-onboarding.md)及[文档模型](../../references/document-model.md)；字段和密度数值见[字段词汇](../../references/field-vocabulary.md)，不在此复制。
- 搬迁时保留 RULE-ID、完整条款、证据和反链，登记 owned_paths 并更新当前指针；规则仍唯一，根仅保留领域阅读触发条件。
- 任务方案、进度与交付判据见[任务交付](../task-workflow/logic_readme.md)；模板字段解析及静态门实现见[工具链](../toolchain/logic_readme.md)。
- 核验：`recall audit --json`、`recall validate`，按相关文件/RULE/INT检查 `recall route`；必要时验证模板消费者。历史文件只核格式与完整性，不因本领域管辖历史路径而自动读取其正文。

## 活跃议案入口
- [根任务公报](../../logic_change.md)；正文唯一位于 logic_changes/，按任务 scope/affected_scopes 关联本领域。
