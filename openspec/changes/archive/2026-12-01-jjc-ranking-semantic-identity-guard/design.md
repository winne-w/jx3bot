# 排名身份语义校验与缓存复用（V2）

状态：用户于2026-12-01授权修订方案、反复review、实现、测试、发布及创建MR；本V2已完成三路复核、实现、独立代码对抗review、测试及上线，业务PR #32已由外部合并，归档文档另提后续PR，本会话不合并。原V1及问题裁决保留在design-v1.md/review.md；实际验收以acceptance.md为准。

## 业务目标与边界

后台正常更新画像观察时间，不应使同一身份的合法心法变为identity_changed。真实改名、转服、G/SK01/局部ID或identity_key变化仍停止原榜关联；不追随新定位。仅新默认统计采用改动，显式历史tag、已结算快照、本人心法/武器无队友、V1/V2 reader保持现有合同。

只修复统计采纳与直接相关的缓存重复查询，不新增资格撤销政策。既有缓存发布/身份恢复CAS及同步写入授权保持；本轮拒绝采纳不声称能撤销已经发生的写入。role_info_source及global_role_id_refresh_source仍保守精确比较；合法来源轮换也可能保持未知，后续有明确合同再优化。不引入身份epoch、schema/索引/配置迁移、额外并发或重试。

## 最小初始绑定

保留请求内的初始身份binding：_id、identity_key、server/name/zone、game_role_id/role_id、数字global_id、查询global_role_id，以及上述两个source；缺失/null、bool/int严格区分，合法BSON整数与Python整数兼容。另记录现有domain.has_verified_query_ids的真假，不要求初始为true。合法datetime值更新不改变保护状态，删除/非法类型导致的真假变化仍停止。

updated_at、profile_observed_at、role_info_updated_at、role_info_observed_match_time只反映观察，不参与身份相等；global_role_id_refreshed_at的具体时间不比较，其存在/类型仅通过现有保护谓词参与。不得将该比较替换到仓储QUERY_ID_CAS_FIELDS，后者保护查询ID恢复竞争。

原榜rank/score/原始定位、初始已解析binding、scope、anchor、开关均冻结。按原_id重读只能更新观察与缓存，不能重新定义初始绑定；初始无绑定不按新同名画像接管。scope/generation/token/lease/display仍分别使用既有协议，不建通用context框架。

## 排名缺失者读取流程

排名只对本轮初始miss或cache_bypassed进入新流程；已命中的成员保持原冻结语义。锁外按同_id有界读取并与初始binding比较；不相容返回identity_changed，超时/读取失败/删除用独立结构化原因，不伪装真实变化。

所有新增受控读取及采纳（包含锁外cache早返、live/local/personal后验）都在读取前后严格核对当前排名policy.scope与本轮冻结scope；变化或policy读取失败停止，不进入兜底。不能仅靠锁内检查保护绕过锁的cache分支。既有初始缓存命中不变。

本轮允许缓存时，按本轮冻结policy及当前Unix now校验jjc_kungfu的scope、版本、时间、目录name/id；合法则以cache取得方式返回，保留source、verified_at、publish_version及fresh/stale。只复用心法及display binding，不在此拼装任意display包；装备沿现有缓存展示流程读取，无合法包可保持未知。不得改verified_at、生成队列代次或外呼。

仍需查询时调用query_now_outcome，新增keyword-only ranking_policy（默认None）及allow_cache_reuse（默认False）。ranking_policy非空表示排名受控补查：identity入参仍为原始绑定的画像，不传重读文档重新设基准；传冻结policy。兼容query_now和其他调用者默认仍强制查询，不启用排名重读或缓存复用。allow_cache_reuse只在ranking_policy存在且冻结缓存开关允许时生效；非法组合拒绝，不允许默认泛化。

