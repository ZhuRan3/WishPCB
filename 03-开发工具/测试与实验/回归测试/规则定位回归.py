"""在临时副本内验证规则定位，独立维护当前编号基线，避免索引和正文同步漏项。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "03-开发工具/自动化脚本"))
from rule_catalog import INDEX, catalog, sections


class Rules(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        for path in [*ROOT.glob("01-管理与规范/*.md"), ROOT/"AGENTS.md", ROOT/"Architecture.md",
                     ROOT/"03-开发工具/Skill开发规范.md"]:
            target = self.base / path.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)

    def edit(self, path, old, new):
        source = self.base / path
        content = source.read_text("utf-8-sig")
        self.assertIn(old, content)
        source.write_text(content.replace(old, new, 1), encoding="utf8")

    def test_inventory(self):
        expected = {f"AGENT-{n:03}" for n in range(1, 5)}
        expected.update(f"AGENT-00{a}.{n}" for a, last in [(5, 10), (6, 9)] for n in range(1, last+1))
        expected.update(f"ARCH-{n:03}" for n in range(1, 12))
        for family, counts in [("B", [7,8,10,7,6,12,13,24,15,6,8,7,6]), ("C", [6,5,5,4,5,5,5,3,2,1])]:
            expected.update(f"{family}{i:02}-{n:03}" for i, last in enumerate(counts, 1) for n in range(1,last+1))
        data = catalog(self.base)
        self.assertEqual(set(data), expected)
        expected_links = {
            "文档维护规范.md": "002 005.4 005.9 005.10 006.7 006.8 006.9",
            "AI行为边界.md": "006.1",
            "AI协作与权限规范.md": "006.2 006.5 006.6 006.7",
            "质量检查规范.md": "006.3 006.4 006.8",
        }
        self.assertEqual({(k, Path(s["path"]).name) for k, v in data.items() for s in v["supplements"]},
                         {("AGENT-" + n, name) for name, codes in expected_links.items() for n in codes.split()})
        self.assertEqual(len(data["AGENT-006.8"]["supplements"]), 2)
        self.assertTrue(data["B03-010"]["path"].endswith("阶段审查与验收规范.md"))
        for code, row in data.items():
            for part in [row, *row["supplements"]]:
                lines = (self.base/part["path"]).read_text("utf-8-sig").splitlines()
                self.assertTrue(lines[part["line"]-1].startswith("## " + code))

    def test_unknown(self):
        self.edit("Architecture.md", "## ARCH-011", "## ARCH-012")
        with self.assertRaisesRegex(ValueError, "ARCH-012 未登记"):
            catalog(self.base)

    def test_duplicate(self):
        self.edit("AGENTS.md", "## AGENT-002", "## AGENT-001")
        with self.assertRaisesRegex(ValueError, "重复编号"):
            catalog(self.base)

    def test_missing(self):
        self.edit("Architecture.md", "## ARCH-011", "## 无编号")
        with self.assertRaisesRegex(ValueError, "ARCH-011 未找到"):
            catalog(self.base)

    def test_misdirected(self):
        self.edit(INDEX, "](PCB设计规范.md)", "](原理图设计规范.md)")
        with self.assertRaisesRegex(ValueError, "B08-001 索引"):
            catalog(self.base)

    def test_escape(self):
        self.edit(INDEX, "](PCB设计规范.md)", "](../../test.md)")
        with self.assertRaisesRegex(ValueError, "路径越界"):
            catalog(self.base)

    def test_bad_range(self):
        self.edit(INDEX, "B08-001 至 B08-024", "B08-024 至 B08-001")
        with self.assertRaisesRegex(ValueError, "范围无效"):
            catalog(self.base)

    def test_body(self):
        with self.assertRaisesRegex(ValueError, "正文为空"):
            list(sections("## B01-001 标题\n\n## 下一节\n", INDEX))
        self.assertEqual(list(sections("~~~md\n## B01-001 示例\n内容\n~~~", INDEX)), [])

    def test_digest_scope(self):
        old = catalog(self.base)
        self.edit("AGENTS.md", "## AGENT-002", "新增试验文字\n\n## AGENT-002")
        new = catalog(self.base)
        self.assertNotEqual(old["AGENT-001"]["sha256"], new["AGENT-001"]["sha256"])
        self.assertEqual(old["AGENT-002"]["sha256"], new["AGENT-002"]["sha256"])


if __name__ == "__main__":
    unittest.main()
