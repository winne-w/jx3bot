# Test plan

覆盖专用SK差异完整字段/别名与缺字段/name冲突，真实身份变化与scope/lease后验优先；全部候选G一致、当前zone完整见证、历史异zone未知G、异G碰撞和同场zone矛盾；无账号双SK且最新score/server/zone一致、无账号武器service/repo均零DB读取、伪造有武器包拒绝、旧账号单SK与跨服合同；个人入口原榜数字G拒绝和最终本地冲突停止。

管理builder覆盖只替换原未知/重复rank/定位或scope漂移/未改976逐行相同/统计与revision重建/旧范围一致/个人隐私/错误包拒绝。管理发布覆盖原文CAS拒绝漂移、同候选幂等、未知结果读回和受控回滚，隔离Mongo本地随机库。实际生产读probe不得调用注册、领取、发布或入队，装写tripwire。双Python及生产组合结果在acceptance记录。

V4独立15项测试覆盖负head归属与10胜投票分离、原榜2579/首胜2590、head心法不同于多数、同秒MID排序、完整record类型与原窗口/tuple、负head与任意winID碰撞、第二观察变化、未来记录跳过、精确v1/v2键集、旧合同/hash、武器仍用首胜、service→实际1000人repair builder→公开隐私与binding/member/view revision。Python3.9/3.13各831+22=853通过、0 skip；5项已在原main独立复现的存量断言单列保留。
