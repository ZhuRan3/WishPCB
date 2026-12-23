from pathlib import Path
import sys,subprocess,shutil,json,re,hashlib,datetime,argparse,os
from urllib.parse import unquote
root=Path(__file__).resolve().parents[2]
os.chdir(root)
projects=Path('06-硬件项目')
pre=projects/'00-想法与预研'
index=Path('项目索引.md')
tmpl=Path('04-项目模板')
q=Path('01-需求与讨论')
today=str(datetime.date.today())
official=Path('02-官方与参考资料/嘉立创EDA专业版')
def check(ok,msg):
 if not ok:raise SystemExit(str(msg))
def safe(p):
 p=Path(p).absolute()
 check(p.resolve()==p and p.is_relative_to(root),f'路径异常 {p}')
def read(p):return p.read_text(encoding='utf-8-sig')
def put(p,s):
 safe(p);p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('x',encoding='utf8') as f:f.write(s.rstrip()+'\n')
def change(p,old,s):
 safe(p);check(read(p)==old,'文档已有变化，请核对')
 tmp=p.with_suffix('.pending')
 put(tmp,s);os.replace(tmp,p)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def snapshot(p):
 out={}
 for f in p.rglob('*'):
  safe(f)
  if f.is_file():out[str(f.relative_to(p))]=digest(f)
 return out
def keep(folder):
 safe(folder)
 folder.mkdir(exist_ok=True,parents=True)
 if not any(folder.iterdir()):put(folder/'.gitkeep','')
archive=projects/'99-历史归档'
def identity_map():
 entries={}
 used=set()
 names=set()
 text=read(index)
 check('|项目|位置|状态|永久编号|历史名称|硬件版本|产品系列|来源项目编号|' in text,'项目索引结构异常')
 for line in text.splitlines():
  if not line.startswith('|') or line.startswith(('|项目|位置|','|---')):continue
  fields=line.strip('|').split('|')
  check(len(fields)==8,'项目索引列异常 '+line)
  name,link,status,uid,aliases,version,series,origin=fields
  check(re.fullmatch(r'HW-[0-9]{4,}',uid) and uid not in used,'编号重复或无效 '+uid)
  used.add(uid)
  for key in [name]+([] if aliases=='—' else aliases.split('、')):
   key=key.strip().casefold()
   check(key and key not in names,'名称或曾用名冲突 '+key)
   names.add(key)
  match=re.fullmatch(r'\[[^]]+\]\(([^)]+)\)',link)
  check(match,'项目链接格式错误 '+link)
  file=Path(unquote(match[1]))
  parent=file.parent
  check(parent.parent in (pre,projects,archive) and parent.name==name and file.name=='README.md','项目路径与名称不一致 '+link)
  safe(file)
  check(file.is_file() and re.findall(r'^永久编号：(.*)$',read(file),re.M)==[uid],'编号与项目 README 不符 '+name)
  entries[parent]=fields
 check(used=={f'HW-{i:04d}' for i in range(1,len(used)+1)},'编号断档，请先根据历史恢复索引')
 from graphlib import TopologicalSorter,CycleError
 graph=TopologicalSorter()
 for _,_,_,uid,_,_,series,origin in entries.values():
  check(series.strip() and origin.strip(),'系列或来源未填，无值请用 — '+uid)
  parents=[] if origin=='—' else origin.split('、')
  check(len(set(parents))==len(parents) and set(parents)<=used,'来源项目缺失或重复 '+uid)
  graph.add(uid,*parents)
 try:graph.prepare()
 except CycleError as exc:raise SystemExit('来源关系成环 '+str(exc.args[1]))
 for base in (pre,projects,archive):
  if not base.exists():continue
  for folder in base.iterdir():
   if folder.is_dir() and folder not in (pre,archive):
    check(folder in entries,'未登记目录 '+str(folder))
 return entries,names
def check_project_write(p,entries=None):
 if entries is None:entries=identity_map()[0]
 check(p in entries,'项目未登记')
 status=entries[p][2].strip()
 check(p.parent!=archive and status not in ('归档','已归档','终止','已终止'),
       '终止或归档项目只读，需明确恢复授权并核对状态')
def setup(name,approval,formal,baseline=None):
 lock=index.with_suffix('.lock')
 try:lock.touch(exist_ok=False)
 except FileExistsError:raise SystemExit('建档锁已存在，请核对任务是否中断')
 try:
  build_project(name,approval,formal,baseline)
  identity_map()
 finally:lock.unlink()
