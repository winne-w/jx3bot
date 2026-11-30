# 线上交付记录

2026-11-30按用户明确授权完成代码、测试、独立review、生产发布与PR。业务代码版本为 `034af8764f3dac6c37e312f8c88f88a4f6062f19`；后续文档提交不改变已部署代码。

PR：[#28](https://github.com/winne-w/jx3bot/pull/28)，目标为本仓库main，保持打开、未合并。

## 验证与评审

Python3.9和3.13各381项定向回归通过，含显式隔离Mongo与前端Node。生产实际Python3.9.9/私有config/runtime叠加候选代码，隔离目录128项通过，2项Node缺失跳过；24个改动Python文件双版本编译通过。

较宽992测仍有32 failures/6 errors，与原始main基线869测对照，无候选新增失败；存量全套未宣称绿色。最后小增量重跑381项和实际生产组合。

两位独立功能reviewer与独立安全reviewer均PASS，四个根因闭环。固定输入覆盖验收51文件；静态边界、外部执行证据和压力/全依赖扫描限制见[code-review.md](code-review.md)。不冒充人工CR批准。

## 实际发布

发布使用明确白名单：17个源码/站点文件（后端14个，站点3个）（含新增公共投影工具及V1 display helper）、两HTML和JS的静态副本，以及私有config/runtime的定向配置声明和两flag值。after-image共22个目标均与候选hash一致，生产私有值保留，compose不变；没有新增Mongo集合、索引或历史迁移。

生产release标识为 `verified-identity-034af8764f3d-r2`，私有备份及before/after哈希留存。首次预编译因大文件超过进程参数长度而在停容器前终止，未改生产文件；改用stdin后编译通过。随后停止并启动单个机器人容器，HTTP业务就绪后同步静态文件，未重启宿主机。

已确认运行值：`JJC_RANKING_VERIFIED_IDENTITY_ENABLED=1`、`JJC_RANKING_LOCAL_KUNGFU_FALLBACK_ENABLED=1`，身份与本地分类服务装配正确。HTTP read/list/seasons、轻量读取及条件化动态装备读取均HTTP200、业务status_code=0；启动完成、QQ websocket连接、4worker在线且syncing，检查窗口无Traceback；两HTML和JS均200并gzip。

最终算法对33人固定诊断集只读、零新增上游调用：21人有经验证身份且能分类，8人缺证明，4人原始证据冲突，继续未知。旧结算快照未重写，新规则只影响此后新生成的默认当前榜统计。未强制重建旧榜，未发送测试群消息。

## 回滚与范围

优先把两flag设为0并重启容器，停止新算法生成；继续使用支持local_history的reader，保留主表、画像、权威缓存、队列及快照。不能直接用不识别新字段的旧reader覆盖线上；更早版本恢复或旧结算榜重建需要独立兼容方案。

生产直连推栏403的环境差异未绕过。真实C桥接成功/故障全矩阵、完整压测及依赖漏洞扫描未执行。Mongo双观测不是原子snapshot，不能消除ABA、迟到局或上游未收录。人工业务验收和PR合并由owner处理，本change保留技术交付档案。
