# JJC 排名与对局查询

## Purpose

定义 JJC 排名展示和角色已同步对局查询的稳定口径，确保统计与赛季隔离行为可验证，并约束榜单身份关联、心法缓存、本地及个人历史证据和受控历史快照修复。
## Requirements
### Requirement: 已同步对局按当前赛季隔离

系统 MUST 仅返回 `season_id` 与当前 `config.CURRENT_SEASON` 精确匹配的角色已同步 3v3 对局。

#### Scenario: 新赛季查询历史角色
- **WHEN** 当前赛季配置已切换且角色有历史赛季投影
- **THEN** 历史赛季投影不出现在 `synced-role-matches` 的分页结果中

### Requirement: 推栏峰值详情使用统一统计口径

系统 MUST 使用与峰值分布卡一致的时间范围和排名口径生成展开详情。

#### Scenario: 查看十四日游戏最高分详情
- **WHEN** 用户展开统计页中的峰值排行
- **THEN** 展开列表与对应分布卡使用相同的候选集合和分数定义

### Requirement: 角色近期对局与心法对阵只展示当前赛季

系统 MUST 在排名角色弹窗、角色对局列表及心法对阵查询中排除当前竞技场开赛日期之前的对局。边界使用 `config.CURRENT_SEASON_START` 对应的北京时间零点；近期历史缺少比赛时间时 MUST 不作为本赛季对局展示。隐藏历史记录 MUST 不删除旧赛季数据，也不改变已保存的历史排名快照。

#### Scenario: 上游历史一页同时包含两个赛季
- **WHEN** 历史接口按时间倒序返回当前赛季及上一赛季的对局
- **THEN** 仅返回本赛季记录，且停止继续翻阅旧赛季
- **AND** 尚未到达赛季边界时，翻页游标按上游原始记录数推进

#### Scenario: 赛季切换后命中近期缓存
- **WHEN** 近期缓存缺少赛季标记，或缓存赛季名称、起点与当前配置不一致
- **THEN** 不复用缓存，重新获取当前赛季记录
- **AND** 相同赛季缓存读取时仍过滤记录时间；定时预热使用与实时查询相同的赛季及分页规则

#### Scenario: 心法对阵查询时间范围跨赛季
- **WHEN** 查询区间包含竞技场开赛日期之前的时间
- **THEN** 在仓储统计与分页前将起点限制为当前赛季边界
- **AND** 完全属于上赛季的时间区间返回空列表和零统计

### Requirement: 每轮排名统计触发角色重新同步

系统 MUST 对每轮排名统计范围内的有效角色提交独立同步请求；同轮去重不得抑制下一轮刷新。心法未知 MUST NOT 阻止身份有效角色入队。

#### Scenario: 角色冷却、完成或失败
- **WHEN** 新一轮排名统计包含 cooldown、exhausted 或 failed 角色
- **THEN** 该角色立即进入 queued，不等待角色 next_sync_after
- **AND** 其最新排名批次位于普通待处理队列之前

#### Scenario: 角色已排队
- **WHEN** 新一轮排名统计包含 queued 角色
- **THEN** 更新同一条任务至最新排名批次队首段，不重复建任务

#### Scenario: 角色正在同步
- **WHEN** 新一轮排名统计包含 syncing 角色
- **THEN** 保留当前租约，持久化最新待重排请求
- **AND** 当前执行释放或租约恢复后，合并请求使角色再同步一次

#### Scenario: 同轮重复触发及复用缓存的下一轮
- **WHEN** 同轮即时入口、保存入口或多个统计分组重复包含同一角色
- **THEN** 只提交一个有效请求
- **AND** 下一次实际统计即使 cache_time 相同也可重新提交

#### Scenario: 禁用、全局暂停及仅读页面
- **WHEN** 角色 disabled、系统全局暂停或用户仅读已保存快照
- **THEN** 分别保持禁用、暂停执行或只读行为

### Requirement: 最高分排名不得跨越快照所属赛季
系统 MUST 将最高分候选对局时间范围限制为最近十四天与快照所属赛季的交集，再按角色取最高分、排序和截取。game/tuilan、来源计数、分布和详情 MUST 使用相同范围。

