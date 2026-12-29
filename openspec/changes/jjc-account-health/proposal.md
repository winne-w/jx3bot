## Why
竞技同步慢且单票据异常可能暂停整个队列。详见 00-requirement.md。

## What Changes
增加账号健康记录、独立消费者、Windows 提醒和可验证的授权恢复。保留旧配置。

## Capabilities
### New Capabilities
- jjc-account-health

## Impact
涉及 Mongo、同步服务、受限 API、Windows 和部署配置。

## 2026-12-29 范围补充
将授权更新单位扩展为每个账号独立的凭据和设备、平台、客户端配置。详见 01-solution.md。

首批两个账号，后续通过服务端清单增减，托盘按授权范围动态展示。
