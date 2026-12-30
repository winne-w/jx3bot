# PROJECT_CONTEXT.md

## 独立同步异常诊断（2026-12-30）

当前清单 revision 14，01、02 均以 V2 启用，各四槽。jjc_account_runtime.py 以脱敏日志区分 HTTP 状态、业务码、传输及响应解析异常。jjc_match_data_sync.py 根据会话停止标志处理中断和租约，不再依赖合成的 401。排查步骤见 docs/references/runbook.md。

## 同步暂停范围（2026-12-30）

外置独立池按全局、账号、Worker 三层控制。src/services/jx3/jjc_pause.py 管理 tuilan_rosters.main 的 holds 字段，账号键如 02，槽位键如 01_2。暂停独立于 enabled 和 verified。jjc_account_runtime.py 在任务调度和请求时检查并处理故障，scripts/jjc_pool.py 补槽前检查。管理员命令与恢复规则见 docs/references/runbook.md。

## 独立账号部署（2026-12-29，替代共享四槽）

清单 revision 6 开启 external。Bot 根目录 .jjc-external 控制内嵌消费关闭，继续管理、派发与通知。scripts/jjc_pool.py 按账号执行验证和同步，01、02 各四个 Worker。deploy/jjc 负责容器、定时核对、独立网络和备用切换。部署与恢复见 docs/references/runbook.md。旧运行记录只说明当时状态。

## 竞技账号独立运行（2026-12-29）

7dd9b2a 已部署。01 已从 Bot 全局 TICKET 一次性加密迁移，02 保留原密文，两个账号版本 1 均已通过受保护历史接口检查并启用。清单 revision 5。四个 Bot Worker 在角色边界重新分配，按版本校验每次请求。外部 CLI 仍走全局入口。仅明确过期后更换票据且验证成功才自动恢复，手动禁用优先。告警走 status_monitor 管理员私聊，实际送达取决于 QQ。操作见 docs/references/runbook.md。

## 排行榜个人指标 SK01 变更恢复（2026-12-29）

JJC_ROLE_IDENTITY_RECOVERY_ENABLED 与 JJC_SK01_RECOVERY_ENABLED 同时开启才允许个人指标轮换。默认关闭后一个。普通精确本地匹配与 identity_only 共享当前指标、双历史、回放、复核指标的五次总预算。只改 SK01 与观测字段，归档和事件语义见数据库设计。显式 SK01、旧标识失效、多重身份变化均不自动轮换。后台同步、近期对局、CLI 和榜单统计无新增迁移权限。运行与补记见 docs/references/runbook.md。

## 排名独立证据恢复（2026-12-01，已发布并完成24人补齐）

需求与验收见 `openspec/changes/archive/2026-12-01-jjc-ranking-evidence-recovery/`。完整定位一致但SK01不同产生专用失败，仍拒绝实时发布，仅可用独立本地证明恢复本轮心法；真实身份/scope/租约/发布完整性失败继续停止。当前大区完整见证和全部候选唯一G可与同G历史大区记录并存，新例外classification_only不得获得canonical/显示绑定或队列写权。原榜缺账号的个人心法仅在双SK一致、双读和最新在窗对局区服分数匹配时可用，武器service/repo零读取拒绝、reader强制未知且无队友，旧账号齐全路径兼容。

管理修复 `src/services/jx3/jjc_ranking_snapshot_repair.py` 只接受显式原未知集合和已验证替换行；保留其余冻结行完整BSON、原anchor/header/policy/checked_at，纯聚合重建统计/revision，以真实完成时间和单summary原文CAS发布，支持幂等、未知结果读回及受控回滚。普通读/后台不自动修旧榜，不重选全榜装备，不重算独立峰值；实际操作须先冻结原始榜单并验证BSON备份。新无账号证明发布后，回滚须先CAS恢复数据或保留兼容reader。

个人原榜局部ID明确缺失时保留`game_role_id=None`，不借画像role_id；同样要求双SK、最新在窗对局tuple和双读稳定，普通数字身份证明仍须正ID。旧正ID来源及仅缺key时的合法role_id兼容不变，非法非空/0/bool不可降成缺失。严格新个人proof使用私有schema_version=2和latest_record核验原榜区服分数，head可负；latest_win独立用于投票及武器，负head不进入任何胜局样本。旧v1结构、验证及hash保持，先部署兼容reader后发布v2数据。安装后的真实原行验收发现并覆盖这些边界，见change V3/V4及增量review。

运行源码f85d34a于14:33:57+08发布，双Python各853通过/0skip，5项独立复现基线另列；生产组合525通过/14环境跳过，方案/代码/部署独立对抗闭环。固定1796096420快照经零写prepare、验证备份与单summary CAS由976补至1000/1000，976整行BSON保留。首次写超时后精确读回候选，后续同候选确认0写；四范围flat/14组detail/full-lean/bootstrap/隐私及HTTP/QQ/4worker、15源码配置/402快照元数据/3源比赛守卫通过。未确认装备保持未知、无队友，不重跑全榜。PR #34保持Open，正式规格已同步归档；不确定写入不能按未写处理，须保留reader先读回。

本文件是仓库级项目上下文单一事实源。`AGENTS.md` 与 `CLAUDE.md` 不再重复维护项目说明；涉及仓库事实、架构、约束、验证、文档联动时，统一以本文件为准。

## 你在维护什么

