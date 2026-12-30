# jjc-pause-isolation Specification

## Purpose
TBD - created by archiving change jjc-pause-isolation. Update Purpose after archive.
## Requirements
### Requirement: 按故障范围暂停
独立池 SHALL 在补槽、领取和请求前尊重各层暂停，管理员恢复不得越过其它保护。

#### Scenario: 单槽故障
- **WHEN** 同槽持续网络故障
- **THEN** 仅暂停该槽且重启不自动补槽

#### Scenario: 账号故障
- **WHEN** 02 的当前版本凭据明确失效
- **THEN** 02 全槽停止，01 继续同步，过期凭据更新并验证后按原规则恢复

#### Scenario: 全局保护
- **WHEN** 全局限流、范围不明的访问拒绝或人工全局暂停
- **THEN** 所有槽停止请求且局部恢复不能解除保护

### Requirement: 私聊管理
Bot SHALL 仅允许管理员私聊查询和控制账号及槽位，异常告警不得泄露凭据。

#### Scenario: 定向恢复
- **WHEN** 管理员恢复指定槽
- **THEN** 仅清除指定槽暂停并提示仍生效的上层保护
