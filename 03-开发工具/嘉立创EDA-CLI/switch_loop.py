"""S07/S13 仅创建新隔离工程。四网意图独立于实际器件几何，无产品写入入口。"""
from live_readback import CheckedLab, check_target, SessionReader, BUILD, ROOT, require, open_fixture, read_project, close_fixture
from 隔离工程实验 import create_fixture
from 器件实验 import DISCOVER, PLACE, WIRE, READ_SCH, READ_PCB, ECO, source_hashes, invoke_document
from 隔离导出 import CHECK_ERC, FOCUS_DOCUMENT
from tool_request import digest, prepare, execute
from pathlib import Path
import tempfile
import shutil


class LoopLab(CheckedLab):
    # 与本机 invoke 默认值一致，保留外层进程 90 秒保护。
    invocation_ms = 60000


def schema_ok(value):
    counts=value["summary"]
    rules={"COMPANION_MISSING":"warning","REF_UNVERIFIABLE":"info"}
    problems=value["problems"]
    from collections import Counter
    require(isinstance(problems,list) and all(isinstance(p,dict) for p in problems),"原理图诊断不是明细列表")
    codes=counts.get("byCode")
    require(isinstance(codes,dict) and all(type(n) is int and n>0 for n in codes.values()) and
            codes==dict(Counter(p["code"] for p in problems)),"原理图诊断码统计不符")
    for key in ("error","warning","info"):
        require(type(counts[key]) is int and counts[key]>=0 and
                counts[key]==sum(p["severity"]==key for p in problems),"格式结果不完整")
    require(value["ok"] is True and counts["error"]==0 and
            all(p["docType"]=="SCH_PAGE" and p["code"] in rules and
                p["severity"]==rules[p["code"]] for p in problems),"原理图格式未通过")


def check_custom_layers(data, allowed=()):
    """固定四件样例只允许已知活动自定义层及其图元引用。"""
    from tool_request import decode
    import json
    active, used = set(), set()
    in_footprint = False
    for line in data.splitlines():
        head, raw = line.split(b"||", 1)
        h = decode(head.decode())
        if h["type"] == "DOCHEAD":
            in_footprint = decode(raw.removesuffix(b"|").decode())["docType"] == "FOOTPRINT"
            continue
        if not in_footprint or raw in (b"", b"|"):
            continue
        row = decode(raw.removesuffix(b"|").decode())
        if h["type"] == "LAYER" and row.get("layerType") == "CUSTOM":
            require(type(row.get("use")) is bool, "自定义层状态缺失")
            if row["use"]:
                kind, layer = json.loads(h["id"])
                require(kind == "LAYER" and type(layer) is int, "图层编号异常")
                active.add(layer)
        if "layerId" in row and row["layerId"] is not None:
            layer = row["layerId"]
            require(type(layer) is int, "图元层编号异常")
            if 71 <= layer <= 270:
                used.add(layer)
    require(active == used == set(allowed), "封装图层依赖未匹配，禁止 ECO")


def require_empty_pcb(board, project):
    require(isinstance(board, dict) and board.get("components") == [], "PCB 实体非空或回读不完整")
    net = board.get("netlist")
    require(isinstance(net, dict) and net.get("version") == "2.0.0" and
            isinstance(project, str) and project.strip() and net.get("projectId") == project and
            net.get("components") == {}, "PCB 网表非空、身份不符或回读不完整")


def require_clean_erc(result):
    require(isinstance(result, dict) and result.get("status") == "checked" and
            result.get("strict_pass") is True and result.get("violations") == [], "ERC 未通过或回读不完整")


def preflight(lab,path):
    page=path.parent/"sch/Schematic1/P1.esch2"
    require(page.resolve(strict=True)==page,"图页路径")
    before=source_hashes(path)
    value=lab.cli("format","validate","--file",str(page))
    require(Path(value["input"]["path"]).resolve()==page and
            value["input"]["bytes"]==page.stat().st_size and source_hashes(path)==before,"格式检查源变化")
    lab.record(event="preflight",files=before,summary=value["summary"],valid=value["ok"])
    schema_ok(value)
    return before


def placement_timeout(folder):
    import re
    from tool_request import decode
    if not re.fullmatch("eda-loop-[a-z0-9_-]+",folder):
        return False
    log=ROOT/folder/"evidence.jsonl"
    require(log.resolve(strict=True)==log and log.stat().st_size<8000000,"日志路径或大小")
    lines=log.read_text("utf8").splitlines()
    return len(lines)>=4 and decode(lines[-4])=={"step":"place"}


