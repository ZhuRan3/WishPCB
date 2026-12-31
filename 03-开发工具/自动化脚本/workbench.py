"""WishPCB 本地核验台。只暴露明确的诊断与模拟，不接受脚本或工程路径。"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import threading
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
import webbrowser

from loop_review import replay, simulation, validate_prefix
from rule_catalog import catalog
from tool_registry import discover
from tool_request import decode, ensure
from provider_profile import resolve

CONNECTION=None


def connection(use_profile=False):
    if CONNECTION is not None:
        return CONNECTION
    try:
        return resolve(use_profile)
    except (OSError,KeyError,ValueError,TypeError,AttributeError):
        return None,"配置异常，已停用模型"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def propose(prompt):
    ensure(isinstance(prompt,str) and 0<len(prompt.strip())<=300,"范围")
    config,_=connection()
    ensure(config is not None,"未配置")
    endpoint=config["WISHPCB_CHAT_URL"]
    url=urlsplit(endpoint)
    ensure(url.scheme=="https" and url.hostname and not (url.username or url.password or url.query or url.fragment),
           "需要固定的 HTTPS 地址")
    payload=dict(model=config["WISHPCB_MODEL"],messages=[
        dict(role="system",content="仅为 SW_OUT 提议一个新的英文网络名。只返回大写英文数字下划线，首字母英文，最长24字符。"),
        dict(role="user",content=prompt)])
    request=Request(endpoint,data=json.dumps(payload).encode(),headers={
        "Authorization":"Bearer "+config["WISHPCB_API_KEY"],"Content-Type":"application/json"})
    with build_opener(ProxyHandler({}),NoRedirect()).open(request,timeout=20) as res:
        data=decode(res.read(65537).decode("utf8"))
    name=data["choices"][0]["message"]["content"].strip()
    ensure(re.fullmatch("[A-Z][A-Z0-9_]{0,23}",name) and name not in ("VIN","SW_OUT","LED_A","RETURN"),"不合规")
    return dict(name=name)


class SessionRules:
    """仅限此进程内的 SIM。设置变化使进行中的旧结果失效。"""
    def __init__(self):
        self.lock=threading.Lock()
        self.prefix=""
        self.version=0

    def read(self):
        with self.lock:
            return self.prefix,self.version

    def update(self,prefix,version):
        validate_prefix(prefix)
        with self.lock:
            ensure(type(version) is int and version==self.version,"设置已变化")
            self.prefix=prefix
            self.version+=1
            return dict(prefix=prefix,version=self.version)


def dispatch(data,session=None):
    session=session or SessionRules()
    prefix,version=session.read()
    action=data["action"]
    fields={"preferences":{"prefix","version"},"info":set(),"rename":{"name","fault"},"history":{"sample"},"suggest":{"prompt"}}
    ensure(action in fields and set(data)==fields[action]|{"action"},"输入不符")
    if action=="preferences":
        return session.update(data["prefix"],data["version"])
    if action=="info":
        rules=catalog()
        reg=discover("H07",["schematic","pcb","verify"])
        config,source=connection()
        return dict(prefix=prefix,version=version,rules={k:v["text"] for k,v in rules.items()},
                    tools=sorted(reg["tools"]),skills=sorted(reg["skills"]),
                    source=source,provider=urlsplit(config["WISHPCB_CHAT_URL"]).netloc if config else None,
                    model=config["WISHPCB_MODEL"] if config else None)
    if action=="history":
        return replay(data["sample"])
    if action=="suggest":
        result=propose(data["prompt"])
        if not result["name"].startswith(prefix):
            result["name"]=prefix+result["name"]
        ensure(len(prefix)<len(result["name"])<=24,"建议长度不符")
    else:
        ensure(type(data["fault"]) is bool,"非法选项")
        result=simulation(data["name"],data["fault"],prefix=prefix)
    ensure(session.read()==(prefix,version),"设置已变化，请刷新")
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,code,body=b"",mime="application/json"):
        self.send_response(code)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; "
                         "script-src 'nonce-"+self.server.token+"'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path!="/" or self.headers.get("Host")!=self.server.host:
            return self.reply(404)
        page=Path(__file__).with_name("workbench.html").read_text("utf8")
        self.reply(200,page.replace("@NONCE@",self.server.token).encode(),"text/html")

    def do_POST(self):
        # Windows 上带未读正文关闭连接可能让客户端收不到拒绝响应。
        # 只接收限长原始字节，通过来源检查后才解码或派发。
        lengths=self.headers.get_all("Content-Length",[])
        if (self.headers.get("Transfer-Encoding") is not None or len(lengths)!=1
                or not re.fullmatch("[0-9]{1,4}",lengths[0]) or not 0<int(lengths[0])<=4096):
            return self.reply(400)
        self.connection.settimeout(5)
        size=int(lengths[0])
        try:
            raw=self.rfile.read(size)
        except OSError:
            return self.reply(400)
        if len(raw)!=size:
            return self.reply(400)
        if (self.path!="/review" or self.headers.get("Host")!=self.server.host or
                self.headers.get("Origin")!="http://"+self.server.host or
                self.headers.get("X-WishPCB")!=self.server.token or
                self.headers.get("Content-Type")!="application/json"):
            return self.reply(403)
        try:
            result=dispatch(decode(raw.decode("utf8")),self.server.rules)
            body=json.dumps(dict(result,write_authorized=False,stage_approved=False)).encode()
        except Exception:
            return self.reply(400,b'{"status":"rejected"}')
        self.reply(200,body)


def server():
    app=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    app.host="127.0.0.1:"+str(app.server_port)
    app.token=secrets.token_hex(24)
    app.rules=SessionRules()
    return app


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--open",action="store_true")
    settings=parser.add_mutually_exclusive_group()
    settings.add_argument("--profile",action="store_true",help="允许加载 Windows 本机配置")
    settings.add_argument("--offline",action="store_true",help="忽略模型环境变量与本机配置")
    args=parser.parse_args()
    CONNECTION=(None,"强制离线") if args.offline else connection(args.profile)
    with server() as app:
        url="http://"+app.host+"/"
        print(url,flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            app.serve_forever()
        except KeyboardInterrupt:
            pass
