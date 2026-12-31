"""模拟隔离回读的身份及异常边界，禁止访问实际 EDA。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import Mock, patch
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "嘉立创EDA-CLI"))
import live_readback as live


class Read(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve()/"sample.eprj3"
        self.path.touch()
        self.state = dict(project="p", sch="s", pcb="b", ready=True)
        self.lab = Mock(pending=False)
        self.target = dict(sessionId="lab", origin="cli", status="alive",
                           path=str(self.path), headless=True)
        self.lab.list_sessions.return_value = [self.target]
        self.lab.invoke.return_value = dict(consistent=True, raw=json.dumps({"projectId":"p"}))
        for name, result in [("open_fixture","lab"), ("read_project",self.state), ("close_fixture",None)]:
            mock = patch.object(live,name,return_value=result)
            setattr(self,name,mock.start())
            self.addCleanup(mock.stop)

    def collect(self):
        return live.collect(self.lab, self.path, [], self.state, {"sample.eprj3":b""})

    def test_copy_identity(self):
        copy = dict(self.state, project="a"*64)
        self.read_project.return_value = copy
        self.assertEqual(live.collect(self.lab, self.path, [], self.state,
                                      {"sample.eprj3":b""}, identify=True), copy)
        self.assertEqual(self.read_project.call_args.args[-1], "identify")
        self.lab.invoke.assert_not_called()
        for bad in (self.state, dict(copy, sch="other"), dict(copy, project="")):
            self.read_project.return_value = bad
            with self.assertRaises(ValueError):
                live.collect(self.lab, self.path, [], self.state, {"sample.eprj3":b""}, identify=True)

    def test_managed_review(self):
        from 器件核验 import EXPECTED
        parts = {}
        for ref, (supplier, manufacturer, footprint) in EXPECTED.items():
            props = {"Designator":ref, "Unique ID":ref, "Supplier Part":supplier,
                     "Manufacturer Part":manufacturer, "FootprintName":footprint, "Value":"1kΩ"}
            pins = {"1":dict(number="1", name="A", net=""),
                    "2":dict(number="2", name="K", net="LAB_LED")}
            parts[ref] = dict(props=props, pinInfoMap=pins)
        raw = dict(projectId="copy", version="2.0.0", components=parts)
        nets = dict(sch=raw, pcb=dict(raw, components=dict(reversed(list(parts.items())))))
        current = live.bundle(nets, "copy", "base")
        request = live.prepare(current)
        receipt = live.review(current, request)
        self.assertFalse(receipt["write_authorized"])
        self.assertFalse(receipt["stage_approved"])
        with self.assertRaises(ValueError):
            live.review(live.bundle(nets, "copy", "other"), request)
        with self.assertRaises(ValueError):
            live.prepare(live.bundle(nets, "other", "base"))
        parts["LED1"]["pinInfoMap"]["2"]["net"] = "wrong"
        wrong = live.bundle(nets, "copy", "base")
        with self.assertRaises(ValueError):
            live.review(wrong, request)
        with self.assertRaises(ValueError):
            live.review(wrong, live.prepare(wrong))

    def test_ok(self):
        self.assertEqual(set(self.collect()), {"sch","pcb"})
        self.assertEqual(self.read_project.call_args_list[0].args[-1], "initial")
        self.assertEqual(self.lab.invoke.call_count, 2)
        self.close_fixture.assert_called_once()

    def test_drift(self):
        self.read_project.side_effect = [self.state, dict(self.state, pcb="wrong")]
        with self.assertRaises(ValueError):
            self.collect()

    def test_wrong_parent(self):
        self.lab.invoke.return_value = dict(consistent=True, raw='{"projectId":"other"}')
        with self.assertRaises(ValueError):
            self.collect()
        self.assertEqual(self.lab.invoke.call_count,1)

    def test_wrong_doc(self):
        self.lab.invoke.return_value = dict(consistent=False)
        with self.assertRaises(ValueError):
            self.collect()

    def test_pending(self):
        def timeout(*args):
            self.lab.pending = True
            raise TimeoutError()
        self.lab.invoke.side_effect = timeout
        with self.assertRaises(TimeoutError):
            self.collect()
        self.close_fixture.assert_not_called()

    def test_user_takeover(self):
        self.target["origin"] = "user"
        with self.assertRaises(RuntimeError):
            self.collect()
        self.lab.invoke.assert_not_called()
        self.close_fixture.assert_not_called()

    def test_changed_copy(self):
        self.path.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.collect()

        self.close_fixture.assert_not_called()

    def test_invalid_sample(self):
        for name in ("../product","eda-components-../project","D:/test","product"):
            with self.assertRaises(ValueError):
                live.run(name)


if __name__ == "__main__":
    unittest.main()
