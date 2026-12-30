"""只读核对 WishPCB 规则索引与编号正文。只证明定位关系，不授予权限。"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
INDEX = Path("01-管理与规范/规则与文档索引.md")
CODE = r"(?:[BC]\d{2}-\d{3}|ARCH-\d{3}|AGENT-\d{3}(?:\.\d+)?)"
HEADING = re.compile(r"^## (" + CODE + r")(?=\s|$)")
REFERENCE = re.compile(r"(" + CODE + r")(?:\s*至\s*(" + CODE + r"))?(?![\d.])")
LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


def read(root, path):
    file = root / path
    if file.resolve() != file or not file.is_file():
        raise ValueError(f"来源缺失或路径重定向 {path}")
    return file.read_text(encoding="utf-8-sig")


def references(root):
    result = {}
    for number, line in enumerate(read(root, INDEX).splitlines(), 1):
        for label, target in LINK.findall(line):
            for start, end in REFERENCE.findall(label):
                path = (INDEX.parent / target)
                if target.startswith("../"):
                    path = Path(target[3:])
                if path.is_absolute() or path.drive or ".." in path.parts:
                    raise ValueError(f"索引第 {number} 行路径越界")
                codes = [start]
                if end:
                    if start[:4] != end[:4] or start > end or start[0] not in "BC":
                        raise ValueError(f"索引第 {number} 行范围无效 {start} 至 {end}")
                    codes = [f"{start[:4]}{n:03}" for n in range(int(start[4:]), int(end[4:])+1)]
                for code in codes:
                    if result.setdefault(code, path) != path:
                        raise ValueError(f"{code} 索引来源冲突，第 {number} 行")
    return result


def sections(text, path):
    """按仓库约定读取二级标题，忽略围栏代码中的标题示例。"""
    lines = text.splitlines(keepends=True)
    boundaries = []
    fence = ""
    for pos, line in enumerate(lines):
        if fence:
            if re.fullmatch(re.escape(fence[0]) + "{%d,}" % len(fence), line.strip()):
                fence = ""
            continue
        match = re.match(r"^ {0,3}(\x60{3,}|~{3,})", line)
        if match:
            fence = match[1]
        elif line.startswith("## "):
            boundaries.append(pos)
    if fence:
        raise ValueError(f"{path} 代码围栏未闭合")
    for start, stop in zip(boundaries, boundaries[1:] + [len(lines)]):
        match = HEADING.match(lines[start])
        if match:
            body = "".join(lines[start+1:stop]).strip()
            if not body:
                raise ValueError(f"{path}:{start+1} {match[1]} 正文为空")
            section = "".join(lines[start:stop]).rstrip() + "\n"
            yield match[1], dict(path=path.as_posix(), line=start+1, title=lines[start][3:].strip(),
                                sha256=hashlib.sha256(section.encode("utf8")).hexdigest(), text=section)


def catalog(root=ROOT):
    root = root.resolve()
    expected = references(root)
    paths = {Path("AGENTS.md"), Path("Architecture.md"), Path("03-开发工具/Skill开发规范.md")}
    paths.update(p.relative_to(root) for p in (root / INDEX.parent).glob("*.md"))
    primary, supplements = {}, {}
    for path in sorted(paths):
        seen = set()
        for code, item in sections(read(root, path), path):
            if code in seen:
                raise ValueError(f"{path} 重复编号 {code}")
            seen.add(code)
            if code.startswith("AGENT-") and path != Path("AGENTS.md"):
                supplements.setdefault(code, []).append(item)
            elif code in primary:
                raise ValueError(f"{code} 多处主正文 {primary[code]['path']} 和 {path}")
            else:
                primary[code] = item
    errors = []
    for code in sorted(set(primary) | set(expected) | set(supplements)):
        if code not in expected:
            errors.append(f"{code} 未登记")
        elif code not in primary:
            errors.append(f"{code} 未找到主正文")
        elif Path(primary[code]["path"]) != expected[code]:
            errors.append(f"{code} 索引 {expected[code]} 与正文 {primary[code]['path']} 不符")
    if errors or not primary:
        raise ValueError("\n".join(errors) or "未找到规则")
    return {key: dict(primary[key], supplements=supplements.get(key, [])) for key in sorted(primary)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("code", nargs="?", help="精确编号，例如 B09-004")
    parser.add_argument("--json", action="store_true", help="输出来源、条文原文及摘要")
    args = parser.parse_args()
    try:
        data = catalog()
        if args.code:
            if args.code not in data:
                raise ValueError("未知编号 " + args.code)
            data = {args.code: data[args.code]}
        if args.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        elif args.code:
            item = data[args.code]
            for entry in [item, *item["supplements"]]:
                print(f"{entry['path']}:{entry['line']}  SHA256 {entry['sha256']}\n{entry['text']}")
        else:
            print(f"编号定位 {len(data)} 项，专项补充 {sum(len(x['supplements']) for x in data.values())} 处。未验证语义、执行或放行。")
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
