# VER-20261105-002: compact logic_version history

## 记录控制

- version_id: VER-20261105-002
- version_slug: logic_version-20261105-002-history-retention
- status: effective
- immutable: true
- history_retention: compact
- governance_mode: personal
- governance_ref: git:https://github.com/fuqiyue/recall@main
- governance_evidence: git:https://github.com/fuqiyue/recall@main
- governance_verification: recorded
- governance_verified_at: 2026-11-05
- date: 2026-11-05
- change_id: CHG-20261105-002
- changed_by: Codex
- proposal_commit_or_blob: tree:uncommitted-2026-11-05
- proposal_revision: 1
- decision_record: not-required
- decision_state: not-required
- confirmed_proposal_revision: none
- decision_confirmed_by: none
- decision_ref: user:2026-11-05
- decision_confirmed_at: none
- semantic_review_state: passed
- semantic_reviewed_by: self
- semantic_review_ref: tests/test_history_compaction.py; recall validate; recall audit
- semantic_reviewed_at: 2026-11-05
- before_commit: ebfdfc5900a6520711b9a82c1ef979ccdfc67d00
- after_commit: none
- final_proposal_snapshot: embedded
- intent_source_refs: user:2026-11-05
- intent_digest: 保留现行规则和简短决策记录，不保留旧文档副本及大附件。
- intent_status: confirmed
- intent_distilled_by: Codex
- intent_distilled_at: 2026-11-05
- intent_traceability: INT-20261105-002 -> RULE-002 -> test:tests/test_history_compaction.py#test_write_keeps_latest_rule_record -> VER-20261105-002
- snapshot_source: CHG-20261105-002 revision-1
- decision_confirmation: 采用 compact：当前规则只保留最新决策入口，旧记录由 Git 历史承接。
- current_behavior: logic_version/index.md 保存全部记录，规则行常保留多条历史链接，未提供统一 compact 命令。
- proposed_rule: personal medium/high 默认 compact；recall compact 只预览，--write 才整理规则链接、索引和旧记录。
- selected_option: B
- alternatives_and_tradeoffs: A 保留全部历史但持续膨胀；C 自动按时间删除会误删仍被引用记录。
- decision_why: 让当前规则和简短决策入口可读，避免旧文档副本和大附件进入 Recall 工作集。
- scope_and_consumers: logic_readme.md、领域 readme、logic_version/index.md、recall compact、validate/audit。
- compatibility_and_exit: 旧版本从工作区移除后仍可由 Git 历史恢复；full 记录需明确审计/恢复用途。
- acceptance_and_rollback: 全量单元测试、validate、audit 通过；回滚使用删除前 Git 提交恢复。

## 为什么做这个决策？

历史记录用于解释决策，不应复制每一版 readme、源码、运行数据或附件。当前工作集包含多条已被后续规则替代的记录，阅读和维护成本持续增长。

- raw_request: 保留现行规则和简短决策记录，不保留旧文档副本及大附件；logic_version 只保留当前规则和必要的上一版决策入口。
- decomposition: 让 compact 成为个人项目的默认历史策略；每条现行规则只保留最新决策链接；新增有界 compact 命令；清理低于保留边界的旧记录和索引行。
- fit_analysis: 更新 RULE-002/003/022/025 与文档模型、生命周期和 CLI；保留现行 readme 为唯一真源，历史只提供简短决策依据，不参与日常读取。

## 决策过程

采用方案 B：每条现行规则保留最新 compact 记录；纠正记录递归保留其目标；更旧文件从工作集移除，由 Git 历史承接。方案 A 保留全部历史，方案 C 自动按时间删除，分别有持续膨胀和误删风险。

## 修订记录

| 轮次 | 日期 | 方案版本 | 原因与修改 | 涉及文件 | 结果/验证 |
|---|---|---|---|---|---|
| 01 | 2026-11-05 | 1 | 用户确认保留现行规则和简短决策记录；新增 compact 预览/写入边界并整理旧记录 | 规则、模板、compact_history、测试、logic_version | 361 项测试通过、1 项跳过；validate 无错误；audit static_gate 通过 |

## 影响范围

- 现行规则：每条 RULE 只保留最新决策链接，日常读取不展开旧记录。
- 历史索引：只登记 compact 工作集中的记录；旧版本由 Git 历史恢复。
- 工具链：新增 `recall compact`，默认 dry-run，`--write` 才修改。
- 附件：不扫描、不删除 backups、二进制和业务数据；compact 记录不复制大附件。

## 验证方式

- `python -X utf8 -B -m unittest discover -s tests`：361 项测试通过、1 项跳过；覆盖 compact 预览、写入、纠正目标保留和只读边界。
- `recall validate`：退出码 0，无错误；保留未提交/无 commit 的事实性警告。
- `recall audit --json`：`static_gate.passed=true`，当前完整性问题为 0。
- `git diff --check`：核文本格式。

## 回滚方式

使用删除前的 Git 提交恢复被 compact 移除的历史记录和索引；不从业务目录或运行数据复制旧文件。

## 关联

- current_logic: ../../logic_readme.md#RULE-002; ../../logic_readme.md#RULE-003; ../../logic_domains/document-governance/logic_readme.md#RULE-022; ../../logic_domains/task-workflow/logic_readme.md#RULE-025
- proposal_id: CHG-20261105-002
- code/tests: ../../scripts/compact_history.py; ../../tests/test_history_compaction.py
