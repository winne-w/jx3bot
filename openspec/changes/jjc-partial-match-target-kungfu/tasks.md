# 部分对局目标心法迭代执行计划

## Purpose / Big Picture

落实用户批准的逐人有效口径，解除威龙因对方缺一行而被误阻断的问题，并完成测试、独立功能/安全review、生产发布和PR更新。方案见本change的design.md；本文件可独立用于继续执行。

## Progress

- [x] 用户确认口径与发布目标，读取项目流程、现有保存/取样链及真实275091118数据。
- [x] 建立proposal/design、执行计划、测试计划和规格delta，确认原始保存已支持部分记录。
- [x] 子agent先补目标有效/无效边界测试，再实现target winning_sample；主agent整合。专属113项双版本通过。
- [x] 子agent补v2分类/reader/公开裁剪/HTML标记与兼容测试。专属58项双版本通过，实际Node已执行。
- [x] 作者28模块双Python各550项通过；15文档隔离Mongo5项通过并清理；真实主表只读威龙10胜10票隐龙诀，含275091118部分资料样本，旧24分类全保留、8缺桥仍未知、旧summary不变。
- [ ] 固定提交的生产解释器/私有配置隔离组合验证。
- [ ] 独立功能及安全静态review，闭环finding并验收全部增量/影响与可核验继承覆盖。
- [ ] 固定提交、受hash守卫发布，核对威龙及原33人、旧快照/3源、HTTP/QQ/4worker。
- [ ] 补技术验收、交付与回滚记录，更新PR #28并保持打开。

## Surprises & Discoveries

275091118已保存3+2，威龙在完整的3人胜方，详情和回放均为数字G3710966092958631269、心法10585/隐龙诀；比赛ID一致。实际缺失对方一人，保存层无需补人。旧版全场完整性限制影响的是心法取样。生产Mongo4.4 standalone只能提供双读观测，不宣称原子快照。

## Decision Log

用户的本轮指令批准方案和必要的执行细化，直接推进不重复索取确认。只改变已验证角色的个人心法取样；不放宽B/C身份授权，不修改完整阵容事实规则，不覆盖原始或历史榜单。新语义版本v2并兼容v1读；资料缺失标记放采样证据和展示，不做数据库迁移。

## Outcomes & Retrospective

执行中更新。技术验证、作者执行证据、静态review与人工业务验收分别记录；不能用单场心法代替实际最近10胜多数结果。

## Context and Orientation

工作树_worktrees/jjc-verified-identity-local-fallback，基线88778f5、生产业务ca3264a。历史repo负责原始主表三流与winning_sample；local_kungfu负责多数投票；jjc_equipment_schema验证冻结成员，jjc_ranking_public裁剪公开证据，两份排名HTML呈现。旧阶段私有诊断在_diagnostics/2026-11-30-remaining12-repair，本轮独立目录2026-11-30-partial-target-kungfu，不提交凭据/原包。

## Plan of Work

实现子agent一负责history repo及其测试，子agent二负责local分类/v2兼容/公开投影/HTML和相关测试，所有权分离。主agent维护本change、正式规格、database-design/runbook/PROJECT_CONTEXT，集成并执行最终验证。独立reviewer不得参与实现，仅静态检查，作者执行测试。沿用PR28可核验的既有覆盖证据，重新检查所有增量和影响链。

## Concrete Steps

core提供roster_complete样本标志，明确目标缺失/不确定未知。consumer发布v2有界部分样本计数及子集ID，reader支持v1/2、白名单校验，HTML两入口一致。使用现有Python3.9与3.13环境及显式本地Mongo27029随机测试库，禁止测试写生产。实际生产数据只读内存覆盖候选，断言275091118进入威龙前10且无额外第11胜；33人保留此前24分类，8缺身份仍未知。冻结绿色提交，按最新Harness规则独立复评，再用精确allowlist部署并验证，最后更新PR及交付文件。

## Validation and Acceptance

测试覆盖3+2、2+3、目标所在队缺同伴、目标缺失/心法/胜负/类型/ID冲突、正负场、0哨兵、重复G与跨服局部ID、双读变化、10胜边界、旧v1/revision、公开隐私与新标记非法值。保存回归证明原样5人且不补造；完整阵容统计回归保持拒绝部分阵容。发布必须有源码/config守卫、165项旧生产组合扩展、HTTP/QQ/4worker、旧榜及3原始源未改证据。发现新阻断须先修复和复评，不能为全绿改断言或降级身份要求。
