# 推栏账号私聊管理执行计划

## Purpose / Big Picture
经管理员私聊完成多账号清单管理，查看状态，绑定受保护配置和检查。旧版单账号真实同步不受影响。

## Progress
- [x] 核对项目规则、生产 R3 清单版本 1、适配器和主线。
- [x] 用户确认八条命令方案与上线后 PR。
- [x] 计划已确认。管理员私聊直接绑定服务器配置，移除 Windows 托盘。已补回归测试并实现命令。
- [x] 隔离冒烟、灰度与生产验收完成，验收后提交增量 PR。

## Surprises & Discoveries
PR #52 尚未合入，分支基于其提交 bb1949b。生产 01 legacy、02 disabled，无独立授权提供方。openspec/AGENTS.md 缺失，按 PROJECT_CONTEXT.md 和 docs/PLANS.md 执行。

## Decision Log
保留旧命令。管理员私聊写清单需按版本条件更新。配置命令仅按 ID 绑定服务器受保护配置，凭据不经 QQ。启用必须核验已验证的状态，禁止把 legacy 当作独立 Worker。未知数据明确标示。

## Outcomes & Retrospective
上线后记录结果和未覆盖项。涉及真实凭据和 QQ 真人操作的验证单列。

## Context and Orientation
复用 src/infra/qq_compat.py 身份识别、tuilan_rosters/main 和 src/services/jx3/tuilan_account_service.py。pyproject.toml 自动加载 src/plugins。保留 dispatcher 只入队边界。

## Plan of Work
主执行者先补 tests/test_jjc_private_admin.py，再实现 src/plugins/jjc_private_admin.py、src/services/jx3/jjc_private_admin.py 和存储适配。测试、插件和仓储可分别验证，最后统一回归。按用户要求移除托盘与心跳，更新帮助和运行手册。拒绝群聊、未知来源、越权、任意配置值与并发覆盖。配置直接绑定服务端预置文件，Bot 仅显示状态。统计仅使用真实数据。

## Concrete Steps
执行 openspec validate jjc-private-admin --strict，Python 3.9 与开发版 unittest、py_compile、git diff --check，真实临时 MongoDB 和隔离生产镜像验证，冻结精确发布清单和备份，受控重启并复核，故障恢复旧文件与进程。无权代发私人消息，使用本地模拟事件。

## Validation and Acceptance
管理员私聊八命令、群聊和非管理员拒绝、重复新增、空值与超长输入、过期配置、启用门禁、并发冲突、旧配置与敏感值保护。生产不写测试账号，验证进程、插件注册、QQ 连接、HTTP、Worker 心跳及清单。成功后向 #52 分支提交增量 PR，若已合入则目标 main。
