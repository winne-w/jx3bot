# 方案验收用例与验证边界

用户已授权按R3实施、测试、review、生产发布及提交PR，执行计划见tasks.md。下列I/K编号保留完整验收目标；已经运行的实现验证单独记录在文末，未覆盖项不因设计评审通过而视为通过。

## 身份方案

| 编号 | 输入/故障 | 必须结果 |
|---|---|---|
| I01 | 现有字段相容但无原始验证证明/有严格可重放验证证明 | 前者不授予新fallback权限，后者A路径可复用；热缓存原路径保持零额外外呼 |
| I02 | 威龙/凌袂式同role_id、新服新名、旧画像 | 用原始回放数字身份验证本轮只读关联，不拼接旧定位外呼、不覆盖主画像 |
| I03 | 同服同名、榜单role_id与回放不同、上游403 | 保持未知；不能仅候选ID请求成功就算榜单ID已验证 |
| I04 | 本轮榜单indicator→同SK01 history→3场完整6人回放 | 数字集合交集唯一才关联；固定队友交集多值、空集、重复match、缺玩家、其他人缓存冒充history、强ID冲突均拒绝 |
| I05 | 跨区相同role_id/名字内部·/@后缀 | 校验zone与精确规范名，不串号 |
| I06 | 同role_id多数字身份、候选截断/超时 | ambiguous或scan_incomplete，不将第一条当唯一 |
| I07 | 校验期间主身份或原始证据更新/撤销 | 重新验证一次或未知，不保存旧关联 |
| I08 | 已验证画像后再次转服/改名 | 主画像保护仍生效，只读结果不获得写权限 |
| I09 | 历史indicator和replay局部ID相同但不同时点来源 | 不能拼成SK01→数字G证明；history membership也不能只按同名挑选6人之一 |
| I10 | 两次完整候选读之间新增/删除不同数字身份 | 集合摘要变化即未知；ABA与第二次读后迟到的观测限制明确报告，不伪称snapshot |
| I11 | 用户确认的布阵→布阵@绝代天骄→轴心事件链 | 区分转服并改名、本服改名；只拆·server，@后内容保留为名字，不按@内容推当前server |
| I12 | 当前关联已证明，历史名字/服务器/局部role_id变化但数字G相同 | 不判为身份冲突；当前证明前不能仅凭历史别名授权新榜单ID |
| I13 | history请求SK01固定而各条item.global_role_id不同 | 分开命名来源；item字段不作为角色稳定ID或下一页请求ID |
| I14 | 原始detail ID为空、replay完整数字身份 | 允许回放提供数字证明，不要求detail也有数字G，不把merge派生字段当第二份独立证明 |
| I15 | 纯改名只有旧名字回放，尚未证明当前榜单定位 | 不放宽为role_id/别名单独匹配；转独立C证明或未知，已有合法A/B不重复多场探测 |

## 心法方案

