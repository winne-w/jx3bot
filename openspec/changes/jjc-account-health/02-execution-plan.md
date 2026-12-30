# 多账号执行计划

## Purpose / Big Picture
让运维人员看见哪一账号需要处理，降低失效停工并验证实际同步吞吐。

## Progress
- [x] 从远端 main 4545bf1 建立独立工作树，核对队列、客户端和发布入口。
- [x] 本机注册表显示 MuMu 1.8.10.0，生产容器 running。
- [x] 用户确认执行计划，后续将首批规模由三调整为二。
- [ ] TDD、实现、双版本测试、评审、灰度、验收归档。

## Surprises & Discoveries
仓库未附 openspec/AGENTS.md，遵循 PROJECT_CONTEXT.md 和 docs/PLANS.md。主工作目录有未提交变更，不覆盖。未确认官方 App 授权更新接口。不能假定增加配置账号数就能提升吞吐。

## Decision Log
2026-12-28 采用同仓服务端、独立 Windows 工具与外部 Mihomo。先只读建立线上基线，隔离账号与性能实验分开验收。无有效授权时禁止启用新消费者。

## Outcomes & Retrospective
待记录实际完成量和上线前后数据，不能用模拟数据代替。

## Context and Orientation
参阅 00-requirement.md、01-solution.md。scripts/jjc_sync.py worker 复用 run_worker。src/services/jx3/jjc_sync_worker_runtime.py 管理 bot 消费者和 dispatcher。Mongo 角色及详情锁沿用 src/storage/mongo_repos/jjc_sync_repo.py。

## Plan of Work
1. 测试先行。主执行者先补 tests/test_tuilan_account_health.py、tests/test_jjc_sync_worker_queue.py 与 Agent 伪适配测试。存储和桌面界面可独立开发，统一由主执行者整合。外部调用先用假服务。
2. 新增 src/storage/mongo_repos/tuilan_account_repo.py 与 src/services/jx3/tuilan_account_service.py，实现版本条件写、独立暂停与心跳。src/api/routers/tuilan_accounts.py 提供受限 GET 状态、POST 心跳。独立管理员更新路径验证后启用。src/utils/tuilan_auth_alert.py 按账号去重。
3. 改 scripts/jjc_sync.py、jjc_match_data_sync.py 和 src/utils/tuilan_request.py，注入专用客户端，覆盖历史、详情、身份查询和重试。保留旧路径、手动全局暂停和前台，增加耗时与请求计数。验证连接复用的实际收益。
4. 独立 Windows 工具以托盘展示多账号，验证本机 MuMu 官方管理能力及映射，只在明确绑定后打开实例，断网退避。更新 PROJECT_CONTEXT.md、运行手册与无敏感信息的配置样例。
5. 按 03-test-plan.md 回归，记录 04-review.md、05-acceptance.md。精确对比线上源码与发布候选，备份并验证恢复。先发布关闭开关版本，单账号替换一个旧消费者，验证后逐个迁移，保留唯一 dispatcher。防止旧新消费者叠加。完成后合并 delta 并归档。

## Concrete Steps
在 WSL 工作树执行 openspec validate jjc-account-health --strict。分别使用 Python 3.9 与开发版本执行 python -m py_compile 检查修改模块及 python -m unittest tests.test_tuilan_account_health tests.test_jjc_sync_worker_queue tests.test_jjc_sync_worker_runtime tests.test_jjc_match_data_sync tests.test_jjc_sync_cli，追加 API 和桌面测试。发布前检查 git diff --check，生产仅通过约定 aliyun 入口操作。

## Validation and Acceptance
相同负载下对比至少 30 分钟基线与灰度窗口，有积压且样本可比时要求成功角色吞吐提升、等待 P95 下降，错误率和前台延迟无恶化。无样本延长观察。错误账号影响其他账号、权限越界、数据错写或性能回退即停止扩容并按方案回滚。

## 2026-12-28 监控灰度
- [x] 只读基线、权限状态分类、受限 API 离线测试、独立监控 CLI、Windows 托盘与心跳。见 03 至 05 记录。
- [ ] 独立凭据更新和 Worker、出口映射、多账号联调、性能验收待完成。
- 决策：按用户调整，01 为线上原有配置，02 为待接入账号。仅一台本地 MuMu 实例。未发现可核验的官方授权更新渠道。先通过本机固定运维命令部署观察功能，未发布 API 路由，也未替换主进程。

## 2026-12-29 多账号配置修订（待实施）
- [ ] 先用虚构数据补齐 03-test-plan.md 的并发、缺项、版本切换和日志测试。
- [ ] 核对服务方允许的客户端类型和授权更新渠道。未确认时保持待授权，禁止使用聊天中披露的凭据。
- [ ] 审查 src/utils/tuilan_request.py 中的共享默认值，以及前台、心法、排名证据三个调用方。按 01-solution.md 隔离后台配置，验证旧入口行为不变。
- [ ] 验收以完整配置版本为单位。任一账号缺项、版本混用或泄露敏感值均阻止该版本发布。

## 2026-12-29 多账号清单修订（待确认）
- [ ] 测试先覆盖 0、1、2、3、4、5 个账号、顺序调整、重复 ID、无效清单和旧版兼容。
- [ ] src/services/jx3/tuilan_account_service.py 的 snapshot、report 和 read_health 共用同一清单快照；src/storage/mongo_repos/tuilan_account_repo.py 仅查已授权 ID，禁用后拒绝迟到写入。
- [ ] scripts/jjc_health.py 和 src/api/routers/tuilan_accounts.py 保持一致，tools/jjc-agent/Monitor.ps1 去掉固定数量校验和静态菜单，按 ID 更新状态和操作。
- [ ] 先验证旧服务端与新托盘，再灰度服务端。用模拟配置验证 2→3→4→停用 02，核对现有任务、配置版本和总并发不变。生产维持首批规模。

## 2026-12-29 实施记录
用户已确认动态清单修订。已完成监控清单、按版本原子更新、CLI、单 Agent 授权过滤、动态托盘、真实 Mongo 并发测试。配置集合使用 tuilan_rosters/main，嵌入按 ID 隔离的 health 字段，避免停用与状态上报跨文档竞争。未配置时保留旧查询。权限过滤限定展示，不能用于变更账号授权。
仍待核实合法授权交付与独立网络配置，未启动多账号消费者，未验收真实多账号提速。

## 2026-12-29 后续修订
桌面确认和客户端心跳已撤销，前文关于该功能的内容仅为历史设计。账号清单改由管理员私聊维护，敏感配置仅在服务器端读取。当前方案见 jjc-private-admin。
