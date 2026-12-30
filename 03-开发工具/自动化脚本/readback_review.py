"""核对同一创建批次的前后两次离线回读，复算旧回执，不写工程。"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

from tool_request import Rejected, decode, digest, ensure, execute, prepare


def review(before, receipt, after):
    ensure(before.get("tool") == after.get("tool") == "batch.compare", "仅支持创建批次")
    previous = execute(before, receipt.get("request"))
    ensure(digest(previous) == digest(receipt), "旧回执无法由原始输入复算")
    ensure(previous["status"] == "partial", "仅接续存在缺失且无冲突的批次")
    for key in ("task", "purpose", "target"):
        ensure(before[key] == after.get(key), "任务、目的或工程基线变化，须重新核对")
    new_request = prepare(after)
    ensure(digest(before["inputs"]["plan"]) == digest(after["inputs"]["plan"]),
           "原计划变化，禁止用缩减的目标结案")
    for key in ("context", "implementation"):
        ensure(previous["request"][key] == new_request[key], "依据变化，停止接续")
    current = execute(after, new_request)
    old, new = previous["detail"], current["detail"]
    retained = set(old["matched"]) & set(new["matched"])
    lost = sorted(set(old["matched"]) - retained)
    gained = sorted(set(new["matched"]) - set(old["matched"]))
    state = "blocked" if lost else current["status"]
    if state == "partial" and not gained:
        state = "unchanged"
    return dict(status=state, previous_receipt=digest(receipt), latest=current,
                previous_count=len(old["matched"]), retained_count=len(retained),
                gained=gained, lost=lost, missing=new["missing"],
                write_authorized=False, stage_approved=False,
                limits="仅比较声明范围内两次快照。未证明真实写入、物理正确性或时序。")


def demo():
    rows = [dict(key=f"LED{i+1}", x=str(i%8*10), y=str(i//8*10), net=f"D{i}") for i in range(64)]
    target = dict(project="SIM-64", document="PCB", baseline="RevA", batch="B1", unit="mm")
    first = dict(task="SIM-READBACK", purpose="合成灯阵差集", tool="batch.compare", target=target,
                 inputs=dict(plan=dict(target, objects=rows),
                             observed=dict(target, complete=True, in_flight=False, objects=rows[:40])))
    last = deepcopy(first)
    last["inputs"]["observed"]["objects"] = list(reversed(rows))
    receipt = execute(first, prepare(first))
    try:
        execute(last, receipt["request"])
    except Rejected:
        pass
    else:
        raise Rejected("旧请求未被拒绝")
    result = review(first, receipt, last)
    ensure(result["retained_count"] == 40 and len(result["gained"]) == 24 and
           result["status"] == "matched", "合成回读结果不符")
    return dict(simulated=True, previous_request_rejected=True, **result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("files", nargs="*", type=Path, help="前快照包 旧回执 后快照包")
    args = parser.parse_args()
    try:
        if args.demo:
            ensure(not args.files, "演示不能混用外部文件")
            result = demo()
        else:
            ensure(len(args.files) == 3, "请提供前快照包、旧回执和后快照包")
            originals = [p.read_bytes() for p in args.files]
            result = review(*(decode(raw.decode("utf-8-sig")) for raw in originals))
            ensure(all(p.read_bytes() == raw for p, raw in zip(args.files, originals)), "输入在复核期间变化")
        code = {"matched": 0, "partial": 1, "unchanged": 1, "blocked": 2}[result["status"]]
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, OverflowError) as exc:
        result = dict(status="rejected", write_authorized=False, stage_approved=False,
                      reason=str(exc) if isinstance(exc, Rejected) else "输入、工具或来源校验失败")
        code = 2
    print(json.dumps(result, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