def build_project(name,approval,formal,baseline=None):
 check(not formal or approval.strip(),'缺立项依据')
 x,y=pre/name,projects/name
 for f in [x,y,index,projects/'99-历史归档'/name]:safe(f)
 check(not (projects/'99-历史归档'/name).exists(),'历史重名')
 target=y if formal else x
 check(not target.exists() and not y.exists(),'已有同名项目，禁止重复创建')
 old=read(index)
 entries,names=identity_map()
 if x in entries:
  check_project_write(x,entries)
  _,_,_,uid,aliases,version,series,origin=entries[x]
 else:
  check(name.casefold() not in names,'当前名或历史名称已登记，请先核对项目')
  uid,aliases,version,series,origin=f'HW-{len(entries)+1:04d}','—','—','—','—'
 tag='|'+name+'|'

 matches=[l for l in old.splitlines() if l.casefold().startswith(tag.casefold())]
 check(len(matches)==int(x.exists()),'索引与磁盘不符')
 phase='正式' if formal else '预研'
 src=tmpl/(phase+'项目模板')
 files={Path('README.md'):'# '+name+'\n\n永久编号：'+uid+'\n\n'+read(src/'README.md').split('\n',1)[1]}
 if formal:
  files[Path('AGENTS.md')]=read(src/'AGENTS.md')
  template=read(tmpl/'文档模板/立项摘要模板.md')
  if baseline:
   summary=read(Path(baseline))
   parts=re.split(r'^## (.+)$',summary,flags=re.M)
   check(parts[1::2]==re.findall(r'^## (.+)$',template,re.M),'立项摘要栏目不匹配')
   check(all(s.strip() and s.strip()!='待补录' for s in parts[2::2]),'请补齐摘要或明确标记待确认事项')
   summary=summary.strip()
   status='已收录，按 B01-004 核对确认范围'
  else:
   summary=template.replace('待补录',f'{name} · {uid}',1)
   status='待补录，尚未形成完整基线'
  files[Path('立项记录.md')]=(f'# {name} · {uid} · {today}\n\n批准依据　{approval}\n\n'
     f'初始立项基线 · {status}\n\n{summary}\n')
  if not x.exists():files[Path('README.md')]+='\n[初始立项基线](立项记录.md)\n'
 docs='原始需求 项目背景 产品最小定义 Q&A 立项评估'.split()
 if formal:docs+=' 需求清单 需求变更记录 项目专属规则 规则例外记录'.split()
 for n in docs+['项目状态']:
  rel=Path(n+'.md') if n=='项目状态' else q/(n+'.md')
  files[rel]=read(tmpl/'文档模板'/(n+'模板.md'))
 entry=f'|{name}|[{phase}档案]({target.as_posix().replace(" ","%20")}/README.md)|{phase}|{uid}|{aliases}|{version}|{series}|{origin}|'
 if not formal:
  first=q/'交流记录'/f'{today}-预研启动.md'
  note=read(tmpl/'文档模板/交流记录模板.md').replace('待记录',f'{today} · {name} · 预研启动',1)
  files[Path('README.md')]+=('\n\n[项目状态](项目状态.md) · [背景](01-需求与讨论/项目背景.md) · '
   '[原始需求](01-需求与讨论/原始需求.md) · [最小定义](01-需求与讨论/产品最小定义.md) · '
   '[问答](01-需求与讨论/Q%26A.md) · [立项评估](01-需求与讨论/立项评估.md) · '
   f'[首次交流]({first.as_posix()})\n')
 if x.exists():
  check(x.is_dir() and (x/'README.md').is_file() and (x/'项目状态.md').is_file(),'预研档案异常')
  check(not any((x/p).exists() for p in [Path('AGENTS.md'),Path('立项记录.md')]),'已有专属指令或立项记录，请人工合并')
  before=snapshot(x);x.rename(y)
  check(snapshot(y)==before,'迁移校验未通过，请检查目标')
 else:target.mkdir()
 for p,v in files.items():
  if not (target/p).exists():put(target/p,v)
 keep(target/q/'交流记录')
 if not formal:put(target/first,note)
 state=target/'项目状态.md'
 text=read(state)
 heading='## 当前阶段'
 match=re.search(r'(?ms)^## 当前阶段[ \t]*\n(.*?)(?=^## |\Z)',text)
 current=f'{heading}\n\n{phase} · {today}\n\n'
 if match:
  previous=match.group(1).strip()
  new=text[:match.start()]+current+text[match.end():]
  if previous and previous!='待记录':
   new+=f'\n## 转阶段前记录 · {today}\n\n{previous}\n'
 else:new=current+text
 change(state,text,new)
 if matches:
  readme=target/'README.md'
  text=read(readme)
  change(readme,text,text+'\n\n已转正式项目，见[立项记录](立项记录.md)。')
 change(index,old,old.replace(matches[0],entry) if matches else old.rstrip()+'\n'+entry)
 print(target.resolve())
def inspect(p,verified=False):
 safe(p)
 if not verified:check(p in identity_map()[0], "未登记项目")
 req=['README.md','项目状态.md']+[q/(s+'.md') for s in '项目背景 产品最小定义 原始需求 Q&A 立项评估'.split()]
 if p.parent==projects:req+=['AGENTS.md','立项记录.md',q/'需求变更记录.md',q/'需求清单.md',q/'项目专属规则.md',q/'规则例外记录.md']
 for f in req:check((p/f).is_file(),p/f)
 check((p/q/'交流记录').is_dir(),'缺交流目录')
 check(any(l.startswith('|'+p.name+'|') and p.as_posix()+'/' in unquote(l) for l in read(index).splitlines()),'缺索引 '+p.name)
