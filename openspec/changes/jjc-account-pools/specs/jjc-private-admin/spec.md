## ADDED Requirements
### Requirement: 按账号动态分配同步任务
系统 MUST 为独立模式每个有效账号固定分配四个 Worker，遵守总开关和全局暂停。
#### Scenario: 新增
- **WHEN** 已验证的账号启用
- **THEN** 自动分配四个独立槽位
#### Scenario: 禁用
- **WHEN** 账号停用或过期
- **THEN** 对应槽位收尾退出，不转移给其他账号