- 这是一个基于 NoneBot2 + OneBot V11 的剑网 3 QQ 机器人，同时暴露 FastAPI HTTP API。
- 入口是 `bot.py`，负责启动 NoneBot、注册 OneBot V11 适配器，并挂载 HTTP 路由。
- 插件从 `src/plugins/` 自动加载。
- 当前代码已经从“单文件插件”演进为分层结构，新增功能应优先落入现有层次，而不是继续堆进 `src/plugins/jx3bot.py`。

## 开始之前先读

1. `README.md`
2. `project-architecture.md`
3. `project-roadmap.md`
4. `project-history.md`
5. `docs/design-docs/index.md`
   - 数据库相关改动必须补读 `docs/design-docs/database-design.md`
6. `docs/references/index.md`
7. `docs/PLANS.md`
8. `openspec/specs/` 与相关 active change
9. `docs/exec-plans/index.md`
10. `docs/tasks/all-tasks.md`

如果任务只涉及部署，再补读 `README-Docker.md`。

## 常用命令

```bash
# 启动
python bot.py

# 容器入口（启动 mpimg 静态服务 + bot）
bash start.sh

# Docker
docker compose up --build -d

# 验证插件加载
nb plugin list --json

# 手工测试推栏接口
python test_tuilan_match_history.py

# 类型注解兼容性检查（Python 3.9）
python -m py_compile src/api/routers/<router>.py
python -m py_compile <相关 service/storage 文件>
```

## 当前真实结构

- `bot.py`: NoneBot 启动入口，注册 OneBot 适配器与 HTTP 路由。
- `src/plugins/`: 消息入口层，只做命令匹配、参数提取、调用 service、发送消息。
- `src/plugins/jx3bot_handlers/`: 各命令 handler 注册与薄逻辑。
- `src/services/jx3/`: 业务编排层，负责查询流程、缓存策略、仓储调用。
- `src/services/jx3/singletons.py`: 共享对象装配，只做实例组装（Jinja env、repo、service 实例），不追加新的业务逻辑。
- `src/infra/`: 外部系统适配层，如 HTTP、截图、jx3api 请求封装。
- `src/renderers/`: 模板渲染、图片生成、消息输出辅助。
- `src/storage/`: 存储适配与工厂。
- `src/api/routers/`: 对外 HTTP API。
- `templates/`, `mpimg/`, `data/`: 模板、缓存图片、运行数据。

## 分层架构与依赖方向

依赖方向固定为：`plugins -> services -> infra/storage`，`utils` 只能被依赖，不能反向引用上层。

| 层 | 目录 | 职责 | 禁止 |
|---|---|---|---|
| 入口 | `bot.py` | 启动、注册适配器、挂载 API | — |
| 消息表现 | `src/plugins/`, `src/plugins/jx3bot_handlers/` | 命令匹配、参数提取、调用 service、组织回复 | 写业务逻辑、散写外部请求 |
| 业务编排 | `src/services/jx3/` | 查询流程、缓存策略、多数据源聚合 | 依赖 NoneBot 事件/Message/Bot；发送消息；渲染细节 |
| 外部适配 | `src/infra/` | HTTP、截图、第三方 API 封装 | 写领域规则、命令分发 |
| 存储 | `src/storage/` | 统一存储抽象与访问 | 存储抽象中写业务逻辑 |
| 渲染 | `src/renderers/` | 模板渲染、图片生成 | 写业务判断分支 |
| HTTP API | `src/api/routers/` | FastAPI 路由、参数校验、调用 service | 直接读写文件、调用截图/消息发送 |

## DDD 修改流程

以后修改项目时，默认按 DDD 思路推进：

1. 先设计用例：明确触发入口、参与角色、输入输出、业务规则、异常分支和验收标准。
2. 再修改代码：把领域规则放在 `services` 可编排的业务层或更内聚的领域对象中，入口层只做参数提取和调用，外部系统能力通过 `infra/storage/renderers` 适配。
3. 最后验证用例：针对设计用例逐项执行自动化或手工验证，说明覆盖到的正常路径、异常路径，以及无法离线验证的外部依赖。

如果现有代码尚未完全符合 DDD 分层，优先在本次改动范围内收敛边界，不为无关模块做大规模重构。

## 需求交付流程

以后修改本项目时，默认遵循 `docs/PLANS.md` 定义的需求级交付流程：`需求澄清 -> 方案文档 -> 执行计划 -> 开发实现 -> 测试验证 -> review -> 验收归档`。该流程适用于实现、重构、排查修复、文档联动等仓库任务。

中大型需求默认在 `openspec/changes/<change-id>/` 下建立 change。开始前先读取 `openspec/AGENTS.md`、相关 `openspec/specs/` 基线和 active change。change 内至少按需维护：

- `proposal.md`
- `design.md`
- `tasks.md`
- `specs/<capability>/spec.md` delta
- `test-plan.md`
- `review.md`
- `acceptance.md`

执行规则：

1. 先与用户澄清需求，明确目标、入口、影响范围、非目标、兼容要求和回滚要求。
2. 需求澄清后先输出方案文档，方案确认后再输出执行计划。
3. 执行计划必须细化到具体开发方案设计，覆盖涉及模块、文件和分层边界、数据结构与存储、API/前端/定时任务/缓存/外部接口改动点、验证命令、手工回归路径、风险与回滚方案。
4. 执行计划经用户或项目 owner 确认前，不开始业务代码实现。
5. 实现过程中按计划逐项修改代码或文档，不随意扩大改动范围，并持续更新进度、决策、发现、测试和 review 记录。
6. 中大型改动优先按 `subagent-implementation` skill 拆分可并行任务；测试、冒烟和 review 也可由子 agent 辅助执行，但主 agent 负责最终整合、跑测和结论。
7. 完成后运行计划中定义的自动化验证和最小冒烟；无法离线验证的外部依赖，补充手工回归路径和风险说明。
8. 对照方案、执行计划和 diff 做 code review，确认实现、测试和文档没有偏离方案。

