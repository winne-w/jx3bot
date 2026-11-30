# 提议规格 delta：排名身份验证与本地心法兜底

状态：R3已授权实施的规格delta，技术验证和生产发布已完成，已同步规格基线；人工业务验收与PR合并由owner处理；实际进度见本change的tasks/test-plan/acceptance。

本delta仅适用于默认当前榜新生成的统计，且按开关启用；显式历史tag和读取已保存快照不启用新算法。心法表示采集时可观察的近期心法，不声称严格归属结算周。

## ADDED Requirements

### Requirement: 排名历史查询必须先验证数字身份

系统 MUST 在新统计按历史对局分类之前，证明原始榜单定位与数字global_id的关联。系统 MUST 保留榜单原始ID；只读关联 MUST NOT 放宽全局同名匹配或授予主画像写权限。

#### Scenario: 同role_id原始回放可证明身份
- WHEN 原始回放唯一玩家role_id、服务器、规范名称与榜单相符，区服及已有强ID无冲突
- THEN 允许以该玩家数字global_id读取本轮历史，并冻结证据引用
- AND 旧服旧名画像不得替代榜单定位发起外呼或被直接覆盖

#### Scenario: 同名但ID冲突
- WHEN 仅能找到同服同名对局，榜单ID与回放ID不同且没有完整独立映射证明
- THEN 保留unresolved，不按同名、同心法或缓存键补全身份

#### Scenario: ID变化后的跨回放集合证明
- WHEN 本轮榜单定位indicator验证SK01，且该SK01的history提供3场不同完整3v3比赛
- THEN 只有三场原始replay的6人数字身份集合交集恰好一个、且无强ID冲突时允许只读关联
- AND history仅返回一个match_id或交集含固定队友多值时不能按同名挑选目标

#### Scenario: 转服改名与历史名字
- WHEN 数字全局身份关联已经得到独立验证，历史局保留转服前或改名前名字、服务器及局部role_id
- THEN 历史局按该数字身份及该局自身定位校验，不要求等于当前榜单定位
- AND `·server`仅表示该局所在server，`@...`仍为角色名文本，不能反推当前服务器

#### Scenario: 原始详情ID缺失与同名字段不同语义
- WHEN detail玩家ID为空而原始replay提供完整数字身份，或history item的global_role_id与请求SK01不同
- THEN 缺失字段不作为矛盾，允许原始replay提供身份依据，但不能把merge派生ID作为另一份独立证明
- AND 请求角色SK01、history item字段和replay玩家数字ID按来源分开解析，不能互换

#### Scenario: 证据截断、上游失败或并发更新
- WHEN 候选未穷尽、403/429/超时、或身份/源证据发生冲突变化
- THEN 明确返回未完成、上游失败或身份变化，不能伪装not_found或已验证

### Requirement: 心法缓存失败后使用可审计的本地统计兜底

系统 MUST 保留合法缓存优先及缺失者逐人直接查询。直接尝试失败后，系统 MAY 使用已验证数字身份的当前快照赛季3v3本地胜场，按照统一版本规则分类，MUST NOT 按名字读取对局。

#### Scenario: 有合格本地胜场
- WHEN 固定anchor前14天与赛季交集内，权威标识可定位的原始主表已收录最近10场胜场，经两次完整相关观测一致，至少3票且严格过半支持同一合法心法
- THEN 本轮返回found=true、source=local_match_history、freshness=local_history并记录比赛观测时间
- AND 不写权威实时心法缓存、不修改其verified_at、publish_version或队列generation

#### Scenario: 没有可靠多数或读取不完整
- WHEN 仅负场、样本不足、平票、原始证据冲突或有界读取未完成
- THEN 返回具体原因并保持未知，不通过剔除坏票或忽略扫描上限制造成功

#### Scenario: 实时失败类别不同
- WHEN 实时尝试出现上游失败、身份变化、版本完整性错误或不确定发布
- THEN 内部结构化outcome明确区分允许本地兜底、重新核验和禁止兜底；不确定发布先按原scope/代次回读
- AND 不能从None、日志或旧队列错误猜测失败类别，取消直接传播

#### Scenario: 原始主表与投影不同
- WHEN 参与者投影缺少新胜场、其胜负或心法已过时
- THEN 以主表三流完整相关候选前缀及截止游标为选场依据，投影仅提示
- AND 严格核对目标同队won为True，原始冲突不通过剔除样本制造多数

#### Scenario: 改名转服前的胜场
- WHEN 窗口内多场对局的数字身份相同而名字、服务器或局部role_id不同
- THEN 在当前身份关联已被验证的前提下保留合法旧局，不因变化重置窗口或丢弃样本
- AND 原始detail ID缺失时只允许用同场replay数字身份及同场唯一历史定位连接，不能按当前名跨局匹配

#### Scenario: 数据观测并非原子快照
- WHEN 在Mongo4.4 standalone进行两次主表观测
- THEN 明示observed_from/to及两读摘要，不承诺原子快照、期间从未变化或上游全量
- AND 结果不等或不完整返回未知，第二次读后迟到局留到下轮重算

### Requirement: 历史推断与缓存覆盖率分别展示

新算法快照 MUST 满足fresh+stale+local_history+unknown=total；cache coverage保留fresh/stale语义，classification_coverage统计全部已分类成员。系统 MUST 兼容缺新增字段的旧快照，无法由同一旧成员集还原缓存时效时标未记录、不伪造fresh。系统 MUST NOT 因读取或后台刷新修改已发布快照。

#### Scenario: 本地推断被采用
- WHEN 新快照包含local_history成员
- THEN QQ、HTTP和网页均保留来源及样本观测时间，统计与冻结成员、revision一致
- AND 动态装备覆盖不得修改冻结心法或继承冲突身份装备

#### Scenario: 共同描述性队名不代表阵营
- WHEN 六名回放玩家均有相同非数值team描述且没有显式team_id/teamId
- THEN 不能把这段描述当作单侧阵营声明，仍用原始详情及同场身份连接验证所属队伍和胜负
- AND 数值side、显式side ID、不同标签的矛盾及原始类型/数字身份冲突仍拒绝

#### Scenario: 部分历史对局不能毒化其他完整身份见证
- WHEN 同一窗口候选含少于3+3人的详情或少于6人的回放，其他对局有完整且一致的原榜定位见证
- THEN 部分局的所有可见原榜定位数字身份仍纳入唯一性判定，所有可比较强ID、定位、类型及队伍矛盾仍拒绝
- AND 部分局本身不能授权身份，只有其他完整见证可授权；仅有部分局返回evidence_incomplete
- AND 部分局继续纳入两次完整相关观测和指纹，不能通过直接跳过记录隐藏不同数字身份

#### Scenario: 部分胜局不能被删除以补足更老胜局
- WHEN 最近10胜候选前缀含阵容资料不齐的原始记录
- THEN 按后续已批准的jjc-partial-match-target-kungfu口径：目标本人记录可信则该局正常计入；目标本人缺失、心法/胜负不足或现存证据矛盾时未知，不能删除坏票后纳入第11胜
- AND 不补造缺失玩家、不以部分阵容授权身份；旧阶段“人数不足即未知”的发布事实保留在当时交付记录，新规则及上线状态见后续change

#### Scenario: 原榜在线定位没有角色或指向别的身份
- WHEN 原榜定位indicator返回空role_info，或返回的name/server/zone/role_id与原榜定位不一致
- THEN 分别保持identity_unresolved或identity_conflict，不以候选旧SK01/同名数字G继续个人history桥接
