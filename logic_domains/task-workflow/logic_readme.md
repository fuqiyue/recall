# 任务交付现行规则

只在处理本领域事项时读取；全局规则与意图在[根现行文档](../../logic_readme.md)。本文是下列规则的唯一现行定义，references 只提供字段与操作方法。

## 文档控制
- doc_id: LOGIC-RECALL-TASK-WORKFLOW
- module_id: MOD-TASK-WORKFLOW
- scope: logic_domains/task-workflow
- scope_path: logic_domains/task-workflow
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
- source_of_truth: logic_domains/task-workflow/logic_readme.md
- source_decisions: 见规则决策列；当前 compact 记录见 ../../logic_version/index.md；更旧版本由 Git 历史承接
- intent_summary: 在唯一任务正文保全需求和当前进度，按轮管理产物并完成可验证交付
- intent_sources: INT-20260816-006, INT-20260903-001, INT-20260907-001, INT-20261020-001, INT-20261105-001, INT-20261105-002
- decision_validity: valid
- validity_evidence: user:2026-11-05（材料筛选）；user:2026-11-29（按持续用途关案）

## 范围登记与归属
- canonical_readme: logic_domains/task-workflow/logic_readme.md
- canonical_change: none
- owned_paths: logic_domains/task-workflow/, logic_changes/, references/change-lifecycle.md, references/task-context.md, references/workspace-tasks.md, references/logic-change-template.md, references/logic-temp-template.md, references/workflow-integration.md, references/practical-examples.md
- child_policy: inherit
- data_owner: none
- registry_status: registered

## 当前制度
| rule_id | 规则等级 | 当前有效规则/行为 | why（仅一句可审计摘要） | 决策记录 | 决策依据 | 验证证据 | validity | last_reviewed | review_owner |
|---|---|---|---|---|---|---|---|---|---|
| RULE-020 | key | 引入前按本页“材料引入与分段退出”筛选必要性及报告引用的实际用途；处置：每轮处理本轮产物，关案前按 RULE-025 核归属/路径后逐项删临时文件和空目录；待清理正文核交付依据与指纹。gitignore 不算清理，核验不重置授权。 台账：按用途区分临时物、deliverable/runtime-data/evidence；keep 写 retention_basis/exit_condition，round 标轮次，旧五列兼容。临时物放独占 scratch_root/临时-具体功能；复用代码、运行材料及必要证据先安置到正式位置，核当前引用和消费者后删临时副本。跨轮保留须有具体依赖及退出条件，不因历史提及或目录名 archive 长期保留整目录。 核对：workspace 对照实物，任务/轮次与全局遗留分列，共享问题归双方；标为清理完成前核实 pending/delete 残留为零。数量或检查结果不授权删除，检查命令只读，代理执行。simple 用最终汇报；旧用户文件先核归属、引用、原授权。 删除受阻按下文“待清理正文与目录”登记和重试。 | 让交付结论及仍待清理的实物都可核对。 |[VER-20261105-001](../../logic_version/records/logic_version-20261105-001-material-minimization.md) · [VER-20261129-003](../../logic_version/records/logic_version-20261129-003-cleanup-retry.md) | user:2026-11-05；user:2026-11-29（一次性核对报告退出） | 临时台账; status/validate; tests/ | valid | 2026-11-29 | Codex |
| RULE-025 | key | 同任务沿用原授权完成实施、验证、修复和清理。个人任务按根 RULE-003 决定是否建 VER。普通执行在已有交付位置留下必要结果，核清未决项和材料即可移除任务正文；已有 CHG、多轮验证和任务风险等级本身不产生独立历史文件。需要留档的先保全需求、取舍、修订、验证和恢复依据，正式审计约定照常执行。普通独立正文按下文核验退出后，清理欠账继续显示到原路径和空目录均已处置。功能退役还须按文档治理 RULE-030 核实代码和测试。 | 用可用的交付结果和实际处置判断何时关案。 | [VER-20261129-002](../../logic_version/records/logic_version-20261129-002-decision-retention.md) · [VER-20261129-003](../../logic_version/records/logic_version-20261129-003-cleanup-retry.md) | user:2026-11-29 | 生命周期、workspace 关案与 compact 预览 | valid | 2026-11-29 | Codex |
| RULE-027 | key | 待办：根 change 可记 idea/planned，留来源、约束、完成条件，启动后移除。 并案：同类需求可统一目标/验收/收尾则合并原 CHG；独立发布/回滚或授权冲突才分案。保留原 ID 来源、需求与修订事实，更新引用。 进度：顶部唯一 status/current_result/next_action；状态变化、实质验证及交接前按证据更新。旧计划收敛为修订表，记轮次/日期/版本/原因/文件/结果并保留失败；轮次按有效节点递增，proposal_revision 仅方案、影响面或基线实变时增加。归档见 RULE-025。 阻塞：记解除动作、责任、复查；next/status 不授权、不调度。 | 保存可靠上下文和修订过程，减少双写。 |[VER-20261026-001](../../logic_version/records/logic_version-20261026-001-current-policy-archive-boundary.md)| user:2026-10-26 | 任务上下文/生命周期；scripts/task_context.py + tests/test_task_context.py | valid | 2026-10-27 | Codex |
| RULE-029 | key | 路径：用户指定文件夹为根，workspace_root 为 .；显式 cwd，根相对路径只拼一次，写前核越界、盘符、链接及重复根。 盘点：声明 scratch_root/data_roots；功能目录由 owned_paths 认领。inventory 有界列名称/类型/归属，数据只列上层。 地图：同文件记逐目录覆盖、时间、预算和边界；只替换完整列举范围，截断/未重扫条目保留旧时间，确认消失才移除旧子树。地图可重建，不是规则真源，不自动搬删；临时退出见 RULE-020。 | 让真实目录可发现，避免路径嵌套和过程文件失控。 |[VER-20261026-002](../../logic_version/records/logic_version-20261026-002-root-domain-slim.md)| user:2026-10-24 | tests/test_workspace.py | valid | 2026-10-27 | Codex |

