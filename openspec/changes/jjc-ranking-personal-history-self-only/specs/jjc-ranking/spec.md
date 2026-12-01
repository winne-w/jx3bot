## ADDED Requirements

### Requirement: 原榜本人历史独立分类
系统SHALL保留同一原始榜单行的真实SK01来源及绑定摘要，严格区分SK01与numeric G，冲突拒绝。正常良好结果优先；未知且无完整性/鉴权阻断时允许按原榜SK01直接读取个人history，无需旧局部ID indicator先成功。仅新默认统计触发。

#### Scenario: 固定队无法唯一交集
- **WHEN** 原榜SK01可信且个人history可取最近10胜，但回放交集包含多个固定队友
- **THEN** 以个人history独立判定心法，保留个人来源，不选择numeric G或授予当前身份写权

#### Scenario: 观察变化或坏本人记录
- **WHEN** 两次相关前缀不一致，或本人记录矛盾、不足且未证明范围结束，或请求触发暂停/取消/超时/预算
- **THEN** 该个人观测未知，不跳坏票补第11胜，不继续外呼绕过停止

### Requirement: 仅个人武器
系统SHALL先固定本人history最新胜场，同局按榜账号与本人历史server/zone/kungfu/mmr/won联合唯一连接目标，只加载目标装备，不展示队友。账号材料只用于该局连接，不作角色永久身份。

#### Scenario: 无当前display绑定
- **WHEN** 本人历史及最新胜场目标武器均可信，但无当前绑定或numeric G
- **THEN** 冻结并展示本人心法和武器，队友为空且明确未展示；正常其他角色保留原路径

#### Scenario: 最新目标或武器不足
- **WHEN** 最新胜场目标连接零个/多个或明确矛盾，或目标装备缺失/损坏
- **THEN** 本人心法可保留，武器未知，不借队友或更旧胜场装备

### Requirement: 独立冻结来源兼容与隐私
系统SHALL对personal_history单列来源/计数，缓存覆盖率仍只计fresh/stale，总分类覆盖率包含个人历史。可信本人武器计入装备比例及筛选。私有来源和packet受revision绑定，公开V1V2共用嵌套白名单，不输出SK01、账号、原包或snapshot引用；旧证据与revision可读。动态GET不外呼、退役/停用/撤销保持，旧榜不重建。行为撤销须保留已生成个人证据reader。
