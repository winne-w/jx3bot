## Context
完整设计见 01-solution.md。沿用现有同步状态机。
## Goals / Non-Goals
双账号隔离与可测性能。滑动验证由本人完成。
## Decisions
每账号独立 Worker，服务端以版本条件更新。Agent 只读取状态、写心跳。
## Risks / Trade-offs
官方授权渠道待核实。无有效授权则禁用该账号。
## Migration Plan
关闭开关发布，逐个替换，故障排空后恢复旧版。

## 2026-12-29 修订
以 01-solution.md 双账号请求配置章节为准。凭据与客户端资料整体核验、按版本切换。已发布的监控功能未变。