| 编号 | 输入/故障 | 必须结果 |
|---|---|---|
| K01 | 19个missing、4个expired诊断样本 | ID证据与窗口核查后进入投票；数量只报告实测 |
| K02 | 合法fresh/stale命中 | 原值冻结，零新增心法外呼，不用历史覆盖 |
| K03 | query_now业务失败/空值/403/超时 | 无新增上游恢复循环，有合法身份则本地兜底；保留失败原因 |
| K04 | 版本完整性错误或identity_changed | 不利用旧身份掩盖错误 |
| K05 | 仅负场/2胜/10场5:5/10场6:4 | 分别no_wins/insufficient/ambiguous/多数成功 |
| K06 | 新胜场尚未投影、投影胜而源负、投影心法过旧 | 主表独立选场，投影不能决定样本；严格won布尔校验，非法原始证据不删票制造多数 |
| K07 | 切季、未来局、无时间、比赛时间与保存时间不同 | 统一按固定anchor和所属赛季过滤 |
| K08 | 最近职业与全赛季累计多数不同 | 明确采用recent_wins_v1，不混用旧规则 |
| K09 | 连续两轮重复使用相同旧局 | observed_at保持比赛时间；仅本地fallback阶段相对该阶段开始前不新增generation/token/权威实时验证时间变化，前置实时尝试的合法预留另计 |
| K10 | 三流200候选、512KiB/角色、4MiB/批次、取消/超时 | 各流均越过第10胜排序键或全部穷尽才完整，否则incomplete；边界同key和混合BSON排序不得跳过 |
| K11 | 双读之间新增更近胜场/删除旧样本/修改负场成胜 | 全部相关候选前缀及游标变化进入指纹，不只是重读原10局 |
| K12 | 同一match多副本、原始won为字符串、非法类型/目录ID | 去重且严格拒绝矛盾；不让bool('false')成为胜局 |
| K13 | use_local=False且新fallback开关开 | 纯实时入口先行，旧history helper和save_kungfu_cache副作用零调用 |
| K14 | 周日23:59、周一00:01和03:00边界 | 采用采集时近期心法语义，03:00前周一局可进入；显式历史tag排除新能力 |
| K15 | 任意query_now失败分支/确认不确定 | 结构化状态贯通预留、执行、发布、同代次回读，取消直接传播，不能mock一个None覆盖所有情况 |
| K16 | 同一已验证数字G在窗口内经历转服并改名、本服改名 | 三阶段局均可进入同一心法样本窗口，不按当前server/name/role_id丢弃旧局，不因改名自动判换职业 |
| K17 | 旧局detail ID空，原始replay名为旧名 | 同场按数字G定位回放，再以该场唯一名字+server连接detail；不能拿当前名替换、跨局按名猜身份 |
| K18 | 同场detail/replay有明确不同数字ID、多个名字候选，或另一detail行持有目标回放role_id/G而名称命中行ID空 | 仍然拒绝；不能用“允许改名/转服”或“名字唯一”掩盖其他行的强ID冲突 |
| K19 | 当前名字变更，已验证数字G及合法缓存scope/版本/时效均不变 | 名字变化本身不使缓存过期、不清缓存或复制到另一弱身份，不重置同步进度/样本窗口 |

R3实时证据fixture取自3场原始回放：272602505（11月15日布阵·绝代天骄，role_id36618467）、274164362（11月23日布阵@绝代天骄·梦江南，role_id35276751）、275139798（11月28日轴心·梦江南，role_id35276751），数字身份相同。仓库实际测试需脱敏，完整私有证据保留在诊断目录；这些局不保证都在同一次14天心法窗口内，身份事实样本与心法时间窗验收必须分别断言。

## 联合与兼容

同时检查两开关四组合；旧身份恢复开关关闭时无旁路写入；健康角色不受影响。断言GET读旧快照不写库；新快照证据/revisions/源身份一致；动态装备覆盖不能改冻结心法，未知装备仍未知。

新快照范围计数不重复、不漏人：fresh+stale+local_history+unknown=total，三类职业数+unknown=total，cache coverage与classification coverage分别验证。旧快照缺freshness不能伪造fresh，无法还原时cache coverage未记录。QQ及两份HTML展示来源与真实观测时间，旧快照缺新字段可读；API V2/legacy及omit_statistics/条件revision热读回归。覆盖bootstrap→公共白名单投影→同视图纯统计→动态刷新→撤销→冻结回退，来源和计数不丢失，不从外层不同版本summary拼回。无合法display binding时心法可成功、装备必须unknown。若旧客户端不能识别local_history，必须先发布兼容读取再开启生成；回滚只能到兼容reader，开关在每轮开始冻结。

固定诊断集包含33人分组及原始证据摘要。仓库fixture只保存最小脱敏字段；仅私有诊断文件引用原始响应，不复制凭据。在线403不能算身份验证通过；缺证据的8人保留未知是正确结果。

## 实现验证范围

现有回归组至少覆盖tests.test_role_identity_ranking_batch、tests.test_jjc_ranking_kungfu_cache、tests.test_jjc_ranking_history_win_kungfu、tests.test_jjc_ranking_force_sync、tests.test_jjc_ranking_stats_repo、tests.test_jjc_ranking_stats_router、tests.test_jjc_ranking_stats_frontend、tests.test_jjc_ranking_equipment_view、tests.test_jjc_data_center_navigation，以及role_identity_recovery、equipment schema/conditional read相关实际测试模块。开始实现前逐一用rg核实测试模块路径，再固定执行命令，不声称此处列名已全部验证存在。

新增业务用例由测试子agent先覆盖，主执行者整合实现；独立reviewer不得以自己实现代替独立审查。至少在Python3.9和开发解释器验证，真实Mongo只使用显式本地隔离端口27029与随机测试库，禁止单测生产外呼或生产库写入。

