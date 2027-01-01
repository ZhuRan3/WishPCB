"""受管请求离线回归。只生成合成快照，不读产品或 EDA。"""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "自动化脚本"))
import tool_request as gate


def batch(n=2):
    target = dict(project="SIM-P", baseline="Rev1", document="PCB", batch="B1", unit="mm")
    rows = [dict(key="LED1", x="10"), dict(key="LED2", x="20")]
    return dict(task="SIM-1", purpose="只读比对", tool="batch.compare", target=target,
                inputs=dict(plan=dict(target, objects=rows),
                            observed=dict(target, objects=deepcopy(rows[:n]), complete=True, in_flight=False)))


def nets():
    target = dict(project="SIM-P", baseline="Rev1", scope="loop")
    inputs = {role: dict(target, role=role, complete=True, in_flight=False,
                         nets={"V":[["J1","1"],["R1","1"]], "GND":[["R1","2"],["J1","2"]]})
              for role in ("intent", "schematic", "pcb")}
    inputs["intent"]["fixed_names"] = ["GND"]
    return dict(task="SIM-2", purpose="核对连接", tool="nets.compare", target=target, inputs=inputs)


class Gate(unittest.TestCase):
    def test_batch(self):
        for count, state in [(1, "partial"), (2, "matched")]:
            data = batch(count)
            before = deepcopy(data)
            result = gate.execute(data, gate.prepare(data))
            self.assertEqual(result["status"], state)
            self.assertEqual(before, data)
            self.assertFalse(result["write_authorized"] or result["stage_approved"])
            self.assertEqual(result["result_digest"], gate.digest(result["detail"]))
        data["inputs"]["observed"]["objects"][0]["x"] = "30"
        self.assertEqual(gate.execute(data, gate.prepare(data))["status"], "blocked")

    def test_nets(self):
        data = nets()
        self.assertEqual(gate.execute(data, gate.prepare(data))["status"], "matched")
        data["inputs"]["pcb"]["nets"]["GND"][0][1] = "3"
        self.assertEqual(gate.execute(data, gate.prepare(data))["status"], "blocked")

    def test_caller_cannot_expand(self):
        data = batch()
        request = gate.prepare(data)
        with patch.object(gate.reconcile_batch, "compare") as compare:
            for change in ({"path":"other"}, {"tool":"eda.discover"}, {"write_authorized":True},
                           {"task":"SIM-2"}, {"event":"H01"}, {"context":"old"}, {"command":"other"}):
                with self.assertRaises(gate.Rejected):
                    gate.execute(data, dict(request, **change))
            compare.assert_not_called()

    def test_target_and_role(self):
        for field, value in [("project","OTHER"), ("scope","OTHER"), ("baseline","Rev2"),
                             ("in_flight",True), ("complete",1), ("role","schematic")]:
            data = nets()
            data["inputs"]["pcb"][field] = value
            with self.assertRaises(gate.Rejected):
                gate.prepare(data)
        with self.assertRaises(gate.Rejected):
            gate.prepare(dict(batch(), tool="rules.lookup"))

    def test_uninterpreted_snapshot_fields(self):
        for make in (batch, nets):
            for role in make()["inputs"]:
                for key, value in (("status", "blocked"), ("execution_state", "UNKNOWN_OR_STILL_RUNNING"),
                                   ("write_authorized", True), ("stage_approved", True)):
                    data = make()
                    data["inputs"][role][key] = value
                    with self.subTest(role=role, key=key), self.assertRaisesRegex(gate.Rejected, "快照字段"):
                        gate.prepare(data)

    def test_standalone_contract(self):
        for make, compare, roles in (
                (batch, gate.reconcile_batch.compare, ("plan", "observed")),
                (nets, gate.check_nets.compare, ("intent", "schematic", "pcb"))):
            inputs = make()["inputs"]
            compare(*(inputs[key] for key in roles))
            for role in roles:
                for field, value in (("status", "blocked"), ("execution_state", "UNKNOWN_OR_STILL_RUNNING"),
                                     ("write_authorized", True), ("stage_approved", True)):
                    altered = deepcopy(inputs)
                    altered[role][field] = value
                    with self.subTest(role=role, field=field), self.assertRaisesRegex(ValueError, "快照字段"):
                        compare(*(altered[key] for key in roles))
        data = nets()["inputs"]
        data["pcb"]["fixed_names"] = ["GND"]
        with self.assertRaisesRegex(ValueError, "快照字段"):
            gate.check_nets.compare(data["intent"], data["schematic"], data["pcb"])

    def test_stale_snapshot(self):
        data = batch(1)
        req = gate.prepare(data)
        data["inputs"]["observed"]["objects"].clear()
        with self.assertRaises(gate.Rejected):
            gate.execute(data, req)

    def test_sources_changed(self):
        data = batch()
        registry = gate.discover("H06", ("cli", "verify"))
        changed = deepcopy(registry)
        changed["tools"]["batch.compare"]["files"]["extra"] = "changed"
        req = gate.prepare(data)
        with patch.object(gate, "discover", side_effect=[registry, changed]):
            with self.assertRaisesRegex(gate.Rejected, "结果失效"):
                gate.execute(data, req)
        registry["tools"]["batch.compare"]["state"] = "unavailable"
        with patch.object(gate, "discover", return_value=registry), self.assertRaises(gate.Rejected):
            gate.prepare(data)

    def test_gate_dependencies(self):
        for data in (batch(), nets()):
            event, topics = gate.PROFILES[data["tool"]][:2]
            registry = gate.discover(event, topics)
            request = gate.prepare(data)
            def unavailable(r):
                r["tools"]["request.prepare"]["state"] = "unavailable"
            def drift(r):
                files = r["tools"]["request.prepare"]["files"]
                files[next(k for k in files if k.endswith("tool_registry.py"))] = "changed"
            def retired(r):
                r["skills"]["S17"]["status"] = "计划中"
            def missing(r):
                del r["tools"]["request.prepare"]
            for change in (unavailable, drift, retired, missing):
                modified = deepcopy(registry)
                change(modified)
                with self.subTest(tool=data["tool"], change=change.__name__), patch.object(
                        gate, "discover", return_value=modified), self.assertRaises(gate.Rejected):
                    gate.prepare(data)
            modified = deepcopy(registry)
            modified["skills"]["S17"]["sha256"] = "changed"
            with patch.object(gate, "discover", side_effect=[registry, modified]), self.assertRaises(gate.Rejected):
                gate.execute(data, request)

    def test_json(self):
        for raw in ['{"x":1,"x":2}', '{"x":NaN}', '[]']:
            with self.assertRaises(ValueError):
                gate.decode(raw)

    def test_cli(self):
        with TemporaryDirectory() as folder:
            source = Path(folder)/"只读 样例.json"
            source.write_text(json.dumps(batch(1)), encoding="utf8")
            before = source.read_bytes()
            def call(action, raw=""):
                proc = subprocess.run([sys.executable, "-B", "-X", "utf8", gate.__file__, action, source],
                                      input=raw, encoding="utf8", capture_output=True, timeout=20)
                return proc.returncode, json.loads(proc.stdout)
            rc, req = call("prepare")
            self.assertEqual(rc, 0)
            rc, result = call("run", json.dumps(req))
            self.assertEqual((rc, result["detail"]["missing"]), (1, ["LED2"]))
            rc, result = call("run", '{"private":"PRIVATE","private":2}')
            self.assertEqual(rc, 2)
            self.assertNotIn("PRIVATE", str(result))
            self.assertEqual(before, source.read_bytes())


if __name__ == "__main__":
    unittest.main()
