# 验证
- 先执行 tests.test_jjc_private_admin 确认缺少实现而失败。补齐后测试管理员、普通人、伪私聊、群聊、敏感参数、编号越界、清单并发冲突和启用门禁。MongoDB 8.0.16 仅临时数据库，可通过 JJC_TEST_MONGOD 指定。
- 两个版本运行 python -m unittest tests.test_jjc_roster_mongo tests.test_jjc_roster tests.test_jjc_private_admin tests.test_config_manager tests.test_tuilan_account_health tests.test_jjc_sync_worker_queue tests.test_jjc_sync_worker_runtime tests.test_jjc_match_data_sync tests.test_jjc_sync_cli。各 158 项通过。
- 断网只读容器使用生产 Python 3.9.9 和当前运行容器的 QQ 适配器依赖执行 tests/jjc_private_admin_smoke.py。八命令共 32 个模拟场景通过。消息发送及业务方法模拟，独立测试业务层。
- 生产检查配置指纹、HTTP、插件加载、QQ 连接、Worker 心跳、清单与只读命令。禁止线上创建测试账号或代发私聊。
