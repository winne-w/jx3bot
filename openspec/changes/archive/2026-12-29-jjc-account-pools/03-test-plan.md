# 测试
先新增 tests.test_jjc_pools 观察模块缺失，再实现。Python 3.9、3.13 使用临时独立 MongoDB 执行 tests.test_jjc_pools、test_jjc_account_runtime、test_jjc_roster_mongo、test_jjc_roster、test_jjc_private_profile、test_jjc_private_admin、test_config_manager、test_tuilan_account_health、test_jjc_sync_worker_queue、test_jjc_sync_worker_runtime、test_jjc_match_data_sync、test_jjc_sync_cli，各 167 项。
模拟 2→3→1→0 个账号分配、节点不足和稳定绑定、外部模式拒绝旧消费者、八个槽位的上下文隔离及错误账号不接单。实机预演时外部标志关闭，两个容器不消费。用隔离容器将第一节点指向不可用的回环端口，检查备用接管，不改真实组。主出口只比较公网地址是否相异，不留地址。分别真实检查已有配置。
