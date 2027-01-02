"""仅用于已复验的 C2290 和 C2286 固定布局样例。新副本、固定几何、无生产放行。"""
import argparse
from collections import Counter
from math import isclose
from pathlib import Path
import re
import shutil
import tempfile

from switch_loop import (ROOT, BUILD, LoopLab, PARTS, SessionReader, compare, check_target,
                         open_fixture, close_fixture, read_project, invoke_document, preflight, protected_sessions)
from live_readback import files, hashes, select
from 器件实验 import READ_PCB, READ_SCH, PCB_DRC
from reconcile_batch import require
from tool_request import digest, decode
from template_profile import verify_links, PAGE, PCB

SPEC=dict(PARTS,LED1=("C2290","KT-0603W","LED0603-R-RD_WHITE",100,205))
BOX=["R",-120,-80,1170,540,0,0]
# 固定样例坐标 mil，端点必须另外核对焊盘。仅测试图元与连通性。
PATHS={
    "SW_OUT":[[226.2,-316.2],[311.5,-316.2]],
    "LED_A":[[93.1,-266.2],[116.9,-266.2],[166.9,-316.2]],
    "VIN":[[611.5,-316.2],[721.6,-316.2],[771.6,-366.2]],
    "RETURN":[[30.1,-266.2],[30.1,-475],[65.1,-510],[836.6,-510],[871.6,-475],[871.6,-366.2]],
}
# C2286 的实际焊盘坐标与白灯不同。只对已回收的四件固定布局有效。
RED_PATHS={
    "SW_OUT":[[241.7,-316.2],[327.1,-316.2]],
    "LED_A":[[101.5,-316.2],[182.4,-316.2]],
    "VIN":[[627.1,-316.2],[737.2,-316.2],[787.2,-366.2]],
    "RETURN":[[42.4,-316.2],[42.4,-475],[77.4,-510],[852.2,-510],[887.2,-475],[887.2,-366.2]],
}
READ="""
const lines=(await eda.pcb_PrimitiveLine.getAll()).map(l=>({
    id:l.getState_PrimitiveId(),net:l.getState_Net(),layer:l.getState_Layer(),width:l.getState_LineWidth(),
    a:[l.getState_StartX(),l.getState_StartY()],b:[l.getState_EndX(),l.getState_EndY()]}));
const outlines=(await eda.pcb_PrimitivePolyline.getAll()).filter(l=>l.getState_Layer()===11)
    .map(l=>l.getState_Polygon().getSource());
const rats=await eda.pcb_Document.getRatlines();
return {lines,outlines,remaining:rats.items.length,more:rats.hasMore};
"""
WRITE="""
const pre=await (async()=>{""" + READ + """})();
if (JSON.stringify(pre)!==JSON.stringify(expected.before)) throw Error("geometry drift");
if(expected.first){
    const shape=eda.pcb_MathPolygon.createPolygon(expected.box);
    const board=await eda.pcb_PrimitivePolyline.create('',11,shape,1,false);
    if(!board?.getState_PrimitiveId()) throw Error("outline");
}
for(const [net,path] of Object.entries(expected.batch)){
    for(let i=1;i<path.length;i++){
        const line=await eda.pcb_PrimitiveLine.create(net,1,...path[i-1],...path[i],10);
        if(!line?.getState_PrimitiveId()) throw Error("track");
    }
}
""" + READ


def endpoints(board,paths=PATHS):
    pads=[p for c in board["components"] for p in c["pads"]]
    require(len(pads)==8,"焊盘总数")
    for name,points in paths.items():
        actual=sorted([p["x"],p["y"]] for p in pads if p["net"]==name)
        require(actual==sorted([points[0],points[-1]]),"端点不符 "+name)


def geometry(data,paths):
    require(data["outlines"]==[BOX],"板框不符")
    expected=sorted((net,sorted([a,b])) for net,path in paths.items() for a,b in zip(path,path[1:]))
    lines=data["lines"]
    require(all(isinstance(l["id"],str) and l["id"] and type(l["layer"]) is int and l["layer"]==1
                and type(l["width"]) in (int,float) and l["width"]==10 for l in lines)
            and len({l["id"] for l in lines})==len(lines),"走线属性")
    actual=sorted((l["net"],sorted([l["a"],l["b"]])) for l in lines)
    require(len(expected)==len(actual),"段数不符")
    for (name,points),(net,readback) in zip(expected,actual):
        require(name==net and all(len(q)==2 and all(type(y) in (int,float) and
                isclose(x,y,rel_tol=0,abs_tol=1e-9) for x,y in zip(p,q))
                for p,q in zip(points,readback)),"走线坐标或网络")
    return expected


