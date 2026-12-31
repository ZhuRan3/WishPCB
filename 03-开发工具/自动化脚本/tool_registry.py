"""按工作流和专项查找原生技能、只读工具。仅返回描述，不运行候选程序。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from typing import NamedTuple

from rule_catalog import ROOT, read
from rule_context import SKILLS, TOPICS, assemble

ROADMAP = SKILLS.with_name("Skill发展路线图.md")
AUTO = SKILLS.parent / "自动化脚本"
EDA = SKILLS.parent / "嘉立创EDA-CLI"


class Tool(NamedTuple):
    path: Path
    args: str
    skill: str
    scope: str
    trigger: str
    dependencies: tuple = ()


# 仅显式登记受限子命令，不从说明文档拼装可执行命令。
TOOLS = {
    "workspace.check": Tool(AUTO/"workspace.py", "Check-Workspace --level=L1", "S01",
                            "入口结构检查，不代替专业验收", "H01 H10"),
    "skills.check": Tool(AUTO/"workspace.py", "Test-SkillInventory", "S01",
                         "核对已安装技能索引", "H01 workflow"),
    "docs.check": Tool(AUTO/"workspace.py", "Test-Documentation", "S17",
                       "检查本地 Markdown 链接", "H07 H11 workflow"),
    "task.recover": Tool(AUTO/"task_control.py", "recover <正式项目>", "S01",
                         "主控只读恢复，仍须核对现场", "H01 H10", (AUTO/"workspace.py",)),
    "task.audit": Tool(AUTO/"task_control.py", "audit <正式项目>", "S17",
                       "主控审计已有正式项目，不自动签收", "H07 H09 H11", (AUTO/"workspace.py",)),
    "rules.lookup": Tool(AUTO/"rule_catalog.py", "<编号> --json", "S01",
                         "定位主条款与专项补充", "*"),
    "rules.context": Tool(AUTO/"rule_context.py", "<事件> <专项...>", "S01",
                          "装配工作空间依据，不含项目授权", "*", (AUTO/"rule_catalog.py",)),
    "session.replay": Tool(AUTO/"rule_check.py", "B09-004 <双会话样例目录>", "S17",
                           "仅器件实验历史回放，不能证明现场身份", "verify cli",
                           (AUTO/"rule_catalog.py", AUTO/"reconcile_batch.py")),
    "batch.compare": Tool(AUTO/"reconcile_batch.py", "<计划.json> <回读.json>", "S07",
                          "离线创建差集，不执行补写", "H05 H06 cli"),
    "request.prepare": Tool(AUTO/"tool_request.py", "prepare <本地快照包>", "S17",
                            "仅准备离线比较请求，不运行工程工具", "H06 H07 verify",
                            (AUTO/"check_nets.py", AUTO/"reconcile_batch.py", AUTO/"rule_catalog.py",
                             AUTO/"rule_context.py", AUTO/"tool_registry.py")),
    "batch.review": Tool(AUTO/"readback_review.py", "<前快照包> <旧回执> <后快照包>", "S07",
                         "同计划、前次部分匹配的双快照复核，不补写", "H06 H10 cli",
                         (AUTO/"tool_request.py", AUTO/"check_nets.py", AUTO/"reconcile_batch.py",
                          AUTO/"rule_catalog.py", AUTO/"rule_context.py", AUTO/"tool_registry.py")),
    "nets.compare": Tool(AUTO/"check_nets.py", "<意图.json> <原理图.json> <PCB.json>", "S13",
                         "离线端点比较，仅适用一引脚对应一焊盘", "pcb schematic verify",
                         (AUTO/"reconcile_batch.py",)),
    "exports.inspect": Tool(EDA/"单网导出核验.py", "<实验目录>", "S13",
                            "只核验双器件顶层单网候选文件，不生成制造包", "verify release",
                            (EDA/"器件核验.py", AUTO/"check_nets.py", AUTO/"reconcile_batch.py")),
    "eda.sessions": Tool(EDA/"live_session.py", "", "S07",
                         "仅汇总本机清单，未保存状态未知，不打开工程", "cli",
                         (EDA/"eda_execution.py", AUTO/"reconcile_batch.py")),
    "eda.discover": Tool(EDA/"eda_execution.py", "discover <S10|S11|S12|S13>", "S07",
                         "需另核 CLI 版本和权限，仅探测接口，不绘制工程", "cli schematic pcb verify"),
}


def inventory(root):
    indexed = {}
    for line in read(root, SKILLS).splitlines():
        if not line.startswith("|S"):
            continue
        match = re.match(r"^\|(S\d\d)\|\[[^\]]+\]\(\.\./\.agents/skills/([a-z0-9-]+)/SKILL\.md\)\|", line)
        if not match or match[1] in indexed or match[2] in indexed.values():
            raise ValueError("技能索引格式或唯一性异常")
        indexed[match[1]] = match[2]
    result = {}
    names = set()
    for line in read(root, ROADMAP).splitlines():
        if not line.startswith("|S"):
            continue
        cells = line.strip("|").split("|")
        if len(cells) != 5:
            raise ValueError("路线图格式变化")
        code, _, name, title, status = cells
        if (not re.fullmatch(r"S\d\d", code) or not re.fullmatch("[a-z0-9-]+", name)
                or code in result or name in names or status not in {"计划中", "试运行"}):
            raise ValueError("路线图编号、名称或状态异常")
        names.add(name)
        if indexed.get(code) != (name if status == "试运行" else None):
            raise ValueError(f"{code} 路线图与可调用索引冲突")
        item = dict(name=name, title=title, status=status)
        if status == "试运行":
            path = Path(".agents/skills") / name / "SKILL.md"
            text = read(root, path)
            header = text.split("\n---\n", 1)
            if (len(header) != 2 or not header[0].startswith("---\n")
                    or re.findall("^name: (.+)$", header[0], re.M) != [name]
                    or not header[1].strip()):
                raise ValueError(f"{code} 技能身份或正文异常")
            item.update(path=path.as_posix(), sha256=sha256(text.encode()).hexdigest())
        result[code] = item
    if not indexed or indexed.keys() - result.keys():
        raise ValueError("可调用索引为空或路线图缺项")
    return result


def discover(event=None, topics=(), root=ROOT):
    root = root.resolve()
    if bool(event) != bool(topics):
        raise ValueError("按任务发现时同时提供事件和专项")
    skills = inventory(root)
    context = assemble(event, topics, root) if event else None
    sources = {s["path"]: s["sha256"] for s in context["sources"]} if context else {}
    tags = set(topics) | {event, "*"}
    tools = {}
    for key, tool in TOOLS.items():
        if context and not tags.intersection(tool.trigger.split()):
            continue
        if skills.get(tool.skill, {}).get("status") != "试运行":
            raise ValueError(f"{key} 关联的试运行技能缺失")
        hashes = {}
        state = "present"
        for path in (tool.path, *tool.dependencies):
            try:
                source = read(root, path)
                if not source.strip():
                    raise ValueError("空入口")
                hashes[path.as_posix()] = sha256(source.encode()).hexdigest()
            except (ValueError, OSError, RuntimeError):
                state = "unavailable"
                hashes[path.as_posix()] = None
        tools[key] = dict(path=tool.path.as_posix(), arguments=tool.args, skill=tool.skill,
                          scope=tool.scope, files=hashes, state=state)
    for code, item in skills.items():
        if item.get("path") in sources and sources[item["path"]] != item["sha256"]:
            raise ValueError(f"{code} 加载中来源变化")
    selected = {code: item for code, item in skills.items()
                if not context or item.get("path") in sources or
                any(t["skill"] == code for t in tools.values())}
    return dict(event=event, topics=sorted(set(topics)), context_digest=context and context["digest"],
                instruction=context and context["instruction"],
                skills=selected, tools=tools, write_authorized=False,
                limits="present 仅表示所列源码存在。未执行工具、核对运行环境或授权。关联技能按需另读。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", help="H01 至 H12，配合 --topic 使用")
    parser.add_argument("--topic", action="append", choices=sorted(TOPICS), default=[])
    parser.add_argument("--find", help="精确查询工具名或技能号，缺失或计划中返回 2")
    args = parser.parse_args()
    try:
        data = discover(args.event, args.topic)
        if args.find is not None:
            if args.find not in data["skills"] and args.find not in data["tools"]:
                raise ValueError("当前范围未登记该能力")
            data["tools"] = {k:v for k,v in data["tools"].items() if k == args.find or v["skill"] == args.find}
            data["skills"] = {k:v for k,v in data["skills"].items()
                              if k == args.find or any(t["skill"] == k for t in data["tools"].values())}
        print(json.dumps(data, ensure_ascii=False, indent=2))
        if any(v["state"] != "present" for v in data["tools"].values()):
            return 2
        if args.find and data["skills"].get(args.find, {}).get("status") == "计划中":
            return 2
    except (ValueError, OSError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
