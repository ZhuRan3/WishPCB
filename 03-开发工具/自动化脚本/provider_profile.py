"""Windows 本机模型配置。只通过交互终端保存，服务端没有配置写入操作。"""
import ctypes
from ctypes import wintypes
from getpass import getpass
import json
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

KEYS=("WISHPCB_CHAT_URL","WISHPCB_MODEL","WISHPCB_API_KEY")


class Blob(ctypes.Structure):
    _fields_=[("length",wintypes.DWORD),("buffer",ctypes.c_void_p)]


def protect(raw,*,read=False):
    if sys.platform!="win32":
        raise OSError("本机配置仅适用于 Windows")
    crypt=ctypes.WinDLL("crypt32",use_last_error=True)
    free=ctypes.WinDLL("kernel32").LocalFree
    free.argtypes=[ctypes.c_void_p]
    free.restype=ctypes.c_void_p
    fn=crypt.CryptUnprotectData if read else crypt.CryptProtectData
    pointer=ctypes.POINTER(Blob)
    fn.argtypes=[pointer,ctypes.c_void_p,pointer,ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,pointer]
    fn.restype=wintypes.BOOL
    buffer=ctypes.create_string_buffer(raw)
    src=Blob(len(raw),ctypes.addressof(buffer))
    dest=Blob()
    try:
        if not fn(ctypes.byref(src),None,None,None,None,1,ctypes.byref(dest)):
            raise OSError("本机配置不可用")
        return ctypes.string_at(dest.buffer,dest.length)
    finally:
        ctypes.memset(src.buffer,0,src.length)
        if dest.buffer:
            ctypes.memset(dest.buffer,0,dest.length)
            free(dest.buffer)


def validate(url,model,secret):
    addr=urlsplit(url)
    if (not url.isascii() or len(url)>2048 or not re.fullmatch(r"https://[!-~]+",url)
            or not addr.hostname or addr.scheme!="https" or addr.username is not None
            or addr.password is not None or "?" in url or "#" in url or "\\" in url
            or "%" in addr.netloc or addr.port==0):
        raise ValueError("地址无效")
    if not model.strip() or len(model)>200 or not model.isprintable() or not re.fullmatch("[!-~]{1,4096}",secret):
        raise ValueError("模型或凭据无效")
    return dict(zip(KEYS,(url,model,secret)))


def location():
    root=Path(os.environ["LOCALAPPDATA"])
    if not root.is_absolute():
        raise OSError("配置目录异常")
    return root/"WishPCB"/"model.v1.dpapi"


def load(path):
    if not path.is_file() or not 0<path.stat().st_size<=32768:
        raise OSError("无法读取本机配置")
    item=json.loads(protect(path.read_bytes(),read=True))
    if set(item)!=set(KEYS):
        raise ValueError("配置字段异常")
    return validate(*(item[k] for k in KEYS))


def save(path,data,*,replace=False):
    checked=validate(*(data[k] for k in KEYS))
    encrypted=protect(json.dumps(checked).encode())
    path.parent.mkdir(exist_ok=True,parents=True)
    with NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        stage=Path(tmp.name)
        tmp.write(encrypted)
    try:
        if load(stage)!=checked:
            raise OSError("复读失败")
        if replace:
            os.replace(stage,path)
        else:
            # Windows 上 rename 不覆盖已有文件。
            stage.rename(path)
    finally:
        stage.unlink(missing_ok=True)


def resolve(use_profile):
    if any(k in os.environ for k in KEYS):
        return validate(*(os.environ[k] for k in KEYS)),"环境变量"
    if use_profile and sys.platform=="win32":
        path=location()
        if path.exists():
            return load(path),"Windows 本机配置"
    return None,"离线"


def setup():
    if not sys.stdin.isatty() or sys.platform!="win32":
        raise OSError("需要 Windows 交互终端")
    path=location()
    print("配置 Chat Completions 兼容服务。仅保存在当前 Windows 用户目录，不发送测试请求。")
    print("现有环境变量优先。已有服务需要重启。")
    replace=path.exists()
    if replace and input("已有本机配置。输入 REPLACE 才会更新，直接回车取消。").strip()!="REPLACE":
        return
    url=input("完整 HTTPS 接口地址 > ").strip()
    model=input("模型名称 > ").strip()
    data=validate(url,model,getpass("API Key（隐藏输入）> "))
    print("接收方",urlsplit(url).netloc,"模型",model)
    if input("输入 YES 保存，直接回车取消。").strip()=="YES":
        save(path,data,replace=replace)
        print("已保存并复读。双击 WishPCB-Web.cmd 启动。")


if __name__=="__main__":
    try:
        setup()
    except (Exception,KeyboardInterrupt):
        print("未完成配置。检查地址、终端、本机权限或按回车取消。")
        sys.exit(1)
