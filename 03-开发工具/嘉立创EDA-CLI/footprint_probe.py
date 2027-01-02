"""C2286 单变量组实验。仅隔离样例，绝不在原文件上补字段。"""
import argparse
import json
from pathlib import Path
import re
import shutil
import tempfile

from live_readback import files, hashes, reference
from switch_loop import (BUILD, ROOT, LoopLab, SessionReader, PARTS, check_target, open_fixture,
                         read_project, close_fixture, invoke_document, FOCUS_DOCUMENT, CHECK_ERC,
                         ECO, READ_SCH, READ_PCB, preflight, verify, compare, require)
from tool_request import decode, digest
from template_profile import verify_links
from switch_loop import require_empty_pcb, require_clean_erc

PAGE="sch/Schematic1/P1.esch2"
GEOMETRY=("layerId","num","centerX","centerY","padAngle","defaultPad","specialPad",
          "padOffsetX","padOffsetY","hole")


def atoms(data,title):
    target=False
    active=False
    seen=set()
    for i,line in enumerate(data.splitlines()):
        head,raw=line.split(b"||",1)
        h=decode(head.decode())
        if h["type"]=="DOCHEAD":
            target=decode(raw[:-1].decode())["docType"]=="FOOTPRINT"
            active=False
        elif target and h["type"]=="META":
            active=decode(raw[:-1].decode()).get("title")==title
        elif active and h["type"] in ("ATTR","PAD"):
            row=decode(raw[:-1].decode())
            key=(h["type"],row["num"] if h["type"]=="PAD" else row["key"])
            if key in (("ATTR","Name"),("ATTR","Designator"),("PAD","1"),("PAD","2")):
                require(key not in seen,"重复目标记录")
                seen.add(key)
                yield i,key,row
    require(len(seen)==4,"记录数异常")


def candidate(data,control):
    old={key:row for _,key,row in atoms(control,"LED-SMD_L1.6-W0.8-R-RD")}
    lines=data.splitlines(keepends=True)
    for i,key,row in atoms(data,PARTS["LED1"][2]):
        source=old[key]
        if key[0]=="PAD":
            require(all(row[k]==source[k] for k in GEOMETRY) and source["padLen"]==0
                    and type(source["padLen"]) in (int,float),"实体焊盘不同")
            patch={"padLen":0}
        else:
            require(source["bold"] is False and source["italic"] is False,"旧字体属性不符")
            patch={"bold":False,"italic":False}
        require(not patch.keys() & row.keys(),"不覆盖已有属性")
        line=lines[i]
        end=line.rstrip(b"\r\n")
        require(end.endswith(b"}|"),"记录终止符")
        lines[i]=end[:-2]+b","+json.dumps(patch,separators=(",",":")).encode()[1:]+b"|"+line[len(end):]
    return b"".join(lines)


def inputs(name,control):
    require(ROOT.resolve(strict=True)==ROOT and re.fullmatch("eda-loop-[a-z0-9_-]+",name)
            and re.fullmatch("eda-components-[a-z0-9_-]+",control),"仅支持测试目录名")
    fixture,=(ROOT/name).glob("Lab-*/*.eprj3")
    log=ROOT/name/"evidence.jsonl"
    require(log.resolve(strict=True)==log and fixture.parent.name==fixture.stem
            and re.fullmatch("Lab-[0-9a-f]{10}",fixture.stem),"样例身份")
    rows=[decode(x) for x in log.read_text("utf8").splitlines()]
    state,=[r["project"] for r in rows if r.get("step")=="initial"]
    sch,=[r["result"]["netlist"] for r in rows if r.get("step")=="read-sch" and "result" in r]
    verify(sch,state["project"],"schematic")
    raw=files(fixture.parent)
    verify_links(raw,fixture.name,state)
    recorded=[r["files"] for r in rows if r.get("step","").startswith("post-eco-") and "files" in r]
    require(len(recorded)>=2 and all(v==hashes({k:raw[k] for k in (fixture.name,PAGE,"pcb/PCB1.epcb2")})
                                    for v in recorded),"实验来源变化")
    _,prior,_=reference(ROOT/control)
    return fixture,raw,state,sch,candidate(raw[PAGE],prior[PAGE])


