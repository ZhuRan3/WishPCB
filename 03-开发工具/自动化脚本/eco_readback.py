"""未决四网实验的显式只读检查。无聚焦、重放、落盘或放行入口。"""
import argparse
import json
import shutil
import subprocess

from loop_review import ROOT, NETS, incident, physical, verify, decode, ensure
from switch_loop import BUILD, SessionReader
from live_session import select
from 隔离工程实验 import PROJECT_INFO
from 器件实验 import READ_PCB

READ = """
const saved=__CLI__.args;
async function guard(){
    const p=await (async()=>{""" + PROJECT_INFO + """})();
    const d=await eda.dmt_SelectControl.getCurrentDocumentInfo();
    if(!p.ready || p.project!==saved.project || p.sch!==saved.sch || p.pcb!==saved.pcb ||
       d?.uuid!==saved.pcb || d.parentProjectUuid!==saved.project || d.documentType!==3 ||
       await eda.dmt_EditorControl.getDocumentReadyState(d.tabId)!=='ready') throw Error("target");
    return d.tabId;
}
const tab=await guard();
const board=await (async()=>{""" + READ_PCB + """})();
const links=(await eda.pcb_PrimitiveComponent.getAll()).map(c=>({
    id:c.getState_PrimitiveId(), uid:c.getState_UniqueId(), device:c.getState_Component()?.uuid
}));
const names=await eda.pcb_Net.getAllNetsName();
const rats=await eda.pcb_Document.getRatlines();
const file=await eda.pcb_ManufactureData.getNetlistFile("check","JLCEDA");
if(!file || file.size>2000000 || tab!==await guard()) throw Error("readback");
return {board,links,names,remaining:rats.items.length,more:rats.hasMore,file:await file.text()};
"""


def diagnose(state,sch,old,data):
    project=state["project"]
    ids,_=verify(sch,project,"schematic")
    board=data["board"]
    count,pads=physical(board,project)
    ensure(board==old and board["netlist"]["components"]=={},"实体或网表已变，须重新研判")
    other=decode(data["file"])
    ensure(other["projectId"]==project and other["version"]=="2.0.0" and other["components"]=={},
           "制造资料网表与未决现场不同")
    ensure(sorted(data["names"])==sorted(NETS) and data["more"] is False and
           type(data["remaining"]) is int and data["remaining"]>=0,"网络或飞线回读不完整")
    links={item["id"]:item for item in data["links"]}
    ensure(len(links)==len(data["links"])==count,"实体关联不唯一")
    nested=0
    for part in board["components"]:
        uid=ids[part["ref"]]
        props=sch["components"][uid]["props"]
        link=links[part["id"]]
        device=link["device"]
        if isinstance(device,dict):
            device=device["uuid"]
            nested+=1
        ensure(link["uid"]==uid and isinstance(device,str) and device and device==props["Device"]
               and part["footprint"]["uuid"]==props["Footprint"] and bool(props["Footprint"]),
               "器件或封装关联不一致")
    return dict(status="blocked",in_flight="unknown",physical=count,pads=pads,nested_devices=nested,
                networks=len(NETS),pcb_netlist=0,manufacture_netlist=0,ratlines=data["remaining"],
                connectivity_verified=False,write_authorized=False,stage_approved=False)


def inspect_sample(sample):
    before=incident(sample)
    folder=ROOT/sample
    path=folder/"evidence.jsonl"
    raw=path.read_bytes()
    rows=[decode(x) for x in raw.decode("utf8").splitlines()]
    state,=[x["project"] for x in rows if x.get("step")=="initial"]
    sch,=[x["result"]["netlist"] for x in rows if x.get("step") in ("read-sch","verify-sch") and "result" in x]
    old=[x["result"] for x in rows if x.get("step","").startswith("post-eco-") and "result" in x][-1]
    fixture,=folder.glob("Lab-*/*.eprj3")
    reader=SessionReader(shutil.which("lceda-pro"))
    ensure(reader.verify_build()==BUILD and reader._query("mode","query")[0]["mode"] in
           ("OFFLINE","HALF_OFFLINE"),"构建或模式变化")
    base=reader.sessions()
    row=select(base,fixture)
    ensure(row["headless"] is True and row["origin"]=="cli" and before["stable"],"未确认隔离现场")
    ensure(path.read_bytes()==raw and incident(sample)==before,"基线变化")
    result=subprocess.run([reader.executable,"invoke","--session",str(row["sessionId"]),
                           "--args",json.dumps(dict(state,name=fixture.stem)),"--code-file","-",
                           "--timeout","10000"],input=READ,capture_output=True,timeout=22,encoding="utf8")
    ensure(reader.sessions()==base and incident(sample)==before and path.read_bytes()==raw,"现场变化")
    ensure(result.returncode==0,"只读检查失败，不重试")
    envelope=decode(result.stdout)
    ensure(envelope["ok"] is True,"未取得回读")
    return diagnose(state,sch,old,envelope["value"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample")
    try:
        print(json.dumps(inspect_sample(parser.parse_args().sample),ensure_ascii=False))
    except (ValueError,KeyError,IndexError,TypeError,OSError,RuntimeError,subprocess.TimeoutExpired):
        parser.exit(1,"只读核验失败或现场变化，保留现场，禁止重放。\n")
    raise SystemExit(2)
