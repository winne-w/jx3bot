## ADDED Requirements

### Requirement: 排名补查以初始身份语义绑定采纳结果

新默认排名SHALL冻结初始身份语义和来源/保护状态，不因普通观察时间推进丢弃同身份合法心法。读取最新画像SHALL验证初始绑定，不追随变更后的G/SK01/区服名字或key。scope及发布完整性独立保持。

#### Scenario: 查询期间只有画像观察更新
- WHEN 后台只推进观察时间且身份、来源、既有保护状态和scope相容
- THEN 实时、本地及个人来源沿原证明规则采纳，不误报identity_changed

#### Scenario: 真实绑定变化或读取不可用
- WHEN 真实身份或来源/保护状态变化，或身份删除、读取失败/超时
- THEN 本轮停止相应采纳，原因区分真实变化与读取异常，不以新定位接续

### Requirement: 排名缓存复用保留强制查询意图

仅本轮允许缓存的缺失者MAY在锁前/锁内复用同初始绑定、冻结scope及当前时效合法的缓存；SHALL在预留前结束，保留cache来源/版本/时间。通用强制查询及关闭缓存SHALL保持原行为。

#### Scenario: 后台在等待期间补齐缓存
- WHEN 允许缓存的排名miss在预留前读到合法同身份缓存
- THEN 无新增外呼或generation，取得方式为cache，不拼接其他代display包

#### Scenario: 冻结scope发生切换
- WHEN 新增受控读取前后或锁等待期间scope不再匹配本轮
- THEN 停止，不为旧轮登记、查询新scope或转入历史成功兜底
