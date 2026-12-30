# 上线验收
2026-12-30 部署 a4274d5。Python 3.9、3.13 各 172 项测试通过，含真实临时 Mongo。生产镜像断网执行 tests.test_jjc_diagnostics 四项通过。两个文件上线前核对 14026b8，备份位于 /root/jx3bot-releases/20261230-diag-a4274d5/backup。回退按 docs/references/runbook.md 独立同步请求诊断章节进行。
先暂停排空 01，再处理 02，每次仅用发布标识解除本次暂停，另一个池持续运行。清单 revision 14 未变，未更改凭据、暂停策略和退避。Bot 重载后启动和连接正常。
双池交接完成后 100 秒，两个账号各四槽同步，完成 3 个角色，保存 51 份详情。02 自然发生两次 ConnectError 和一次 RemoteProtocolError，实际未获取 HTTP 状态，未生成 401，退避后没有残留暂停。未在生产注入故障，无法从旧日志还原先前失败的确切类型。
