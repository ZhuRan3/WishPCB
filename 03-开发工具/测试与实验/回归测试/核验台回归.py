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
            code,r=self.post(dict(action="rename",name="POWER_SW",fault=fault))
            self.assertEqual((code,r["status"],r["write_authorized"],r["stage_approved"]),(200,status,False,False))

    def test_model(self):
        with patch.dict(w.os.environ,WISHPCB_CHAT_URL="https://example.invalid/chat",
                        WISHPCB_MODEL="fake",WISHPCB_API_KEY="test"),patch.object(w,"build_opener") as mock:
            for value,code in [("SW_SUPPLY",200),("VIN",400),("run()",400)]:
                mock.return_value.open.return_value=BytesIO(json.dumps(
                    dict(choices=[dict(message=dict(content=value))])).encode())
                self.assertEqual(self.post(dict(action="suggest",prompt="switch"))[0],code)
                sent=json.loads(mock.return_value.open.call_args.args[0].data)
                self.assertEqual(set(sent),{"messages","model"})
                self.assertEqual(sent["messages"][1],dict(role="user",content="switch"))


if __name__=="__main__":
    unittest.main()
