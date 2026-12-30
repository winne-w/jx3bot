## ADDED Requirements

### Requirement: 真实请求异常诊断
独立同步 SHALL 区分真实 HTTP 状态和本地中断，保留原有三级暂停和退避机制。

#### Scenario: 网络失败
- **WHEN** 请求未收到响应
- **THEN** 记录脱敏异常类型、耗时、接口、账号与 Worker，不合成 401，释放租约并按原策略退避

#### Scenario: 上游响应
- **WHEN** 收到非正常 HTTP 状态或解析失败
- **THEN** 保留真实 HTTP 状态并区分响应异常和鉴权拒绝，不泄露凭据或原文
