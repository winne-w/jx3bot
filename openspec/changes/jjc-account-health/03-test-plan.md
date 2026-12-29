# 测试矩阵

- 单元测试覆盖过期、拒绝、限流、代理故障、禁用、手动全局暂停、版本竞争、失败回滚与重启恢复。
- 两个假账号并发消费同队列，断开其中一个，验证无重复写入、无水位越过、无跨账号配置污染。检查日志无敏感值。
- API 测试未认证、越权、失效身份、重复心跳。桌面测试离线重连、映射缺失、通知去重、人工验证后无新授权仍暂停。
- 灰度验证 QQ/API、dispatcher、Worker 心跳和前台查询。记录同负载下吞吐、等待时间、失败率、缓存命中率、回退演练结果。

## 已执行
Python 3.9.25 和 3.13.2 各运行 144 项通过。模块为 tests.test_tuilan_monitor_api、tests.test_tuilan_account_health、tests.test_jjc_sync_worker_queue、tests.test_jjc_sync_worker_runtime、tests.test_jjc_match_data_sync、tests.test_jjc_sync_cli。CLI 参数拒绝用例预期输出 argparse 错误。Windows PowerShell 5.1 -SelfTest 通过。独立的账号切换、出口和同步性能测试仍待实施。

## 双账号请求配置回归（待执行）
仅用虚构值和本地假服务。两个账号交错执行，分别覆盖不同 UA 和相同 UA，验证字段来源、重试版本与前台隔离。逐项删除必需字段或模拟绑定不符，断言该账号零外呼。模拟热更新、过期响应、已撤销旧版及 403，断言无混用、无错误恢复。检查 API、日志、异常、告警和 Agent 输出不含敏感测试标记。
