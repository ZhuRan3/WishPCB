"""四网离线核验。实测超时日志只能报告阻断，独立 SIM 可比较改名前后。"""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import re
import sys

from tool_request import decode, digest, execute, prepare, Rejected, ensure
from rule_catalog import ROOT as WORKSPACE, read
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"嘉立创EDA-CLI"))
from switch_loop import NETS, ROOT, PARTS, verify, endpoints


def physical(raw,project):
    ensure(raw["netlist"]["projectId"]==project and raw["netlist"]["version"]=="2.0.0","工程错配")
    parts=raw["components"]
    ensure(sorted(c["ref"] for c in parts)==sorted(PARTS),"实体不符")
    ensure(len({c["id"] for c in parts})==len(parts) and all(c["id"] for c in parts),"重复实体标识")
    for c in parts:
        ref=c["ref"]
        ensure(c["code"]==PARTS[ref][0] and c["footprint"]["name"]==PARTS[ref][2],"物料或封装变化")
        ensure(all(p["owner"]==c["id"] for p in c["pads"]) and
                sorted((p["number"],p["net"]) for p in c["pads"])==sorted(endpoints(ref).items()),
                "实体端点不符")
    return len(parts),sum(len(c["pads"]) for c in parts)


def layers(rows,state,timeout):
    snapshots=[r for r in rows[timeout+1:] if re.fullmatch("post-eco-[0-9]+",r.get("step","")) and "result" in r]
    ensure(len(snapshots)>=2,"至少两次独立回读")
    ensure(len({r["step"] for r in snapshots})==len(snapshots),"重复回读编号")
    for row in snapshots:
        raw=row["result"]
        parts,pads=physical(raw,state["project"])
        ensure(raw["netlist"]["components"]=={},"非空网表须另行诊断")
    stable=len({digest([r["result"],r["files"]]) for r in snapshots})==1
    report=dict(status="blocked",source="local-log",reason="ECO 超时，实体与网表不一致",
                samples=len(snapshots),stable=stable,physical=parts,pads=pads,pcb_netlist=0,
                in_flight="unknown",write_authorized=False,stage_approved=False)
    diagnostic=[r for r in rows[timeout+1:] if r.get("step")=="diagnostic" and "result" in r]
    if diagnostic:
        latest=diagnostic[-1]
        item=latest["result"]
        ensure(item["physical"]==snapshots[-1]["result"] and latest["source"]==snapshots[-1]["files"],
               "诊断时实体、网表或文件变化，停止沿用旧结论")
        ensure(item["ready"]=="ready" and sorted(item["names"])==sorted(NETS),"就绪状态或网络集合变化")
        ensure(type(item["total"]) is int and item["total"]>=0,"飞线读数异常")
        report.update(document_ready=True,net_names=len(item["names"]),ratlines_page=item["total"],
                      source_consistent=True)
    return report


def format_details(report):
    summary=report["summary"]
    ensure(isinstance(summary,dict),"缺少格式汇总")
    levels=[summary.get(k) for k in ("error","warning","info")]
    codes=summary.get("byCode")
    ensure(all(type(n) is int and n>=0 for n in levels) and isinstance(codes,dict)
           and all(isinstance(k,str) and k.strip() and type(n) is int and n>0 for k,n in codes.items())
           and sum(levels)==sum(codes.values()),"格式严重度与诊断码计数不一致")
    count=summary["error"]
    ensure(codes.get("SCHEMA_REQUIRED",0)<=count,"必填字段错误数与汇总矛盾")
    fields=report["fields"]
    ensure(isinstance(fields,list) and count==len(fields)
           and all(isinstance(pair,list) and len(pair)==2 and
                   isinstance(pair[0],str) and pair[0].strip() and
                   (pair[1] is None or isinstance(pair[1],str) and pair[1].strip()) for pair in fields)
           and type(report["ok"]) is bool and report["ok"]==(count==0),"格式汇总与明细矛盾")
    # 文档级错误按诊断码归档，不伪造字段名，也不能占用必填字段的错误数。
    documents=Counter(kind for kind,field in fields if field is None)
    ensure("SCHEMA_REQUIRED" not in documents and
           all(n<=codes.get(code,0) for code,n in documents.items()) and
           sum(documents.values())+codes.get("SCHEMA_REQUIRED",0)<=count,"文档级诊断与汇总矛盾")
    known=not documents and codes.get("SCHEMA_REQUIRED")==4 and sorted(fields)==sorted([["PREFERENCE","preferenceConfig"]]+[["PRIMITIVE","display"]]*3)
    return count,known


