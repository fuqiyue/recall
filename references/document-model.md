# 文档模型

权威语义见根 RULE-002/003/018/019、[文档治理 RULE-016/022/026](../logic_domains/document-governance/logic_readme.md)及[任务交付 RULE-020/029](../logic_domains/task-workflow/logic_readme.md)；本文说明职责和目录，操作见[工作路径与任务](workspace-tasks.md)。

```text
<project-root>/
|-- logic_readme.md                      # 全局现行规则、意图、领域与工作路径约定
|-- logic_change.md                      # 全项目任务公报，可选待办
|-- logic_domains/<domain>/logic_readme.md # 领域现行规则、代码地图、测试入口
|-- logic_domains/<domain>/file_map.md     # 可重建的真实文件名索引
|-- logic_changes/<task>/logic_change.md   # 同任务唯一正文：需求、计划、进度、修改、产物
|-- .work/临时-具体功能/                  # 临时代码和输出，完成后删除
|-- explainers/                          # 用户需要的可重建HTML说明
|-- AGENTS.md / CLAUDE.md                 # 短阅读入口
`-- logic_version/
    |-- index.md                         # 当前仍保留的独立决策索引
    |-- records/                         # 有持续用途的不可变决策与证据
    |-- decisions/                       # 可选ADR
    |-- working/<version_slug>/          # 仅兼容旧logic_temp；关案删除
    `-- backups/                         # 确有交付用途的受控证据
```

根目录是用户指定的当前项目文件夹；现有功能和数据目录保持原位。至少登记一个领域，小项目可只有 core。新领域用 `readme-only`；旧 `paired` 文档继续可读，不为迁移机械生成或复制文件。

## 现行规则

根 `logic_readme.md` 保存跨领域规则、INT/FLOW/UXI、范围登记表、不变量、工作路径声明及最近有效决策入口。只有特定任务需要的规则按完整条款迁入领域，原 RULE-ID 保留；根给阅读触发条件和链接，不复制领域规则摘要。领域 readme 保存 `owned_paths` 内的现行规则、稳定代码锚点和验证入口。意图来源只能来自真实用户或已确认依据；文件扫描的描述标为推断。

规则正文只在所属 readme，RULE/INT 编号全项目唯一。每条规则保留一句 why 与复核日期，关键规则链接仍适用的决策。根有效索引最多导航最近 3 条。条目移出根索引时核对现行消费者，纯追溯的旧决定经恢复核验后交给 Git。功能被替代时按[退出判断](../logic_domains/document-governance/logic_readme.md#功能与测试的退出判断)核对入口。

文件地图通过 `recall inventory --write` 生成，记录文件/目录、简要类型与领域归属；数据目录只列上层，明确预算和未深入范围。它不是制度，也不能把算法猜测变成业务事实。每次只对相关目录更新，阅读时按需打开。

模板：[根readme](logic-readme-template.md)、[领域文档](logic-domain-template.md)。

## 任务监督

根 `logic_change.md` 是项目负责人视图，以 `proposal_path` 指向任务文件；`recall index --write` 派生公报。新任务无论是否跨领域都写到 `logic_changes/<任务>/logic_change.md`；一个文件一个CHG，正文用scope/affected_scopes关联规则范围，不在任务目录另建readme制度。

同任务持续更新同一文件，以[修订表](workspace-tasks.md#多轮修订)区分执行轮次与方案版本，保留变化原因和当前下一步。计划、进度、交接及产物台账合并；不再创建PLAN2、STATUS、HANDOFF_CURRENT等重复正文。正式交付报告按用户需要生成并登记用途。

medium/high 依[CHG 模板](logic-change-template.md)记录需求、验证、回滚和产物。所有活跃任务写 `effective: false`。完成时按[生命周期](change-lifecycle.md#晋升与关案)更新现行规则、实地核对产物并移除任务正文和公报项。普通执行的结果可在现有入口或交付答复中核实。

旧根和领域账本继续识别。迁移某任务时保留CHG-ID，将唯一正文移入任务文件并更新公报、依赖及草稿回链；不要双写。旧logic_temp沿用到迁移或关闭，新的任务只在正文维护一张产物台账。

## 读取、历史与代理入口

读取顺序：根readme → 根change公报 → `recall route`命中领域的现行readme → 本任务及必要的相关议案 → 相关代码/测试/运行证据。日常修改不加载历史；仅在任务明确要求查阅历史时按ID读取，不因历史链接、高风险或兼容性标签自动展开。

`logic_version/records/` 保存仍需独立解释的重要选择或明确要求的审计、恢复依据。通常以 compact 格式记录必要理由、影响和验证，现行行为完整写在所属 readme。旧记录退出前核实现行依赖和 Git 中可恢复的具体版本。模板见[VER](logic-version-template.md)。

AGENTS/CLAUDE只给短阅读路由；.agents/.claude只存代理配置，不放业务规则或任务历史。根规则优先于领域；当前系统、开发者和用户指令优先。

文档长度目标与硬上限见[字段词汇](field-vocabulary.md)；explainers是用户需要的展示层，操作见[解释文档](explainers.md)。
