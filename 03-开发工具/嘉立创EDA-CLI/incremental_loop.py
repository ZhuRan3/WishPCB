"""固定双件隔离样例扩展。仅在新副本中增加两件三网，保留原有 LAB_LED。"""
import argparse
import json
from pathlib import Path
import re
import shutil
import tempfile

from live_readback import (ROOT, BUILD, SessionReader, check_target, reference, files, hashes,
                           open_fixture, close_fixture, read_project, select)
from switch_loop import LoopLab, PARTS, preflight
from 器件实验 import DISCOVER, PLACE, WIRE, READ_SCH, READ_PCB, VERIFY_ROUTE, invoke_document
from 器件核验 import EXPECTED, verify_pair
from 隔离导出 import FOCUS_DOCUMENT, CHECK_ERC
from tool_request import prepare, execute, digest, decode
from reconcile_batch import require

BOM = dict(EXPECTED, J1=PARTS["J1"][:3], SW1=PARTS["SW1"][:3])
INTENT = {"LAB_LED":[["R1","2"],["LED1","2"]], "VIN":[["J1","1"],["SW1","1"]],
          "LED_A":[["SW1","2"],["LED1","1"]], "RETURN":[["R1","1"],["J1","2"]]}
LINES = {"VIN":[440,150,360,150],"LED_A":[320,150,240,150],
         "RETURN":[80,150,60,150,60,70,410,70,410,140,440,140]}


def pins(ref):
    return {n:name for name,pairs in INTENT.items() for r,n in pairs if r==ref}


def snapshot(raw,project,role):
    require(raw["projectId"]==project and raw["version"]=="2.0.0", "网表身份")
    ids,nets={},{}
    for uid,c in raw["components"].items():
        props=c["props"]
        ref=props["Designator"]
        require(ref in BOM and ref not in ids and uid and uid==props["Unique ID"], "器件身份")
        ids[ref]=uid
        require(tuple(props[k] for k in ("Supplier Part","Manufacturer Part","FootprintName"))==BOM[ref],"物料")
        if ref=="R1":
            require(props["Value"]=="1kΩ","阻值")
        pm=c["pinInfoMap"]
        require(set(pm)=={"1","2"}, "引脚数")
        for n,p in pm.items():
            require(p["number"]==n and p["net"]==pins(ref)[n], "端点错误 "+ref+"."+n)
            if role=="schematic" and ref=="LED1":
                require(p["name"]=={"1":"A","2":"K"}[n],"极性")
            nets.setdefault(p["net"],[]).append([ref,n])
    require(ids.keys()==BOM.keys(),"缺件")
    return ids,nets


def compare(project,baseline,sch,board,old):
    ids,a=snapshot(sch,project,"schematic")
    other,b=snapshot(board["netlist"],project,"pcb")
    require(ids==other,"两侧器件身份差异")
    original={c["ref"]:c for c in old["components"]}
    require(set(original)==set(EXPECTED),"旧件范围")
    parts=board["components"]
    require(sorted(c["ref"] for c in parts)==sorted(BOM) and len({c["id"] for c in parts})==4,"实体集合")
    for c in parts:
        ref=c["ref"]
        require(c["id"] and c["code"]==BOM[ref][0] and c["footprint"]["name"]==BOM[ref][2],"封装")
        require(all(p["owner"]==c["id"] for p in c["pads"]) and
                sorted((p["number"],p["net"]) for p in c["pads"])==sorted(pins(ref).items()),"焊盘差异")
        if ref in original:
            expected=dict(original[ref],pads=[dict(p,net=pins(ref)[p["number"]]) for p in original[ref]["pads"]])
            require(c==expected,"旧器件位移或属性变化")
    scope=dict(project=project,baseline=baseline,scope="J1-SW1-LED1-R1")
    def snap(role,nets):
        return dict(scope,role=role,nets=nets,complete=True,in_flight=False)
    inputs=dict(intent=dict(snap("intent",INTENT),fixed_names=list(INTENT)),
                schematic=snap("schematic",a),pcb=snap("pcb",b))
    bundle=dict(tool="nets.compare",task="S13-pair",purpose="四网增量",target=scope,inputs=inputs)
    receipt=execute(bundle,prepare(bundle))
    require(receipt["status"]=="matched" and receipt["write_authorized"] is False
            and receipt["stage_approved"] is False,"核验拒绝")
    return receipt


def rebind(old,source,target):
    require(source!=target and old["netlist"]["projectId"]==source,"旧工程号")
    components=[]
    for c in old["components"]:
        require(c["footprint"]["libraryUuid"]==source,"旧件封装不属于源工程")
        components.append(dict(c,footprint=dict(c["footprint"],libraryUuid=target)))
    return dict(old,netlist=dict(old["netlist"],projectId=target),components=components)


