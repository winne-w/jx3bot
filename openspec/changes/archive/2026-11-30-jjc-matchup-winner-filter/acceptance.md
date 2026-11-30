# 验收记录

实现：可选全部/A获胜/B获胜，服务端分页前方向筛选，列表/统计/缺分/total统一；URL恢复、交换跟随、重置和过期响应保护。无表结构、配置或依赖变更。

本地验证：Python3.13和3.9各132项集成检查通过（service/repo、6项真实隔离Mongo、router、页面静态、对阵赛季边界、导航和性能检查工具）。新增Chromium7场景两版本均通过，3.9为原6项加新增延迟交换1项分批执行。132包含页面静态及导航；7浏览器是额外用例，共每版本139项有效通过，不重复累加agent内部重跑。Python3.9 py_compile及git diff --check通过。390px无横向溢出，桌面与手机截图已查看。

扩大回归的CurrentSeasonHistoryTests有7个旧KeyError，在未修改main基线73115e1独立archive及候选独立运行完全复现，不纳入通过结果。相关日志位于本机工作区_diagnostics/2026-11-30-matchup-winner/{baseline-season,candidate-season,integration-py313-final,integration-py39-final}.log。

独立方案和安全审查无阻断；功能审查提出CR-WIN-001交换期间旧结果错位，已修复且新增浏览器用例通过。未执行外部CI、全仓静态审查、渗透及依赖漏洞扫描，不声明完整Harness CLEAR。

生产实现提交0a592157edc034314c6e743439b411dd600072b0已发布，线上三个文件及站点副本哈希与独立review版本一致；后端就绪后发布站点页面。备份目录 `/root/jx3bot-releases/matchup-winner-20261130-0a592157ed/`，记录开始1796022167、完成1796022267 Unix秒。配置/运行配置/compose哈希前后完全一致，容器running及4 worker在线。

公网18次搜索验收通过：冻结24h窗口的默认查询971场、1039方向样本与发布前统计及首100条完全相同；A胜491场、B胜548场；镜像筛选各68场且每场单方向无重复；a/b第1、2页无重复，单边空配置及空结果通过；null/bool/int/未知字符串/list/dict与无方向指定胜方均统一拒绝。正常查询耗时0.095–0.283秒（当前样本，不作负载承诺）。站点HTML哈希与提交一致。证据位于本机 `_diagnostics/2026-11-30-matchup-winner/production-verification.json` 和 deployment.log。

回滚：先将备份before/static及before/public恢复到对应静态页面，再停容器、恢复before/src中两个Python文件、启动并验证HTTP与4worker；不回滚配置、不清数据库。此次未执行回滚，保留确切备份用于必要恢复。

GitHub PR：https://github.com/winne-w/jx3bot/pull/25 ，base为本仓库main，head为feat/jjc-matchup-winner；已由用户合并，已核对origin/main合并提交4462aff。上线验收及归档以独立文档提交补齐，不修改运行代码。

真实Chrome线上UI验收：URL恢复北傲诀配置A与a胜方，自动查询成功显示20张对局卡及“仅统计配置 A 获胜的对局；筛选后胜率不代表总体胜率。”。切换b并查询时旧总数立即为—、显示正在查询，完成后B胜率100%、20张对局卡、对应B样本说明。此时同步数据继续增长，A/B页面计数为493/561，与较早HTTP验收491/548存在合法实时变动；不承诺跨请求数据库快照一致性。
