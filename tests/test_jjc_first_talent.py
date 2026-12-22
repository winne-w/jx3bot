import unittest

from src.storage.mongo_repos.jjc_inspect_repo import JjcInspectRepo


def _talent(name, level="1", icon=True):
    return {
        "talent_id": name,
        "name": name,
        "level": level,
        "icon": f"https://example.com/{name}.png" if icon else "",
    }


class PickFirstTalentTest(unittest.TestCase):
    def pick(self, talents):
        return JjcInspectRepo._pick_first_talent(talents)

    def test_first_slot_level_zero_is_selected(self):
        # Real upstream data (match 279506272, 冰心诀): slot 1 剑心通明 has level "0".
        talents = [
            _talent("剑心通明", level="0"),
            _talent("成玉"),
            _talent("广陵月"),
        ]
        self.assertEqual(
            self.pick(talents),
            {"name": "剑心通明", "icon": "https://example.com/剑心通明.png"},
        )

    def test_level_zero_in_later_slot_does_not_change_selection(self):
        talents = [_talent("秋月"), _talent("承清"), _talent("霞绡", level="0")]
        self.assertEqual(self.pick(talents)["name"], "秋月")

    def test_integer_level_zero_is_selected(self):
        talents = [_talent("剑心通明", level=0), _talent("成玉", level=1)]
        self.assertEqual(self.pick(talents)["name"], "剑心通明")

    def test_skips_entries_without_icon_or_invalid(self):
        talents = [None, "bad", _talent("无图标", icon=False), _talent("南柯")]
        self.assertEqual(self.pick(talents)["name"], "南柯")

    def test_returns_none_for_empty_or_non_list(self):
        self.assertIsNone(self.pick([]))
        self.assertIsNone(self.pick(None))
        self.assertIsNone(self.pick({"name": "x"}))
        self.assertIsNone(self.pick([_talent("无图标", icon=False)]))

    def test_missing_name_returns_empty_string(self):
        talent = _talent("x")
        talent.pop("name")
        self.assertEqual(self.pick([talent]), {"name": "", "icon": "https://example.com/x.png"})


if __name__ == "__main__":
    unittest.main()
