# 身份误判方案对抗评审

## V2及实现闭环（2026-12-01）

用户明确授权修订到无问题后编码、测试、发布与创建PR。V1原文另存design-v1.md，当前design为V2；新独立分支基于main024c1e7。下文V1发现作为历史证据保留，不表示当前候选仍有这些缺口。

三路方案R2复核已闭环R1–R6；补充锁外cache早返的scope读前后校验后，无方案阻断，进入tasks。实现后由未参与业务编码的身份安全、并发、功能三路静态对抗review覆盖完整diff及受影响链：三个业务文件无确证本轮阻断。功能审查发现personal测试固定policy的fixture回归，与作者实际测试相互印证；已改成动态lambda跟随场景policy，R2复评闭环，原断言未删。随后补7项local/personal后验、scope/取消、缓存v7/v8屏障，也完成独立增量复核。

私有独立报告为workspace `_diagnostics/2026-12-01-semantic-guard-delivery/design-*-r2.md`及`code-security-r1.md`、`code-concurrency-r1.md`、`code-functional-r1.md`至`code-functional-r3.md`，含各自范围、指纹、逐约束/Spec/五项与未运行证据限制。R3复核旧cache fixture独立关闭三可选功能，原断言未改，新版身份/兜底测试仍启用；三个业务源hash一直保持。仅报告摘要提交仓库，私有日志/配置不提交。本轮不获取GitLab规则或声明Harness CLEAR。

扩大回归发现旧personal repo导入service的架构断言，在未修改main024两Python独立复现，单列P3，本轮不扩修。实际执行及生产验收按test-plan/acceptance记录，静态无阻断不冒充测试或上线通过。

## V1评审记录

日期：2026-12-01。范围：本 change 的 proposal.md、design.md 及其涉及的身份、排名、刷新、发布、展示和同步链路。评审对象为方案，不是已完成的业务实现。

三名独立子 agent 分别审查身份安全、并发缓存、实现精简；主 agent 逐项对照源码裁决。沿用用户“跳过 GitLab 中的评审规范，自行 review”的明确要求，未拉取公司 GitLab 规则，不声明 Harness CLEAR。仅静态评审，未执行代码、构建或测试，未操作线上。

## 结论

V1 根因判断正确，但不宜原样进入实现。应补齐原榜身份基线、强制查询意图、冻结 scope 和缓存展示协议，并收窄“资格撤销禁止写”的新增承诺。建议采用下文 V2，复用现有 locator/outcome/display 合同，不新增持久化上下文或通用身份框架。

冻结评审基线为 HEAD 8b5c9f6e8b6b97640f7523a14b3e8d7bb058940a；proposal SHA-256 e17fb50dfb62f87b66760ecdc7579b3ccd8fc4329c7c028371d5137287ddfab3，design SHA-256 63b7a7855e8395c01643bb6edecc40534edfa2d8b5a272d0f98e8dd388cf9a28。原两文件保留，以下是评审建议，尚未实施。

## 必须调整的方案问题

### R1：逐人重读不能重定义原榜身份

V1 §2 列出的整榜冻结项遗漏初始 _id、identity_key、数字 G 和查询 SK01，却允许用最新身份建立执行上下文。若榜单没有数字 G、初始 member 的 G 来自 identity，等待期间 G/SK01 改变后，仅比较新上下文可能接受被重新绑定的角色。当前 jjc_ranking.py:194 的 member 确实可能从 identity 取 G。

建议：保留一个仅在请求内存在的初始 binding，包含 _id、identity_key、七个 locator 字段及既有来源保护状态；保留缺失/null/类型差异。锁外、锁内、采纳前的新读取都与该 binding 比较。新画像只能提供观察信息和合法缓存，不能替换原榜绑定。不再冻结整个画像的观察时间。

建议验证，未执行：原榜无 G，等待中只变 G、SK01 或 identity_key，均保持未知且不发往新定位；只变观察时间则继续；缺失/null、bool/int 不混同。

### R2：缓存复用不能改变强制查询合同

V1 将锁内缓存复用直接放入 query_now_outcome，但该接口现有行为是注册、预留、实际查询。排名 cache=0 也调用它；jjc_ranking.py:1648 主动置 cache_bypassed，现有 test_cache_disabled_runs_live_failure_proof_and_real_local_vote_chain 明确要求绕过新鲜缓存。默认复用会违反现有开关及调用者意图。

建议：保留 query_now/query_now_outcome 默认强制查询。仅排名“本轮允许缓存且初始 miss”通过显式 keyword-only opt-in 或专用轻量入口启用重读复用；禁止从当前可变配置重新决定本轮开关。复用发生在 register/claim 前，不为了复用生成新 generation、持有 lease 或绕过版本回归检查。

