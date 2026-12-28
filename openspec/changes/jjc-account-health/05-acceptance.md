# 灰度记录

北京时间 2026-12-28，生产 19:31 初查全局暂停，4 个 full worker 均 paused，queued 12，syncing 0，近 30 分钟更新角色 0。暂停时间 14:54:04，原因含推栏鉴权 403。19:32:49 全局暂停解除，监控未操作此开关。19:38 复核 4 个 syncing，queued 7，近 30 分钟更新角色 11。两次均为瞬时快照，不能推断提速。

R1 使用 release 20261228-jjc-health-r1，仅新增三个文件，未重启，校验值及实际容器只读查询通过。Windows 单次心跳写入 tuilan_agent_health 并读回。用户后续缩为两账号。R2 发布前备份为 20261228-jjc-health-r2/before.tar，tar 比对一致。回退先停 Agent，核对现网与候选校验值，恢复该备份并验证 R1 清单。无需改队列或暂停开关。

R2 三文件 SHA256 一致，生产 Python 3.9.9 返回 ready、4 个心跳、01 legacy、02 unconfigured。Windows 运行 LocalOps 后 agent_online 由 false 转 true。MuMu 1.8.10.0 已启动唯一用户设备，打开推栏供本人操作。授权未验证，未启用第二消费者。
19:44 再读心跳年龄 12 秒，已跨越多个轮询周期。全局未暂停，10 分钟内 81 个不同角色有更新。仍是原有单账号的结果。