#### Scenario: 新赛季未满十四天
- **WHEN** 同一角色同时存在上赛季高分和本赛季低分
- **THEN** 只用本赛季最高分参与重新排名
- **AND** 仅有上赛季比赛的角色不进入本赛季榜单

#### Scenario: 旧缓存或查询超时
- **WHEN** 当前赛季 done 结果缺少/不匹配 season_bounded_v1 元数据，或缓存查询发生应用/数据库执行超时
- **THEN** 不返回旧跨季结果，按已核实的赛季窗口只读聚合
- **AND** 读取列表和心法详情使用统一编排

#### Scenario: 历史赛季与写入失败
- **WHEN** 读取旧赛季已存 legacy 或带持久化赛季边界的结果
- **THEN** 保留其历史视图，不套用当前开赛日期
- **AND** 未知历史边界不猜测重算，生成或写入失败不覆盖原有效结果、不报告成功

#### Scenario: 定向存量重建
- **WHEN** 使用重建工具选择当前配置赛季
- **THEN** dry-run/verify 仅读取，apply 前验证全部选定快照的所属赛季，并按同一窗口重建两类分数
- **AND** 每个已发布排名项时间合法、名次连续、角色唯一，任一失败返回非零退出码

### Requirement: 心法查询不使用 JX3API 兜底

系统 MUST NOT 在推栏心法查询未成功时请求 JX3API，或从 JX3API 竞技历史中提取心法。系统 MUST 保留合法本地胜场推断的身份、赛季与胜场约束，以及既有缓存读取规则。

#### Scenario: 推栏失败或身份不可用
- **WHEN** 榜单失败、角色未匹配、缺少查询身份、推栏返回空心法或抛出异常
- **THEN** 不请求 JX3API，直接尝试现有本地当前赛季胜场推断
- **AND** 本地没有合法结果时心法保持未知，不覆写已有有效缓存或伪造成功

#### Scenario: 已有缓存或推栏查询成功
- **WHEN** 原有规则允许复用缓存，或推栏成功返回心法
- **THEN** 按原有路径返回资料，保留成功资料的武器、队友和近期缓存预热行为

#### Scenario: 未知心法与普通竞技查询
- **WHEN** 有效排名角色最终心法未知
- **THEN** 不因此取消身份有效角色的正常同步资格
- **AND** 独立普通竞技查询可继续沿用既有 JX3API 能力

**可选的榜单身份验证与本地历史心法（2026-11-30）**

以下契约仅在两个新增默认关闭开关按各自范围启用时生效；关闭时保留此前兼容流程。生产已按用户授权开启，仅影响此后新统计，旧结算榜不重写。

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
- THEN 按目标本人判断：已验证数字身份在同场replay唯一出现且可唯一连接到detail、明确3v3模式、有效比赛ID/窗口/赛季、目标队胜负明确且胜场心法可信时，该局正常计入
- AND 目标本人缺失、心法/胜负不足或现存证据明确矛盾时仍保持未知，不删除坏票后纳入第11胜；已证明截止点之外的更老记录不影响本次样本
- AND 不补造缺失玩家，不把个人取样资格用于B/C身份授权或完整阵容统计

#### Scenario: 部分个人样本有明确来源标记
- WHEN 新口径产生本地心法分类
- THEN 使用recent_wins_v2/2及partial_roster_count、partial_roster_match_ids，部分ID为本次至多10个match_ids的唯一子集且长度等于计数
- AND 网页说明“含N场阵容资料不齐”，公开输出不含内部身份/定位/原包，reader继续兼容recent_wins_v1/1且不修改旧revision或历史快照

#### Scenario: 原榜在线定位没有角色或指向别的身份
- WHEN 原榜定位indicator返回空role_info，或返回的name/server/zone/role_id与原榜定位不一致
- THEN 分别保持identity_unresolved或identity_conflict，不以候选旧SK01/同名数字G继续canonical身份桥接
- AND 原榜同一行直接携带且独立校验的SK01可用于下文personal_history来源，但不生成canonical数字身份或写权限

