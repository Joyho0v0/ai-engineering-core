"use strict";
const $ = id => document.getElementById(id)
const esc = x => String(x ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))
const date = x => x ? new Date(x).toLocaleString("zh-CN",{month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit",hour12:false}) : "暂无记录"
const chip = (label,color="gray") => '<span class="chip '+color+'">'+esc(label)+'</span>'
const empty = label => '<p class="none">'+esc(label)+'</p>'
const icons = [
 '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
 '<path d="M12 3 2 20h20ZM12 9v4m0 3v.1"/>',
 '<circle cx="12" cy="12" r="9"/><path d="M9 9a3 3 0 1 1 4 3c-1 .5-1 1-1 2m0 3v.1"/>'
]
let data,tab="all",selected=null,busy=false
const sample=location.hash==="#example"
window.addEventListener("hashchange",()=>location.reload())
const done=t=>t.status==="done"
const waiting=t=>!done(t)&&(t.roots.length||t.status==="blocked"||t.ask)
const doing=t=>!waiting(t)&&["in_progress","in_review","testing"].includes(t.status)
const concern=t=>!done(t)&&(waiting(t)||t.flags.length)
const filters={all:["全部",()=>true],active:["进行中",doing],ready:["可开工",t=>t.ready],wait:["需跟进",concern],done:["已完成",done],future:["待安排",t=>t.status==="backlog"],ask:["待你处理",t=>t.ask]}
const names={backlog:["待安排"],todo:["待开始"],in_progress:["开发中","blue"],in_review:["评审中","purple"],testing:["测试中","purple"],blocked:["受阻","red"],done:["已完成","green"],cancelled:["已取消"],unknown:["待核实","amber"]}
function badge(t){
 if(t.ask)return chip("待你处理","amber")
 if(t.roots.length)return chip("等前置","red")
 if(t.ready)return chip("可开工","green")
 return chip(...names[t.status])
}
const title=k=>data.tasks.find(t=>t.id===k)?.title||k
const roots=t=>t.roots.map(title).join("、")
const owner=t=>t.owner||"待分配"
const avatar=t=>'<span class="avatar '+["blue","purple","green","amber"][owner(t).charCodeAt(0)%4]+'">'+esc(owner(t)[0].toUpperCase())+'</span>'
function line(t){
 if(t.ask)return t.ask
 if(t.roots.length)return "等候："+roots(t)
 return t.reason||t.next||(done(t)?"已登记完成":"尚未填写下一步")
}
function metric(i,k,n,label,caption,color){
 return `<button class="metric" data-tab="${k}"><span class="icon ${color}"><svg viewBox="0 0 24 24" aria-hidden="true">${icons[i]}</svg></span><div><b>${label}</b><strong>${n}</strong><small>项</small><p class="sub">${caption}</p></div></button>`
}
function render(){
 const list=data.tasks.filter(t=>t.status!=="cancelled"),total=list.length,count=fn=>list.filter(fn).length
 const pct=total?Math.round(count(done)*100/total):0
 const people=[...new Set(list.map(owner))]
 const picked=$("who").value
 const opts='<option value="">全部负责人</option>'+people.map(n=>'<option>'+esc(n)+'</option>').join("")
 if($("who").innerHTML!==opts){$("who").innerHTML=opts;$("who").value=people.includes(picked)?picked:""}
 const asks=list.filter(t=>t.ask)
 const risk=list.filter(t=>concern(t)&&!t.ask&&(!t.roots.length||t.flags.some(f=>/循环|取消|依赖待/.test(f)))).sort((a,b)=>b.impact-a.impact)
 document.title=data.name+" · 交付看板"
 $("source").textContent=sample?"示例数据":data.source
 $("sample").textContent=sample?"返回项目":"查看示例"
 const updated=list.map(t=>t.updated).filter(Boolean).sort((a,b)=>Date.parse(b)-Date.parse(a))[0]
 $("summary").innerHTML=`<div class="lead"><h1>${esc(data.name)}</h1>${data.stage?chip(data.stage,"blue"):""}${data.target?chip("目标 "+data.target):""}</div>
 <p class="goal">${esc(data.goal||"项目目标待补充")}${sample?"":" · 最近进展 "+date(updated)}</p>
 <div class="metrics"><button class="metric" data-tab="done"><div class="ring" style="--n:${pct}%"><span>${total?pct+"%":"—"}</span></div><div><b>已完成</b><strong>${count(done)}</strong><small>/ ${total} 项</small><p class="sub">按事项统计</p></div></button>
 ${metric(0,"active",count(doing),"进行中",count(t=>t.ready)+" 项可开工","blue")}
 ${metric(1,"wait",count(concern),"需要跟进",count(t=>t.roots.length)+" 项在等前置","red")}
 ${metric(2,"ask",asks.length,"待你处理",asks.length?"需要信息或授权":"暂无需你介入","amber")}</div>`
 if(tab==="ask"&&!asks.length)tab="all"
 const pool=list.filter(t=>!$("who").value||owner(t)===$("who").value)
 $("filters").innerHTML=Object.entries(filters).filter(([k])=>k!=="ask"||asks.length).map(([k,[label,fn]])=>`<button data-tab="${k}" class="${k===tab?"on":""}" aria-pressed="${k===tab}">${label}<small>${pool.filter(fn).length}</small></button>`).join("")
 const rank=t=>t.ask?0:concern(t)?1:doing(t)?2:t.ready?3:done(t)?5:4
 const shown=pool.filter(filters[tab][1]).sort((a,b)=>rank(a)-rank(b)||b.impact-a.impact)
 $("rows").innerHTML=shown.map(t=>`<button class="row" data-id="${esc(t.id)}"><div class="copy"><div class="meta">${esc(t.module||"项目事项")} · ${esc(t.id)} ${t.flags.length?chip(t.flags[0],"amber"):""}</div><h3>${esc(t.title)}</h3><p class="sub">${esc(line(t))}</p></div><div class="owner">${avatar(t)}${esc(owner(t))}</div>${badge(t)}<span class="chev">›</span></button>`).join("")||empty(total?"此筛选下暂无事项":"暂无任务记录。建立项目事项后将在这里显示。")
 $("asks").innerHTML='<h2>需要你决定'+chip(asks.length,asks.length?"amber":"green")+'</h2>'+(asks.map(t=>`<button class="item" data-id="${esc(t.id)}"><b>${esc(t.ask)}</b><p class="sub">${esc(t.title)} · ${esc(owner(t))}</p><p>${esc(t.next)}</p></button>`).join("")||empty("当前没有需要你处理的事项。"))
 $("risks").innerHTML='<h2>优先排查'+chip(risk.length)+'</h2>'+(risk.slice(0,5).map(t=>`<button class="item" data-id="${esc(t.id)}"><b>${esc(t.title)}</b>${chip(t.flags[0]||"受阻","red")} ${t.impact?chip("影响 "+t.impact+" 项","amber"):""}<p>${esc(t.reason||t.next||roots(t))}</p><p class="sub">${esc(owner(t))} · ${date(t.updated)}</p></button>`).join("")||empty(asks.length?"先处理上方决策，其他工作可继续。":"未发现需优先排查的事项。"))
 const active=people.map(n=>[n,list.filter(t=>owner(t)===n&&doing(t))]).filter(x=>x[1].length)
 $("people").innerHTML='<h2>正在推进'+chip(active.length+" 组")+'</h2>'+(active.map(([n,items])=>`<button class="item" data-person="${esc(n)}"><div class="person">${avatar(items[0])}<b>${esc(n)}</b><span>${items.length} 项</span></div><p class="sub">${esc(items.map(t=>t.title).join("、"))}</p></button>`).join("")||empty("暂无进行中事项。"))
 const modules=[...new Set(list.filter(t=>t.module).map(t=>t.module.split(" · ")[0]))]
 $("milestones").hidden=!modules.length
 $("milestones").innerHTML='<h2>模块进度</h2>'+modules.map(m=>{
  const group=list.filter(t=>t.module.split(" · ")[0]===m),finished=group.filter(done).length
  return `<div class="person"><b>${esc(m)}</b><span>${finished} / ${group.length}</span></div><progress aria-label="${esc(m)}" max="${group.length}" value="${finished}"></progress>`
 }).join("")
 if(selected)detail(selected)
}
function detail(id){
 const t=data.tasks.find(t=>t.id===id)
 if(!t){$("detail").close();return}
 selected=id
 const info=[["负责人",owner(t)],["需要你决定",t.ask],["原因",t.reason],["下一步",t.next],["观察提示",t.flags.join(" · ")],["共享资源",t.resource],["目标日期",t.due],["最近进展",date(t.updated)]]
 const links=(label,ids)=>ids.length?'<dt>'+label+'</dt><dd>'+ids.map(k=>`<button class="link" data-id="${esc(k)}">${esc(title(k))} · ${esc(k)}</button>`).join("")+'</dd>':""
 $("content").innerHTML=badge(t)+`<h2>${esc(t.title)}</h2><p class="sub">${esc(t.module)} · ${esc(id)}</p><dl>`+info.filter(x=>x[1]).map(([k,v])=>'<dt>'+k+'</dt><dd>'+esc(v)+'</dd>').join("")+links("最先要解决",t.roots)+links("直接前置",t.depends)+links("受此项影响",data.tasks.filter(x=>x.roots.includes(id)&&x.id!==id).map(x=>x.id))+'</dl>'
 if(!$("detail").open)$("detail").showModal()
}
$("detail").onclose=()=>{selected=null}
$("who").onchange=render
document.addEventListener("click",e=>{
 const el=e.target.closest("button")
 if(!el)return
 if(el.dataset.id)detail(el.dataset.id)
 if(el.dataset.tab||el.dataset.person){
  tab=el.dataset.tab||"active"
  if(!el.closest("nav"))$("who").value=el.dataset.person||""
  render()
  if(!el.closest("nav"))$("filters").scrollIntoView({block:"start"})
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
   warn(next.error?"同步失败，保留最近快照。请检查项目数据和平台连接。":"正在读取项目数据…")
   $("sync").textContent=next.synced?"上次同步 "+date(next.synced):"尚未同步"
   if(next.tasks&&!data){data=next;render()}
   return
  }
  const stale=!sample&&Date.now()-Date.parse(next.synced)>180000
  warn(sample?"演示模式 · 以下均为虚构数据，不计入实际项目。":stale?"快照已过期，等待重新同步。":"")
  $("sync").textContent=sample?"示例预览":"同步 "+date(next.synced)
  if(JSON.stringify(data?.tasks)!==JSON.stringify(next.tasks)||data?.name!==next.name||data?.stage!==next.stage||data?.goal!==next.goal||data?.target!==next.target){data=next;render()}
 }catch{warn("暂时无法刷新。页面保留最后一次成功读取的内容。");$("sync").textContent="连接中断"}
 finally{busy=false}
}
$("refresh").onclick=refresh
$("sample").onclick=()=>{location.hash=sample?"":"example"}
refresh()
setInterval(()=>{if(!sample&&!document.hidden)refresh()},10000)
document.addEventListener("visibilitychange",()=>{if(!document.hidden)refresh()})