def lceda_executable():
 # Search PATH explicitly. Do not resolve a same-named program from the working directory.
 paths={}
 for folder in os.get_exec_path():
  parent=Path(folder.strip('"'))
  if not parent.is_absolute():continue
  for ext in ('.exe','.cmd','.bat','.com','.ps1',''):
   p=parent/('lceda-pro'+ext)
   if p.is_file():paths[p.resolve()]=p
 check(paths,'未定位客户端，请检查安装路径和 PATH')
 check(len(paths)==1,'CLI 路径冲突，先核实：'+' | '.join(map(str,paths)))
 exe=next(iter(paths))
 check(exe.suffix.lower()=='.exe','请核实 CLI 可执行文件 '+str(exe))
 return exe

def lceda_call(exe,*args):
 try:
  data=subprocess.check_output([str(exe),*args],timeout=35,stderr=subprocess.PIPE)
  value=data.decode('utf-8-sig').strip()
 except (OSError,subprocess.SubprocessError,UnicodeError) as err:
  raise SystemExit(f'CLI {args} 失败 {type(err).__name__}，先核对环境与版本，禁止盲重试') from err
 check(value,f'CLI {args} 返回为空')
 return value

def lceda_json(text):
 try:result=json.loads(text)
 except ValueError as err:raise SystemExit('CLI JSON 无法解析，检查编码及输出格式') from err
 check(isinstance(result,dict) and result.get('ok') is True and 'value' in result,'CLI 返回失败或缺少 value')
 return result['value']

def environment(sync,level='ENV2',probe='session',client_version=''):
 exe=lceda_executable()
 print('环境',level if not sync else '快照同步','CLI',exe,'Python',sys.version.split()[0])
 def call(*args):return lceda_call(exe,*args)
 help_text=call('--help')
 header=help_text.splitlines()[0].strip()
 m=re.fullmatch(r'(?:JLCEDA|EasyEDA) Pro (\d+\.\d+\.\d+)(?:\.([a-zA-Z0-9_-]+))?',header,re.I)
 check(m and 'lceda-pro' in help_text.lower(),'版本或帮助格式异常，请只读复核')
 ver,build=m.groups()
 if client_version:
  product=re.match(r'^(\d+\.\d+\.\d+)(?!\d)',client_version)
  check(product and product[1]==ver,'安装文件与 CLI 版本不一致，请只读排查')
 src=exe.parent/'docs'
 print(header,'本机文档',src)
 names=['cli-for-ai.md','easyeda-cli.md','easyeda-format.md']
 d=official/('V'+ver)
 info='来源与校验信息.md'
 if d.is_dir() and (d/info).is_file() and read(d/info).splitlines()[:1]!=['# '+header]:
  check(re.fullmatch(r'# (?:JLCEDA|EasyEDA) Pro '+re.escape(ver)+r'(?:\.[a-zA-Z0-9_-]+)?',read(d/info).partition('\n')[0],re.I),'原快照构建记录异常，请保留并核查')
  check(build,'构建信息不足，请核实客户端身份')
  d=official/('V'+ver+'.'+build)
 print('快照',d)
 idx=official/'官方文档索引.md'
 baseline=re.search(r'(?m)^当前基线 (V[0-9.]+) · ([a-zA-Z0-9_-]+)',read(idx)) if idx.is_file() else None
 if not baseline or baseline.groups()!=('V'+ver,build):
  print('当前构建与已登记基线不一致或基线未识别，能力待验证。先核实 ENV3 和隔离证据，禁止沿用旧结论。')
 if not sync and level=='ENV1':
  check((d/info).is_file() and read(d/info).splitlines()[:1]==['# '+header],'版本或构建变化，请执行 ENV3 并核对快照')
  check(all((src/n).is_file() and (d/n).is_file() for n in names),'本机文档或快照缺失')
  print('版本与文档入口匹配，未校验哈希或工程能力')
  return
 check(all((src/n).is_file() for n in names),'本机官方资料不完整，请核对 docs')
 hashes={n:digest(src/n) for n in names}
 if level=='ENV3' and baseline:
  prior=official/baseline[1]
  if not (prior/info).is_file() or not read(prior/info).partition('\n')[0].endswith('.'+baseline[2]):
   prior=official/(baseline[1]+'.'+baseline[2])
  changed=[n for n,h in hashes.items() if not (prior/n).is_file() or digest(prior/n)!=h]
  print('相对登记快照有差异或缺失的文档',', '.join(changed) or '无')
 if sync and not d.exists():
  safe(d);d.mkdir(parents=True)
  for n in names:shutil.copyfile(src/n,d/n)
  put(d/info,f'# {header}\n\n{today} · {src}\n\nSHA256\n\n'+'\n'.join(f'- {n} {h}' for n,h in hashes.items()))
 check((d/info).is_file(),'版本快照缺失，请核对版本后同步并隔离验证')
 manifest=read(d/info).splitlines()
 check(manifest[:1]==['# '+header],'构建号变化，请隔离验证')
 for n,h in hashes.items():
  check((d/n).is_file() and digest(d/n)==h and f'- {n} {h}' in manifest,'快照漂移，保留原件并比对 '+n)
 print(header,'SHA256 OK')
 if sync:
  if idx.exists() and d.name+'/' not in read(idx):
   old=read(idx)
   change(idx,old,old+f'\n- [{d.name} 待兼容性验证]({d.name}/来源与校验信息.md)')
  return
 if level=='ENV3':
  print('系统',sys.platform,'运行时',sys.executable)
  for p in (Path('.agents/skills/lceda-cli/SKILL.md'),official/'版本兼容性记录.md',Path('03-开发工具/嘉立创EDA-CLI/已知问题.md')):
   check(p.is_file(),'缺检查依据 '+str(p))
   print('待核对',p)
  print('GUI、无界面执行和工程写入未实测')
 probes=['search','api','session'] if level=='ENV3' else [probe]
 for item in probes:
  if item=='search':
   check('--search' in help_text,'帮助未发现 --search')
   check('session.list' in call('--search','session'),'命令搜索未定位 session.list')
   print('命令搜索 OK')
  elif item=='api':
   check('api' in call('doc','--help') and 'doc api' in call('doc','api','--help'),'未发现静态 API 查询说明')
   value=lceda_json(call('doc','api'))
   check(isinstance(value,(list,dict)) and value,'静态 API 查询结果为空或格式变化')
   print('静态 API 目录查询 OK')
  else:
   check('session list' in call('session','list','--help'),'会话查询帮助不匹配')
   rows=lceda_json(call('session','list'))
   check(isinstance(rows,list) and all(isinstance(x,dict) and isinstance(x.get('status'),str) for x in rows),'会话列表格式变化')
   print('活动会话',sum(x['status']=='alive' for x in rows))
 print('仅覆盖本次探测，其他能力按版本分项验证')