### Requirement: 原榜本人历史独立分类
系统SHALL保留同一原始榜单行的真实SK01来源及绑定摘要，严格区分SK01与numeric G，冲突拒绝。正常良好结果优先；未知且无完整性/鉴权阻断时允许按原榜SK01直接读取个人history，无需旧局部ID indicator先成功。仅新默认统计触发。

#### Scenario: 本轮实时心法查询熔断
- **WHEN** 实时心法请求连续失败触发熔断，后续角色缓存及本地证据不足，原榜本人来源通过校验
- **THEN** 跳过实时心法请求，仍允许在既有预算内查询本人战绩
- **AND** 只用缓存、共享冷却、鉴权失败、限流或个人查询已停止时，不发起个人请求

#### Scenario: 固定队无法唯一交集
- **WHEN** 原榜SK01可信且个人history可取最近10胜，但回放交集包含多个固定队友
- **THEN** 以个人history独立判定心法，保留个人来源，不选择numeric G或授予当前身份写权

#### Scenario: 观察变化或坏本人记录
- **WHEN** 两次相关前缀不一致，或本人记录矛盾、不足且未证明范围结束，或请求触发暂停/取消/超时/预算
- **THEN** 该个人观测未知，不跳坏票补第11胜，不继续外呼绕过停止

### Requirement: 仅个人武器
系统SHALL先固定本人history最新胜场，同局按榜账号与本人历史server/zone/kungfu/mmr/won联合唯一连接目标，只加载目标装备，不展示队友。账号材料只用于该局连接，不作角色永久身份。

#### Scenario: 无当前display绑定
- **WHEN** 本人历史及最新胜场目标武器均可信，但无当前绑定或numeric G
- **THEN** 冻结并展示本人心法和武器，队友为空且明确未展示；正常其他角色保留原路径

#### Scenario: 最新目标或武器不足
- **WHEN** 最新胜场目标连接零个/多个或明确矛盾，或目标装备缺失/损坏
- **THEN** 本人心法可保留，武器未知，不借队友或更旧胜场装备

### Requirement: 独立冻结来源兼容与隐私
系统SHALL对personal_history单列来源/计数，缓存覆盖率仍只计fresh/stale，总分类覆盖率包含个人历史。可信本人武器计入装备比例及筛选。私有来源和packet受revision绑定，公开V1V2共用嵌套白名单，不输出SK01、账号、原包或snapshot引用；旧证据与revision可读。动态GET不外呼、退役/停用/撤销保持，旧榜不重建。行为撤销须保留已生成个人证据reader。

#### Scenario: 读取含个人历史证据的冻结快照
- **WHEN** 用户通过公开 V1 或 V2 接口读取包含个人历史证据的有效冻结榜
- **THEN** 系统单列个人历史来源，不将其计入 fresh 或 stale 覆盖率，且响应不得包含 SK01、账号、原包或私有快照引用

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

### Requirement: Verified locator token differences permit only independent local classification
The system SHALL reject live publication on an SK01 difference. Only a dedicated query_token_mismatch generated after complete consistent role ID, name, server and zone verification MAY continue to independently verified local evidence for this ranking result. Actual binding/scope/lease/integrity failures SHALL remain terminal. Newly accepted evidence SHALL NOT grant identity, profile or queue write authority.

#### Scenario: Same locator with a different query token
- **WHEN** the dedicated failure passes existing post-query fencing and complete local witnesses establish one matching numeric identity
- **THEN** the ranking MAY classify from existing historical samples with read-only evidence and without canonical display binding
- **AND** no new remote bridge, identity repair or live publication occurs

### Requirement: Current zone witnesses distinguish historical zone differences
The system SHALL require a complete exact current locator witness and uniqueness across every observed candidate. Historical zone differences MAY constrain that same identity without authorizing a current-zone witness. Missing identities, competing identities and within-match contradictory zones SHALL remain failures.

#### Scenario: One identity has current and historical zone records
- **WHEN** complete current-zone evidence exists and every historical-zone candidate provides the same numeric identity
- **THEN** classification MAY continue for this result only without modifying zone metadata or granting new writes