SAMPLE_REPORT=Path("03-开发工具/测试与实验/测试报告/器件实验.md")
SAMPLE_DIGEST="841416ad1ee398c386ae3d26600435868aaa2480b6c3454adf92b15514601633"


def format_sample():
    """复算固定摘录，不读取实验目录，不重跑 EDA 或推断其他检查结论。"""
    text=read(WORKSPACE,SAMPLE_REPORT)
    marker="<!-- WishPCB C2290 pcb_format.report -->"
    ensure(text.count(marker)==1,"格式摘录缺失或重复")
    match=re.match(r"\n~~~json\n(.+?)\n~~~(?:\n|$)",text.split(marker)[1],re.S)
    ensure(match,"格式摘录边界异常")
    report=decode(match[1])
    ensure(digest(report)==SAMPLE_DIGEST,"格式摘录已变化")
    errors,known=format_details(report)
    ensure(known and errors==4,"历史缺项模式变化")
    summary=report["summary"]
    return dict(source="report-excerpt",status="blocked",errors=errors,warnings=summary["warning"],
                info=summary["info"],fields=report["fields"],write_authorized=False,stage_approved=False)


def source_check(folder,saved):
    from live_readback import hashes,files
    ensure(folder.resolve(strict=True)==folder,"实验目录异常")
    fixture,=folder.glob("Lab-*/*.eprj3")
    ensure(fixture.parent.name==fixture.stem and re.fullmatch("Lab-[a-f0-9]{10}",fixture.stem),"样例异常")
    expected={fixture.name,"pcb/PCB1.epcb2","sch/Schematic1/P1.esch2",
              "panel/Panel1.epan2","sch/Schematic1/Schematic1.ecfg"}
    ensure(set(saved)==expected and hashes(files(fixture.parent))==saved,"实验文件与回执摘要不同")


def probe_evidence(rows,state,start,timeout):
    from switch_loop import BUILD
    first=rows[0]
    ensure(first["build"]==BUILD and state["ready"] is True,"构建或工程状态异常")
    base,current=first["source"],first["initial"]
    page="sch/Schematic1/P1.esch2"
    ensure(base.keys()==current.keys() and {k for k in base if base[k]!=current[k]}=={page},"对照范围变化")
    checks=[r for r in rows[:start] if r.get("event")=="preflight"]
    check,=checks
    ensure(check["valid"] is True and type(check["summary"]["error"]) is int and
           check["summary"]["error"]==0,"预检不符")
    index,=[k for k in current if k.endswith(".eprj3")]
    ensure(check["files"]=={k:current[k] for k in (index,page,"pcb/PCB1.epcb2")},"预检范围不符")
    sequence=[r["step"] for r in rows[:start] if "step" in r and "result" in r]
    ensure(sequence==["read-sch","erc","empty"],"导入前链路不完整")
    erc,=[r["result"] for r in rows[:start] if r.get("step")=="erc" and "result" in r]
    empty,=[r["result"] for r in rows[:start] if r.get("step")=="empty" and "result" in r]
    ensure(erc["strict_pass"] is True and erc["violations"]==[] and empty["components"]==[]
           and empty["netlist"]["components"]=={} and empty["netlist"]["projectId"]==state["project"],
           "ERC 或初始 PCB 不符")
    ensure(all(r["files"]==check["files"] for r in rows[timeout+1:] if "files" in r),"超时后文件变化")
    return current


