# 发布与行为撤销

基线：已核验生产1e6bc57组合；候选业务58e27a244e7afba8ff212c012181ed99c7b1cc7e。2026-11-30 23:26:18+08完成精确16个source/public文件及3份站点静态副本发布。配置、runtime、compose、身份凭据与事实模块不变；新增三核心文件的before明确为不存在。发布前生产解释器编译、逐文件私有备份、停机后漂移复查，启动业务就绪后同步静态文件。

私有发布包标识为personal-history-58e27a244e7a，包含before/candidate/manifest；未在Git收录生产配置或原始数据。部署脚本本地和远端均在停启前要求全部目标和guards有baseline条目，缺项停止，避免异常恢复时缺before。部署与安装后hash回执全部一致。

首次candidate启动前失败可恢复全部旧文件，并删除本轮新增的三个精确文件；candidate曾启动后，新快照可能包含personal证据，不能全量回退旧reader。自动行为恢复将ranking.py、singletons.py及evidence adapter三个producer恢复为备份，保留domain、schema/public、equipment/view/display/stats/renderer及静态读链的新旧格式兼容能力；然后重启并重新核对HTTP/QQ/worker。部署中未触发恢复。

另一条人工行为撤销路径是关闭两个身份/本地兜底开关并重启，仍保留personal和v1/v2 reader及全部已有快照；不得删除字段伪造旧统计。任何再次撤销先核对当前安装hash与私有备份，若发现外部变更停止并单独协调，避免覆盖后续发布。原始对局、画像、缓存、队列、水位和旧结算榜均不做清理或重建。未发送QQ/群测试消息。

技术验收见acceptance.md；业务PR https://github.com/winne-w/jx3bot/pull/30 已由外部合并。main 024c1e7与已发布58e27a2业务树一致，后续归档文档另提PR，执行者不合并。
