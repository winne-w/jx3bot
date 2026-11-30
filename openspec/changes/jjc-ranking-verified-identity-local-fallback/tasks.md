# 排名身份验证与本地心法兜底执行计划

## Purpose / Big Picture

落实已复评的R3两方案，使默认当前榜心法查询失败后按验证过的数字全局身份读取原始本地对局，兼容转服改名，输出可解释的local_history分类，并完成测试、独立代码review、GitHub PR与生产发布。

## Progress

- [x] 用户明确授权“按照方案推进：修改代码、测试、review、发布线上环境、提交pr”，确认R3业务选择并授权执行细化。
- [x] 创建独立工作树fix/jjc-verified-identity-local-fallback，基线ef04599，复制R3设计；原工作树两份未提交HTML保持独立。
- [x] 子agent先覆盖身份/历史读、结构化实时结果、本地投票与公共视图关键测试，再分别实现。
- [x] 主agent集成配置、默认排名分支、兼容纯实时路径与只读证据；完整验收仍以下列验证为门槛。
- [x] 公共视图新增13用例在Python3.9/开发解释器通过；相关169用例在开发解释器通过，既有失败已与基线对照。
- [x] 同步PROJECT_CONTEXT、README、README-Docker、runbook、architecture、database-design及change的实施状态；不提前修改代码review结论。
- [x] Python3.9/开发解释器、隔离Mongo及前端定向验证，生产基线叠加组合验证。
- [x] 按agent-code-review拉取最新规范，独立功能/安全切片评审并闭环全部阻断。
- [x] 绿色提交、创建GitHub PR，备份生产allowlist/配置守卫并受控发布，开启两项能力并验收。
- [x] 记录生产接口/进程/worker/新快照行为、风险及回滚，保持PR打开供用户审核。

## Surprises & Discoveries

生产Mongo4.4.30 standalone采用明确的双读观测语义。相同线上token在生产主机直连history为403、本机请求业务成功，不能修复或绕过为“凭据无效”。线上部署有其他已发布补丁，须按实际生产文件组合验证，不能用本地整树覆盖。远端为GitHub，企业GitLab/branch.py流程不适用，使用现有Git/认证的GitHub能力；本轮不合并PR。

公共视图相关测试发现4项stats repo断言与现有CAS/schema筛选不一致，已在原perf基线重现；Python3.9下既有TC35的30ms恢复构建预算亦在原基线重现超时。未修改旧断言或放宽运行预算来制造全绿，日志和具体模块见test-plan。公开动态统计还依赖独立的public/jjc-equipment-view.js，发布不能只带两份HTML。

## Decision Log

用户本轮明确授权完整交付，包含计划细化与R3建议规则：窗口=max(赛季起点,anchor-14天)，最近10胜、至少3票严格过半；心法为采集时近期心法。当前关联验证与历史局归属分离；别名不授予当前查询权限；本地结果不写权威心法缓存/队列代次。默认两个新开关关闭、生产验证后按本次授权开启，既有恢复开关不扩大。

实施采取逐人调用历史repo并在resolve返回后释放原始候选，等价每批1人，比设计允许的最多50人/4MiB原包批次更严格；跨轮最多2个本地读并发，角色候选/字节/deadline仍独立限制。旧指纹不追加null；新成员用classification_metadata_version=1与证据字段启用扩展revision。公共统计完全由同一view聚合，缺旧freshness时缓存覆盖率为null，不拼接外层summary。

主表事实源核对纠正：detail_available属于participants/inspect派生投影而非jjc_match_detail原始契约；以严格原始detail/replay结构、类型、6人连接、数字身份、胜负及心法校验替代该派生布尔要求，不赋予它无依据的撤销语义。业务身份/胜场门槛未放宽。

## Outcomes & Retrospective

实现、双版本测试、三路独立代码review、PR及生产发布均已完成；代码版本034af87，具体命令、发现闭环及线上结果见code-review、acceptance和delivery。宽回归存量失败不宣称全绿，人工业务验收与PR合并仍由owner处理。本轮不是历史结算榜重建授权，旧快照只读；修复默认新统计。覆盖人数以真实证据和新算法为准，不保证33人全部恢复。