小范围修复、历史计划续做或项目 owner 明确要求时，可以继续使用 `docs/exec-plans/active/` 单文件计划，并同步 `docs/exec-plans/index.md`。纯问答、只读排查、运行验证命令、数据查询、git 操作、以及不改变仓库文件的临时诊断命令可不新增计划文档。

## 强约束

- 运行时基线是 `Python 3.9+`。新增类型注解必须兼容 Python 3.9，不要在 FastAPI/Pydantic 会解析的代码路径里使用 `str | None`、`dict[str, Any] | None` 这类 `|` 联合写法，统一改用 `typing.Optional[...]`、`typing.Union[...]`。其他位置也尽量不用。
- `services` 不得直接依赖 NoneBot 事件对象、`Bot`、`Event`、`MessageSegment` 或发送消息。
- `renderers` 只负责渲染，不写业务决策。
- 新增外部调用时，优先补到 `src/infra/`，不要在 handler 或 service 中直接散写请求。
- 配置优先来自环境变量和 `config.py`，秘钥、票据、Cookie、邮箱、内网地址不得硬编码进代码和文档。
- 群配置、订阅、服务器别名缓存、运行时缓存统一走 `src/storage/`，当前优先使用 MongoDB 相关 repo（如 `src/storage/mongo_repos/`），不新增裸 `open(...)` 或 JSON 文件读写。
- 数据库设计以 `docs/design-docs/database-design.md` 为准。新增、删除、重命名集合或字段，调整索引、TTL、迁移脚本、存储归属时，必须同步更新该文档。
- JJC 统计文件写入 `data/jjc_ranking_stats/<timestamp>/summary.json`，明细按需拆分在 `details/` 子目录。

## API 响应格式

所有 HTTP API 返回统一结构：

```json
{"status_code": 0, "status_msg": "success", "data": {}}
```

路由注册见 `src/api/__init__.py`，响应构造走 `src/api/response.py`。

## 文档更新规则

- 四个公开 JJC 入口共用 `public/jjc-mobile.js` 和 `public/jjc-mobile.css`。700px 及以下启用移动详情栈与窄屏布局。修改后使用已安装 Playwright Chromium 的环境运行 `python tests/jjc_mobile_browser.py`。
- `public/index.html` 与 `public/jjc-ranking-stats.html` 是同一个排名页面的两个入口，内容须保持一致；修改任一入口后同步另一个，并运行 `python -m unittest tests.test_jjc_data_center_navigation`。公开四个 JJC 页面与隐藏监控页 `public/jjc-sync-queue.html` 统一由 `public/jjc-site.css` 控制清爽现代浅色设计变量、内容最大宽度（1920px）与页面边距，不在单页覆盖 `.page` 宽度；四个公开页面导航栏严格保持 `心法排名 / 对局查询 / 心法对阵` 三项，不暴露 `jjc-sync-queue.html` 链接。
- 改动启动方式、端口、环境变量时，同时更新 `README.md`、`README-Docker.md`、`docs/references/runbook.md`。
- 改动模块边界、目录职责时，同时更新 `project-architecture.md` 和 `docs/exec-plans/active/refactor-plan.md`。
- 改动 API 路由时，同时更新 `README.md` 中的接口说明。
- 改动数据库集合、字段、索引、TTL、迁移脚本或存储 repo 时，同时更新 `docs/design-docs/database-design.md`。
- 改动手工验证路径时，同时更新 `docs/references/runbook.md` 的回归清单。
- 生成阶段性执行计划时，写入 `docs/exec-plans/active/` 并同步更新 `docs/exec-plans/index.md`；相关代码提交后，才可将计划移入 `docs/exec-plans/completed/` 并更新索引。
- 新需求采用 OpenSpec change 时，方案、执行计划、规格 delta、测试、review、验收文档之间口径必须一致；验收后先同步进 `openspec/specs/`，再归档 change。

## 心法对阵胜方筛选（2026-11-30）

`POST /api/jjc/matchups/search` 新增可选 `winner_side=all/a/b`，默认all，至少一侧心法非空才能指定胜方。按配置匹配方向和既有won字段在分页及全部facet前裁剪；镜像阵容单场不重复，统计、总数、缺分数及列表一致。页面支持URL、交换跟随阵容、重置和在途响应失效，明确提示筛选后统计口径。无字段/索引/配置/依赖或上游变更；实现0a59215已部署并完成真实API/UI验收，4worker及配置守卫正常。方案、测试、独立review、发布与回滚记录见 `openspec/changes/archive/2026-11-30-jjc-matchup-winner-filter/`，PR #25已由用户合并（main 4462aff）。正式合同见 `openspec/specs/jjc-matchup-statistics/spec.md`。两版本各139项本功能测试通过，扩大回归中角色历史旧7个错误在未修改main独立复现并单列。

## 已知遗留问题

- 多处仍使用 `print()` 而非结构化日志，详见 `docs/exec-plans/active/refactor-plan.md`。新代码使用 `nonebot.logger` 或 `loguru`，不要继续新增 `print()`。
- `src/utils/defget.py` 仍有向 handler 的兼容导入，涉及相关改造时注意依赖方向不要继续恶化。

