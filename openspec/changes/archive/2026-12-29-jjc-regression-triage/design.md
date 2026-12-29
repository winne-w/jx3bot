# JJC 回归失败诊断与修复方案（2026-12-29 已确认）

## 结论与证据边界

按直接原因，26 条均有测试侧问题，未发现必须修改生产逻辑才能满足既有业务约束的条目。下表按原始 unittest 输出计数，F 是断言失败，E 是运行错误。每个方法省略 test_ 前缀。对照在 main 导出的临时副本中运行，未改仓库代码。局部实验使用 Python 3.13，不等于修复后全量通过。

| 测试模块与方法 | F | E | 原因与应保留的断言 |
|---|---:|---:|---|
| test_jjc_ranking_identity_recovery · explicit_cache_identity_conflicts_are_misses_not_renewed_metrics | 8 | 0 | Fake 保存不接受 strict。原样本也缺完整绑定和时间，无法证明是哪一处冲突生效。用可命中的对照逐项改变 game_role_id、role_id、zone、server、global_id、global_role_id、raw 中两个 ID，均须只查一次且不返回旧指标。 |
| 同上 · r08_current_valid_id_does_not_probe_replay_or_replace_ids、r18_same_role_concurrent_force_refreshes_share_one_recovery、r28_enabled_recovery_returns_and_caches_only_validated_response | 3 | 0 | 同一读写签名问题。保留有效 ID 不探测、8 个请求只恢复一次、仅缓存已验证 ID。 |
| 同上 · r18_fresh_cache_hit_does_not_probe、legacy_cache_missing_identity_fields_remains_compatible | 0 | 2 | 样本缺身份和时间，后者还缺 raw。未命中后写失败，访问 cache 抛错。区分缺 scope 与缺身份，前者满足时效与身份时允许 fresh，后者必须重新查询。 |
| 同上 · late_old_id_cache_write_cannot_poison_next_current_id_read | 1 | 0 | 拦截保存的函数也缺 strict，原断言期待首次成功与写后复核冲突。应验证首次 indicator_identity_changed、下次拒用旧值并返回新 ID。 |
| 同上 · busy_healthy_role_can_retry_immediately_after_other_http_finishes | 1 | 0 | Direct 替身同步等待阻塞事件循环，争用未发生。用真实调度和事件栅栏，断言 indicator_query_busy、无额外 HTTP、并发峰值 1、释放后立即成功。 |
| test_jjc_ranking_inspect · role_recent_cache_hit_hydrates_cached_details、role_recent_cache_hit_removes_stale_cached_detail_summary、role_recent_late_hydration_when_detail_cached_after_initial_request | 1 | 2 | 空 MagicMock 没有给出本地身份，缓存 data 也缺 identity。补一致身份与适用赛季，验证命中、补齐、清除及后到详情，另测身份或赛季不符时拒用。 |
| 同上 · role_indicator_parses_nested_metrics_and_caches | 1 | 0 | upsert 返回裸 AsyncMock 导致 indicator_storage_unavailable。提供含 _id 的真实形状、按 ID 重读和严格缓存回读，保留分数、TTL、强刷和 person_id 传参验证。 |
| 同上 · role_indicator_accepts_3d_indicator_type | 1 | 0 | 缺 role_info，服务返回 indicator_identity_conflict。分别验证解析器支持 3d 和公开查询需要匹配身份。 |
| 同上 · role_indicator_saves_cache_with_upgraded_identity_key | 1 | 0 | 显式 SK01-old 与响应 SK01-upgraded 冲突。拆成冲突不写与同一身份补全后用仓库确认的规范键写入两例。禁止无证据换号。 |
| 同上 · resolve_identity_from_indicator_writes_person_id | 0 | 1 | upsert 未返回有效字典，成功结果也已封装。核对写入参数和 identity.person_id，独立验证空写入结果报错。 |
| test_jjc_sync_repo · recover_expired_leases_updates_role_and_match | 1 | 0 | FakeCollection 无 find，只模拟了旧的两次 update_many。改用 MemoryDb 验证 2 个角色和 3 场对局状态、计数及租约清除，保留未过期、续租及待处理请求保护。 |
| test_jjc_live_refresh_runtime · missing_secret_does_not_start_worker、optional_worker_initialization_failure_does_not_abort_bot_startup、readiness_failure_does_not_abort_bot_startup | 0 | 3 | test_jjc_ranking_stats_router 替换 sys.modules 中的 nonebot，logger 缺 error。应在污染源隔离导入并恢复替换项和受影响的模块引用。验证异常不阻断启动、不会启动无效 worker。 |
| 合计 | 18 | 8 | 19 个方法 |

