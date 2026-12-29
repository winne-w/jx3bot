# 管理员私聊直接配置执行计划

## Purpose / Big Picture
管理员使用现有 /推栏账号配置 加编号和四行文本保存配置，免预置每账号文件。全程禁止在测试、提交和发布记录里使用真实凭据。

## Progress
- [x] 用户确认私聊直接配置方案，已定位两个适配器事件日志早于预处理器。
- [x] 确认执行计划后先测试再开发。
- [x] 双 Python、真实临时 Mongo、隔离适配器、评审与上线，验收归档。

## Surprises & Discoveries
生产运行容器已安装 cryptography 46.0.7，两个 WSL 测试环境未安装。/app 为宿主持久挂载，仅 /public 静态映射。PR #53 尚未合并，基于 b9e1a17 增量交付。

## Decision Log
使用独立、自动建立的受限密钥，使用成熟库的认证加密，密文绑定账号和版本。Mongo 按版本原子更新，失败不覆盖当前值。只允许已登记并禁用的独立账号。旧 01 及通用修改配置命令保持兼容。上线前先部署日志保护，检查失败则关闭新入口。

## Outcomes & Retrospective
2fb4954 已上线，双版本各 161 项通过，详见 05-acceptance.md。

## Context and Orientation
入口为 src/plugins/jjc_private_admin.py，授权为 src/infra/jjc_private_access.py，业务为 src/services/jx3/jjc_private_admin.py，存储为 src/storage/mongo_repos/jjc_private_admin_repo.py。受保护文件读取在 src/infra/jjc_account_source.py。旧版只存 profiles 版本，必须兼容。

## Plan of Work
主执行者先补消息解析、越权、密钥和存储测试，再独立检查应用日志与业务写入。实现启动入口的日志保护、禁用账号配置更新、加密读取与降级保护、只读状态及命令帮助。更新 PROJECT_CONTEXT.md 和运行手册，记录脱敏、恢复及回退方法。验证完再发布。

## Concrete Steps
1. 新分支，隔离依赖，运行 openspec validate jjc-private-profile --strict。先运行新增 unittest 观察失败。
2. 用虚构四字段验证两适配器、重复输入、非法参数、消息描述和异常日志；验证并发、旧记录兼容、临时库写入、重启读取、密钥权限和丢失。运行 Python 3.9、3.13、py_compile 和 git diff --check。
3. 对照 diff 做 review。隔离生产镜像用合成事件和虚构资料，不发真实 QQ。确认密钥目录持久、受限、不入 Git 或发布包；生产不写测试凭据。
4. 备份运行文件并验证回退，受控排空后发布。验证插件、QQ、HTTP、Worker、清单和无参数帮助。异常关闭新入口并保留密文和密钥。通过后归档并创建增量 PR。

## Validation and Acceptance
合法管理员可在空目录完成首次配置，原始字段不出现在应用日志、回复、Mongo 明文或异常。文件缺失不影响新模式，密钥丢失不得新建覆盖，更新不重启 Bot。群聊与普通用户无写入，同一配置重复提交不变更版本。外部 QQ 留存风险明确告知。未验证账号不启用，不以配置成功代表真实同步。
