# 测试矩阵

- 单元测试覆盖过期、拒绝、限流、代理故障、禁用、手动全局暂停、版本竞争、失败回滚与重启恢复。
- 两个假账号并发消费同队列，断开其中一个，验证无重复写入、无水位越过、无跨账号配置污染。检查日志无敏感值。
- API 测试未认证、越权、失效身份、重复心跳。桌面测试离线重连、映射缺失、通知去重、人工验证后无新授权仍暂停。
- 灰度验证 QQ/API、dispatcher、Worker 心跳和前台查询。记录同负载下吞吐、等待时间、失败率、缓存命中率、回退演练结果。

## 已执行
Python 3.9.25 和 3.13.2 各运行 144 项通过。模块为 tests.test_tuilan_monitor_api、tests.test_tuilan_account_health、tests.test_jjc_sync_worker_queue、tests.test_jjc_sync_worker_runtime、tests.test_jjc_match_data_sync、tests.test_jjc_sync_cli。CLI 参数拒绝用例预期输出 argparse 错误。Windows PowerShell 5.1 -SelfTest 通过。独立的账号切换、出口和同步性能测试仍待实施。

## 多账号请求配置回归（待执行）
仅用虚构值和本地假服务。两个账号交错执行，分别覆盖不同 UA 和相同 UA，验证字段来源、重试版本与前台隔离。逐项删除必需字段或模拟绑定不符，断言该账号零外呼。模拟热更新、过期响应、已撤销旧版及 403，断言无混用、无错误恢复。检查 API、日志、异常、告警和 Agent 输出不含敏感测试标记。

## 清单变更验收
覆盖未配置、显式空清单、单账号、2→3→4→5、乱序、间断 ID、重复 ID、路径注入、权限过滤及无效版本。测试新增禁用、启用、停用、移除、迟到响应及回退。核对托盘按钮与账号一一对应，旧菜单事件不得打开其他实例。增减无需重发程序，不能放大总并发。测试使用假数据。

2026-12-29 在上述六组之外加入 tests.test_jjc_roster、tests.test_jjc_roster_mongo，设置 JJC_TEST_MONGOD 指向本地 MongoDB 8.0.16 可执行文件，Python 3.9、3.13 各 150 项通过。真实临时数据库验证四写竞争、清单扩展、状态回写、停用、重排、空集合与心跳。Windows PowerShell 自测及读取旧版成功。
