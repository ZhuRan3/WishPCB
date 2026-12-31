"""C2286 单变量组实验。仅隔离样例，绝不在原文件上补字段。"""
import argparse
import json
from pathlib import Path
import re
import shutil
import tempfile

from live_readback import files, hashes, reference, select
from switch_loop import (BUILD, ROOT, LoopLab, SessionReader, PARTS, check_target, open_fixture,
                         read_project, close_fixture, invoke_document, FOCUS_DOCUMENT, CHECK_ERC,
                         ECO, READ_SCH, READ_PCB, preflight, verify, compare, require)
from tool_request import decode, digest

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
    require(set(raw)=={fixture.name,PAGE,"pcb/PCB1.epcb2","panel/Panel1.epan2","sch/Schematic1/Schematic1.ecfg"},
            "样例文件集合")
    recorded=[r["files"] for r in rows if r.get("step","").startswith("post-eco-") and "files" in r]
    require(len(recorded)>=2 and all(v==hashes({k:raw[k] for k in (fixture.name,PAGE,"pcb/PCB1.epcb2")})
                                    for v in recorded),"实验来源变化")
    _,prior,_=reference(ROOT/control)
    return fixture,raw,state,sch,candidate(raw[PAGE],prior[PAGE])


def run(name,control,*,live=False,protected=()):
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
    checked=preflight(lab,path)
    print("isolated schema passed",flush=True)
    if not live:
        return
    base=reader.sessions()
    locked=set()
    for d in protected:
        require(re.fullmatch("eda-(loop|recovery)-[a-z0-9_-]+",d),"保护范围")
        f,=(ROOT/d).glob("Lab-*/*.eprj3")
        s=select(base,f)
        require(s["headless"] is True and s["origin"]=="cli","保护窗口变化")
        locked.add(s["sessionId"])
    require({s["sessionId"] for s in base if s["status"]!="closed"}==locked,"其他活动窗口")
    sid=open_fixture(lab,path,base)
    new=read_project(lab,path,sid,base,"initial")
    project=new["project"]
    require(project!=state["project"] and new==dict(state,project=project),"副本身份")
    def call(kind,step,js):
        check_target(lab,path,sid,base)
        return invoke_document(lab,path,sid,base,new,kind,step,js)
    def erc(step):
        check_target(lab,path,sid,base)
        result=lab.invoke(sid,step,FOCUS_DOCUMENT+CHECK_ERC,dict(project=project,document=new["sch"],type=1))
        lab.record(step=step,result=result)
        require(result["strict_pass"] is True and result["violations"]==[],"ERC 阻断")
    actual=call("sch","read-sch",READ_SCH)["netlist"]
    require(actual==dict(sch,projectId=project),"原理图网表变化")
    erc("erc")
    empty=call("pcb","empty",READ_PCB)
    require(empty["components"]==[] and empty["netlist"]["components"]=={} and
            empty["netlist"]["projectId"]==project and files(path.parent)==copied and
            files(src.parent)==raw,"副本未保持空板基线")
    require(call("pcb","eco",ECO)["imported"] is True,"未完成")
    board=call("pcb","after",READ_PCB)
    compare(project,digest(checked),actual,board)
    require(call("pcb","save","return await eda.pcb_Document.save();") is True,"未保存")
    saved=hashes(files(path.parent))
    require(saved["pcb/PCB1.epcb2"]!=hashes(copied)["pcb/PCB1.epcb2"] and saved[PAGE]==hashes(copied)[PAGE],
            "保存范围异常")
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
    require(reread==actual and pcb==board and hashes(files(path.parent))==saved,"重开变化")
    receipt=compare(project,digest(saved),reread,pcb)
    check_target(lab,path,sid,base)
    close_fixture(lab,path,sid,base)
    require(files(src.parent)==raw and hashes(files(path.parent))==saved,"文件变化")
    lab.record(receipt=receipt)
    print("C2286 four nets matched, saved and reopened; no release")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample")
    parser.add_argument("reference")
    parser.add_argument("--live",action="store_true")
    args=parser.parse_args()
    run(args.sample,args.reference,live=args.live)
