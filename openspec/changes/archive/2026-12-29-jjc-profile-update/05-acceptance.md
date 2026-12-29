# 验收记录
2026-12-29 发布 8e70ddd，增量 PR #55。测试命令见 03-test-plan.md。双版本各 162 项通过，隔离适配器验证通过，未使用真实凭据或向 QQ 发消息。

备份和解包核验通过，排空 4 个在途任务后更新两个文件。服务重启后插件加载、Bot 连接和 Mongo HTTP 检查正常。仅解除本次暂停，python -m scripts.jjc_health 返回 ready，4 个 Worker，4 个任务同步中，清单版本 1，01 legacy，02 disabled。只读调用配置帮助确认两行提示。未验证真实上游授权。

回退时暂停并排空，在 /root/jx3bot-releases/20261229-partial-8e70ddd/restore 取回原服务和帮助文件，用 before.sha256 核验后重启并恢复同步。保留原密钥、密文及版本。旧版仍可读取完整记录，但只接受完整提交。
