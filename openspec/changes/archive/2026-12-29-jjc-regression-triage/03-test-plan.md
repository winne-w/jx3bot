# 2026-12-29 回归验证

以 main 5cca4aa 的 Git 导出为基线，在 WSL Linux 文件系统逐文件复制并 cmp 比对五个改动测试文件。按 tasks.md 运行，另单独执行 tests.test_jjc_live_refresh_routes。未使用线上数据库或凭据。以下为每个版本各自的结果，专项有重叠，不相加。

| 验证范围 | Python 3.9.25 | Python 3.13.2 |
| --- | --- | --- |
| 原 15 模块基线 | 452 项，18 失败、8 错误、3 跳过 | 同左 |
| 个人指标、近期与身份 | 110 通过 | 110 通过 |
| 同步仓储及强制同步旧 owner 保护 | 51 通过 | 51 通过 |
| Worker 单跑、路由先跑、Worker 先跑 | 4、28、28 通过 | 4、28、28 通过 |
| 实时刷新路由单跑 | 7 通过 | 7 通过 |
| TestRouterImportIsolation 单跑 | 1 通过 | 1 通过 |
| 争用、迟写分别在新进程重复 | 各 10 次通过 | 各 10 次通过 |
| 15 模块未指定 URI | 455 项，3 跳过，0 失败或错误 | 同左 |
| 15 模块含本地 MongoDB | 455 全过，11.064 秒 | 455 全过，9.537 秒 |

未指定 URI 时 RecoveryCliMongoTests 跳过有界回放扫描、嵌套定位字段投影、清单校验与条件回滚。以临时独立 dbpath 启动 MongoDB 7.0.14，监听回环地址 27029，仅为最后一组设置 JJC_TEST_MONGO_URI=mongodb://127.0.0.1:27029/jjc_test_role_identity。测试完成后停止实例。日志无未等待协程或未结束任务警告。

## 红绿对照与方法映射

- design.md 的 19 个原方法中，legacy_cache_missing_identity_fields_remains_compatible 改名为 legacy_cache_missing_identity_fields_requires_refresh。缺 scope 但绑定完整由 r18_fresh_cache_hit_does_not_probe 覆盖。其余方法保留原名，冲突 8 项各自先命中再改变单项。
- A 初步修复后身份恢复模块通过，近期用例仍报 indicator_unavailable。补齐 resolve_role_identity、赛季与对局时间后通过。新增严格回读不一致、近期跨季或身份冲突两个方法。原 3d 和键补全方法同时检查冲突不写及合法成功。
- B 旧模拟只恢复 3 条。改用 MemoryDb 后验证 5 条恢复、活跃与错状态行未变、二次为零。
- C 新增导入隔离方法。首轮 188 项局部通过，15 模块两版各 7 条错误，均来自实时刷新测试直接读取先前泄漏的单例。改成显式注入后单跑、正反序及完整回归通过。新增方法合计 3 个。