def protected_sessions(base,protected):
    from live_readback import select
    from loop_review import incident
    allowed=set()
    for folder in protected:
        if folder.startswith("eda-attribute-") or placement_timeout(folder):
            import re
            from tool_request import decode
            from live_readback import files, hashes
            require(re.fullmatch("eda-(attribute|loop)-[a-z0-9_-]+",folder),"保护目录")
            log=ROOT/folder/"evidence.jsonl"
            require(log.resolve(strict=True)==log and log.stat().st_size<8000000,"保护路径或大小变化")
            rows=[decode(s) for s in log.read_text("utf8").splitlines()]
            step="place" if folder.startswith("eda-loop-") else "eco"
            require(rows[-4:]==[dict(step=step),dict(command="invoke",exit_code=3),
                    dict(command="invoke",error_code="REQUEST_TIMEOUT",execution_state="UNKNOWN_OR_STILL_RUNNING"),
                    dict(command="invoke",diagnostic=None)],"未决状态不符")
            target,=(ROOT/folder).glob("Lab-*/*.eprj3")
            if step=="place":
                baseline,=[x["baseline"] for x in rows if "baseline" in x]
                require(source_hashes(target)==baseline and not any(x.get("step")=="eco" for x in rows),
                        "未决放件磁盘或步骤变化")
            else:
                require(hashes(files(target.parent))==rows[0]["initial"],"未决工程磁盘变化")
        else:
            evidence=incident(folder)
            require(evidence["stable"] is True and evidence["disk_checked"] is True and
                    evidence["write_authorized"] is False,"未确认保护现场")
            target,=(ROOT/folder).glob("Lab-*/*.eprj3")
        item=select(base,target)
        require(item["headless"] is True and item["origin"]=="cli","保护窗口变化")
        allowed.add(item["sessionId"])
    require(len(allowed)==len(protected) and
            {s["sessionId"] for s in base if s["status"]!="closed"}==allowed,"其他活动窗口或重复指定")
    return allowed


def begin(protected=()):
    cli = shutil.which("lceda-pro")
    require(cli and ROOT.resolve(strict=True) == ROOT, "环境异常")
    reader = SessionReader(cli)
    require(reader.verify_build() == BUILD and reader._query("mode", "query")[0]["mode"]
            in ("OFFLINE", "HALF_OFFLINE"), "仅限同版本本地模式")
    base = reader.sessions()
    allowed=protected_sessions(base,protected)
    require(reader.sessions()==base,"准备期间会话变化")
    lab = LoopLab(cli, Path(tempfile.mkdtemp(prefix="eda-loop-", dir=ROOT)))
    print("新实验目录",lab.workdir.name,flush=True)
    path = create_fixture(lab.workdir)
    sid = open_fixture(lab, path, base)
    state = read_project(lab, path, sid, base, "initial")
    check_target(lab, path, sid, base)
    return lab, path, sid, base, state, allowed

PARTS = {
    "J1": ("C18185649", "2.54-2P ZZDK", "CONN-TH_2P-P2.50_2.54-2P-ZZDK", 460, 195),
    "SW1": ("C49108631", "YZA-036", "SW-SMD_L6.1-W3.7-LS8.0", 340, 200),
    "R1": ("C21190", "0603WAF1001T5E", "R0603", 220, 200),
    "LED1": ("C2286", "KT-0603R", "LED-SMD_L1.6-W0.8-R-RD_KT-0603R", 100, 200),
}
NETS = {"VIN": [["J1","1"],["SW1","1"]], "SW_OUT": [["SW1","2"],["R1","2"]],
        "LED_A": [["R1","1"],["LED1","1"]], "RETURN": [["LED1","2"],["J1","2"]]}
LINES = {"VIN":[440,200,360,200], "SW_OUT":[320,200,240,200], "LED_A":[200,200,120,200],
         "RETURN":[80,200,60,200,60,120,410,120,410,190,440,190]}


def endpoints(ref):
    return {n:net for net, pins in NETS.items() for r,n in pins if r == ref}


def verify(raw, project, role, spec=PARTS):
    require(raw["version"] == "2.0.0" and raw["projectId"] == project, "工程或格式变化")
    ids, nets = {}, {}
    for uid, item in raw["components"].items():
        props = item["props"]
        ref = props["Designator"]
        require(ref in PARTS and ref not in ids and uid and uid == props["Unique ID"], "器件身份")
        ids[ref] = uid
        require((props["Supplier Part"], props["Manufacturer Part"], props["FootprintName"])
                == spec[ref][:3], "物料或封装")
        if ref == "R1":
            require(props["Value"] == "1kΩ", "阻值")
        pins = item["pinInfoMap"]
        require(set(pins) == {"1","2"}, "引脚数")
        for n,pin in pins.items():
            require(pin["number"] == n and pin["net"] == endpoints(ref)[n], "端点 " + ref + "." + n)
            if role == "schematic" and ref == "LED1":
                require(pin["name"] == {"1":"A","2":"K"}[n], "LED 极性")
            nets.setdefault(pin["net"], []).append([ref,n])
    require(ids.keys() == PARTS.keys(), "缺件")
    return ids, nets


