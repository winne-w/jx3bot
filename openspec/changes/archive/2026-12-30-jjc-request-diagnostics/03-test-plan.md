# 测试记录
初始测试在缺少诊断日志和错误被重写时失败。tests/test_jjc_diagnostics.py 模拟 HTTPX 超时、连接、代理错误，非法 JSON、非字典、空对象、HTTP 503、401、403、429、业务过期。检查 Worker、接口、耗时、真实状态和脱敏，验证重复中断不重复记录、探测成功不告警、异常包装与抛出均释放两类租约。复用 tests.test_jjc_pause 的临时 Mongo 验证退避和八槽隔离。
```sh
python -m unittest tests.test_jjc_diagnostics tests.test_jjc_pause tests.test_jjc_pools tests.test_jjc_account_runtime tests.test_jjc_roster_mongo tests.test_jjc_roster tests.test_jjc_private_profile tests.test_jjc_private_admin tests.test_config_manager tests.test_tuilan_account_health tests.test_jjc_sync_worker_queue tests.test_jjc_sync_worker_runtime tests.test_jjc_match_data_sync tests.test_jjc_sync_cli
```
生产仅使用断网模拟及正常业务观察，不发送合成请求至上游。
