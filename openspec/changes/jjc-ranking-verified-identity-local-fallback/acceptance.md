# 排名身份验证与本地心法兜底验收记录

日期：2026-11-30。状态：技术交付完成；代码、测试、独立review、PR及生产发布均完成，未冒充人工业务验收。用户已授权按R3修改代码、测试、review、发布线上环境并提交PR；历史结算榜重算不在本次范围。后续主执行者在完成对应步骤后追加实际证据，不覆盖原始设计review记录。

## 已实现范围

默认当前榜在合法实时缓存及逐人实时查询之后，以原始证据验证数字global_id，再对已收录近期3v3胜局投票。关联只授权本轮历史读取；历史旧名字/服务器/局部ID不会被误作当前定位冲突，也不获得主画像或当前查询写权限。两个新开关默认关闭，每轮冻结；显式历史tag与旧快照读取保持原路径。query_now_outcome区分上游、身份/租约/版本及不确定发布，不以local_history掩盖完整性错误。

本地推断使用赛季与anchor前14天交集、最近10胜、至少3票严格过半，source=local_match_history、freshness=local_history、acquisition=local，实时verified_at/publish_version为null。只读本地阶段不写权威jjc_kungfu、刷新代次或同步水位；前置实时预留/发布另计。不新增Mongo集合或索引，不改原始对局，不重新发布旧结算榜。

公共视图冻结最小来源、算法、窗口、比赛样本时间、样本数/票数及至多10个match ID；内部榜单定位、canonical身份ID和完整原始证据不公开。共享revision兼容旧hash并绑定新证据。四态与两种覆盖率分开；旧已知成员缺freshness不补fresh或unknown，无法还原缓存覆盖率则为null。动态装备覆盖及撤销不改变冻结心法，无合法display binding时装备仍unknown。

## 已执行验证

| 范围 | 实际结果 | 限制/证据 |
|---|---|---|
| 新公共视图测试 | Python3.13、Python3.9各13项通过 | 含Node执行、QQ、两HTML一致、无装备绑定及来源隐私；见test-plan |
| 公共相关回归 | Python3.13 169项通过，1 skipped | 当次新模块12项；新增第13项后双解释器单独通过 |
| 公共相关回归Python3.9 | 除既有TC35时序错误外通过，1 skipped | 原perf基线同解释器复现30ms恢复预算错误 |
| Python编译 | 5个公共相关源文件在双解释器通过 | 无新增3.9注解兼容错误 |
| stats repo扩展回归 | 4项既有断言失败已基线复现 | 具体测试及日志见test-plan，不能宣称全套全绿 |
| 文档 | README/README-Docker/PROJECT_CONTEXT/runbook/architecture/database-design与R3状态同步 | 两开关、来源、两覆盖率、旧快照及JS同步发布已说明 |

最终合并验证、真实隔离Mongo、生产配置叠加与只读explain已完成，以下补录覆盖早期切片记录，不从单一切片推断全功能。测试与基线对照日志位于私有 `_diagnostics/2026-11-30-verified-identity-public-view/`。

## 发布与回滚门槛

发布必须包括两份排名HTML与public/jjc-equipment-view.js，并保留生产独立已发布样式/配置；先读兼容再分阶段开启新生成。独立代码review、PR、生产哈希/备份及业务HTTP/QQ/4worker检查已完成；实际启用和验证见delivery.md，不通过发布重写旧统计。

回滚关闭新开关并使用支持local_history的reader，保留新快照、原始对局、权威缓存及队列代次；不删字段伪造旧统计。若需回滚到不兼容reader或修订旧结算榜，须另行授权兼容迁移/完整重建协议。

## 正确性与覆盖边界

Mongo4.4 standalone双次完整相关观测不保证原子snapshot、无ABA或上游全量；迟到局留到下一轮，旧快照不追改。33人诊断集不是恢复人数承诺，缺少独立身份、完整原始证据或近期胜场多数时保持未知。线上403环境差异不被本次实现绕过，也不能简单归为token无效。

## 最终合并与生产验证

最终业务代码SHA：`034af8764f3dac6c37e312f8c88f88a4f6062f19`；后续提交仅补文档。基线：`1f1d5a2c2151349a51d8e811b68524892578bfc2`。PR：[#28](https://github.com/winne-w/jx3bot/pull/28)，保持打开、不合并。

Python3.9与3.13各381项定向测试通过，覆盖真实隔离Mongo、前端Node、HTTP公共投影及两实时入口控制信号；24个改动Python文件双版本编译通过。生产容器Python3.9.9，实际私有config/runtime叠加候选代码的隔离目录128测通过（2项Node缺失跳过，本机对应Node测试已通过）。较宽992测仍有32 failures/6 errors，均在未改基线对照出现，candidate-only失败为空；不宣称全仓绿色。补改最后小增量后重跑381项及生产组合。

三个未参与实现的review上下文全部静态PASS，四个根因闭环；最终覆盖验收51文件。参见[代码评审](code-review.md)，完整Harness CLEAR、人工业务验收和平台人工批准未被伪造。

生产已安装上述代码并将两新flag设为1。备份与hash守卫齐备；先在生产解释器编译，重启单个机器人容器，HTTP业务status=0后同步静态文件。启动完成、QQ websocket连接、4worker在线且syncing；旧榜单、轻量读取、条件化动态读取、赛季和列表均正常，两份HTML与JS均200且gzip。原私有配置仅定向增加两flag，不覆盖凭据；compose不变。

33人固定诊断集使用最终算法零外呼只读验证：21人有强证明且可分类，8人缺证明，4人原始证据冲突。保留未知符合验收边界；旧结算快照未重写。上线仅影响此后新统计，不声称已经产生新完整结算榜。生产直连上游403的环境差异未绕过。

私有证据目录为工作区`_diagnostics/2026-11-30-verified-identity-release/`，含targeted-final39/313、production-combination、baseline-comparison、production-verification、production-capability、installed-all-missing-preflight、发布文件hash及覆盖verify。无token/原始认证配置进入Git。
