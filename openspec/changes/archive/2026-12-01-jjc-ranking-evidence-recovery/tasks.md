# 排名独立证据恢复执行计划

This execution plan is a living document and must be kept up to date according to `docs/PLANS.md`.

## Purpose / Big Picture

用户已授权三个方向方案、对抗review收敛、开发、测试、独立review、上线、GitHub PR和本轮24人补齐。原榜1796096420有976已知和24未知；保留原时间窗口和976整行，使用独立证据恢复24人，不修改权威身份和源比赛。

## Progress

- [x] 固定最新main 09874a5独立worktree及生产源码/配置/目标快照守卫。
- [x] 三路V1设计review，逐项裁决并写入V2。
- [x] 三路核对实际V2文本，无剩余设计阻断。
- [x] 子agent实现身份/zone模块与个人心法模块，主agent整合排名入口。
- [x] 子agent实现纯快照修复构建及测试；管理脚本只读prepare/备份/CAS/回滚。
- [x] Python3.9/3.13针对与必要扩大回归、隔离Mongo。
- [x] 独立功能/安全/管理发布对抗review及后续增量闭环。
- [x] 生产组合候选、源码allowlist备份发布、HTTP/QQ/4worker验收。
- [x] 目标24实际安装只读prepare、备份验读、单summary CAS、公开API复核。
- [x] GitHub PR #34已创建，验收后同步规格并归档；PR保持Open。

## Surprises & Discoveries

V4安装预演发现989最新对局为负局，分数2579与原榜匹配，最新胜局2590。拆开私有v2 latest_record归属与latest_win投票/武器，v1保持兼容。两路设计静态对抗先审，集中strict谓词与head纯验证，新增负head成功/坏head拒绝/双读/reader篡改/实际builder和公开隐私测试后复评；主agent仍执行双版本、生产组合与安装验收。

生产目标为local_win_v2，details/peaks均0；V2明细由冻结view派生，峰值独立，不能为心法修复无故清理。build_frozen_view重选全榜当前装备，不适合历史修复；query_now_outcome会注册/领取/发布，也不能用于只读prepare。source原包含同一行双SK01，但两名账号字段为空。旧SK与新SK的两例历史读取相同不代表全部SK可互换。

## Decision Log

方案和实现计划按本轮明确授权迭代，不重复请求确认。三路实际V2复核后才业务编码。新增SK01专用失败仅供已完整匹配定位的查询使用，仍禁止实时发布；新增本地接受范围一律classification_only。无账号仅本人心法，武器与队友均未知。补数使用纯构建和原文CAS，保留976整行及原生成时间。GitHub SSH22不可用，已通过HTTPS拉最新main，PR不自动合并。

## Outcomes & Retrospective

f85d34a于2026-12-01 14:33:57+08发布，双版本各853通过、生产525通过/14环境跳过。24人全合同只读prepare后备份CAS补齐至1000/1000，976整行BSON保留；不确定写入先读回确认，同候选重入0写。四范围flat、14组detail、full/lean/bootstrap/隐私与所有守卫验收通过。详情见acceptance.md；PR #34不合并。诊断与生产私有证据放工作区外，不提交真实角色ID或原包。

## Context and Orientation

业务入口src/services/jx3/jjc_ranking.py，实时客户端src/infra/tuilan_kungfu_client.py及刷新编排jjc_kungfu_refresh.py；身份本地证明jjc_ranking_identity_evidence.py。个人合同src/domain/jjc_personal_history.py，个人service/repo分离。装备冻结及统计用jjc_equipment_schema.py与jjc_ranking_equipment.py纯函数。主存储jjc_ranking_stat_summaries，当前timestamp单文档权威，公开读走原有reader。

## Plan of Work

身份实现任务由第一子agent负责client、refresh、identity evidence和对应独立测试。第二子agent负责domain、personal service/repo和测试。第三子agent负责新增纯snapshot repair builder与测试。主agent独占jjc_ranking.py的例外路由、来源白名单及管理脚本，统一整合。代码owner互不覆盖。实现者不能作为自己模块唯一最终评审者；静态评审者不运行项目代码或测试，主agent执行验证。

## Concrete Steps

先按design.md封闭专用错误码和失败后fencing；再按完整当前zone见证与全部G一致规则调整历史差异，并标记只读。个人缺账号时构建合法来源，service和repo双层零武器读取，reader验证无账号包。排名仅对专用SK失败开放local，个人来源基于raw numericG和最终失败allowlist，不清空权威G。

修复builder接收已校验原summary与24 replacements，只替换原未知rank，验证原source tuple与976保持，纯重建新revision/统计并完整校验域和BSON上限。管理prepare冻结原raw榜包；实际分类组件只读并装配写tripwire。apply备份原BSON/manifest并复验，Mongo原文CAS发布单summary，重入已应用辨识，写不确定精确读回，rollback同样CAS。默认dry-run，显式操作才写。无全榜重新查询、同步或源更新。

## Validation and Acceptance

新测试先覆盖本轮三类故障及安全边界，再双版本执行身份/个人/装备/reader/发布相关回归，隔离Mongo仅localhost27029与随机库。记录实际数/skip/独立已复现基线。生产候选采用真实src/config叠加reviewed allowlist，测试后停旧bot/worker安装并重启，验明配置守卫、健康与4worker。安装后只读prepare24与976整行守卫，apply后1000/1000且各范围/lane/心法/缓存五态/flat一致；v1/v2/bootstrap不泄露私有SK/账号或队友。其他402快照、源比赛和配置哈希不变，目标备份可验证回滚。PR和所有证据链接在acceptance.md。
