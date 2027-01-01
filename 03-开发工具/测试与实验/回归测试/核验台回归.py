"""本地 HTTP 回归，不使用真实模型或工程。"""
from http.client import HTTPConnection
from io import BytesIO
from pathlib import Path
import json
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"自动化脚本"))
import workbench as w


class Startup(unittest.TestCase):
    @unittest.skipUnless(sys.platform=="win32","Windows 启动器")
    def test_windows_modes(self):
        import shutil
        import subprocess
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(prefix="愿板 启动 ") as folder:
            base=Path(folder)
            script=Path(w.__file__).with_name("WishPCB-Web.cmd")
            shutil.copyfile(script,base/script.name)
            (base/"workbench.py").write_text('import sys;print("ARGS",*sys.argv[1:])',encoding="utf8")
            for args,expected in [("--offline","--offline --open"),("","--profile --open"),
                                  ("--check","--check"),("--offlin",None),("--offline --check",None)]:
                with self.subTest(args=args):
                    result=subprocess.run(["cmd.exe","/d","/c",script.name+" "+args],cwd=base,
                                          capture_output=True,stdin=subprocess.DEVNULL,timeout=15)
                    if expected is None:
                        self.assertEqual(result.returncode,2)
                        self.assertNotIn(b"ARGS",result.stdout)
                    else:
                        self.assertEqual(result.returncode,0)
                        self.assertEqual(result.stdout.strip(),("ARGS "+expected).encode())

    def test_offline_skips_profile(self):
        with patch.object(w,"startup_check",return_value=True),patch.object(w,"connection") as config, \
             patch.object(w,"server") as server,patch.object(w,"CONNECTION",None),patch("builtins.print"):
            self.assertEqual(w.main(["--offline"]),0)
            config.assert_not_called()
            server.assert_called_once()
            self.assertIsNone(w.CONNECTION[0])

    def test_check_only(self):
        with patch.object(w,"connection") as config,patch.object(w,"server") as server, patch.object(
                w.webbrowser,"open") as browser,patch.object(w,"build_opener") as provider:
            self.assertEqual(w.main(["--check"]),0)
            for call in (config,server,browser,provider):
                call.assert_not_called()

    def test_fail_closed(self):
        with patch.object(w,"connection") as config,patch.object(w,"server") as server:
            with patch.object(w,"intake_context",side_effect=ValueError("private")):
                with patch("builtins.print") as output:
                    self.assertEqual(w.main(["--profile","--open"]),2)
                    self.assertNotIn("private",str(output.call_args_list))
            with patch.object(w,"simulation",return_value=dict(
                    status="matched",old_request_rejected=True,write_authorized=False,stage_approved=False)):
                self.assertEqual(w.main(["--check"]),2)
            config.assert_not_called()
            server.assert_not_called()