def observations(rows,timeout):
    opened,=[r for r in rows if r.get("event")=="session_opened"]
    ensure(opened["session"] and opened["fixture"],"缺少会话身份")
    verified=dict(event="session_verified",session=opened["session"],fixture=opened["fixture"])
    def success(row,command):
        return (set(row)=={"command","exit_code"} and row["command"]==command
                and type(row["exit_code"]) is int and row["exit_code"]==0)

    sequence=[]
    saved=None
    count=0
    for i in range(timeout+1,len(rows)):
        row=rows[i]
        # 旧版 CLI 紧跟超时写一条空诊断，它不是新查询。其余记录逐条归属。
        if i==timeout+1 and row=={"command":"invoke","diagnostic":None}:
            continue
        if "event" in row:
            ensure(row==verified and i>timeout+1 and i+1<len(rows)
                   and success(rows[i-1],"session list") and success(rows[i+1],"session list"),
                   "超时后会话或工程变化")
            continue
        if "step" not in row:
            if success(row,"session list"):
                ensure((i>timeout+1 and rows[i-1]==verified) or (i+1<len(rows) and rows[i+1]==verified),
                       "孤立会话清单")
            else:
                ensure(success(row,"invoke") and i>timeout+1 and set(rows[i-1])=={"step"},
                       "未归属的超时后命令")
            continue
        step=row["step"]
        sequence.append(step)
        if "result" not in row:
            ensure(set(row)=={"step"} and i+1<len(rows) and success(rows[i+1],"invoke"),"超时后查询未成功")
            if step!="diag-net":
                ensure(i>=timeout+4 and rows[i-2]==verified and success(rows[i-1],"session list"),
                       "查询前缺少会话复核")
            continue
        ensure(set(row)=={"step","result","source" if step=="diagnostic" else "files"},"回读结果存在额外记录")
        if step=="diagnostic":
            ensure(rows[i-2]=={"step":"diag-net"} and rows[i-4]=={"step":"diag-project"},"诊断失败")
            continue
        count+=1
        ensure(i>=timeout+5 and step==f"post-eco-{count}" and rows[i-2]=={"step":step}
               and success(rows[i-1],"invoke") and success(rows[i-3],"session list")
               and rows[i-4]==verified,"回读顺序、身份或命令异常")
        saved=row["files"]
    expected=[]
    for n in range(1,count+1):
        if n==1:
            expected.append("post-eco-project")
        if n==3:
            expected.append("late-project")
        expected.extend([f"post-eco-{n}"]*2)
    ensure(count in (2,3) and sequence in (expected,expected+["diag-project","diag-net","diagnostic"]),
           "超时后存在未核实的步骤")
    return opened["fixture"],saved


