# Review

按用户明确豁免，不拉取公司GitLab评审规范，使用项目合同和独立子agent静态对抗。评审与主agent实际测试分开记录，不将静态通过写成运行验证。

设计V1三路提出：完整定位/字段别名资格、新失败后scope-lease-locator复核、新zone路径canonical降权；个人最终失败allowlist、旧账号单SK兼容、repo None账号零读取与reader未知武器、冻结server兼容；补数全榜装备重选、prepare权威写入、CAS元数据缺口、原包冻结。全部裁决进入V2，原报告在workspace外2026-12-01-latest-missing/design-{identity,personal,repair}-r1.md。实际V2最终复核及实现审查待记录。

三路实际V2文本复核均无剩余设计阻断。独立功能与安全代码review覆盖全部8业务文件、相关测试及reader/队列/统计影响链；安全审查发现历史detail缺G时连接的replay候选漏入唯一性集合，且第一条连接后break会漏掉第二个G。已修为扫描全部连接G，增加同/异G、零局部ID、多连接冲突回归，源码5659556d…静态复评关闭。当前覆盖范围无剩余引入阻断。仅静态，未冒充执行测试或完整Harness准入。

主agent双Python各808+22=830测试通过、0 skip，含真实本地Mongo。5项未改基线断言在09874a5独立双版本复现（1项存储依赖边界、4项旧stats_repo预期），单列不通过，未改业务以绕过断言。生产组合、实际部署及apply验收另记acceptance；外部报告在2026-12-01-evidence-recovery-delivery/code-{functional,security}-r1.md。prepare/apply已获独立安全静态复核，发布脚本专项复核中。
