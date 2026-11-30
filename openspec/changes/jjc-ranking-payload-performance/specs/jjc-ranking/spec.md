## ADDED Requirements
### Requirement: 兼容的精简bootstrap
系统 SHALL 保持原contract=2请求的完整统计；显式omit_statistics=true时仅V2省略派生统计，legacy保持原始完整数据。
#### Scenario: 新页面读取V2
- WHEN 请求精简bootstrap
- THEN 从equipment_view重算页面及导出所需统计，避免重复传输
### Requirement: 条件装备轮询
系统 SHALL 在每次资格/绑定验证成功后，比较expected_view_revision；相同时返回unchanged与空view，仍传递撤销/停用/退役/reload状态。错误 SHALL NOT 转为成功未变。
#### Scenario: 热缓存资格变化
- WHEN 最新榜单或赛季/成员/来源/绑定发生变化
- THEN 不因内容缓存热命中而绕过核验
### Requirement: 有界读端缓存
系统 SHALL 有界缓存已验证冻结视图及派生结果，缓存失效后重读；大对象计算不得长期阻塞事件循环。
#### Scenario: 客户端和缓存隔离
- WHEN 调用方修改返回内容
- THEN 后续读取及其他请求不受污染
