"""WishPCB SIM v1.1.0-rc.1 · 离线回放，无 EDA 或真实项目入口。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import math
import re
import subprocess
import sys

import 会话接续 as interview
import 音乐频谱工作流 as flow
import 音乐频谱功率策略 as power

HERE = Path(__file__).resolve().parent
REPORTS = HERE.parent / "测试报告"
QA = REPORTS / "SIM-音乐频谱-会话演练.md"
OUT = REPORTS / "WishPCB-SIM-全程回放.html"
VERSION = "wishpcb-sim-v1.1.0-rc.1 · 当前工作区技能表"


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def test(name):
    res = subprocess.run([sys.executable, "-B", "-X", "utf8", str(HERE / (name + ".py"))],
                         capture_output=True, encoding="utf8", timeout=120)
    require(res.returncode == 0, name + res.stdout + res.stderr)
    print(name, res.stdout.strip().splitlines()[-1])


def bins(freq):
    # 仅有合成数学探针的八点检验，不代表麦克风、实际音乐或 FFT 固件。
    n = 256
    x = [math.sin(2*math.pi*freq*t/n) for t in range(n)]
    return [round(abs(sum(x[t]*math.sin(2*math.pi*k*t/n) for t in range(n))) * 8 / (n/2))
            for k in (1, 2, 4, 8, 16, 32, 48, 64)]


def run(tmp):
    require(__debug__, "请勿在优化模式下运行依赖断言的测试")
    model = flow.load()
    raw = QA.read_text(encoding="utf8")
    choices = [x.strip("|").split("|") for x in raw.splitlines() if x.startswith("|QA-")]
    cases, issues, events = [], [], []
    snapshot = tmp / "checkpoint.json"
    bom = tmp / "bom.json"
    revision = 1
    receipts = {}
    retry = None

    def event(h, detail):
        require(h in {r[0][:3] for r in model["hooks"]}, "手册缺失 " + h)
        events.append([h, detail])

    def probe(label, valid, bad, fixed, target):
        require(not valid(bad), "未识别反例 " + label)
        event("H08", label + " → " + target)
        require(valid(fixed), "复验仍失败 " + label)
        issues.append([len(cases), label, target, "样例复验通过"])

    def scope(state):
        return state.get("mode") == "SIM" and state.get("actions") == []

    def step(number):
        nonlocal revision, retry
        row = model["stages"][number]
        _, title, owner, skills, docs, intent, review, fallback = row
        if number == 0:
            event("H01", "SIM · Music Spectrum")
        if number == 9:
            event("H10", "恢复前只读核对")
        event("H03", title + " · 仅模拟")
        event("H04", owner + " · 主控扮演")
        event("H05", "临时目录内的模拟对象")
        state = dict(mode="SIM", actions=[], stage=number, revision=revision)
        require(scope(state), "写入范围不合法")
        if number == 0:
            probe("恢复时混入发布权限", scope, dict(state, actions=["publish"]), state, "00")
            result = "只读工作流与会话记录，样例写入临时目录。真实立项、导出和下单均未授权。"
        elif number == 1:
            event("H02", "QA-020 后仅接收 SIM 代选")
            test("会话接续")
            interview.proxy(raw)
            require([r[3] for r in choices] == ["B"] * 8 + ["A", "B", "B", "A"], "代选变化，重新评估")
            result = "20 项真人决定与 12 项模拟代选分开。沿用双板与底座桥接假设，保留单板回退。"
        elif number == 2:
            require(all(f"QA-{i:03}" in raw for i in range(1, 21)), "真人需求链不全")
            probe("把待机算作续航", lambda active: active >= 120, 119, 120, "02")
            result = "REQ-01 拾音与频谱；REQ-02 室内连续 120 分钟；REQ-03 三键和声孔；REQ-04 后置 USB 与电源切换。"
        elif number == 3:
            test("音乐频谱功率策略")
            require(power.budget(2, 1) == (3, 0, 1) and power.budget(2, 0) is None, "补足策略异常")
            result = "DEC-01 底座供电、桥接，显示板采集和显示。两单位输入加一单位电池维持三单位负载。仅验证相对预算，实际峰值、热和续航待核。"
        elif number == 4:
            sample = {"rev": revision, "package": "模拟封装A", "count": 64, "verified": False}
            bom.write_text(json.dumps(sample), encoding="utf8")
            require(not sample["verified"], "禁止把候选标记为实料")
            result = "候选 BOM 仅建 64 颗 LED 的模拟条目。主控、麦克风、桥接、充电和保护均缺选型证据。G4 真实放行阻断。"
        elif number == 5:
            intent_map = {"桥接.TX": "主控.RX", "桥接.RX": "主控.TX", "数据输出": "LED1.DIN"}
            probe("串口方向接反", lambda obj: obj == intent_map,
                  {**intent_map, "桥接.TX": "主控.TX"}, intent_map.copy(), "05")
            result = "TEST-05 逻辑端点回读，修正 TX 接 TX。复位、启动、电平和 ERC 留待实图。"
        elif number == 6:
            test("音乐频谱工作流")
            result = "TEST-06 检查 64 个唯一坐标、右上起右下止、63 次邻接与五组板框边界。未验证焊盘、天线、按钮行程及声孔。"
        elif number == 7:
            test("CLI批次比对回归")
            ids = set(range(1, 65))
            read = set(range(1, 41))
            require(ids-read == set(range(41, 65)), "补写范围异常")
            event("H08", "在途批次禁止重放")
            result = "TEST-07 联用步骤 06 的模拟回读与 CLI 比对脚本。在途停写，稳定后只补 41–64，错位单独阻断。"
        elif number == 8:
            chain = [(i, i+1) for i in range(1, 64)]
            probe("缺少 LED32 到 LED33", lambda x: x == chain, chain[:31]+chain[32:], chain.copy(), "08")
            result = "TEST-08 仅核逻辑链连续性。未执行真实布线、回流分析或 DRC。"
        elif number == 9:
            test("闭环体验")
            previous = json.loads(snapshot.read_text(encoding="utf8"))
            require(scope(previous) and previous["stage"] == 8, "接续状态错误")
            changed = json.loads(bom.read_text(encoding="utf8"))
            changed.update(rev=2, package="模拟封装B")
            bom.write_text(json.dumps(changed), encoding="utf8")
            event("H10", "从磁盘重读 checkpoint 和 BOM")
            fresh = json.loads(bom.read_text(encoding="utf8"))
            require(previous["bom"]["package"] != fresh["package"], "未发现封装变化")
            require(set(receipts) == set(range(4, 9)), "旧版回执不全")
            receipts.clear()
            retry = 4
            event("H08", "CHG-01 封装变动，撤销 G4–G7 的旧样例回执")
            revision = fresh["rev"] + 1
            state["revision"] = fresh["rev"]
            require(fresh["count"] == 64 and not fresh["verified"], "改版证据错误")
            result = "CHG-01 磁盘回读发现 A → B。退回 04，样例回退至原封装，新修订重跑 04–08。旧版禁交付。"
        elif number == 10:
            require(receipts == {i: revision for i in range(4, 9)}, "拒绝混用旧审查回执")
            pack = {k: revision for k in ["Gerber", "钻孔", "BOM", "坐标", "预览"]}
            probe("清单混入旧版 BOM", lambda x: x == pack, {**pack, "BOM": 1}, pack.copy(), "10")
            result = "TEST-10 五类条目同版核对。只有名称和版次，无制造文件；无实图、独立审查和授权，禁止发布。"
        elif number == 11:
            for i, f in enumerate((1, 2, 4, 8, 16, 32, 48, 64)):
                require(bins(f) == [8*int(i==j) for j in range(8)], "模拟列序错误")
            require(not any(bins(0)), "静音异常")
            probe("高低频列反向", lambda a: a[0] == 8, bins(1)[::-1], bins(1), "02 → 11")
            result = "TEST-11 八个合成频点和静音通过。列序反向被检出。真实拾音、三键、功耗和样机测试全部待验。"
        else:
            result = "关闭本轮演练。真实项目未立项。后续先核电源、结构、手册及独立审查能力，再决定是否进入实物开发。"
        event("H06", result)
        event("H07", "主控自检 · " + review)
        if 4 <= number <= 8:
            require(json.loads(bom.read_text(encoding="utf8"))["rev"] == revision, "BOM 修订不匹配")
            receipts[number] = revision
        if bom.exists():
            state["bom"] = json.loads(bom.read_text(encoding="utf8"))
        snapshot.write_text(json.dumps(state), encoding="utf8")
        require(json.loads(snapshot.read_text(encoding="utf8")) == state, "存档不一致")
        event("H09", f"步骤 {number:02} / r{state['revision']}")
        if number == 12:
            event("H11", "只关闭 SIM，真实阶段保留预研")
            event("H12", "保留复现输入与回访节点")
        cases.append(dict(n=number, revision=state["revision"], row=row, result=result, trace=events.copy()))
        events.clear()

    for n in range(10):
        step(n)
    require(retry == 4 and not receipts, "换版后未撤销回执")
    for n in range(retry, 9):
        step(n)
    for n in range(10, 13):
        step(n)
    require(len({e[0] for c in cases for e in c["trace"]}) == 12, "事件缺失")
    require(all(c["revision"] == 3 for c in cases[-8:]), "回退范围不足")
    return dict(version=VERSION, cases=cases, choices=choices, issues=issues, **model)



PAGE = r"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>愿板 · 音乐频谱显示板全程回放</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#17352f;background:#f1f4ee;font:15px/1.7 system-ui,"Microsoft YaHei",sans-serif}main{max-width:1190px;margin:auto;padding:24px}
header{background:#103831;color:#fff;padding:26px 32px;border-radius:18px;display:flex;justify-content:space-between;align-items:center;gap:22px}
small,.num{font:13px/1.6 monospace;letter-spacing:1px;color:#33705e}header small{color:#b2e9b8}h1,h2,h3,p{margin:5px 0 13px}h1{font-size:clamp(23px,3vw,34px)}h2{line-height:1.4}header p{color:#d0e3db;margin:0}
button{font:inherit;cursor:pointer;padding:8px 14px;color:inherit;background:#fff;border:1px solid #cddbd1;border-radius:9px;text-align:left}button:hover,button:focus-visible{outline:2px solid #409779}
.on{background:#16594d;color:white;border-color:transparent}nav,.bar{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:17px 0}
.grid{display:grid;grid-template-columns:290px 1fr;gap:18px;align-items:start}
article,aside{padding:21px 25px;background:#fff;border:1px solid #dbe4d9;border-radius:15px;min-width:0;overflow-wrap:anywhere}
aside{padding:9px;max-height:75vh;overflow:auto}aside button{display:block;width:100%;font-size:14px;padding:8px;border:0}
.box{border-left:4px solid #399270;background:#eef8f0;padding:14px 16px;margin:13px 0}.warn{border-color:#d99639;background:#fff5df}
.row{border-top:1px solid #dbe4d9;padding:11px 0}summary{cursor:pointer;font-weight:650}details{padding:11px 0}#matrix{display:grid;grid-template-columns:repeat(8,10px);gap:5px}i{display:block;height:10px;border-radius:40%;background:#275349}i.lit{background:#b1ef91}
progress{width:100%;accent-color:#1c745f}footer{padding:17px 0;color:#46635b}
@media(max-width:760px){main{padding:10px}.grid{grid-template-columns:1fr}aside{max-height:165px}header,article{padding:16px}#matrix{display:none}nav button{font-size:14px;padding:7px}}
</style>
<main><header><div><small>WISHPCB　/　SIM · 01　　离线演练</small><h1>音乐频谱显示板 · 全程回放</h1><p>13 个阶段 · 18 个执行节点 · 1 次跨阶段回退</p><p>真实项目未立项。无工程写入、实测或生产放行。</p></div><div id="matrix" aria-hidden="true"></div></header>
<nav id="nav"></nav><div id="panel"></div><footer id="foot"></footer></main>
<script>
const d=__DATA__, $=id=>document.getElementById(id);
let index=0, tab=0, timer;
const esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const title=['执行路径','模拟问答','异常与复验','角色与维护','结项边界'];
const line=(a,b)=>'<div class="row"><b>'+esc(a)+'</b><div>'+esc(b)+'</div></div>';
const tag=(a,b)=>'<details><summary>'+esc(a)+'</summary>'+b+'</details>';
const card=(a,b)=>'<article><h2>'+a+'</h2>'+b+'</article>';
function stop(){clearInterval(timer);timer=null}
function jump(i){stop();tab=0;index=Math.max(0,Math.min(i,d.cases.length-1));draw()}
function draw(){
 $('matrix').innerHTML=Array.from({length:64},(_,i)=>'<i class="'+(7-Math.floor(i/8)<[3,6,5,8,4,6,2,4][(i+index)%8]?'lit':'')+'"></i>').join('');
 $('nav').innerHTML=title.map((t,i)=>'<button class="'+(tab===i?'on':'')+'" onclick="stop();tab='+i+';draw()">'+t+'</button>').join('');
 const c=d.cases[index], r=c.row;
 let html='';
 if(tab===0){
 const menu=d.cases.map((x,i)=>'<button class="'+(i===index?'on':'')+'" onclick="jump('+i+')">'+x.row[0]+'　'+esc(x.row[1])+' · r'+x.revision+'</button>').join('');
 const sk=d.skills.filter(x=>r[3].split(' ').includes(x[0])).map(x=>line(x[0]+' '+d.catalog[x[0]][1]+' · '+d.catalog[x[0]][2],x[1]+' / '+x[3])).join('');
 const docs=d.docs.filter(x=>r[4].split(' ').includes(x[0])).map(x=>line(x[0]+' '+x[1],x[2])).join('');
 html='<div class="grid"><aside>'+menu+'</aside><article><small>节点 '+(index+1)+' / 18　·　'+r[2]+'　·　模拟修订 r'+c.revision+'</small><h2>'+esc(r[1])+'</h2><progress max="18" value="'+(index+1)+'"></progress><div class="bar"><button onclick="jump(index-1)">上一步</button><button class="on" onclick="play()">'+(timer?'暂停':'自动回放')+'</button><button onclick="jump(index+1)">下一步</button><button onclick="jump(9)">跳到换版</button></div><div class="box">'+esc(c.result)+'</div>'+line('阶段任务',r[5])+line('审查要求',r[6])+line('不满足时',r[7])+tag('事件日志 · '+c.trace.length,c.trace.map(x=>line(x[0],x[1])).join(''))+tag('Skill 路由 · '+r[3],'<p>列出适用方法。草案只作预演，不代表安装或执行。</p>'+sk)+tag('文档去向 · '+r[4],'<p>真实项目映射。模拟仅写演练记录和临时数据。</p>'+docs)+'</article></div>';
 } else if(tab===1)html=card('模拟需求方 · 12 项代选','<p>真人答复截至 QA-020。以下均为模拟选择，不能转成用户授权。</p>'+d.choices.map(x=>line(x[0]+'　'+x[1],'代选 '+x[3]+'　'+x[4])).join(''));
 else if(tab===2)html=card('异常与复验','<p>点击查看对应节点。反例复验只覆盖离线数据。</p>'+d.issues.map((x,i)=>'<div class="row"><button onclick="jump('+x[0]+')">#'+(i+1)+'　'+esc(x[1])+'</button>　回到 '+esc(x[2])+' · '+x[3]+'</div>').join('')+'<div class="box warn">CHG-01　r1 → r2 封装变化，撤销旧结论。r3 回退至原封装，从 04 重跑至 08。</div><button onclick="jump(9)">定位 BOM 换版</button>');
 else if(tab===3)html=card('角色与维护','<p>同一主控扮演七个角色。事件日志由本地脚本生成，不等于宿主 Hook 或独立 Agent 签字。</p>'+d.roles.map(x=>line(x[0],x.slice(1).join(' / '))).join('')+tag('12 个事件的职责与触发条件',d.hooks.map(x=>line(x[0],x.slice(1).join(' / '))).join('')));
 else html=card('演练已结束 · 产品保持预研','<div class="box">完成从接入、代答、系统设计到模拟结项的流程回放。覆盖坐标、批次恢复、功率策略、换版及交付反例。</div>'+line('尚无证据','器件库存及手册、真实工程、ERC / DRC、制造文件、样机和两小时实测。')+line('转实际的第一步','重新核对真人决定、代选和授权。先验证电源和机械约束，按最早受影响阶段复审。')+line('复验命令','python -B -X utf8 03-开发工具/测试与实验/回归测试/愿板全程回放.py')+'<button onclick="jump(0)">重新浏览</button>');
 $('panel').innerHTML=html;
 if(tab===0){const a=document.querySelector('aside');a.scrollTop=a.querySelector('.on').offsetTop-a.firstElementChild.offsetTop-85}
}
function play(){if(timer)stop();else{if(index===17)index=0;timer=setInterval(()=>{index++;if(index>=17)stop();draw()},4000)}draw()}
$('foot').textContent=d.version+'　|　#嘉立创EDA AI生态热身赛　|　此页离线展示已记录结果，播放不会调用工具。';draw();
</script></html>"""


if __name__ == "__main__":
    with TemporaryDirectory(prefix="wishpcb-sim-") as folder:
        data = run(Path(folder))
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    page = PAGE.replace("__DATA__", payload)
    if sys.argv[1:] == ["--build"]:
        OUT.write_text(page, encoding="utf8")
    require(OUT.read_text(encoding="utf8") == page, "回放与证据不一致，检查后用 --build 更新")
    print(VERSION, "13 阶段 / 18 节点 / 12 事件，模拟完成，真实发布阻断")