def docs(base=Path('.')):
 count=0
 for p in base.rglob('*.md'):
  if set(p.parts)&{'.git','临时文件','测试工程'} or p.is_relative_to(official) and p.parent.name.startswith('V'):continue
  count+=1
  for ref in re.findall(r'\]\(([^)\n]+)\)',re.sub(r'~~~.*?~~~|```.*?```','',read(p),flags=re.S)):
   path=unquote(ref.split('#')[0])
   if path and '://' not in path and not path.startswith('mailto:'):check((p.parent/path).exists(),f'{p} 失效 {ref}')
 print('本地链接检查 Markdown',count)
def skills():
 idx=read(Path('03-开发工具/Skill管理与索引.md'))
 found=list(Path('.agents/skills').glob('*/SKILL.md'))
 check(len(found)>=8,'缺核心技能')
 for p in found:check('name: '+p.parent.name+'\n' in read(p) and 'description: ' in read(p) and p.parent.name in idx,p)
 print('技能',len(found))
import csv
columns='标识,修订,路径,来源,获取日期,SHA256,授权,适用范围,验证状态,证据'
catalog='资源清单.csv'
public=Path('05-公共资源')
materials='03-元器件与资料'
def audit_resources(folder,registry):
 safe(folder)
 table=folder/catalog
 safe(table)
 check(table.is_file(),f'缺清单 {table}')
 seen={}
 with table.open('r',encoding='utf-8-sig',newline='') as stream:
  rows=csv.reader(stream,strict=True)
  check(next(rows,None)==columns.split(','),f'表头异常 {table}')
  for row in rows:
   at=f'{table}:{rows.line_num}'
   check(len(row)==10 and all(x.strip() for x in row[:9]),f'字段缺失 {at}')
   ident,rev,rel,src,date,h,license_,scope,status,evidence=[x.strip() for x in row]
   check(status in ['未验证','已验证','已停用'] and (status!='已验证' or evidence),f'验证状态或证据异常 {at}')
   try:check(datetime.date.fromisoformat(date).isoformat()==date,at)
   except ValueError:raise SystemExit(f'日期异常 {at}')
   path=Path(rel)
   check(not path.anchor and path.as_posix()==rel and '..' not in path.parts and ':' not in rel,f'路径越界 {at}')
   file=folder/path
   safe(file)
   check(file.is_file() and file!=table and file.stat().st_nlink==1,f'缺文件或非独立快照 {file}')
   h=h.lower()
   with file.open('rb') as data:
    sha=hashlib.sha256()
    for block in iter(lambda:data.read(1024*1024),b''):sha.update(block)
   check(sha.hexdigest()==h,f'文件内容与登记不符 {at}')
   key=(ident.casefold(),rev.casefold())
   check(h not in seen,f'同库重复 {at}')
   check(registry.setdefault(key,h)==h,f'同版不同内容 {at}')
   check(registry.setdefault(h,key)==key,f'同内容多标识 {at}')
   seen[h]=file
 for file in folder.rglob('*'):
  if not file.is_file() or file==table or file.name=='.gitkeep':continue
  if file.suffix.lower()=='.md' and folder!=public:continue
  if file.name=='README.md':continue
  if folder!=public and file.relative_to(folder).parts[0] not in ('数据手册','封装资料','参考电路'):continue
  check(file in seen.values(),f'未登记资料 {file}')
 return len(seen)
