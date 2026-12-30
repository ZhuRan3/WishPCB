"""按已有业务事件和专项装配工作空间原文。无项目写入、授权或阶段判定。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from rule_catalog import INDEX, ROOT, LINK, catalog, read

SKILLS = Path("03-开发工具/Skill管理与索引.md")
FLOW = Path(".agents/skills/hardware-workspace/references/硬件研发工作流.md")
BASE = (Path("AGENTS.md"), Path("Architecture.md"), INDEX, Path("项目索引.md"), SKILLS)
# 必读表是现行来源。保留既有六项作为缺失检测，不允许表格损坏后静默缩减。
REQUIRED = {"工作空间管理规范.md", "AI行为边界.md", "AI协作与权限规范.md",
            "项目开发流程.md", "文件命名与归档规范.md", "文档维护规范.md"}
# 选择完整来源文件，保留同文件未编号约束。专项可叠加。
TOPICS = {
    "workflow": ("C01", "B13-005"),
    "definition": ("B01", "B02", "S02"),
    "system": ("B02", "B03", "S09", "S22"),
    "parts": ("B04", "B05", "S05", "S06"),
    "circuit": ("B03", "B04", "B05", "B06", "S05", "S06", "S09"),
    "schematic": ("B07", "S10"),
    "pcb": ("B07-013", "B08", "S11", "S12"),
    "cli": ("B09", "S07"),
    "verify": ("B10", "S08", "S13"),
    "release": ("B10", "B11", "S08"),
    "prototype": ("B12", "S08"),
    "feedback": ("B13", "C09"),
}


def assemble(event, topics, root=ROOT):
    root = root.resolve()
    items = {}
    rules = catalog(root)
    sections = {}

    def include(path, reason):
        if path not in items:
            text = read(root, path)
            if not text.strip():
                raise ValueError(f"空来源 {path}")
            items[path] = dict(path=path.as_posix(), reasons=[], text=text,
                               sha256=sha256(text.encode()).hexdigest())
        if reason not in items[path]["reasons"]:
            items[path]["reasons"].append(reason)
        return items[path]["text"]

    for path in BASE:
        include(path, "入口")
    required = set()
    for line in items[INDEX]["text"].splitlines():
        if line.startswith("|必读|"):
            links = LINK.findall(line)
            if not links:
                raise ValueError("必读行缺少链接")
            for _, name in links:
                if Path(name).name != name or not name.endswith(".md"):
                    raise ValueError("必读来源需复核")
                required.add(name)
                include(INDEX.parent / name, "必读")
    if REQUIRED - required:
        raise ValueError("必读入口缺失 " + ", ".join(sorted(REQUIRED - required)))

    flow = include(FLOW, "工作流")
    rows = [line for line in flow.splitlines() if line.startswith("|" + event + " ")]
    if not re.fullmatch(r"H(?:0[1-9]|1[0-2])", event) or len(rows) != 1:
        raise ValueError("业务事件缺失或不唯一")
    skills = {}
    for code, name in re.findall(r"^\|(S\d\d)\|\[[^\]]+\]\(\.\./(\.agents/skills/[^)]+/SKILL\.md)\)",
                                 items[SKILLS]["text"], re.M):
        if code in skills or ".." in Path(name).parts:
            raise ValueError(f"技能索引冲突 {code}")
        skills[code] = Path(name)

    def select(key, reason):
        if key.startswith("S"):
            if key not in skills:
                raise ValueError(f"技能未登记 {key}")
            include(skills[key], reason + "/" + key)
            return
        matches = [k for k in rules if k == key or k.startswith(key + "-")]
        if not matches:
            raise ValueError(f"无对应条款 {key}")
        for code in matches:
            row = rules[code]
            if code.startswith("C"):
                sections[code] = row
                continue
            for part in [row, *row["supplements"]]:
                include(Path(part["path"]), reason + "/" + key)

    for key in ("S01", "S04", "S17", "B10", "C06"):
        select(key, "基础")
    for key in sorted(set(re.findall(r"S\d{2}|[BC]\d{2}-\d{3}", rows[0]))):
        select(key, event)
    if not topics or set(topics) - TOPICS.keys():
        raise ValueError("需要明确支持的专项")
    for topic in sorted(set(topics)):
        for key in TOPICS[topic]:
            select(key, topic)
    event_rules = {
        "H01": ("C01",), "H02": ("C02",), "H03": ("C05",), "H04": ("C07",),
        "H05": ("C05", "C07-003"), "H06": ("C02", "C03"), "H07": ("C07", "C08"),
        "H08": ("C03", "C04", "C08"), "H09": ("C05",), "H10": ("C05", "C08-003"),
        "H11": ("C08",), "H12": ("B13", "C09"),
    }
    for key in event_rules[event]:
        select(key, event)
    if "cli" in topics or "S07" in rows[0]:
        select("B09", "cli")
        include(Path("03-开发工具/嘉立创EDA-CLI/CLI操作指南.md"), "cli")
        include(Path("02-官方与参考资料/嘉立创EDA专业版/官方文档索引.md"), "cli")
    if event in {"H03", "H07", "H11"}:
        select("B03-010", event)
    # 每次调用重新读取，捕获装配期间可观察到的文件变化。
    for path, item in items.items():
        if read(root, path) != item["text"]:
            raise ValueError(f"装配过程中来源变化 {path}")
    fresh = catalog(root)
    if any(fresh.get(k) != v for k, v in sections.items()):
        raise ValueError("装配过程中闭环依据变化")
    package = dict(sections=sections, event=event, instruction=rows[0], topics=sorted(set(topics)),
                   sources=list(items.values()), write_authorized=False,
                   limits="仅装配工作空间原文。项目、例外、版本匹配的官方资料、现场和权限另核。")
    package["digest"] = sha256(json.dumps(package, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return package


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event", help="H01 至 H12")
    parser.add_argument("topics", nargs="+", choices=sorted(TOPICS))
    parser.add_argument("--full", action="store_true", help="本地输出完整原文，默认仅清单")
    parser.add_argument("--expect", help="比较同一事件及专项的旧 digest，变化返回 2")
    args = parser.parse_args()
    try:
        data = assemble(args.event, args.topics)
        if args.expect is not None and args.expect != data["digest"]:
            raise ValueError("事件、专项或来源变化，请重新读取与核对")
        if not args.full:
            for source in [*data["sources"], *data["sections"].values()]:
                del source["text"]
        print(json.dumps(data, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
