"use strict";
const $ = id => document.getElementById(id)
const esc = x => String(x ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))
const date = x => x && Number.isFinite(Date.parse(x)) ? new Date(x).toLocaleString("zh-CN",{month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit",hour12:false}) : "暂无记录"
const day = x => esc(x?.match(/^\d{4}-\d\d-\d\d$/) ? x.slice(5).replace("-","/") : x || "待定")
const chip = (label,color="gray") => '<span class="chip '+color+'">'+esc(label)+'</span>'
const empty = label => '<p class="none">'+esc(label)+'</p>'
const sample=location.hash==="#example"
window.addEventListener("hashchange",()=>location.reload())
let data,tab="all",selected=null,busy=false,byId,limit=10
const done=t=>t.status==="done"
const waiting=t=>!done(t)&&(t.roots.length||t.status==="blocked"||t.ask)
const doing=t=>!waiting(t)&&["in_progress","in_review","testing"].includes(t.status)
const concern=t=>!done(t)&&(waiting(t)||t.flags.length||t.risk||t.recovery)
const blocked=t=>!done(t)&&(t.roots.length||(!t.ask&&t.status==="blocked"))
const filters={all:["全部",()=>true],active:["进行中",doing],ready:["可开工",t=>t.ready],wait:["阻塞与等待",blocked],risk:["需跟进",concern],done:["已完成",done],future:["待安排",t=>t.status==="backlog"],ask:["待你处理",t=>t.ask]}
const names={backlog:["待安排"],todo:["待开始"],in_progress:["开发中","blue"],in_review:["评审中","purple"],testing:["测试中","purple"],blocked:["受阻","red"],done:["已完成","green"],cancelled:["已取消"],unknown:["待核实","amber"]}
function badge(t){
 if(t.ask)return chip("待你处理","amber")
 if(t.flags.includes("循环依赖"))return chip("循环依赖","red")
 if(t.roots.length)return chip("等前置","amber")
 if(t.ready)return chip("可开工","green")
 return chip(...names[t.status])
}
const title=k=>byId.get(k)?.title||k
const roots=t=>t.roots.map(title).join("、")
const owner=t=>t.owner||"待分配"
const avatar=t=>'<span class="avatar '+["blue","purple","green","amber"][owner(t).charCodeAt(0)%4]+'">'+esc(owner(t)[0].toUpperCase())+'</span>'
function line(t){
 if(t.ask)return t.ask
 if(t.roots.length)return "等待 "+roots(t)
 return t.reason||t.next||(done(t)?"已登记完成":"尚未填写下一步")
}
function metric(k,n,label,caption,color){
 return `<button class="metric" data-tab="${k}"><span class="key ${color}"></span><div><b>${label}</b><strong>${n}</strong><small>项</small><p class="sub">${caption}</p></div></button>`
}
function rootGroups(list){
 const groups=new Map()
 const add=(key,t,label)=>{
  if(!groups.has(key))groups.set(key,{key,t,label,affected:new Set()})
  return groups.get(key)
 }
 for(const t of list.filter(blocked)){
  if(!t.roots.length)add(t.id,t,t.title)
  for(const key of t.roots){
   const root=byId.get(key)
   if(root?.ask){add(key,root,"待你决定 · "+root.title).affected.add(t.id);continue}
   const cycle=root?.roots.includes(key)
   const group=cycle?root.roots.filter(k=>byId.get(k)?.roots.includes(key)):[key]
   const label=cycle?"循环依赖 · "+group.map(title).join("、"):root?.status==="cancelled"?"前置已取消 · "+root.title:root?.title||"缺少前置记录 · "+key
   const item=add(group[0],cycle?byId.get(group[0]):(!root||root.status==="cancelled"?t:root),label)
   if(!group.includes(t.id))item.affected.add(t.id)
  }
 }
 return [...groups.values()].sort((a,b)=>b.affected.size-a.affected.size)
}
function milestones(){
 const items=data.milestones||[]
 $("milestones").hidden=!items.length
 $("milestones").innerHTML='<h2>关键里程碑</h2><div class="timeline">'+items.map(m=>{
  const t=byId.get(m.task),tag=t?"button":"div"
  const late=m.actual&&m.planned&&m.actual>m.planned
  const mark=m.actual?chip(late?"延期完成":"已完成",late?"amber":"green"):t?badge(t):chip("待安排")
  return `<${tag} class="point" ${t?'data-id="'+esc(t.id)+'"':""}><div class="person"><b>${esc(m.title)}</b>${mark}</div><p>计划 ${day(m.planned)} · 实际 ${m.actual?day(m.actual):"—"}</p><p class="sub">${esc(m.owner||t?.owner||"待分配")}</p></${tag}>`
 }).join("")+'</div>'
}
function overview(list,asks,groups,risks){
 const total=list.length,count=fn=>list.filter(fn).length,finished=count(done)
 const pct=total?Math.round(finished*100/total):0
 const updated=list.map(t=>t.updated).filter(Boolean).sort((a,b)=>Date.parse(b)-Date.parse(a))[0]
 const focus=groups.find(g=>g.t.status==="blocked"||g.t.flags.includes("循环依赖"))||groups[0]
 const affected=focus?.affected.size
 const active=list.filter(doing)
 const state=data.missing?["暂无进度文件","gray"]:!total?["等待任务记录","gray"]:finished===total?["事项已完成","green"]:focus?[focus.t.status==="blocked"||focus.t.flags.includes("循环依赖")?"存在阻塞":"等待前置","amber"]:asks.length?["等待决定","amber"]:risks.length?["有风险待核实","amber"]:active.length?["推进中","blue"]:["待启动","gray"]
 const summary=data.missing?"项目还没有可读取的进度记录，当前状态未知。":focus?`${esc(focus.label)}${focus.t.reason?" · "+esc(focus.t.reason):""}${affected?"，影响 "+affected+" 项后续工作":""}`:asks.length?esc(asks[0].ask):risks.length?esc(risks[0].risk||risks[0].flags[0]||risks[0].recovery):finished===total&&total?"已登记事项全部完成，请以项目验收记录为准。":esc(active.slice(0,2).map(t=>t.title).join("、")||"暂无进行中的工作")
 const target=focus?.t||asks[0]||risks[0]
 $("summary").innerHTML=`<div class="lead"><h1>${esc(data.name)}</h1>${data.stage?chip(data.stage,"blue"):""}<span class="dates">${data.target?"目标 "+esc(data.target)+" · ":""}最近进展 ${date(updated)}</span></div>
 <p class="goal">${esc(data.goal||"项目目标待补充")}</p>
 <div class="summaryline">${chip(...state)}<span>${summary}</span>${target?'<button data-id="'+esc(focus?.key||target.id)+'">查看详情 ›</button>':""}</div>
 <div class="metrics"><button class="metric" data-tab="done"><div class="ring" style="--n:${pct}%"><span>${total?pct+"%":"—"}</span></div><div><b>已完成</b><strong>${finished}</strong><small>/ ${total} 项</small><p class="sub">按事项统计</p></div></button>
 ${metric("active",active.length,"进行中",count(t=>doing(t)&&t.status==="in_review")+" 项评审 · "+count(t=>doing(t)&&t.status==="testing")+" 项测试","blue")}
 ${metric("wait",count(blocked),"阻塞与等待",groups.length+" 个等待原因","red")}
 ${metric("ask",asks.length,"待你处理",asks.length?"需要信息或授权":"暂无需你介入","amber")}</div>`
 milestones()
}
function patrol(report){
 const panel=$("patrol")
 panel.hidden=!report
 if(!report)return
 if(report.missing){
  panel.innerHTML="<h2>项目巡检"+chip("尚无进度文件")+"</h2>"+empty("等待项目记录，当前无法判断。")
  return
 }
 if(report.paused||report.error){
  panel.innerHTML="<h2>项目巡检"+chip(report.paused?"已暂停":"数据不可用","amber")+"</h2>"+empty(report.paused?"已暂停定时检查。":"本轮读取失败，尚不能判断项目状况。")
  return
 }
 const stale=!sample&&Date.now()-Date.parse(report.checked)>30*60*1000
 const tag=stale?chip("记录已过期","amber"):report.total===0?chip("暂无任务数据","gray"):report.stopped?chip("已停止重复尝试","red"):report.alerts||report.conflicts?chip((report.alerts||report.conflicts)+" 项待核实","amber"):chip("未发现异常","green")
 const observation=report.idle?"连续两轮有待开工事项，未见进行中记录。请核对可用人员。":""
 panel.innerHTML="<h2>项目巡检"+tag+"</h2>"+
  `<p class="sub">上次 ${date(report.checked)} · ${stale?"等待更新":"预计下次 "+date(report.next)}</p>
  <p>${report.active} 项推进 · ${report.ready} 项可开工 · ${report.conflicts} 项资源冲突</p>
  <p>${esc(observation)}</p><p>${esc(report.opinion)}</p>`+
  report.items.map(f=>`<button class="item" data-id="${esc(f.id)}" ${byId.has(f.id)?"":"disabled"}><b>${esc(title(f.id))}</b>${chip(f.action==="stop"?"停止重试":"复核","amber")}<p>${esc(f.reason)}</p></button>`).join("")
}
function render(){
 byId=new Map(data.tasks.map(t=>[t.id,t]))
 const list=data.tasks.filter(t=>t.status!=="cancelled")
 const people=[...new Set(list.map(owner))]
 const picked=$("who").value
 const opts='<option value="">全部负责人</option>'+people.map(n=>'<option>'+esc(n)+'</option>').join("")
 if($("who").innerHTML!==opts){$("who").innerHTML=opts;$("who").value=people.includes(picked)?picked:""}
 const asks=list.filter(t=>t.ask)
 const groups=rootGroups(list)
 const risks=list.filter(t=>concern(t)&&(!waiting(t)||t.risk)).sort((a,b)=>b.impact-a.impact)
 document.title=data.name+" · 交付看板"
 $("source").textContent=sample?"示例数据":data.source
 $("sample").textContent=sample?"返回项目":"查看示例"
 overview(list,asks,groups,risks)
 patrol(data.patrol)
 const pool=list.filter(t=>!$("who").value||owner(t)===$("who").value)
 $("filters").innerHTML=Object.entries(filters).filter(([k])=>k===tab||!["future","ask"].includes(k)||list.some(filters[k][1])).map(([k,[label,fn]])=>`<button data-tab="${k}" class="${k===tab?"on":""}" aria-pressed="${k===tab}">${label}<small>${pool.filter(fn).length}</small></button>`).join("")
 const rank=t=>doing(t)?0:t.ask?1:concern(t)?2:t.ready?3:done(t)?5:4
 const shown=pool.filter(filters[tab][1]).sort((a,b)=>rank(a)-rank(b)||b.impact-a.impact)
 $("rows").innerHTML=shown.slice(0,limit).map(t=>`<button class="row" data-id="${esc(t.id)}"><div class="copy"><div class="meta">${esc(t.module||"项目事项")} · ${esc(t.id)} ${t.flags.length?chip(t.flags[0],"amber"):""}</div><h3>${esc(t.title)}</h3><p class="sub">${esc(line(t))}</p></div><div class="owner">${avatar(t)}${esc(owner(t))}</div>${badge(t)}<span class="chev">›</span></button>`).join("")||empty(list.length?"此筛选下暂无事项":"暂无任务记录。建立项目事项后将在这里显示。")
 if(shown.length>limit)$("rows").insertAdjacentHTML("beforeend",`<button id="more">再显示 ${Math.min(shown.length-limit,20)} 项 · 剩余 ${shown.length-limit} 项</button>`)
 const panel=(id,label,items,color,blank)=>{$(id).innerHTML='<h2>'+label+chip(items.length,items.length?color:"gray")+'</h2>'+(items.join("")||empty(blank))}
 panel("asks","需要你决定",asks.map(t=>`<button class="item" data-id="${esc(t.id)}"><b>${esc(t.ask)}</b><p>${esc(t.next)}</p><p class="sub">${esc(owner(t))}${t.impact?" · 影响 "+t.impact+" 项":""}</p></button>`),"amber","当前没有需要你处理的事项。")
 panel("blocks","阻塞与依赖",groups.map(({key,t,label,affected})=>`<button class="item" data-id="${esc(key)}"><b>${esc(label)}</b>${affected.size?chip("影响 "+affected.size+" 项","amber"):""}<p>${esc(t.reason||t.flags[0]||"")}</p><p>${esc(t.next)}</p><p class="sub">${esc(owner(t))} · ${t.check_at?"复查 "+date(t.check_at):"复查时间待定"}</p></button>`),"red","未发现独立的阻塞或前置等待。")
 panel("risks","风险与提醒",risks.map(t=>`<button class="item" data-id="${esc(t.id)}"><b>${esc(t.title)}</b><p>${esc(t.risk||t.recovery||t.flags.join(" · "))}</p><p class="sub">${esc(owner(t))} · ${esc(t.next||"待明确下一步")}</p></button>`),"amber","暂无其他风险记录。")
 const active=people.map(n=>[n,list.filter(t=>t.owner===n&&doing(t))]).filter(x=>x[1].length)
 const free=list.filter(t=>t.ready),conflicts=list.filter(t=>t.flags.some(f=>f.includes("共享资源")))
 const reviews=list.filter(t=>t.status==="in_review"&&t.flags.includes("进展待确认"))
 $("people").innerHTML='<h2>协作与并行'+chip(active.length+" 位负责人","blue")+'</h2>'+
 `<button class="link" data-tab="ready">${free.length} 项可开工 ›</button><p class="sub">${conflicts.length} 项有资源冲突 · ${reviews.length} 项评审待核实</p>`+
 (active.map(([n,items])=>`<button class="item" data-person="${esc(n)}"><div class="person">${avatar(items[0])}<b>${esc(n)}</b><span>${items.length} 项</span></div><p class="sub">${esc(items.map(t=>t.title).join("、"))}</p></button>`).join("")||empty("暂无已指派的进行中事项。"))
 const modules=[...new Set(list.filter(t=>t.module).map(t=>t.module.split(" · ")[0]))]
 $("modules").hidden=!modules.length
 $("modules").innerHTML='<h2>模块进度</h2>'+modules.map(m=>{
  const group=list.filter(t=>t.module.split(" · ")[0]===m),finished=group.filter(done).length
  return `<div class="person"><b>${esc(m)}</b><span>${finished} / ${group.length}</span></div><progress aria-label="${esc(m)}" max="${group.length}" value="${finished}"></progress>`
 }).join("")
 if(selected)detail(selected)
}
function detail(id){
 const affected=data.tasks.filter(x=>x.roots.includes(id)&&x.id!==id)
 const t=byId.get(id)
 if(!t||t.status==="cancelled"){
  if(!affected.length){$("detail").close();return}
  selected=id
  $("content").innerHTML=chip(t?"前置已取消":"缺少前置记录","amber")+`<h2>${esc(title(id))}</h2><p>受影响的工作</p>`+affected.map(x=>`<button class="link" data-id="${esc(x.id)}">${esc(x.title)} · ${esc(x.id)}</button>`).join("")
  if(!$("detail").open)$("detail").showModal()
  return
 }
 selected=id
 const info=[["负责人",owner(t)],["需要你决定",t.ask],["原因",t.reason],["潜在风险",t.risk],["恢复进展",t.recovery],["下次复查",t.check_at&&date(t.check_at)],["下一步",t.next],["观察提示",t.flags.join(" · ")],["共享资源",t.resource],["目标日期",t.due],["最近进展",date(t.updated)]]
 const links=(label,ids)=>ids.length?'<dt>'+label+'</dt><dd>'+ids.map(k=>!byId.has(k)?"缺少记录 · "+esc(k):`<button class="link" data-id="${esc(k)}">${esc(title(k))} · ${esc(k)}</button>`).join("")+'</dd>':""
 $("content").innerHTML=badge(t)+`<h2>${esc(t.title)}</h2><p class="sub">${esc(t.module)} · ${esc(id)}</p><dl>`+info.filter(x=>x[1]).map(([k,v])=>'<dt>'+k+'</dt><dd>'+esc(v)+'</dd>').join("")+links("最先要解决",t.roots)+links("直接前置",t.depends)+links("受此项影响",affected.map(x=>x.id))+'</dl>'
 if(!$("detail").open)$("detail").showModal()
}
$("detail").onclose=()=>{selected=null}
$("who").onchange=()=>{limit=10;render()}
document.addEventListener("click",e=>{
 const el=e.target.closest("button")
 if(!el)return
 if(el.id==="more"){limit+=20;render();return}
 if(el.dataset.id)detail(el.dataset.id)
 if(el.dataset.tab||el.dataset.person){
  limit=10
  tab=el.dataset.tab||"active"
  if(!el.closest("nav"))$("who").value=el.dataset.person||""
  render()
  if(!el.closest("nav"))$("filters").scrollIntoView({block:"start"})
  $("filters").querySelector(".on").scrollIntoView({block:"nearest",inline:"nearest"})
 }
})
function warn(msg){$("notice").hidden=!msg;$("notice").textContent=msg;$("sync").className=msg?"warn":""}
async function refresh(){
 if(busy)return
 busy=true
 try{
  const res=await fetch(sample?"example.json":"progress.json",{cache:"no-store",signal:AbortSignal.timeout(8000)})
  if(!res.ok)throw Error()
  const next=await res.json()
  if(next.error||next.loading){
   if(data){data.patrol=next.patrol;patrol(data.patrol)}
   else if(!next.tasks){byId=new Map();patrol(next.patrol)}
   warn(next.error?"同步失败，保留最近快照。请检查项目数据和平台连接。":"正在读取项目数据…")
   $("sync").textContent=next.synced?"上次同步 "+date(next.synced):"尚未同步"
   if(next.tasks&&!data){data=next;render()}
   return
  }
  const stale=!sample&&Date.now()-Date.parse(next.synced)>180000
  warn(sample?"演示模式 · 以下均为虚构数据，不计入实际项目。":stale?"快照已过期，等待重新同步。":"")
  $("sync").textContent=sample?"示例预览":"同步 "+date(next.synced)
  if(data?.missing!==next.missing||JSON.stringify(data?.patrol)!==JSON.stringify(next.patrol)||JSON.stringify(data?.tasks)!==JSON.stringify(next.tasks)||data?.name!==next.name||data?.stage!==next.stage||data?.goal!==next.goal||data?.target!==next.target||JSON.stringify(data?.milestones)!==JSON.stringify(next.milestones)){data=next;render()}
  else if(next.patrol)patrol(next.patrol)
 }catch{if(data)patrol(data.patrol);warn("暂时无法刷新。页面保留最后一次成功读取的内容。");$("sync").textContent="连接中断"}
 finally{busy=false}
}
$("refresh").onclick=refresh
$("sample").onclick=()=>{location.hash=sample?"":"example"}
refresh()
setInterval(()=>{if(!sample&&!document.hidden)refresh()},10000)
document.addEventListener("visibilitychange",()=>{if(!document.hidden)refresh()})
