"""受管离线请求。宿主选择输入和只读范围，调用方只能回传当前请求。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

import check_nets
import reconcile_batch
from reconcile_batch import label, unique
from tool_registry import TOOLS, discover
from rule_catalog import read, ROOT

GATE = Path(__file__).resolve().relative_to(ROOT)


# 常驻核验台不能把启动后更新的源码当作进程已加载的实现。
def startup_files():
    entry = TOOLS["request.prepare"]
    try:
        return {path.as_posix(): sha256(read(ROOT, path).encode()).hexdigest()
                for path in (GATE, *entry.dependencies)}
    except (OSError, ValueError, RuntimeError):
        return None


STARTUP_FILES = startup_files()


# 只调用显式导入的纯比较函数，注册表中的路径或参数从不作为命令执行。
PROFILES = {
    "batch.compare": ("H06", ("cli", "verify"), ("plan", "observed"),
                      ("project", "baseline", "document", "batch", "unit")),
    "nets.compare": ("H07", ("schematic", "pcb", "verify"), ("intent", "schematic", "pcb"),
                     ("project", "baseline", "scope")),
}


def reject_constant(value):
    raise ValueError("输入必须是标准 JSON")


def decode(raw):
    value = json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant)
    ensure(isinstance(value, dict), "需要 JSON 对象")
    return value


def digest(value):
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return sha256(raw.encode("utf8")).hexdigest()


class Rejected(ValueError):
    """可安全返回给调用方的固定诊断。"""


def ensure(condition, message):
    if not condition:
        raise Rejected(message)


def prepare(bundle):
    """宿主提供独立预期和已获准读取的快照。摘要不是授权凭据。"""
    ensure(isinstance(bundle, dict) and set(bundle) == {"task", "purpose", "tool", "target", "inputs"},
            "宿主输入字段不符")
    tool = bundle["tool"]
    ensure(label(tool) and tool in PROFILES, "未接入的工具")
    ensure(label(bundle["task"]) and label(bundle["purpose"]), "缺少任务或目的")
    event, topics, roles, fields = PROFILES[tool]
    target, inputs = bundle["target"], bundle["inputs"]
    ensure(isinstance(target, dict) and set(target) == set(fields) and all(map(label, target.values())),
            "预期工程范围不完整")
    ensure(isinstance(inputs, dict) and set(inputs) == set(roles), "输入角色不符")
    for role in roles:
        snapshot = inputs[role]
        ensure(isinstance(snapshot, dict) and all(snapshot.get(k) == v for k, v in target.items()),
                "快照与宿主目标不一致")
        # 不忽略未解释的上游状态、执行结果或授权字段。
        expected = set(fields)
        if tool == "batch.compare":
            expected.add("objects")
        else:
            expected.update(("role", "nets"))
            if role == "intent":
                expected.add("fixed_names")
        if role != "plan":
            expected.update(("complete", "in_flight"))
        ensure(set(snapshot) == expected, "快照字段与角色不符，须核对上游状态及输入来源")
        if role != "plan":
            ensure(snapshot.get("complete") is True and snapshot.get("in_flight") is False,
                    "快照未完整回读或仍有在途操作")
        if tool == "nets.compare":
            ensure(snapshot.get("role") == role, "网表角色错位")
    registry = discover(event, topics)
    gate = registry["tools"].get("request.prepare")
    audit = registry["skills"].get("S17")
    ensure(gate and gate.get("state") == "present" and gate.get("path") == GATE.as_posix()
           and gate.get("skill") == "S17" and audit and audit.get("status") == "试运行",
           "受管入口或审计技能不可用")
    ensure(STARTUP_FILES and gate.get("files") == STARTUP_FILES,
           "受管入口或依赖已变化，请核对来源并重启宿主")
    entry = registry["tools"].get(tool)
    ensure(entry and entry["state"] == "present", "入口或依赖不可用")
    skill = registry["skills"][entry["skill"]]
    ensure(skill["status"] == "试运行", "技能状态不符")
    return dict(version="1", tool=tool, task=bundle["task"], event=event,
                context=registry["context_digest"], input_digest=digest(bundle),
                implementation=digest([entry, skill, gate, audit]), operation="offline.compare")


def execute(bundle, request):
    """每次执行前后重新核对。输出仅报告本次比较范围内的结果。"""
    current = prepare(bundle)
    ensure(isinstance(request, dict) and request == current, "请求字段、上下文、工具或输入已变化")
    inputs = bundle["inputs"]
    if current["tool"] == "batch.compare":
        detail = reconcile_batch.compare(inputs["plan"], inputs["observed"])
        state = detail["status"]
    elif current["tool"] == "nets.compare":
        detail = check_nets.compare(inputs["intent"], inputs["schematic"], inputs["pcb"])
        state = "matched" if detail["match"] else "blocked"
    else:
        raise Rejected("未实现的执行入口")
    ensure(prepare(bundle) == current, "比较期间基线变化，结果失效")
    return dict(status=state, request=current, detail=detail, result_digest=digest(detail),
                write_authorized=False, stage_approved=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("bundle", type=Path, help="由本地操作者指定的只读 JSON 快照包")
    args = parser.parse_args()
    try:
        bundle = decode(args.bundle.read_text(encoding="utf-8-sig"))
        if args.action == "prepare":
            result = prepare(bundle)
        else:
            request = decode(sys.stdin.buffer.read().decode("utf-8-sig"))
            result = execute(bundle, request)
            ensure(digest(decode(args.bundle.read_text(encoding="utf-8-sig"))) == request["input_digest"],
                   "宿主快照包已变化，结果失效")
        rc = 0 if args.action == "prepare" else {"matched": 0, "partial": 1, "blocked": 2}[result["status"]]
        print(json.dumps(result, ensure_ascii=False))
        return rc
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, OverflowError) as error:
        # 不回显文件路径、原始对象、提示文字或 Python 异常。
        print(json.dumps(dict(status="rejected", write_authorized=False, stage_approved=False,
                              reason=str(error) if isinstance(error, Rejected) else "输入、工具或来源校验失败"), ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
