# 2026-12-29 验收

生产发布 2fb4954，备份目录 /root/jx3bot-releases/20261229-profile-2fb4954。两版本 Python 各 161 项通过，含独立进程解密及真实临时 MongoDB。py_compile、git diff --check、OpenSpec 严格校验及隔离镜像模拟检查通过，命令见 03-test-plan.md。

线上先核验备份可解包，等待 4 个任务排空，按摘要校验 5 个运行文件并重启。Mongo HTTP 健康检查通过，插件加载成功，Bot 已连接。移除本次暂停后 scripts.jjc_health 返回 ready，4 个 Worker、4 个同步中，01 legacy、02 disabled，清单版本 1。只读验证配置模板，未写生产密文，未发真实 QQ，未验证上游授权。首次使用观察版本及检查回复，不收集凭据。QQ 及外部网关仍可能留存。

回退时先停止消息接入，暂停并排空同步，使用备份 restore 下的三个原文件和 before.sha256 校验恢复，移出新增两个模块，保留 .jjc-private 和 Mongo 密文。确认旧版无法接收敏感消息后重启，核验连接和同步状态，仅解除本次暂停。
