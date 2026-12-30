# 执行计划
## Purpose / Big Picture
同一命令支持单字段和多字段更新，首次仍需完整四项。
## Progress
方案和执行计划均已确认，测试、实施、发布和验收已完成。
## Context and Orientation
基于 #54 的 82d5b0c。复用 jjc_private_ingress、jjc_profile_vault 和 change 的 revision 条件。
## Plan of Work
主执行者负责同一服务及回归，不拆分并行编码。先在 tests/test_jjc_private_profile.py 增加临时 Mongo 测试及适配器合成消息，再修改 jjc_private_admin.save_message 和帮助。同步更新运行手册。
## Concrete Steps
验证首次缺项、部分更新、重复提交、空值、旧绑定、并发冲突和密钥丢失。执行双 Python 回归、隔离镜像冒烟、审查和摘要核验。备份后排空发布，检查连接与 Worker，归档并创建增量 PR。
## Validation and Acceptance
仅变更指定字段。无明文回显，变更清除验证，失败不写入。生产只读验收，无真实凭据。异常恢复备份代码并检查健康。
## Decision Log
版本一致的旧文件可作基线，密文不可读时禁止回退。
## Surprises & Discoveries
旧规格 Purpose 与私聊功能不符，归档时同步纠正。
## Outcomes & Retrospective
见验收记录。
