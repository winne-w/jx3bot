# 恢复 JJC 个人战绩、同步队列与启动回归测试

本计划按 docs/PLANS.md 持续更新。方案已确认，执行计划已确认。

## Purpose / Big Picture

让原 15 个模块能在 Python 3.9 和 3.13 下准确验证身份安全、缓存命中、队列恢复与可选 Worker 启动。消除已有 18 次失败、8 次错误，保留原 19 个方法的业务意图及 8 个冲突子样本。只修改测试和本 change 文档。缓存并发写保护独立评估，不改生产读写、错误码、配置或数据。

## Progress

- [x] 2026-12-29 在 main 5cca4aa 复现双版本基线并完成分组对照，详见 design.md。
- [x] 2026-12-29 用户确认先修复测试，单独评估缓存并发写保护。
- [x] 2026-12-29 用户确认本执行计划。
- [x] 2026-12-29 A 修复缓存、身份、近期战绩与调度测试（17 失败、5 错误）。
- [x] 2026-12-29 B 修复租约恢复测试（1 失败）。
- [x] 2026-12-29 C 隔离路由依赖并验证 Worker（3 错误）。
- [x] 2026-12-29 D 双版本整合、review、验收及归档。

## Surprises & Discoveries

仅对齐 Fake 缓存方法签名可消除 11 条失败，但原冲突样本缺少必要字段，即使移除某项校验也可能通过。路由先跑时出现 3 错，反向运行 27 项全过。旧请求能写入过期绑定，写后检查会拒绝当前结果，下一次读取也会拒用。该观察不证明新值不会被覆盖。

## Decision Log

2026-12-29 子任务启动失败，由主执行者完成 A、B、C。全量整合发现 tests/test_jjc_live_refresh_routes.py 的两个调用点依赖加载器泄漏的 singleton，故将此直接调用方纳入范围。路由模块单独持有导入替身，运行时按需注入真实形状的测试服务。

2026-12-29 按已确认方案保留严格身份验证和条件更新。迟写测试只约束用户可见的安全结果，不要求旧值必须落库。后续另案评估双写交错、缓存版本、预热写入及跨进程竞争，不作为本批验收门槛。若有效样本仍暴露业务缺陷，保留失败证据，单独报告并重新确认范围，不降低断言。

## Outcomes & Retrospective

两套解释器在临时 MongoDB 下各通过 455 项。测试与审查细节见 03-test-plan.md 和 04-review.md。

## Context and Orientation

分支 docs/jjc-regression-triage。design.md 列出逐方法映射。F/E 按 unittest 输出计数，452 是测试运行数，不能直接减去子用例失败数计算通过数。基线的 3 个跳过来自 tests/test_recover_jjc_role_identities.py 的 RecoveryCliMongoTests，需要显式隔离 Mongo URI。以 src/services/jx3/jjc_ranking_inspect.py、src/storage/mongo_repos/jjc_inspect_repo.py 和 jjc_sync_repo.py 的真实接口及本 change 规格为核对依据。

## Plan of Work

计划确认后，主执行者先记录基线和测试清单并负责 A。测试子 agent B、C 可并行先复现各自失败，再在独立文件中补反例和修复测试。若子 agent 不可用，主执行者按 A、B、C 顺序完成并记录实际分工。主执行者统一整合和复核，独立 review 若不可用须注明。

### A 个人查询与身份恢复

在 tests/test_jjc_ranking_inspect.py 对齐 FakeJjcInspectRepo.save_role_indicator 和 load_role_indicator 的关键字参数 strict、读侧 max_age_seconds，记录调用并支持读回和失败注入。按真实仓储区分保存入参与读出字段。先验证参数传递、写失败和回读不一致，避免空 Mock 或任意参数吞掉错误。

在 tests/test_jjc_ranking_identity_recovery.py 的 PublicIndicatorIdentitySafetyTests 中复用 identity_fixture、indicator_fixture 和 identity_binding。用固定时间建立可命中的完整样本，再分别改变 8 个字段，验证一次回源、不返回旧指标。分开验证缺 scope 的合法新鲜缓存和缺身份的缓存。保留 r08、r18、r28 的请求次数、并发合并及验证后发布断言。

迟写拦截器透传 strict，在保存时改变身份，验证首次拒绝旧结果、后续读取正确 ID。busy 用例走真实 JjcRankingInspectService 调度，HTTP 使用本地事件控制的替身，确保 finally 释放并等待任务结束。验证峰值 1、争用返回 indicator_query_busy、释放后立即成功，真实恢复失败仍有冷却。

