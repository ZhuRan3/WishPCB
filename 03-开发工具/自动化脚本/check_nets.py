"""只读比较独立连接意图、原理图及 PCB 端点分组。仅限一引脚对应一焊盘。"""
from pathlib import Path
import argparse
import json
import sys

from reconcile_batch import load, require, label


TARGET = ("project", "baseline", "scope")
_COMMON = frozenset((*TARGET, "role", "nets", "complete", "in_flight"))
SNAPSHOTS = {"intent": _COMMON | {"fixed_names"}, "schematic": _COMMON, "pcb": _COMMON}


def normalize(data, role):
    require(isinstance(data, dict) and data.keys() == SNAPSHOTS[role],
            role + " 快照字段不符，须核对上游状态及输入来源")
    require(data.get("role") == role, f"预期 {role} 快照")
    require(data.get("complete") is True and data.get("in_flight") is False,
            role + " 未完整回读或仍有在途操作")
    nets = data.get("nets")
    require(isinstance(nets, dict) and nets, role + " 空网络表")
    owners = {}
    groups = {}
    for name, pins in nets.items():
        require(label(name) and isinstance(pins, list) and len(pins) >= 2,
                f"{role} 网络缺少有效端点对：{name}")
        for pair in pins:
            require(isinstance(pair, list) and len(pair) == 2 and all(map(label, pair)),
                    f"{role} 端点需为两个字符串")
            key = tuple(pair)
            require(key not in owners, f"{role} 重复端点 {key}")
            owners[key] = name
        groups[name] = frozenset(map(tuple, pins))
    return groups, owners


def compare(plan, sch, pcb):
    require(all(isinstance(item, dict) for item in (plan, sch, pcb)), "快照必须为对象")
    for field in TARGET:
        value = plan.get(field)
        require(label(value) and value == sch.get(field) == pcb.get(field),
                field + " 缺失或不一致")
    groups, expected = normalize(plan, "intent")
    fixed = plan.get("fixed_names")
    require(isinstance(fixed, list) and all(label(n) and n in groups for n in fixed),
            "须列出名称固定的网络，允许显式空列表")
    results = {}
    for role, data in (("schematic", sch), ("pcb", pcb)):
        actual, seen = normalize(data, role)
        conflicts = {}
        for name, pins in groups.items():
            targets = sorted({seen[k] for k in pins if k in seen})
            if len(targets) != 1 or actual[targets[0]] != pins or (name in fixed and targets != [name]):
                conflicts[name] = {"observed": targets, "absent": sorted(pins - seen.keys()),
                                   "extra": sorted(set().union(*(actual[t] for t in targets)) - pins)}
        results[role] = dict(conflicts=conflicts, unexpected=sorted(seen.keys()-expected.keys()))
    return dict(match=all(not any(r.values()) for r in results.values()), **results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for label_name in ("intent", "schematic", "pcb"):
        parser.add_argument(label_name, type=Path)
    args = parser.parse_args()
    try:
        result = compare(*(load(path) for path in (args.intent, args.schematic, args.pcb)))
    except (ValueError, OSError) as error:
        sys.exit("输入拒绝：" + str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["match"] else 2)
