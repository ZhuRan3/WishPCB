"""在全新的本地 folder 工程验证实际库器件、引脚连接和 ECO。"""
import argparse
import hashlib
import json
from math import isclose
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from 器件核验 import verify_pair, verify_sch
from 隔离工程实验 import (
    BUILD, FOCUS_DOCUMENT, ROOT, Experiment, close_fixture, create_fixture,
    open_fixture, read_project, verify_session,
)

DISCOVER = """
const libraryUuid = await eda.lib_LibrariesList.getSystemLibraryUuid();
return await Promise.all(__CLI__.args.codes.map(async code => {
    try {
        const rows = await eda.lib_Device.searchByProperties(
            {supplierId: code}, libraryUuid, undefined, undefined, 5, 1);
        return {code, rows: rows.map(d => ({
            name: d.name, code: d.otherProperty?.['Supplier Part'],
            part: d.otherProperty?.['Manufacturer Part'],
            uuid: d.uuid, libraryUuid: d.libraryUuid || libraryUuid,
            symbol: d.symbol, footprint: d.footprint, value: d.otherProperty?.Value
        }))};
    } catch (e) { return {code, error: {code: e.code, message: e.message}}; }
}));
"""


PARTS = {
    "C21190": ("R1", "0603WAF1001T5E", "R0603", 100, 150, 0),
    "C2286": ("LED1", "KT-0603R", "LED-SMD_L1.6-W0.8-R-RD", 220, 150, 0),
}

IDENTITY = """
const [sch] = await eda.dmt_Schematic.getAllSchematicsInfo();
if (!sch?.name || !sch.page[0]?.name || sch.page[0].uuid !== expected.document)
    throw new Error('Target document identity mismatch');
const identity = {projectId: expected.project, schematicName: sch.name, pageName: sch.page[0].name};
"""

PLACE = IDENTITY + """
const results = [];
for (const part of expected.parts) {
    const geometry = await eda.lib_Symbol.getGeometry(
        part.symbol.uuid, part.symbol.libraryUuid || part.libraryUuid);
    if (!geometry || geometry.pins.length !== 2)
        return {stage: 'template', part, geometry, results};
    const placed = await eda.sch_SourcePrimitiveComponent.add({
        ...identity, name: part.name, libraryUuid: part.libraryUuid,
        designator: part.ref, x: part.x, y: part.y, rotation: part.rotation
    });
    if (!placed.ok) return {stage: 'place', part, placed, results};
    const query = {...identity, primitiveId: placed.value.primitiveId};
    const pins = await eda.sch_SourcePin.getGeometry(query);
    const component = await eda.sch_SourcePrimitiveComponent.get(query);
    results.push({part, placed, pins, component});
    if (!pins.ok || !component.ok || pins.value.length !== 2)
        return {stage: 'read', results};
}
return {stage: 'placed', results};
"""

WIRE = IDENTITY + """
if ((await eda.sch_PrimitiveWire.getAll(expected.net)).length)
    return {error: 'existing net'};
const result = await eda.sch_SourcePrimitiveWire.add({
    ...identity, line: expected.line, net: expected.net
});
if (!result.ok) return result;
const persisted = await eda.sch_SourceDocument.waitForPersistReady({
    projectId: expected.project, timeoutMs: 5000
});
return {result, persisted};
"""

READ_SCH = """
const ready = await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 5000});
if (!ready.ok) return {ready};
return {ready, netlist: JSON.parse(await eda.sch_Netlist.getNetlist('JLCEDA'))};
"""

ECO = """
const components = await eda.pcb_PrimitiveComponent.getAll();
if (components.length) return {error: 'Unexpected PCB baseline'};
return {imported: await eda.pcb_Document.importChanges(undefined, true)};
"""

