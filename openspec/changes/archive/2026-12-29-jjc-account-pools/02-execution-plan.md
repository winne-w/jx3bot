# 每账号固定四个 Worker
## Purpose / Big Picture
两个有效账号从共用四个槽位扩至八个，后续按有效账号数量自动调整。
## Progress
- [x] 需求与方案已确认，基线 63bac5f
- [x] 先测后实现与回归
- [x] 审查上线、等长测速和归档
## Context and Orientation
jjc_sync_worker_runtime 管理生命周期，jjc_account_runtime 按版本验证请求，jjc_match_data_sync 维护租约。保留原总开关及旧模式。
## Plan of Work
主执行者先写测试。deploy/jjc 下以 Compose 和 systemd 定期核对清单，每个有配置的账号独立运行，启用且验证后启动四槽。按稳定编号分配独占主备节点，部署层使用本机 Mihomo 和订阅，容器回环代理，通过环境变量接入，故障转移限网络异常。独立模式通过 Mongo 版本化验证任务关联对应容器，Bot 不再消费，保留通知和全局暂停。生产已有四节点分为两组，后续从订阅可用候选中分配，不足时阻止启用。校验依赖、内存、路由、告警及停用。
## Concrete Steps
双 Python 临时 Mongo 回归，校验生产文件和备份，排空任务、重启、检查每账号四个心跳。以同长度发布前后窗口比较角色及详情，异常按备份恢复源码。更新运行手册、验收、归档、基于 #56 创建 PR。
## Validation and Acceptance
验证 2→3→1→0 个账号、重排、关闭与禁用，不挪用其他账号额度。检查队列、错误和延迟，不预设提速。
## Decision Log
账号编号固定绑定，新增未验证账号不扩容。
## Surprises & Discoveries
现有请求数在角色结束汇总，不作为即时速度。
## Outcomes & Retrospective
生产已验证主备及双出口，两个容器共八槽。测速见 05-acceptance.md。