def audit_all():
 registry={}
 count=audit_resources(public,registry)
 for table in projects.rglob(catalog):
  check(table.parent.name==materials,f'清单位置异常 {table}')
 for folder in projects.rglob(materials):
  if folder.is_dir():count+=audit_resources(folder,registry)
 print('资源清单已核对，登记文件数',count)
research_notes={
 '预研-架构':('02-方案与设计/设计决策.md','设计决策'),
 '预研-选型':('03-元器件与资料/元器件选型.md','元器件选型'),
 '预研-手册':('03-元器件与资料/数据手册/数据手册阅读笔记.md','数据手册阅读笔记'),
 '预研-功耗':('02-方案与设计/02-电源设计/功耗预算.md','功耗预算'),
 '预研-风险':('06-检查与测试/问题清单.md','问题清单'),
 '预研-验证':('06-检查与测试/可行性验证.md','测试记录')}

def budget_path(p):
 current=p/research_notes['预研-功耗'][0]
 legacy=p/'02-方案与设计/功耗预算.md'
 for path in (current,legacy):safe(path)
 check(not (current.exists() and legacy.exists()),'功耗预算存在新旧两份，请核对来源和引用后合并')
 return legacy if legacy.exists() else current

def research_note(p,phase,create):
 rel,template=research_notes[phase]
 path=budget_path(p) if phase=='预研-功耗' else p/rel
 safe(path)
 if create:
  check(p.parent==pre,'预研扩展仅用于预研档案')
  body=read(tmpl/'文档模板'/(template+'模板.md'))
  if not path.exists():put(path,body)
 check(path.is_file(),path)
 if rel.startswith(materials+'/'):
  table=p/materials/catalog
  safe(table)
  if create and not table.exists():put(table,columns)
  audit_resources(table.parent,{})
 print(phase,'资料路径已核对，内容须按原始交流和实际依据填写')

def project_bom(p,create=False):
 import io
 path=p/materials/'BOM/项目BOM.csv'
 safe(path)
 header=read(tmpl/'文档模板/项目BOM模板.csv').strip()
 if create and not path.exists():
  existing=[f.name for f in path.parent.iterdir() if f.name!='.gitkeep']
  check(not existing,'已有 BOM 资料，请核对后复用或迁移，未生成平行主表')
  put(path,'\ufeff'+header)
 check(path.is_file(),'缺少项目BOM.csv，请核对选型阶段资料')
 raw=path.read_bytes()
 rows=list(csv.reader(io.StringIO(raw.decode('utf-8-sig'),newline=''),strict=True))
 check(rows and rows[0]==header.split(','),'BOM 表头与模板不一致，保留原文件')
 for i,row in enumerate(rows[1:],2):
  check(len(row)==len(rows[0]) and any(row),f'BOM 第 {i} 条记录为空或列数不符')
 return path,rows,hashlib.sha256(raw).hexdigest()

def export_bom(p):
 import io
 check(p.parent==projects,'仅正式项目可导出管理 BOM')
 check_project_write(p)
 src,rows,sha=project_bom(p)
 dest=src.with_suffix('.xlsx')
 safe(dest)
 check(not dest.exists(),'已有 Excel，请先审查人工差异并保留原件')
 try:
  from openpyxl import Workbook
  from openpyxl.styles import Font,PatternFill,Alignment
  from openpyxl.utils import get_column_letter
 except ImportError:raise SystemExit('导出 Excel 需要 openpyxl')
 book=Workbook()
 sheet=book.active
 sheet.title='项目BOM'
 book.properties.description=f'{p.name} / {src.name} / SHA-256 {sha}'
 sheet.freeze_panes='C2'
 sheet.sheet_view.showGridLines=False
 sheet.row_dimensions[1].height=26
 for i,row in enumerate(rows,1):
  for j,value in enumerate(row,1):
   check(len(value)<=32767,f'第 {i} 行第 {j} 列超过 Excel 单元格限制')
   cell=sheet.cell(i,j,value)
   cell.data_type='s'
   if i>1 and j in (8,16,18,19) and re.fullmatch(r'(?:0|[1-9][0-9]*)(?:[.][0-9]+)?',value) and len(value)<=15:
    cell.value=float(value)
    cell.data_type='n'
   if i==1:
    sheet.column_dimensions[get_column_letter(j)].width=32 if j in (4,6,7,21,22,23,24) else 17
    cell.font=Font(bold=True,color='FFFFFF')
    cell.fill=PatternFill('solid',fgColor='174765')
   elif i%2==0:cell.fill=PatternFill('solid',fgColor='EAF3F6')
   cell.alignment=Alignment(vertical='center',wrap_text=True)
 sheet.auto_filter.ref=sheet.dimensions
 buf=io.BytesIO()
 book.save(buf)
 check(digest(src)==sha,'主表已变化，请重新导出')
 with dest.open('xb') as f:f.write(buf.getvalue())
 print(dest,'来源 SHA-256',sha)

