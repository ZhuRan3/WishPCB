"""S07/S13 双器件历史样例的只读副本验证。禁止传入产品工程。"""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

from live_session import SessionReader, index_sessions, select
from 隔离工程实验 import (ROOT, BUILD, Experiment, FOCUS_DOCUMENT, open_fixture,
                          close_fixture, verify_session, read_project)
from reconcile_batch import load, require, unique, label
from tool_request import digest, prepare, execute
from 器件核验 import snapshot

# 文档切换仅发生于本次新建的隐藏副本会话。
READ = {
    "sch": """
const ready = await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 5000});
if (!ready.ok) return {consistent:false};
const raw = await eda.sch_Netlist.getNetlist('JLCEDA');
""",
    "pcb": "const raw = await eda.pcb_Net.getNetlist('JLCEDA');\n",
}
AFTER = """
const after = await eda.dmt_SelectControl.getCurrentDocumentInfo();
return {consistent:!!after && after.uuid === expected.document && after.tabId === tab &&
    after.parentProjectUuid === expected.project && after.documentType === expected.type, raw};
"""


def files(folder):
    require(folder.resolve(strict=True) == folder and folder.is_dir(), "目录异常")
    paths = list(folder.rglob("*"))
    require(all(p.resolve(strict=True) == p and not p.is_symlink() for p in paths), "路径重定向")
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in paths if p.is_file()}


def hashes(data):
    from hashlib import sha256
    return {name: sha256(raw).hexdigest() for name, raw in data.items()}


def reference(folder):
    require(folder.resolve(strict=True) == folder, "实验目录异常")
    entries = list(folder.glob("Lab-*/*.eprj3"))
    require(len(entries) == 1, "原件不唯一")
    fixture = entries[0]
    data = files(fixture.parent)
    require(fixture.stem == fixture.parent.name and re.fullmatch("Lab-[a-f0-9]{10}", fixture.stem)
            and load(fixture).get("name") == fixture.stem, "非隔离工程")
    keys = {fixture.name, "pcb/PCB1.epcb2", "sch/Schematic1/P1.esch2"}
    require(keys <= data.keys() <= keys | {"panel/Panel1.epan2", "sch/Schematic1/Schematic1.ecfg"},
            "未确认的工程结构")
    evidence = folder/"evidence.jsonl"
    require(evidence.resolve(strict=True) == evidence, "证据路径异常")
    rows = [json.loads(line, object_pairs_hook=unique) for line in evidence.read_text("utf8").splitlines()]
    states = [r["project"] for r in rows if r.get("step") in ("initial", "reopened")]
    require([r.get("step") for r in rows if r.get("step") in ("initial", "reopened")] == ["initial","reopened"]
            and states[0] == states[1] and states[0]["ready"] is True and
            all(label(states[0][key]) for key in ("project","sch","pcb")) and
            states[0]["sch"] != states[0]["pcb"], "缺少稳定的历史身份")
    expected = [r["saved_files"] for r in rows if "saved_files" in r]
    require(expected == [hashes({k:data[k] for k in keys})], "原始工程与保存证据不符")
    return fixture, data, states[0]


class CheckedLab(Experiment):
    pending = False

    def list_sessions(self):
        rows = super().list_sessions()
        index_sessions(rows)
        return rows

    def invoke(self, *args, **kwargs):
        self.pending = True
        value = super().invoke(*args, **kwargs)
        self.pending = False
        return value


def check_target(lab, path, sid, baseline):
    verify_session(lab, path, sid, baseline)
    current = select(lab.list_sessions(), path)
    require(current["sessionId"] == sid and current["headless"] is True and current["origin"] == "cli",
            "隔离会话归属变化")


def collect(lab, path, baseline, expected, original, *, identify=False):
    sid = open_fixture(lab, path, baseline)
    try:
        state = read_project(lab, path, sid, baseline, "identify" if identify else "initial")
        if identify:
            require(re.fullmatch("[a-f0-9]{64}", state["project"]) and
                    state["project"] != expected["project"] and
                    state == dict(expected, project=state["project"]), "副本身份或文档异常")
            return state
        require(state == expected, "工程或文档与基线不同")
        nets = {}
        for kind, doc_type in (("sch", 1), ("pcb", 3)):
            check_target(lab, path, sid, baseline)
            result = lab.invoke(sid, "inspect-"+kind, FOCUS_DOCUMENT+READ[kind]+AFTER,
                                dict(project=state["project"], document=state[kind], type=doc_type))
            require(result["consistent"] is True, "文档切换或尚未就绪")
            raw = json.loads(result["raw"], object_pairs_hook=unique)
            require(raw["projectId"] == state["project"], "网表父级变化")
            check_target(lab, path, sid, baseline)
            nets[kind] = raw
        require(read_project(lab, path, sid, baseline, "final") == expected, "工程标识漂移")
        require(files(path.parent) == original, "副本内容变化")
        return nets
    finally:
        if lab.pending or files(path.parent) != original:
            lab.record(event="hold", action="manual_review")
        else:
            check_target(lab, path, sid, baseline)
            close_fixture(lab, path, sid, baseline)