### Requirement: Accountless original-row histories classify only the role's kungfu
The system SHALL support accountless original ranking rows only when both same-row SK01 sources agree and complete twice-observed bounded history matches the frozen server, zone and score at its latest in-window record, whether won or lost. New strict proofs SHALL use schema version 2 with this latest_record separate from the latest winning sample used for kungfu votes and weapon selection. A losing head SHALL NOT count as a winning vote and SHALL precede all sampled wins in the existing time/ID ordering. Version 1 proofs retain their exact previous contract. An explicitly missing original local role ID SHALL be represented as null for personal-only histories without borrowing a profile ID; it SHALL use the same strict dual-source and latest-record checks. Numeric local identity proofs SHALL still require a valid original local ID. Existing account-bearing positive-ID provenance remains compatible. Accountless weapon repositories SHALL return unknown before any database read; readers SHALL reject accountless weapon packets containing weapon data or teammates.

#### Scenario: Role history is available but account fields are empty
- **WHEN** the independent same-row source and strict history conditions hold
- **THEN** personal kungfu is classified while weapon and teammates remain unknown
- **AND** numeric identity/current bindings/profile and queue write permissions are not acquired

### Requirement: Authorized snapshot repair preserves unrelated frozen evidence
An explicitly authorized administrative repair SHALL freeze the target and original ranking source, back up verified BSON, preserve every unaffected row, rebuild all statistics and revisions using the original anchor and atomically publish one guarded summary. It SHALL reject drift, reconcile uncertain writes and support guarded rollback. This exception SHALL NOT cause automatic historical rewrites by normal reads or workers.

#### Scenario: Repair this round's missing classifications
- **WHEN** the exact authorized unknown set is independently verified and candidate validation succeeds
- **THEN** only that set changes, the other frozen rows and independent peak/source records remain unchanged, and all V2 derived reads refer to the same new revision

### Requirement: 个人指标查询安全恢复 SK01
系统 SHALL 仅在开关开启、唯一数字身份与实时定位完整一致、仅 SK01 变化、双历史最近三局及分数一致、独立回放验证本人且二次指标稳定时，允许归档并条件替换 SK01。

#### Scenario: 同一角色更换历史标识
- **WHEN** 满足全部证据且新标识无其他归属，归档与条件写入成功
- **THEN** 当次查询返回已验证的个人指标，保留原数字身份和同步进度，后续查询不复用旧标识缓存

#### Scenario: 身份证据不足或竞争
- **WHEN** 存在歧义、证据缺失、超时、归档失败或快照已变化
- **THEN** 禁止强制迁移和发布未经验证的指标，保留原有错误处理

#### Scenario: 复用画像归档与变更流水
- **WHEN** 个人查询完成 SK01 替换并确认新归属
- **THEN** 系统 SHALL 保留写前画像并记录 token_rotated 事件，包含前后标识、数字身份、证据来源和比赛 ID
- **AND** 条件失配不得记成功事件，事件写失败须可观测，补记不得重复迁移或合并同局不同轮换

#### Scenario: 不符合触发范围
- **WHEN** 开关关闭、正常缓存命中或非个人指标入口
- **THEN** 不新增迁移探测或 SK01 写入

### Requirement: 个人战绩回归验证区分身份安全和缓存可用性

系统 SHALL 在个人指标和近期战绩回归验证中保留身份校验、并发保护及依赖失败时的行为约束。

#### Scenario: 个人指标缓存身份一致或冲突
- **WHEN** 读取完整绑定、原始响应一致、时效及赛季合法的个人指标缓存
- **THEN** 直接返回且不探测上游
- **AND** 缺少必要身份绑定或原始响应明确冲突时不得复用该缓存

#### Scenario: 写入期间角色身份已改变
- **WHEN** 个人指标写后复核发现身份变化
- **THEN** 当前查询不得将旧结果报告为成功，后续查询不得把旧绑定数据返回给新身份

#### Scenario: 临时争用解除
- **WHEN** 另一角色正在占用恢复许可且当前查询因争用失败
- **THEN** 当前角色不进入恢复失败冷却，许可释放后允许立即重试

#### Scenario: 近期缓存详情发生变化
- **WHEN** 身份和赛季一致的近期缓存命中
- **THEN** 按当前详情缓存补齐或清除摘要，身份或赛季不适用的缓存不得用于该角色