取得现有execution lock后，在register/claim前核对当前service scope与ranking_policy.scope，再有界重读同_id并验证初始binding。读取预算使用固定小上限（3秒），覆盖锁内读取，不借claim后的90秒lease覆盖claim前等待；取消后不继续登记/查询。读取后再次比较动态scope，防止await期间切换。允许缓存时再检查一次；否则用最新同身份画像沿原register/claim/_execute协议查询。缓存年龄按冻结policy，动态刷新周期不重定义本轮缓存年龄；调度仍用服务当前policy。

缓存结果使用现有success outcome加请求内acquisition=cache（scope显式为冻结scope），不伪造task/generation/ack；ranking走独立cache成员转换路径，不能经过无条件标live的转换函数。普通live outcome保持兼容。复用仅在预留前结束，不能在完整性失败、不确定发布或lease丢失后重新捞缓存改称成功。

## 完成与失败边界

live/local/personal完成后继续读取当前身份，与初始小binding比较；正常观察更新通过，真实字段/source/保护状态变化停止。读取异常单独报告；使用共享有界读取避免额外等待无限延长。实时成功仍须已确认发布，保留同scope/generation/locator的精确回读和ack不确定恢复。不得把任意更高代次结果当作本次attempt成功。

scope变化、身份冲突、租约/版本完整性和发布不确定不进入本地或个人成功兜底；鉴权/429仍停止新远程查询/桥接，已有独立证明的纯本地读取沿原规则可用。personal沿原榜独立SK01、预算及双读，只展示本人心法/武器，无队友及canonical写权。本轮不修跨服务晚到冷却存量竞态，不宣称该窗口已关闭。

直接返回live display包维持既有同代绑定；新cache分支不借用另一代包。后续动态overlay仍保持cache版本>baseline、live版本>=baseline的现有规则；冻结心法不随overlay变化。缓存v7读后后台发布v8不单凭版本推进拒绝仍合法的v7观测。

## 实现落点

src/domain增加小的纯身份binding比较helper，仅接受值，不依赖service/storage。jjc_ranking.py复用helper、有界重读、独立cache转换，并将冻结policy/缓存意图传到refresh。jjc_kungfu_refresh.py仅为显式排名补查增加锁内重读/复用；run_once和通用强制查询不改语义。复用现有outcome/locator/display_context，不持久化新上下文。不修改画像恢复CAS、发布CAS或同步队列授权。

结构化日志仅记录rank、复用阶段、耗时、原因、发生变化的字段名，不新增原始G/SK01/token/payload输出。查询等待和执行时间分开，可用既有outcome/日志字段，不因观测目标扩大存储schema。

## 验证、发布与回滚

小型屏障先覆盖：仅五种时间更新、真实G/SK01/key/名字变化、source与保护状态变化、初始无identity、新身份删除/读取异常；锁前/锁内后台补缓存、cache=0及强制query_now两次新查；冻结scope在锁等待和读取期间变化；取消、回读不确定、较高代次竞争及版本回归；cache不冒充live，不附错代包，personal/normal/V1V2不回归。

1000人回放包含422初始命中、578初始miss、持续观察刷新、后台补cache和真实冲突分组，使用事件屏障及真实排名→刷新编排，外部传输替换为确定性证据，不用全员成功mock。验证逐人结果、取得方式、外呼/预留计数及五态守恒。Python3.9/3.13和隔离Mongo验证原协议，全部结果记录实际运行版本/提交与排除的已证实基线问题。

上线使用生产当前组合加精确allowlist补丁，先比较源码与配置守卫、备份、容器内编译和候选回归，通过后停旧bot/worker、装载并重启，核对HTTP/QQ及4worker。只读核对真实候选和已保存711快照不变，不自动重算或覆盖旧快照、不发送群消息。没有272人全恢复或回到967/47分钟的预承诺。创建GitHub PR，保留用户合并权。

回滚只恢复本轮生产文件，新helper可保留无副作用；既有personal与v1/v2 reader不回退。无数据库迁移或配置调整。连续身份ABA超出两端比较的可见性，保留既有fencing，不用updated_at充当身份epoch。