## 常用验证

### JJC 当前赛季

JJC 大橙武以 `weapon_quality == 5`（接受字符串或整数）且武器名称命中 `config.JJC_LEGENDARY_WEAPON_NAMES` 判断。白名单保留旧等级 28 个名称，并追加苍生铸世新 50 级 33 个名称；无需小橙武排除配置。无名称或未知名称不算大橙武。两个排名页面的 `LEGENDARY_WEAPON_NAMES` 与后端配置同步，名称变更需同时更新三个位置。新生成的统计使用新配置，已保存的 `legendary_count_map` 不自动重算；部署后重启后端以载入配置。2026-11-07 已发布生产白名单和两个排名页面并重启验收，4 个内部 worker 已恢复同步；发布记录见 `docs/exec-plans/completed/jjc-cangsheng-legendary-weapons-plan.md`。

验证：`.venv/bin/python -m unittest tests.test_jjc_weapon_quality tests.test_jjc_data_center_navigation tests.test_jjc_ranking_stats_frontend tests.test_jjc_kungfu_display`。武器测试实际运行 Node 校验前后端全部名称及空值判断，覆盖 summary、图片占比和紫武筛选。

当前 `config.py` 使用“苍生铸世”赛季，`CURRENT_SEASON_START="2026-11-05"` 为竞技场开放日期（北京时间零点边界），用于排名周次、同步窗口、角色对局查询、参与者投影和最新对局刷新。周次沿用周一换周规则：2026-11-02 至 11-08 所在周为第 1 周，11-09 起为第 2 周。资料片于 10-29 公测，不使用该日期计算竞技场周次。修改配置后须重启 bot 与独立 worker；前端赛季名称和周次从统计快照读取，新赛季快照生成后自动展示。

对局历史仅展示当前赛季：排名角色近期查询（含缓存及预热）按开赛时间过滤，无时间记录不展示；近期缓存的赛季名称及起点必须与当前配置一致。上游时间倒序历史进入旧赛季后停止分页。心法对阵查询在仓储统计前截断跨赛季区间，已同步列表按赛季名称和比赛时间双重过滤。旧赛季原始数据和历史排名快照仍保留，无需清库。

14 日最高分使用快照所属赛季：`window_start=max(anchor-14天,season_start_time)`，先过滤参与者再按角色取最高分、排序及截取。定时任务、API 即时聚合与心法详情共用 `JjcPeakScoreRankingService`。结果沿用 version=1 和原唯一键，新增 `aggregation_scope=season_bounded_v1`、`season_id`、`season_start_time`；当前赛季缺少或不匹配元数据的 done 结果失效。生成先计算再原子发布，写失败必须传播，旧有效结果保留。历史 legacy 已存结果保留，边界未知不重算；已修正历史保存其原赛季边界供下次切季读取。`scripts/rebuild_jjc_peak_score_rankings.py --mode dry-run|apply|verify --season <当前赛季>` 定向处理全部锚点/两类分数，默认只读 dry-run，apply 前另行备份。实现与验收见 `openspec/changes/archive/2026-11-09-jjc-peak-score-season-boundary/`。2026-11-09 11:05 已部署，当前赛季 8 个锚点两类分数共 16 份结果完成重建和校验，公网四范围及详情验证通过；旧赛季保留，生产配置哈希未变，4 worker 在线。

### JJC 最新对局受控刷新

`openspec/changes/jjc-safe-live-refresh/` 记录最新摘要方案及预算桶回退决定。最新摘要由独立 worker 拉取，页面仍读 Mongo，不推进完整历史水位或写统计事实。推栏调用恢复为 `src/utils/tuilan_request.py` 的直连实现，不使用共享预算桶、并发许可、小时/日配额或共享暂停。签名密钥和设备 ID 沿用已提交版本默认值，可通过环境变量覆盖；票据可在 `runtime_config.json` 中配置。`JJC_LIVE_REFRESH_ENABLED` 默认 0，启用前须配置有效凭据与 `JJC_LIVE_SOURCE_SECRET`。

前端刷新提交 `POST /api/jjc/ranking-stats/synced-role-refresh`，随后最多轮询本地列表 10 次。最新摘要仍保留任务槽位、角色冷却和来源限频；原有详情与角色查询恢复直连行为。

验证：`.venv/bin/python -m unittest tests.test_tuilan_request tests.test_jjc_live_refresh`；独立 Mongo 测试需显式 `JJC_TEST_MONGO_URI`，禁止指向生产库。

- 本地启动: `python bot.py`
- 插件快速检查: `nb plugin list --json`
- 手工脚本: `python test_tuilan_match_history.py`
- 改过 FastAPI 路由、Pydantic 会解析的函数签名或新增类型注解后，至少执行一次 `python -m py_compile <相关文件>`，重点确认没有 Python 3.9 注解兼容问题。
- JJC 对局详情快照相关单测：
  ```bash
  python -m unittest tests.test_jjc_match_detail_snapshots tests.test_jjc_snapshot_repo tests.test_jjc_match_detail_hydration
  python -m py_compile src/services/jx3/match_detail_snapshots.py src/storage/mongo_repos/jjc_match_snapshot_repo.py src/storage/mongo_repos/jjc_inspect_repo.py
  ```

外部接口较多，很多验证依赖在线服务。无法离线证明正确时，至少补充手工回归路径。


### JJC 排名心法本地统计与后台画像刷新

