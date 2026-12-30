# jjc-request-diagnostics Specification

## Purpose
独立推栏账号池需要在请求异常时保留实际 HTTP 状态、传输异常类型及请求上下文，避免把本地中断误判为票据过期，同时保持现有的暂停规则与安全回队机制。
## Requirements
### Requirement: 真实请求异常诊断
独立同步 SHALL 区分真实 HTTP 状态和本地中断，保留原有三级暂停和退避机制。

#### Scenario: 网络失败
- **WHEN** 请求未收到响应
- **THEN** 记录脱敏异常类型、耗时、接口、账号与 Worker，不合成 401，释放租约并按原策略退避

#### Scenario: 上游响应
- **WHEN** 收到非正常 HTTP 状态或解析失败
- **THEN** 保留真实 HTTP 状态并区分响应异常和鉴权拒绝，不泄露凭据或原文