READ_PCB = """
const components = [];
for (const component of await eda.pcb_PrimitiveComponent.getAll()) {
    const id = component.getState_PrimitiveId();
    const pads = (await component.getAllPins()).map(pad => ({
        owner: pad.getState_ParentComponentPrimitiveId(), number: pad.getState_PadNumber(),
        x: pad.getState_X(), y: pad.getState_Y(), net: pad.getState_Net()
    })).sort((a, b) => a.number.localeCompare(b.number));
    components.push({
        id, ref: component.getState_Designator(), footprint: component.getState_Footprint(),
        code: component.getState_SupplierId(), pads
    });
}
return {components: components.sort((a,b) => a.ref.localeCompare(b.ref)),
        netlist: JSON.parse(await eda.pcb_Net.getNetlist('JLCEDA'))};
"""


READ_ROUTE = """
const readTracks = async () => (await eda.pcb_PrimitiveLine.getAll('LAB_LED', 1)).map(line => ({
    id: line.getState_PrimitiveId(), width: line.getState_LineWidth(), net: line.getState_Net(),
    layer: line.getState_Layer(),
    start: [line.getState_StartX(), line.getState_StartY()],
    end: [line.getState_EndX(), line.getState_EndY()]
}));
const readOutlines = async () => (await eda.pcb_PrimitivePolyline.getAll())
    .filter(line => line.getState_Layer() === 11).map(line => ({
        id: line.getState_PrimitiveId(), polygon: line.getState_Polygon().getSource()
    }));
"""
ROUTE = READ_ROUTE + """
if ((await readTracks()).length || (await readOutlines()).length)
    return {error: 'unexpected geometry before routing'};
const [a,b] = expected.pads;
const outline = eda.pcb_MathPolygon.createPolygon(
    ['R', expected.box[0], expected.box[1], expected.box[2], expected.box[3], 0, 0]);
const board = await eda.pcb_PrimitivePolyline.create('', 11, outline, 1, false);
if (!board?.getState_PrimitiveId()) return {error: 'board outline creation failed'};
const line = await eda.pcb_PrimitiveLine.create('LAB_LED', 1, a.x, a.y, b.x, b.y, 10);
if (!line?.getState_PrimitiveId()) return {error: 'track creation failed'};
const saved = await eda.pcb_Document.save();
return {saved, tracks: await readTracks(), outlines: await readOutlines()};
"""
VERIFY_ROUTE = READ_ROUTE + """
return {tracks: await readTracks(), outlines: await readOutlines()};
"""
PCB_DRC = """
return {passed: await eda.pcb_Drc.check(true, false, false),
        groups: await eda.pcb_Drc.check(true, false, true)};
"""


def invoke_document(lab, fixture, session, baseline, state, kind, step, code, **args):
    verify_session(lab, fixture, session, baseline)
    result = lab.invoke(session, step, FOCUS_DOCUMENT + code, {
        "project": state["project"], "document": state[kind],
        "type": 1 if kind == "sch" else 3, **args,
    })
    lab.record(step=step, result=result)
    return result


def write_json(path, data):
    with path.open("x", encoding="utf-8") as target:
        json.dump(data, target, ensure_ascii=False, indent=2)


def source_hashes(fixture):
    paths = [fixture, *fixture.parent.rglob("*.esch2"), *fixture.parent.rglob("*.epcb2")]
    if len(paths) != 3:
        raise RuntimeError("未发现唯一一套原理图与 PCB 源文件")
    return {p.relative_to(fixture.parent).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in paths}

