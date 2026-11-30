# 验证与验收

## 输入与授权
基线ca39228（已fetch并fast-forward，包含快照timestamp修复）。用户明确授权按handoff继续自主实现、测试、review、发布和PR；生产只发布限定文件补丁。

## 自动化验证
Python3.9.25在WSL原生源镜像执行，Mongo4.4.30为专用127.0.0.1:27029随机库。最终后端10模块组合共161次执行、144个唯一用例通过，修改Python均编译成功。性能模块33项包含16项新增及17项导入的既有router测试，避免重复计数。最后增量只变service及性能测试，未变化的regressions/publish/shutdown沿用相同文件哈希的round4通过记录。前端Node/页面/导航/Playwright另63项通过，两个HTML一致，diff whitespace检查通过。

关键回归覆盖：旧/精简bootstrap与legacy、热缓存projection/对象隔离、缓存TTL/容量/元数据变化/删除重建、同revision小响应与退休/失败、20并发singleflight/取消关闭、Python3.9同步构造后新loop并发、CPU任务真实槽位与关闭排空、cold/hot投影期间撤销、动态copy期间撤销/切季、Mongo累计预算、旧后端400协商回退、DOM保留和错误恢复。

证据保存在工作区诊断目录`_diagnostics/2026-11-30-ranking-perf-continuation/`：baseline/FINAL-TEST-SUMMARY-round5.json、candidate-round5-version.json、逐模块日志，frontend-sec01-regression.log。测试冻结diff SHA256为02a378af8d698c5bfd0ed81fbd0d374b8749e6228d012954256e69d21f533c29（包含当时文档；后续验收文字更新不改测试源码）。

## 既有基线限制
stats_repo37项中的4条精确查询断言在干净ca39228同样失败，已保存对照，未计作通过。Windows挂载venv/源路径曾使asyncio debug栈IO耗时放大导致旧短预算测试超时，最终原生环境通过。浏览器使用拦截HTTP fixture及html2canvas生命周期stub，不等同生产全链路或真实导出图片。未做P95/P99/峰值容量压测，不声称完整Harness CLEAR或人工批准。

## 独立review
未参与生产实现的功能与安全agent分别审查。SEC-01回滚协议恢复、SEC-02 Python3.9导入期Semaphore绑定、SEC-03异步期间撤销/scope新鲜性、PERF-01累计Mongo预算均修复并补回归。安全静态PASS；功能最终报告见review.md。规则来源Harness main edf81012a1d28d6ed7197ebbf811382611b81cdd，拉取2026-11-30T02:19:43.225715+00:00。

## 发布
待发布后填入部署清单、完整就绪和实际公网性能；性能目标read<1s、unchanged<0.3s为待测目标，非容量保证。