def compare(project, baseline, sch, pcb, spec=PARTS):
    target = dict(project=project, baseline=baseline, scope="J1-SW1-R1-LED1")
    def snap(role, nets):
        return dict(target, role=role, nets=nets, complete=True, in_flight=False)
    ids, a = verify(sch, project, "schematic",spec)
    other, b = verify(pcb["netlist"], project, "pcb",spec)
    parts = pcb["components"]
    require(ids == other and sorted(c["ref"] for c in parts) == sorted(PARTS)
            and len({c["id"] for c in parts}) == 4, "ECO 身份")
    for c in parts:
        ref = c["ref"]
        left=sch["components"][ids[ref]]["props"]
        right=pcb["netlist"]["components"][ids[ref]]["props"]
        require(all(isinstance(left.get(k),str) and left[k].strip() and left[k]==right.get(k)
                    for k in ("Device","Footprint")) and c["footprint"].get("uuid")==left["Footprint"],
                "库器件或封装标识变化 " + ref)
        require(c["id"] and c["code"] == spec[ref][0] and c["footprint"]["name"] == spec[ref][2]
                and all(p["owner"] == c["id"] for p in c["pads"])
                and sorted((p["number"],p["net"]) for p in c["pads"]) == sorted(endpoints(ref).items()),
                "实体焊盘 " + ref)
    inputs = dict(intent=dict(snap("intent",NETS), fixed_names=list(NETS)),
                  schematic=snap("schematic",a), pcb=snap("pcb",b))
    data = dict(task="S13-switch-loop", purpose="四网对照", tool="nets.compare", target=target, inputs=inputs)
    receipt = execute(data, prepare(data))
    require(receipt["status"] == "matched" and receipt["write_authorized"] is False
            and receipt["stage_approved"] is False, "未通过")
    return receipt


def pin_positions(results,spec=PARTS):
    coords = {}
    require(len(results)==4, "器件数量")
    for row in results:
        ref = row["part"]["ref"]
        c = row["component"]["value"]
        require(ref == c["designator"] and c["primitiveId"] == row["placed"]["value"]["primitiveId"]
                and c["rotation"] == 0 and c["mirror"] is False
                and c["properties"]["Supplier Part"] == spec[ref][0], "放置身份")
        pins = c["pins"]
        require(len(pins)==2 and {p["pinNumber"] for p in pins}=={"1","2"}, "实体引脚")
        other = row["pins"]["value"]
        def points(items):
            return sorted((p["pinNumber"],p["pinName"],p["x"],p["y"]) for p in items)
        require(other == [] or points(other)==points(pins), "几何不一致")
        for p in pins:
            n = p["pinNumber"]
            if ref == "LED1":
                require(p["pinName"] == {"1":"A","2":"K"}[n], "放置极性")
            coords[ref,n] = [p["x"],p["y"]]
    require(len(coords)==8, "缺少端点")
    return coords