class Review(unittest.TestCase):
    def setUp(self):
        self.app=w.server()
        threading.Thread(target=self.app.serve_forever,daemon=True).start()
        self.addCleanup(self.app.server_close)
        self.addCleanup(self.app.shutdown)

    def post(self,data,**extra):
        client=HTTPConnection(self.app.host,timeout=15)
        headers={"Content-Type":"application/json","Origin":"http://"+self.app.host,"X-WishPCB":self.app.token}
        client.request("POST","/review",json.dumps(data),headers|extra)
        response=client.getresponse()
        return response.status,json.loads(response.read() or b"{}")

    def test_boundary(self):
        for bad in ({"Host":"other"},{"Origin":"null"},{"X-WishPCB":"bad"}):
            with patch.object(w,"dispatch") as dispatch:
                for _ in range(5):
                    self.assertEqual(self.post({"action":"info","payload":"x"*3000},**bad)[0],403)
                dispatch.assert_not_called()
        for data in ({"action":"invoke"},{"action":"info","path":"x"},{"action":"rename","name":"VIN","fault":False}):
            self.assertEqual(self.post(data)[0],400)

    def test_review(self):
        self.assertIn("B09-008",self.post({"action":"info"})[1]["rules"])
        for fault,status in [(False,"matched"),(True,"blocked")]:
            code,r=self.post(dict(action="rename",name="POWER_SW",fault=fault,version=0))
            self.assertEqual((code,r["status"],r["write_authorized"],r["stage_approved"]),(200,status,False,False))

    def test_rules(self):
        change=dict(action="preferences",prefix="PWR_",version=0)
        self.assertEqual(self.post(dict(change,write_authorized=True))[0],400)
        self.assertEqual(self.post(dict(change,prefix="unsafe"))[0],400)
        self.assertEqual(self.post(change)[0],200)
        self.assertEqual(self.post(change)[0],409)
        req=dict(action="rename",name="TEST",fault=False,version=1)
        self.assertEqual(self.post(req)[0],400)
        self.assertEqual(self.post(dict(req,prefix=""))[0],400)
        valid=dict(req,name="PWR_TEST")
        self.assertEqual(self.post(valid)[1]["status"],"matched")
        self.assertEqual(self.post(dict(valid,fault=True))[1]["status"],"blocked")
        self.assertEqual(self.post(dict(change,prefix="",version=1))[0],200)
        self.assertEqual(self.post(dict(req,version=2))[0],200)

    def test_safe_errors(self):
        from urllib.error import HTTPError
        import tool_request
        rename=dict(action="rename",name="GOOD",fault=False,version=0)
        suggest=dict(action="suggest",prompt="PRIVATE",version=0)
        def rejected(data,reason):
            code,r=self.post(data)
            self.assertEqual(code,400)
            self.assertEqual(r,dict(status="rejected",reason=reason,write_authorized=False,stage_approved=False))
        rejected(dict(rename,name="VIN"),"name")
        with patch.object(tool_request,"STARTUP_FILES",{"PRIVATE":"changed"}):
            rejected(rename,"workspace")
        with patch.object(w,"connection",return_value=(None,"PRIVATE")):
            rejected(suggest,"offline")
        with patch.dict(w.os.environ,WISHPCB_CHAT_URL="https://example.invalid/chat",
                        WISHPCB_MODEL="fake",WISHPCB_API_KEY="PRIVATE"),patch.object(w,"build_opener") as op:
            call=op.return_value.open
            rejected(dict(suggest,prompt="  "),"prompt")
            call.assert_not_called()
            for error,reason in [(TimeoutError("PRIVATE"),"connection"),
                                 (HTTPError("PRIVATE",401,"PRIVATE",{},None),"credentials"),
                                 (HTTPError("PRIVATE",429,"PRIVATE",{},None),"limit"),
                                 (HTTPError("PRIVATE",503,"PRIVATE",{},None),"connection")]:
                call.side_effect=error
                rejected(suggest,reason)
                call.assert_called_once()
                call.reset_mock()
            call.side_effect=None
            for raw in (b"PRIVATE",b"{}",b"A"*65537):
                call.return_value=BytesIO(raw)
                rejected(suggest,"response")
            with patch.object(w,"intake_context",side_effect=ValueError("PRIVATE")):
                rejected(dict(action="intake",prompt="PRIVATE"),"workspace")

    def test_stale_rules(self):
        change=dict(action="preferences",prefix="PWR_",version=0)
        self.assertEqual(self.post(change)[0],200)
        with patch.object(w,"propose") as model,patch.object(w,"simulation") as sim:
            for req in (dict(action="suggest",prompt="private"),dict(action="rename",name="PWR_X",fault=False)):
                self.assertEqual(self.post(req)[0],400)
                self.assertEqual(self.post(dict(req,version=True))[0],400)
                code,r=self.post(dict(req,version=0))
                self.assertEqual((code,r["status"],r["prefix"],r["version"]),(409,"stale","PWR_",1))
                self.assertNotIn("private",str(r))
                self.assertFalse(r["stage_approved"] or r["write_authorized"])
            model.assert_not_called()
            sim.assert_not_called()
        def delayed(prompt):
            self.app.rules.update("",1)
            return dict(name="PRIVATE")
        with patch.object(w,"propose",side_effect=delayed) as model:
            code,r=self.post(dict(action="suggest",prompt="switch",version=1))
            self.assertEqual((code,r["version"],r["prefix"]),(409,2,""))
            self.assertNotIn("PRIVATE",str(r))
            model.assert_called_once()
        self.assertEqual(self.post(dict(action="rename",name="NEW",fault=False,version=0))[0],409)

    def test_workflow(self):
        with patch.object(w,"connection") as config,patch.object(w,"simulation") as simulate:
            for n in range(1,13):
                event=f"H{n:02}"
                code,r=self.post(dict(action="workflow",event=event))
                self.assertEqual(code,200)
                self.assertTrue(r["title"].startswith(event+" "))
                self.assertTrue(r["trigger"] and r["steps"] and r["limits"])
                self.assertFalse(r["write_authorized"] or r["stage_approved"])
                self.assertNotIn("arguments",str(r))
                if n==2:
                    self.assertIn("S02",r["skills"])
                if n==6:
                    self.assertIn("不直接重放",r["limits"])
                if n==7:
                    self.assertIn("nets.compare",r["tools"])
            config.assert_not_called()
            simulate.assert_not_called()
        req=dict(action="workflow",event="H07")
        for bad in (dict(req,event="H13"),dict(req,path="other"),dict(req,invoke=True)):
            self.assertEqual(self.post(bad)[0],400)
        reg=w.discover("H07",["schematic","pcb","verify"])
        reg["tools"]["nets.compare"]["state"]="unavailable"
        with patch.object(w,"discover",return_value=reg):
            self.assertEqual(self.post(req)[1]["tools"]["nets.compare"]["state"],"unavailable")
            reg["instruction"]="|H02 错位|a|b|c|"
            self.assertEqual(self.post(req)[0],400)

    def test_format_sample(self):
        req=dict(action="format_sample")
        with patch.object(w,"connection") as config,patch.object(w,"replay") as replay:
            self.assertEqual(self.post(dict(req,path="other"))[0],400)
            code,r=self.post(req)
            self.assertEqual(code,200)
            self.assertEqual((r["source"],r["status"],r["errors"],r["warnings"],r["info"]),
                             ("report-excerpt","blocked",4,0,1))
            self.assertFalse(r["write_authorized"] or r["stage_approved"])
            self.assertNotIn("electrical",r)
            config.assert_not_called()
            replay.assert_not_called()
        import loop_review as review
        from rule_catalog import ROOT,read
        raw=read(ROOT,review.SAMPLE_REPORT)
        for altered in ("",raw+raw,raw.replace("preferenceConfig","different"),
                        raw.replace("REF_UNVERIFIABLE","OTHER")):
            with patch.object(review,"read",return_value=altered):
                self.assertEqual(self.post(req)[0],400)

    def test_draft_choices(self):
        with patch.object(w,"connection",return_value=(None,"离线")),patch.object(w,"build_opener") as op:
            code,info=self.post({"action":"info"})
            self.assertEqual(code,200)
            self.assertEqual(set(info["kinds"]),{f"U{i:02}" for i in range(1,9)})
            self.assertIn("待核对",info["kinds"]["U07"])
            for action in ("save","approve","export"):
                self.assertEqual(self.post(dict(action=action,items=[]))[0],400)
            op.assert_not_called()

    def test_intake(self):
        text="做灯板，必须 5V，尽量双层"
        req=dict(action="intake",prompt=text)
        parts=[["U01","做灯板，"],["U02","必须 5V，"],["U03","尽量双层"]]
        with patch.object(w,"connection",return_value=(None,"离线")),patch.object(w,"build_opener") as op:
            self.assertEqual(self.post(req)[0],400)
            op.assert_not_called()
        with patch.dict(w.os.environ,WISHPCB_CHAT_URL="https://example.invalid/chat",
                        WISHPCB_MODEL="fake",WISHPCB_API_KEY="test"),patch.object(w,"build_opener") as op:
            def mock_reply(value):
                content=json.dumps(value)
                op.return_value.open.return_value=BytesIO(json.dumps(
                    dict(choices=[dict(message=dict(content=content))])).encode())
            self.assertEqual(self.post(dict(req,tool="write"))[0],400)
            op.assert_not_called()
            mock_reply(dict(parts=parts))
            code,r=self.post(req)
            self.assertEqual(code,200)
            self.assertEqual("".join(i["text"] for i in r["items"]),text)
            self.assertEqual(r["status"],"draft")
            self.assertEqual([i["kind"] for i in r["items"]],["U01","U02","U03"])
            self.assertTrue(all(i["label"]==w.KINDS[i["kind"]] for i in r["items"]))
            sent=json.loads(op.return_value.open.call_args.args[0].data)
            self.assertEqual(sent["messages"][1],dict(role="user",content=text))
            self.assertEqual(set(sent),{"model","messages"})
            for bad in (dict(parts=parts[:-1]),dict(parts=parts[::-1]),dict(parts=[["U99",text]]),
                        dict(parts=parts,command="write"),dict(parts=[["U02",text.replace("5V","9V")]])):
                mock_reply(bad)
                self.assertEqual(self.post(req)[0],400)
            mock_reply(dict(parts=[["U07",text]]))
            code,r=self.post(req)
            self.assertEqual(code,200)
            self.assertFalse(r["write_authorized"] or r["stage_approved"])
            self.assertIn("待核对",r["items"][0]["label"])
            mock_reply(dict(parts=parts))
            with patch.object(w,"intake_context",side_effect=["v1","v2"]):
                self.assertEqual(self.post(req)[0],400)

    def test_model(self):
        with patch.dict(w.os.environ,WISHPCB_CHAT_URL="https://example.invalid/chat",
                        WISHPCB_MODEL="fake",WISHPCB_API_KEY="test"),patch.object(w,"build_opener") as mock:
            for value,code in [("SW_SUPPLY",200),("VIN",400),("run()",400)]:
                mock.return_value.open.return_value=BytesIO(json.dumps(
                    dict(choices=[dict(message=dict(content=value))])).encode())
                self.assertEqual(self.post(dict(action="suggest",prompt="switch",version=0))[0],code)
                sent=json.loads(mock.return_value.open.call_args.args[0].data)
                self.assertEqual(set(sent),{"messages","model"})
                self.assertEqual(sent["messages"][1],dict(role="user",content="switch"))


if __name__=="__main__":
    unittest.main()
