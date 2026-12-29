# 回归记录
1. tests.test_jjc_private_profile 首轮因缺少 jjc_profile_vault 导入失败。完成实现后验证虚构凭据含等号、冒号和空格、重复字段、控制字符、超长、账号禁用、旧版 01、并发失败和密钥丢失。临时 MongoDB 8.0.16 记录密文，另起独立 Python 进程读回测试记录。
2. 设置 JJC_TEST_MONGOD 后执行 python -m unittest tests.test_jjc_roster_mongo tests.test_jjc_roster tests.test_jjc_private_profile tests.test_jjc_private_admin tests.test_config_manager tests.test_tuilan_account_health tests.test_jjc_sync_worker_queue tests.test_jjc_sync_worker_runtime tests.test_jjc_match_data_sync tests.test_jjc_sync_cli。Python 3.9、3.13 使用隔离 cryptography 46.0.7 依赖。
3. 测试容器禁网，只读挂载生产镜像已有的运行依赖与候选代码，执行 tests/jjc_private_admin_smoke.py。两适配器八命令共 32 个模拟检查，额外覆盖敏感标记、普通用户、群聊、非命令输入和模拟写入异常。仅模拟 Bot 发送，不向公网 QQ 发消息。应用日志捕获未出现测试标记。此测试不覆盖外部服务。