def bundle(nets, project, baseline):
    target = dict(project=project, baseline=baseline, scope="R1-LED1")
    intent = dict(target, role="intent", complete=True, in_flight=False, fixed_names=["LAB_LED"],
                  nets={"LAB_LED": [["R1", "2"], ["LED1", "2"]]})
    sch, sch_ids = snapshot(nets["sch"], "schematic")
    pcb, pcb_ids = snapshot(nets["pcb"], "pcb")
    require(sch_ids == pcb_ids, "两侧器件标识不一致")
    for side in (sch, pcb):
        for pins in side["nets"].values():
            pins.sort()
    return dict(task="S13-isolated-readback", purpose="双器件单网端点核验", tool="nets.compare",
                target=target, inputs=dict(intent=intent, schematic=dict(sch, baseline=baseline),
                                          pcb=dict(pcb, baseline=baseline)))


def review(actual, request):
    receipt = execute(actual, request)
    require(receipt["status"] == "matched" and receipt["detail"]["match"] is True and
            receipt["stage_approved"] is False and receipt["write_authorized"] is False,
            "受管核验失败或权限异常")
    return receipt


def run(name):
    require(re.fullmatch(r"eda-components-[a-z0-9_-]+", name) and ROOT.resolve(strict=True) == ROOT,
            "仅支持测试工程下的器件实验目录名")
    fixture, original, expected = reference(ROOT/name)
    exe = shutil.which("lceda-pro")
    require(exe, "未安装 CLI")
    reader = SessionReader(exe)
    require(reader.verify_build() == BUILD, "版本未核实")
    mode = reader._query("mode", "query")[0]["mode"]
    require(mode in ("HALF_OFFLINE","OFFLINE"), "仅本地模式")
    before = reader.sessions()
    require(all(item["status"] == "closed" for item in before), "已有活动窗口，停止本轮隔离实验")
    work = Path(tempfile.mkdtemp(prefix="eda-readback-", dir=ROOT))
    lab = CheckedLab(exe, work)
    dest = work / fixture.stem
    for rel, content in original.items():
        out = dest / rel
        out.parent.mkdir(exist_ok=True, parents=True)
        with out.open("xb") as f:
            f.write(content)
    require(files(dest) == original and index_sessions(reader.sessions()) == index_sessions(before),
            "副本或会话基线变化")
    lab.record(build=BUILD, mode=mode, source_hashes=hashes(original))
    identity = collect(lab, dest/fixture.name, before, expected, original, identify=True)
    baseline = digest(hashes(original))
    reference_nets = {}
    for side in ("sch", "pcb"):
        ref = fixture.parent.parent / (side+"-netlist.json")
        require(ref.resolve(strict=True) == ref, "网表路径异常")
        source = load(ref)
        require(source["projectId"] == expected["project"], "历史网表工程不符")
        reference_nets[side] = dict(source, projectId=identity["project"])
    request = prepare(bundle(reference_nets, identity["project"], baseline))
    before = reader.sessions()
    require(all(item["status"] == "closed" for item in before) and
            files(dest) == files(fixture.parent) == original, "重开前环境变化")
    nets = collect(lab, dest/fixture.name, before, identity, original)
    require(files(dest) == files(fixture.parent) == original, "副本或原件发生变化")
    require(nets == reference_nets, "现场网表与历史不符")
    receipt = review(bundle(nets, identity["project"], baseline), request)
    lab.record(event="nets.compare", receipt=receipt)
    result = dict(build=BUILD, mode=mode, source_files=len(original), netlists=2,
                  devices=len(nets["sch"]["components"]), comparison=receipt["status"],
                 session_closed=True, original_and_copy_unchanged=True,
                  unsaved="unknown", write_authorized=False, stage_approved=False)
    lab.record(event="verified", summary=result, evidence=digest(nets))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", help="本机既有双器件实验目录名，不接受工程路径")
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.sample)))
    except Exception as exc:
        print(json.dumps(dict(status="unverified", kind=type(exc).__name__,
                              reason="核对实验日志和当前会话，禁止盲重放", write_authorized=False),
                         ensure_ascii=False))
        sys.exit(2)
