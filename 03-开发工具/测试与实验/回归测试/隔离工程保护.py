"""无 EDA 进程的失败路径测试。"""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock
import json
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"嘉立创EDA-CLI"))
import 隔离工程实验 as lab

with TemporaryDirectory() as tmp:
    folder = Path(tmp).resolve()
    secret = "PRIVATE-SESSION"
    exp = lab.Experiment("dummy", folder)
    exp.record(session=secret)
    exp.record(session=secret)
    assert [json.loads(s)["session"] for s in exp.log.read_text().splitlines()] == ["lab-1"]*2
    err = StringIO()
    with (patch.object(lab, "ROOT", folder), patch.object(sys,"argv",["lab"]),
          patch.object(lab.shutil,"which",return_value="dummy"),
          patch.object(lab.Experiment,"cli",side_effect=["JLCEDA Pro "+lab.BUILD,{"mode":"HALF_OFFLINE"}]),
          patch.object(lab.Experiment,"list_sessions",return_value=[]),
          patch.object(lab,"open_fixture",return_value=secret),
          patch.object(lab,"read_project",return_value={}),
          patch.object(lab,"disk_state",return_value={}),
          patch.object(lab,"run_document",side_effect=subprocess.TimeoutExpired(["--session",secret],1)),
          patch.object(lab,"close_fixture") as close, redirect_stderr(err), redirect_stdout(StringIO())):
        assert lab.main()==1 and "超时" in err.getvalue() and secret not in err.getvalue()
        close.assert_not_called()
    assert all(secret not in p.read_text(encoding="utf8") for p in folder.rglob("*.jsonl"))
    target=folder/"empty.eprj3"
    other=dict(sessionId="other",status="alive")
    session=dict(sessionId=secret, status="alive",origin="cli",headless=True,path=str(target))
    mock=Mock()
    mock.list_sessions.return_value=[session,dict(other,status="closed")]
    try:
        lab.close_fixture(mock,target,secret,[other])
    except RuntimeError:
        mock.cli.assert_not_called()
    else:
        raise AssertionError("未阻止会话变更后的回收")
    print("超时保留、会话别名、错误脱敏与他人会话变化阻断通过")
