# 总体方案：身份先验证，心法再兜底

状态：R3已获用户授权实施、测试、review、生产发布及提交PR，执行计划见tasks.md，实际验证和交付状态见test-plan.md、acceptance.md及后续delivery.md。两个子方案共用一次排名统计的冻结上下文与身份验证结果；设计评审不替代独立代码评审或生产验收。

## R3：将当前定位与历史身份事实分开

根据用户说明及同一SK01个人历史实时回放，转服并改名与本服改名必须作为不同变化处理。展示名只按显式server去掉末尾`·server`，保留完整`@...`；不能把@后内容当当前服务器或自动剥掉。数字global_id在本次三个事件中相同，而本服改名局部role_id未变、转服事件role_id变化。

系统区分两种检查：建立“当前榜单→数字身份”关联仍需独立强证据；关联已建立后读取该数字身份的历史局，不再要求旧server/name/role_id等于当前榜单。历史时点的名字、服务器和role_id是比赛事实，合法变化不是identity_conflict；只有同场原始证据自相矛盾、数字身份冲突或当前证明失效才拒绝。历史别名不得倒过来授权当前身份或当前API查询，也不回写主画像。

同理，显示名变化本身不使已验证同一数字身份的合法心法缓存过期；缓存是否可用仍由原有scope/版本/时效决定。只有名字变了时不清缓存、不重置同步进度或心法投票窗口；数字身份尚未证明相同，则仍不能跨弱身份复制缓存。历史alias只作为带match_time的证据引用保留，不新建无限别名数组或把旧名字注册为永久当前查询入口。

另一项实测纠正：原始detail可将role_id/global_role_id留空，数字身份由原始replay提供；不能把本地merge补过的detail当成第二份独立数字身份来源。history请求参数的SK01、history每条记录中同名但各局不同的字段、replay玩家数字global_role_id必须分别解析，不能因字段同名混用。

## 采用的数据流

榜单原始定位（zone/server/name/gameRoleId及已有强ID）→ 原有安全身份解析及合法缓存 → 缺失者逐人直接查询 → 对仍缺失者独立验证数字global_id → 本地胜场推断 → 一次性生成排名统计及其证据。新增身份验证不是热缓存的额外强制上游步骤。

缓存优先路径维持已有可用结果本轮冻结、冷榜按名次逐人直接查询的既有约定。有效缓存命中不因新增验证触发额外上游调用；已有缓存命中前仍须满足现有身份安全校验。新增关联主要处理身份缺失、冲突及本地兜底定位，不按同名强行改变既有严格解析。

## 两项能力的边界

| 能力 | 输入 | 输出 | 不允许的旁路 |
|---|---|---|---|
| 身份验证 | 原始榜单定位、既有强身份、索引查询得到的原始证据 | 本轮 verified_identity 或 unresolved/ambiguous/upstream_error | 同名、同心法、缓存键自身不能证明同一角色 |
| 心法兜底 | verified_identity、所属赛季、固定anchor、可用本地对局 | 本轮 local_history 心法及样本时间/来源 | 不按名字扫局，不把旧局时间改成now，不向权威实时缓存写入 |

本轮验证结果是请求内的小结构，不增加常驻对象或持久关联表。证据随新生成快照冻结；后续统计重新验证，不能把历史快照当作当前映射永久有效的证明。将榜单原始定位、历史对局定位、当前可外呼定位分开表达；只有已验证当前请求组合可用于实时查询。历史证据只授权读取该数字身份的历史，不授权任意修改角色主画像。

## 存储与兼容

不新增Mongo集合，不迁移/删除原始对局，不往role_identities.jjc_kungfu写本地推断。新增快照成员可选 `ranking_identity_evidence`、`kungfu_history_evidence`、`kungfu_fallback_reason`，在冻结成员字段白名单、深复制、BSON大小校验、revision计算及序列化中一并维护。原始榜单game_role_id保持不变；若获得合法数字身份可补充快照global_id，但不能把历史role_id覆盖为榜单当前查询ID。