建议验证，未执行：强制查询连续两次仍实际查询两次；cache=0 即使存在新鲜缓存仍走原查询链；cache=1 时后台补好缓存可免外呼、免预留，计为 cache。

### R3：冻结 scope 必须进入锁内协议

ranking 持有本轮 policy/scope，query_now_outcome 却在取得锁后自行调用 _policy()。仅身份相容不能保证结果属于原榜赛季窗口；也不能在 scope 已切换时先登记/查询新 scope，最后靠 ranking 拒绝结果。

建议：排名入口显式传入冻结 expected_scope；锁内在复用、register、claim 前与当前服务 scope 严格比较，变化返回 scope_changed。执行中继续现有 scope、generation、token、lease、发布回读校验。普通强制查询调用者不传该参数时保留现有合同。

建议验证，未执行：锁等待期间切换 scope，旧榜不查询或登记新 scope，也不转入本地或个人兜底；HTTP 期间切换仍维持现有停止边界。

### R4：缓存心法与展示不能沿用 live 组装路径

_ranking_live_member 无条件标 kungfu_acquisition=live；_outcome 的同代校验依赖本次 task generation。直接把读到的 jjc_kungfu 塞进成功 outcome 会错误计数，且不能据此证明武器/队友包与心法同代。另一方面，jjc_ranking_display.py:283 的动态 overlay 对 cache 有意采用 version>baseline，对 live 采用 >=；不应把这套读协议一并改成严格相等。

建议：复用缓存走明确 cache 分支，保存真实 source、verified_at、publish_version 和 fresh/stale，同时建立相同身份/scope 的 display context。初版可只复用心法、沿用缓存展示合同；若直接附带 display 包，必须验证身份/scope、同代版本和时间绑定。直接返回包与后续 overlay 分开判断，保留原动态 overlay 行为。不要为复用缓存伪造 task 或 generation。

建议验证，未执行：心法 N 与包 N-1/N+1 不直接拼接；cache acquisition 不变 live；合法后续 overlay 仍能按原 >baseline 规则工作；V1/V2、本人无队友合同不变。

### R5：资格不是统一的 strict verified 门槛

has_verified_query_ids 仅判断 global_role_id_refresh_source 为 indicator_replay_verified 且 refreshed_at 为 datetime，用于画像写保护。它不是普通定位查询的必备条件；_identity_is_current_locator 也未要求该状态。V1 的“调用现有定位资格规则”没有唯一现成谓词，直接要求所有角色 strict verified 会制造新 unknown。反过来，完全忽略 refreshed_at 的类型/存在性，会漏掉该保护状态的变化。

建议：本轮不创造新授权标准。统计 binding 保留 role_info_source、global_role_id_refresh_source 的严格比较，并记录 has_verified_query_ids 的真假；允许 false→false 的普通路径，不要求初始为 true；合法 datetime→另一合法 datetime 不构成变化，true/false 转换保守停止本轮。该判断表示读取期间既有保护状态是否改变，不等于授予或撤销任意写权限。各来源仍使用原有 canonical/local/personal 证明规则。

建议验证，未执行：未 strict verified 的原本合法普通查询继续工作；合法时间刷新继续；datetime→缺失/null/字符串、source 改变仍停止；个人来源始终不能授权缓存/画像/队列写入。

### R6：“拒绝结果”不能承诺“撤销写权限”

V1 §1 宣称资格丢失不能保留 canonical 绑定或写权限，但现有 publish_jjc_kungfu_if_newer:612 仅原子比较七个 locator；identity_key/source/保护状态变化可发生在 HTTP 与发布之间。ranking 事后拒绝不能撤销已发布的缓存。同步入口 _enqueue_ranking_member_for_sync:1355 也不会仅因 unknown/identity_changed 而阻止入队；即时入队和保存后补偿均会经过它。这是方案新增承诺未闭环，不能称为本次已引入的回归。

建议采用最小范围选项：本轮只修复统计结果的身份误判与安全缓存复用，保持现有写入授权规则，不新增“资格变化撤回所有写权”的政策，删去超出现有机制的保证。保留现有发布 CAS、角色查询 ID 恢复 CAS、personal/read-only 门禁，禁止为修误判放宽它们。

若以后明确要求资格撤销必须阻断写入，则另行定义哪些字段真正构成写授权，并把最小证据放进发布原子条件及两个同步入口的统一门禁；只加一次事前/事后读取不够。此选项影响仓储协议，不能伪装为本轮两处 tuple 调整。

建议验证，未执行：本轮确认未放宽任何现有写入门禁；以后若选择撤销政策，以 HTTP 中资格变化、发布竞争、即时同步和补偿同步屏障验证“无副作用”。

## 更小的 V2 设计建议

在同一 change 中分两步交付、分别验证，不新增数据库字段或配置。

