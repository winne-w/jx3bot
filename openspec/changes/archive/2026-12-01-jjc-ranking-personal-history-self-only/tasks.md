# 原榜本人历史仅个人配置执行计划

## Purpose / Big Picture

按用户刚确认的口径，8人可不展示队友，保留个人心法和武器，完成项目迭代至线上及PR。方案见design.md；原榜SK01本人历史与精确最新胜场连接已只读实证。

## Progress

- [x] 澄清用户口径与授权，保存独立方案；两个实现上下文只读分析；实际确认8本人武器3橙5紫。
- [x] 确认前置PR29外部合并，冻结新基线13bf451并创建独立修复分支。
- [x] core子agent先写来源/双读/唯一本人武器/权限边界测试，再实现domain/service/窄repo；23项专属用例双版本通过，隔离Mongo三项通过。
- [x] consumer子agent先写混合view/隐私/兼容/统计/前端测试，再实现冻结读与两入口展示；17项新用例及相关171项双版本通过，5项Mongo用例在该命令未配置时跳过。
- [x] root整合ranking入口及装配，验证有效既有结果优先、完整性失败/暂停不能被新来源掩盖；13项集成测试含真实personal服务到冻结统计链，已通过。
- [x] 作者Python3.9/3.13相关模块及真实Node、隔离Mongo、生产解释器固定archive组合验证。
- [x] 未参与实现的功能/安全子agent按项目约束静态review，闭环全部finding及覆盖；用户明确授权本轮跳过不可达GitLab规范拉取。
- [x] 精确allowlist发布；真实安装8人与旧25、源/旧榜/配置、HTTP/QQ/4worker核验。
- [x] 更新正式规格/技术验收/发布撤销记录，归档并提交后续PR，保持打开不合并。

## Surprises & Discoveries

真实字段为personInfo.gameGlobalRoleId/row.globalId，两者为SK01；旧代码读取personInfo.globalRoleId。固定队使三局intersection为三人，不可选G。detail.mmr才等于history.total_mmr，score/total_score不是。梦悯anchor后30条，前50足够原anchor10胜；历史server不能被当前server替换。8最新胜场装备已拆分到目标hash快照。

## Decision Log

用户确认不展示队友，采用独立personal来源，不扩大normal绑定及授权。保持旧榜只读、不发消息、不自动合并。新来源仅用于新默认统计，运行查询原有暂停与共享预算保留。20人/2次size50，不增加无界分页或外呼。

规范仓库拉取失败后，用户明确要求“跳过gitlab中的评审规范，自行review”；本轮不宣称最新Harness或CLEAR，保留独立功能/安全审查与全增量/影响覆盖。作者集成发现超时后晚到鉴权响应未停止下一角色，先复现再修复，实际IO owner边界保持。

## Outcomes & Retrospective

业务58e27a2已于2026-11-30 23:26+08发布，安装后8人与旧25及HTTP/QQ/4worker核验通过，业务PR #30已由外部合并；归档文档另提后续PR，执行者不合并。双Python各762通过，生产解释器303通过/11环境跳过，5项旧基线失败单列。独立核心/消费者/安全静态review已闭环；用户覆盖GitLab规范拉取要求，不声明最新Harness/CLEAR或人工业务验收。

## Context and Orientation

core拥有新增src/domain/jjc_personal_history.py、src/services/jx3/jjc_ranking_personal_history.py、src/storage/mongo_repos/jjc_ranking_personal_history_repo.py及专属测试。consumer拥有equipment view/policy、schema/public/display、stats读取投影、QQ与双HTML/JS及相关consumer测试。root拥有jjc_ranking.py、singletons.py、集成测试、规范文档和发布脚本。不得跨所有权并发编辑；通过domain稳定接口协调。

## Plan of Work

先实现来源strict解析与个人history两次观察；精确MID和本人tuple取唯一目标，仅目标snapshot；结果冻结到独立proof和packet。consumer按行来源partition，normal原逻辑保持，public嵌套白名单及revision、个人统计/标签同步。root将新路径接在合法旧路径未知之后，完整性和鉴权停止优先，不注册新来源到canonical写路径。

## Concrete Steps

定向unittest覆盖新增personal模块及existing ranking history/identity/outcomes、equipment policy/view/schema/repo/router、public/privacy/frontends。使用已存在3.9和3.13解释器，Node实际执行；真实Mongo只显式127.0.0.1:27029随机自有库并清理。生产只读对照原anchor与诊断8人，以raw原榜来源调用候选service，验证10胜与本人武器；不得测试写生产。绿色commit固定后跑生产解释器隔离archive组合，再独立review、守卫部署和安装后验证。

## Validation and Acceptance

来源SK/账号字段冲突、namespace误混、逐局token、未来/跨季、坏前缀、双读变化、预算/取消/401403429、同账号多个候选、错mmr字段、最新武器不足不退旧局、snapshot变动必须按合同失败。混normal+personal不影响normal当前绑定；个人无G/display也保留self武器，队友始终空；V1V2/bootstrap/omit/conditional/退役/导出、隐私、旧revision一致。最终只对实际安装结果声称上线，原榜快照及主表不重建。

## 最终交付

业务[PR #30](https://github.com/winne-w/jx3bot/pull/30)已由外部合并，后续归档文档另提PR，执行者不合并。正式规格已同步，技术验收与发布撤销见acceptance.md和deployment.md。没有重算旧榜、强绑身份或发送群消息。
