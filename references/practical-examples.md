# 三个最小操作示例

以下是教学设定，不是实际项目的授权或现行规则。字段名来自[个人最小块](logic-change-template.md#personal-最小块)，操作顺序来自[生命周期](change-lifecycle.md)；完整可运行项目在 [mini-project](examples/mini-project/logic_readme.md)。先复制它到自己的临时目录，命令在副本根运行，`recall` 使用维护源CLI。

## 1. 首次接入：建立可以读、路由和验证的最小项目

示例项目保留旧paired领域以验证兼容，另含根readme/change、问候函数和一个单元测试。新项目按[接入流程](project-onboarding.md)使用readme-only领域及独立任务文件；已有Git管道才按实际需要运行init。

```bash
recall route src/app.py --json
recall audit --json
recall validate
recall index --json
recall next --json
python -m unittest discover -s tests
```

预期：路由命中core；静态门通过；validate无错误（未接入Git时仍提示真实仓库限制）；根公报一致；next无任务；1个单元测试通过。文件结构可作为起点，示例的来源/日期/角色必须替换为真实事实。

## 2. 中等修改：先记录需求，再验证和收尾

教学需求：整理问候实现与相关测试，保持 `greet(name)` 返回值不变。将个人最小块写入 `logic_changes/问候整理/logic_change.md`，填需求三字段、已有授权、影响和回滚，设置medium/implementing、scope为logic_domains/core；产物台账内联，临时代码放`.work/临时-问候整理`，根公报由index生成。

```bash
recall index --write
recall next --json
recall route src/app.py
python -m unittest discover -s tests
recall audit --json
```

预期能在 `next` 看到进行中的任务，改前和改后对 `greet("Recall")` 的断言一致。此例只整理实现，现有测试已覆盖结果。用一句话记录验证结论，处置临时产物，运行 `recall workspace --closing CHG-ID` 核对后移除任务正文及空目录。再用 `index` 和 `next` 确认退出，此案无需独立 VER。

## 3. 中断接手：继续promoting清单

另一个教学设定中，旧客户端会解析 `Hello, ` 前缀。团队决定在旧客户端停用前保持此格式，已将兼容约束写入 readme，并建立一份决策草稿说明取舍。当前实现与测试通过，临时产物还有待处置。CHG 保持 `promoting`，`next_action` 指向本次清理与这份决策的定稿。

```bash
recall next --json
recall route src/app.py
recall audit --json
```

预期 `next` 能找到待收尾任务。接手人沿同一 CHG 核对兼容用例和剩余产物，按已有授权完成清理并定稿这项仍有用途的决定。最后核对 `index`、`next` 和本次工作目录。

示例回归：`python -m unittest discover -s tests -p test_recall_cli.py`，在临时副本中真跑CLI、个人模板状态转换及收尾检查，不修改这里的fixture。