第一步修正确性：保留初始小 binding；把身份语义、来源/保护状态与观察时间分开。每个缺失角色锁外和锁内重读同一 _id，但只在初始绑定相容时使用新画像。完成 live/local/personal 后仍针对初始绑定及本次执行上下文复验；真实 G/SK01/改名转服/identity_key 变化继续停止，读取异常与真实变化分开报告。普通已命中成员保持既有冻结语义，不重写历史快照。

第二步减少重复工作：仅允许缓存的排名 miss 显式启用锁前/锁内缓存复用。入口携带冻结 scope/开关/初始 binding；复用在队列副作用前完成，使用独立 cache 组装。默认强制查询不变。复用现有 outcome 的 generation/scope/locator_before/locator_after/request_context，以及已有 display_context；只增必要的请求内绑定，不建立通用上下文框架。

锁内新增本地读应有明确超时，预算从读开始覆盖，不能假定 claim 后的 lease 会覆盖 claim 前读取；超时/读取失败独立报告，取消后不继续注册或外呼。新增缓存按逐人执行时的当前 Unix 时间判断，anchor 只约束历史证据；锁等待与执行预算分开。完成 claim/外呼以后禁止再以任意缓存重标失败；不确定发布仍只回读本次精确 scope/generation，已确认持久写但 ack 失败的既有恢复协议保留。允许的独立缓存不必等待 queue ack，也无需在同身份新版本发布后仅因版本推进而丢弃仍合法的旧观测。

纯比较可放入一个小的共享领域辅助函数，复用现有严格值比较语义，但不要由领域层反向 import service，也不借机把查询 ID 恢复 CAS 全局改成宽松语义。仓储的 QUERY_ID_CAS_FIELDS 有不同的恢复安全目的，应保持原样。

保留 shared execution lock、冷却、预算、发布确认及个人来源无队友规则。此次不增加上游并发、不扩大重试、不延长缓存 TTL、不覆盖已结算榜。缓存 miss 从 164 增至 578 也增加了工作量，修复误判不保证 272 人全恢复或耗时回到上一轮水平。

## 存量与可选项

并发 reviewer 发现 personal 超时 owner 晚到 429 可能在下一角色已等待 execution lock 时才更新 personal 冷却；refresh 锁内只读自身 cooldown，桥接可能尚未发生。该竞争存在于当前基线，记为 P3 建议后续处理，不作为本方案阻断，不把修复承诺混进本轮。建议验证时区分墙钟冷却与单调时钟预算。

ABA（身份字段变后又恢复）无法单凭前后值证明期间未变化；本轮不引入持久化身份 epoch，因此不声明检测所有 ABA。发布 locator CAS、lease/generation 和既有证据仍保留。若未来业务要求证明连续身份，应独立设计版本，不复用 updated_at 充当身份版本。

## 验证建议与证据边界

全部为建议验证，未执行：先覆盖 R1–R6 的确定性屏障，再做 1000 人、578 初始 miss 的脱敏整轮回放；必须穿过真实编排和前后台锁，不能用全员成功 mock 代替并发。分别记录 metadata 接受、真实冲突、cache/live/local/personal acquisition、外呼、预留、等待/执行时长，并检查成员及五态计数守恒。兼容 Python 3.9/3.13 与隔离 Mongo 的原子更新验证属于后续实现阶段。

既往离线 guard 复现与统计诊断是外部已有证据，本轮未重新执行。272 个 identity_changed 中当前 G 一致不是逐人可恢复证明；最终恢复人数及耗时须在实现测试和受控线上验收后报告。

## 规则与五项检查摘要

| 检查 | 静态结论 |
| --- | --- |
| 意图与规格 | 元数据不应当作身份、真实变更仍停止；V1 的六项边界需修订，尚无新实现可验收 |
| 分层与兼容 | 推荐仅请求内 binding、排名 opt-in；不新增持久化框架，保留 Python 3.9 与 V1/V2 合同 |
| 数据与并发 | 已核对队列前副作用、scope、lease/generation、发布 CAS、动态 display；需后续屏障验证 |
| 安全与隐私 | 独立安全切片；本轮未新增凭据或原始用户包，不输出 ID/token；未做整仓凭据审计 |
| 验证与交付 | 仅静态源码/测试源码检查；无本轮测试通过、线上验证或发布结论；原快照不重写 |

适用约束逐项覆盖：用户要求子 agent 对抗审查（已执行）；跳过 GitLab 规范（沿用）；PROJECT_CONTEXT 单一事实源及分层（已核对）；docs/PLANS 的方案先行（未写业务实现/执行计划）；正式 jjc-ranking 的原榜证据、只读历史、冻结展示与个人隐私合同（保留并用于裁决）。不声称公司 CR 全规则覆盖或完整 Harness 检查通过。
