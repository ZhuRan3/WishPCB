"""只使用临时文件和模拟 CLI 数据，不连接 EDA。"""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "嘉立创EDA-CLI"))
from live_session import SessionReader, select, index_sessions
from eda_execution import BASELINE, CliError


class Sessions(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.target = Path(temp.name).resolve() / "测试 空格.eprj3"
        self.target.touch()
        self.item = dict(sessionId="PRIVATE", path=str(self.target), status="alive",
                         headless=False, origin="user", title="PRIVATE")

    def inspect(self, first, second, target=None):
        replies = [SimpleNamespace(returncode=0, stdout=text) for text in
                   ["JLCEDA Pro "+BASELINE, json.dumps(dict(ok=True,value=first)),
                    json.dumps(dict(ok=True,value=second))]]
        with patch.object(SessionReader, "_run", side_effect=replies) as run:
            report = SessionReader().inspect(target)
            self.assertEqual([a.args for a in run.call_args_list],
                             [("--help",), ("session","list"), ("session","list")])
            return report

    def test_closed(self):
        rows = [dict(self.item, status="closed")]
        self.assertEqual(self.inspect(rows, rows)["status"], "no_active_session")
        with self.assertRaises(ValueError):
            select(rows, self.target)

    def test_redaction(self):
        report = self.inspect([self.item], [self.item], self.target)
        self.assertNotIn("PRIVATE", str(report))
        self.assertNotIn(str(self.target), str(report))
        self.assertFalse(report["write_authorized"])
        self.assertEqual(report["unsaved"], "unknown")

    def test_ambiguity(self):
        for other in [self.item, dict(self.item, sessionId="B"), dict(self.item, path="")]:
            with self.assertRaises(ValueError):
                select([self.item, other], self.target)

    def test_bad_metadata(self):
        for change in [dict(origin="missing"), dict(headless=1), dict(status="pending"), dict(sessionId=None)]:
            with self.assertRaises(ValueError):
                index_sessions([dict(self.item, **change)])

    def test_drift(self):
        with self.assertRaises(ValueError):
            self.inspect([self.item], [dict(self.item, title="changed")])

    def test_bad_envelope(self):
        reader = SessionReader()
        reader.build = BASELINE
        for rc, text in [(0,'{"ok":true,"value":[],"value":[]}'), (0,'{"ok":1,"value":[]}'),
                         (1,'{"ok":true,"value":[]}'), (0,'{"ok":true,"value":{}}')]:
            with patch.object(reader, "_run", return_value=SimpleNamespace(returncode=rc, stdout=text)):
                with self.assertRaises(ValueError):
                    reader.sessions()

    def test_wrong_build(self):
        with patch.object(SessionReader, "_run", return_value=SimpleNamespace(returncode=0, stdout="JLCEDA Pro other")) as run:
            with self.assertRaises(CliError):
                SessionReader().inspect()
            self.assertEqual(run.call_count, 1)


if __name__ == "__main__":
    unittest.main()
