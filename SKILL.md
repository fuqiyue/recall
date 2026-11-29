---
name: recall
description: 在规划、诊断、审查、只读排查或修改会影响项目逻辑的代码或文档时，先加载本技能：恢复现行规则、用户意图与未完任务，按领域读取上下文并完成可验证收尾。
metadata:
  version: "2026.11.29.4"
---

# Recall

从项目文档恢复现行规则、用户意图和未完任务，再按影响实施与交付。维护技能时用技能源项目；使用技能时用用户指定的消费项目。消费项目的规则与一次性授权留在该项目，不复制到技能入口。

## 快速路径

下图是操作导航，规则定义见[根规则](logic_readme.md)及其领域目录；授权判断见[任务交付 RULE-025](logic_domains/task-workflow/logic_readme.md)，字段不提供执行权限。

```mermaid
flowchart TD
    A[确定用户指定的项目] --> B[读根 readme 与 change]
    B --> C[route 目标：先读领域规则，再读相关任务]
    C --> D[核用户意图、现有授权、代码与消费者]
    D --> E{下一步影响已获授权且无未决选择？}
    E -- 否 --> F[只澄清缺口；继续独立工作]
    F --> D
    E -- 是 --> G[按影响选 simple / medium / high]
    G --> P{执行时环境要求审批？}
    P -- 是 --> Q[申请具体操作权限]
    Q -- 通过 --> H[实施与必要验证]
    Q -- 受阻 --> R[说明具体缺口；继续可做部分]
    P -- 否 --> H
    H --> I[更新现行文档；安置必要材料并清理]
    I --> J[保全需要长期解释的决定；移除结束的任务并核公报]
    J --> K[按授权提交推送；核结果与残留]
```