def layer_contract(page):
    """当前只支持已核实的教学板。其他活动自定义层不自动映射。"""
    active = []
    fills = []
    title = None
    footprint = False
    for line in page.splitlines():
        head, payload = line.split(b"||", 1)
        h = decode(head.decode())
        kind = h["type"]
        if kind == "DOCHEAD":
            title = None
            footprint = decode(payload.removesuffix(b"|").decode())["docType"] == "FOOTPRINT"
        elif footprint and kind in ("META", "LAYER", "FILL"):
            row = decode(payload.removesuffix(b"|").decode())
            if kind == "META":
                title = row["title"]
            elif kind == "LAYER" and row.get("layerType") == "CUSTOM" and row.get("use") is True:
                active.append((title, h["id"], row["layerName"], row["activeColor"]))
            elif kind == "FILL" and row["layerId"] == 71:
                fills.append(title)
    expected = PARTS["LED1"][2]
    require(active == [(expected, '["LAYER",71]', "LeadShapeLayer", "#cc9999")]
            and fills == [expected, expected], "自定义层依赖变化，禁止自动导入")


CREATE_LAYER = """
const list=await eda.pcb_Layer.getAllLayers();
const slot=list.filter(l=>l.id===71);
if(slot.length!==1 || slot[0].layerStatus!==0 || slot[0].type!=='CUSTOM' || slot[0].locked ||
  list.some(l=>l.type==='CUSTOM' && l.layerStatus!==0)) throw Error("Unexpected active custom layer");
const id=await eda.pcb_Layer.addCustomLayer();
if(id!==71) throw Error("Unexpected layer id");
const result=await eda.pcb_Layer.modifyLayer(id,{name:'LeadShapeLayer',color:'#cc9999'});
return {result,layer:(await eda.pcb_Layer.getAllLayers()).filter(l=>l.id===id)};
"""
GET_LAYER = "return (await eda.pcb_Layer.getAllLayers()).filter(l=>l.id===71);"


def require_layer(layers):
    require(isinstance(layers, list) and len(layers) == 1, "图层缺失或重复")
    item = layers[0]
    require(item["type"] == "CUSTOM" and item["id"] == 71 and item["name"] == "LeadShapeLayer"
            and type(item["layerStatus"]) is int and item["layerStatus"] == 1
            and item["locked"] is False and item["color"].lower() == "#cc9999", "图层未按预期启用")


def seed_template(lab, path, base, state, copied):
    """只在新副本启用图层。原生自动保存后先回收，再生成第二个严格模板。"""
    from route_loop import saved_delta, format_report
    from template_profile import PCB, template_bytes
    from switch_loop import check_custom_layers
    check_custom_layers(copied[PAGE],(71,))
    layer_contract(copied[PAGE])
    require(files(path.parent) == copied, "准备前副本变化")
    sid = open_fixture(lab, path, base)
    own = read_project(lab, path, sid, base, "prepare")
    require(own["project"] != state["project"] and own == dict(state, project=own["project"]), "副本身份")

    def pcb(step, code):
        check_target(lab, path, sid, base)
        return invoke_document(lab, path, sid, base, own, "pcb", step, code)

    require_empty_pcb(pcb("blank", READ_PCB), own["project"])
    require(files(path.parent) == copied, "图层准备前文件变化")
    created = pcb("activate-layer", CREATE_LAYER)
    require(created["result"] is True, "图层修改失败")
    require_layer(created["layer"])
    require_empty_pcb(pcb("layer-empty", READ_PCB), own["project"])
    require_layer(pcb("confirm-layer", GET_LAYER))
    check_target(lab, path, sid, base)
    close_fixture(lab, path, sid, base)
    current = files(path.parent)
    saved_delta(copied, current, path, state["pcb"])
    verify_links(current,path.name,state)
    report = format_report(lab, path, hashes(current))
    require(report["summary"]["byCode"].get("SCHEMA_REQUIRED") == 4 and
            sorted(report["fields"]) == sorted([["PREFERENCE","preferenceConfig"]]+[["PRIMITIVE","display"]]*3),
            "预置层后格式变化，暂停")
    return {**current, PCB: template_bytes(current[PCB], state["pcb"])}, own["project"]


