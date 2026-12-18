"""Report potential documentation gaps. Read only, never certifies a task."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

EVENTS = {
    "architecture": ["Architecture.md", "01-管理与规范/架构决策记录.md", "更新记录.md"],
    "skill": ["03-开发工具/Skill管理与索引.md", "03-开发工具/Skill变更记录.md",
              "03-开发工具/Skill验证记录.md", "更新记录.md"],
    "dialogue": ["01-需求与讨论/Q&A.md", "项目状态.md"],
}


# Some hosts forward config values without any key. Git rejects that environment.
git_env = os.environ.copy()
if git_env.get("GIT_CONFIG_COUNT", "0") != "0" and not any(
    key.startswith("GIT_CONFIG_KEY_") for key in git_env
):
    git_env["GIT_CONFIG_COUNT"] = "0"


def git(*args):
    return subprocess.check_output(["git", "--no-optional-locks", "-c", "core.safecrlf=false", *args], env=git_env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--project", type=Path)
    parser.add_argument("--event", choices=EVENTS, action="append", default=[])
    parser.add_argument("--expect", type=Path, action="append", default=[])
    args = parser.parse_args()
    if not (args.event or args.expect):
        parser.error("至少指定一个 --event 或 --expect")
    if "dialogue" in args.event and not args.project:
        parser.error("dialogue 需要 --project")
    root = Path.cwd().resolve()
    if git("rev-parse", "--show-prefix").strip() or not (root / "AGENTS.md").is_file():
        raise ValueError("请在工作空间仓库根目录执行")

    def local(path):
        if path.is_absolute() or path.drive or ".." in path.parts:
            raise ValueError("仅允许工作空间内的相对路径")
        return (root / path).resolve().relative_to(root)

    expected = set(args.expect)
    if args.project:
        project = local(args.project)
        if not project.parts or not project.is_dir() or not (project / "项目状态.md").is_file():
            raise ValueError("项目路径或项目状态缺失")
        expected.add(project / "项目状态.md")
    for event in args.event:
        folder = project if event == "dialogue" else Path()
        expected.update(folder / name for name in EVENTS[event])
    expected = sorted({local(p) for p in expected})
    commit = git("rev-parse", "--verify", "--end-of-options",
                 args.base + "^{commit}").decode("ascii").strip()
    data = (git("diff", "--no-ext-diff", "--no-textconv", "--no-renames",
                "--name-only", "-z", commit, "--") +
            git("ls-files", "--others", "--exclude-standard", "-z"))
    changed = {Path(name.decode("utf-8")) for name in data.split(bytes([0])) if name}
    print("基线", commit, "差异或未跟踪路径数", len(changed))
    gaps = 0
    for path in expected:
        missing = not path.is_file() or not path.stat().st_size
        if missing:
            status = "缺失或空文件"
        elif path not in changed:
            status = "未见变动"
        else:
            status = "存在差异，核对内容"
        gaps += int(missing or path not in changed)
        print(status, path.as_posix())
    print("待调查", gaps, "项。仍须核实内容、时间、责任与独立性。")
    return int(gaps > 0)


if __name__ == "__main__":
    if sys.stdout.encoding:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print("未完成检查", exc, file=sys.stderr)
        sys.exit(2)
