# 执行计划索引

这里存放阶段性计划和技术债推进记录，按"进行中 / 已完成"组织。中大型新需求统一使用 `openspec/changes/`；`docs/exec-plans/` 主要承载历史计划、小范围修复、技术债和续做项。计划内实现、验证和 review 完成后，必须在提交代码前把计划从 `active/` 移动到 `completed/` 并同步更新本索引。

## Active

- `active/refactor-plan.md`: 当前主线重构、遗留问题和优先级

## Active OpenSpec

- `../../openspec/changes/jjc-ranking-payload-performance/tasks.md`: 已授权的排名bootstrap/条件轮询/有界缓存优化，测试review及补丁发布跟踪。

- `../../openspec/changes/remove-kungfu-jx3api-fallback/tasks.md`: 移除推栏失败后的JX3API心法兜底；实现及验证记录见change。

- `../../openspec/changes/jjc-ranking-kungfu-async-refresh/tasks.md`: 排名心法缓存优先与后台刷新；角色心法属性、独立队列与两步发布已实现并上线启用，TDD/独立审核通过，首轮预热及后续快照验收进行中。

- `../../openspec/changes/jjc-role-identity-recovery/tasks.md`: 角色查询 ID 最小修复的 TDD 操作计划；用户已批准，子agent开发/独立review闭环中，发布与线上验收待门禁通过。唯一计划位于 change，不在 active 下另建副本。

## Completed

- `../../openspec/changes/archive/2026-12-01-jjc-ranking-evidence-recovery/tasks.md`: 独立本地/个人证据恢复、私有v2最新对局见证与受控快照修复；f85d34a已发布，24人补齐为1000/1000并保留976整行，双版本各853/生产525+14环境跳过，独立对抗及公开API验收完成，PR #34保持Open。

- `../../openspec/changes/archive/2026-12-01-jjc-ranking-semantic-identity-guard/tasks.md`: 画像观察时间身份误判及排名专用缓存复用，dac51a2于12月1日11:34+08上线；双Python各666通过、生产427通过/11环境跳过，独立对抗review闭环，HTTP/QQ/4worker与旧榜守卫通过；业务PR #32已由外部合并，归档文档另提后续PR；不重算711旧榜。

- `../../openspec/changes/archive/2026-12-01-jjc-ranking-personal-history-self-only/tasks.md`: 原榜本人历史独立分类与本人武器、隐藏队友；58e27a2已上线，双版本762、生产303通过/11环境跳过及独立review闭环；原8人3橙5紫、旧25/旧榜/配置守卫保持，PR #30已由外部合并，归档文档另提后续PR，执行者不合并。

- `../../openspec/changes/archive/2026-11-30-jjc-partial-match-target-kungfu/tasks.md`: 部分对局按目标本人有效记录统计心法，1e6bc57已发布；双版本550、生产239含3Node skip、独立review和实际威龙10胜10票验证通过。保留原始/旧榜，v2 reader回退兼容；PR28已被外部合并，本轮另提后续PR，执行者不合并。

- `../../openspec/changes/archive/2026-11-30-jjc-matchup-winner-filter/tasks.md`: 心法对阵可选配置A/B获胜筛选；双版本测试、独立review及最小补丁线上API/UI验收通过，PR #25。

- `completed/jjc-seasons-503-optimization-plan.md`: JJC 赛季列表接口（`?action=seasons`）503 排查与四层优化（Mongo 复合索引、服务端聚合、services 层短 TTL+Singleflight 缓存、前端退避重试与防重入）

- `completed/jjc-ranking-missing-kungfu-dm-plan.md`: JJC 排名定时任务缺失心法名单改私聊管理员计划；两轮独立 Review 通过，38 项 Python 3.9 单测通过。

- `../../openspec/changes/archive/2026-11-24-kungfu-alias-search/tasks.md`: 33心法别名映射与装备命令解析。

- `../../openspec/changes/archive/2026-11-24-equipment-mobile-and-loadout-filters/tasks.md`: 手机大字紧凑装备图片及心法/配装类型筛选。

- `completed/equipment-icon-display-plan.md`: 魔盒装备/镶嵌物图标及等级、缓存和文字回退，b8d0378+7c831f3已部署；双版本110测试和真实图验证通过。

- `../../openspec/changes/archive/2026-11-23-jx3api-current-contract-and-role-queries/tasks.md`: 13接口迁移及装备/在线两能力，88d779b已部署；113本地/108生产依赖测试及真实接口/图片验收通过。

- `completed/arena-recent-response-plan.md`: QQ战绩status/detail及token请求头适配；24项双版本测试、真实查询/图片验证与生产部署完成。

- `../../openspec/changes/archive/2026-11-07-jjc-ranking-force-sync-front/tasks.md`: 每轮排名统计成员从队首重新同步；TDD、三路独立review与定向复评通过，e1ee55e已推送并发布，生产候选382项、QQ/API/索引及4worker验收通过。

- `completed/jjc-cangsheng-legendary-weapons-plan.md`: 新 50 级 33 个大橙武名称追加、空值兼容验证及生产发布验收