当前默认关闭的 `JJC_RANKING_KUNGFU_CACHE_ENABLED` 控制缓存优先统计，`JJC_KUNGFU_REFRESH_ENABLED` 独立控制bot内单消费者。结果归 `role_identities.jjc_kungfu`，长期任务归独立 `jjc_kungfu_refresh_queue`；先条件发布角色后确认任务，租约/token/角色级generation提供至少一次恢复，不用事务/control/心跳。缓存未命中按排名逐个直接查询并等待，成功写回角色且计入本轮，真实查询失败保留未知；显式历史tag沿用旧路径。scope切换先停旧消费者、统一配置重启；任务不可TTL/归零重建，发现版本完整性异常先停旧写入实例再恢复。

新client只拉indicator/history，复用共享签名构造与异步HttpClient，service共享纯心法判定，singletons仅装配且按需校验配置。默认6小时刷新、24小时最大可用、48小时上榜追踪，可覆盖的三个环境变量分别为 `JJC_KUNGFU_REFRESH_SECONDS`、`JJC_KUNGFU_MAX_STALE_SECONDS`、`JJC_KUNGFU_TRACK_SECONDS`。仅一个部署实例启用消费者，Mongo原子领取不保证多实例全局请求限速。配置/回滚与测试见README、runbook及change；2026-11-06已按用户授权发布并开启生产两开关，初始预热持续进行；生产时效和覆盖率以实际快照为准，发布证据见change内deployment.md。

### JJC 排名身份验证与本地心法兜底

迭代`jjc-ranking-semantic-identity-guard`修复新默认统计把画像观察时间更新误判为身份变化：初始小身份绑定、两个来源与既有严格保护真假保持，普通观察时间值不参加身份相等；不要求普通查询具备strict标记。允许缓存的缺失者在锁前/锁内有界重读同身份、核对冻结scope后复用合法缓存，取得方式仍为cache，不新增队列代次或拼接其他代展示包；关闭缓存和通用query_now保持强制查询语义。既有发布/恢复CAS、同步授权、personal无队友与旧快照不变。业务3f18578/测试dac51a2于2026-12-01 11:34+08按三源补丁上线；双Python各666通过（644+22独立进程，单列1条已复现存量架构断言）、生产427通过/11环境跳过，三路独立对抗review闭环。安装后10个真实只读cache探针零外呼，HTTP/QQ/4worker、11源码/配置守卫、旧711榜及原始对局核对通过。归档`openspec/changes/archive/2026-12-01-jjc-ranking-semantic-identity-guard/`，业务PR #32已由外部合并；归档文档另提后续PR，本会话不执行合并。下一次新默认统计生效，旧711不重算；不承诺272人全部恢复或固定耗时。

当前迭代 `jjc-ranking-personal-history-self-only` 处理剩余8人的个人展示。原榜同一行的 `personInfo.gameGlobalRoleId` / `globalId` 是 SK01 本人历史来源；不送入数字身份解析器。既有合法心法结果优先，只有两个身份/本地兜底开关均开启且原路径合法未知时，才进行独立本人 history 双读。`personal_history` 为独立第五态，缓存覆盖率仍只计 fresh/stale，分类覆盖率包含本人历史。新成员私有 `ranking_personal_history_evidence` 绑定原榜、scope/anchor、两次观察与本人 packet；不授权数字G、当前display绑定、权威缓存或队列写入。packet 为 `personal_history_v1`，只展示本人心法与最新胜场武器，队友固定为空，不因队友隐藏使全榜装备无效；个人武器缺失不回退旧局。normal成员保持原绑定及队友行为，V1/V2公开输出共用嵌套白名单，GET不外呼、不重写旧榜。运行预算、字段及撤销规则见 database-design/runbook；业务58e27a2于2026-11-30 23:26+08上线，双版本各762项、生产组合303通过/11环境跳过，独立核心/消费者/安全review闭环。安装后原8人10胜10票、3橙5紫且队友空，旧25分类、原始源/旧榜/配置守卫不变；HTTP/QQ/4worker正常。技术验收于12月1日归档到`openspec/changes/archive/2026-12-01-jjc-ranking-personal-history-self-only/`，PR #30已由外部合并；归档文档另提后续PR，执行者不自动合并。新默认统计采用新口径，不重算旧结算榜。

后续迭代`jjc-partial-match-target-kungfu`已按用户批准发布：原始部分对局继续按实际玩家保存，不补造第六人；已独立验证身份的目标，其同场身份连接、比赛类型/ID/时间、本人胜负及心法可信时，其他玩家缺行不阻断个人心法取样。目标自身缺失/不可靠或明确冲突仍未知，不跳坏票补第11胜。新推断recent_wins_v2/2在冻结/公开证据记录部分阵容样本数量，reader兼容v1/1（旧v1缺version也保留兼容），两个排名入口同步提示“含N场阵容资料不齐”。身份B/C授权与完整阵容事实保持独立校验。业务1e6bc57于2026-11-30 21:38+08部署，双版本各550项、生产组合239项（3Node skip、本地已测）、独立功能/安全review及HTTP/QQ/4worker验证通过；已安装代码威龙10胜10票隐龙诀，含275091118且部分计数1，原缺失33累计25可分类，旧24无回归、8缺桥仍未知。3原始源/旧榜/config守卫不变。此段优先于下文ca3264a阶段旧人数门槛；技术验收与撤销见`openspec/changes/archive/2026-11-30-jjc-partial-match-target-kungfu/`。回退行为必须保留v2 reader，不能让已发布新证据不可读。

