# 心法对阵可选胜方筛选

## Purpose
在现有心法、分数和时间条件之上，浏览配置A或B获胜的唯一对局。本文件记录2026-11-30新增并部署的胜方筛选合同；历史对阵完整设计仍见原jjc-matchup-statistics change。

## Requirements

### Requirement: 按配置胜方筛选对局
系统 MUST 支持可选 winner_side=all/a/b，缺省 all 保持旧行为；非法输入 MUST 拒绝。指定胜方时至少一侧心法 MUST 非空。

#### Scenario: 配置 A 或 B 获胜
系统 MUST 在分页前按配置匹配方向及对应球队胜负筛选，统计、总数和列表 MUST 使用同一结果集。逆向和双向配置匹配 MUST 正确处理，单场不得重复。

#### Scenario: 默认及空集
all MUST 保留原有行为。空结果 MUST 返回零总数、空列表和空胜率。

#### Scenario: 分享、交换和重置
URL MUST 保存胜方筛选，旧链接 MUST 使用 all。修改条件 MUST 使旧结果及在途响应失效并回第 1 页。交换配置 MUST 同时反转 a/b；重置 MUST 恢复 all。页面 MUST 明示胜方筛选后统计的样本范围。