def incident(sample):
    ensure(re.fullmatch(r"eda-(loop|recovery|probe)-[a-z0-9_-]+",sample), "非实验目录名")
    path = ROOT/sample/"evidence.jsonl"
    ensure(path.resolve(strict=True)==path and path.stat().st_size<8000000, "日志路径或大小")
    rows = [decode(line) for line in path.read_text("utf8").splitlines()]
    state, = [r["project"] for r in rows if r.get("step")=="initial"]
    sch, = [r["result"]["netlist"] for r in rows if r.get("step") in ("read-sch","verify-sch") and "result" in r]
    verify(sch,state["project"],"schematic")
    start, = [i for i,r in enumerate(rows) if r.get("step")=="eco"]
    timeout, = [i for i,r in enumerate(rows) if i>start and r.get("command")=="invoke"
                and r.get("error_code")=="REQUEST_TIMEOUT" and r.get("execution_state")=="UNKNOWN_OR_STILL_RUNNING"]
    ensure(timeout==start+2 and rows[start+1].get("command")=="invoke"
           and type(rows[start+1].get("exit_code")) is int and rows[start+1]["exit_code"]!=0,"超时与原调用不对应")
    fixture,snapshot=observations(rows,timeout)
    report=layers(rows,state,timeout)
    index,=path.parent.glob("Lab-*/*.eprj3")
    ensure(index.name==fixture and index.parent.name==index.stem and re.fullmatch("Lab-[a-f0-9]{10}",index.stem),
           "实验工程不匹配")
    from live_readback import hashes
    keys={fixture,"pcb/PCB1.epcb2","sch/Schematic1/P1.esch2"}
    paths={k:index.parent/k for k in keys}
    ensure(all(p.resolve(strict=True)==p and p.is_file() for p in paths.values()),"实验文件重定向")
    ensure(set(snapshot)==keys and hashes({k:p.read_bytes() for k,p in paths.items()})==snapshot,
           "回读后磁盘内容变化")
    report.update(disk_checked=True)
    if sample.startswith("eda-probe-"):
        saved=probe_evidence(rows,state,start,timeout)
        source_check(path.parent,saved)
        report.update(probe=True,schematic_preflight=True,erc=True)
    ensure(rows==[decode(line) for line in path.read_text("utf8").splitlines()], "日志变化")
    return report


def check_preflight(rows, initial):
    pre, = [r for r in rows if r.get("event")=="preflight"]
    index, = [k for k in initial if k.endswith(".eprj3")]
    keys=(index,"sch/Schematic1/P1.esch2","pcb/PCB1.epcb2")
    ensure(pre["valid"] is True and pre["files"]=={k:initial[k] for k in keys},"图页预检文件不符")
    summary=pre["summary"]
    codes=summary["byCode"]
    ensure(isinstance(codes,dict) and set(codes)<={"REF_UNVERIFIABLE","COMPANION_MISSING"} and
           all(type(n) is int and n>0 for n in codes.values()) and
           all(type(summary[k]) is int for k in ("error","warning","info")) and
           summary["error"]==0 and summary["warning"]==codes.get("COMPANION_MISSING",0) and
           summary["info"]==codes.get("REF_UNVERIFIABLE",0),"图页预检诊断与统计不符")


def route_timeline(rows, steps, initial):
    """v3 记录只认可对应工程两轮打开、检查、回收之间的调用及结果。"""
    check_preflight(rows,initial)
    index, = [k for k in initial if k.endswith(".eprj3")]
    actual=[]
    sessions=[]
    for row in rows:
        event=row.get("event")
        if event=="session_opened":
            ensure(row["fixture"]==index, "打开的工程与预检不一致")
        if event in ("session_opened","session_closed"):
            sessions.append(row["session"])
        if event and event!="session_verified":
            actual.append(event)
        for key in ("initial_files","saved_files","receipt"):
            if key in row:
                actual.append(key)
        step=row.get("step")
        if step and not re.fullmatch("(initial|reopen)-project-[0-9]+",step):
            actual.append(step+("-result" if "result" in row else ""))
    expected=["template_profile","initial_files","session_opened","initial"]
    for step in steps:
        if step=="initial-geometry":
            expected.append("preflight")
        if step=="reopen-sch":
            expected.extend(["saved_files","session_closed","session_opened","reopen"])
        expected.extend([step,step+"-result"])
    expected.extend(["session_closed","receipt","pcb_format"])
    ensure(actual==expected,"调用、预检、保存或重开顺序异常")
    ensure(sessions[0]==sessions[1]!=sessions[2]==sessions[3],"回收会话不匹配")


