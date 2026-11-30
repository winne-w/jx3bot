# 验收记录

实现：可选全部/A获胜/B获胜，服务端分页前方向筛选，列表/统计/缺分/total统一；URL恢复、交换跟随、重置和过期响应保护。无表结构、配置或依赖变更。

本地验证：Python3.13和3.9各132项集成检查通过（service/repo、6项真实隔离Mongo、router、页面静态、对阵赛季边界、导航和性能检查工具）。新增Chromium7场景两版本均通过，3.9为原6项加新增延迟交换1项分批执行。132包含页面静态及导航；7浏览器是额外用例，共每版本139项有效通过，不重复累加agent内部重跑。Python3.9 py_compile及git diff --check通过。390px无横向溢出，桌面与手机截图已查看。

扩大回归的CurrentSeasonHistoryTests有7个旧KeyError，在未修改main基线73115e1独立archive及候选独立运行完全复现，不纳入通过结果。相关日志位于本机工作区_diagnostics/2026-11-30-matchup-winner/{baseline-season,candidate-season,integration-py313-final,integration-py39-final}.log。

独立方案和安全审查无阻断；功能审查提出CR-WIN-001交换期间旧结果错位，已修复且新增浏览器用例通过。未执行外部CI、全仓静态审查、渗透及依赖漏洞扫描，不声明完整Harness CLEAR。

生产发布与公网真实样本验收待执行。此前只读基线：容器running、4 worker在线，三个运行文件与main73115e1一致；冻结24h查询971场、1039方向样本，其中68场双向，A胜491、B胜548。发布前备份及配置守卫已准备。
