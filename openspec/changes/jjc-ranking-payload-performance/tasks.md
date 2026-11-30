# 执行计划
## Purpose / Big Picture
完成已授权的排名性能优化并提供真实验收、PR与回滚证据。
## Progress
- [x] 读取handoff、项目约束，定位两个未提交骨架文件。
- [x] 明确兼容协议与实现边界，原方案及本次用户授权已确认。
- [x] 隔离基线失败，补充实现与行为测试。
- [x] 功能与独立安全review、修复复核。
- [ ] 提交、受控补丁发布、验收、创建PR。
## Surprises & Discoveries
Windows Git无法解析WSL worktree管理目录；命令通过WSL。旧router测试替身缺EquipmentSnapshotError；其余失败独立核实。
## Decision Log
保留contract=2，以显式omit_statistics区分精简bootstrap，避免全局变更旧响应。缓存只用于读端且容量/寿命有界；发布使用补丁避免覆盖生产独立修复。
## Outcomes & Retrospective
最终后端144个唯一用例和前端63项通过；四项review问题已修复复核。发布验收继续跟踪。
## Context and Orientation
router负责参数及响应；equipment view service负责编排/缓存/撤销；stats repo负责Mongo projection与完整性校验；singletons仅装配；前端helper负责轮询。
## Plan of Work
主agent实现后端与交付文档；前端agent负责两HTML和helper/行为测试；基线agent隔离干净HEAD并定位失败；未参与实现的agent进行静态功能/安全review。review前冻结diff和测试证据。
## Concrete Steps
修改src/storage/mongo_repos/jjc_ranking_stats_repo.py、src/utils/jjc_equipment_schema.py、src/services/jx3/jjc_ranking_equipment_view.py、src/services/jx3/singletons.py、src/api/routers/jjc_ranking_stats.py；前端修改public/jjc-equipment-view.js及两个排名HTML。同步README、PROJECT_CONTEXT、数据库读端说明与runbook。
## Validation and Acceptance
Python3.9单测、真实隔离Mongo、Node前端与浏览器测试；覆盖冷/热缓存、元数据变化、撤销、历史/legacy、singleflight、取消、旧契约与新参数。发布前逐文件核对生产差异，备份后补丁部署，等待完整启动并验证HTTP业务成功、QQ连接、4 worker、gzip及read/unchanged体积耗时；保存实测不把目标视为通过。
