"""运行嘉立创 EDA CLI 4.1.128 的本地隔离实验。"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import hashlib
from uuid import uuid4


BUILD = "4.1.128.eafc08c8"
ROOT = Path(__file__).resolve().parents[1] / "测试与实验" / "测试工程"


class Experiment:
    invocation_ms = 15000

    def __init__(self, executable, workdir):
        self.executable = executable
        self.workdir = workdir
        self.log = workdir / "evidence.jsonl"
        self.aliases = {}

    def record(self, **entry):
        if "session" in entry:
            key = entry["session"]
            entry["session"] = self.aliases.setdefault(key, f"lab-{len(self.aliases)+1}")
        with self.log.open("a", encoding="utf-8") as output:
            output.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def cli(self, *args, envelope=True):
        result = subprocess.run(
            [self.executable, *args], cwd=self.workdir, capture_output=True,
            encoding="utf-8", errors="replace", timeout=90, check=False,
        )
        command = " ".join(args[:2]) if args[0] == "session" else args[0]
        self.record(command=command, exit_code=result.returncode)
        if not envelope:
            if result.returncode:
                raise RuntimeError(f"{args[0]} 失败，退出码 {result.returncode}")
            return result.stdout
        payload = json.loads(result.stdout)
        if result.returncode or payload.get("ok") is not True:
            error = payload.get("error", {})
            code = error.get("code")
            state = error.get("cause", {}).get("executionState") if isinstance(error.get("cause"), dict) else None
            self.record(command=command, error_code=code, execution_state=state)
            message = error.get("message", "")
            diagnostics = (
                "Target document did not become ready", "Target document identity mismatch",
                "Unexpected baseline wire", "Wire creation failed", "Wire mismatch",
                "Wire geometry mismatch", "Schematic consistency check failed",
                "Unexpected PCB baseline", "Pad creation failed", "Track creation failed",
                "PCB pad/track mismatch", "PCB track geometry mismatch", "Unknown DRC result",
            )
            detail = next((note for note in diagnostics if isinstance(message, str) and note in message), None)
            self.record(command=command, diagnostic=detail)
            raise RuntimeError(f"{args[0]} 失败，错误码 {code}，诊断 {detail}")
        return payload["value"]

    def list_sessions(self):
        result = self.cli("session", "list")
        if not isinstance(result, list):
            raise RuntimeError("未知的会话列表结构")
        return result

    def invoke(self, session, step, code, arguments=None):
        source = self.workdir / f"{step}.js"
        with source.open("x", encoding="utf-8", newline="\n") as output:
            output.write(code)
        self.record(step=step)
        args = ["invoke", "--session", session, "--code-file", source.as_posix(), "--timeout", str(self.invocation_ms)]
        if arguments is not None:
            args += ["--args", json.dumps(arguments, ensure_ascii=False)]
        return self.cli(*args)


def create_fixture(workdir):
    # 仅根据公开 eprj3 索引结构生成合成空工程。
    name = f"Lab-{uuid4().hex[:10]}"
    project_dir = workdir / name
    project_dir.mkdir()
    uuid = uuid4().hex
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    index = {
        "name": name, "owner_uuid": uuid, "creator_uuid": uuid, "modifier_uuid": uuid,
        "created_at": now, "updated_at": now, "content": "", "archive": False,
        "ticket": 1, "g_ticket": 1, "pcb_count": 0, "cbb_project": 0, "boards": [],
        "branch_uuid": "", "default_sheet": "", "config": "", "thumb": "",
        "block_symbol_attrs_groups": {}, "format": "folder",
        "profile": {
            "boards": {}, "schematics": {}, "sheets": {}, "pcbs": {},
            "panels": {}, "blockSymbols": {},
            "owner": {"uuid": uuid, "username": "", "nickname": ""},
        },
    }
    fixture = project_dir / f"{name}.eprj3"
    with fixture.open("x", encoding="utf-8") as output:
        json.dump(index, output, ensure_ascii=False, indent=2)
    return fixture


def verify_session(lab, fixture, session, baseline):
    current = lab.list_sessions()
    previous = {item["sessionId"]: item for item in baseline}
    matching = [item for item in current if item["sessionId"] == session]
    others = {item["sessionId"]: item for item in current if item["sessionId"] != session}
    if previous != others or session in previous or len(matching) != 1:
        raise RuntimeError("会话身份或其他会话状态发生变化")
    item = matching[0]
    if (item["status"] != "alive" or item["origin"] != "cli" or not item["headless"]
            or not item.get("path") or Path(item["path"]).resolve() != fixture):
        raise RuntimeError("无法证明本实验工程与隐藏会话相匹配")
    lab.record(event="session_verified", session=session, fixture=fixture.name)


def open_fixture(lab, fixture, baseline):
    opened = lab.cli("open", "--path", fixture.as_posix(), "--headless", "true")
    session = opened["sessionId"]
    if opened.get("headless") is not True or Path(opened["path"]).resolve() != fixture:
        raise RuntimeError("打开返回的工程或窗口模式与实验目标不一致")
    lab.record(event="session_opened", session=session, fixture=fixture.name)
    verify_session(lab, fixture, session, baseline)
    return session


def close_fixture(lab, fixture, session, baseline):
    verify_session(lab, fixture, session, baseline)
    closed = lab.cli("session", "close", "--session", session, "--destroy", "true")
    if closed.get("sessionId") != session or closed.get("status") != "closed":
        raise RuntimeError("回收未确认")
    final = lab.list_sessions()
    status = {item["sessionId"]: item for item in final}
    current = status.pop(session, None)
    if status != {item["sessionId"]: item for item in baseline} or (
        current is not None and current.get("status") != "closed"
    ):
        raise RuntimeError("回收后会话清单不符合预期")
    lab.record(event="session_closed", session=session, other_sessions_unchanged=True)


PROJECT_INFO = """
const p = await eda.dmt_Project.getCurrentProjectInfo();
if (p == null) return {ready:false, pending:"project"};
if (!p.uuid || p.friendlyName !== __CLI__.args.name) return {ready:false};
const s = await eda.dmt_Schematic.getAllSchematicsInfo();
const b = await eda.dmt_Pcb.getAllPcbsInfo();
if (!Array.isArray(s) || !Array.isArray(b) || s.length > 1 || b.length > 1 ||
    (b.length && b[0]?.parentProjectUuid !== p.uuid) ||
    (s.length && (s[0]?.parentProjectUuid !== p.uuid || !s[0].uuid ||
        !Array.isArray(s[0].page) || s[0].page.length > 1 ||
        (s[0].page.length && s[0].page[0]?.parentSchematicUuid !== s[0].uuid)))) {
    return {ready:false};
}
if (!s.length || !b.length || !s[0].page.length) return {ready:false, pending:"documents"};
return {ready:true, project:p.uuid, sch:s[0].page[0].uuid, pcb:b[0].uuid};
"""

FOCUS_DOCUMENT = """
const expected = __CLI__.args;
const tab = await eda.dmt_EditorControl.openDocument(expected.document);
if (!tab || !(await eda.dmt_EditorControl.waitForDocumentReady(tab, 6000))) {
    throw new Error('Target document did not become ready');
}
const active = await eda.dmt_SelectControl.getCurrentDocumentInfo();
if (!active || active.uuid !== expected.document || active.tabId !== tab ||
    active.parentProjectUuid !== expected.project || active.documentType !== expected.type) {
    throw new Error('Target document identity mismatch');
}
"""

SCH_CASE = """
const net = 'LAB_SCH';
const before = await eda.sch_PrimitiveWire.getAll(net);
if (expected.write) {
    if (before.length !== 0) throw new Error('Unexpected baseline wire');
    const created = await eda.sch_PrimitiveWire.create([30, 30, 70, 30], net);
    if (!created?.getState_PrimitiveId()) throw new Error('Wire creation failed');
    const consistent = await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 5000});
    if (!consistent.ok) throw new Error('Schematic consistency check failed');
}
const wires = await eda.sch_PrimitiveWire.getAll(net);
if (wires.length !== 1 || wires[0].getState_Net() !== net) throw new Error('Wire mismatch');
const points = wires[0].getState_Line().flat();
const geometry = JSON.stringify(points);
if (geometry !== '[30,30,70,30]' && geometry !== '[70,30,30,30]') {
    throw new Error('Wire geometry mismatch: ' + geometry);
}
const saved = expected.save ? await eda.sch_Document.save() : null;
return {saved, objects: {id: wires[0].getState_PrimitiveId(), net, line: [30, 30, 70, 30]},
        type: active.documentType};