### 材料引入与分段退出（RULE-020）

- 生成或复制前先判断用途：是否为用户交付物、当前验证不可缺的输入/结果，或具体未完步骤的恢复依赖；不满足就不生成。可用现有来源和短结论说明的，不再复制完整日志、数据库、账号状态、截图集或任务目录。确需备份时限定受影响范围与恢复目标，遵守消费项目的数据合同，不把业务备份变成 Recall 的默认留档。
- 只读诊断和一次性统计优先用流式查询及有界输出，结论写在现有任务或交付答复。确需临时报告时，复核结束后把适用范围、结果及仍待处理的事项归入原任务或已有交付位置。若已无复测、交付或保留义务，报告可按授权移除。
- 跨轮保留在既有 retention_basis 写具体消费者、待验证结论或恢复步骤，在 exit_condition 写可判断的事件或复核时点；“审计需要”“以后可能有用”本身不足。不可重建的唯一证据、仍有效恢复点及明确要求的原件保留，哈希不代替原件。
- 相同用途、消费者和退出条件的一批材料可按专属子目录登记；混合目录分开处置。已完成部分按轮核验退出，保留共享材料时写清真实依赖。消费项目已有保留约定继续适用。
- 旧报告中“曾检查”的链接只说明查过哪些材料。现行规则、维护手册的实际步骤、在办任务或明确的审计/恢复义务仍需某份记录作依据时，保留对应记录。旧报告没有结论时，从原任务目标和现有证据核对未决项，必要时只复验影响当前判断的部分。事实待核时保全所需原件，在现有任务注明复核条件。确认已无持续用途，报告和查阅清单即可随该轮退出。

### 待清理正文与目录（RULE-020/025）

- 普通个人任务可以在原正文标明交付依据、没有剩余动作，以及该正文可删。核实独立任务身份、结论去向和其余产物后，删除受阻时将项目相对路径与当前内容指纹绑定。标记有效的正文退出活跃清单；内容改变、登记冲突或交付依据失效就重新核对。
- 已经定稿归档的正文沿用归档身份及 SHA 核验。原位保留，或在策略允许时原字节移到 `logic_version/pending_cleanup/CHG-ID/logic_change.md.txt`，并在历史索引登记。所有待清理项均保留具体来源与复核条件。
- `workspace` 按实物列出残留文件、空目录和无法检查的位置。显式清理仅处理核验通过的正文和确认为空的目录；目录内其他内容留给其使用者核实。权限恢复后沿用原路径重试，直至实物消失并核对公报。操作示例见[按原路径重试](../../references/workspace-tasks.md#按原路径重试任务清理)。

## 代码地图
| 路径/稳定锚点 | artifact_class/layer | contract_class | 职责 | 输入 | 输出 | 权威来源 | 可直接编辑 | 关联测试 |
|---|---|---|---|---|---|---|---|---|
| logic_changes/ | source/runtime-code | public | 同任务需求、方案、进度、修订与产物台账 | 用户需求与验证 | 唯一CHG正文 | 该任务；非现行规则 | yes | tests/test_task_context.py |
| references/change-lifecycle.md、task-context.md、logic-change-template.md | source/runtime-code | public | 任务状态、交付步骤和字段 | 根与本领域规则 | 操作指引/表单 | 所属readme；模板字段 | yes | audit/index |
| references/workspace-tasks.md、logic-temp-template.md | source/runtime-code | public | 路径、地图、产物分类及清理操作 | 目录归属与台账 | 操作步骤 | 本领域规则；真实文件 | yes | tests/test_workspace.py |
| references/workflow-integration.md、practical-examples.md | source/runtime-code | internal | 外部计划承接与操作示例 | 已授权方案 | 执行方法 | 根及本领域 | yes | tests/test_recall_cli.py |

## 协作边界与验证
- 根字段声明 workspace_root/scratch_root/data_roots；本文规定使用与清理，`scripts/workspace_*.py`、task_context/pending_cleanup 的实现和 JSON 契约归[工具链](../toolchain/logic_readme.md)。修改实现时两域按需读取。
- 产物清理操作见[工作路径与任务](../../references/workspace-tasks.md)；任务进度见[任务上下文](../../references/task-context.md)；晋升见[生命周期](../../references/change-lifecycle.md)，不另建规则正文。
- `recall index` 核公报，`recall next --json` 核接手视图，`recall workspace --closing CHG-ID` 核实物；`recall audit/validate` 核字段、归档与引用。状态视图不能证明语义审查或部署已完成。
- 只核本任务产物并列明全局遗留；涉及 Git 发布时再读[Git管道](../git-pipeline/logic_readme.md)。

## 活跃议案入口
- [根任务公报](../../logic_change.md)；正文唯一位于 logic_changes/，按任务 scope/affected_scopes 关联本领域。
