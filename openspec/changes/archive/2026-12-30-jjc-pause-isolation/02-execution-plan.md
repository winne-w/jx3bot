## Purpose / Big Picture
让账号 02 的明确授权故障只暂停 02，让单槽网络故障只暂停该槽。手动全局暂停和上游保护优先。

## Progress
- [x] 确认三级方案，核实生产 01 V2 在线四槽，02 V1 禁用。
- [x] 确认执行计划，补充失败测试。
- [x] 实现分层状态、管理命令、告警和诊断。
- [x] 回归、审查、备份、上线观察、归档，PR 随归档提交。

## Surprises & Discoveries
scripts/jjc_pool.py 每两秒补齐已结束的任务，仅退出协程不能持久暂停。remote_probe 的诊断参数保留旧调用兼容。现有 expired 已隔离，forbidden 缺少证据判断具体范围。

## Decision Log
仅在独立池启用槽位策略。已确认同槽连续三次网络故障前两次退避 10、30 秒，第三次保持暂停至人工恢复，成功请求重置计数。明确过期沿用换票验证恢复，其他明确授权故障须管理员处理，范围不明的拒绝仍全局保护。

## Outcomes & Retrospective
双版本各 168 项通过，已上线并恢复 01 四槽，02 禁用，详见 05-acceptance.md。

## Context and Orientation
基于 #57 ac414e5。Mongo tuilan_rosters/main 保存账号版本和启用状态，jjc_sync_state 保存全局开关。Bot 接收管理私聊，独立容器每账号四槽共享凭据。

## Plan of Work
在 src/services/jx3/jjc_account_runtime.py 的 failure、record_failure、dispatch、Session 中区分来源、版本、槽号，使用原子条件写入，保存脱敏诊断。scripts/jjc_pool.py 补槽前检查暂停，jjc_match_data_sync.py 中断时核对租约归还。src/plugins/jjc_private_admin.py 和同名服务增加管理员私聊命令，notify 标出范围、时间、原因和恢复指令。

## Concrete Steps
先以模拟上游和临时 MongoDB 覆盖状态转换，再接入运行时和命令。执行 openspec validate jjc-pause-isolation --strict、双版本 python -m unittest 和 git diff --check。核对线上基线、备份变更文件，先更新禁用的 02 容器并确认不消费，再更新 Bot 和 01。仅在安全交接时重载，避免重复消费。若出现异常，恢复备份并保留已生效的暂停，不强行恢复。验收后更新运行手册和项目上下文，归档并向 feat/jjc-account-pools 提交 PR。

## Validation and Acceptance
模拟两个账号八槽，断言单槽退避与持久暂停、授权失效仅停四槽、全局限制全停、旧版本拒写、并发恢复、重启、管理员权限和脱敏通知。生产只观察 01 四槽继续完成真实同步及 02 零新增请求，不改票据或启用 02。
