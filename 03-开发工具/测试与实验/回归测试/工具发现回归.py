"""只读发现回归，模拟缺件、重名和路线图状态漂移。"""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"自动化脚本"))
import tool_registry as reg


class Discovery(unittest.TestCase):
    def cli(self, *args):
        out = StringIO()
        with patch.object(sys, "argv", ["tool_registry", *args]), redirect_stdout(out), redirect_stderr(StringIO()):
            rc = reg.main()
        return rc, json.loads(out.getvalue()) if out.getvalue() else None

    def test_inventory(self):
        with patch("subprocess.run", side_effect=AssertionError("不能运行候选工具")):
            data = reg.discover()
        self.assertEqual(len(data["skills"]), 35)
        self.assertEqual(sum("path" in x for x in data["skills"].values()), 15)
        self.assertEqual(len(data["tools"]), 15)
        self.assertFalse(data["write_authorized"])
        for entry in data["tools"].values():
            self.assertEqual(entry["state"], "present")
            self.assertTrue(all(entry["files"].values()))
            self.assertEqual(data["skills"][entry["skill"]]["status"], "试运行")

    def test_routes(self):
        pcb = reg.discover("H05", ["pcb", "cli"])
        self.assertTrue({"nets.compare", "eda.discover", "eda.sessions", "batch.compare"} <= pcb["tools"].keys())
        self.assertTrue({"S07", "S11", "S12", "S13"} <= pcb["skills"].keys())
        self.assertNotIn("task.recover", pcb["tools"])
        self.assertEqual(pcb["context_digest"], reg.assemble("H05", ["pcb", "cli"])["digest"])
        self.assertNotIn("eda.discover", reg.discover("H02", ["definition"])["tools"])
        self.assertTrue({"task.recover", "batch.review"} <= reg.discover("H10", ["workflow"])["tools"].keys())
        self.assertIn("request.prepare", reg.discover("H06", ["verify"])["tools"])

    def test_exact(self):
        rc, data = self.cli("--find", "nets.compare")
        self.assertEqual(rc, 0)
        self.assertEqual(list(data["tools"]), ["nets.compare"])
        self.assertEqual(list(data["skills"]), ["S13"])
        self.assertIn("exports.inspect", self.cli("--find", "S13")[1]["tools"])

    def test_planned(self):
        rc, data = self.cli("--find", "S14")
        self.assertEqual(rc, 2)
        self.assertEqual(data["tools"], {})
        self.assertNotIn("path", data["skills"]["S14"])

    def test_invalid(self):
        for args in [("--find", "unknown"), ("--event", "H05"), ("--topic", "parts"),
                     ("--event", "H02", "--topic", "definition", "--find", "nets.compare")]:
            self.assertEqual(self.cli(*args)[0], 2)

    def test_missing_dependency(self):
        read = reg.read
        def missing(root, path):
            if path.name == "reconcile_batch.py":
                raise FileNotFoundError()
            return read(root, path)
        with patch.object(reg, "read", missing):
            rc, data = self.cli("--find", "nets.compare")
            self.assertEqual(rc, 2)
            self.assertEqual(data["tools"]["nets.compare"]["state"], "unavailable")
            self.assertEqual(self.cli("--find", "exports.inspect")[0], 2)
            self.assertEqual(self.cli("--find", "rules.lookup")[0], 0)

    def test_registry_conflicts(self):
        read = reg.read
        for target, before, after in [(reg.SKILLS, "|S02|", "|S01|"),
                                      (reg.ROADMAP, "|试运行|", "|计划中|"),
                                      (reg.ROADMAP, "|S35|", "|S34|")]:
            def changed(root, path):
                body = read(root, path)
                return body.replace(before, after, 1) if path == target else body
            with patch.object(reg, "read", changed), self.assertRaises(ValueError):
                reg.discover()

    def test_wrong_skill(self):
        read = reg.read
        with patch.object(reg, "read", lambda root, p: read(root, p).replace("name: hardware-workspace", "name: wrong")):
            with self.assertRaisesRegex(ValueError, "技能身份"):
                reg.discover()


if __name__ == "__main__":
    unittest.main()