## Context and Orientation

基线在src/services/jx3/jjc_ranking.py有query_now失败直接返回和兼容历史结果排除；jjc_kungfu_refresh.py返回Optional混合失败。participants不能作为完整事实集；原始jjc_match_detail包含replay数字身份，detail ID可缺失。V2公共投影与equipment_view_statistics必须保留来源/两种覆盖率，member_revision各入口统一。

## Plan of Work

新建身份判定模块jjc_ranking_identity_evidence.py、主表有界读repo jjc_ranking_history_repo.py、本地心法模块jjc_ranking_local_kungfu.py；测试使用脱敏原始字段/fake，不外呼生产。身份A/B/C按设计验证，只读关联；主表三流稳定前缀、双读、限额和同场六人连接拒绝矛盾。

jjc_kungfu_refresh.py增加query_now_outcome并贯通_execute/_publish；保留旧Optional wrapper。主agent负责jjc_ranking.py的纯实时抽取/默认分支集成、config.py、singletons装配。公共视图切片负责jjc_ranking_equipment.py、jjc_equipment_schema.py、jjc_ranking_equipment_view.py、jjc_ranking_stats_repo.py、QQ renderer和两份HTML；两页保持一致。

文档同步PROJECT_CONTEXT、database-design、README/README-Docker/runbook；规格保持与R3一致。无新Mongo业务集合、不清缓存、不改原始历史。若索引explain暴露必要调整，固定键与回滚后再以本次已授权范围受控增加索引，不由业务请求建索引。

## Concrete Steps

先记录接口签名和文件归属，再并行测试/实现。主agent整合后只跑定向相关测试与必要真实隔离Mongo/浏览器验证；修复新增失败，不掩盖基线问题。准备harness-review独立运行目录，reviewer只静态读取，不执行项目测试、不修改代码。测试由实现者/主agent提供真实退出码和日志，功能与安全独立review，闭环后冻结提交。

发布前读取生产文件manifest、运行容器/挂载/worker/暂停状态与配置摘要；导出实际目标补丁与依赖，隔离叠加生产组合跑验证。GitHub PR包含问题、最终行为和验证证据，不粘贴长review报告或凭据。备份仅私有诊断/生产release目录保留。

生产按现有绑定挂载流程：停止相关写者/容器、替换allowlist、加载受控两项配置、启动并核对HTTP业务状态/QQ连接/4worker及只读样本；不发送测试群消息、不重启宿主机、不全量覆盖config。异常按after-image守卫回滚到支持新字段的reader；只关闭开关不删除新快照。

## Validation and Acceptance

至少覆盖I01-I15、K01-K19及两开关/缓存模式组合，执行相关role identity、ranking kungfu/history、refresh、force sync、stats repo/router/frontend、equipment view/reader/schema、QQ renderer和导航回归。Python3.9编译和单测、开发解释器单测；真实Mongo仅显式本地27029随机库；测试和部署命令精确日志写入私有_diagnostics。

验收必须证明：当前映射仍拒绝同名误绑；已验证G接受旧match_locator；本地fallback相对阶段开始不新增实时缓存/代次；V2纯统计与公共来源不丢失；新四项计数守恒与旧reader兼容；原始源及身份变化不发布旧证据；生产开启后下一轮统计使用新能力，旧结算榜不追改。PR URL、提交/生产文件hash、部署状态与未覆盖外部项记录acceptance.md和delivery.md。

## 最终技术交付记录

2026-11-30基于最新main整合，功能与独立安全四轮审查闭环FI-001/002/003、PUB-001。最终双版本各381测，生产实际配置组合128测（2项Node跳过）。生产开启两flag，HTTP/QQ及4worker正常，已保存结算榜不重算；PR #28保持打开。末次新增公共投影工具和display helper均纳入发布白名单。共同描述性team不作阵营声明的实测形态在B/胜场/C统一处理。
