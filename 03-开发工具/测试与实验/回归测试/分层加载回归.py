"""离线检查工作空间级上下文，不访问项目、模型和 EDA。"""
from pathlib import Path
from unittest.mock import patch
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "自动化脚本"))
import rule_context as rc


class Context(unittest.TestCase):
    def test_all_events(self):
        for i in range(1, 13):
            event = f"H{i:02}"
            with self.subTest(event=event):
                data = rc.assemble(event, ["workflow"])
                paths = [item["path"] for item in data["sources"]]
                self.assertEqual(len(paths), len(set(paths)))
                self.assertTrue(rc.REQUIRED <= {Path(name).name for name in paths})
                self.assertTrue({p.as_posix() for p in rc.BASE} <= set(paths))
                self.assertIn("C06-005", data["sections"])
                self.assertFalse(data["write_authorized"])
                self.assertIn("|"+event+" ", data["instruction"])

    def test_all_topics(self):
        for topic in rc.TOPICS:
            with self.subTest(topic=topic):
                self.assertTrue(rc.assemble("H01", [topic])["digest"])

    def test_pcb_before_write(self):
        data = rc.assemble("H05", ["pcb"])
        paths = {item["path"] for item in data["sources"]}
        for name in ["PCB设计规范.md", "阶段审查与验收规范.md", "嘉立创EDA-CLI操作规范.md"]:
            self.assertIn("01-管理与规范/"+name, paths)
        self.assertIn(".agents/skills/lceda-cli/SKILL.md", paths)
        self.assertIn("C07-003", data["sections"])
        self.assertNotIn("C09-001", data["sections"])
        self.assertNotIn("01-管理与规范/PCB设计规范.md",
                         {s["path"] for s in rc.assemble("H02", ["definition"])["sources"]})

    def test_digest(self):
        a = rc.assemble("H05", ["cli", "pcb"])["digest"]
        self.assertEqual(a, rc.assemble("H05", ["pcb", "cli", "cli"])["digest"])
        self.assertNotEqual(a, rc.assemble("H06", ["pcb", "cli"])["digest"])
        read = rc.read
        with patch.object(rc, "read", lambda r, p: read(r, p)+("\n改动" if p.name=="PCB设计规范.md" else "")):
            self.assertNotEqual(a, rc.assemble("H05", ["pcb", "cli"])["digest"])

    def test_missing_base(self):
        read = rc.read
        with patch.object(rc, "read", lambda r, p: read(r, p).replace("|必读|", "|可选|", 1)):
            with self.assertRaisesRegex(ValueError, "必读入口缺失"):
                rc.assemble("H01", ["parts"])

    def test_unknown(self):
        for event, topics in [("H13", ["pcb"]), ("H02", []), ("H01", ["unknown"])]:
            with self.assertRaises(ValueError):
                rc.assemble(event, topics)


if __name__ == "__main__":
    unittest.main()