新增 `kungfu_freshness=local_history` 仅用于统计结果；实时缓存的 KungfuPolicy.evaluate 与fresh/stale TTL不变。范围计数扩展local_history，满足 fresh+stale+local_history+unknown=total；保留原cache coverage含义（仅fresh/stale占比），另加classification_coverage表示所有已分类成员占比。旧快照缺新字段按0处理。API、网页和QQ同时解释两种覆盖率，不能悄悄把缓存命中率改成心法可识别率。

上述四项计数守恒针对新算法生成且成员元数据完整的快照。旧快照缺local_history计数按0兼容，但缺freshness的旧已知成员不能伪造fresh或unknown：若同一冻结成员集无法还原cache coverage，公开纯聚合输出该覆盖率未记录/null（不从另一版本summary拼回），classification coverage仍可按found及规范心法计算；缺少必要字段的旧分类也按旧契约保留，不追改旧revision。

内部证据与公共输出分别列白名单：内部保留ranking_identity_evidence的定位、canonical id、输入摘要和三组回放集合摘要；公开成员只增加kungfu_source、kungfu_freshness、kungfu_acquisition、fallback_reason及经裁剪的kungfu_history_evidence（算法、窗口、observed_at、样本数/票数、至多10个match_id）。不公开完整source_locator、canonical身份ID、原始响应或其他参赛者集合。

实现须提取共享的成员分类revision字段函数：保留现有rank/name/server/score/kungfu/kungfu_id/lane/global_id/display binding等基线，再为新成员显式包含来源/时效类别、两类证据、fallback reason、算法及观测时间。build_frozen_view、存储repo legacy重建/校验、equipment_view_revision、公共派生缓存键使用同一契约。只有确实存在的新字段才加入新指纹，旧文档按旧规则验证，不因补null改变旧revision。内部member_revision与equipment_view_revision绑定到同一份冻结证据；任何影响分类/身份/来源的变化均不能在热缓存中沿用旧版本。

两个排名网页入口必须保持一致；原perf工作树已有未提交页面改动属于其他任务，本次在独立工作树实现，不复制或修改该工作树页面。生产存在同日独立样式补丁，发布仅叠加本次定向hunks，并同步public/jjc-equipment-view.js。相关schema/validator允许旧文档缺少新字段；新文档证据、选定心法和两个revision必须一致。动态装备覆盖仅更新原有装备内容，不回写或推翻冻结心法。根据新增global_id重新走现有装备资格校验，不能继承旧身份的display_packet或把未知装备视为紫武。

## 与现有身份恢复机制的衔接

保留 jjc-role-identity-recovery 的原始indicator+replay验证、完整CAS、历史归档和严格画像保护。新增统计关联不能放宽 `_ranking_compatible` 或给通用upsert新增force权限。对于服务器/名字变化的主画像迁移，仍返回待专项恢复；本方案只建立可审计的本轮只读关联。旧自动恢复开关关闭时不得借新增逻辑执行ID替换。

本地兜底与实时query_now分别处理。query_now失败只结束本次实时尝试，随后仍可用已有独立验证身份读取本地历史；reservation_failed/身份改变/版本完整性错误不能被“有本地局”掩盖，属于完整性失败时该角色不使用旧验证结果。普通403/429/超时若未改变身份，可进行零外呼本地兜底，但本轮禁止因此再次探测上游。

## 实时尝试的结构化结果协议

原query_now返回Optional，不能实现上述失败分流。本次实现内部窄接口 `query_now_outcome`，从_execute、_publish到预留/确认/回读逐层保留明确状态；旧query_now作为兼容wrapper，仅success返回旧结果，其余保持原Optional行为。禁止从日志、队列last_error或单纯None反推状态；CancelledError仍直接传播，不转换成业务失败。