def run(*, control=False, protected=()):
    require(control is True,"本机新建仅限 C2290，禁止重放未决 C2286")
    require(not any(placement_timeout(name) for name in protected),
            "未决放件不能由保护参数绕过。请先只读核验，已同步归档用 route_loop.py")
    parts_spec = dict(PARTS)
    if control:
        parts_spec["LED1"]=("C2290","KT-0603W","LED0603-R-RD_WHITE",100,205)
    lab,path,sid,base,state,allowed = begin(protected)
    lab.record(control=control)
    project = state["project"]
    def call(kind, step, script, **kwargs):
        check_target(lab,path,sid,base)
        return invoke_document(lab,path,sid,base,state,kind,step,script,**kwargs)
    def erc(step):
        check_target(lab,path,sid,base)
        result = lab.invoke(sid,step,FOCUS_DOCUMENT+CHECK_ERC,
                            dict(project=project,document=state["sch"],type=1))
        lab.record(step=step,result=result)
        return result
    initial = source_hashes(path)
    lab.record(baseline=initial, build=BUILD, invocation_ms=lab.invocation_ms)
    rows = lab.invoke(sid,"discover",DISCOVER,dict(codes=[v[0] for v in parts_spec.values()]))
    parts = []
    for ref,(code,name,fp,x,y) in parts_spec.items():
        matches = [r for row in rows if row["code"] == code for r in row["rows"]
                   if r["code"] == code and r["name"] == r["part"] == name
                   and r["footprint"]["name"] == fp and r["symbol"]["uuid"] and r["footprint"]["uuid"]]
        require(len(matches)==1, "库匹配 " + ref)
        parts.append(dict(matches[0],ref=ref,x=x,y=y,rotation=0))
    placement = PLACE.replace("pins.value.length !== 2", "![0,2].includes(pins.value.length)")
    placed = call("sch","place",placement,parts=parts)
    if placed["stage"] != "placed":
        err = placed.get("placed",{}).get("error",{}).get("code","")
        raise ValueError(f"放件阻断 {placed['stage']} {err}，先回读，禁止重复放件")
    coords = pin_positions(placed["results"],parts_spec)
    for name,(a,b) in NETS.items():
        line = LINES[name]
        require(coords[tuple(a)] == line[:2] and coords[tuple(b)] == line[-2:], "几何 " + name)
    for name,line in LINES.items():
        wire = call("sch","wire-"+name,WIRE,net=name,line=line)
        require(wire["result"]["ok"] is True and wire["persisted"]["ok"] is True, "持久化")
    sch = call("sch","read-sch",READ_SCH)["netlist"]
    verify(sch,project,"schematic",parts_spec)
    first = erc("erc")
    require_clean_erc(first)
    checked=preflight(lab,path)
    from live_readback import files, hashes
    from template_profile import verify_links, PAGE
    snapshot=files(path.parent)
    verify_links(snapshot,path.name,state)
    check_custom_layers(snapshot[PAGE])
    empty = call("pcb","initial-pcb",READ_PCB)
    require_empty_pcb(empty, project)
    require(source_hashes(path)==checked and files(path.parent)==snapshot,"导入前源变化")
    print("原理图预检和 ERC 通过，空板同步一次",flush=True)
    require(call("pcb","eco",ECO)["imported"] is True, "ECO")
    pcb = call("pcb","read-pcb",READ_PCB)
    compare(project,digest(initial),sch,pcb,parts_spec)
    require(call("pcb","save","return await eda.pcb_Document.save();") is True, "保存")
    current=files(path.parent)
    verify_links(current,path.name,state)
    saved = hashes(current)
    require(all(saved[k] != v for k,v in initial.items() if k.endswith((".esch2",".epcb2"))), "文件未更新")
    lab.record(initial_files=initial,saved_files=saved)
    check_target(lab,path,sid,base)
    close_fixture(lab,path,sid,base)
    old = sid
    base = lab.list_sessions()
    require({r["sessionId"] for r in base if r["status"]!="closed"}==allowed, "会话变化")
    sid = open_fixture(lab,path,base)
    require(old != sid and read_project(lab,path,sid,base,"reopened") == state, "重开身份")
    actual = call("sch","reopen-sch",READ_SCH)["netlist"]
    second = erc("reopen-erc")
    require_clean_erc(second)
    board = call("pcb","reopen-pcb",READ_PCB)
    require(actual == sch and board == pcb and hashes(files(path.parent))==saved, "重开差异")
    receipt = compare(project,digest(saved),actual,board,parts_spec)
    check_target(lab,path,sid,base)
    close_fixture(lab,path,sid,base)
    require(hashes(files(path.parent))==saved, "回收后变化")
    lab.record(receipt=receipt,erc_clean=first["strict_pass"] and second["strict_pass"])
    print("4 nets matched; ERC counts",len(first["violations"]),len(second["violations"]))
    if control:
        from route_loop import source, validate_pcb
        src,raw,*_=source(lab.workdir.name)
        require(src==path,"复核目标变化")
        reader=SessionReader(lab.executable)
        require(reader.verify_build()==BUILD,"构建变化")
        report=validate_pcb(lambda *args:reader._query(*args)[0],path,hashes(raw))
        print("PCB 严格格式",report["summary"],report["fields"])
        if not report["ok"]:
            print("同步与重开已验证，格式阻断。勿重新导入，勿投板。")
            return 2
    return 0


if __name__ == "__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--control",action="store_true",help="使用已查库 C2290 隔离对照")
    parser.add_argument("--protect",action="append",default=[],help="只保护已核验的后台未决实验目录名，可重复")
    args=parser.parse_args()
    if not args.control:
        parser.error("未决 C2286 禁止重放。仅可用 --control 新建 C2290 测试工程")
    raise SystemExit(run(control=True,protected=args.protect))
