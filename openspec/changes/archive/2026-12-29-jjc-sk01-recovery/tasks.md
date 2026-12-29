# 排行榜个人指标 SK01 自动恢复执行计划

本文件按 docs/PLANS.md 持续维护。需求与设计见同目录 proposal.md、design.md，行为约束见 specs/jjc-ranking/spec.md。基线为 origin/main 的 3989b9d，分支 feat/jjc-sk01-recovery。

## Purpose / Big Picture

同一角色可能仍能用旧 SK01 读取近期对决，但按区服、局部 ID 查询个人指标得到新 SK01，触发 indicator_identity_conflict。目标是让符合强证据条件的任意角色在当次个人指标请求内完成恢复，并能追溯变更。数字 global_id 始终为身份主键。禁止只凭名字、同队战绩或单次指标改绑。旧 SK01 已不可查、同时转服或身份不明确的角色仍需另行核查。

## Progress

- [x] 2026-12-29 已复现长安城夕烧，核对两个 SK01 的历史、本人回放及旧画像。
- [x] 2026-12-29 用户确认包含历史归档、变更流水与原有身份治理的修订设计。
- [x] 2026-12-29 编写执行计划，核对测试入口、配置和隔离环境要求。
- [x] G0 用户或项目 owner 明确确认本计划，记录确认时间后才开始修改代码或测试。
- [x] G1 固定基线，先提交可复现的失败测试与脱敏样本。
- [x] G2 实现证据校验和受限调用，完成正常及拒绝路径单测。
- [x] G3 实现身份条件更新、归档、事件与回滚，完成真实 Mongo 并发验证。
- [x] G4 接入个人查询和配置，验证缓存、后台同步与接口兼容性。
- [ ] G5 完成双版本回归、故障演练与独立复核，关闭重要问题。
- [x] G6 记录验收、启用与回滚边界，按生效状态同步规格并归档。

## Surprises & Discoveries

2026-12-29 本 change 的 OpenSpec 严格校验通过。未修改的正式规格 openspec/specs/jjc-ranking/spec.md 第 242 行“独立冻结来源兼容与隐私”缺少四级 Scenario，导致基线单独校验失败。G6 合并前按原有冻结读取与隐私要求补齐场景并单独核对差异，不改变业务语义。先验证合并后的正式规格再归档，禁止将基线错误视为通过。

现场两个标识返回的前 20 场 ID 和赛后分数一致，原始回放给出数字 global_role_id、role_id 和带服务器的角色名，无个人分数。历史条目的 pvp_type 为 3。不得强求回放提供不存在的字段，也不能把 history 条目里的 global_role_id 当作请求 SK01 或回放数字身份。

生产 idx_global_id 有部分唯一约束，idx_global_role_id 是普通索引。原有变更分类已支持 token_rotated，但普通 upsert 的事件钩子不会覆盖独立条件写入。前台 Mongo 白名单缺少 role_identity_changes。现有缓存比对只拒绝双方均有值的冲突，需验证缺标识旧缓存、原始包别名和并发回填。

## Decision Log

2026-12-29 13:48 用户确认计划并授权发布、线上验证后创建到 main 的 PR。两个子 agent 启动和重试都被服务端拒绝，主执行者接手两组红测、实现和分项复核，没有独立 agent 签署。按实际请求纠正入口条件。页面默认 identity_only=false，命中 role_identity_name_match 的精确本地快照后允许同一证据流程，复用已取指标并扣除首查，禁止向普通入口开放局部 ID 修复。

2026-12-29 G1 到 G4 已实现。基线的旧测试替身不接受 strict 等参数，先记录失败清单，再对照两版本。3.9 对 AsyncMock 协程识别与 3.13 不同，改用真实 async def 回调。Mongo 隔离测试使用本地 27029 端口随机库。发布范围以运行源码清单为准，不部署文档、测试及配置样例。

2026-12-29 沿用数字主键治理与原查询 ID 恢复。新增分支只允许 SK01 单独变化，默认关闭。原定位字段也变化时不执行联合迁移。不开新集合、不建唯一索引、不合并身份、不清空缓存或重算榜单。后台同步只验证兼容性。

2026-12-29 归档、条件更新和事件是三个步骤，分别判定成功。把归档视作写前证据，不能据此补造成功事件。跨文档没有全局唯一保证，采用进程内按目标标识串行、前后查重和条件补偿。所有计划调整先记录原因，影响已确认设计时重新确认。

## Outcomes & Retrospective

当前仅完成设计和计划。后续记录实际通过、失败、跳过数，首次失败原因、并发与故障结果、剩余风险和开关状态。代码验收与生产启用分别记录。尚无生产写入、发布或自动恢复成功结论。

## Context and Orientation

从仓库根读取 AGENTS.md、PROJECT_CONTEXT.md、docs/PLANS.md、docs/design-docs/database-design.md 的 role_identities 段及 docs/references/runbook.md。对照 openspec/changes/jjc-role-identity-recovery/design.md 的调用预算、严格标记与原 ID 修复约束，保留 openspec/specs/jjc-ranking/spec.md 的榜单证据权限。

