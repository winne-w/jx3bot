# jjc-private-admin Specification

## Purpose
管理员通过私聊维护账号清单，绑定受保护的服务器配置并查询同步状态。无需桌面确认，聊天不得携带敏感配置。
## Requirements
### Requirement: 管理员私聊入口
系统 MUST 仅允许已授权管理员从私聊管理推栏账号，拒绝聊天中的凭据。
#### Scenario: 群聊或普通用户
- **WHEN** 尝试修改清单
- **THEN** 不读写账号数据，不返回账号信息

### Requirement: 账号生命周期
系统 MUST 支持动态列表、新增、查看、绑定服务器预置配置、检查、启用、禁用及同步统计。
#### Scenario: 未验证账号
- **WHEN** 管理员新增账号后直接启用
- **THEN** 保持禁用并提示缺少的前提，不更改旧消费者
#### Scenario: 授权状态未知
- **WHEN** 管理员查询统计
- **THEN** 仅提供可验证指标，不宣称已完成真实授权