def clean(data,drc):
    return (type(data["remaining"]) is int and data["remaining"]==0 and data["more"] is False and drc["passed"] is True
            and drc["groups"]==[])


def check_receipt(prior,current):
    """仅复算历史端点，旧实现的请求永远不送入执行入口。"""
    require(isinstance(prior,dict) and isinstance(prior.get("request"),dict),"缺少端点回执")
    old=prior["request"].get("implementation")
    require(isinstance(old,str) and re.fullmatch("[0-9a-f]{64}",old),"历史实现摘要异常")
    expected=dict(current,request=dict(current["request"],implementation=old))
    require(digest(prior)==digest(expected),"端点回执与当前复算不一致")
    return old==current["request"]["implementation"]


def source(sample):
    """只接受已完成一次 ECO、保存、重开复验并回收的本地样例。"""
    from switch_loop import require_clean_erc, require_empty_pcb, check_custom_layers
    seeded = sample.startswith("eda-seeded-")
    require(re.fullmatch("eda-(loop|seeded)-[a-z0-9_-]+", sample) and ROOT.resolve(strict=True)==ROOT,"路径")
    folder=ROOT/sample
    log=folder/"evidence.jsonl"
    require(log.resolve(strict=True)==log and log.stat().st_size<8000000,"日志路径或大小")
    evidence=log.read_bytes()
    rows=[decode(s) for s in evidence.decode("utf8").splitlines()]
    def lookup(step,field="result"):
        value,=[r[field] for r in rows if r.get("step")==step and field in r]
        return value
    require([r["build"] for r in rows if "build" in r]==[BUILD] and
            all(type(r.get("exit_code")) is int and r["exit_code"]==0 for r in rows if "command" in r),
            "来源构建不符或含失败命令")
    fixture,=folder.glob("Lab-*/*.eprj3")
    require(fixture.stem==fixture.parent.name and re.fullmatch("Lab-[a-f0-9]{10}",fixture.stem),"样例")
    raw=files(fixture.parent)
    saved,=[r["saved_files"] for r in rows if "saved_files" in r]
    keys=set(raw) if seeded or len(saved)==5 else {fixture.name,PCB,PAGE}
    require(set(saved)==keys and hashes({k:raw[k] for k in keys})==saved,"归档文件变化")
    state=lookup("initial","project")
    verify_links(raw,fixture.name,state)
    check_custom_layers(raw[PAGE], (71,) if seeded else ())
    require(state==lookup("reopen" if seeded else "reopened","project") and state["ready"] is True,
            "重开身份不一致")
    timeline=[r for r in rows if r.get("event") in ("session_opened","session_closed")]
    require([r["event"] for r in timeline]==["session_opened","session_closed"]*2 and
            timeline[0]["session"]!=timeline[2]["session"] and
            all(a["fixture"]==fixture.name and a["session"]==b["session"] and b["other_sessions_unchanged"] is True
                for a,b in zip(timeline[::2],timeline[1::2])), "来源回收证据不完整")
    for step in ("erc","reopen-erc"):
        require_clean_erc(lookup(step))
    require_empty_pcb(lookup("empty" if seeded else "initial-pcb"),state["project"])
    require([r for r in rows if r.get("step")=="eco" and "result" not in r]==[{"step":"eco"}] and
            lookup("eco")["imported"] is True and lookup("save") is True,"非单次有效同步")
    sch=lookup("reopen-sch")["netlist"]
    board=lookup("reopen-pcb")
    require(lookup("read-sch")["ready"]["ok"] is True and lookup("reopen-sch")["ready"]["ok"] is True and
            sch==lookup("read-sch")["netlist"] and board==lookup("after" if seeded else "read-pcb"),
            "原理图或 PCB 保存重开差异")
    if seeded:
        from footprint_probe import layer_contract
        from loop_review import seed_report
        layer_contract(raw[PAGE])
        require(seed_report(rows)["status"]=="matched" and rows[-1]["files"]==saved,"图层模板回放不符")
    else:
        require([r["control"] is True for r in rows if "control" in r]==[True] and rows[-1]["erc_clean"] is True,
                "非对照样例")
        check_receipt(rows[-1]["receipt"],compare(state["project"],digest(saved),sch,board,SPEC))
    endpoints(board,RED_PATHS if seeded else PATHS)
    require(log.read_bytes()==evidence and files(fixture.parent)==raw,"来源核验期间发生变化")
    return fixture,raw,state,sch,board


def saved_delta(raw,current,path,pcb):
    key="pcb/PCB1.epcb2"
    require(raw.keys()==current.keys() and raw[key]!=current[key] and
            all(raw[k]==current[k] for k in raw if k not in (path.name,key)),"副本文件范围变化")
    old,new=[decode(data[path.name].decode("utf8")) for data in (raw,current)]
    for item in (old,new):
        block=item["profile"]["pcbs"][pcb]
        for field in ("version","updateTime"):
            require(str(block.pop(field)).isdigit(),"时间戳异常")
    require(old==new,"索引出现非目标 PCB 版本或时间变化")