"""

PCB_CASE = """
const net = 'LAB_PCB';
if (expected.write) {
    if ((await eda.pcb_PrimitivePad.getAll()).length ||
        (await eda.pcb_PrimitiveLine.getAll()).length) throw new Error('Unexpected PCB baseline');
    for (const [number, x] of [['1', 100], ['2', 300]]) {
        const pad = await eda.pcb_PrimitivePad.create(
            1, number, x, 100, 0, ['ELLIPSE', 60, 60], net, null
        );
        if (!pad?.getState_PrimitiveId()) throw new Error('Pad creation failed');
    }
    const trace = await eda.pcb_PrimitiveLine.create(net, 1, 100, 100, 300, 100, 10);
    if (!trace?.getState_PrimitiveId()) throw new Error('Track creation failed');
}
const pads = (await eda.pcb_PrimitivePad.getAll(1, net)).map(pad => ({
    id: pad.getState_PrimitiveId(), number: pad.getState_PadNumber(),
    x: pad.getState_X(), y: pad.getState_Y(), layer: pad.getState_Layer(),
    net: pad.getState_Net()
})).sort((a, b) => a.x - b.x);
const lines = await eda.pcb_PrimitiveLine.getAll(net, 1);
if (pads.length !== 2 || lines.length !== 1 ||
    pads.some((pad, i) => pad.x !== 100 + i * 200 || pad.y !== 100 || pad.net !== net ||
        pad.number !== String(i + 1) || pad.layer !== 1)) throw new Error('PCB pad/track mismatch');