src/services/jx3/jjc_ranking_inspect.py 的 _get_role_indicator_once 负责身份解析、缓存和发布，_get_role_recent_once 读近期数据。src/services/jx3/role_identity_recovery.py 的 recover_query_ids 管理许可、时限和候选探测。src/domain/role_identity.py 保护已验证画像。src/storage/mongo_repos/role_identity_repo.py 负责快照与条件写入，role_identity_changes_repo.py 负责差异事件。业务层只调用仓储和现有推栏客户端，保持 Python 3.9 兼容。

## Plan of Work

### G1 先固定失败行为

计划确认后运行下方既有测试，记录环境与基线。子 agent A 先编写 tests/test_jjc_sk01_recovery.py 的服务测试，子 agent B 先编写 tests/test_role_sk01_recovery_mongo.py 与 tests/test_role_identity_changes_and_merge.py 的仓储、事件测试。两组用不同文件、相同脱敏身份约定，禁止连接生产。主执行者负责 tests/test_jjc_ranking_identity_recovery.py 的入口失败用例、契约和最终整合。用替身重放个人接口，先证明旧逻辑拒绝，再验证新逻辑能成功。缺模块或环境报错不算行为失败。

### G2 证据判定与预算

在 role_identity_recovery.py 为个人入口添加显式可选策略，其他调用方默认不启用。独立校验函数放在 src/services/jx3/sk01_recovery.py。保留 indicator_matches_request 原有严格比较。仅当快照为唯一数字主记录、姓名与定位完整一致、所有显式请求约束满足且唯一差异为有效 SK01 时进入。拒绝空值、布尔伪数字、别名冲突、原始响应错误与不完整 3v3 指标。前台已有对错误定位的恢复路径继续按原契约运行。

复用 recover_query_ids 内的调用计数和物理请求许可。顺序为当前指标、旧历史、新历史、最新局回放、复核指标。历史各取首页 20 条，严格核对最前 3 条不同的当季 3v3 比赛及赛后分数，不跳过坏记录寻找交集。校验回放比赛 ID、唯一数字身份到局部 ID 映射、可用姓名区服和个人分数。二次指标重验全部约束及同一新值。传给仓储的证据包含快照、目标标识、证明局、观测时间。不得由公开参数直接指定替换值。

总计最多 5 次逻辑调用，截止时间取 15 秒与前台剩余时间较小值。不得重复首查或叠加另一轮候选探测。保留按角色合并、失败冷却、物理请求实际完成前不释放许可。超时、取消、鉴权失败或限流不再启动后续写入，force_refresh 不突破限制。

### G3 仓储与审计，可与 G2 并行

在 RoleIdentityRepo 新增独立的 replace_sk01_if_unchanged 与条件回退方法。复用 _snapshot_filter，补查姓名、规范化字段、账号、画像水位、两个局部 ID、刷新标记及更新时间，测试 null 与缺失的差别。持有目标 SK01 的进程内串行保护时检查旧值仅归当前记录、新值无其他归属，结合已确认事件及历史快照拒绝旧值反向覆盖。历史记录有歧义时保守停止。

调用 _archive_profile_snapshot 保存完整原文及独立原因和来源，失败即停。只条件更新 global_role_id、刷新来源、观测时间和 updated_at，保留严格保护，禁止改写其他画像、主键、同步游标及对局水位。核对 src/domain/role_identity.py 的 has_verified_query_ids 和 build_guarded_profile_set_fields，确保普通写入不能伪造验证或写回旧值。不能通过泛用 force 更新绕过约束。

仅在匹配一条且回读与预期一致、归属唯一时发布。失配直接放弃本次响应。写入结果未知先查主档和归属，不盲目重试或推定成功。写后跨记录碰撞阻止发布、告警，按本次写后快照条件恢复原字段及缺失状态，若已有后续合法更新则停止并转人工核对。

在 src/infra/jjc_foreground_mongo.py 的 COLLECTIONS 放行 role_identity_changes，仍受前台超时控制。确认成功后显式调用 RoleIdentityChangesRepo.record_change，复用 token_rotated，记录前后快照、数字身份、来源、证明局和实际观测时间。仅本路径按数字身份、事件类型、证明局和前后 SK01 区分轮换，验证同一事件重放幂等、同局不同轮换可区分，保留改名和转服行为。事件失败单独告警，使用已确认快照补记，禁止重新迁移。补记、崩溃核对与条件回退步骤写入 runbook，不凭归档单独补记。

### G4 接入个人查询

在 config.py 的环境读取和运行配置类型表、runtime_config.example.json 中增加 JJC_SK01_RECOVERY_ENABLED，默认 0。仅当原 JJC_ROLE_IDENTITY_RECOVERY_ENABLED 与新开关均启用、总入口满足 identity_only 和实时查询条件时传入策略。开关关闭和正常命中不增加探测。指标复用复核响应和回读身份，发布前再执行 _indicator_matches_identity 和 _identity_snapshot_is_current，保留原有错误格式。