def route_report(rows):
    from route_loop import (SPEC, geometry, PATHS, endpoints as check_pads, clean,
                            compare as compare_loop, check_receipt)
    entries=[r for r in rows if "result" in r and "step" in r]
    expected=["before-sch","before-pcb","initial-geometry","trial","trial-check","rest","save",
              "after","drc","reopen-sch","reopen-pcb","reopened","again-drc"]
    header,=[r for r in rows if "initial_files" in r]
    version=header.get("route_version",1)
    ensure(type(version) is int and version in (1,2,3),"未知布线证据版本")
    from switch_loop import require_clean_erc, BUILD
    from footprint_probe import require_layer
    from route_loop import RED_PATHS
    led=header["led"] if version==3 else "C2290"
    ensure(led in ("C2286","C2290"), "未知布线料号")
    spec,paths=(PARTS,RED_PATHS) if led=="C2286" else (SPEC,PATHS)
    if version==3:
        ensure(header["build"]==BUILD and all(type(r.get("exit_code")) is int and r["exit_code"]==0
               for r in rows if "command" in r),"构建异常或存在失败命令")
        for phase in ("before","reopen"):
            expected.insert(expected.index(phase+"-pcb"),phase+"-erc")
            if led=="C2286":
                expected.insert(expected.index(phase+"-pcb"),phase+"-layer")
        pre,=[r for r in rows if r.get("event")=="template_profile"]
        ensure(pre["files"]==header["initial_files"] and format_details(pre["report"])[0]==0
               and rows.index(pre)<rows.index(header),"模板预检不完整")
        if led=="C2286":
            ensure(pre["original"]==pre["files"],"同步后的模板不应被修改")
    if version>=2:
        expected.insert(expected.index("save"),"before-save-pcb")
    ensure([r["step"] for r in entries]==expected,"回读链不完整")
    results={r["step"]:r["result"] for r in entries}
    if version==3:
        route_timeline(rows,expected,header["initial_files"])
        for phase in ("before","reopen"):
            ensure(results[phase+"-sch"]["ready"]["ok"] is True,"原理图未就绪")
            require_clean_erc(results[phase+"-erc"])
            if led=="C2286":
                require_layer(results[phase+"-layer"])
        ensure(type(results["rest"]["remaining"]) is int and results["rest"]["remaining"]==0 and
               results["rest"]["more"] is False,"保存前飞线证据异常")
    ensure([r["event"] for r in rows if r.get("event") in {"session_opened","session_closed"}]
           ==["session_opened","session_closed"]*2,"会话回收证据不完整")
    ensure(all(r["other_sessions_unchanged"] is True for r in rows if r.get("event")=="session_closed"),
           "其他会话变化")
    original,reopened=[r["project"] for r in rows if r.get("step") in ("initial","reopen") and "project" in r]
    ensure(original==reopened and original["ready"] is True,"身份变化")
    initial,=[r["initial_files"] for r in rows if "initial_files" in r]
    saved,=[r["saved_files"] for r in rows if "saved_files" in r]
    index,=[k for k in initial if k.endswith(".eprj3")]
    changes={k for k in initial if initial[k]!=saved.get(k)}
    ensure(initial.keys()==saved.keys() and "pcb/PCB1.epcb2" in changes and changes<={"pcb/PCB1.epcb2",index},
           "文件范围变化")
    ensure(results["save"] is True and results["before-sch"]["netlist"]==results["reopen-sch"]["netlist"]
           and results["before-pcb"]==results["reopen-pcb"],"重开器件变化")
    if version>=2:
        ensure(results["before-save-pcb"]==results["before-pcb"],"保存前器件或网表变化")
    check_pads(results["reopen-pcb"],paths)
    receipt=compare_loop(original["project"],digest(saved),results["reopen-sch"]["netlist"],
                         results["reopen-pcb"],spec)
    proof,=[r for r in rows if "receipt" in r]
    same_implementation=check_receipt(proof["receipt"],receipt)
    start=results["initial-geometry"]
    ensure(start["remaining"]==4 and start["more"] is False and not start["lines"] and not start["outlines"],"起点")
    for step in ("trial","trial-check"):
        geometry(results[step],{"SW_OUT":paths["SW_OUT"]})
    ensure(results["trial-check"]["remaining"]==3 and results["trial-check"]["more"] is False,"试线变化")
    for step in ("rest","after","reopened"):
        geometry(results[step],paths)
    passed=clean(results["after"],results["drc"]) and clean(results["reopened"],results["again-drc"])
    ensure(proof["passed"] is passed,"DRC 回执异常")
    check=rows[-1]
    ensure(check.get("event")=="pcb_format" and check["files"]==saved
           and not any(r.get("event")=="pcb_format" for r in rows[:-1]),"缺少唯一同版格式结果")
    errors,known=format_details(check["report"])
    valid=errors==0
    return dict(source="route-log",before_save_checked=version>=2,led=led,erc_checked=version==3,same_implementation=same_implementation,
                status="matched" if passed and valid else "blocked",
                pcb_format=valid,errors=errors,electrical=passed,preference_and_display=known,
                warnings=check["report"]["summary"]["warning"],info=check["report"]["summary"]["info"],
                segments=len(results["reopened"]["lines"]),remaining=results["reopened"]["remaining"],
                physical=len(results["reopen-pcb"]["components"]),write_authorized=False,stage_approved=False)


