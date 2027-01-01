"""同批次接续验证，受管请求使用合成样例。"""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from 受管请求回归 import batch, gate
import readback_review as rr


class Readback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.first = batch(1)
        cls.registry = gate.discover("H06", ("cli","verify"))
        cls.receipt = gate.execute(cls.first, gate.prepare(cls.first))

    def review(self, last, receipt=None):
        # 反例复用同一套规则快照。独立 CLI 用例重新读取工作空间。
        with patch.object(gate, "discover", return_value=self.registry):
            return rr.review(self.first, self.receipt if receipt is None else receipt, last)

    def test_complete(self):
        result = self.review(batch())
        self.assertEqual((result["status"], result["gained"], result["retained_count"]),
                         ("matched", ["LED2"], 1))
        self.assertFalse(result["write_authorized"] or result["stage_approved"])

    def test_blocked_upstream(self):
        data = batch()
        data["inputs"]["observed"]["status"] = "blocked"
        with self.assertRaisesRegex(gate.Rejected, "快照字段"):
            self.review(data)

    def test_no_progress(self):
        self.assertEqual(self.review(self.first)["status"], "unchanged")

    def test_shrunk_plan(self):
        data = batch(1)
        data["inputs"]["plan"]["objects"].pop()
        with self.assertRaisesRegex(gate.Rejected, "原计划变化"):
            self.review(data)

    def test_regression(self):
        for mode in ("loss", "move", "unexpected"):
            data = batch()
            rows = data["inputs"]["observed"]["objects"]
            if mode == "loss":
                rows.pop(0)
            elif mode == "move":
                rows[0]["x"] = "99"
            else:
                rows.append(dict(key="LED3", x="30"))
            result = self.review(data)
            self.assertEqual(result["status"], "blocked")
            if mode != "unexpected":
                self.assertEqual(result["lost"], ["LED1"])

    def test_forgery(self):
        receipt = deepcopy(self.receipt)
        receipt["detail"]["matched"].clear()
        receipt["result_digest"] = gate.digest(receipt["detail"])
        with self.assertRaisesRegex(gate.Rejected, "无法由原始输入复算"):
            self.review(batch(), receipt)

    def test_retarget(self):
        for data in [dict(batch(), task="OTHER"), dict(batch(), purpose="other")]:
            with self.assertRaises(gate.Rejected):
                self.review(data)
        data = batch()
        for part in (data["target"], *data["inputs"].values()):
            part["baseline"] = "Rev2"
        with self.assertRaises(gate.Rejected):
            self.review(data)

    def test_cli(self):
        with TemporaryDirectory() as folder:
            paths = [Path(folder)/f"{i}.json" for i in range(3)]
            for p, item in zip(paths, [self.first, self.receipt, batch()]):
                p.write_text(json.dumps(item), encoding="utf8")
            before = [p.read_bytes() for p in paths]
            out = subprocess.run([sys.executable, "-B", "-X", "utf8", rr.__file__, *paths],
                                 capture_output=True, encoding="utf8", timeout=30)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            self.assertEqual(json.loads(out.stdout)["gained"], ["LED2"])
            self.assertEqual(before, [p.read_bytes() for p in paths])


if __name__ == "__main__":
    unittest.main()
