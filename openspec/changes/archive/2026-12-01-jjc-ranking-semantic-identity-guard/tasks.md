# 身份语义误判修复执行计划

This execution plan is a living document and must be kept up to date according to `docs/PLANS.md`.

## Purpose / Big Picture

使新默认排名在正常画像刷新时保留合法心法，并在允许缓存时复用后台新结果。初始身份绑定、强制查询意图、冻结scope和既有发布/个人来源协议保持。用户已明确授权修订设计后自主完成实现、review、测试、上线及创建PR，不自动合并。

## Progress

- [x] 建立独立main基线分支，保留V1评审和V2方案。
- [x] 三个子agent复审V2；补充锁外cache早返的scope前后核对。
- [x] 子agent先编写语义/刷新测试，完成domain/refresh实现；主agent完成ranking编排。
- [x] 代码完成后独立功能、安全、并发对抗review，修复并复评至无本轮阻断项。
- [x] Python3.9/3.13定向/扩大回归、1000人回放及隔离Mongo，失败修复后重审。
- [x] 生产基线+精确补丁组合验证、配置/旧榜守卫和只读候选验收。
- [x] 精确allowlist发布、HTTP/QQ/4worker健康验收。
- [x] 规格合并、归档与创建业务PR #32（已由外部合并），归档文档单独提交后续PR。

## Surprises & Discoveries

V1混淆身份与观察时间，且没有完整说明初始binding、cache=0、scope穿锁、cache与live展示、严格保护状态及写后拒绝的能力边界。详见review.md。Git SSH远端不可达，已用同一GitHub仓库HTTPS取得main024c1e7；不更改远端配置。OpenViking未命中适用交付经验，当前无注册Rule search工具；依据当前用户和项目规则执行。

## Decision Log

采用V2两步同次交付。初始binding包含两个source和has_verified_query_ids真假，但不要求strict=true。写授权/CAS不改，个人晚到冷却存量另案。新增本地读取预算3秒；缓存按当前Unix时间与冻结policy评估。新复用只取心法，不附任意display包，后续overlay沿用原合同。用户本轮明确要求自主迭代并交付，视为方案/计划推进授权，无需重复请示。

## Outcomes & Retrospective

业务3f18578和测试fixture dac51a2完成，dac51a2已于2026-12-01 11:34+08上线三文件精确补丁。两Python各666通过，生产组合427通过/11环境跳过；独立三路review及增量R2/R3闭环，安装后10个真实只读cache探针、HTTP/QQ/4worker与旧711榜/原始对局/配置守卫通过。[PR #32](https://github.com/winne-w/jx3bot/pull/32)已创建并由外部合并，技术验收后合并正式规格并归档，归档文档单独提交后续PR；本会话不执行合并。没有重算旧榜或新增上游并发。

## Context and Orientation

工作树`_worktrees/jjc-ranking-semantic-identity-guard`，分支`fix/jjc-ranking-semantic-identity-guard`，基线main024c1e7（与已发布58e27a2业务一致）。所有本轮产物在此change；私有运行证据在workspace `_diagnostics/2026-12-01-semantic-guard-delivery/`，不提交私有配置、原榜/用户包。

## Plan of Work

domain/role_identity.py增加纯ranking binding/strict比较，保留仓储CAS。jjc_kungfu_refresh.py新增显式ranking_policy/allow_cache_reuse参数，仅排名受控分支在共享锁内先验scope→有界重读→scope→binding→合法cache→原预留执行。query_now/run_once默认合同不变。子agent负责该模块与专属测试。

主agent修改jjc_ranking.py：替换全画像时间guard为语义比较，新增有界读取及scope前后复验；锁外复用、cache成员转换，保留初始画像作为binding；将冻结policy/cache意图传入refresh。local/personal后验用同一guard，不使读取异常进入额外外呼。独立子agent编写真实编排/1000人屏障回放，避免测试仅镜像tuple实现。

三名子agent对冻结候选做静态对抗review，不运行项目，不修改源码。主agent核实每个finding并修复；新修改复评，范围覆盖状态成功、失败、取消、未知发布、缓存/个人展示、隐私。运行测试由主执行阶段完成，不把静态阅读算测试通过。

## Concrete Steps

按design落实三源文件及专属测试；针对已有受影响测试，仅在新增读取改变mock调用次序时更新fixture，不删除原行为断言。同步PROJECT_CONTEXT、正式规格、runbook和change测试/验收文档。无公开API/页面/schema/配置变更，生产仅更新业务source allowlist。

用WSL已有Python3.9/3.13环境在候选快照运行unit/integration。Mongo只用显式127.0.0.1:27029随机测试库；如环境未启动，使用既有本地mongod，不指向生产。生产运行参数从已核实私有交付脚本读取，不输出其值。

测试及review通过后提交候选，核对生产业务文件当前hash与已部署版本，构建生产原文件+本轮allowlist组合临时目录，在容器依赖环境跑候选回归；记录所有环境跳过/已证实基线失败，不隐瞒或把跳过算通过。只读核对原711快照和真实同身份合法cache候选，不触发全榜统计。

备份生产目标和守卫并编译；受控停止jx3bot消费者，原子替换本轮源文件，重启并核对新启动时间、哈希、QQ连接、HTTP列表/V1V2/装备读及4worker。配置/compose/原始对局和旧统计守卫不变。失败恢复精确本轮文件再启动，不回退旧personal reader。最后创建GitHub PR，描述问题、变化、实际测试/发布结果和限制，不合并。

## Validation and Acceptance

必要验证：五种观察时间更新不丢成功；G/SK01/key/区服名字/局部ID/source/strict状态变更停止；未strict普通定位仍可用；读取超时/失败/删除和取消无新增副作用；锁前及锁内后台补缓存零预留零外呼且标cache；cache=0和默认query_now保留强制行为；scope锁前/等待/读中切换都停止；生成代次/租约/不确定发布沿旧协议。

1000人回放验证422初始命中+578miss，含metadata、后台cache、真实冲突、live与未知各组，真实排名→refresh→publication编排，断言逐rank结果、acquisition、外呼/claim次数与五态守恒。扩大回归包括kungfu refresh/outcomes、ranking verified fallback、personal三个模块、display/cache、身份保护、装备schema/public/V1V2与相关Mongo协议。记录Python3.9/3.13命令、退出码、测试数、skip和候选hash。

验收不要求272全部恢复或固定耗时，不自动重建711旧榜。成功标准是确定性误判用例通过、真实冲突仍未知、旧合同无本轮回归、独立review无未闭环本轮阻断、生产精确源和配置守卫及服务健康通过，并提供打开的PR。
