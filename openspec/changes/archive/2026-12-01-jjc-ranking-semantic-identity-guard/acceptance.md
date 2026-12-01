# 技术验收与发布

2026-12-01完成。实现3f18578，测试fixture补充dac51a2；后者于北京时间11:34上线。仅发布src/domain/role_identity.py、src/services/jx3/jjc_kungfu_refresh.py、src/services/jx3/jjc_ranking.py。配置、compose、仓储CAS、个人reader、静态页和数据库结构不变。

## 实际验证

Python3.9.25、3.13.2各644+22=666项通过，无skip；包含1000人真实编排回放和仅本地27029随机库的Mongo协议测试，三个源文件编译通过。恢复22项独立进程，不改变30ms期限或排除R29。唯一排除的存量架构断言在未改main024两Python确证；未修改该存量依赖或断言。详细失败定位、fixture修正与最终口径见test-plan.md。

三路方案复审、三路代码对抗审查及功能增量R2/R3均闭环，无未处理本轮阻断。review只静态读，实际测试由实现阶段执行；按用户要求跳过GitLab规范，不宣称Harness CLEAR。

生产Python3.9.9、全部当前生产src/config加精确三源补丁，438项中427通过、11环境跳过。源码与配置守卫匹配后创建私有before/candidate备份，容器内编译通过，停旧容器、原子安装三文件、重启。容器新StartedAt为2026-12-01T03:34:02.818935778Z，11:34:18+08完成ready及哈希核对。

## 安装后只读验收

11个源码/配置守卫一致；旧711人快照summary、details与三场原始对局内容hash不变。当前旧unknown中252个具备定位一致且合法缓存的候选，仅代表当时的只读检查，不证明历史272次都可恢复。

选10个合法当前绑定角色，执行已安装的真实排名补查cache分支，10个均fresh/cache，verified_at与publish_version保留，零上游query，未生成display包或队友；没有调用全榜统计、创建新快照或修改旧榜。

公网contract=2完整bootstrap及omit_statistics读取HTTP200/业务0；原新格式快照要求升级协议的legacy HTTP409门禁保持。QQ连接成功、应用startup完成、4worker在线，重启后日志无Traceback。未发送群消息。

## 限制与回滚

下一次新默认统计使用本修复；本次没有主动重跑数小时的线上全榜，旧711仍是原结算结果。恢复人数及真实整轮耗时仍取决于缓存时效和上游，不能从fixture或252候选推定。原source轮换保守停止、两端语义比较的ABA可见性、personal晚到冷却及写后拒绝不撤销持久写的存量边界保留。

可按本次私有release manifest恢复三个before-image、重启并核对健康，配置及已上线personal/v1/v2 reader保持。无需迁移、清库、删除快照或重建队列。生产证据为workspace私有诊断目录的deployment.json、production-combination.json、production-verification.json及两版tests结果；不提交私有配置、原始用户包或凭据。

业务[PR #32](https://github.com/winne-w/jx3bot/pull/32)已由外部合并到main 377f0ae，本会话没有执行合并。归档文档另提后续PR，执行者不合并。已生效delta合并正式jjc-ranking规格，技术验收归档至2026-12-01-jjc-ranking-semantic-identity-guard；后续提交仅文档归档，三个已测已发布业务文件保持相同hash。
