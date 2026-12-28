## ADDED Requirements

### Requirement: 双账号状态隔离
系统 MUST 按账号和授权版本处理同步结果，尊重全局暂停。

#### Scenario: 旧请求晚到
- **WHEN** 已验证更新后收到旧版本过期错误
- **THEN** 新版本保持原状态且其他账号不暂停

#### Scenario: 网络不可用
- **WHEN** 固定出口连接超时
- **THEN** 记录网络错误且不要求重新登录

### Requirement: 人工授权与恢复
Agent MUST 只显示授权范围内的账号状态，服务端验证新授权后方可恢复。

#### Scenario: 已完成人工滑动
- **WHEN** 用户已登录但服务端没有有效的新授权
- **THEN** 对应账号仍待授权且不领取任务
