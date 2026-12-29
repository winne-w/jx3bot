# 测试与结果

在 WSL 按 tasks.md 执行。先在改动前记录 447 项基线，再用新增入口测试复现 indicator_identity_conflict。去重红测表明同局第二次轮换被吞。两项均已转绿。

Python 3.13.2 和 3.9.25 各运行 23 项专项，全部通过、无跳过。包括 tests.test_role_identity_recovery_mongo、tests.test_role_sk01_recovery_mongo、tests.test_jjc_sk01_recovery、TokenEvents、test_sk01_normal_request_restores_current_metrics。使用本机 MongoDB 7.0.14 的 27029 隔离实例和随机库。覆盖多进程竞争、归档失败、写后事件丢应答、旧值反向迁移、条件回退、前台数据库白名单、四种开关组合和二次缓存。

双版本广泛回归在 Linux 原生文件系统复测，基线 447，候选 451。各 18 个失败、8 个错误、3 个跳过。按 unittest 的 FAIL、ERROR 标题含子用例排序比较，未新增失败或错误。既有问题包括旧缓存替身不接收 strict、旧缓存预期、worker 启动和租约测试。挂载盘上的 3.9 基线另有一项限时测试失败。专项初次使用 AsyncMock 与 3.9 协程识别不兼容，改为异步函数后通过。广泛回归不宣称全绿。

上线前只读使用真实两份历史和原始回放，证明局 280832212。上线后核对开关、首次与二次指标、近期对局、正常角色、归属、流水和进程健康。