`JJC_RANKING_VERIFIED_IDENTITY_ENABLED` 与 `JJC_RANKING_LOCAL_KUNGFU_FALLBACK_ENABLED` 默认均为 `0`，支持环境变量和私有 `runtime_config.json`；每轮统计开始冻结开关，配置改动后重启。只影响默认当前榜的新统计，显式历史 `tag` 保留兼容算法，GET 读取和后台刷新不会重写旧结算榜。历史结算榜重算须另行授权。

新增 `jjc_ranking_identity_evidence.py` 将原始榜单定位与数字 `global_id` 做本轮只读关联；`jjc_ranking_history_repo.py` 有界读取原始 `jjc_match_detail` 并比较两次完整相关观测；`jjc_ranking_local_kungfu.py` 按已验证数字身份在 `max(赛季起点, anchor-14天)` 至 anchor 内选最近10胜，以至少3票且严格过半判心法。已经验证同一数字身份后，旧名字、旧服和旧局部角色ID可用于该角色自己的历史局；仅拆与该局server相等的末尾`·server`，保留`@...`。历史别名不能授权当前查询、合并画像或复制权威缓存。

部分历史详情/回放与明确身份冲突分开：所有可见字段及原榜定位对应数字身份仍参加判重，部分记录不作为授权见证，其他完整一致见证可授权；仅部分证据返回`evidence_incomplete`。最近10胜取样仍要求完整3+3与6人回放，不跳坏局补更老胜场。2026-11-30原始回源3场均为3+2详情、5人回放，未以缺失源覆盖主表；8个原榜定位在线indicator为7个空角色及1个错人，不按历史同名候选强绑。第二阶段ca3264a已于当日20:39发布，新增3人心法可恢复，威龙身份通过但坏胜局阻断心法；原缺失33人累计24可分类，旧21无回归。两版本各418项、生产组合165项通过（生产2 Node skip、本地已测），独立功能/安全review闭环，HTTP/QQ/4worker及原始数据/旧榜不变验证通过。明细见change内`remaining12-evidence.md`及`remaining12-delivery.md`，旧结算榜未重算。

合法实时缓存仍优先；实时失败用结构化 `query_now_outcome` 区分上游错误与身份、租约、版本及不确定发布，完整性错误不能被兜底掩盖。本地结果只冻结在本轮成员，标记 `kungfu_freshness=local_history`、`kungfu_source=local_match_history`、`kungfu_acquisition=local`，不写 `role_identities.jjc_kungfu`、不推进队列代次或同步水位，`verified_at/publish_version` 不冒充实时验证。无当前display binding时心法可成功，装备仍未知。

新完整快照满足 `fresh+stale+local_history+unknown=total`；`kungfu_cache.coverage=(fresh+stale)/total`，`classification_coverage` 为全部合法已分类成员占比。旧成员缺freshness不能补成fresh或unknown；无法由同一成员集还原时缓存覆盖率为null/未记录。共享 `ranking_member_revision` 对旧指纹保持兼容，对新证据、来源和观测时间绑定版本。公开输出只保留最小来源、窗口、样本时间、算法、样本数/票数及至多10个match ID，内部身份定位和原始证据不公开。

发布须同时更新后端、`public/index.html`、`public/jjc-ranking-stats.html` 与 `public/jjc-equipment-view.js`。先发布读兼容，核验只读证据后分阶段开关；回滚保留含新字段的快照并使用支持local_history的reader。实现、测试与交付状态见 `openspec/changes/jjc-ranking-verified-identity-local-fallback/`，以其中acceptance/delivery实际记录为准。

### JJC 排名统计强制队首同步

每次实际排名统计为范围内有效角色发起独立同步请求，包含心法未知成员；同轮即时与保存补偿共用运行标识，复用榜单 cache_time 的下一轮仍可重新排队。冷却/完成/失败立即 queued，已排队移动至最新排名批次队首；不因 priority>=1 跳过。禁用角色仍跳过，syncing 仅持久化最新待请求，在有效租约释放或过期恢复时合并补排一次，不抢占当前执行。全局暂停仍生效，查询保存快照不入队。

主/兼容队列增加四个调度字段与 idx_status_ranking_front；最新排名批次、原始名次优先于普通 priority/FIFO，列表/位置/领取一致。同步仍从最新页查最近14天并按当前赛季截断、复用已有详情。实现记录：openspec/changes/archive/2026-11-07-jjc-ranking-force-sync-front；2026-11-07 已按用户授权提交并发布；生产候选382项通过，QQ/API/双队列索引及4个内部worker验收通过；单角色冷却重新插队由真实worker完成。详见该change的deployment.md。需统一更新 bot/独立 worker，停旧消费者后升级；不能混用新生产者与旧 worker。回滚先物化 pending 为普通 queued，详见 runbook。

验证：`.venv/bin/python -m unittest tests.test_jjc_ranking_force_sync tests.test_jjc_sync_worker_queue tests.test_jjc_match_data_sync tests.test_jjc_ranking_stats_repo tests.test_jjc_ranking_command_tag`。真实 Mongo：`JJC_TEST_MONGO_URI=mongodb://127.0.0.1:27029/ .venv/bin/python -m unittest tests.test_jjc_ranking_force_sync_mongo`，仅允许该显式本地隔离端口与随机测试库。


### QQ 战绩 JX3API 新响应兼容（2026-11-23）

