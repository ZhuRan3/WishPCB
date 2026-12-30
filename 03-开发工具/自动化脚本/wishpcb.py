"""WishPCB Windows CLI entry: validate locally, never accept trust on behalf of users."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import codex_hook as hooks
import hook_status
from codex_hook import ROOT, CONFIG


def smoke(cwd):
    # Use the same isolated interpreter settings as the verified generated commands.
    for event in hooks.EVENTS:
        data = dict(cwd=str(cwd), hook_event_name=event, tool_input={"command":"python 器件实验.py"})
        proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", hooks.__file__],
                              input=json.dumps(data), capture_output=True, text=True,
                              encoding="utf8", cwd=cwd, timeout=12)
        if proc.returncode:
            raise RuntimeError(event + " 适配器异常")
        response = json.loads(proc.stdout)
        if not isinstance(response, dict) or set(response) - {"systemMessage","hookSpecificOutput"}:
            raise ValueError(event + " 非预期响应")
        if event in hooks.EVENTS[:5]:
            reply = response.get("hookSpecificOutput", {})
            if set(reply) != {"hookEventName", "additionalContext"} or reply["hookEventName"] != event:
                raise ValueError(event + " 事件不符")
            text = reply["additionalContext"]
        else:
            text = response.get("systemMessage", "")
        if not text and event not in ("Stop", "SubagentStop"):
            raise ValueError(event + " 缺少响应")
        if "H08 " in text:
            raise RuntimeError(event + " " + text)
    print("九事件本机子进程自测通过。实际宿主触发需另验。", flush=True)


def launch(cwd, mode):
    cwd = cwd.resolve(strict=True)
    if cwd != ROOT:
        parts = cwd.relative_to(ROOT).parts
        if (len(parts) != 2 or parts[0] != "06-硬件项目" or
                parts[1] in ("00-想法与预研", "99-历史归档") or not cwd.is_dir()):
            raise ValueError("只允许工作空间根或指定正式项目根")
    if mode not in ("check","start","review"):
        raise ValueError("未知启动方式")
    if mode != "check":
        hooks.install()
    if (not CONFIG.is_file() or CONFIG.resolve() != CONFIG or
            json.loads(CONFIG.read_text(encoding="utf-8-sig")) != hooks.configuration()):
        raise ValueError("项目配置缺失、路径重定向或存在冲突，未启动")
    smoke(cwd)
    status = hook_status.main(cwd)
    if mode == "check":
        return status
    if status and mode != "review":
        print("未进入研发。请在启动菜单选择 R 审阅项目和 /hooks 后重查。")
        return 1
    if mode == "review" and status:
        print("提示：CLI 仍是交互会话，审阅完成前请勿输入研发任务。", flush=True)
        print("审阅入口。请核实项目目录及 /hooks 的来源与命令，退出后自动复查。", flush=True)
    cmd = shutil.which("codex.cmd" if os.name=="nt" else "codex")
    if not cmd:
        raise RuntimeError("找不到 Codex CLI")
    try:
        rc = subprocess.call([cmd, "-C", str(cwd)], cwd=cwd)
    finally:
        check = hooks.schedule(cwd, "audit")
        print(check or "根目录收尾，请主控核对 S17。未自动签收。")
    final_status = hook_status.main(cwd)
    return rc or int(check.startswith("H08")) or final_status


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check","review","start"), default="check", nargs="?")
    parser.add_argument("--project", type=Path, default=ROOT)
    args = parser.parse_args()
    try:
        sys.exit(launch(args.project, args.mode))
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError, KeyError, TypeError, IndexError) as exc:
        print("H08 启动检查未完成。", exc, file=sys.stderr)
        sys.exit(2)
