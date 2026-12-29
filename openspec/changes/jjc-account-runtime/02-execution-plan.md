# 账号运行执行计划
## Purpose / Big Picture
让已存配置经真实验证后独立同步，支持故障通知与安全恢复。
## Progress
已确认方案。基线 c184940，PR #55 尚未合并。线上清单 revision 2，01 legacy，02 disabled 版本 1。
## Context and Orientation
jjc_private_admin、jjc_profile_vault、tuilan_request、jjc_sync_worker_runtime、jjc_match_data_sync、status_monitor 与 Mongo 清单。
## Plan of Work
主执行者负责测试和实现。先核对受保护接口成功语义、TLS、版本一致性及回滚。按账号构造请求，覆盖历史、个人历史、指标、详情与回放。接入检查、启用、禁用、换票及告警。调度按可用账号分配现有四个槽位，保持共享租约与全局暂停。
## Concrete Steps
1. 先写测试，覆盖真实临时 Mongo、多账号并发、版本冲突、全局切换、权限错误、超时、手动禁用、通知失败和恢复。
2. 双 Python 回归、适配器隔离冒烟、审查差异和备份。生产仅使用服务器当前配置，验证 01 后一次性独立保存，不重写已有账号。验证 02 版本 1，通过后灰度启用。只发实际异常通知。
3. 核验连接、各账号任务和版本。异常停止灰度并恢复旧运行入口。更新手册、验收归档、增量 PR。
## Validation and Acceptance
不得用公开查询成功证明授权，无法验证则保持禁用。不得输出凭据或改写 02 密文。不提高总并发或绕过上游限制。授权过期只暂停对应账号，换票恢复不得覆盖人工禁用。
## Decision Log
全局与独立账号分离采用一次性迁移。四个槽位为现有上限。
## Surprises & Discoveries
现有配置未列出明确的会话自查端点，需先查明受保护的现有只读操作。
## Outcomes & Retrospective
待记录。