`src/infra/jx3api_compat.py` 将 `/arena/recent` 的整数 `status=200` / 对象 `detail` 适配为旧命令 `code/msg/data`，业务错误使用字符串 `detail`，畸形响应失败；其他端点与旧响应保持原语义。该端点访问令牌放 `token` 请求头，server/name/ticket 仍为查询参数。官方契约 https://www.jx3api.com/#/arena/recent ，HTTP200不等于业务成功。验证：`python -m unittest tests.test_jx3api_compat tests.test_arena_recent_response`。发布及验收见 `docs/exec-plans/completed/arena-recent-response-plan.md`。

2026-11-23 20:55:39+08已部署37548e1三文件补丁，双Python各24测试及真实目标查询/图片验证通过；HTTP、QQ及4个同步worker正常。


### 新版 JX3API 及角色查询统一契约（2026-11-23）

共享compat覆盖项目现用13端点及装备/在线两端点的status/detail契约；token走请求头，ticket仅在文档要求的请求发送。资历迁/role/achievement；新闻id/时间、奇遇nullable时间、单服开服列表及业务失败提示同步修正。装备/属性/装分命令使用/calcd/attribute，展示全部已收录装备、面板和采集时间；在线/在线状态/角色在线通过POST /role/online/status即时读取，严格身份匹配与布尔游戏状态，推栏登录不算游戏在线，异常/缺失为未知。相关服务在role_queries.py，POST适配在infra/jx3api_online.py。需求、覆盖表、测试、发布状态以openspec/changes/archive/2026-11-23-jx3api-current-contract-and-role-queries为准。

2026-11-23 21:24:55+08已按原生产组合叠加88d779b的18文件补丁，21:26:34+08真实装备/在线及HTTP/QQ/4worker验收通过；资历样本受魔盒未绑定限制，旧通知2项基线断言不计本次通过。


### 装备物品图标

装备与镶嵌物使用上游iconId对应的魔盒PNG；service保留名称并附加图标模型，装备渲染专用helper将有界预取结果内嵌，避免浏览器外链加载依赖。infra限制固定源、安全ID、4并发、6秒预取、32KiB/256像素及PNG块CRC，正缓存LRU256/24h；失败回退原名称，五行石显示短等级。通用截图及其他模板不改；实现与部署见docs/exec-plans/completed/equipment-icon-display-plan.md。

2026-11-23 21:52:17+08已部署图标R2（b8d0378功能+7c831f3冷连接预算），21:54:57+08验收通过。真实有效图标超时仍会单项文字回退，不承诺第三方源始终可用；源/配置/QQ/HTTP/4worker守卫及双版本110测试通过。

### 装备移动展示与配装筛选（2026-11-24）
装备无筛选沿用/calcd/attribute；指定完整心法及类型走/calcd/detail（format=calcd）；单项筛选先读/calcd/records的detail.equipList元数据，按唯一最新有效时间选择组合。响应身份/心法/类型不匹配、缺失或候选不明确均明确报错。类型支持PVE/PVP与四种中文类型，无历史赛季选项。760宽单列显示12核心属性、全部装备、图标/等级及采集信息，内部ASCII属性代码不展示但保留原数据。见openspec/changes/archive/2026-11-24-equipment-mobile-and-loadout-filters。部署代码7e0bf6c；2026-11-24 12:28:40+08启动，真实筛选/手机渲染及QQ/HTTP/4新worker验收通过。

### 心法别名（2026-11-24）
装备/属性/装分的裸尾心法及心法=/kungfu=先经services/jx3/kungfu_aliases.py的纯resolver转换标准名，再走原配装查询/URL缓存。独立静态Python映射覆盖32目录心法加洗髓经共33种；支持中文简称/俗称、大小写和全角英文。tl/cy及多心法门派名提示候选，不猜测；单token或完整服务器后的角色token保留身份。来源与完整表见docs/references/kungfu-aliases.md。本轮不改JJC目录、HTTP/网页筛选及库表。

心法别名f3cbacd已于2026-11-24 15:06:15+08部署，双版本170测试及真实别名/QQ/HTTP/4新worker验收通过，配置哈希不变。验收见openspec/changes/archive/2026-11-24-kungfu-alias-search。

### 排行榜本地最新胜场装备

`JJC_RANKING_LOCAL_WIN_EQUIPMENT_ENABLED=1` 后，按稳定角色 ID 读取本地当前赛季最新一场 3v3 胜场，统一提供装备、队友、橙武统计和紫武筛选。取最新胜场后装备缺失时保留未知，不向更旧胜场回退；心法分类保留原有来源。默认值为 0，支持环境变量与私有 runtime_config.json，修改后重启。`JJC_RANKING_DISPLAY_QUERY_ENABLED` 与 `JJC_RANKING_DISPLAY_OVERLAY_ENABLED` 是既有资料查询和展示覆盖开关，各自默认 0。

读服务使用专用 Mongo 连接和 singleflight，在原 1.5 秒 Mongo、2 秒 socket、8 秒构建、10 秒请求预算内完成整榜；超时或证据不一致时明确失败，不截断成员或丢弃异常证据。`JJC_EQUIPMENT_MONGO_HOST` 默认为空，仅在有明确部署需要时覆盖装备读连接的主机，凭据仍取部署配置。

开启前必须完成主表派生字段回填、索引校验与全榜只读预检。字段、索引及回滚限制见 `docs/design-docs/database-design.md` 和 `docs/references/runbook.md`。方案与验证记录见 `openspec/changes/jjc-ranking-local-latest-match/`；独立提交包验证见其中 `submission.md`。

### 心法查询取消 JX3API 兜底（2026-11-25，本地完成，未部署）