def seed_report(rows):
    """只重算 C2286 已关闭副本的日志；不执行脚本，不推定布线或 DRC。"""
    from footprint_probe import require_layer
    from switch_loop import BUILD, require_empty_pcb, require_clean_erc, compare
    from route_loop import check_receipt
    steps = ["read-sch","erc","empty","inspect-layer","eco","after","save",
             "reopen-sch","reopen-erc","reopen-pcb","reopen-layer"]
    events = ["preflight","pcb_format","session_opened","session_closed",
              "session_opened","session_closed","pcb_format"]
    timeline = []
    for row in rows:
        if "command" in row:
            ensure(row.get("exit_code") == 0, "记录包含失败命令")
        if "event" in row and row["event"] != "session_verified":
            timeline.append(row["event"])
        if "step" in row and not re.fullmatch("(initial|reopen)-project-[0-9]+", row["step"]):
            timeline.append(row["step"] + ("-result" if "result" in row else ""))
    pairs = [v for s in steps for v in (s, s+"-result")]
    ensure(timeline == events[:3]+["initial"]+pairs[:14]+events[3:5]+["reopen"]+pairs[14:]+events[5:],
           "同步、保存或重开顺序不符")
    ensure(rows[0]["build"] == BUILD and rows[-1].get("event") == "pcb_format", "构建或终态不符")
    opened = [r["session"] for r in rows if r.get("event") == "session_opened"]
    closed = [r["session"] for r in rows if r.get("event") == "session_closed"
              and r["other_sessions_unchanged"] is True]
    ensure(opened == closed and len(set(opened)) == 2, "回收证据不足")
    first, second = [r["project"] for r in rows if "project" in r]
    ensure(first == second and first["ready"] is True, "工程或文档变化")
    project = first["project"]
    initial = rows[0]["initial"]
    saved, = [r["saved_files"] for r in rows if "saved_files" in r]
    index, = [k for k in initial if k.endswith(".eprj3")]
    ensure(initial.keys() == saved.keys() and {k for k in saved if saved[k] != initial[k]}
           == {index,"pcb/PCB1.epcb2"}, "保存范围异常")
    check_preflight(rows,initial)
    checks = [r for r in rows if r.get("event") == "pcb_format"]
    for check, files in zip(checks, (initial,saved), strict=True):
        ensure(check["files"] == files and format_details(check["report"])[0] == 0, "PCB 格式未通过")
    results = {r["step"]:r["result"] for r in rows if "result" in r}
    require_empty_pcb(results["empty"], project)
    for key in ("inspect-layer","reopen-layer"):
        require_layer(results[key])
    for key in ("erc","reopen-erc"):
        require_clean_erc(results[key])
    sch = results["read-sch"]["netlist"]
    board = results["after"]
    ensure(results["eco"]["imported"] is True and results["save"] is True and
           sch == results["reopen-sch"]["netlist"] and board == results["reopen-pcb"], "工程重开不一致")
    proof, = [r for r in rows if "receipt" in r]
    same = check_receipt(proof["receipt"], compare(project,digest(saved),sch,board))
    ensure(proof["erc_clean"] is True, "ERC 回执异常")
    return dict(source="seeded-log",status="matched",same_implementation=same,eco_count=1,
                layer=71,physical=len(board["components"]),pcb_format=True,erc_clean=True,
                drc_checked=False,write_authorized=False,stage_approved=False)


