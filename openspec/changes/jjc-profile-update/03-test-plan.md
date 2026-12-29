# 测试记录
初次运行 tests.test_jjc_private_profile 共 4 项，旧实现因强制五行导致 2 项失败。用临时 MongoDB 及虚构字段遍历 15 种非空组合，逐次验证解密内容、版本、旧验证和健康状态。覆盖首次缺项不生成密钥、相同输入不写、空值和重复字段、并发旧快照拒写、密钥丢失及旧文件版本一致性。

设置 JJC_TEST_MONGOD 后分别在 Python 3.9 和 3.13 执行 python -m unittest tests.test_jjc_roster_mongo tests.test_jjc_roster tests.test_jjc_private_profile tests.test_jjc_private_admin tests.test_config_manager tests.test_tuilan_account_health tests.test_jjc_sync_worker_queue tests.test_jjc_sync_worker_runtime tests.test_jjc_match_data_sync tests.test_jjc_sync_cli，各 162 项通过。

在禁网生产镜像运行 tests/jjc_private_admin_smoke.py。两适配器 8 命令 32 项检查通过，另外验证五行及两行事件、越权、异常回复和日志标记。发送及保存为模拟调用。