本次生产验收与部署已获用户授权：先本地离线固定样本、隔离Mongo explain/超时/混合版本、上线只读对照，再按开关分阶段启用。旧结算榜重算仍须另行授权。不得将方案review通过报告为代码测试通过或生产恢复完成。

## 已执行记录（2026-11-30，阶段证据）

已新增独立测试模块：test_jjc_ranking_history_repo、test_jjc_ranking_identity_evidence、test_tuilan_ranking_evidence_client、test_jjc_ranking_local_kungfu、test_jjc_kungfu_outcomes、test_jjc_ranking_verified_fallback_integration、test_jjc_ranking_local_history_view。原始字段fixture使用脱敏数据，测试通过注入fake隔离上游与生产库。各身份/结果/集成切片的最终合并跑测与隔离Mongo结果由主执行者追加，本文不据文件存在宣称全部用例已通过。

公共视图定向命令 `python -m unittest tests.test_jjc_ranking_local_history_view` 在开发Python3.13及Python3.9各通过13项，覆盖公共证据裁剪、四态守恒/两种覆盖率、旧freshness缺失、旧指纹稳定与新证据变更、schema拒绝非法证明、bootstrap/omit_statistics、装备撤销与无display binding、真实Node统计/文案、QQ和双HTML一致性。无display binding测试证明心法成功而装备unknown且不读取装备候选/快照。

公共相关回归命令：

```bash
python -m unittest tests.test_jjc_ranking_local_history_view tests.test_jjc_ranking_equipment_policy tests.test_jjc_ranking_equipment_view tests.test_jjc_ranking_equipment_repo tests.test_jjc_ranking_equipment_snapshot_reader tests.test_jjc_ranking_equipment_source tests.test_jjc_ranking_equipment_render tests.test_jjc_ranking_equipment_frontend tests.test_jjc_ranking_stats_frontend tests.test_jjc_data_center_navigation
```

该批运行时新模块为12项，共169项：Python3.13通过（1 skipped）；Python3.9仅既有 `test_tc35_build_budget_cancels_failed_work_and_can_recover` 报错，其余通过（1 skipped）。随后新增无绑定用例，完整新模块13项已在双解释器重新通过。5个涉及源文件的双解释器py_compile通过。TC35是30ms恢复构建时序门槛，在未修改原perf基线的同一Python3.9也复现read_failed（约82ms）；不修改旧测试掩盖环境差异。

含stats repo的206项扩展运行在双解释器均遇到以下4个旧断言失败，原perf基线运行 `tests.test_jjc_ranking_stats_repo` 复现相同4项：TestSaveAndLoadSummary.test_save_snapshot_calls_upsert_summary_and_details、TestSaveAndLoadSummary.test_upsert_summary_uses_update_one_with_upsert、TestSeasonHistory.test_list_seasons_uses_latest_snapshot_for_default、TestSeasonHistory.test_numeric_season_is_listed_and_queryable_by_its_display_value。现有实现使用CAS/schema选择器而断言仍按旧简单过滤，不归类为本次新增失败；Python3.9另有上述TC35时序错误。

日志在工作区私有 `_diagnostics/2026-11-30-verified-identity-public-view/`：py313.log、py39.log、py313-related.log、py39-related.log、baseline-stats-repo-py313.log。此处记录测试退出结果和限制，不含凭据或完整生产响应。

尚需在最终验收记录补齐：独立代码review闭环、合并后双解释器与生产叠加组合验证、实际主表查询explain/预算、生产两开关状态、HTTP/QQ/worker及新快照观察。固定33人真实诊断集并不保证满足新14天最近胜场规则，8名冲突者缺证明保持未知是正确结果。

## 最终执行结果

034af87：Python3.9/3.13各381 tests OK；实际生产Python3.9.9私有配置叠加128 tests OK（2 Node unavailable skips，本机Node已通过）；24个改动Python文件双版本编译OK，显式本地27029随机库Mongo通过。较宽992测保留32 failures/6 errors，与原基线869测对照candidate_only=[]；这不是全套绿色。独立review追加的原榜globalId、原始replay type/G/side、两入口display auth/rate/scope及Retry-After、V1/V2内部证据裁剪、共享描述性team形态均有定向回归。日志及命令在私有release诊断目录，线上结果见delivery.md。