| outcome | 后续行为 |
|---|---|
| success | 使用经过既有条件发布/同代次回读确认的实时结果，不以本地历史覆盖 |
| upstream_failure / no_kungfu / cooldown | 无身份变化时允许零外呼本地验证和兜底；auth/rate_limit后不再启动C桥接 |
| reservation_failed / integrity_failure | 明确运行错误，本轮该角色不兜底；保留原缓存及队列代次，不重建队列 |
| identity_changed / scope_changed / lease_lost | 丢弃旧请求证据；最多重新核验一次纯本地上下文，仍不稳定则未知，不重新抢租约绕过 |
| persistence_uncertain | 必须先按同scope/generation/定位回读消解；确认成功转success，不能确定则未知，不能用local_history掩盖 |

结构化结果包含受限reason_code、预留代次（如有）、身份关键字段before/after摘要及可复用原始请求上下文；不把凭据、原始整包或异常堆栈写进快照。此接口与纯实时兼容查询入口都是本次方案的必要改动，不是可选日志优化。

## 观测语义与主表事实源

只读核验的生产Mongo为4.4.30 standalone。新证据采用两次完整相关查询一致的观测语义，记录observed_from/to，不声称原子快照、期间从未变化或截止时点已收录了上游所有比赛。身份判重覆盖完整有界候选窗口；心法选场覆盖三流完整相关前缀及各流截止游标，不只重读首次选定的match_id。两次结果不等/未完成返回unknown。ABA或第二次查询后的迟到记录留待下轮重算；旧快照不随新局改写。若业务要求严格原子数据切片，须另立一致读基础设施方案，不能由本设计暗中承诺。

## 启用顺序与回滚设计

本次新增两个默认关闭的功能项：JJC_RANKING_VERIFIED_IDENTITY_ENABLED、JJC_RANKING_LOCAL_KUNGFU_FALLBACK_ENABLED。配置来自config及runtime白名单，文档同步README、README-Docker、runbook、database-design与PROJECT_CONTEXT。默认值不代表生产实际开关，生产状态以交付记录为准。

先上线兼容读取与展示，再在只读对照中分别校验身份关联、心法推断，之后开启方案二处理现有安全身份，最后按验证证据放开方案一的冲突恢复。方案二不依赖方案一开关：既有身份也必须通过A/B纯本地证明，缺证明就不用新兜底。关闭任一开关只停止新统计中的相应能力，不恢复旧画像、不删除已有快照。每轮开始冻结两开关值，运行中切换只影响下一轮；不允许一份快照混用启用前后语义。读兼容保留，确保关闭后仍能读取含新证据的快照。代码回滚最低版本是已支持local_history读兼容的版本；不能回滚到不识别新成员/统计字段的旧reader。若必须回退更旧版本，先制定并授权数据兼容迁移，不能删字段伪造旧统计。

历史结算榜如需修订，另行授权，使用有备份的显式重建，并先补设计“summary/equipment_view/details/revisions/cache失效”的完整发布协议。本方案首版只生成新快照，不能通过GET读取悄悄改旧榜。

## 验收与收益边界

固定33人诊断集离线复现，23名稳定身份应能进入本地候选判定；威龙、凌袂必须经原始回放和冲突检查后再计入。8名ID冲突者在缺上游证明时保持未知也是正确结果。新的近期胜场门槛、原始证据完整性和时间窗口可能使可采用数少于只读全赛季计数的25，不承诺99.2%或100%覆盖。

上线应分别报告身份已验证数、ID冲突数、来源为local_history的分类数、缓存覆盖率、总分类覆盖率、错误/超时和每轮新增外呼数。正确性先于覆盖率，未知必须带有明确可排查原因。

## 实施后的原始字段核验

最终生产只读样本存在六人共用同一非数值team描述、无team_id/teamId的形态；它不声明阵营。B、本地胜场及C复用同一解释，不用描述性队名提供身份或胜负证明；显式side ID、数值标签、类型及数字身份矛盾仍拒绝。技术交付完成见delivery.md，人工业务验收与PR合并独立。