const l = lines[0];
const x = [l.getState_StartX(), l.getState_EndX()].sort((a, b) => a - b);
if (x[0] !== 100 || x[1] !== 300 || l.getState_StartY() !== 100 || l.getState_EndY() !== 100 ||
    l.getState_Net() !== net || l.getState_Layer() !== 1 || l.getState_LineWidth() !== 10) {
    throw new Error('PCB track geometry mismatch');
}
let drc = null;
const saved = expected.save ? await eda.pcb_Document.save() : null;
if (expected.write) {
    const passed = await eda.pcb_Drc.check(true, false, false);
    const groups = await eda.pcb_Drc.check(true, false, true);
    if (typeof passed !== 'boolean' || !Array.isArray(groups)) throw new Error('Unknown DRC result');
    drc = {passed, groups};
}
return {saved, objects: {pads, track: {id: l.getState_PrimitiveId(), x, y: 100, width: 10, net}},
        type: active.documentType, drc};
"""


def read_project(lab, fixture, session, baseline, stage):
    # 仅文档树尚为空时轮询。请求异常、身份冲突、未知结构均立即停止。
    delays = (1, 1, 1, 1, 2, 4, 8)
    waited = []
    for attempt in range(len(delays) + 1):
        verify_session(lab, fixture, session, baseline)
        result = lab.invoke(session, f"{stage}-project-{attempt}", PROJECT_INFO, {"name": fixture.stem})
        if isinstance(result, dict) and result.get("ready") is True:
            ids = [result.get(k) for k in ("project", "sch", "pcb")]
            if not all(isinstance(k, str) and k.strip() for k in ids) or len(set(ids)) != 3:
                raise RuntimeError("工程或文档标识缺失或重复")
            lab.record(step=stage, project=result, waited=waited)
            return result
        if not (isinstance(result, dict) and result.get("ready") is False and
                set(result) == {"ready", "pending"} and result["pending"] in ("project", "documents")):
            raise RuntimeError("工程身份、文档结构或回读结果不符合预期")
        waited.append(result["pending"])
        if attempt < len(delays):
            time.sleep(delays[attempt])
    lab.record(event="hold", stage=stage, waited=waited)
    raise RuntimeError("文档树仍未就绪，保留现场，禁止重放写操作")


def run_document(lab, fixture, session, baseline, state, kind, *, write, save=None):
    verify_session(lab, fixture, session, baseline)
    step = ("write-" if write else "recover-" if save else "reopen-") + kind
    source = FOCUS_DOCUMENT + (SCH_CASE if kind == "sch" else PCB_CASE)
    result = lab.invoke(session, step, source, {
        "project": state["project"], "document": state[kind], "type": 1 if kind == "sch" else 3, "write": write, "save": write if save is None else save,
    })
    lab.record(step=step, result=result)
    if (write or save) and result["saved"] is not True:
        raise RuntimeError(f"{kind} 保存链路未确认")
    return result


def disk_state(lab, fixture, *, expect_content=True):
    files = [fixture, *sorted(fixture.parent.rglob("*.esch2")), *sorted(fixture.parent.rglob("*.epcb2"))]
    if len(files) != 3:
        raise RuntimeError("未发现唯一的原理图源文件及 PCB 源文件")
    state = {}
    for path in files:
        contents = path.read_bytes()
        marker = {".esch2": b"LAB_SCH", ".epcb2": b"LAB_PCB"}.get(path.suffix)
        if marker is not None and (marker in contents) != expect_content:
            raise RuntimeError(f"{path.name} 的实验对象落盘状态不符")
        state[path.relative_to(fixture.parent).as_posix()] = hashlib.sha256(contents).hexdigest()
    lab.record(event="disk_sha256", files=state)
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", default="lceda-pro")
    args = parser.parse_args()
    executable = shutil.which(args.cli)
    if executable is None:
        print("找不到 lceda-pro", file=sys.stderr)
        return 1

    if ROOT.resolve() != ROOT or not ROOT.is_dir():
        print(f"实验根目录不存在或不是预期的本地目录 {ROOT}", file=sys.stderr)
        return 1
    workdir = Path(tempfile.mkdtemp(prefix="eda-isolated-" + datetime.now().strftime("%Y%m%d-"), dir=ROOT))
    print(f"实验目录 {workdir}", flush=True)
    lab = Experiment(executable, workdir)
    try:
        version = lab.cli("--help", envelope=False)
        if re.search(rf"^JLCEDA Pro {re.escape(BUILD)}\s*$", version, re.M) is None:
            raise RuntimeError(f"未经本脚本验证的构建，预期 {BUILD}")
        mode = lab.cli("mode", "query")["mode"]
        if mode not in {"OFFLINE", "HALF_OFFLINE"}:
            raise RuntimeError(f"本地实验要求离线或半离线模式，实测 {mode}")
        baseline = lab.list_sessions()
        lab.record(existing_session_count=len(baseline))
        print(f"构建 {BUILD}，运行模式 {mode}，会话数 {len(baseline)}")
        fixture = create_fixture(workdir)
        session = open_fixture(lab, fixture, baseline)
        state = read_project(lab, fixture, session, baseline, "initial")
        pristine = disk_state(lab, fixture, expect_content=False)
        results = {}
        for kind in ("sch", "pcb"):
            results[kind] = run_document(lab, fixture, session, baseline, state, kind, write=True)
        before = disk_state(lab, fixture)
        for document in before:
            if document.endswith((".esch2", ".epcb2")) and before[document] == pristine[document]:
                raise RuntimeError(f"{document} 的磁盘摘要未发生预期变化")
        close_fixture(lab, fixture, session, baseline)

        baseline = lab.list_sessions()
        reopened = open_fixture(lab, fixture, baseline)
        reopened_state = read_project(lab, fixture, reopened, baseline, "reopened")
        if reopened == session or reopened_state != state:
            raise RuntimeError("重开后的工程或文档身份与初始状态不一致")
        for kind in ("sch", "pcb"):
            result = run_document(lab, fixture, reopened, baseline, state, kind, write=False)
            if result["objects"] != results[kind]["objects"]:
                raise RuntimeError(f"{kind} 重开回读与保存前不一致")
        after = disk_state(lab, fixture)
        if before != after:
            raise RuntimeError("只读重开后源文件摘要改变")
        close_fixture(lab, fixture, reopened, baseline)
        drc = results["pcb"]["drc"]
        if drc["passed"] is not True or drc["groups"] != []:
            raise RuntimeError("PCB DRC 未通过，原始结果见实验日志")
        print("原理图及 PCB 关闭重开后回读一致，PCB 严格 DRC 通过且违规分组为空")

    except subprocess.TimeoutExpired:
        lab.record(event="timeout", execution_state="unknown")
        print("实验超时，执行状态未知，保留现场。核验会话前禁止重发。", file=sys.stderr)
        return 1
    except (KeyError, ValueError, OSError, RuntimeError) as exc:
        print(f"实验中止。{exc}。证据 {lab.log}", file=sys.stderr)
        return 1
    print(f"实验完成。证据 {lab.log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
