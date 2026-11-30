# 排名身份验证与本地心法兜底验收记录

日期：2026-11-30。状态：实施阶段记录，尚不宣称独立代码review、PR或生产发布完成。用户已授权按R3修改代码、测试、review、发布线上环境并提交PR；历史结算榜重算不在本次范围。后续主执行者在完成对应步骤后追加实际证据，不覆盖原始设计review记录。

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

其他新增模块的最终合并验证、真实隔离Mongo、生产补丁叠加与只读explain由主执行者记录后补齐；本文不从某一切片的通过推断全功能已通过。测试与基线对照日志位于私有 `_diagnostics/2026-11-30-verified-identity-public-view/`。

## 发布与回滚门槛

发布必须包括两份排名HTML与public/jjc-equipment-view.js，并保留生产独立已发布样式/配置；先读兼容再分阶段开启新生成。独立代码review闭环、最终提交/PR、生产allowlist哈希/备份、运行配置守卫、业务HTTP/QQ连接/4worker及新统计来源计数仍需实际记录，完成前不将对应tasks勾选。

回滚关闭新开关并使用支持local_history的reader，保留新快照、原始对局、权威缓存及队列代次；不删字段伪造旧统计。若需回滚到不兼容reader或修订旧结算榜，须另行授权兼容迁移/完整重建协议。

## 正确性与覆盖边界

Mongo4.4 standalone双次完整相关观测不保证原子snapshot、无ABA或上游全量；迟到局留到下一轮，旧快照不追改。33人诊断集不是恢复人数承诺，缺少独立身份、完整原始证据或近期胜场多数时保持未知。线上403环境差异不被本次实现绕过，也不能简单归为token无效。
