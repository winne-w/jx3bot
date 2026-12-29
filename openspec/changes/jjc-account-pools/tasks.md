# 每账号固定四个 Worker
## Purpose / Big Picture
两个有效账号从共用四个槽位扩至八个，后续按有效账号数量自动调整。
## Progress
- [x] 需求与方案已确认，基线 63bac5f
- [ ] 先测后实现与回归
- [ ] 审查上线、等长测速和归档
## Context and Orientation
jjc_sync_worker_runtime 管理生命周期，jjc_account_runtime 按版本验证请求，jjc_match_data_sync 维护租约。保留原总开关及旧模式。
## Plan of Work
主执行者编写生命周期与路由测试并实现。每十秒核对账号，按账号编号和槽位创建稳定 ID。失效后在下一轮领取前退出，等待在途任务收尾。无账号也检查待发告警。保留网络及全局暂停机制。
## Concrete Steps
双 Python 临时 Mongo 回归，校验生产文件和备份，排空任务、重启、检查每账号四个心跳。以同长度发布前后窗口比较角色及详情，异常按备份恢复源码。更新运行手册、验收、归档、基于 #56 创建 PR。
## Validation and Acceptance
验证 2→3→1→0 个账号、重排、关闭与禁用，不挪用其他账号额度。检查队列、错误和延迟，不预设提速。
## Decision Log
账号编号固定绑定，新增未验证账号不扩容。
## Surprises & Discoveries
现有请求数在角色结束汇总，不作为即时速度。
## Outcomes & Retrospective
待生产验证。
