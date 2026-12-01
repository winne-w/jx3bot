# 身份语义校验与逐人执行上下文

## 原因与修复边界

现有jjc_ranking.py的_identity_guard把身份字段与updated_at/profile_observed_at/role_info_updated_at/global_role_id_refreshed_at等观察元数据混为同一个tuple；_query_ranking_member_with_local_fallback在查询完成后与整榜起点identity比较，因后台同步的普通观察更新丢弃成功心法。query_now_outcome也接收整榜旧identity，在共享执行锁等待后仍将旧locator用于本次执行。修复需同时处理比较语义和比较时点。

## 1. 分离身份、资格、观察与结果

身份语义指纹保留_id、identity_key、数字global_id、查询global_role_id、server/name/zone、game_role_id/role_id，按已有命名空间及严格类型规则比较。数字G和SK01不互换，不将bool/哨兵或模糊名字归一化为合法ID。真实字段不一致继续停止，不把新定位静默替换到原榜成员。

updated_at、profile_observed_at、role_info_updated_at、global_role_id_refreshed_at及role_info_observed_match_time等观察时间不作为身份变化的直接依据。不能把所有metadata一概忽略：role_info_source、global_role_id_refresh_source等若影响当前定位授权，应调用现有定位资格规则单独复验；资格丢失不能保留canonical绑定或写权限。保留现有来源证明，不从同名画像补授权。

scope、缓存有效期、kungfu_id目录映射、publish_version、generation/token/lease与display包同代绑定继续使用既有协议，独立于上述身份语义比较。新增规则不允许把合法心法结果与另一代display包拼接。

## 2. 每人执行前重读，锁内再次重读

整榜开始只冻结榜单rank/score/name/server/zone/game_role_id、scope、anchor和功能开关，不把整个身份画像副本作为数小时后的比较基准。

轮到缺缓存角色时，按原有identity _id只读重取当前身份并检查原榜约束、数字G及查询定位/资格；没有原identity时继续原无绑定查询与独立personal规则，不凭名字新建关联。若真实定位或资格已变化，明确未知，不追新名/新服偷偷接续。

若同一身份的后台合法缓存此时已可用，直接复用，保持实际verified_at/source/publish_version与fresh/stale，不伪装成本轮live成功，不触发新的队列代次或外呼。

仍需外呼时，query_now_outcome取得既有执行锁后再重读并复验一次；期间若后台已完成同一角色刷新，也复用合法缓存。否则用这份新读取的身份建立本角色执行上下文，再依原协议预留generation/lease并查询。锁内只做有界本地读取，不新增外部重试。

## 3. 成功与兜底按本次上下文复验

outcome携带本次实际执行身份的语义指纹、scope及结果版本上下文，ranking侧不再拿整榜起始观察时间否决它。实时成功仍要求当前身份/资格与本次执行相容，结果来自同一角色、合法心法、有效scope和已确认发布；查询过程中真正改变G、定位或资格时丢弃该结果。

失败只按既有可兜底状态进入本地历史；完成历史读取后同样复验身份语义与资格。scope/租约/版本完整性、身份冲突、发布不确定、鉴权和429不能被新guard掩盖。personal分支沿用独立原榜SK01证明、预算、双读与无写权限，不能借本次修复升级为canonical身份。

## 4. 观测与异常原因

记录非敏感结构化原因：真实身份字段变化、定位资格变化、仅观察元数据变化而接受、锁前/锁内缓存复用、查询等待/执行耗时。对字段变化只记录字段名与名次/本轮关联号，不写原始G、SK01、账号、token或payload。读取失败仍明确失败，不等同于身份真实变更；前台统计不得将缓存复用计为新live调用。

## 涉及模块

主要修改src/services/jx3/jjc_ranking.py、src/services/jx3/jjc_kungfu_refresh.py及专属集成测试。纯身份语义比较和资格适配集中放在可共同调用的领域辅助模块，避免两处继续维护不同tuple。singletons仅在依赖装配确有需要时调整；无集合、索引、TTL、配置或上游请求格式变更。同步PROJECT_CONTEXT、正式jjc-ranking规格、runbook与验收记录。

## 验证与上线验收

先以当前代码确认负例，再实现：分别只改四种观察时间、画像观察比赛时间、后台成功发布新缓存，合法同身份结果都保留；改G、SK01、区服/名称/局部ID、identity_key或定位资格仍拦截。缓存scope错、过期、类型/目录/版本不合法不能复用。

用事件屏障制造真实交错：角色在锁外等待时被后台更新，锁内获得执行权后复用；HTTP/历史读取期间仅观察更新仍成功，真实身份变化仍未知；更高代次竞争、scope切换、租约丢失、发布不确定以及超时晚到401/403/429仍保持既有停止边界。验证本人包/normal队友与V1/V2冻结合同不变。

补1000人整轮脱敏回放，包含578个初始缓存缺失及持续后台观察更新；元数据变化不能制造identity_changed，实际身份冲突必须保持未知，成员与五态计数守恒。记录锁等待、外呼次数及缓存复用，不能以所有角色直接返回mock成功代替并发链路。Python3.9/3.13、隔离Mongo与独立功能/安全静态review后发布。

生产先对最新榜只读核对可恢复集合，再按新默认统计验证；比较真实身份冲突与观察更新误判的数量、合法结果保留率、外呼及等待耗时。不给272人全部恢复或恢复到967的预承诺。旧结算快照不覆盖；如需修复已有711快照，另行确定受控重算/新增快照口径，不自动执行。

## 回滚

以精确文件allowlist恢复本轮行为，保留已上线personal_history和原v1/v2 reader。数据库与旧快照无需迁移或删除；不通过关闭身份校验、放宽身份关联或无限延长缓存有效期止损。
