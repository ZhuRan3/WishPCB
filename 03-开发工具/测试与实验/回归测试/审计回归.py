"""Isolated S17 checks, with no writes to the real repository."""
from pathlib import Path
import subprocess as sp
import os
import tempfile
import sys

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / ".agents/skills/hardware-workspace-audit/scripts/check_delta.py"


def run(*args, code=0):
    env = os.environ.copy()
    if args[0] == "git":
        env["GIT_CONFIG_COUNT"] = "0"
    result = sp.run(args, cwd=base, capture_output=True, env=env)
    if result.returncode != code:
        raise AssertionError((args, result.returncode, result.stdout, result.stderr))
    return result.stdout.decode("utf8")


def check(*args, code=0):
    return run(sys.executable, "-X", "utf8", SCRIPT, *args, code=code)


with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp)
    run("git", "init", "-q")
    project = base / "中文 样机"
    qa = project / "01-需求与讨论/Q&A.md"
    qa.parent.mkdir(parents=True)
    state = project / "项目状态.md"
    for name in [qa, state, base / "AGENTS.md", base / "Architecture.md"]:
        name.write_text("基线", encoding="utf8")
    run("git", "add", ".")
    run("git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-qm", "baseline")
    opts = ["--base", "HEAD", "--event", "dialogue", "--project", project.name]
    state.write_text("执行中", encoding="utf8")
    run("git", "add", project.name)
    assert "未见变动" in check(*opts, code=1)
    qa.write_text("确认后补正", encoding="utf8")
    check(*opts)
    broken = {k: v for k, v in os.environ.items() if not k.startswith("GIT_CONFIG_KEY_")}
    broken["GIT_CONFIG_COUNT"] = "1"
    sp.run([sys.executable, SCRIPT, *opts], cwd=base, env=broken, capture_output=True, check=True)
    qa.write_text("", encoding="utf8")
    assert "缺失或空文件" in check(*opts, code=1)
    new = base / "新记录.md"
    new.write_text("新增", encoding="utf8")
    check("--base", "HEAD", "--expect", new.name)
    assert "架构决策记录" in check("--base", "HEAD", "--event", "architecture", code=1)
    check("--base", "HEAD", "--event", "dialogue", code=2)
    check("--base", "HEAD", "--expect", "../escape.md", code=2)
    check("--base", "unknown_revision", "--expect", new.name, code=2)
    assert not qa.read_bytes() and not (base / "更新记录.md").exists()
    print("S17 isolated checks OK")