def stage(p,phase,create):
 if not phase:return
 if create:check_project_write(p)
 if phase in research_notes:return research_note(p,phase,create)
 check(p.parent==projects,'预研阶段不创建正式工程目录')
 folders={
 '架构':['02-方案与设计'],
 '选型':['03-元器件与资料/'+s for s in ['BOM','数据手册','封装资料','参考电路']],
 '原理图':['04-EDA工程/工程源文件'],
 '原理图导出':['04-EDA工程/原理图导出'],
 'CLI脚本':['05-开发过程/CLI脚本'],
 '执行日志':['05-开发过程/执行日志'],
 '原理图检查':['06-检查与测试/原理图检查'],
 'ERC与DRC':['06-检查与测试/ERC与DRC'],
 'PCB':['04-EDA工程/PCB导出','04-EDA工程/3D预览','06-检查与测试/PCB检查'],
 '交付':['07-生产与交付'],'实测':['06-检查与测试/实物测试'],'复盘':['08-总结与复盘'],'固件':['09-固件开发'],'结构':['10-结构设计']}
 check(phase in folders,'阶段可选 '+str(list(folders)))
 if phase=='架构':
  base=p/folders[phase][0]
  overview=base/'系统架构.md'
  safe(overview)
  budget=budget_path(p)
  check(not budget.exists() or budget.is_file(),budget)
  if create and not overview.exists():
   body=read(tmpl/'文档模板/系统架构模板.md')
   links=['[设计决策](设计决策.md)']
   for item in (p/'01-需求与讨论/产品最小定义.md',p/'项目状态.md'):
    if item.is_file():links.append(f'[{item.stem}](../{item.relative_to(p).as_posix()})')
   body=body.replace('设计决策入口见同目录 设计决策.md。',' · '.join(links))
   if budget.is_file():
    body+='\n已有资料：[功耗预算]('+budget.relative_to(base).as_posix()+')，核对适用版本后采用。\n'
   put(overview,body)
  check(overview.is_file(),overview)
 for sub in folders[phase]:
  path=p/sub;safe(path)
  if create:keep(path)
  check(path.is_dir(),path)
 notes={'架构':'设计决策','选型':'元器件选型','实测':'测试记录','复盘':'项目复盘'}
 if phase=='选型':
  project_bom(p,create)
  table=p/materials/catalog
  if create and not table.exists():put(table,columns)
  audit_resources(table.parent,{})
 if phase in notes:
  n=notes[phase]
  path=p/folders[phase][0]/(n+'.md')
  if phase=='选型':path=path.parent.parent/path.name
  if create and not path.exists():put(path,read(tmpl/'文档模板'/(n+'模板.md')))
  check(path.is_file(),path)
 print(phase,'目录通过，内容按阶段清单审查')
def source_manifest(folder):
 safe(folder)
 check(folder.is_dir(),'缺少工程源文件目录')
 rows=[]
 for item in sorted(folder.rglob('*')):
  safe(item)
  check(not item.is_symlink(),'不允许链接源文件')
  if item.is_file() and item.name!='.gitkeep':
   rows.append(digest(item)+'  工程源文件/'+item.relative_to(folder).as_posix())
 check(rows,'工程为空，不能建立修订')
 return '\n'.join(rows)+'\n'

