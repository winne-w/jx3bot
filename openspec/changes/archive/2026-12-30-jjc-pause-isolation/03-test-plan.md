# 回归与生产核对
以临时 mongod、独立 Unix socket、模拟上游运行 tests.test_jjc_pause，覆盖八槽、运行中暂停、管理员恢复、退避重置、持续故障、HTTP 401、403、版本竞争和全局优先。复用 tests.test_jjc_account_runtime 验证过期和换票，队列与同步测试核对租约。先看到模块不存在的预期失败。
使用 Python 3.9 和 3.13 运行以下模块。
```sh
python -m unittest tests.test_jjc_pause tests.test_jjc_pools tests.test_jjc_account_runtime tests.test_jjc_roster_mongo tests.test_jjc_roster tests.test_jjc_private_profile tests.test_jjc_private_admin tests.test_config_manager tests.test_tuilan_account_health tests.test_jjc_sync_worker_queue tests.test_jjc_sync_worker_runtime tests.test_jjc_match_data_sync tests.test_jjc_sync_cli
```
隔离容器执行 python -m tests.jjc_private_admin_smoke，模拟 QQ、OneBot 私聊、群聊和非管理员。线上只观察真实队列和账号请求增量。
