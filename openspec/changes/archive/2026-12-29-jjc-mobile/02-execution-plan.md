# Purpose / Big Picture
手机用户可在不同角色和对局间逐层往返，保留主列表状态。

## Progress
- [x] P0 四个入口接入 jjc-mobile.js 和 jjc-mobile.css，分层管理返回、全屏与安全区。
- [x] P1 对局卡片折叠、说明抽屉、近期分页、重试及历史恢复。
- [x] P2 排名卡片、图表和筛选窄屏重排。完成 Chromium 验证及桌面回归。

## Surprises & Discoveries
加载中返回需保留角色请求，前进后才能展示响应。无图装备提供文字入口。

## Decision Log
仅在 700px 及以下新开移动视图，复用原渲染和接口，主执行者负责测试、实现、复核。

## Outcomes & Retrospective
见 05-acceptance.md。未上线，实机手势和刘海安全区待真机验证。
