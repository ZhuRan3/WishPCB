"""只用临时工作空间，直接校验项目 Hook 的九种事件及调度交接。不修改信任状态。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import subprocess
import sys

root = Path(__file__).resolve().parents[3]
tools = Path("03-开发工具/自动化脚本")
with TemporaryDirectory() as tmp:
    base = Path(tmp) / "项目 A"
    for folder in (tools, "04-项目模板", "01-管理与规范", ".agents/skills"):
        shutil.copytree(root/folder, base/folder, ignore=shutil.ignore_patterns("__pycache__"))
    for path in ("AGENTS.md", "Architecture.md", "README.md", "更新记录.md", "03-开发工具/Skill管理与索引.md"):
        shutil.copyfile(root/path, base/path)
    (base/"项目索引.md").write_text("# 模拟\n|项目|位置|状态|永久编号|历史名称|硬件版本|产品系列|来源项目编号|\n|---|---|---|---|---|---|---|---|\n", encoding="utf8")
    project = base/"06-硬件项目/调度样机"
    (project.parent/"00-想法与预研").mkdir(parents=True)

    def run(name, *args, data=None, fail=False):
        r = subprocess.run([sys.executable,"-B","-X","utf8",base/tools/name,*args],
                           cwd=base,input=data,capture_output=True,encoding="utf8",timeout=20)
        assert bool(r.returncode) == fail, (args, r.stderr)
        return r.stdout

    def hook(event, cwd=base, cmd=""):
        value = {"hook_event_name":event,"cwd":str(cwd),"tool_input":{"command":cmd},
                 "prompt":"私密样例","last_assistant_message":"私密样例"}
        reply = run("codex_hook.py",data=json.dumps(value))
        assert "私密样例" not in reply
        return json.loads(reply)

    run("codex_hook.py","--install")
    run("codex_hook.py","--install")
    config = base/".codex/hooks.json"
    events = json.loads(config.read_text(encoding="utf8"))["hooks"]
    assert len(events) == 9
    sys.path.insert(0, str(base/tools))
    import wishpcb
    from unittest.mock import patch
    expected = wishpcb.hooks.configuration()
    rows = [dict(source="project",sourcePath=str(config),eventName=e,
                 command=g[0]["hooks"][0]["command"], enabled=True,trustStatus="trusted")
            for e,g in expected["hooks"].items()]
    assert set(wishpcb.hook_status.evaluate(rows,expected).values()) == {"已加载且信任"}
    for field, value, result in (("enabled",False,"已禁用"),("command","unexpected","重复或命令不符"),
                                 ("trustStatus","unknown","等待审阅"),("source","plugin","未加载")):
        assert wishpcb.hook_status.evaluate([dict(r,**{field:value}) for r in rows],expected)["Stop"] == result
    with patch.object(wishpcb,"smoke"), patch.object(wishpcb.hook_status,"inspect",return_value=[]), \
         patch.object(subprocess,"call",side_effect=AssertionError("误启动 CLI")):
        assert wishpcb.launch(base,"start") == 1
    with patch.object(wishpcb,"smoke"), patch.object(wishpcb.hook_status,"inspect",return_value=rows), \
         patch.object(shutil,"which",return_value="fake-codex"), patch.object(subprocess,"call",return_value=0) as cli:
        assert wishpcb.launch(base,"start") == 0
        cli.assert_called_once_with(["fake-codex","-C",str(base.resolve())],cwd=base.resolve())
    config.write_text("{}",encoding="utf8")
    run("codex_hook.py","--install",fail=True)
    assert config.read_text(encoding="utf8") == "{}"
    for e in events:
        out = hook(e,cmd="python eda_execution.py discover S10")
        assert out and "permissionDecision" not in str(out)
        assert hook(e,Path(tmp)) == {}
    assert hook("PreToolUse",cmd="rg lceda-pro README.md") == {}
    assert hook("PreToolUse",cmd="lceda-pro --help")["hookSpecificOutput"]["hookEventName"]=="PreToolUse"
    for cmd in ("python 器件实验.py --exports", "Get-Content readme.md; lceda-pro --help"):
        assert "H05" in str(hook("PreToolUse",cmd=cmd))
        assert "H06" in str(hook("PostToolUse",cmd=cmd))
    assert "L1 入口通过" in str(hook("SessionStart"))
    (base/"AGENTS.md").rename(base/"held.md")
    for e in ("SessionStart","SubagentStart","PostCompact"):
        assert "H08" in str(hook(e))
    (base/"held.md").rename(base/"AGENTS.md")
    run("workspace.py","New-HardwareProject","--name",project.name,"--approval","仅隔离模拟")
    state = project/"项目状态.md"
    qa = "01-需求与讨论/Q&A.md"
    def task(op,*args):
        run("task_control.py",op,"HW-0001","A",*args,"--note","暂无证据缺失 私密样例")
    task("plan","--owner","执行","--risk","R1","--write",qa,"--expect",qa)
    task("start")
    before = state.read_bytes()
    assert "H08" in str(hook("Stop",project))
    assert before == state.read_bytes()
    with (project/qa).open("a",encoding="utf8") as f:
        f.write("\nQA-001 隔离答复，测试。\n")
    task("checkpoint","--reread")
    task("finish","--evidence",qa)
    before = state.read_bytes()
    assert hook("Stop",project) == {}
    assert "HW-0001 recover" in str(hook("SessionStart",project))
    assert before == state.read_bytes()
    pending = state.with_suffix(".pending")
    pending.write_text("私密样例 未完成写入", encoding="utf8")
    assert "H08" in str(hook("SessionStart", project))
    assert "H08" in str(hook("PostCompact", project))
    assert pending.read_text(encoding="utf8") == "私密样例 未完成写入"
    pending.unlink()
    (project/qa).write_text("私密样例 已替换",encoding="utf8")
    assert "H08" in str(hook("PostCompact",project))
    assert "H08" in str(hook("SubagentStop",project))
    assert before == state.read_bytes()
    run("task_control.py","recover","HW-0001","--hook-root",base,fail=True)
    print("九事件、跨目录隔离、正文不外泄、冲突保留、待核与换版检查通过")
