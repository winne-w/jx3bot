# 测试记录
先运行 tests.test_jjc_account_runtime，确认新增模块尚未实现，随后补上实现。Python 3.9 和 3.13 各通过 164 项测试，包含 account_runtime、roster_mongo、roster、private_profile、private_admin、config_manager、tuilan_account_health、worker_queue、worker_runtime、match_data_sync、sync_cli 对应模块。临时独立 MongoDB 实测版本写入、02 密文保留、并发上下文、禁用、过期恢复、过时回写、告警去重和发送失败。上游及通知模拟。
生产镜像断网只读运行 tests/jjc_private_admin_smoke.py，两种适配器 32 项检查及敏感入口拒绝和异常路径通过。线上仅使用服务器已有配置做只读鉴权和正常队列灰度。未注入真实故障或发送测试私聊。
