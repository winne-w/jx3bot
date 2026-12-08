# Acceptance

2026-12-01（北京时间）完成实现、测试、独立对抗review、生产发布及本轮24人补齐。GitHub [PR #34](https://github.com/winne-w/jx3bot/pull/34) 目标为本仓库main，保持Open，执行者不合并。生产运行源码为`f85d34afe25c9f903b6c7b4ea21d555a985b2b34`；交付归档提交只改文档。

## 实现与审查

三个方向落地：完整定位一致的SK01差异只允许独立本地分类；当前大区完整见证与全部同G历史大区记录分开；无账号/原始局部ID缺失仅允许经原榜双源与稳定个人历史验证的本人心法，武器未知且无队友。新增管理组件纯构建、备份及单summary全文CAS，不改画像、查询ID、队列、比赛原文或配置，不重跑全榜。

实际安装预演发现原局部ID空值借用画像ID，以及最新负局被错误要求同时为首胜，两次均在写入前停止。V3保留原始null；V4集中strict谓词并以私有proof schema2 latest_record验证最新对局归属，latest_win继续胜局投票/武器，旧v1合同不变。不得把负局计入胜票，或把首胜分数覆盖为榜单分数。

三路初始方案、V2实际文本、V3/V4增量方案和独立功能/安全代码审查闭环。发布/管理脚本另经专项审查；修复候选漏G、启动后reader回滚竞态、原包tag/1000全tuple与apply前源码配置guard。当前范围无剩余已证实的引入阻断。评审仅静态，主agent执行下述测试及操作；公司GitLab规范按用户明确豁免，不冒充完整公司准入。

## 测试

Python3.9与3.13各执行831项扩大回归及独立进程22项身份恢复，合计各853通过、0skip，含真实本地Mongo4.4随机隔离库的CAS/并发/类型/回滚。V4由独立子agent先写15项测试，覆盖负head2579/首胜2590、排序、类型、窗口、双读变化、旧v1/hash、首胜武器、1000人builder与公开隐私/revision。未用生产Mongo跑测试。

五项未修改基线断言在原main `09874a5`双版本独立复现并单列，不计入通过数：存储依赖边界1项、旧stats_repo保存/赛季查询预期4项。未为绕过它们修改无关业务或放宽断言。

生产组合为真实安装src/config叠加评审8文件allowlist，Python3.9.9执行539项，其中525通过、14项因无隔离Mongo环境跳过；对应隔离测试已在本地执行。OpenSpec strict及`git diff --check`通过。私有执行日志和冻结review指纹保存在workspace诊断目录，不将原包、真实ID或凭据提交Git。

## 发布与补数

`f85d34a`于14:33:57发布就绪；停旧进程、备份、原子安装8文件、编译与启动检查完成。HTTP/QQ连接/4worker正常，零新增traceback，15个源码/配置守卫通过。先兼容reader再写新证明，未修改配置或新增集合/索引。

固定目标timestamp `1796096420`，原anchor `1796096420.0466118`与generated_at `1796099181.8908026`。原summary和同一原榜BSON已在生产私有目录备份并SHA256验读，全部1000原始定位核对。安装路径只读prepare得到24/24，写tripwire=0、原summary不变；23人为local_history，1人为personal_history。

候选全文2435104字节，SHA256 `012bf8c8f1ead89838aa1cbadbc351547fe39f0f8ff949bc525063dc6342e970`。原summary备份SHA256 `c9e91e734f1210d89f98bd3da323d665320c90b7c250ea471969f697c121f2a1`；details/peak备份也验读。

首次CAS调用超过12秒确认预算并返回publish_unknown；没有重放写入。后续只读核对发现完整candidate已落库，再以同一候选调用得到already_applied且replace调用0次，重复确认同样0写。此为不确定写入的受控收敛，不代表首次没有发生写入。大文档全文guard可能耗时，管理操作超时后必须保留兼容reader、先读回；普通排名算法与并发预算未因此增加。

14:38后DB验读1000/1000，976原行逐BSON一致，原时间窗口/头信息、checked_at和装备policy保持。其他402快照的timestamp/member_revision/view_revision/generated_at元数据守卫一致，3份原始比赛样本、15源码/配置守卫一致；目标details及独立peak仍0，未删除或重建。生产只验证备份及CAS回读，未为演示回滚撤销已完成修复；回滚语义已由真实隔离Mongo测试覆盖。

## 公开验收

14:39公开HTTP验收：full/omit_statistics两种读取共享同一view与bootstrap；四范围flat及14个涉及修复心法的detail组与冻结成员完全一致。top50/100/200/1000分别50/100/200/1000已知，未知均0；五态计数守恒。top1000为fresh941+stale31+local23+personal5，classification_coverage=1、cache coverage=0.972；两种coverage不混用。

全部24人的具体心法与独立确认结果一致。新增24行不展示队友，未验证装备保持未知；原有976行完整保留。公开输出无SK01、账号、内部身份证明或latest_record；legacy无contract读取仍409要求升级。member_revision=`ce6ca476019d91d9cf5bcad2b539e6a8c8981ada45c61a502f12fa03f8bb57c4`，view_revision=`733bdcdf6ba6072fe3f9fd752218f13ef9698047e4d9b22915ae41d4bd26d555`。

未发送QQ群消息，未重跑全榜、合并PR或修改凭据。发布v2证明后若需代码回退，先按候选全文CAS恢复原备份并核查其他新格式快照，或持续保留兼容reader，禁止直接撤回旧reader。
