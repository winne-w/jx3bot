# 灰度记录

北京时间 2026-12-28，生产 19:31 初查全局暂停，4 个 full worker 均 paused，queued 12，syncing 0，近 30 分钟更新角色 0。暂停时间 14:54:04，原因含推栏鉴权 403。19:32:49 全局暂停解除，监控未操作此开关。19:38 复核 4 个 syncing，queued 7，近 30 分钟更新角色 11。两次均为瞬时快照，不能推断提速。

R1 使用 release 20261228-jjc-health-r1，仅新增三个文件，未重启，校验值及实际容器只读查询通过。Windows 单次心跳写入 tuilan_agent_health 并读回。用户后续缩为两账号。R2 发布前备份为 20261228-jjc-health-r2/before.tar，tar 比对一致。回退先停 Agent，核对现网与候选校验值，恢复该备份并验证 R1 清单。无需改队列或暂停开关。

R2 三文件 SHA256 一致，生产 Python 3.9.9 返回 ready、4 个心跳、01 legacy、02 unconfigured。Windows 运行 LocalOps 后 agent_online 由 false 转 true。MuMu 1.8.10.0 已启动唯一用户设备，打开推栏供本人操作。授权未验证，未启用第二消费者。
19:44 再读心跳年龄 12 秒，已跨越多个轮询周期。全局未暂停，10 分钟内 81 个不同角色有更新。仍是原有单账号的结果。

## 2026-12-29 动态监控清单生产验收

主线 5cca4aa，运行候选 83653b3。先启动新版 Windows 托盘，旧服务端心跳在线。发布 20261229-jjc-roster-83653b3 在服务器备份 R2 三个文件并解压复核，通过原清单校验。仅更新 scripts/jjc_health.py、src/services/jx3/tuilan_account_service.py、src/storage/mongo_repos/tuilan_account_repo.py。无重启。新文件校验通过，兼容视图 revision 0 正常。

管理员提交 revision 1，01 legacy、02 disabled。服务端读回和两轮自动心跳确认 revision 1，心跳相隔约 30 秒。4 个 full Worker 有心跳，暂停为 false，窗口内有角色更新。Windows 托盘无错误输出。回退先停托盘，再比对 SHA256SUMS，使用 before.tar 恢复并核验旧文件，旧版不读取新清单。保持 Mongo 历史。

仅验收动态监控，HTTPS 路由未接入生产。无第二份已验证的服务端授权，未进行多账号真实外呼、出口切换或吞吐验收。02 的 disabled 仅为监控清单状态。本次不归档整个 change。