def run(sample, protected=()):
    require(ROOT.resolve(strict=True)==ROOT and re.fullmatch("eda-components-[a-z0-9_-]+",sample),"实验路径")
    src,original,history=reference(ROOT/sample)
    rows=[decode(line) for line in (ROOT/sample/"evidence.jsonl").read_text("utf8").splitlines()]
    def prior(step):
        value,=[r["result"] for r in rows if r.get("step")==step and "result" in r]
        return value
    old=prior("reopen-pcb")
    sch0=prior("reopen-sch")["netlist"]
    route=prior("reopen-route")
    verify_pair(sch0,old)
    require(len(route["tracks"])==len(route["outlines"])==1,"初版走线")
    cli=shutil.which("lceda-pro")
    reader=SessionReader(cli)
    require(reader.verify_build()==BUILD and reader._query("mode","query")[0]["mode"] in
            ("OFFLINE","HALF_OFFLINE"),"构建或模式")
    base=reader.sessions()
    # 仅主控实测时显式绑定既有隔离会话，命令行不接受例外。
    allowed=set()
    for folder in protected:
        require(re.fullmatch("eda-(loop|recovery)-[a-z0-9_-]+",folder),"保护目录")
        target,=(ROOT/folder).glob("Lab-*/*.eprj3")
        row=select(base,target)
        require(row["headless"] is True and row["origin"]=="cli","受保护窗口变化")
        allowed.add(row["sessionId"])
    require({r["sessionId"] for r in base if r["status"]!="closed"}==allowed,"其他活动会话")
    lab=LoopLab(cli,Path(tempfile.mkdtemp(prefix="eda-pair-",dir=ROOT)))
    path=lab.workdir/src.parent.name/src.name
    for k,data in original.items():
        out=path.parent/k
        out.parent.mkdir(parents=True,exist_ok=True)
        with out.open("xb") as f:
            f.write(data)
    require(files(path.parent)==original==files(src.parent),"复制差异")
    lab.record(initial_files=hashes(original),build=BUILD)
    sid=open_fixture(lab,path,base)
    state=read_project(lab,path,sid,base,"initial")
    project=state["project"]
    require(state==dict(history,project=project) and project!=history["project"],"副本身份")
    def call(kind,step,code,**kw):
        check_target(lab,path,sid,base)
        return invoke_document(lab,path,sid,base,state,kind,step,code,**kw)
    def erc(step):
        check_target(lab,path,sid,base)
        result=lab.invoke(sid,step,FOCUS_DOCUMENT+CHECK_ERC,dict(project=project,document=state["sch"],type=1))
        lab.record(step=step,result=result)
        require(result["strict_pass"] is True and result["violations"]==[],"ERC")
    old=rebind(old,history["project"],project)
    require(call("pcb","before-pcb",READ_PCB)==old and call("pcb","before-route",VERIFY_ROUTE)==route
            and call("sch","before-sch",READ_SCH)["netlist"]==dict(sch0,projectId=project),"旧件基线")
    check_target(lab,path,sid,base)
    found=lab.invoke(sid,"discover",DISCOVER,dict(codes=[BOM[r][0] for r in ("J1","SW1")]))
    parts=[]
    for ref,x,y in (("J1",460,145),("SW1",340,150)):
        part,=[p for entry in found for p in entry["rows"]
               if (p["code"],p["part"],p["footprint"]["name"])==BOM[ref] and p["name"]==p["part"]]
        parts.append(dict(part,ref=ref,x=x,y=y,rotation=0))
    placed=call("sch","add-pair",PLACE,parts=parts)
    require(placed["stage"]=="placed","放置")
    coords={(r["part"]["ref"],p["pinNumber"]):[p["x"],p["y"]]
            for r in placed["results"]+prior("place")["results"] for p in r["pins"]["value"]}
    for net,line in LINES.items():
        a,b=INTENT[net]
        require(coords[tuple(a)]==line[:2] and coords[tuple(b)]==line[-2:],"坐标")
    for net,line in LINES.items():
        result=call("sch","add-"+net,WIRE,net=net,line=line)
        require(result["result"]["ok"] is True and result["persisted"]["ok"] is True,"连线")
    sch=call("sch","sch",READ_SCH)["netlist"]
    ids,_=snapshot(sch,project,"schematic")
    require(all(ids[c["props"]["Designator"]]==uid for uid,c in sch0["components"].items()),"旧件标识")
    erc("erc")
    checked=preflight(lab,path)
    require(call("pcb","pre-eco",READ_PCB)==old and call("pcb","pre-route",VERIFY_ROUTE)==route,"导入前变化")
    require(hashes(files(path.parent)).items()>=checked.items(),"源文件变化")
    result=call("pcb","increment", """
const parts = await eda.pcb_PrimitiveComponent.getAll();
const ids = parts.map(c=>c.getState_PrimitiveId()).sort();
if (JSON.stringify(ids)!==JSON.stringify(expected.oldIds)) return {imported:false};
return {imported:await eda.pcb_Document.importChanges(undefined,true)};
""",oldIds=sorted(c["id"] for c in old["components"]))
    require(result["imported"] is True,"同步未确认")
    pcb=call("pcb","after-pcb",READ_PCB)
    compare(project,digest(hashes(original)),sch,pcb,old)
    require(call("pcb","after-route",VERIFY_ROUTE)==route,"原走线或板框变化")
    require(call("pcb","save","return await eda.pcb_Document.save();") is True,"保存")
    saved=hashes(files(path.parent))
    require(all(saved[k]!=v for k,v in hashes(original).items() if k.endswith((".esch2",".epcb2"))),"持久化")
    lab.record(saved_files=saved)
    check_target(lab,path,sid,base)
    close_fixture(lab,path,sid,base)
    prev=sid
    base=lab.list_sessions()
    require({r["sessionId"] for r in base if r["status"]!="closed"}==allowed,"活动变化")
    sid=open_fixture(lab,path,base)
    require(sid!=prev and read_project(lab,path,sid,base,"reopen")==state,"重开差异")
    actual=call("sch","again-sch",READ_SCH)["netlist"]
    erc("again-erc")
    board=call("pcb","again-pcb",READ_PCB)
    require(actual==sch and board==pcb and call("pcb","again-route",VERIFY_ROUTE)==route,"重开差异")
    receipt=compare(project,digest(saved),actual,board,old)
    require(hashes(files(path.parent))==saved and files(src.parent)==original,"文件差异")
    check_target(lab,path,sid,base)
    close_fixture(lab,path,sid,base)
    require(hashes(files(path.parent))==saved and files(src.parent)==original,"回收后差异")
    lab.record(receipt=receipt)
    print("matched: 4 nets, ERC clean, original route retained; no release")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample")
    run(parser.parse_args().sample)
