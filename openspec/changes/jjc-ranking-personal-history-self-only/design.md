# 设计

## 已确认口径与证据

用户明确允许这批角色隐藏队友，显示已核实本人心法及武器，并沿用迭代上线目标。8人官方本人history截原anchor后最近10胜一致；最新胜场详情中，榜单账号person_id与当场history.server/zone、心法、detail.mmr、won合取唯一目标，全部有本人装备快照，3大橙武5紫武。账号不是角色永久身份，只在该权威本人history所列同局中参与唯一连接，不授权跨局G或画像。diagnostics证据私存，不提交认证/原包/账号材料。

## 来源隔离与入口

新增纯domain规则jjc_personal_history.py、服务jjc_ranking_personal_history.py、窄仓储jjc_ranking_personal_history_repo.py。domain提供ranking_personal_provenance(row, tag)，严格解析同一raw row的personInfo.gameGlobalRoleId和row.globalId，均存在须为同一SK01；row.personId和personInfo.person.id并存须一致。保留来源tag、rank、score、原定位与摘要。SK01和数字G分命名空间，不将新来源送入现有身份batch resolver、缓存发布或刷新登记。

正常有效缓存/实时/已验证本地心法优先。只有原流程仍未知且没有身份变更、租约、发布完整性等阻断，才使用独立本人history来源；indicator空/原局部ID指到其他角色不否决独立原榜SK01，但不能掩盖当前canonical身份的完整性失败。共享运行时鉴权、冷却、429/Retry-After停止边界仍优先，未知后不得继续绕过暂停请求。只影响新生成默认榜；GET及显式历史tag不产生新查询或重写历史。

## 本人心法观察

RankingPersonalHistoryService.resolve(member, provenance, scope, anchor, request_context=...)返回独立personal_history成员，不生成ranking_identity_evidence或numeric global_id。固定size50/cursor0、最多20人，每人两次有界观察（最多40个HTTP，计入原共享100-call预算），整体15秒、串行实际owner许可，取消不释放未结束操作的槽。没有新重试或依赖。此大小已验证足够这8人；未取得10胜且未越过窗口下界时scan_incomplete，不推测短页穷尽、不无界分页。

窗口max(赛季起点,anchor-14天)..anchor，严格3v3/合法MID/时间/布尔won/心法目录；严格倒序、无重复，保留直到第10胜的完整相关前缀含负场。无效本人记录不跳过补旧胜。至少3票且严格过半；两次相关前缀、目标详情及本人装备快照内容摘要一致才冻结。entry.global_role_id为逐局token，不能替代请求SK01。anchor之后的合法记录不参与样本或武器。原定位保留，历史server按该局自身信息匹配；不可用重查后的当前server覆盖旧榜。

## 本人武器

先固定本人history最新胜场，仓储仅精确MID读取原始主表，检查比赛ID/模式/时间/赛季及目标可见矛盾。同局以person_id+history.server/zone+目录kungfu+detail.mmr==history.total_mmr+己队won唯一定位本人；不按昵称选择G，不以detail.score/total_score代替mmr。零匹配/多匹配、同账号多目标、矛盾均武器未知，不查更旧胜场。只加载该目标equipment_snapshot_hash并复用现有武器分类；不读队友装备、补造玩家或放宽完整阵容fact/B/C授权。

packet.source=personal_history_v1，team_ready=False，teammates=[]，仅self心法/武器/MID/比赛时间/缺失原因。来源完整但最新武器不足时保留个人心法和明确武器未知。个人成员不设置global_id/current display binding；原个人资料证据不能授予画像/权威心法缓存/队列写权限。

## 冻结、读兼容、隐私与统计

kungfu_freshness=personal_history、kungfu_source=ranking_personal_history、kungfu_acquisition=history、algorithm=personal_recent_wins_v1/1；沿用外层schema2/local_win_v2容器，在行和packet做独立分支。私有ranking_personal_history_evidence绑定来源、scope/anchor、观察时间/摘要、最近胜场和packet摘要；domain提供is_personal_history_member、validate_personal_member、personal_binding_revision供service与reader共同校验。私有字段仅实际存在时参加member revision，旧v1/v2/local指纹原样兼容。

view construct分离normal与personal。normal仍前后校验当前绑定、动态读本地新胜场；personal仅验证并复制本轮冻结packet，不参与numeric候选/current bindings/队友快照，不把个人资格伪装成绑定通过。动态GET无外呼、不更新旧观察时间；退役/停用/资格和版本前后核对保持。

V1与V2共用嵌套白名单，禁止SK01/person_id/原始证明/快照hash泄漏；packet只公开本人字段，teammates强制空。member/binding/equipment revision绑定真实个人来源与packet，撤销匹配source/revision，不让普通binding_invalid撤掉独立个人证据；明确损坏仍拒读或撤销武器，不能用旧武器掩盖。

fresh+stale+local_history+personal_history+unknown=total。缓存覆盖率仍仅fresh+stale；总分类覆盖率含personal_history。可信本人武器计入L/P/U、橙武比例及紫武筛选；不展示队友不能使全榜装备失效。双HTML/JS、QQ和导出标明个人历史来源/比赛时间及队友未展示；正常成员文案和队友保持。

## 发布与撤销

先固定实现与测试证据，独立功能/安全review及全增量/影响覆盖通过后，在已知部署1e6bc57组合上精确allowlist发布并同步静态副本，配置/原始源/旧榜/身份/fact/hash守卫不变。真实安装验证8人本人心法与武器、25原成功角色无回归、HTTP/QQ/4worker。新增格式可能生成快照后，撤销行为须保留personal与既有v1/v2 reader，不回退为不能读取已生成证据的版本；不清理缓存/队列/原包或重建旧榜。本会话不发群消息、不自动合并PR。