核对 _cached_indicator_matches_identity、_get_role_recent_once、src/storage/mongo_repos/jjc_inspect_repo.py 的读写，确保迁移后旧标识或无法证明归属的缓存不能命中，迟到响应不污染新身份，缓存失败不撤销已验证迁移。验证 src/services/jx3/jjc_match_data_sync.py 的 _refresh_identity_indicator_for_sync 重新读取新值且无新迁移权限。排行榜、运维 CLI、近期对决入口不得触发新写入。同步 PROJECT_CONTEXT.md、数据库设计和运行手册。

### G5 与 G6 复核交付

主执行者整合两条实现路径。独立复核重点为身份错绑、并发覆盖、许可与超时、事件遗漏、缓存串用及回滚。每项记录位置、严重性、处理与复测。把测试、复核、验收分别写入本目录 03-test-plan.md、04-review.md、05-acceptance.md。缺关键验证时保留 active。完成后按 docs/PLANS.md 合并生效 delta 到 openspec/specs/jjc-ranking/spec.md，再归档并复验。生产发布、启用和批量操作不在本次计划确认授权内。

## Concrete Steps

在 WSL 的本工作树根目录执行。G1 先运行既有模块基线。G2 至 G5 增加新模块并在两个解释器上复测。真实 Mongo 测试须先确认是隔离的本机测试实例，沿用 checked_test_uri 和随机测试库，禁止使用应用的生产连接。

```bash
set -e
PY="$HOME/codes/jx3bot/.venv/bin/python"
PY39="../../_envs/py39/bin/python"
git status --short
openspec validate jjc-sk01-recovery --strict --no-interactive
base="tests.test_role_identity_recovery tests.test_role_identity_repo tests.test_role_identity_matching tests.test_role_identity_changes_and_merge tests.test_jjc_ranking_identity_recovery tests.test_jjc_ranking_inspect"
regression="tests.test_jjc_match_data_sync tests.test_jjc_sync_repo tests.test_jjc_ranking_stats_router tests.test_jjc_live_refresh tests.test_jjc_live_refresh_runtime tests.test_jjc_live_refresh_routes tests.test_recover_jjc_role_identities tests.test_jjc_ranking_identity_evidence"
# G1
"$PY" -m unittest $base $regression
# G2 至 G5
for python in "$PY" "$PY39"; do
  "$python" -m unittest tests.test_jjc_sk01_recovery $base $regression
  JJC_TEST_MONGO_URI=mongodb://127.0.0.1:27029/jjc_test_role_identity \
    "$python" -m unittest tests.test_role_identity_recovery_mongo tests.test_role_sk01_recovery_mongo
done
git diff --check
openspec validate jjc-sk01-recovery --strict --no-interactive
# G6 归档后
openspec validate jjc-ranking --type spec --strict --no-interactive
```

## Validation and Acceptance

| 场景 | 通过标准 |
| --- | --- |
| 脱敏夕烧样本 | 首次返回有效个人数据且最近对决仍可查。仅一次主档变更、一份对应旧快照和一条 token_rotated。二次查询不重复迁移 |
| 证据不足 | 缺局、重复局、错分、非当季、同队同分但回放数字映射不符、同名异人、定位冲突、二次标识变化均不迁移 |
| 并发与故障 | 同角色双进程竞争最多一次有效迁移。归档失败、条件失配无成功事件。外部争用、写入超时、事件失败与条件回退均可核对，不覆盖后续更新 |
| 缓存与资源 | 新旧缓存隔离，旧响应迟到、取消、冷却及强刷不绕过保护，最多五次调用且不突破前台预算 |
| 兼容与回滚 | 两个开关四种组合、既有局部 ID 修复、转服改名事件、同步与榜单行为通过。关闭开关即停止新增迁移，已生效数据仅按快照条件恢复，已记事件另记反向变更 |
| 交付 | 两版本及真实 Mongo 关键用例无跳过，既有失败独立复现并说明，无新增失败。日志不输出完整标识或原始包，验收记录列出未覆盖项和上线观察指标 |

G5 双版本回归和故障验证完成，独立复核由 PR 待审。G6 已上线，记录见 05-acceptance.md。

## PR #50 复核修复计划（2026-12-29）

用户确认继续执行原 G2、G3、G5 的唯一归属和总时限要求并授权复发、验收、合并，无新需求。沿用已确认方案和原分工，子代理不可用，由主执行者接手。先以隔离 Mongo 构造仅有 role_id 或 game: 键的竞争记录，模拟写后碰撞；以可控时间验证首查与剩余预算。再统一 RoleIdentityRepo 的定位谓词，前台传绝对截止，保留后台时限语义。双版本回归、静态复查、核对线上源码后仅发布变更文件，重启并检查指标、对局、流水、心跳与正常对照。失败恢复发布前文件。通过后按远端提交合并。

2026-12-29 14:55 已完成两个回归修复、双版本测试、主执行者复查、复发和线上验收。独立代理不可用的限制不变。后续按用户授权合并已核验版本。