授权决定范围，平台权限决定能否执行，验证决定是否完成；三者分别核对。图中权限判断适用于实际写入、删除或发布操作，不是一次审批覆盖全部步骤。接手/压缩不重置原授权，high 表示深入核验，不自动增加确认轮次。具体示例见[任务上下文](references/task-context.md#授权判断示例)。

## 定位与读取

1. 确认目标项目：用户指定优先，当前目录和同名文件只作线索；实质歧义先只读调查再澄清。根 readme 缺失时按[项目接入](references/project-onboarding.md)处理。
2. 完整读目标根 `logic_readme.md`，再读根 `logic_change.md`。接手/选择任务时用 `recall next [--json]`，核需求来源、剩余动作和证据时点。
3. 在目标根运行 `recall route <任务ID、路径、关键词或 INT-ID>`，先读命中领域 readme，再读本任务及必要相关议案；其他任务先看摘要，旧领域 change 兼容。路由结果只是阅读范围。
4. 按[文档治理 RULE-022](logic_domains/document-governance/logic_readme.md)针对当前问题读取代码、消费者和必要证据；大结果先过滤/汇总，缺失部分再补读，复用未变上下文。历史默认只读当前 compact 记录；只有任务明确要求时才按 ID 读已从工作集移除的历史，现行链接不触发历史读取（RULE-003）。

命令显式设置 cwd。目录不清用 `inventory`，输出前用 `path` 核根相对路径；临时物放项目 scratch_root，详见[工作路径与任务](references/workspace-tasks.md)。CLI 不可用时保持读取顺序，如实记录未执行检查及影响。

## 按影响选择深度

| 通道 | 适用 | 必要工作 |
|---|---|---|
| simple | 局部隔离、意图明确，不触 public/persisted/security 契约或活跃案 | 直接改并适度验证；通常无 CHG/VER，按实际影响同步文档 |
| medium | 触契约路径但语义不变，或多文件且无未决长期选择 | 在同一任务记需求、计划、影响、验证和产物；依根 RULE-003 判断留档 |
| high | 改对外语义、迁移、安全边界或长期结构 | 核消费者与跨域契约，比较方案并明确迁移、回滚及授权；保全仍需解释的取舍及明确的审计或恢复证据 |

治理字段见[治理模式](references/governance-modes.md)；完整表单与 `formal-review` 只用于明确要求的正式审查。

## 实施与交付

- 按 RULE-014/017/025/027 恢复用户来源与原授权；区分想法、已决定待办、本次实施，推断不能冒充已确认意图。需要 CHG 时先找可合并的活跃案，在同正文保全需求三字段、当前计划和简短修订表；承接待办后移除原行。
- 写功能或准备测试时说明何时复核及处置。功能退役时核对调用、代码和测试的实际去向，见[退出判断](logic_domains/document-governance/logic_readme.md#功能与测试的退出判断)。跨轮测试交接可取用[测试说明模板](references/test-exit-template.md)。
- 读取之外，生成/复制材料前先按[用途判断](references/workspace-tasks.md#生成前判断用途)筛选。仅诊断直接答复；需要持久交付或恢复的才落盘，不为 Recall 流程制造完整快照、重复日志和清理报告。
- 状态变化、实质验证及交接前更新顶部 `status/current_result/next_action`；阻塞写解除动作。规则及地图增量更新，readme 合并成完整现行表述（RULE-002/029）。长期兼容层先核真实消费者、退出条件及回滚。
- 审查后按[晋升与关案](references/change-lifecycle.md#晋升与关案)核对。个人任务把普通排查、验收、发布结果写在已有交付位置，仅为仍有长期用途的决定或证据单独建 VER。草稿在清理事实齐备后定稿，日后普通提交关联通过 Git 查询。
- 按 RULE-020/025 更新当前入口，清理临时物、已结束的任务和空目录。一次性核对结束后，把仍要用的结论或遗留项交给实际使用者，处置报告及旧入口。相同用途和退出条件的材料可合并登记。[产物去向](references/workspace-tasks.md#完成时的产物去向)
- `recall compact` 默认只读。逐项核实谁仍需要哪份依据。报告的已核清单可以随报告退出，未决项、现行手册或审计义务使用的证据单独判断。[历史精简](references/change-lifecycle.md#compact-历史策略)
- 静态通过、源码交付、生产启用分别报告；人工交付后新问题另开案，简单修复仍 simple。Git 操作按[Git 管道 RULE-010/011/013](logic_domains/git-pipeline/logic_readme.md)。

## 命令与按需参考

Windows 用维护源 `recall.bat`，Linux/macOS 用 `recall.sh`；在目标项目根调用，需 Python 3.11+ 和完整 scripts/。

| 操作 | 命令 | 实际影响 |
|---|---|---|
| 接手/阅读 | `recall next --json`、`route <目标>`、`status` | 只读，不授权或自动实施 |
| 路径/地图 | `recall path <相对路径>`、`inventory [目录]` | 只读 |
| 产物与退役核对 | `recall workspace --task CHG-ID [--round 01]`、`workspace --closing CHG-ID` | 只读；关案会检查已声明退役的代码、测试和路径 |
| 一致性检查 | `recall index`、`validate`、`audit` | 只读；index 差异退出 1；正式审查才用 `--formal-review` |
| 清理已交付任务 | `recall cleanup <原任务相对路径> [--write] [--json]` | 默认预览。显式写入后列出尚存路径，恢复权限后重跑原命令。[填写交付与可删标记](references/workspace-tasks.md#按原路径重试任务清理) |
| 更新派生文档 | `recall index --write`、`inventory --write` | 写公报或地图，不修改业务文件 |
| 决策历史精简 | `recall compact [--write] [--json]` | 默认预览。执行时原件与勘误成组退出，受阻可查看剩余路径并重试 |
| 创建留档草稿 | `recall new` | 确需长期留档时创建 VER 草稿 |
| Git 接入/同步 | `recall init`、`sync` | 可改配置、提交及推送；先读[Git 操作表](references/git-sync.md#命令实际影响) |

命令影响与用户授权分别核对；正式提交前还要核 hook，避免提交时意外触发发布。

| 需要处理 | 读取 |
|---|---|
| 待办、接手、授权判断 | [任务上下文](references/task-context.md) |
| 路径、产物、修订与清理 | [工作路径与任务](references/workspace-tasks.md) |
| 晋升、归档、关案 | [生命周期](references/change-lifecycle.md) |
| 创建、拆分、压缩文档 | [文档模型](references/document-model.md)、[领域模板](references/logic-domain-template.md) |
| 字段与记录 | [字段词汇](references/field-vocabulary.md)、[CHG](references/logic-change-template.md)、[VER](references/logic-version-template.md)、[台账](references/logic-temp-template.md) |
| 接入与实际用法 | [项目接入](references/project-onboarding.md)、[三个示例](references/practical-examples.md)、[Git同步](references/git-sync.md) |
| Plan/Spec/Steering 或展示 | [外部工作流](references/workflow-integration.md)、[explainers](references/explainers.md) |