def run_case(lab, fixture, session, baseline, state, discovery):
    def call(kind, step, code, **args):
        return invoke_document(lab, fixture, session, baseline, state, kind, step, code, **args)

    parts = []
    for entry in discovery:
        code = entry["code"]
        if code not in PARTS:
            continue
        ref, part, footprint, x, y, rotation = PARTS[code]
        valid = [
            row for row in entry.get("rows", [])
            if row.get("code") == code and row.get("part") == part
            and row.get("symbol", {}).get("uuid") and row.get("footprint", {}).get("uuid")
            and row["footprint"]["name"] == footprint
        ]
        if len(valid) != 1:
            raise RuntimeError(f"{code} 的型号、符号或封装未得到唯一匹配")
        parts.append({**valid[0], "ref": ref, "x": x, "y": y, "rotation": rotation})
    if len(parts) != len(PARTS):
        raise RuntimeError("未获得全部试验器件")
    placed = call("sch", "place", PLACE, parts=parts)
    if placed["stage"] != "placed":
        raise RuntimeError(f"器件放置停在 {placed['stage']}，查 evidence.jsonl")
    by_ref = {item["part"]["ref"]: item["pins"]["value"] for item in placed["results"]}
    r = next(pin for pin in by_ref["R1"] if pin["side"] == "right")
    led = next(pin for pin in by_ref["LED1"] if pin["side"] == "left")
    if r["x"] >= led["x"]:
        raise RuntimeError("相向引脚之间无走线空间")
    line = [r["x"], r["y"], led["x"], led["y"]]
    if r["y"] != led["y"]:
        middle = (r["x"] + led["x"]) / 2
        line = [r["x"], r["y"], middle, r["y"], middle, led["y"], led["x"], led["y"]]
    result = call("sch", "wire", WIRE, net="LAB_LED", line=line)
    if not result.get("result", {}).get("ok") or not result["persisted"]["ok"]:
        raise RuntimeError("连线写入或落盘未确认")
    target = {"R1": r["pinNumber"], "LED1": led["pinNumber"]}
    write_json(lab.workdir / "endpoints.json", {"LAB_LED": target})
    sch = call("sch", "read-sch", READ_SCH)
    write_json(lab.workdir / "sch-netlist.json", sch["netlist"])
    verify_sch(sch["netlist"])
    if call("pcb", "eco", ECO).get("imported") is not True:
        raise RuntimeError("ECO 未报告成功")
    pcb = call("pcb", "read-pcb", READ_PCB)
    write_json(lab.workdir / "pcb-netlist.json", pcb["netlist"])
    verify_pair(sch["netlist"], pcb)
    all_pads = [pad for component in pcb["components"] for pad in component["pads"]]
    pads = sorted((pad for pad in all_pads if pad["net"] == "LAB_LED"), key=lambda pad: pad["x"])
    points = sorted((pad["x"], pad["y"]) for pad in pads)
    left = min(pad["x"] for pad in all_pads) - 100
    top = max(pad["y"] for pad in all_pads) + 100
    width = max(pad["x"] for pad in all_pads) + 100 - left
    height = top - min(pad["y"] for pad in all_pads) + 100
    route = call("pcb", "route", ROUTE, pads=pads, box=[left, top, width, height])
    if route.get("saved") is not True or len(route["tracks"]) != 1 or len(route["outlines"]) != 1:
        raise RuntimeError(f"未获得单条已保存走线及闭合板框，{route}")
    shape, x, y, w, h, angle, radius = route["outlines"][0]["polygon"]
    if (shape != "R" or angle or radius or
            not all(x < p["x"] < x+w and y-h < p["y"] < y for p in all_pads)):
        raise RuntimeError("板框方向或焊盘中心包含关系异常")
    track = route["tracks"][0]
    ends = sorted((tuple(track["start"]), tuple(track["end"])))
    aligned = len(ends) == len(points) == 2 and all(
        len(end) == 2 and all(isclose(x, y, rel_tol=0, abs_tol=1e-8) for x, y in zip(end, point))
        for end, point in zip(ends, points))
    if not aligned or track["net"] != "LAB_LED" or track["layer"] != 1 or track["width"] != 10:
        raise RuntimeError("走线端点、网络、层或线宽有差异")
    drc = call("pcb", "drc", PCB_DRC)
    write_json(lab.workdir / "pcb-drc.json", drc)
    return sch, pcb, {"tracks": route["tracks"], "outlines": route["outlines"]}, drc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", default="lceda-pro")
    parser.add_argument("--exports", action="store_true", help="重开验证后尝试本地导出")
    args = parser.parse_args()
    executable = shutil.which(args.cli)
    if executable is None or ROOT.resolve() != ROOT or not ROOT.is_dir():
        parser.error("找不到 CLI 或隔离实验根目录")
    workdir = Path(tempfile.mkdtemp(prefix="eda-components-", dir=ROOT))
    print(workdir, flush=True)
    lab = Experiment(executable, workdir)
    if not re.search(rf"(?m)^JLCEDA Pro {re.escape(BUILD)}\s*$", lab.cli("--help", envelope=False)):
        raise RuntimeError(f"预期构建 {BUILD}")
    if lab.cli("mode", "query")["mode"] not in {"OFFLINE", "HALF_OFFLINE"}:
        raise RuntimeError("预期本地模式")
    baseline = lab.list_sessions()
    fixture = create_fixture(workdir)
    session = None
    try:
        session = open_fixture(lab, fixture, baseline)
        state = read_project(lab, fixture, session, baseline, "initial")
        initial_hashes = source_hashes(fixture)
        verify_session(lab, fixture, session, baseline)
        result = lab.invoke(session, "discover-parts", DISCOVER, {
            "codes": ["C21190", "C2286", "C318884", "C8423"],
        })
        lab.record(step="discover-parts", results=result)
        sch, pcb, route, drc = run_case(lab, fixture, session, baseline, state, result)
        saved_hashes = source_hashes(fixture)
        lab.record(initial_files=initial_hashes, saved_files=saved_hashes)
        if any(saved_hashes.get(path) == digest for path, digest in initial_hashes.items()
               if path.endswith((".esch2", ".epcb2"))):
            raise RuntimeError("实验写入未反映在原理图或 PCB 源文件")
        close_fixture(lab, fixture, session, baseline)
        previous_session = session
        session = None
        baseline = lab.list_sessions()
        session = open_fixture(lab, fixture, baseline)
        recovered = read_project(lab, fixture, session, baseline, "reopened")
        if session == previous_session or recovered != state:
            raise RuntimeError("重开工程身份不一致")
        for kind, source, previous in (("sch", READ_SCH, sch), ("pcb", READ_PCB, pcb)):
            actual = invoke_document(lab, fixture, session, baseline, state, kind, "reopen-" + kind, source)
            if actual["netlist"] != previous["netlist"] or actual.get("components") != previous.get("components"):
                raise RuntimeError(f"{kind} 重开回读不一致")
        actual_route = invoke_document(lab, fixture, session, baseline, state, "pcb", "reopen-route", VERIFY_ROUTE)
        if actual_route != route:
            raise RuntimeError("重开后走线或板框有差异")
        if source_hashes(fixture) != saved_hashes:
            raise RuntimeError("只读重开改变了源文件摘要")
        if args.exports:
            from 隔离导出 import run_exports

            verify_session(lab, fixture, session, baseline)
            exported = run_exports(lab, session, state)
            write_json(workdir / "export-results.json", exported)
            if source_hashes(fixture) != saved_hashes:
                raise RuntimeError("导出后源文件变化")
        close_fixture(lab, fixture, session, baseline)
    except (subprocess.TimeoutExpired, RuntimeError, KeyError, ValueError, OSError) as error:
        print(f"实验中止，证据 {lab.log}。{error}", file=sys.stderr)
        # invoke 失败可代表执行状态未知。保留此会话等待只读核验，避免丢失现场。
        lab.record(event="failure", session_present=session is not None, message=str(error))
        return 1
    if drc["passed"] is not True or drc["groups"] != []:
        print("PCB DRC 未清零，查 pcb-drc.json")
        return 2
    if args.exports:
        if not all(exported.get(k, {}).get("status") == "verified_file"
                   for k in ("bom", "coordinates", "gerber", "netlist")):
            print("导出文件未全部回读，查 export-results.json")
            return 3
        from 单网导出核验 import check_exports
        try:
            geometry = check_exports(workdir / "exports", exported)
        except (ValueError, OSError, KeyError) as error:
            lab.record(event="export_rejected", diagnostic=str(error))
            print(f"候选文件内容未通过：{error}")
            return 3
        lab.record(event="export_checked", geometry=geometry)
        if exported.get("erc", {}).get("strict_pass") is not True:
            print("ERC 未清零，查 export-results.json")
            return 4
    print(f"器件、网络、ECO 与重开回读一致。证据 {lab.log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