def revise(p,a):
 check(p.parent==projects,'仅正式项目可创建工程修订')
 inspect(p)
 entries=identity_map()[0]
 check_project_write(p,entries)
 uid=entries[p][3]
 source=p/'04-EDA工程/工程源文件'
 work=p/'05-开发过程'
 store=work/'工程快照'
 log=work/'工程修订记录.md'
 safe(store);safe(log)
 check(a.trigger in ['阶段','风险','指定'] and a.saved,'先核实工程已保存、停止写入及触发类型')
 fields=[a.reason,a.eda,a.base,a.evidence,a.decision,a.issues]
 check(all(x.strip() and not any(c in x for c in '|\r\n') for x in fields),'缺信息或含非法分隔符')
 current=source_manifest(source)
 check(any(f.suffix.lower() in ('.eprj3','.eprj2','.eprj') for f in source.rglob('*')),'未发现 EDA 工程')
 store.mkdir(parents=True,exist_ok=True)
 lock=work/'工程修订.lock'
 try:lock.touch(exist_ok=False)
 except FileExistsError:raise SystemExit('发现修订锁，请先检查并发或中断')
 try:
  old=read(log) if log.exists() else read(tmpl/'文档模板/工程修订记录模板.md')
  history={}
  for line in old.splitlines():
   if line.startswith('|Rev'):
    cells=line.split('|')
    check(len(cells)==14 and cells[3]==uid,'修订记录格式或编号异常')
    rev,event,key=cells[1],cells[2],cells[12]
    if event=='新建':
     check(rev==f'Rev{len(history)+1:03d}','编号断档或重号')
     history[rev]=key
    else:check(event=='复用' and history.get(rev)==key,'复用记录不匹配')
  found={f.name for f in store.iterdir() if f.name!='.gitkeep'}
  check(found==set(history),'修订记录和快照目录不一致，请恢复原件后核查')
  check((not history and a.base=='初始') or a.base in history,'请指定已有来源 Rev，首次填初始')
  match=None
  for rev,key in history.items():
   folder=store/rev
   hashes=folder/'文件校验清单.sha256'
   safe(hashes);safe(folder/"修订说明.md")
   check(digest(hashes)==key,'清单异常 '+rev)
   manifest=source_manifest(folder/'工程源文件')
   check(read(hashes)==manifest+digest(folder/'修订说明.md')+'  修订说明.md\n','历史快照校验失败 '+rev)
   if manifest==current:match=rev
  stamp=datetime.datetime.now().astimezone().isoformat(timespec='seconds')
  rev=match or f'Rev{len(history)+1:03d}'
  event='复用' if match else '新建'
  if not match:
   folder=store/(rev+'.pending')
   shutil.copytree(source,folder/'工程源文件')
   check(source_manifest(folder/'工程源文件')==current,'复制后校验失败')
   note=folder/'修订说明.md'
   put(note,f'# {uid} · {rev}\n\n{stamp} · {a.trigger} · 来源 {a.base} · EDA {a.eda}\n\n变化与原因　{a.reason}\n\n决策　{a.decision}\n\n验证　{a.evidence}\n\n未决　{a.issues}')
   hashes=folder/'文件校验清单.sha256'
   put(hashes,current+digest(note)+'  修订说明.md')
   key=digest(hashes)
  else:key=history[rev]
  check(source_manifest(source)==current,'工作源在建档期间发生变化')
  if not match:folder.rename(store/rev)
  row='|'+'|'.join([rev,event,uid,stamp,a.trigger,a.base,a.reason,a.decision,a.eda,a.evidence,a.issues,key])+'|'
  content=old.rstrip()+'\n'+row
  if log.exists():change(log,old,content)
  else:put(log,content)
  print(uid,event,rev)
 finally:lock.unlink()
def check_business_directories():
 # Only numbered business directories, not Git or hidden application metadata.
 actual={p.name for p in root.iterdir() if p.is_dir() and re.match(r'^\d{2}-',p.name)}
 mapped={unquote(n) for n in re.findall(r'^- \[[^\]]+\]\((\d{2}-[^/]+)/README\.md\)',read(Path('Architecture.md')),re.M)}
 check(not actual-mapped,'未登记的一级业务目录，请核对架构与授权：'+str(sorted(actual-mapped)))
 check(not mapped-actual,'地图登记目录缺失：'+str(sorted(mapped-actual)))
def full_check():
 check_business_directories()
 for i in range(1,8):check(len(list(root.glob(f'0{i}-*/README.md')))==1,i)
 idx=read(Path('01-管理与规范/规则与文档索引.md'))
 for f in Path('01-管理与规范').glob('*.md'):
  if f.stem not in ['规则与文档索引','README','工作空间建设方案']:check(f.name in idx,f)
 identity_map()
 for base in [pre,projects]:
  for p in base.iterdir():
   if p.is_dir() and p.name not in ['00-想法与预研','99-历史归档']:inspect(p,verified=True)
 docs();skills();audit_all();print('基础结构通过；专业阶段按清单另审')

def review_due(text,now):
 prefix='## ARCH-011 全面复核完成 '
 dates=[]
 for line in text.splitlines():
  if line.startswith(prefix):
   try:
    date=datetime.date.fromisoformat(line[len(prefix):])
    if date>now or (dates and date<dates[-1]):return '日期异常，需全面复核'
    dates.append(date)
   except ValueError:return '日期异常，需全面复核'
 if not dates:return '无完成记录，需全面复核'
 due=dates[-1]+datetime.timedelta(days=30)
 return ('已到期，需全面复核 ' if now>=due else '下次全面复核 ')+str(due)