def validate_pcb(query,path,expected):
    pcb=path.parent/"pcb/PCB1.epcb2"
    before=hashes(files(path.parent))
    require(before==expected and pcb.resolve(strict=True)==pcb,"格式检查前文件变化")
    value=query("format","validate","--file",str(pcb))
    require(before==hashes(files(path.parent)) and Path(value["input"]["path"]).resolve()==pcb
            and value["input"]["bytes"]==pcb.stat().st_size,"PCB 格式检查对象变化")
    summary=value["summary"]
    require(all(type(summary[k]) is int and summary[k]>=0 for k in ("error","warning","info")),"格式统计异常")
    issues=value["problems"]
    require(isinstance(issues,list) and len(issues)==sum(summary[k] for k in ("error","warning","info"))
            and all(summary[k]==sum(p["severity"]==k for p in issues) for k in ("error","warning","info"))
            and value["ok"] is (summary["error"]==0),"格式明细与统计不符")
    codes=summary.get("byCode")
    require(isinstance(codes,dict) and all(type(n) is int and n>0 for n in codes.values())
            and all(isinstance(p.get("code"),str) and p["code"].strip() for p in issues)
            and dict(Counter(p["code"] for p in issues))==codes,"格式诊断码统计不符")
    fields=[]
    for issue in issues:
        field=issue.get("field")
        if issue["code"]=="SCHEMA_REQUIRED":
            require(issue["severity"]=="error" and field is not None,"必填项诊断不完整")
        if issue["severity"]=="error":
            kind=issue["code"] if field is None else issue.get("type") or issue["code"]
            require(isinstance(kind,str) and kind.strip() and
                    (field is None or isinstance(field,str) and field.strip()),"格式诊断字段异常")
            fields.append([kind,field])
    return dict(ok=value["ok"],summary=summary,fields=fields)


def format_report(lab,path,saved):
    report=validate_pcb(lab.cli,path,saved)
    lab.record(event="pcb_format",report=report,files=saved)
    return report


