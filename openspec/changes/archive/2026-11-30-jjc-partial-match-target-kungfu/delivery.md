# 发布与撤销记录

业务提交`1e6bc570c1f03d95362eb5edc1c2b24dc3e1b277`于2026-11-30 21:38（北京时间）发布，发布ID`partial-target-1e6bc570c1f0`。用户明确授权本轮按个人有效口径实现、验证和上线；原计划沿用PR #28，执行者不合并、不发送群消息、不改原始主表或旧结算榜。

## 本轮行为

原样保存已有玩家；缺对方一行不否决目标本人的可信胜场。身份必须先独立验证，目标在同场详情/回放唯一连接，模式/比赛ID/时间/赛季、本人胜负与胜场心法可信，现存明确矛盾仍拒绝。目标自身不可靠仍未知，不补第11胜。完整阵容事实与B/C授权门槛未改。新recent_wins_v2/2证据包含有界部分样本计数/ID，双HTML显示“含N场阵容资料不齐”；兼容旧v1及其revision。

## 验证与review

作者两版本各550测试通过，包含实际Node及隔离Mongo/持久化/完整阵容事实。Core113、consumer58专属双版本通过；Mongo4.4.30随机库15文档5项通过并清理。真实生产Python3.9.9/私有配置隔离archive组合绑定业务提交，239项中236通过、3Node跳过（本地已测）。没有测试写生产。

独立功能与独立安全Reviewer均未参与实现，按fresh Harness main f0f0b11a、2026-11-30T13:24:35Z来源完成全25文件增量及影响静态review，PASS且无新finding；69文件覆盖声明验收通过。静态与作者执行、人工验收分开，无人工CR批准或完整Harness CLEAR冒认。

## 生产发布及实际核验

Allowlist为history repo、local kungfu、equipment schema、public evidence helper四后端，以及index/ranking-stats两HTML和对应静态副本。配置/runtime/compose、身份验证器、完整阵容fact与公共JS只做hash guard。发布前核对既有ca3264a组合，私有精确before/candidate备份、生产解释器编译；停止bot后再次核对before，启动ready后切静态副本，逐一确认after和guard。没有全树覆盖或配置替换。

已安装代码对原缺失33人零外呼只读复验：25身份、25分类；此前24人逐一相同，新恢复仅威龙。威龙隐龙诀，10胜10票，275091118正常在最近10胜样本首位，partial_roster_count=1、partial_roster_match_ids=[275091118]。其他8人仍缺强桥，未强填同名旧身份。

真实公网旧contract/精简读取、bootstrap revision、动态全量/条件unchanged、赛季/列表及HTML/JS均200、业务0；静态HTML确认存在v2与partial计数字段。QQ OneBot WebSocket已连接，4个worker均online/syncing，发布开始时间之后启动日志Traceback0。旧summary和3份原始BSON摘要不变，原始275091118仍5行，两个开关仍1，配置/身份/fact守卫一致。上述是技术核验，不代表已重写旧榜或代签人工业务验收。

原始运维回执在工作区外私有_diagnostics/2026-11-30-partial-target-kungfu，不提交配置、签名、认证头或BSON原包。关键回执为deploy.log、production-verification.json、installed-all-missing-preflight.jsonl、installed-regression-summary.json、integrity.json与review-r1。

## 撤销边界

可恢复分类器与取样repo的精确before行为；若新版本可能生成v2结果，必须保留schema/public两份v2 reader，不能把新证据变成旧reader不可读。脚本失败时停止候选、检查当前文件仅为已知before/after后恢复行为，保留上述reader并重启验就绪；遇未知第三方文件变化不覆盖。静态副本按精确备份恢复，不删除历史证据、缓存、队列或快照。本轮未执行实际回滚演练。

本change在正式规格同步、技术发布验证与交付文档完成后归档。收尾刷新GitHub页面并fetch后确认，PR #28已由winne-w账号在本会话之外合并，main为`6d69defc5b7599faf77b72865ef1c59f30f59b6d`，仅含此前截至88778f5的8个提交；本轮业务1e6bc57及归档865407b未包含其中。沿用源分支另提后续PR承载本轮增量，由主执行者核验push和平台描述，保持后续PR打开，不自动合并。原评审基线可核验继承，后续PR以该main为平台基线，不把外部合并宣称成本会话操作。
