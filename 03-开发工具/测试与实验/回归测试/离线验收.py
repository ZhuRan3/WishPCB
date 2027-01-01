"""固定的 Windows 离线验收清单，不查找或执行其他脚本。"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SUITES = (
    "原生Hook回归", "审计回归", "愿板全程回放",
    "规则关联回归", "工具发现回归", "受管请求回归", "回读接续回归",
    "封装差异回归", "多网回路回归", "双件扩展回归", "四网布线回归",
    "增量核验回归", "本机配置回归", "核验台回归",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", action="store_true", help="追加本机 Playwright 与 Edge 验收")
    args = parser.parse_args()
    if sys.platform != "win32" or not shutil.which("git"):
        parser.error("请在 Windows 上安装 Git 并核对 PATH")
    suites = SUITES + (("核验台浏览器回归",) if args.browser else ())
    env = {k:os.environ[k] for k in os.environ
           if not k.upper().startswith(("WISHPCB_", "PYTHON", "GIT_"))}
    env.update(GIT_CONFIG_COUNT="0", GIT_TERMINAL_PROMPT="0")
    for index, name in enumerate(suites, 1):
        path = HERE / (name + ".py")
        print(f"[{index}/{len(suites)}] {name}", flush=True)
        if not path.is_file() or path.resolve() != path:
            print("缺少测试文件或路径重定向，请核对完整版本。")
            return 2
        try:
            proc = subprocess.run([sys.executable, "-E", "-s", "-B", "-X", "utf8", str(path)],
                                  cwd=ROOT, env=env, stdin=subprocess.DEVNULL, timeout=300)
        except (OSError, subprocess.TimeoutExpired):
            print(f"{name} 未能启动或超时，本次未完成。")
            return 2
        if proc.returncode:
            print(f"{name} 未通过，停止接续。")
            return 1
    print(f"通过 {len(suites)} 组离线脚本。浏览器{'已复验' if args.browser else '未运行'}。")
    print("不证明真实 Hook 已启用、模型可用、EDA 同步完成或产品验收通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
