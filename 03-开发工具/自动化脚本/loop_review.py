"""四网离线核验。实测超时日志只能报告阻断，独立 SIM 可比较改名前后。"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import sys

from tool_request import decode, digest, execute, prepare, Rejected, ensure
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"嘉立创EDA-CLI"))
from switch_loop import NETS, ROOT, verify, endpoints


def incident(sample):
    ensure(re.fullmatch(r"eda-(loop|recovery)-[a-z0-9_-]+",sample), "非实验目录名")
    path = ROOT/sample/"evidence.jsonl"
    ensure(path.resolve(strict=True)==path and path.stat().st_size<8000000, "日志路径或大小")
    rows = [decode(line) for line in path.read_text("utf8").splitlines()]
    state, = [r["project"] for r in rows if r.get("step")=="initial"]
    sch, = [r["result"]["netlist"] for r in rows if r.get("step") in ("read-sch","verify-sch") and "result" in r]
    verify(sch,state["project"],"schematic")
    start, = [i for i,r in enumerate(rows) if r.get("step")=="eco"]
    timeout, = [i for i,r in enumerate(rows) if i>start and r.get("command")=="invoke"
                and r.get("error_code")=="REQUEST_TIMEOUT" and r.get("execution_state")=="UNKNOWN_OR_STILL_RUNNING"]
    snapshots = [r for r in rows[timeout+1:] if re.fullmatch("post-eco-[0-9]+",r.get("step","")) and "result" in r]
    ensure(len(snapshots)>=2, "至少两次独立回读")
    ensure(len({r["step"] for r in snapshots})==len(snapshots), "重复回读编号")
    for row in snapshots:
        raw = row["result"]
        ensure(raw["netlist"]["projectId"]==state["project"], "工程错配")
        ensure(raw["netlist"]["components"]=={}, "非空网表须另行诊断")
        parts = raw["components"]
        ensure(sorted(c["ref"] for c in parts)==["J1","LED1","R1","SW1"], "实体不符")
        for c in parts:
            ensure(all(p["owner"]==c["id"] for p in c["pads"]) and
                   sorted((p["number"],p["net"]) for p in c["pads"])==sorted(endpoints(c["ref"]).items()),
                   "实体端点不符")
    stable = len({digest([r["result"],r["files"]]) for r in snapshots})==1
    ensure(rows==[decode(line) for line in path.read_text("utf8").splitlines()], "日志变化")
    return dict(status="blocked", source="local-log", reason="ECO 超时，实体与网表不一致",
                samples=len(snapshots), stable=stable, physical=4, pads=8, pcb_netlist=0,
                in_flight="unknown", write_authorized=False, stage_approved=False)


def simulation(name="SWITCHED", fault=False):
    ensure(isinstance(name,str) and re.fullmatch("[A-Z][A-Z0-9_]{0,23}",name)
           and name not in NETS, "请使用未占用的大写英文网络名")
    def bundle(nets):
        target=dict(project="SIM-4",baseline=digest(nets),scope="four-nets")
        def snap(role):
            return dict(target,role=role,complete=True,in_flight=False,nets=deepcopy(nets))
        return dict(tool="nets.compare",task="SIM-rename",purpose="单网改名核验",target=target,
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
    return dict(source="SIM",status=result["status"],renamed=["SW_OUT",name],
                locked=["VIN","LED_A","RETURN"],old_request_rejected=True,
                detail=result["detail"],write_authorized=False,stage_approved=False)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--sample")
    mode.add_argument("--simulate")
    args=parser.parse_args()
    report=incident(args.sample) if args.sample else simulation(args.simulate)
    print(json.dumps(report,ensure_ascii=False))
    sys.exit(0 if report["status"]=="matched" else 2)
