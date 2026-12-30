## Purpose / Big Picture
让运维能区分请求超时、响应异常和真实授权故障，保持两个账号正常同步。
## Progress
- [x] 方案确认，线上清单 14，双账号 V2 运行。
- [x] 计划确认和回归测试
- [x] 实现、审查、上线、验收、归档与 PR
## Surprises & Discoveries
详情适配器可能重写错误字段，不能只移除返回值中的 401。抛异常路径也需要释放详情租约。
## Decision Log
绑定会话保留结构化中断原因，原有无绑定鉴权判断仍生效。采用固定接口名单并仅保留脱敏失败诊断，不记录请求正文、凭据或异常原文。
## Outcomes & Retrospective
双版本各 172 项和镜像内四项通过，双池上线且均在同步。详见 05-acceptance.md。
## Context and Orientation
从 #58 的 14026b8 开始，两个独立池各四个槽。私聊验证和后台请求共用 jjc_account_runtime.request。
## Plan of Work
修改 src/services/jx3/jjc_account_runtime.py 的 request、Session 及验证路径，区分真实状态、网络异常和解析异常。调整 src/services/jx3/jjc_match_data_sync.py 中断识别及原因展示，验证角色和详情租约释放。保留所有暂停范围、次数和间隔。
## Concrete Steps
先补模拟异常和临时 Mongo 用例，执行 Python 3.9、3.13 的 python -m unittest 回归，git diff --check 和 openspec validate jjc-request-diagnostics --strict。核对文件哈希并备份，逐池排空重载，另一个账号保持同步。异常时恢复旧文件，保留非发布暂停。核对双池进度，更新运行手册及项目上下文，归档并向 feat/jjc-pause-isolation 提交 PR。
## Validation and Acceptance
模拟超时、代理失败、无效响应、5xx、401、403、429 等，核对日志脱敏与退避策略。生产不注入失败，观察双账号各四个 Worker 和真实同步进度。