在 TestJjcRankingInspectRoleRecent 中构造可重读的本地身份、匹配的缓存身份和赛季，验证命中不访问上游、详情补齐、移除和延迟补齐，另测身份冲突及跨季拒用。用有效 upsert 返回值和 get_by_id 验证 identity.person_id、规范键、TTL、强刷与嵌套指标。分别覆盖合法 3d、缺 role_info、同身份补全和显式 SK01 冲突不写。

### B 同步租约

在 tests/test_jjc_sync_repo.py 的 test_recover_expired_leases_updates_role_and_match 使用 tests.test_jjc_sync_worker_queue.MemoryDb。构造 2 个过期角色、3 场过期对局及未过期对照，验证返回 5、状态、租约清除、队列时间和中断原因。再次执行应为 0。结合已有强制同步用例验证续租或旧 owner 不得覆盖新状态、待处理请求得到保留。

### C 路由测试隔离

在 tests/test_jjc_ranking_stats_router.py 的 _load_router_module 内限定 _install_router_import_stubs 的作用域。先加导入成功及异常退出后模块恢复断言，检查原模块对象与原先不存在的键，必要时恢复父包引用。保留路由测试使用的局部模块对象。tests/test_jjc_live_refresh_runtime.py 作为下游对照，验证三种故障不阻断启动，不给全局假 logger 补方法来绕过污染。

### D 整合与交付

按批记录红绿结果到本目录 03-test-plan.md。复核差异仅涉及五个测试文件和本 change，检查无新增跳过、放宽断言、网络依赖及未清理任务。04-review.md 记录发现和修正，05-acceptance.md 记录双版本结果、跳过原因和未覆盖项。验收后按项目流程同步已生效的规格并归档。若需回退，分别撤回相应测试提交，不涉及生产部署。

## Concrete Steps

从仓库根目录在 WSL Bash 执行，优先使用 Linux 原生文件系统副本。复制时包括待测修改，排除 .git、虚拟环境、密钥及运行配置，核对测试文件一致。各批先执行对应命令，整合时两个解释器各执行全部命令，记录非零退出及完整失败清单。

```bash
unset JJC_TEST_MONGO_URI
base="tests.test_role_identity_recovery tests.test_role_identity_repo tests.test_role_identity_matching tests.test_role_identity_changes_and_merge tests.test_jjc_ranking_identity_recovery tests.test_jjc_ranking_inspect"
regression="tests.test_jjc_match_data_sync tests.test_jjc_sync_repo tests.test_jjc_ranking_stats_router tests.test_jjc_live_refresh tests.test_jjc_live_refresh_runtime tests.test_jjc_live_refresh_routes tests.test_recover_jjc_role_identities tests.test_jjc_ranking_identity_evidence"
router=tests.test_jjc_ranking_stats_router
worker=tests.test_jjc_live_refresh_runtime
for py in /tmp/skpy39/bin/python "$HOME/codes/jx3bot/.venv/bin/python"; do
  "$py" -V
  "$py" -m unittest -v tests.test_jjc_ranking_stats_router.TestRouterImportIsolation
  "$py" -m unittest -v tests.test_jjc_live_refresh_routes
  "$py" -m unittest -v tests.test_jjc_ranking_identity_recovery tests.test_jjc_ranking_inspect
  "$py" -m unittest -v tests.test_jjc_sync_repo tests.test_jjc_ranking_force_sync.TestRankingForceSync.test_expired_lease_preserves_latest_request_and_rejects_old_owner
  "$py" -m unittest -v "$worker"
  "$py" -m unittest -v "$router" "$worker"
  "$py" -m unittest -v "$worker" "$router"
  "$py" -m unittest -v tests.test_jjc_sk01_recovery $base $regression
done
```

在原工作树执行 git diff --check、git status --short 和 openspec validate jjc-regression-triage --strict。另对并发争用与迟写用例各重复 10 次。若另行运行 Mongo 集成验证，仅使用 checked_test_uri 接受的本机临时实例，单列结果。

## Validation and Acceptance

两套解释器原 15 模块均为 0 failures、0 errors，仅允许基线的 3 个隔离 Mongo 跳过，新增测试单列。19 个方法逐项有对应断言，8 个冲突子样本均有有效命中对照。路由正反序、Worker 单跑、租约保护、并发重复均通过。无真实外部请求、无新增预期失败、无生产代码修改。报告测试观察到的迟写风险，不宣称已实现缓存写保护。
