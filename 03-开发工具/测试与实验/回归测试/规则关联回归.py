"""合成最小双会话记录，不调用 EDA，不需要私有工程。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "自动化脚本"))
import rule_check as checks


class Replay(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        (self.folder/"Lab").mkdir()
        self.write("Lab/Lab.eprj3", {"name": "Lab"})
        self.log = self.folder/"evidence.jsonl"
        self.rows = []
        for alias, stage, prefix in [("lab-1", "initial", "read"), ("lab-2", "reopened", "reopen")]:
            target = dict(session=alias, fixture="Lab.eprj3")
            verified = dict(event="session_verified", **target)
            self.rows.extend([dict(event="session_opened", **target), verified.copy(),
                              dict(step=stage, project=dict(ready=True, project="a"*64, sch="b"*16, pcb="c"*16))])
            for side in ("sch", "pcb"):
                net = dict(projectId="a"*64, side=side)
                self.write(side+"-netlist.json", net)
                self.rows.extend([verified.copy(), dict(step=prefix+"-"+side, result=dict(netlist=net))])
            self.rows.extend([verified.copy(), dict(event="session_closed", session=alias,
                                                     other_sessions_unchanged=True)])

    def write(self, name, data):
        (self.folder/name).write_text(json.dumps(data), encoding="utf8")

    def run_check(self, rows):
        self.log.write_text("".join(json.dumps(row)+"\n" for row in rows), encoding="utf8")
        return checks.evaluate("B09-004", self.folder)

    def test_ok(self):
        report = self.run_check(self.rows)
        self.assertEqual(report["status"], "consistent", report)
        self.assertIs(report["write_authorized"], False)

    def test_mutations(self):
        for pos, change in [(0, {"fixture":"Other.eprj3"}), (1, {"session":"wrong"}),
                            (2, {"project":{}}), (4, {"result":{}}), (6, {"result":None}),
                            (8, {"other_sessions_unchanged":1}), (9, {"session":"lab-1"}),
                            (11, {"project":dict(self.rows[11]["project"], sch="e"*16)}),
                            (11, {"project":dict(self.rows[11]["project"], pcb="b"*16)}),
                            (17, {"session":"lab-1"})]:
            with self.subTest(position=pos, change=change):
                rows = deepcopy(self.rows)
                rows[pos].update(change)
                self.assertEqual(self.run_check(rows)["status"], "inconsistent")

    def test_missing_or_extra(self):
        for rows in [[], self.rows[:-1], self.rows[1:], self.rows[:3]+self.rows[4:],
                     self.rows+[dict(event="failure")], self.rows[:3]+self.rows[2:]]:
            self.assertEqual(self.run_check(rows)["status"], "inconsistent")

    def test_cross_project(self):
        self.write("pcb-netlist.json", dict(projectId="d"*64))
        self.assertIn("projectId", self.run_check(self.rows)["reason"])

    def test_duplicate_key(self):
        self.log.write_text('{"event":null,"event":"failure"}', encoding="utf8")
        self.assertIn("重复字段", checks.evaluate("B09-004", self.folder)["reason"])

    def test_rule_change_before_evidence(self):
        data = checks.catalog()
        with patch.object(checks, "catalog", return_value=data):
            for field in ("sha256", "path"):
                with patch.dict(data["B09-004"], {field:"changed"}):
                    self.assertEqual(checks.evaluate("B09-004", self.folder)["status"], "review")
            data.pop("B09-004")
            self.assertEqual(checks.evaluate("B09-004", self.folder)["status"], "review")

    def test_unbound(self):
        self.assertEqual(checks.evaluate("B08-005", self.folder)["status"], "unbound")


if __name__ == "__main__":
    unittest.main()