## 决策依据

- src/services/jx3/jjc_ranking_inspect.py:1140–1166、1359–1369 先验证身份与原始响应，再校验时效，严格写入并回读。src/storage/mongo_repos/jjc_inspect_repo.py:1134–1188 已支持 strict 和读侧 max_age_seconds。仅在内存对齐 Fake 方法参数，前两行 11 条失败消失，另两条错误变成命中断言失败。独立对照完整绑定无 scope 命中且零请求，仅指标的缓存未命中并请求一次。共享样本由 jjc_role_query_context.identity_binding 生成，失效样本单独构造。保留写失败及回读不一致用例，避免用宽泛 **kwargs 吞掉参数错误。
- 真实 JjcRankingInspectService 的同步回退通过 asyncio.to_thread 调度。换回真实调度并对齐缓存接口后，原并发用例已通过未调用和重试断言，仅停在旧错误码 indicator_recovery_busy。当前服务第 1289 行及观测模块使用 indicator_query_busy。真实恢复失败仍应进入冷却。
- 第 900–929 行校验近期缓存。仅补本地及缓存身份，3 个详情测试全部通过。直接使用原始样本调用解析器，3c 得到 245 场、65.3%、2752 分，3d 得到 391 场、61.9%、2793 分。第 1630–1649 行返回 identity 包。person_id 写入身份库，指标缓存仓储没有独立持久化该字段，测试需区分传参和落库承诺。
- src/storage/mongo_repos/jjc_sync_repo.py:147、1730 通过逐行条件更新保留并发排队请求，对局仍批量更新。原日志明确报 FakeCollection 缺 find。真实仓储配 tests.test_jjc_sync_worker_queue.MemoryDb 返回 5，test_jjc_ranking_force_sync 的过期租约保护用例单跑通过。
- 运行时模块单跑 4 项全过，路由模块在前联跑 27 项出现 3 错，反向联跑 27 项全过。污染入口见 tests/test_jjc_ranking_stats_router.py:123–149。优先局部 patch.dict 与清理导入缓存，避免仅补 logger.error 掩盖其他模块泄漏。

## 独立业务风险及取舍

在保存前把本地查询 ID 从 100 改成 200，再让旧请求完成写入，实际得到 indicator_identity_changed，缓存中短暂保留 100。下次查询未命中并返回 200。实验证明旧值能落入缓存，没有观察到串号返回。仓储按 cache_key 无条件更新，若新值先写，旧值可能覆盖新值并增加回源。影响频率未知。

建议先恢复上述测试，另补确定性双写交错实验，区分“旧结果不能被使用”和“旧结果不能替换已发布新值”。如要求后者，单独设计以身份版本或已读缓存版本为条件的原子写入，覆盖首次插入竞争、相同键不同绑定、预热写入和跨进程并发。单靠写前再次读取、进程内锁或写后按键删除都无法保证安全。本轮不变更线上缓存协议。

## 验收和回退

以原 15 模块在两个解释器下均 0 失败、0 错误为目标。原 3 个跳过逐项说明，不新增跳过、预期失败或删除保护断言。对路由和运行时做正反顺序及单跑验证，另跑租约并发保护。合法新鲜缓存不回源，冲突不返回旧数据，存储失败不冒充成功。只改测试时回退对应测试提交即可，无需上线。

在仓库根目录使用各自虚拟环境执行以下命令。基线取自 main 5cca4aa，原对照为 3989b9d。

```bash
base="tests.test_role_identity_recovery tests.test_role_identity_repo tests.test_role_identity_matching tests.test_role_identity_changes_and_merge tests.test_jjc_ranking_identity_recovery tests.test_jjc_ranking_inspect"
regression="tests.test_jjc_match_data_sync tests.test_jjc_sync_repo tests.test_jjc_ranking_stats_router tests.test_jjc_live_refresh tests.test_jjc_live_refresh_runtime tests.test_jjc_live_refresh_routes tests.test_recover_jjc_role_identities tests.test_jjc_ranking_identity_evidence"
python -m unittest tests.test_jjc_sk01_recovery $base $regression
python -m unittest tests.test_jjc_live_refresh_runtime
python -m unittest tests.test_jjc_ranking_stats_router tests.test_jjc_live_refresh_runtime
python -m unittest tests.test_jjc_live_refresh_runtime tests.test_jjc_ranking_stats_router
```
