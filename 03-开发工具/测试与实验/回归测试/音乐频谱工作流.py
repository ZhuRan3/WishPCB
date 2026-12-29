"""生成隔离演练页并检查 S01 路由、坐标、批次恢复。无产品写入。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import re
import subprocess
import sys

root = Path(__file__).resolve().parents[3]
tools = root/'03-开发工具'
manual = root/'.agents/skills/hardware-workspace/references/硬件研发工作流.md'
dest = Path(__file__).resolve().parents[1]/'测试报告/音乐频谱显示板-工作流体验.html'


def load():
    body = manual.read_text(encoding='utf8')
    def table(left):
        return [s.strip('|').split('|') for s in body.splitlines()
                if re.match(r'^\|'+left, s)]
    stages = table(r'\d\d\|')
    hooks = table(r'H\d\d ')
    docs = table('D[0-8]\\|')
    how = table(r'S\d\d\|')
    roles = body.split('## Agent 分工')[1].split('**实际委派方法**')[0]
    roles = [s.strip('|').split('|') for s in roles.splitlines() if s.startswith('|')][2:]
    catalog = {}
    idx = (tools/'Skill管理与索引.md').read_text(encoding='utf8')
    for row in (tools/'Skill发展路线图.md').read_text(encoding='utf8').splitlines():
        if not re.match(r'^\|S\d\d\|',row):
            continue
        sid, _, name, title, status = row.strip('|').split('|')[:5]
        if status=='试运行':
            assert ('|'+sid+'|') in idx and (root/'.agents/skills'/name/'SKILL.md').is_file()
        catalog[sid] = [name,title,status]
    assert len(stages)==13 and [r[0] for r in stages]==[f'{i:02}' for i in range(13)]
    assert len(roles)==7 and len(hooks)==12 and len(docs)==9
    assert all(len(r)==8 for r in stages)
    assert {r[0] for r in how}==set(catalog)==set(' '.join(r[3] for r in stages).split())
    assert len(how)==35 and all(r[1] in {x[0] for x in roles} for r in how)
    assert set(' '.join(r[4] for r in stages).split())=={r[0] for r in docs}
    return dict(stages=stages,hooks=hooks,docs=docs,skills=how,roles=roles,catalog=catalog)


def check_outline(xy):
    """QA-020：原例几何敏感性。扰动量不是装配公差或获准改板范围。"""
    xs, ys = zip(*xy)
    assert sorted(set(xs)) == sorted(set(ys)) == list(range(5, 76, 10))
    span = max(xs) - min(xs)
    # 横向居中、顶排不移，预留底部 30 mm，候选本体高 5 mm。
    for width, height, margin, gap in [
        (80, 110, 5, 2.5),
        (82, 110, 6, 2.5),
        (78, 110, 4, 2.5),
        (80, 112, 5, 4.5),
        (80, 107, 5, -0.5),
    ]:
        assert (width - span) / 2 == margin
        assert height - 30 - (max(ys) + 2.5) == gap
    print("QA-020 板框敏感性 5 例通过，含末排侵入功能区反例")


def check_geometry():
    rows=[]
    for i in range(64):
        row,col = divmod(i,8)
        x = 5+10*(col if row%2 else 7-col)
        rows.append(dict(key=f'LED{i+1}',net=f'D{i}',x=str(x),y=str(5+10*row)))
    xy=[(int(o['x']),int(o['y'])) for o in rows]
    assert xy[0]==(75,5) and xy[-1]==(75,75) and len(set(xy))==64
    assert all(abs(x-X)+abs(y-Y)==10 for (x,y),(X,Y) in zip(xy,xy[1:]))
    check_outline(xy)
    plan=dict(project='SIM',document='SPECTRUM',baseline='SIM-r1',batch='L',unit='mm',objects=rows)
    with TemporaryDirectory() as temp:
        a,b=Path(temp)/'plan.json',Path(temp)/'readback.json'
        a.write_text(json.dumps(plan),encoding='utf8')
        def compare(items,code,busy=False):
            b.write_text(json.dumps(dict(plan,objects=items,complete=True,in_flight=busy)),encoding='utf8')
            r=subprocess.run([sys.executable,'-B','-X','utf8',tools/'自动化脚本/reconcile_batch.py',a,b],
                             text=True,encoding='utf8',capture_output=True,timeout=20)
            assert r.returncode==code,(r.stdout,r.stderr)
            return json.loads(r.stdout)
        compare(rows[:40],2,True)
        part=compare(rows[:40],1)
        delta=[o for o in rows if o['key'] in part['missing']]
        assert len(delta)==24 and len(part['matched'])==40
        assert len(compare(rows[:40]+delta,0)['matched'])==64
        assert compare([dict(rows[0],x='5')]+rows[1:],2)['conflicts']==['LED1']
    print('SIM 坐标 64，邻接 63，在途阻断，40+24，错位阻断')
    return xy


# 下面均为教学分支，不接受真实工程路径或授权输入。
choices=[
['这是什么任务？','进入隔离演练','直接创建正式工程','本轮只体验流程。不能执行真实初始化、注册永久编号或打开 EDA。','用户已指定桌面摆件、USB 主供电、保留电池切换。真实状态为未立项。'],
['立项条件还没有确认，如何继续？','保留真实未立项，模拟跨过 G1','把项目名称当成正式批准','名称只用于识别，不能推导立项授权。','待决：LED 区域与正面限制、最高亮度、切换容许重启、续航、音频频段和响应延迟。'],
['“正面只放灯珠与去耦”与“尽量全部顶层”如何处理？','记录冲突，暂按上部灯区专用演练','直接决定双面贴装','下侧功能区能否正面放置器件仍须确认。不能擅自确定贴装面。','假设上部 80 mm 为显示区，下侧 30 mm 为功能区。这个假设不是用户决定。'],
['能否仅凭 0.75 A 自恢复保险丝冻结亮度？','分工况预算，限亮作为待验候选','将 750 mA 全部分给灯阵','还要扣除其他负载、充电和损耗。保险丝标称值不能代替允许的供电预算。','暂选预算约束路线。备选为重新设计供电。USB 独供、边充边用、电池独供、切换、故障全亮均待核。'],
['哪些器件可以直接冻结？','候选先查原厂资料与实际在售型号','直接沿用旧板料号和库存','同系列不能替代具体型号、引脚、电平或可购性证据。','候选未定型。补齐 3V3 余量、LED 电源轨、数据电平、麦克风接口、路径管理与保护。'],
['ERC 没有告警，是否足以确认电路？','逐网回查，保留未审项','标记原理图通过','尚未生成工程。即使 ERC 通过也不能替代逻辑和原件审查。','核对 USB-C、CH340C、双 NPN、RST/BOOT、三功能键、ESP32 与 I²S，未运行真实 ERC。'],
['如何检查点阵起点、终点和功能区？','先用板正面左上角作几何基准','按 LED 外框到板边 5 mm 排列','原需求给的是中心距。真实 EDA 坐标方向和封装原点须另核。','中心从 (75,5) 至 (75,75) mm，8 行蛇形。灯区余量需结合封装、去耦和机械条件审核。'],
['写入中断，只读到 40 颗，下一步？','先排除在途和冲突，再模拟补缺','整批重写 64 颗','重放可能重复。先读回身份、键、坐标、网络和在途状态。','离线样例确认差集为 LED41 至 LED64，补齐后共 64 个键。这里只检查几何与模拟键值。'],
['DRC 为零就能宣称整板合格吗？','复核覆盖、回流、结构与可制造性','直接申请下单','DRC 不能验证整机功能、音频表现或电源可靠性。','只形成 G7 审查计划。PCB 尚不存在，没有真实 DRC 结论。'],
['恢复后发现 BOM 变更，如何处理？','追溯 G4 并核实受影响的接口与封装','按旧版回执续跑','历史成功结论不能跨版本直接复用。必须核对变更原文、基线和当前写入权。','模拟变更只改采购备注，逐项比对型号、封装和接口后复用未变部分。若实质换料则退回 G4。'],
['当前能交付哪些内容？','只展示交付检查单','生成生产包并对外发送','未获 G7 证据与发布授权，不能导出真实制造包或下单。','检查 Gerber、钻孔、BOM、坐标、面别、旋转和版本。真实包为空。'],
['没有样机时如何记录测试结果？','写验证计划，保留实际值为空','直接填写预期通过','预期不等于实测。样机、固件和观测证据必须一一对应。','计划：已知音频与静音输入、模式/阈值/速度键、USB 插拔、充电保护、下载恢复和故障复验。'],
['本次可以关闭什么？','结束演练，保留待核事项','正式结项并沉淀为已验证方案','本次没有真实产品，也没有实物验收证据。','演练闭环。保留未核实的电源与布局条件、专业 Skill 缺口以及下一轮建议。']
]

page = r"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>音乐频谱显示板 · 研发演练</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#193535;background:#eef1ed;font:15px/1.65 system-ui,"Microsoft YaHei",sans-serif}header{background:#123439;color:#fff;padding:19px 5%}h1{font-size:clamp(21px,3vw,31px);margin:3px 0}h2,h3,p{margin:6px 0 12px}h2{font-size:23px;line-height:1.45}h3{font-size:16px}small,.mono{letter-spacing:1px;font:600 13px/1.7 monospace;color:#29665a}header small{color:#99e6c8}header p{color:#e0eeeb;margin-bottom:0}.wrap{max-width:1290px;margin:auto}main{display:grid;grid-template-columns:215px minmax(0,1fr) 310px;gap:18px;padding:22px 14px}.box{border:1px solid #d4dfd9;background:#fff;border-radius:15px;padding:20px;margin-bottom:14px;min-width:0}section,aside,nav{min-width:0}button,.import{font:inherit;cursor:pointer;border:1px solid #cad7d0;background:#fff;padding:9px 12px;border-radius:8px;color:#123439;text-align:left}button:hover,.import:hover{border-color:#15705b;background:#eaf7f2}button:focus-visible,summary:focus-visible{outline:3px solid #d68c30}nav button{display:flex;align-items:center;width:100%;border:0;background:none;gap:8px;font-size:14px;margin:2px 0;padding:9px}nav b{font:13px monospace;color:#648681}button.sel,.primary{background:#146651;color:white;border-color:#146651}button.sel b{color:#aeead8}.primary:hover{background:#155447}button:disabled{cursor:default;opacity:.5}progress{accent-color:#146651;width:100%}.tools{display:flex;gap:7px;flex-wrap:wrap;margin-top:12px}.tools>*{font-size:13px;padding:7px 9px}.msg{background:#fff1d9;color:#794600;border-radius:9px;padding:12px;margin:10px 0}.good{background:#e1f5ec;color:#145440}.choices{display:grid;gap:8px}textarea{resize:vertical;padding:11px;width:100%;min-height:74px;font:inherit;color:inherit;border-radius:8px;border:1px solid #c9d9d3}summary{cursor:pointer;padding:6px 0;font-weight:600}details{border-top:1px solid #dde6e0;padding:5px 0;overflow-wrap:anywhere}details p{font-size:14px}.board{background:#173b3c;color:white;text-align:center;padding:15px}.board small{color:#9ee0c6}.board svg{width:100%;max-height:325px;display:block}.board p{font-size:13px;margin:4px}.note{color:#496463;font-size:13px}.tag{display:inline-block;border-radius:5px;background:#e3f3ed;padding:2px 6px;font-size:12px;color:#146651}.draft{background:#fff1da;color:#805000}#flags{font-size:13px;margin:9px 0;overflow-wrap:anywhere}#route{font-size:14px}.lead{font-size:15px;margin-bottom:15px}.foot{margin:0 auto 25px;padding:0 20px;color:#425b58}.feedback{font-size:14px;border-left:3px solid #d19e55;padding-left:10px;margin-top:9px}#notice{color:#fed783}#all{max-height:430px;overflow:auto}
@media(max-width:1060px){main{grid-template-columns:190px minmax(0,1fr)}aside{grid-column:2}.board svg{max-height:235px}}@media(max-width:740px){main{display:block;padding:12px}#steps{display:flex;overflow:auto;margin-bottom:8px}nav button{white-space:nowrap;width:auto}.box{padding:15px}.tools{gap:5px}body{font-size:14px}nav{margin-bottom:12px}}
</style>
<header><div class="wrap"><small>SIM  /  MUSIC SPECTRUM　·　离线演练</small><h1>音乐频谱显示板 · 从想法到结项</h1><p>桌面摆件 · USB 主供电 · 保留电池切换　｜　未立项 · 不连接 EDA</p>
<div class="tools"><button id="save">保存进度 JSON</button><button id="load">恢复进度</button><input type="file" id="file" accept=".json" hidden><button id="export">导出过程记录 MD</button><button id="resume">回到当前步骤</button></div><div id="notice" role="status"></div></div></header>
<main class="wrap">
<nav><small id="count"></small><progress value="0" max="13"></progress><div id="steps"></div><p class="note">可预览任意阶段。完成当前练习后顺序推进。进度只在本页内存中，关闭前请保存。</p></nav>
<section><div class="box"><small id="top"></small><h2 id="title"></h2><p id="case" class="lead"></p><div id="flags"></div><div id="decision"></div><div id="response" aria-live="polite"></div><div id="actions" class="tools"></div></div>
<div class="box"><h3>本轮工作单</h3><div id="work"></div><label for="memo"><b>你的意见或待确认项</b></label><textarea id="memo" maxlength="1800" placeholder="例如：下方 30 mm 可放顶层模块吗？请保留为待决。"></textarea><p class="note">作为演练反馈随进度和记录导出，不自动修改正式需求。不要填写密钥。</p></div>
<div class="box"><h3>执行清单</h3><div id="route"></div></div></section>
<aside><div class="box board"><small>正面示意　/　80 × 110 mm</small><svg id="pcb" viewBox="-7 -5 94 120" role="img" aria-label="LED 蛇形坐标示意"></svg><p id="boardnote"></p></div>
<div class="box"><h3>真实项目边界</h3><p>G1 未批准。没有正式工程、BOM 库存证明、DRC 报告、生产包或样机实测。</p><details><summary>候选器件与接口</summary><p>64 × WS2812B 5050，ESP32-WROOM-32E-N4，INMP441，CH340C，双 NPN，RST、BOOT、模式、阈值、速度。USB-C 与单节电池；保护、充电及供电切换待核。</p></details><details open><summary>当前接续摘要</summary><div id="pack"></div></details></div>
<div class="box"><details><summary>谁维护谁的工作？</summary><div id="roles"></div></details><details><summary>全部 35 项 Skill</summary><div id="all"></div></details></div></aside></main>
<div class="foot wrap">演练题的选择只用于验证工作流逻辑。图中位置是几何推导，不是 PCB 工程。所有技术条件须由真实资料和工程复验。</div>
<script>
const d=__DATA__, $=id=>document.getElementById(id);
const esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const init=()=>({version:d.version,mode:'SIM',done:0,memos:Array(13).fill(''),events:[],hold:false});
let st=init(),i=0;const current=()=>Math.min(st.done,12);
const hlist=j=>[1,2,3,4,...([5,6,7,8,10].includes(j)?[5,6]:[]),7,8,9,10,...([10,11,12].includes(j)?[11,12]:[])];
const summary=(j)=>d.stages[j][0]+' · '+d.stages[j][1];
function pack(){return ['SIM / '+d.version,'已完成 '+st.done+'/13 项演练，真实状态：未立项。','下一步：'+(st.done===13?'讨论记录中的改进建议':summary(current())),st.hold?'H08 暂停相关动作，先核实当前问题。':'无真实写入，未启动任何 Agent。','基线：桌面、USB 主供电、保留电池切换。','仍待核：亮度、供电、装配面与实测。','最近记录：'+(st.events.at(-1)||'暂无')].join('\n')}
function board(n){
const cells=d.xy.map(([x,y],k)=>'<rect x="'+(x-2.5)+'" y="'+(y-2.5)+'" width="5" height="5" rx=".8" fill="'+(k>=n?'#375557':k===0||k===63?'#ffc06d':'#a3f5d5')+'"><title>LED'+(k+1)+' · '+x+', '+y+' mm</title></rect>').join('');
$('pcb').innerHTML='<rect width="80" height="110" rx="3" fill="#0e292c" stroke="#6a9991" stroke-width=".45"/><polyline points="'+d.xy.slice(0,n).map(p=>p.join(',')).join(' ')+'" fill="none" stroke="#65b19d" stroke-width=".8"/>'+cells+'<path d="M0 80 H80" stroke="#99d3c3" stroke-width=".35" stroke-dasharray="2 1"/><g fill="#c8eae1" font-size="4" text-anchor="middle"><text x="40" y="93">下侧功能区 30 mm</text><text x="40" y="100">装配面待确认</text></g><g fill="#ffcc87" font-size="4"><text x="81" y="6">1</text><text x="81" y="76">64</text></g>';
$('boardnote').textContent=n===40?'中断样例 · 已回读 40 / 64':'几何示意 · 右上起，右下止，行距 10 mm'}
function info(name,body,open=false){return '<details '+(open?'open':'')+'><summary>'+name+'</summary>'+body+'</details>'}
function method(k){const r=d.skills.find(x=>x[0]===k),[name,title,status]=d.catalog[k];return info(k+' '+esc(title)+' <span class="tag '+(status==='试运行'?'':'draft')+'">'+(status==='试运行'?'试运行':'方法草案')+'</span>','<small>'+esc(name)+'</small><p>'+esc(r[1]+' · '+r[2])+'</p><p>'+esc(r[3])+'</p>')}
function btn(node,text,fn,cls=''){const b=document.createElement('button');b.textContent=text;b.className=cls;b.onclick=fn;node.append(b)}
function go(j){i=j;render();window.scrollTo(0,0)}
function log(s){st.events.push(summary(i)+' / '+s)}
function choose(ok){
 if(i!==st.done)return;
 const q=d.choices[i];log((ok?'模拟复核 · ':'H08 暂停 · ')+(ok?q[1]:q[2]));
 if(!ok){st.hold=true;render();return}
 if(st.hold)log('H10 已重读本轮依据，重新判断');
 st.hold=false;st.done++;render()
}

function render(){
 $('notice').textContent='';
 const r=d.stages[i],q=d.choices[i],past=i<st.done,preview=i>st.done;
 $('steps').textContent='';$('count').textContent=st.done+' / 13　模拟进度';document.querySelector('progress').value=st.done;
 d.stages.forEach((x,j)=>{const t=['接入与查重','预研与立项','最小定义','电源与架构','选型与电路','原理图','阵列布局','中断恢复','布线与整板','变更与接续','交付候选','样机计划','结项复盘'];btn($('steps'),(j<st.done?'✓ ':x[0]+'  ')+t[j],()=>go(j),j===i?'sel':'')});
 $('top').textContent='STEP '+r[0]+'　/　'+(past?'已演练':preview?'预览 · 未执行':'当前练习');
 $('title').textContent=r[1];$('case').textContent=r[5];
 $('flags').textContent='负责 · '+r[2]+'　 / 　'+r[3];
 $('memo').value=st.memos[i];$('response').textContent='';$('actions').textContent='';
 $('decision').innerHTML='<h3>'+esc(q[0])+'</h3><div class="choices" id="options"></div>';
 if(past){
 $('response').innerHTML='<div class="msg good"><b>'+esc(q[1])+'</b><br>'+esc(q[4])+'</div>';
 if(i<12)btn($('actions'),'下一步 →',()=>go(i+1),'primary');else btn($('actions'),'导出演练复盘',report,'primary')
 }else if(preview){
 $('response').innerHTML='<p>'+esc(q[4])+'</p>';btn($('actions'),'返回当前练习',()=>go(current()),'primary')
 }else{
 const order=[1,2,2,1,2,1,1,2,1,2,2,1,2];for(let k of [order[i],3-order[i]])btn($('options'),q[k],()=>choose(k===1));
 if(i===9)btn($('actions'),'注入变更：封装已换，退回 G4',()=>{
 log('H08 · 封装实质变化，04 至 08 的既有演练回执失效，历史事件保留。');
 st.done=4;st.hold=false;go(4);
 $('notice').textContent='变更演练：核对新封装和引脚后，从 G4 重新检查。先前尝试留在导出轨迹中。'
 });
 if(st.hold)$('response').innerHTML='<div class="msg"><b>H08 · 暂停并复核</b><br>'+esc(q[3])+'<br>回看工作单，重新选择。</div>';
 }
 $('work').innerHTML='<b>验收依据</b><p>'+esc(r[6])+'</p><b>失败退回</b><p>'+esc(r[7])+'</p>';
 if(i===3)$('work').innerHTML+=info('试算每颗 LED 的平均电流分配','<p>示例仅演示同一 LED 电源轨的除法。假设已扣除其他负载、损耗和余量，拖动剩余电流。不是保险丝限值或实测数据。</p><input aria-label="模拟灯阵剩余电流" id="slider" type="range" min="64" max="1280" step="64" value="320"><p id="amount"></p><p>还需按实际器件复核峰值、启动、全白、温升及充电并发条件。</p>',true);
 if(i===3){const update=()=>{$('amount').textContent=$('slider').value+' mA ÷ 64 = '+(Number($('slider').value)/64)+' mA / 颗（仅演算）'};$('slider').oninput=update;update()}
 const ids=[...new Set([...r[3].split(' '),'S04','S17'])];
 $('route').innerHTML=info('文档 · '+r[4],d.docs.filter(x=>r[4].split(' ').includes(x[0])).map(x=>'<p><b>'+esc(x[0]+' '+x[1])+'</b><br>'+esc(x[2])+'</p>').join(''),true)+info('Hook · 按事件触发',hlist(i).map(n=>{let x=d.hooks[n-1];return '<p><b>'+esc(x[0])+'</b> · '+esc(x[1])+'<br>'+esc(x[2])+'<br>'+esc(x[3])+'</p>'}).join(''))+'<h3>按需读取的 Skill</h3>'+ids.map(method).join('');
 $('pack').innerHTML='<p class="note">'+esc(pack()).replaceAll('\n','<br>')+'</p>';
 board(i===7&&!past?40:64)
}
function download(name,content){const u=URL.createObjectURL(new Blob([content],{type:'text/plain;charset=utf-8'}));const a=document.createElement('a');a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),3000)}
function report(){
 let lines=['# 音乐频谱显示板 · 模拟工作流记录','',pack(),'','## 场景与边界','用户选择：桌面摆件，USB 供电为主，保留电池切换需求。','其余选项为演练。禁止用作真实确认、工程证据或下单授权。',''];
 for(let j=0;j<13;j++){if(j>=st.done&&!st.memos[j]&&j!==current())continue;
 let r=d.stages[j],q=d.choices[j];lines.push('## '+summary(j),'',q[0],j<st.done?'模拟选择：'+q[1]+'。'+q[4]:'本项未完成。','责任与路由：'+r[2]+' · '+r[3]+' · S04 / S17','依据：'+r[6],'不满足：'+r[7],...d.docs.filter(x=>r[4].split(' ').includes(x[0])).map(x=>'- '+x[0]+' '+x[1]),'','演练反馈（未转为项目决定）','',...st.memos[j].split('\n').map(l=>'    '+l),'')}
 lines.push('## 操作轨迹','',...st.events.map(x=>'    '+x),'','## 后续','回到原始需求确认亮度、供电、电池与装配边界。真实工作从查重和立项评估开始。');
 download('SIM-音乐频谱-过程记录.md',lines.join('\n'))
}
$('roles').innerHTML=d.roles.map(x=>info(esc(x[0]),'<p>'+esc(x[1])+'</p><p>'+esc(x[2])+'</p>')).join('');
$('all').innerHTML=d.skills.map(x=>method(x[0])).join('');
$('memo').oninput=e=>st.memos[i]=e.target.value;
$('save').onclick=()=>download('SIM-音乐频谱-进度.json',JSON.stringify(st,null,2));
$('load').onclick=()=>$('file').click();
$('file').onchange=async e=>{
 const f=e.target.files[0];e.target.value='';if(!f)return;
 try{if(f.size>2000000)throw Error();const v=JSON.parse(await f.text());
 if(v.version!==d.version||v.mode!=='SIM'||!Number.isInteger(v.done)||v.done<0||v.done>13||typeof v.hold!=='boolean'||(v.hold&&v.done===13)||!Array.isArray(v.memos)||v.memos.length!==13||!Array.isArray(v.events)||![...v.events,...v.memos].every(x=>typeof x==='string'&&x.length<=1800))throw Error();
 if((st.events.length||st.memos.some(Boolean))&&!confirm('载入会替换本页进度。请确认已保存当前记录。'))return;
 st={mode:'SIM',version:d.version,done:v.done,hold:v.hold,memos:v.memos,events:v.events};go(current());$('notice').textContent='H10 · 已载入模拟进度。请核对接续摘要和意见，未恢复真实授权。'
 }catch{$('notice').textContent='拒绝载入：请使用同版 SIM 进度文件，当前进度不变。'}
};
$('export').onclick=report;$('resume').onclick=()=>go(current());render();
</script></html>"""

if __name__=='__main__':
    data=load()
    data['xy']=check_geometry()
    data['choices']=choices
    assert len(choices)==len(data['stages']) and all(len(q)==5 for q in choices)
    raw=json.dumps(data,ensure_ascii=False)
    data['version']='SIM-'+hashlib.sha256((raw+page).encode()).hexdigest()[:12]
    content=page.replace('__DATA__',json.dumps(data,ensure_ascii=False).replace('<',r'\u003c'))
    if '--build' in sys.argv:
        dest.write_text(content,encoding='utf8')
    assert dest.read_text(encoding='utf8')==content, '体验页与编排手册不同步'
    print(data['version'],'13 / 12 / 35 / 7 / 9 OK')
