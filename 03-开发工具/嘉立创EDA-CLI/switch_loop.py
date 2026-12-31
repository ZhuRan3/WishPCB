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


def begin():
    cli = shutil.which("lceda-pro")
    require(cli and ROOT.resolve(strict=True) == ROOT, "环境异常")
    reader = SessionReader(cli)
    require(reader.verify_build() == BUILD and reader._query("mode", "query")[0]["mode"]
            in ("OFFLINE", "HALF_OFFLINE"), "仅限同版本本地模式")
    base = reader.sessions()
    require(all(s["status"] == "closed" for s in base), "存在活动会话")
    lab = LoopLab(cli, Path(tempfile.mkdtemp(prefix="eda-loop-", dir=ROOT)))
    path = create_fixture(lab.workdir)
    sid = open_fixture(lab, path, base)
    state = read_project(lab, path, sid, base, "initial")
    check_target(lab, path, sid, base)
    return lab, path, sid, base, state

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


def verify(raw, project, role):
    require(raw["version"] == "2.0.0" and raw["projectId"] == project, "工程或格式变化")
    ids, nets = {}, {}
    for uid, item in raw["components"].items():
        props = item["props"]
        ref = props["Designator"]
        require(ref in PARTS and ref not in ids and uid and uid == props["Unique ID"], "器件身份")
        ids[ref] = uid
        require((props["Supplier Part"], props["Manufacturer Part"], props["FootprintName"])
                == PARTS[ref][:3], "物料或封装")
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


def compare(project, baseline, sch, pcb):
    target = dict(project=project, baseline=baseline, scope="J1-SW1-R1-LED1")
    def snap(role, nets):
        return dict(target, role=role, nets=nets, complete=True, in_flight=False)
    ids, a = verify(sch, project, "schematic")
    other, b = verify(pcb["netlist"], project, "pcb")
    parts = pcb["components"]
    require(ids == other and sorted(c["ref"] for c in parts) == sorted(PARTS)
            and len({c["id"] for c in parts}) == 4, "ECO 身份")
    for c in parts:
        ref = c["ref"]
        require(c["id"] and c["code"] == PARTS[ref][0] and c["footprint"]["name"] == PARTS[ref][2]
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


def pin_positions(results):
    coords = {}
    require(len(results)==4, "器件数量")
    for row in results:
        ref = row["part"]["ref"]
        c = row["component"]["value"]
        require(ref == c["designator"] and c["primitiveId"] == row["placed"]["value"]["primitiveId"]
                and c["rotation"] == 0 and c["mirror"] is False
                and c["properties"]["Supplier Part"] == PARTS[ref][0], "放置身份")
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


def run():
    lab,path,sid,base,state = begin()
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
    rows = lab.invoke(sid,"discover",DISCOVER,dict(codes=[v[0] for v in PARTS.values()]))
    parts = []
    for ref,(code,name,fp,x,y) in PARTS.items():
        matches = [r for row in rows if row["code"] == code for r in row["rows"]
                   if r["code"] == code and r["name"] == r["part"] == name
                   and r["footprint"]["name"] == fp and r["symbol"]["uuid"] and r["footprint"]["uuid"]]
        require(len(matches)==1, "库匹配 " + ref)
        parts.append(dict(matches[0],ref=ref,x=x,y=y,rotation=0))
    placement = PLACE.replace("pins.value.length !== 2", "![0,2].includes(pins.value.length)")
    placed = call("sch","place",placement,parts=parts)
    require(placed["stage"] == "placed", "放置")
    coords = pin_positions(placed["results"])
    for name,(a,b) in NETS.items():
        line = LINES[name]
        require(coords[tuple(a)] == line[:2] and coords[tuple(b)] == line[-2:], "几何 " + name)
    for name,line in LINES.items():
        wire = call("sch","wire-"+name,WIRE,net=name,line=line)
        require(wire["result"]["ok"] is True and wire["persisted"]["ok"] is True, "持久化")
    sch = call("sch","read-sch",READ_SCH)["netlist"]
    verify(sch,project,"schematic")
    first = erc("erc")
    empty = call("pcb","initial-pcb",READ_PCB)
    require(not empty["components"] and not empty["netlist"]["components"], "PCB 非空")
    require(call("pcb","eco",ECO)["imported"] is True, "ECO")
    pcb = call("pcb","read-pcb",READ_PCB)
    compare(project,digest(initial),sch,pcb)
    require(call("pcb","save","return await eda.pcb_Document.save();") is True, "保存")
    saved = source_hashes(path)
    require(all(saved[k] != v for k,v in initial.items() if k.endswith((".esch2",".epcb2"))), "文件未更新")
    lab.record(initial_files=initial,saved_files=saved)
    check_target(lab,path,sid,base)
    close_fixture(lab,path,sid,base)
    old = sid
    base = lab.list_sessions()
    require(all(r["status"]=="closed" for r in base), "会话变化")
    sid = open_fixture(lab,path,base)
    require(old != sid and read_project(lab,path,sid,base,"reopened") == state, "重开身份")
    actual = call("sch","reopen-sch",READ_SCH)["netlist"]
    second = erc("reopen-erc")
    board = call("pcb","reopen-pcb",READ_PCB)
    require(actual == sch and board == pcb and source_hashes(path)==saved, "重开差异")
    receipt = compare(project,digest(saved),actual,board)
    check_target(lab,path,sid,base)
    close_fixture(lab,path,sid,base)
    require(source_hashes(path)==saved, "回收后变化")
    lab.record(receipt=receipt,erc_clean=first["strict_pass"] and second["strict_pass"])
    print("4 nets matched; ERC counts",len(first["violations"]),len(second["violations"]))
    return 0 if first["strict_pass"] and second["strict_pass"] else 2


if __name__ == "__main__":
    raise SystemExit(run())