排名兼容心法查询保留现有缓存优先选项和推栏查询。榜单失败、角色不匹配、身份缺失、心法为空或异常时直接使用既有本地当前赛季胜场推断；不再请求JX3API或解析其竞技历史作为心法来源。未找到合法结果时返回kungfu=None、found=False及kungfu_unknown_reason=kungfu_unavailable，不写空心法缓存覆盖旧值。推栏成功资料及缓存预热保留，身份有效角色不因心法未知而停止同步。普通竞技查询与区服解析继续沿用各自原有JX3API能力，旧缓存和历史快照不清理。

JjcRankingService已移除专用token/ticket/jjc_query_url/defget_get注入和无独立调用的update_kungfu_cache。需求及验证见openspec/changes/remove-kungfu-jx3api-fallback/，Python3.13和3.9定向回归各372项通过；当前仅本地修改，线上尚未发布。

### 心法兜底移除已正式发布（2026-11-25）

用户后续明确授权PR与生产发布，PR #17（fix/remove-kungfu-jx3api-fallback）保持打开；正式环境两文件最小补丁已应用并重启验证，当前心法查询不再回退JX3API。四个新进程worker在线，公网元数据读取正常，源码/配置守卫和短时观察通过。既有推栏403导致的全局同步暂停保留，不代表恢复同步或鉴权修复。完整发布和回滚证据见openspec/changes/remove-kungfu-jx3api-fallback/06-delivery.md，本节优先于此前“未部署”记录。

### 全站模板图片与 HTTP 页面视觉统一（unify-visual-style，2026-11-26）

全部 22 个活跃 QQ 图片模板（竞技排名合图及 8 拆分图、竞技/jjc、装备、奇遇、万宝楼、订阅列表、交易行、烟花、资历、百战及百战角色、副本、群帮助 `qun.html`）与全部 5 个 JJC 静态网页统一接入清爽现代浅色设计系统（`#F3F6FB` 云白底、`#FFFFFF` 纯白圆角卡、`#4F6EF7` 靛蓝主色、`tabular-nums` 等宽数字、统一 `【夏鸥】bot` 页脚）。QQ 模板复用 `templates/_partials/` 共享片段并显式开启 `{% autoescape true %}`，画布统一为 `width=760, height="ck"`（等效 `380px @2x` 移动端单列竖卡，输出 `1520px` 宽）；`src/infra/screenshot.py` 的 `jietu` 先设目标窄视口并等待 `<img>` 加载后再测 `scrollHeight`。`public/jjc-sync-queue.html` 接入 `jjc-site.css` 顶栏与标题区，但公开四页不暴露其导航入口。验证：`python -m unittest tests.test_visual_style_unification tests.test_jjc_data_center_navigation`。变更记录见 `openspec/changes/unify-visual-style/`；提交 `15577ad` 已于 2026-11-26 14:02+08 部署线上并验收通过。

### JJC 排名读取性能

V2 bootstrap支持显式`omit_statistics=true`省略重复统计；旧contract=2及legacy保持兼容。装备动态读支持`expected_view_revision`条件响应，资格与身份绑定每次验证；相同版本返回空view和unchanged，撤销/停用/退役/reload仍处理。前端30秒轮询，首轮冻结视图延迟，两个排名入口保持一致。

专用读repo使用4条/最长60秒的已验证冻结视图LRU，热读projection排除members/ranges/statistics，重新绑定当前元数据；文档身份、revision及view时间元数据参与缓存键。公开bootstrap派生结果只保留2条并在新鲜上下文核验后使用。大对象验证/复制/投影通过有界线程任务执行（每owner最多4个实际任务），取消等待不提前释放真实线程槽，关闭排空后释放Mongo。单请求deadline覆盖IO和CPU等待。动态内容TTL上限60秒，仍核实前后资格和绑定。

变更与验证见`openspec/changes/jjc-ranking-payload-performance/`；本次不改变Mongo持久化schema或运行配置。

## 竞技同步健康监控灰度（2026-12-28）

见 openspec/changes/jjc-account-health。生产已部署独立命令 python -m scripts.jjc_health，默认仅读。01 legacy 表示旧配置存在，不代表鉴权成功。02 unconfigured 表示未接入。全局状态与 Worker 心跳独立判读。同步仍沿用原有单账号模式。已退役本机托盘及其专用监控接口。

## 动态账号监控（2026-12-29）
监控读取 tuilan_rosters/main，未配置时保留 01、02 兼容视图。脚本支持动态 ID，运维方法见 docs/references/runbook.md。此版本只改变监控范围，不改变原有登录、出口、同步 Worker 或全局暂停规则。多账号实际同步未验收。

## 推栏私聊账号管理（2026-12-29）
首次配置需完整提交 ticket、deviceid、platform、ua，后续同一命令可只提交要修改的字段。按绑定版本合并，内容不变时保留版本，实际变更时撤销旧验证并清理健康状态。

src/plugins/jjc_private_admin.py 接收 OneBot V11 私聊及 QQ 官方 C2C，按适配器校验管理身份。src/infra/jjc_private_ingress.py 在常规事件日志前拦截配置正文。src/services/jx3/jjc_private_admin.py 只允许管理员为已登记且禁用的独立账号直接保存配置。src/infra/jjc_profile_vault.py 使用持久化密钥加密后写入 MongoDB，兼容原有服务器文件读取。无需 Windows 常驻进程，现有同步消费者仍沿用原单账号。详见运行手册。
