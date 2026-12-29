# 本地验收
- python tests/jjc_mobile_browser.py 在 Chromium 使用模拟接口，三个页面 × 320、360、390、430、1440 全通过。覆盖长名称、六人卡片、装备和奇穴抽屉、连续跳转、请求失败、加载中返回后前进、滚动恢复、关闭及桌面 Escape。
- python -m unittest tests.test_jjc_data_center_navigation tests.test_jjc_matchups_frontend tests.test_jjc_ranking_stats_frontend tests.test_jjc_ranking_equipment_frontend tests.test_jjc_matchup_winner_frontend tests.test_visual_style_unification tests.test_p5_presentation 共 92 项通过。
- Chromium 1440×900 使用相同模拟接口，与 5d81dac 对照三个页面初始状态和对局弹窗，共六组截图 PNG 字节一致。
- 未在真机或线上验证。发布时须同时提供两个新增静态文件，观察资源加载和接口错误。回滚时恢复四份 HTML 并移除新增移动端资源。