- `completed/jjc-cangsheng-season-config-plan.md`: 苍生铸世赛季配置及对局历史隔离，11-05 开赛当周为第一周；本地 342 项通过，生产 339 项通过及 3 项既有差异已复核，已发布验收

- `completed/jjc-ranking-admin-error-notification-plan.md`: JJC 排名定时任务统计失败时私聊管理员报错信息计划
- `completed/jjc-queue-sync-window-plan.md`: JJC 队列一次性同步窗口、默认 full 与排名 7 天入队计划
- `completed/jjc-match-detail-player-navigation-plan.md`: JJC 对局详情玩家跳转对局查询计划
- `completed/development-flow-requirements-gate-plan.md`: 开发流程迁移到需求目录体系计划
- `completed/jjc-role-indicator-mvp-count-plan.md`: JJC 角色 indicator 最佳字段改为 mvp_count 计划
- `completed/jjc-role-indicator-best-count-plan.md`: JJC 角色 indicator 最佳次数展示修复计划
- `completed/jjc-sync-log-noise-reduction-plan.md`: JJC 同步高频 INFO 进度日志降噪计划
- `completed/jjc-match-detail-replay-save-unification-plan.md`: JJC match_detail 写入入口统一保存 replay 计划
- `completed/jjc-role-identity-profile-history-cleanup-plan.md`: JJC role_identities profile_history 清理与热路径瘦身计划
- `completed/jjc-role-participant-projection-backfill-script-plan.md`: JJC 单角色参与者投影补齐脚本计划
- `completed/development-flow-review-smoke-plan.md`: 开发流程补充 review 与冒烟计划
- `completed/jjc-role-identity-global-id-index-query-plan.md`: JJC role_identities global_id partial index 查询命中修复计划
- `completed/jjc-role-identity-zone-role-id-index-plan.md`: JJC role_identities zone + role_id 查询索引计划
- `completed/jjc-match-detail-cache-hit-replay-background-plan.md`: JJC match_detail cache hit replay 后台补全计划
- `completed/tuilan-loguru-placeholder-fix-plan.md`: 推栏请求日志占位符修复计划
- `completed/jjc-match-detail-identity-projection-parallel-plan.md`: JJC match_detail 身份投影并发化计划
- `completed/jjc-ranking-schedule-concurrency-plan.md`: JJC 自动排名统计允许并发计划
- `completed/jjc-ranking-use-kungfu-cache-command-plan.md`: JJC 排名统计命令支持优先使用缓存心法计划
- `completed/jjc-match-detail-identity-projection-log-plan.md`: JJC 对局详情身份投影耗时日志计划
- `completed/jjc-bot-managed-sync-workers-plan.md`: JJC bot 启动时按配置托管同步 worker 计划
- `completed/jjc-synced-matches-compact-refresh-all-server-plan.md`: JJC 对局查询紧凑列表、刷新按钮与全服候选计划
- `completed/jjc-query-timeout-diagnostics-plan.md`: JJC 对局查询超时阶段耗时诊断日志计划
- `completed/jjc-synced-matches-async-render-and-queue-state-plan.md`: JJC 对局查询异步展示与排队状态文案计划
- `completed/jjc-ranking-role-recent-cache-warmup-plan.md`: JJC 排名查询复用 match history 预热角色近期对局缓存计划
- `completed/jjc-synced-role-matches-index-and-participant-projection-plan.md`: JJC 已同步对局列表页面、identity-only 搜索、本地对局读取、页面入队与参与者投影回填脚本批次日志方案
- `completed/jjc-synced-match-list-page-plan.md`: JJC 已同步对局列表页面、identity-only 搜索、本地对局读取与页面入队方案
- `completed/jjc-synced-matches-not-found-guidance-plan.md`: JJC 对局查询未命中候选、引导、公告反馈与入口收敛计划
- `completed/jjc-synced-matches-server-select-plan.md`: JJC 对局查询页面服务器下拉选择计划
- `completed/jjc-display-copy-simplification-plan.md`: JJC 排名与已同步对局页面文案、地图名称和排队状态展示简化计划
- `completed/jjc-ranking-schedule-and-live-kungfu-plan.md`: JJC 排名统计时间与实时心法查询计划
- `completed/jjc-ranking-sleep-interval-plan.md`: JJC 排名心法查询 sleep 调整计划
- `completed/jjc-ranking-kungfu-defget-failure-fallback-plan.md`: JJC 排名心法在 defget 失败时继续使用已缓存对局胜场兜底计划
- `completed/jjc-ranking-sync-priority-plan.md`: JJC 排名统计触发同步队列优先级与同步成功归零计划
- `completed/jjc-identity-backed-sync-queue-plan.md`: JJC 对局保存后身份投影与基于 `role_identities._id` 的同步队列改造计划
- `completed/jjc-role-global-id-governance-plan.md`: JJC 角色 replay `global_id` 主键治理、防回流、重建与审计收敛总体计划
- `completed/jjc-sync-worker-queue-redesign-plan.md`: JJC 对局同步 worker 多进程队列、优先级和队列页面重设计计划
- `completed/jjc-ranking-kungfu-history-win-fallback-plan.md`: JJC 排名心法缺失时基于当前赛季已缓存对局胜场的保守兜底计划
- `completed/jjc-sync-queue-mode-filter-plan.md`: JJC 同步队列页面按入队同步类型筛选计划
- `completed/jjc-ranking-role-cache-ttl-plan.md`: JJC 排名角色弹窗后端缓存统一 24 小时计划
- `completed/jjc-sync-remove-person-history-global-role-id-plan.md`: JJC 同步移除 person-history 补 SK01 计划
- `completed/jjc-sync-indicator-local-identity-plan.md`: JJC 同步详情玩家 indicator 请求优先复用本地身份计划
- `completed/jjc-ranking-history-selector-plan.md`: JJC 排名历史列表按赛季、周次和结算状态筛选计划
- `completed/html-py-commit-ignore-plan.md`: 提交指定 HTML/Python 改动并忽略 JJC 审计输出目录计划
- `completed/admin-command-help-plan.md`: 管理员命令帮助入口计划
- `completed/found-field-deprecation-plan.md`: `found` 字段降级与 `kungfu` 主判定改造计划
- `completed/jjc-role-recent-indicator-summary-plan.md`: JJC 角色 indicator 指标接口与 Mongo 缓存计划
- `completed/jjc-match-data-sync-person-history-cache-plan.md`: JJC 对局同步先查 Mongo 身份、减少 person-history 请求计划
- `completed/jjc-match-detail-failure-policy-plan.md`: JJC 对局详情失败重试、不中断角色同步与 no data found 终态缓存计划
- `completed/jjc-match-data-sync-batch-plan.md`: JJC 对局同步批量领取、多轮执行与后台运行计划
- `completed/jjc-match-data-sync-plan.md`: JJC 官方接口对局数据同步、QQ 管理入口、时间水位续拉与重启恢复计划
- `completed/jjc-ranking-date-url-decoupling-plan.md`: JJC 排行榜日期选择不再依赖或写入 URL timestamp 计划
- `completed/jjc-ranking-role-inspect-plan.md`: JJC 排名统计页角色下钻、最近 3v3 战绩与对局详情按需缓存计划
- `completed/jjc-ranking-stats-split-plan.md`: JJC 统计页 summary/details 拆分、按需明细加载与历史数据迁移计划
- `completed/jjc-role-recent-cached-team-icons-plan.md`: JJC 角色近期对局列表展示已缓存详情双方心法图标计划
- `completed/jx3api-endpoint-migration-plan.md`: JX3API 接口地址切换、不可用接口降级与回归计划
- `completed/mongo-migration-plan.md`: MongoDB 迁移总体计划与阶段性落地记录
- `completed/role-identity-jjc-cache-plan.md`: 角色身份模型、JJC 缓存拆分、旧 `kungfu_cache` 迁移、运行时切换与最终清理计划
- `completed/skill-rework-api-plan.md`: 技改查询与推送接口切换到 JX3API `skill/rework` 计划
- `completed/jjc-sync-log-enhancement-plan.md`: JJC 同步日志增加角色昵称、服务器、对局时间输出
- `completed/jjc-match-detail-role-name-normalization-plan.md`: JJC 对局详情角色名规范化与历史数据修复计划
- `completed/jjc-weapon-quality-classification-plan.md`: JJC 橙武名称白名单、紫武模式与橙武占比口径统一计划
- `completed/announcement-system-plan.md`: 系统公告功能（数据库、API、QQ 管理命令、前端页面）实现计划
- `completed/jjc-match-qixue-tooltip-plan.md`: JJC 对局详情奇穴改为文字标签展示，悬浮浮窗显示奇穴描述
- `completed/frontend-github-link-plan.md`: 前端页面添加 GitHub 链接与 issue 入口计划
- `completed/jjc-role-recent-hydration-plan.md`: JJC 角色近期列表返回前统一按对局详情缓存补水计划
- `completed/jjc-ranking-scheduled-cache-warmup-plan.md`: JJC 定时统计预热页面 Mongo 缓存与 indicator 主动刷新计划
- `completed/tuilan-endpoint-lock-plan.md`: 推栏接口按端点互斥、不同端点并发计划
- `completed/jjc-ranking-cache-label-clarity-plan.md`: JJC 排名角色弹窗缓存文案澄清计划
- `completed/jjc-person-history-role-match-plan.md`: JJC person-history 身份补全增加角色级校验计划
- `completed/jjc-audit-duplicate-global-role-id-merge-plan.md`: JJC 审计脚本：同角色多 global_role_id 检测、合并与历史归档计划
- `completed/jjc-ranking-stats-mongo-migration-plan.md`: JJC 排名统计快照迁移 MongoDB、历史列表分页与纯 Mongo 读写计划
- `completed/jjc-role-identity-time-guard-plan.md`: JJC 角色身份写入入口统一时间保护计划
- `completed/jjc-role-identity-schema-normalization-plan.md`: JJC 角色身份表 indicator/backfill 写入 schema 归一化计划
- `completed/scripts-cleanup-plan.md`: 清理临时迁移、检查、修复、审计和备份恢复脚本
