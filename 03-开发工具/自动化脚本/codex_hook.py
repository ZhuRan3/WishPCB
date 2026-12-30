"""Project-local Codex hook. Read-only scheduling, no tool execution or approval."""
from pathlib import Path
import argparse
import json
import os
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / ".codex/hooks.json"
EVENTS = ("SessionStart", "UserPromptSubmit", "SubagentStart", "PreToolUse",
          "PostToolUse", "PreCompact", "PostCompact", "SubagentStop", "Stop")
START = "WishPCB H01/H10：先读 AGENTS.md、Architecture.md、01-管理与规范/规则与文档索引.md、项目索引.md。S01 恢复现场，S17 核对范围。未授权不立项或写工程。"


def configuration():
    paths = [Path(sys.executable).resolve(), Path(__file__).resolve()]
    if any(re.search(r'[\x00-\x1f"\x60$%!&<>|]', str(p)) for p in paths):
        raise ValueError("路径含命令解释字符，停止生成")
    exe, script = [p.as_posix() for p in paths]
    # Windows Codex uses a command shell. Use the exact local interpreter and script.
    if re.search(r"\s", exe):
        raise ValueError("当前 Windows 适配器需要无空格的 Python 解释器路径")
    command = f'{exe} -I -B -X utf8 "{script}"'
    return {"hooks": {e: [{"hooks": [{"type": "command", "command": command,
                                     "timeout": 12}]}] for e in EVENTS}}


def install():
    if CONFIG.parent.is_symlink() or getattr(CONFIG.parent, "is_junction", lambda: False)():
        raise ValueError("拒绝重定向配置目录")
    CONFIG.parent.mkdir(exist_ok=True)
    payload = json.dumps(configuration(), ensure_ascii=False, indent=2) + "\n"
    if CONFIG.exists():
        if CONFIG.is_symlink() or CONFIG.read_text(encoding="utf8") != payload:
            raise ValueError("保留现有 hooks.json，请手动核对合并")
        return
    with CONFIG.open("x", encoding="utf8") as stream:
        stream.write(payload)


def entry(cwd):
    """Read-only L1. Never turn missing evidence into an affirmative check."""
    try:
        check = subprocess.run([sys.executable, "-E", "-s", "-B", "-X", "utf8",
            str(Path(__file__).with_name("workspace.py")), "Check-Workspace", "--level=L1"],
            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
        if check.returncode:
            return " H08 L1 入口检查失败，暂停相关工作并核对原件。"
        return " L1 入口通过。" + schedule(cwd, "recover")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return " H08 启动或恢复检查未完成，须人工核对。"


def schedule(cwd, op):
    parts = cwd.relative_to(ROOT).parts
    if len(parts) < 2 or parts[0] != "06-硬件项目" or parts[1] in ("00-想法与预研", "99-历史归档"):
        return ""
    folder = ROOT.joinpath(*parts[:2])
    readme = folder / "README.md"
    if not readme.is_file() or readme.resolve().parent != folder:
        return "H08 项目身份缺失，请人工查重。"
    ids = re.findall(r"^永久编号：(HW-[0-9]+)\s*$", readme.read_text(encoding="utf-8-sig"), re.M)
    if len(ids) != 1:
        return "H08 项目编号不唯一，请核对。"
    result = subprocess.run([sys.executable, "-E", "-s", "-B", "-X", "utf8",
        str(Path(__file__).with_name("task_control.py")), op, ids[0], "--hook-root", str(folder)],
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=7)
    if result.returncode:
        return f"H08 {ids[0]} {op} 待核，请直接运行调度命令核对原文，不能放行。"
    return f"{ids[0]} {op} 已运行，仍需核对原文和现场。"


def context(event, text):
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}


def dispatch(data):
    if not isinstance(data, dict) or not isinstance(data.get("cwd"), str):
        return {}
    cwd = Path(data["cwd"])
    if not cwd.is_absolute() or not cwd.resolve().is_relative_to(ROOT):
        return {}
    cwd = cwd.resolve()
    event = data.get("hook_event_name")
    if event == "SessionStart":
        return context(event, START + entry(cwd))
    if event == "UserPromptSubmit":
        return context(event, "WishPCB H02/H03：实质研发输入由 S02 辨别来源，S04 更新问答，S17 核查。代答仅在明确模拟时启用。")
    if event == "SubagentStart":
        return context(event, START + entry(cwd) + " H04 独立读依据，限分配范围；审查者只读，不能自签。")
    if event in ("PreToolUse", "PostToolUse"):
        tool = data.get("tool_input", {})
        cmd = (tool.get("command") or tool.get("cmd") or "") if isinstance(tool, dict) else ""
        if isinstance(cmd, list):
            cmd = " ".join(map(str, cmd))
        if not re.search(r"[;&|\r\n`$()]", str(cmd)) and re.match(r"^\s*(rg|grep|select-string|get-content)\s", str(cmd), re.I):
            return {}
        if not re.search(r"lceda-pro|easyeda-pro|eda_execution\.py|EDA执行层|隔离工程实验|器件实验|隔离导出", str(cmd) + str(data.get("tool_name","")), re.I):
            return {}
        msg = ("H05 S07 核对工程、会话、在途与权限。未核实不写入。" if event == "PreToolUse"
               else "H06 S07 回读持久化，S08 检查差异；超时转 H08，禁止盲目重放。")
        return context(event, msg)
    if event in ("PreCompact", "PostCompact"):
        if event == "PostCompact":
            return {"systemMessage": "WishPCB H10 重读原件。" + entry(cwd)}
        return {"systemMessage": "WishPCB H09 只读预检，需已有 checkpoint。" + schedule(cwd, "audit")}
    if event in ("Stop", "SubagentStop"):
        result = schedule(cwd, "audit")
        if not result:
            return {"systemMessage": "WishPCB H07/H11 未定位正式项目，仅提示主控核对 S17、交接与未验项。"}
        if result.startswith("H08"):
            return {"systemMessage": "WishPCB H07/H11 " + result}
    return {}


if __name__ == "__main__":
    arg = argparse.ArgumentParser()
    arg.add_argument("--install", action="store_true")
    args = arg.parse_args()
    if args.install:
        install()
        print("项目配置已就绪。用 /hooks 核对信任状态。")
    else:
        try:
            answer = dispatch(json.loads(sys.stdin.buffer.read().decode("utf-8-sig")))
        except (ValueError, OSError, subprocess.TimeoutExpired):
            answer = {"systemMessage": "WishPCB H08 只读检查无法完成，请人工核对任务状态。"}
        print(json.dumps(answer, ensure_ascii=True))