def replay(sample):
    if not sample.startswith(("eda-route-","eda-seeded-")):
        return incident(sample)
    ensure(re.fullmatch("eda-(route|seeded)-[a-z0-9_-]+",sample),"目录异常")
    path=ROOT/sample/"evidence.jsonl"
    ensure(path.resolve(strict=True)==path and path.stat().st_size<8000000,"路径异常")
    raw=path.read_bytes()
    rows=[decode(line) for line in raw.decode("utf8").splitlines()]
    result=seed_report(rows) if sample.startswith("eda-seeded-") else route_report(rows)
    source_check(path.parent,rows[-1]["files"])
    from live_readback import files, hashes
    from template_profile import verify_links
    fixture,=path.parent.glob("Lab-*/*.eprj3")
    snapshot=files(fixture.parent)
    state,=[r["project"] for r in rows if r.get("step")=="initial"]
    verify_links(snapshot,fixture.name,state)
    ensure(hashes(snapshot)==rows[-1]["files"], "跨文档核验期间文件变化")
    result["links_checked"]=True
    ensure(raw==path.read_bytes(),"日志变化")
    return result


def validate_prefix(prefix):
    ensure(isinstance(prefix,str) and (not prefix or re.fullmatch("[A-Z][A-Z0-9]{0,7}_",prefix)),
           "命名前缀不符合格式")
    return prefix


def validate_name(name,prefix):
    validate_prefix(prefix)
    ensure(isinstance(name,str) and name.startswith(prefix) and len(name)>len(prefix),
           "不满足命名前缀")
    ensure(isinstance(name,str) and re.fullmatch("[A-Z][A-Z0-9_]{0,23}",name)
           and name not in NETS, "请使用未占用的大写英文网络名")


def simulation(name="SWITCHED", fault=False, *, prefix=""):
    validate_name(name,prefix)
    def bundle(nets):
        target=dict(project="SIM-4",baseline=digest(nets),scope="four-nets")
        def snap(role):
            return dict(target,role=role,complete=True,in_flight=False,nets=deepcopy(nets))
        return dict(tool="nets.compare",task="SIM-rename",purpose="单网改名核验"+(" 前缀 "+prefix if prefix else ""),target=target,
                    inputs=dict(intent=dict(snap("intent"),fixed_names=list(nets)),
                                schematic=snap("schematic"),pcb=snap("pcb")))
    old=bundle(NETS)
    previous=execute(old,prepare(old))
    ensure(previous["status"]=="matched","原基线未通过")
    changed=deepcopy(NETS)
    changed[name]=changed.pop("SW_OUT")
    current=bundle(changed)
    if fault:
        current["inputs"]["pcb"]["nets"]["LED_A"][0][1]="9"
    request=prepare(current)
    try:
        execute(current,previous["request"])
    except Rejected:
        pass
    else:
        raise Rejected("旧请求未失效")
    result=execute(current,request)
    return dict(source="SIM",status=result["status"],prefix=prefix,renamed=["SW_OUT",name],
                locked=["VIN","LED_A","RETURN"],old_request_rejected=True,
                detail=result["detail"],write_authorized=False,stage_approved=False)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--sample")
    mode.add_argument("--simulate")
    args=parser.parse_args()
    report=replay(args.sample) if args.sample else simulation(args.simulate)
    print(json.dumps(report,ensure_ascii=False))
    sys.exit(0 if report["status"]=="matched" else 2)