def lightweight(name):
 for f in ['README.md','AGENTS.md','Architecture.md','项目索引.md','更新记录.md','01-管理与规范/规则与文档索引.md','03-开发工具/Skill管理与索引.md','.agents/skills/hardware-workspace/SKILL.md']:
  check(Path(f).is_file(),f)
 print('ARCH-011',review_due(read(Path('更新记录.md')),datetime.date.today()))
 rules=Path('01-管理与规范/规则与文档索引.md')
 for line in read(rules).splitlines():
  if line.startswith('|必读|'):
   ref=re.search(r'\]\(([^)]+)\)',line)
   check(ref and (rules.parent/ref[1]).is_file(),'必读规则缺失 '+line)
 if not name:return None
 matches=[]
 for line in read(index).splitlines():
  fields=line.strip('|').split('|')
  if len(fields)!=8 or not fields[3].startswith('HW-'):continue
  label,link,_,uid,aliases=fields[:5]
  if name.casefold() in {x.casefold() for x in [label,uid]+([] if aliases=='—' else aliases.split('、'))}:
   matches.append((label,link,uid))
 check(len(matches)==1,'项目未登记或名称有歧义，请复核')
 label,link,uid=matches[0]
 check(Path(label).name==label and label not in ('','.','..'),'项目名异常')
 paths=[base/label for base in (pre,projects,archive) if (base/label).is_dir()]
 check(len(paths)==1,'目标目录缺失或冲突')
 p=paths[0]
 safe(p)
 check(unquote(link).endswith(']('+p.as_posix()+'/README.md)'),'目标路径与索引不符')
 check(re.findall(r'^永久编号：(.*)$',read(p/'README.md'),re.M)==[uid],'目标编号不符')
 inspect(p,verified=True)
 print('目标',uid,p)
 return p

def audit_level(a):
 check(not a.scope or a.level=='L3','Scope 只适用于 L3')
 check(not a.phase or a.level=='L2','Phase 只适用于 L2')
 target=lightweight(a.name)
 if a.level=='L1':
  print('入口检查通过，适用规则与专项技能须按任务阅读')
  return
 if a.level=='L2':
  if target:
   docs(target)
   if a.phase:stage(target,a.phase,False)
  else:
   check(not a.phase,'指定阶段需要项目名')
   docs(Path('01-管理与规范'))
  print('局部检查完成，另核本次差异、待决和证据')
  return
 if a.level=='L3':
  check(a.scope,'请选择专项范围')
  if a.scope=='Skills':skills()
  elif a.scope=='Docs':docs()
  elif a.scope=='Resources':audit_all()
  elif a.scope=='EDA':environment(False)
  elif a.scope=='Projects':identity_map()
  print('专项检查完成，仍须按变更运行相关回归')
  return
 full_check()
if __name__=='__main__':
 parser=argparse.ArgumentParser()
 parser.add_argument('--level',choices=['L1','L2','L3','L4'],default='L4')
 parser.add_argument('--scope',choices=['','Skills','Docs','Resources','EDA','Projects'],default='')
 for arg in ('trigger','reason','base','eda','decision','evidence','issues'):
  parser.add_argument('--'+arg,default='')
 parser.add_argument('--client-version',default='')
 parser.add_argument('--env-level',choices=['ENV1','ENV2','ENV3'],default='ENV2')
 parser.add_argument('--probe',choices=['session','search','api'],default='session')
 parser.add_argument('--baseline',default='')
 parser.add_argument('--saved',action='store_true')
 parser.add_argument('--phase',default='')
 parser.add_argument('action');parser.add_argument('--name',default='');parser.add_argument('--approval',default='')
 a=parser.parse_args()
 if a.action.startswith('New-') or a.action in ['Test-ProjectStructure','Initialize-Stage','Export-BOM']:
  n=a.name
  check(re.fullmatch(r'[\w\u4e00-\u9fff][\w .\-+]{0,79}',n) and n==n.rstrip('. ') and not getattr(os.path,'isreserved',lambda x:Path(x).is_reserved())(n) and not n.startswith(('00-','99-')),'非法或保留项目名')
  if a.action in ['Test-ProjectStructure','Initialize-Stage']:
   p=projects/n if (projects/n).exists() else pre/n
   inspect(p)
   stage(p,a.phase,a.action=='Initialize-Stage')
  elif a.action=='Export-BOM':
   inspect(projects/n)
   export_bom(projects/n)
  elif a.action=="New-Revision":revise(projects/n,a)
  else:setup(n,a.approval,a.action=='New-HardwareProject',a.baseline)
 elif a.action in ['Sync-LcedaDocs','Get-LcedaEnvironment']:environment(a.action=='Sync-LcedaDocs',a.env_level,a.probe,a.client_version)
 elif a.action=='Test-Resources':audit_all()
 elif a.action=='Test-Documentation':docs()
 elif a.action=='Test-SkillInventory':skills()
 elif a.action=='Check-Workspace':audit_level(a)
 else:raise SystemExit(2)
