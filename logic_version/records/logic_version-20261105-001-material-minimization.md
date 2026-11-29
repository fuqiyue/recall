# VER-20261105-001: 读取与产物的前置必要性判断

## 记录控制
- version_id: VER-20261105-001
- version_slug: logic_version-20261105-001-material-minimization
- status: effective
- immutable: true
- proposal_revision: 1
- date: 2026-11-05
- change_id: CHG-20261105-001
- before_commit: ebfdfc5900a6520711b9a82c1ef979ccdfc67d00
- after_commit: none

## 为什么做这个决策？
用户要求从 Recall 流程源头处理无关内容、降低占用。此前核验发现重型材料来自运行快照及保留证据；现有清理规则偏重已生成文件的处置，无法阻止无用途的生成，目录级 keep 也未提示按已完成部分复核。

- raw_request: 优化Recall流程，从源头处理无关内容，降低占用；承接教材知识点空间归因，兼顾文件和模型上下文负担。
- decomposition: 前置读取和生成必要性判断；复用已有依据并最小化持久证据；按已完成部分清理；为整项临时目录keep增加只读提示。
- fit_analysis: 扩展INT-20261020-001及INT-20260816-003，在FLOW-002读取、实施和收尾阶段控制材料引入；保留授权、唯一证据、运行恢复和旧台账兼容。

## 决策过程
采用必要性判断、已有字段内说明消费者与退出条件、分段处置及目录保留提示。仅压缩不能减少无关生成；通用自动删除器会扩大权限和判断范围；保持现状不能满足用户目标。本次不引入全盘扫描、普遍必填新字段或额外证据包。

## 修订记录
| 轮次 | 日期 | 方案版本 | 原因与修改 | 涉及文件 | 结果/验证 |
|---|---|---|---|---|---|
| 01 | 2026-11-05 | 1 | 用户要求从流程源头减少无关内容 | 规则、SKILL、workspace及回归 | 基线31项中30通过、1跳过；最终357项中356通过、1跳过；静态与技能检查通过，消费项目只读命中提示 |

## 影响范围
- SKILL、文档治理及任务交付规则：按问题读取、有界输出、生成前用途判断、最小必要保留及已完成部分退出。
- 生命周期、任务及备份模板：复用已有依据，不为检查或风险通道机械创建副本。
- workspace与回归：目录级keep覆盖整项临时工作区时增加warning，保留旧JSON字段、退出码、只读性和清理边界。
- 兼容：消费项目既有保留约束、唯一证据及恢复数据不自动失效；本次未修改消费项目。

## 验证方式
- `python -B -m unittest discover -s tests`：357项中356通过、1项主机链接权限跳过；含4项新增行为回归，涵盖只读性、单文件/子目录负例、规范路径、预算截断和不加载二进制产物。
- `recall audit/validate/index/workspace`：实施阶段静态检查无错误；保留历史未关联提交及本轮未提交提示。关案前后核对公报和实物。
- `quick_validate.py`首次因Windows默认GBK读取UTF-8技能失败；使用`python -X utf8 -B`重跑通过，未修改验证器。
- 消费项目只读复核：CHG-20261026-001的整个临时目录keep命中1条warning，既有全局问题分开；未改其文件、状态或保留合同。
- 自审：提示仅按路径结构触发，不证明材料无用或到期；根/领域必读、唯一原件、业务恢复和既有授权保持。尚未测得实际RAM或模型token降幅。

## 回滚方式
撤销本次规则、入口、参考、workspace提示及测试增量；不涉及业务数据迁移。尚未提交，无可声称已发布的提交；后续提交关联按受管控追加流程处理。

## 清理事实
未创建临时工作目录、运行快照或独立证据包；验证结果集中在本记录，workspace关案核对无错误或残留。原CHG的需求三字段与修订表逐项相等，原正文按RULE-025在本记录定稿后删除并派生公报；本记录及现行规则作为正式交付保留。

## 关联
- current_logic: ../../logic_readme.md; ../../logic_domains/task-workflow/logic_readme.md; ../../logic_domains/document-governance/logic_readme.md; ../../logic_domains/toolchain/logic_readme.md
- proposal_id: CHG-20261105-001
- code/tests: scripts/workspace_check.py; tests/test_workspace.py
