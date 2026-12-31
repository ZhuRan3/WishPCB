"""只对临时目录与测试值验证，不连接模型。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import os
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"自动化脚本"))
import provider_profile as profile
import workbench


class Case(unittest.TestCase):
    data=profile.validate("https://example.invalid/v1/chat/completions","fixture","fake-only-927")

    def test_urls(self):
        for url in ("http://host/chat","https://user@host/chat","https://host/path?key=a",
                    "https://host:0/path","https://host/\\bad","https://ho st","https://host/#frag"):
            with self.assertRaises(ValueError):
                profile.validate(url,"m","key")

    def test_no_mixing(self):
        with patch.dict(os.environ,{"WISHPCB_MODEL":"fixture"},clear=True),patch.object(profile,"load") as read:
            with self.assertRaises(KeyError):
                profile.resolve(True)
            read.assert_not_called()

    def test_redaction(self):
        with patch.object(workbench,"CONNECTION",(self.data,"test")):
            r=workbench.dispatch(dict(action="info"))
            self.assertEqual(r["provider"],"example.invalid")
            self.assertNotIn("fake-only-927",json.dumps(r))
            self.assertNotIn("v1/chat/completions",json.dumps(r))

    @unittest.skipUnless(sys.platform=="win32","Windows only")
    def test_roundtrip(self):
        with TemporaryDirectory() as folder,patch.object(profile,"location",return_value=Path(folder)/"model"):
            path=profile.location()
            profile.save(path,self.data)
            self.assertNotIn(b"fake-only-927",path.read_bytes())
            with self.assertRaises(FileExistsError):
                profile.save(path,self.data)
            with patch.dict(os.environ,{},clear=True):
                self.assertEqual(profile.resolve(True)[0],self.data)
                self.assertEqual(profile.resolve(False)[0],None)
            updated=dict(self.data,WISHPCB_MODEL="other")
            profile.save(path,updated,replace=True)
            self.assertEqual(profile.load(path),updated)
            path.write_bytes(b"invalid")
            with self.assertRaises(OSError):
                profile.load(path)


if __name__=="__main__":
    unittest.main()