def run(sample,protected=(),*,check_only=False,template=False):
    from switch_loop import CHECK_ERC, FOCUS_DOCUMENT, require_clean_erc
    from footprint_probe import GET_LAYER, require_layer
    seeded=sample.startswith("eda-seeded-")
    require(not (seeded and template), "已同步的图层样例禁止再次补模板")
    paths,spec=(RED_PATHS,PARTS) if seeded else (PATHS,SPEC)
    src,raw,origin,sch,board=source(sample)
    cli=shutil.which("lceda-pro")
    reader=SessionReader(cli)
    require(reader.verify_build()==BUILD,"构建不符")
    report=validate_pcb(lambda *args:reader._query(*args)[0],src,hashes(raw))
    print("源 PCB 严格格式",report["summary"],report["fields"])
    archive=raw
    if template:
        from template_profile import template_bytes, PCB
        require(not check_only and report["summary"]["byCode"].get("SCHEMA_REQUIRED")==4 and
                sorted(report["fields"])==sorted([["PREFERENCE","preferenceConfig"]]+[["PRIMITIVE","display"]]*3),
                "模板仅适用于指定四缺项，其他情形停用")
        raw={**archive,PCB:template_bytes(archive[PCB],origin["pcb"])}
    elif not report["ok"]:
        print("源文件已存在格式错误，未创建副本或打开工程。")
        return 2
    if check_only:
        return 0
    require(reader._query("mode","query")[0]["mode"] in
            ("OFFLINE","HALF_OFFLINE"),"构建或模式")
    base=reader.sessions()
    allowed=protected_sessions(base,protected)
    lab=LoopLab(cli,Path(tempfile.mkdtemp(prefix="eda-route-",dir=ROOT)))
    path=lab.workdir/src.parent.name/src.name
    for k,data in raw.items():
        dest=path.parent/k
        dest.parent.mkdir(exist_ok=True,parents=True)
        with dest.open("xb") as f:
            f.write(data)
    require(files(path.parent)==raw and files(src.parent)==archive,"复制变化")
    print("新副本",lab.workdir.name,flush=True)
    verify_links(raw,path.name,origin)
    report=validate_pcb(lab.cli,path,hashes(raw))
    lab.record(event="template_profile",original=hashes(archive),report=report,files=hashes(raw))
    require(report["ok"] is True,"模板仍有严格格式错误，未打开副本")
    print("模板严格校验",report["summary"],flush=True)
    lab.record(initial_files=hashes(raw),build=BUILD,route_version=3,led=spec["LED1"][0])
    sid=open_fixture(lab,path,base)
    state=read_project(lab,path,sid,base,"initial")
    project=state["project"]
    require(state==dict(origin,project=project) and project!=origin["project"],"身份")
    require(all(c["footprint"]["libraryUuid"]==origin["project"] for c in board["components"]),"库归属")
    for c in board["components"]:
        c["footprint"]["libraryUuid"]=project
    board["netlist"]["projectId"]=project
    sch["projectId"]=project
    def call(step,script,kind="pcb",**kwargs):
        check_target(lab,path,sid,base)
        return invoke_document(lab,path,sid,base,state,kind,step,script,**kwargs)
    def verify(label):
        page=call(label+"-sch",READ_SCH,"sch")
        require(page["ready"]["ok"] is True, "原理图未就绪")
        s=page["netlist"]
        check_target(lab,path,sid,base)
        step=label+"-erc"
        erc=lab.invoke(sid,step,FOCUS_DOCUMENT+CHECK_ERC,dict(project=project,document=state["sch"],type=1))
        lab.record(step=step,result=erc)
        require_clean_erc(erc)
        if seeded:
            require_layer(call(label+"-layer",GET_LAYER))
        p=call(label+"-pcb",READ_PCB)
        require(s==sch and p==board,"器件或网表变化")
        endpoints(p,paths)
        return compare(project,digest(hashes(files(path.parent))),s,p,spec)
    verify("before")
    preflight(lab,path)
    before=call("initial-geometry",READ)
    require(not before["lines"] and not before["outlines"] and before["remaining"]==4
            and before["more"] is False,"初始几何或飞线不符")
    require(files(path.parent)==raw and files(src.parent)==archive,"起始文件变化")
    first={"SW_OUT":paths["SW_OUT"]}
    one=call("trial",WRITE,before=before,first=True,box=BOX,batch=first)
    geometry(one,first)
    refreshed=call("trial-check",READ)
    geometry(refreshed,first)
    require(refreshed["remaining"]==3 and refreshed["more"] is False,"试线未收敛")
    rest={k:v for k,v in paths.items() if k not in first}
    final=call("rest",WRITE,before=refreshed,first=False,batch=rest)
    geometry(final,paths)
    require(type(final["remaining"]) is int and final["remaining"]==0 and final["more"] is False,
            "布线后飞线未清零或回读异常，停止保存")
    require(call("before-save-pcb",READ_PCB)==board,"保存前器件或网表变化")
    require(call("save","return await eda.pcb_Document.save();") is True,"保存")
    after=call("after",READ)
    geometry(after,paths)
    drc=call("drc",PCB_DRC)
    current=files(path.parent)
    saved_delta(raw,current,path,state["pcb"])
    verify_links(current,path.name,state)
    saved=hashes(current)
    lab.record(saved_files=saved)
    check_target(lab,path,sid,base)
    close_fixture(lab,path,sid,base)
    prev=sid
    base=lab.list_sessions()
    require({r["sessionId"] for r in base if r["status"]!="closed"}==allowed,"活动变化")
    sid=open_fixture(lab,path,base)
    require(sid!=prev and read_project(lab,path,sid,base,"reopen")==state,"重开身份")
    receipt=verify("reopen")
    actual=call("reopened",READ)
    geometry(actual,paths)
    second=call("again-drc",PCB_DRC)
    require(hashes(files(path.parent))==saved and files(src.parent)==archive,"文件变化")
    check_target(lab,path,sid,base)
    close_fixture(lab,path,sid,base)
    require(hashes(files(path.parent))==saved and files(src.parent)==archive,"回收后变化")
    passed=clean(after,drc) and clean(actual,second)
    lab.record(receipt=receipt,passed=passed)
    print("DRC and connectivity",passed,"remaining",actual["remaining"],"groups",len(second["groups"]))
    report=format_report(lab,path,saved)
    print("PCB format",report["ok"],"errors",report["summary"]["error"])
    from loop_review import replay
    review=replay(lab.workdir.name)
    print("副本",review["status"],review["led"],"segments",review["segments"],flush=True)
    return 0 if passed and report["ok"] and review["status"]=="matched" else 2


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample",help="已回收的 eda-seeded- 红灯或 eda-loop- 白灯目录名。只在新副本上布线")
    parser.add_argument("--check-only",action="store_true",help="只检查归档源样例，不启动工程")
    parser.add_argument("--template",action="store_true",help="仅为已回收的 C2290 四缺项实验创建显式配置的新模板副本")
    parser.add_argument("--protect",action="append",default=[],help="仅保护已识别的后台实验，不对其操作")
    args=parser.parse_args()
    raise SystemExit(run(args.sample,args.protect,check_only=args.check_only,template=args.template))