def run(name,control,*,live=False,protected=(),layer_template=False):
    require(not live or layer_template,"旧的裸空板 ECO 已停用。仅可明确选择 --layer-template 新建对照")
    src,raw,state,sch,changed=inputs(name,control)
    exe=shutil.which("lceda-pro")
    reader=SessionReader(exe)
    require(reader.verify_build()==BUILD and reader._query("mode","query")[0]["mode"] in
            ("OFFLINE","HALF_OFFLINE"),"非本地同版")
    lab=LoopLab(exe,Path(tempfile.mkdtemp(prefix="eda-probe-",dir=ROOT)))
    path=lab.workdir/src.parent.name/src.name
    for key,content in raw.items():
        out=path.parent/key
        out.parent.mkdir(exist_ok=True,parents=True)
        with out.open("xb") as stream:
            stream.write(changed if key==PAGE else content)
    copied=files(path.parent)
    require(files(src.parent)==raw and copied=={**raw,PAGE:changed},"原件或副本变化")
    lab.record(build=BUILD,source=hashes(raw),initial=hashes(copied))
    preflight(lab,path)
    print("isolated schema passed",flush=True)
    if not live:
        return
    from route_loop import format_report
    from switch_loop import protected_sessions
    base=reader.sessions()
    locked=protected_sessions(base,protected)
    seed,prior_project=seed_template(lab,path,base,state,copied)
    base=reader.sessions()
    require(protected_sessions(base,protected)==locked and files(src.parent)==raw,"会话或原件变化")
    lab=LoopLab(exe,Path(tempfile.mkdtemp(prefix="eda-seeded-",dir=ROOT)))
    path=lab.workdir/src.parent.name/src.name
    print("新模板",lab.workdir.name,flush=True)
    for key,content in seed.items():
        out=path.parent/key
        out.parent.mkdir(exist_ok=True,parents=True)
        with out.open("xb") as stream:
            stream.write(content)
    copied=files(path.parent)
    require(copied==seed,"模板复制差异")
    verify_links(copied,path.name,state)
    lab.record(build=BUILD,source=hashes(raw),initial=hashes(copied))
    checked=preflight(lab,path)
    require(format_report(lab,path,hashes(copied))["ok"] is True,"模板格式阻断")
    sid=open_fixture(lab,path,base)
    new=read_project(lab,path,sid,base,"initial")
    project=new["project"]
    require(project not in (state["project"],prior_project) and new==dict(state,project=project),"副本身份")
    def call(kind,step,js):
        check_target(lab,path,sid,base)
        return invoke_document(lab,path,sid,base,new,kind,step,js)
    def erc(step):
        check_target(lab,path,sid,base)
        result=lab.invoke(sid,step,FOCUS_DOCUMENT+CHECK_ERC,dict(project=project,document=new["sch"],type=1))
        lab.record(step=step,result=result)
        require_clean_erc(result)
    actual=call("sch","read-sch",READ_SCH)["netlist"]
    require(actual==dict(sch,projectId=project),"原理图网表变化")
    erc("erc")
    empty=call("pcb","empty",READ_PCB)
    require_empty_pcb(empty,project)
    require_layer(call("pcb","inspect-layer",GET_LAYER))
    require(files(path.parent)==copied and
            files(src.parent)==raw,"副本未保持空板基线")
    require(call("pcb","eco",ECO)["imported"] is True,"未完成")
    board=call("pcb","after",READ_PCB)
    compare(project,digest(checked),actual,board)
    require(call("pcb","save","return await eda.pcb_Document.save();") is True,"未保存")
    from route_loop import saved_delta
    current=files(path.parent)
    saved_delta(copied,current,path,new["pcb"])
    verify_links(current,path.name,new)
    saved=hashes(current)
    lab.record(saved_files=saved)
    check_target(lab,path,sid,base)
    close_fixture(lab,path,sid,base)
    old=sid
    base=lab.list_sessions()
    require({s["sessionId"] for s in base if s["status"]!="closed"}==locked,"活动窗口变化")
    sid=open_fixture(lab,path,base)
    require(old!=sid and read_project(lab,path,sid,base,"reopen")==new,"重开身份")
    reread=call("sch","reopen-sch",READ_SCH)["netlist"]
    erc("reopen-erc")
    pcb=call("pcb","reopen-pcb",READ_PCB)
    require_layer(call("pcb","reopen-layer",GET_LAYER))
    require(reread==actual and pcb==board and hashes(files(path.parent))==saved,"重开变化")
    receipt=compare(project,digest(saved),reread,pcb)
    check_target(lab,path,sid,base)
    close_fixture(lab,path,sid,base)
    require(files(src.parent)==raw and hashes(files(path.parent))==saved,"文件变化")
    lab.record(receipt=receipt,erc_clean=True)
    require(format_report(lab,path,saved)["ok"] is True,"最终 PCB 格式阻断")
    print("C2286 four nets matched, saved and reopened; no release")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample")
    parser.add_argument("reference")
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--layer-template",action="store_true",help="C2286 新空板预置 71 层并复验后同步一次")
    parser.add_argument("--protect",action="append",default=[])
    args=parser.parse_args()
    run(args.sample,args.reference,live=args.live,protected=args.protect,layer_template=args.layer_template)
