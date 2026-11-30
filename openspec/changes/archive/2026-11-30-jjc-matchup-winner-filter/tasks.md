# 执行计划

## Purpose / Big Picture
增加按配置获胜方筛选的完整查询链路。用户已授权自主完成所有阶段。

## Progress
- [x] 阅读仓库规范及现有方向聚合，实现前编写方案。
- [x] 独立方案 review。
- [x] 后端与前端实现及行为测试。
- [x] 主 agent 双版本集成测试132项及7项Chromium行为测试；独立功能及安全审查通过，问题已闭环。
- [x] 提交0a59215、最小补丁发布及线上验收，创建 PR #25。
- [x] 同步正式规格与交付记录，归档本change。

## Surprises & Discoveries
工作区根目录无 Git；Git 元数据在 WSL。主仓库存在其他任务修改，独立 worktree 从最新 origin/main 73115e1 建立。openspec/AGENTS.md 不存在，以 PROJECT_CONTEXT.md 及 docs/PLANS.md 为准。

扩大回归中角色近期历史旧测试出现7个KeyError，在未修改73115e1独立archive中同样复现；限定心法对阵赛季测试通过，不修改无关角色链路。router装配fixture已落后现有singletons依赖，补Noop stub恢复既有断言。浏览器验证发现分页hidden样式和菜单label重开问题，做最小修复。独立review发现交换时旧统计未清（CR-WIN-001），已修并补延迟请求验证。

## Decision Log
winner_side 限定 all/a/b；无心法不允许定方向；双向样本按胜负裁剪方向；统计随筛选；交换时胜方跟随阵容。已有用户自主授权覆盖阶段确认流程。

## Outcomes & Retrospective
实现0a59215已部署，18次真实HTTP搜索验收通过，原窗口971场与旧默认结果完全一致；胜方A491/B548、镜像各68；4worker及配置守卫正常。真实Chrome页面完成URL恢复A、切换B、旧结果清空、条件统计文案验收。数据持续同步，后续页面计数493/561为更新后的实际值，不用旧固定窗口回执冒称快照永恒不变。PR https://github.com/winne-w/jx3bot/pull/25 已由用户合并，主agent已核对origin/main合并提交4462aff。139项每版本通过，独立功能与安全审查闭环；无关旧7个测试错误基线复现并单列。最小文件备份可回滚，无需迁移。

## Context and Orientation
public/jjc-matchups.html 维护页面状态和 API 请求；src/services/jx3/jjc_matchup.py 校验请求并规范输出；src/storage/mongo_repos/jjc_match_fact_repo.py 在 Mongo 聚合事实。既有 router 统一包装无需改动。

## Plan of Work
后端 agent 修改 service、repo 及其行为测试；前端 agent 修改页面并增加真实 JS 或浏览器交互测试。主 agent 维护文档、整合验证和发布，独立 review agent 审查方案与最终 diff，安全检查另用独立上下文。

## Concrete Steps
先完成方案 review；通过后并行后端和前端实现。运行 unittest 的 matchup service/router/frontend、fact repo、当前赛季及导航回归；真实隔离 Mongo 验证正反方向、双向、分页及统计；Python 3.9 编译兼容。阅读 README、runbook 及数据库文档并同步本次 API 与查询语义。review 后仅提交本 worktree，按 design.md 备份发布，记录线上 API/UI 及配置守卫结果。推送 feature 分支并创建 GitHub PR，不合并。

## Validation and Acceptance
默认等价；a/b 正反匹配正确，双向去重，非法输入拒绝；跨页筛选一致，分享/交换/重置及旧响应失效行为通过。上线读取真实胜负样本，核对 total/统计/方向，四 worker 及 HTTP 健康与发布前一致。失败按备份恢复。
