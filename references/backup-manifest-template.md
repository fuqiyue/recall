# 集中备份 manifest 模板

先按[生成前用途判断](workspace-tasks.md#生成前判断用途)核现有恢复来源；compact 默认不创建备份，也不保留旧 readme、源码、运行数据或大附件副本。只在明确审计/恢复用途且 Git 或外部备份不足时使用，不因采用 Recall 或进入 high 通道自动创建备份。项目业务备份沿其既有合同和位置，不再复制一份到 Recall。确属 Recall 的必要快照集中于项目根 `logic_version/backups/YYYYMMDD-HHMMSS-<CHG-ID>/`，并创建 `manifest.md`；不能在模块代码旁散落 backup/old/v1-copy。

~~~markdown
# Backup Manifest

- backup_id: BAK-YYYYMMDD-HHMMSS
- change_id: <CHG-ID>
- version_id: <VER-ID 或 none>
- created: YYYY-MM-DDTHH:MM:SSZ
- created_by: <角色/工具>
- reason: <为何 Git 或外部备份不足>
- retention_until: YYYY-MM-DD | event-driven
- contains_sensitive_data: yes | no
- storage: repository | <受控外部存储标识>

## 文件清单

| 原仓库相对路径 | 快照相对路径 | SHA-256 | 大小 | 恢复用途 |
|---|---|---|---|---|
| ... | ... | ... | ... | ... |

## 恢复步骤

1. <前置检查>
2. <恢复动作>
3. <恢复后验证>

## 删除条件

<何时以及由谁清理。>
~~~

禁止把密钥、令牌、个人信息、生产数据库或日志直接提交仓库。此类备份放受控外部存储，manifest 只记录不含秘密的标识、责任人和恢复步骤。
