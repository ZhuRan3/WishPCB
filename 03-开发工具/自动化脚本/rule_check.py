"""只读规则检查器。核对指定双会话样例的历史记录，不接入 EDA 或写入授权。"""
import argparse
import json
from pathlib import Path
import re
import sys

from reconcile_batch import load, require, unique
from rule_catalog import ROOT, catalog


def identity_replay(folder):
    fixtures = list(folder.glob("*/*.eprj3"))
    require(len(fixtures) == 1 and fixtures[0].is_file(), "隔离工程文件缺失或不唯一")
    fixture = fixtures[0]
    require(fixture.parent.name == fixture.stem and load(fixture).get("name") == fixture.stem,
            "工程索引名与目录或文件名不一致")
    nets = {side: load(folder / f"{side}-netlist.json") for side in ("sch", "pcb")}
    stages = ("initial", "reopened")
    reads = ("read-sch", "read-pcb", "reopen-sch", "reopen-pcb")
    cycle = 0
    active = None
    checked = False
    seen = set()
    original = None
    with (folder / "evidence.jsonl").open(encoding="utf-8-sig") as log:
        for number, line in enumerate(log, 1):
            row = json.loads(line, object_pairs_hook=unique)
            require(isinstance(row, dict), f"第 {number} 行格式错误")
            event, step = row.get("event"), row.get("step")
            require(event != "failure", f"第 {number} 行存在失败记录")
            if event == "session_opened":
                require(active is None and cycle < 2 and row.get("session") == f"lab-{cycle+1}",
                        f"第 {number} 行会话重叠、重复或顺序错误")
                require(row.get("fixture") == fixture.name, "打开的目标工程不符")
                active = row["session"]
                checked = False
            elif event == "session_verified":
                require(active and row.get("session") == active and row.get("fixture") == fixture.name,
                        f"第 {number} 行会话或工程核验不符")
                checked = True
            elif event == "session_closed":
                require(active and row.get("session") == active and checked and
                        row.get("other_sessions_unchanged") is True, "回收身份或其他会话保护证据不符")
                require(stages[cycle] in seen and set(reads[2*cycle:2*cycle+2]) <= seen,
                        "回收前缺少工程身份或双侧网表")
                active = None
                checked = False
                cycle += 1
            elif event is not None:
                raise ValueError(f"第 {number} 行未知事件，需复核日志版本")
            elif step in stages:
                require(active and checked and step == stages[cycle] and step not in seen,
                        "工程身份记录缺少会话核验、重复或错序")
                info = row.get("project")
                require(isinstance(info, dict) and info.get("ready") is True, "工程身份未就绪")
                ids = tuple(info.get(k) for k in ("project", "sch", "pcb"))
                require(all(isinstance(v, str) and re.fullmatch(r"[0-9a-f]{%d}" % size, v)
                            for v, size in zip(ids, (64, 16, 16))) and ids[1] != ids[2],
                        "样例工程、图页或 PCB 标识缺失、格式错误或混用")
                require(original is None or ids == original, "重开后工程或文档身份变化")
                require(all(net.get("projectId") == ids[0] for net in nets.values()),
                        "工程与网表 projectId 不符")
                original = ids
                seen.add(step)
                checked = False
            elif step in reads and "result" in row:
                require(active and checked and stages[cycle] in seen and step not in seen and
                        step in reads[2*cycle:2*cycle+2], "网表回读重复、未核验或会话错误")
                side = step.split("-")[-1]
                result = row["result"]
                require(isinstance(result, dict) and result.get("netlist") == nets[side],
                        f"{step} 与对应网表文件不一致")
                seen.add(step)
                checked = False
    require(cycle == 2 and active is None, "双会话证据不完整")
    return {"sessions": cycle, "netlist_reads": len(reads)}


# 静态绑定已审阅的来源和条文版本。不得从输入证据或当前原文自动刷新预期摘要。
CHECKS = {
    "B09-004": {
        "source": "01-管理与规范/嘉立创EDA-CLI操作规范.md",
        "sha256": "09a833ecf0401f97d437ee63eef56a315fadf718fd67e0bc2e8c64e44435f905",
        "scope": "器件实验双会话离线回放，核对别名、工程、文档和网表一致性",
        "check": identity_replay,
    }
}


def evaluate(code, folder, root=ROOT):
    report = dict(rule=code, status="unbound", write_authorized=False,
                  limits="未核实时会话、对象范围、未保存差异、写入权、恢复条件或日志真实性")
    binding = CHECKS.get(code)
    if not binding:
        report["reason"] = "没有关联检查器"
        return report
    report.update(scope=binding["scope"], expected_sha256=binding["sha256"], status="review")
    try:
        rule = catalog(root).get(code)
        require(rule is not None, "条款缺失")
        report.update(source=rule["path"], sha256=rule["sha256"])
        require(rule["path"] == binding["source"] and rule["sha256"] == binding["sha256"]
                and not rule["supplements"], "条款来源或内容变化，需复核关联")
        report["status"] = "inconsistent"
        report["observed"] = binding["check"](folder)
        report["status"] = "consistent"
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError):
        report["reason"] = "所需文件缺失、不可读或格式异常"
    except ValueError as exc:
        report["reason"] = str(exc)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("code")
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    report = evaluate(args.code, args.folder)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "consistent" else 2


if __name__ == "__main__":
    sys.exit(main())
