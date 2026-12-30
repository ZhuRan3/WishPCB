"""Read-only Codex CLI project hook discovery. Never change trust."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from codex_hook import ROOT, CONFIG, configuration


def inspect(cwd=ROOT):
    exe = "codex.cmd" if os.name == "nt" else "codex"
    with subprocess.Popen([exe, "app-server"], cwd=cwd, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          encoding="utf8") as child:
        def request(method, params, seq=None):
            msg = {"method": method, "params": params}
            if seq is not None:
                msg["id"] = seq
            child.stdin.write(json.dumps(msg) + "\n")
            child.stdin.flush()
            if seq is None:
                return
            for line in child.stdout:
                reply = json.loads(line)
                if reply.get("id") == seq:
                    return reply["result"]
            raise RuntimeError("Codex 无响应")

        timer = threading.Timer(20, child.stdin.close)
        timer.start()
        try:
            request("initialize", {"clientInfo":{"name":"wishpcb","version":"1"},
                                   "capabilities":{"experimentalApi":True}}, 1)
            request("initialized", {})
            return request("hooks/list", {"cwds":[str(cwd)]}, 2)["data"][0]["hooks"]
        finally:
            timer.cancel()
            child.stdin.close()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()


def evaluate(rows, expected):
    states = {}
    for name, groups in expected["hooks"].items():
        matching = [h for h in rows if h.get("source") == "project" and
                    Path(h.get("sourcePath") or ".").resolve() == CONFIG and
                    h.get("eventName", "").casefold() == name.casefold()]
        if not matching:
            state = "未加载"
        elif len(matching) != 1 or matching[0].get("command") != groups[0]["hooks"][0]["command"]:
            state = "重复或命令不符"
        elif matching[0].get("enabled") is not True:
            state = "已禁用"
        elif matching[0].get("trustStatus") != "trusted":
            state = "等待审阅"
        else:
            state = "已加载且信任"
        states[name] = state
    return states


def main(cwd=ROOT):
    if CONFIG.resolve() != CONFIG or not CONFIG.is_file():
        print("项目配置缺失或路径被重定向")
        return 1
    expected = configuration()
    if json.loads(CONFIG.read_text(encoding="utf-8-sig")) != expected:
        print("本地配置与生成器不一致，请核对原件")
        return 1
    print("项目配置已生成。以下仅为本机 CLI 注册状态，不证明事件实际触发。")
    states = evaluate(inspect(cwd), expected)
    for event, state in states.items():
        print(event, state)
    if "未加载" in states.values():
        print("核对启动目录、项目可信状态和 hooks 功能开关。不可将未加载视为已启用。")
    if "等待审阅" in states.values():
        print("请在 /hooks 审阅来源和命令。未信任前不会自动执行。")
    return int(any(x != "已加载且信任" for x in states.values()))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, KeyError, IndexError, TypeError):
        print("无法读取 Codex CLI 的项目状态，请在对应项目中核对 /hooks。", file=sys.stderr)
        sys.exit(2)
