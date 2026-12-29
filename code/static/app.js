"use strict";
const $=id=>document.getElementById(id);
const esc=v=>String(v??"—").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt=v=>v===null||v===undefined?"—":String(v);
const localTime=t=>t?new Date(t).toLocaleString("zh-CN",{hour12:false}):"—";
const timeOnly=t=>t?new Date(t).toLocaleTimeString("zh-CN",{hour12:false}):"—";
const duration=s=>{s=Math.max(0,Math.floor(s||0));return [Math.floor(s/3600),Math.floor(s%3600/60),s%60].map(v=>String(v).padStart(2,"0")).join(":")};
const states={starting:["启动中","blue"],running:["运行中","blue"],paused:["已暂停","warning"],completed:["已完成","success"],stopped:["已停止","neutral"],error:["执行中断","warning"],interrupted:["意外中断","warning"],ok:["成功","success"],failed:["操作失败","warning"],skipped:["跳过","neutral"],crash:["确认崩溃","danger"],abnormal:["疑似异常","warning"],hang:["持续无响应","warning"],closed:["已退出","neutral"]};
const labels={click:"点击",input:"文本输入",scroll:"滚动",observe:"观察"};
const names={new:"新建测试",live:"实时监控",events:"事件记录",bugs:"异常报告",history:"历史任务"};
const activeStates=new Set(["starting","running","paused","stopping"]);
let currentId=null,current=null,allEvents=[],eventPage=1,activePage="new",polling=false,lastEventCount=-1,toastTimer;
let selectedCandidates=[];
function tag(s){const x=states[s]||[s,"neutral"];return '<span class="tag '+x[1]+'">'+esc(x[0])+'</span>'}
function toast(message,error=false){$("toast").textContent=message;$("toast").className="toast"+(error?" error":"");clearTimeout(toastTimer);toastTimer=setTimeout(()=>$("toast").classList.add("hidden"),5500)}
async function api(path,options={}){
 const init={...options,headers:{"X-Autotest-Client":"local",...(options.headers||{})}};
 if(options.body){init.headers["Content-Type"]="application/json";init.body=JSON.stringify(options.body)}
 const r=await fetch("/api"+path,init);let data;
 try{data=await r.json()}catch{throw Error("本地服务返回异常，请检查命令行。")}
 if(!r.ok){let d=data.detail;if(Array.isArray(d))d=d.map(x=>x.msg).join("；");throw Error(d||"操作失败 ("+r.status+")")}
 return data;
}
function go(page){
 activePage=page;document.querySelectorAll(".page").forEach(el=>el.classList.toggle("active",el.id==="page-"+page));
 document.querySelectorAll(".nav").forEach(el=>el.classList.toggle("active",el.dataset.page===page));
 $("breadcrumb").textContent=names[page];window.scrollTo({top:0});
 if(page==="history")loadHistory();if(page==="events")loadEvents();if(page==="live"&&current)renderLive();
}
document.querySelectorAll(".nav").forEach(b=>b.onclick=()=>go(b.dataset.page));
document.querySelectorAll("[data-go]").forEach(b=>b.onclick=()=>go(b.dataset.go));
$("quick-live").onclick=async()=>{try{const h=await api("/health");if(h.active)await selectRun(h.active);else if(currentId)go("live");else toast("当前没有运行中的任务。")}catch(e){toast(e.message,true)}};
function setPlan(){
 const round=Number($("rounds").value),actions=Number($("max_actions").value),interval=Number($("interval").value);
 $("plan-total").innerHTML=esc(round*actions)+"<span> 次</span>";$("plan-rounds").textContent=round;$("plan-actions").textContent=actions;$("plan-time").textContent=duration(round*actions*interval)+"（计划）";
 const sum=["click_weight","input_weight","scroll_weight"].reduce((a,id)=>a+Number($(id).value),0);
 $("weight-total").textContent="合计 "+sum+"%";$("weight-total").style.color=sum===100?"":"#c63e4b";
}
["rounds","max_actions","interval","click_weight","input_weight","scroll_weight"].forEach(id=>$(id).addEventListener("input",setPlan));setPlan();
async function scan(){
 const directory=$("directory").value.trim();if(!directory){toast("请输入待测软件所在目录。",true);return}
 $("scan").disabled=true;$("scan-note").textContent="正在扫描 EXE…";$("executable").innerHTML='<option value="">扫描中</option>';
 try{const d=await api("/scan",{method:"POST",body:{directory}});selectedCandidates=d.candidates;
 const mains=d.candidates.filter(x=>!x.helper);
 $("executable").innerHTML='<option value="">请选择主程序</option>'+mains.map(c=>'<option value="'+esc(c.path)+'">'+esc(c.relative)+'</option>').join("");
 if(mains.length)$("executable").value=mains[0].path;
 $("scan-note").textContent=mains.length?"找到 "+mains.length+" 个候选程序（过滤 "+(d.candidates.length-mains.length)+" 个辅助程序）。请确认正确的应用入口。":"没有找到可用 EXE，请确认目录内存在主程序。";
 }catch(e){$("executable").innerHTML='<option value="">无法扫描</option>';$("scan-note").textContent=e.message;toast(e.message,true)}finally{$("scan").disabled=false}
}
$("scan").onclick=scan;$("directory").addEventListener("input",()=>{$("executable").innerHTML='<option value="">目录已变化，请重新扫描</option>';selectedCandidates=[]});
$("browse").onclick=async()=>{try{$("browse").disabled=true;const d=await api("/pick-folder",{method:"POST",body:{}});if(d.directory){$("directory").value=d.directory;await scan()}}catch(e){toast(e.message,true)}finally{$("browse").disabled=false}};
$("config-form").onsubmit=async e=>{
 e.preventDefault();const form=e.currentTarget;
 if(!form.reportValidity())return;
 const cfg={directory:$("directory").value.trim(),executable:$("executable").value,strategy:document.querySelector("[name=strategy]:checked").value,
 rounds:Number($("rounds").value),max_actions:Number($("max_actions").value),interval:Number($("interval").value),hang_timeout:Number($("hang_timeout").value),
 seed:$("seed").value===""?null:Number($("seed").value),click_weight:Number($("click_weight").value),input_weight:Number($("input_weight").value),scroll_weight:Number($("scroll_weight").value),
 screenshots:$("screenshots").checked,allow_coordinates:$("allow_coordinates").checked,allow_text:$("allow_text").checked,trusted:$("trusted").checked};
 if(cfg.click_weight+cfg.input_weight+cfg.scroll_weight!==100){toast("动作权重合计必须为 100%。",true);return}
 if(cfg.strategy==="random"&&!cfg.allow_coordinates){toast("随机坐标模式需要开启坐标操作许可。",true);return}
 if(cfg.allow_coordinates&&!window.confirm("坐标操作可能触发未知按钮。请仅对隔离的测试程序执行，确认继续？"))return;
 $("start").disabled=true;$("config-message").textContent="正在创建任务…";
 try{const r=await api("/runs",{method:"POST",body:cfg});await selectRun(r.id);toast("测试任务已创建。紧急停止 Ctrl+Shift+F12。")}catch(err){toast(err.message,true);$("config-message").textContent=err.message}
 finally{$("start").disabled=false}
};
function metric(label,value,caption,color=""){return '<div class="card metric-card"><div class="metric-label">'+esc(label)+'</div><div class="metric-value '+color+'">'+esc(value)+'</div><small>'+esc(caption)+'</small></div>'}
function evidenceURL(name){return "/api/runs/"+encodeURIComponent(currentId)+"/evidence/"+encodeURIComponent(name)}
function imageFrame(name){
 return name?'<a href="'+evidenceURL(name)+'" target="_blank" rel="noopener"><img src="'+evidenceURL(name)+'" alt="目标软件窗口截图" loading="lazy" onerror="this.replaceWith(document.createTextNode(\'截图无法读取\'))"></a>':'<span class="muted">未取得截图</span>';
}
function rowHTML(e){
 return '<tr><td><span class="table-title">#'+String(e.seq).padStart(4,"0")+'</span><span class="table-sub">第 '+esc(e.round)+' 轮</span></td><td>'+esc(timeOnly(e.time))+'</td><td>'+esc(labels[e.action]||e.action)+'<span class="table-sub">'+esc(e.method||e.kind)+'</span></td><td>'+esc(e.target||"—")+'</td><td>'+tag(e.status)+'</td><td><button class="text-button event-detail" data-seq="'+e.seq+'">'+(e.before||e.after?"查看截图 / 详情":"查看详情")+'</button></td></tr>';
}
function bindEventButtons(parent){parent.querySelectorAll(".event-detail").forEach(b=>b.onclick=()=>showEvent(Number(b.dataset.seq)))}
function renderLive(){
 if(!current)return;const r=current.run;
 $("live-empty").classList.add("hidden");$("live-body").classList.remove("hidden");$("live-title").textContent=r.target+" · 测试监控";$("live-subtitle").textContent="任务 "+r.id+"　·　"+localTime(r.created);
 const state=states[r.status]||[r.status,"neutral"];$("run-status").className="tag "+state[1];$("run-status").textContent=state[0];$("run-message").textContent=r.message;
 $("run-meta").textContent="随机种子 "+r.config.seed+"　|　"+duration(r.elapsed);
 $("pause").disabled=!["running","paused"].includes(r.status);$("pause").textContent=r.status==="paused"?"▶ 恢复":"Ⅱ 暂停";
 $("stop").disabled=!activeStates.has(r.status);let exp=$("export-main");exp.classList.toggle("hidden",activeStates.has(r.status));exp.href="/api/runs/"+r.id+"/report.zip";
 $("summary-cards").innerHTML=metric("已处理操作",r.attempted+"/"+r.total,"含成功、失败及跳过")+metric("调用成功",r.ok,"失败 "+r.failed+" · 跳过 "+r.skipped,"green")+metric("确认崩溃次数",r.crash_occurrences,"依据退出码或异常弹窗证据",r.crash_occurrences?"red":"green")+metric("独立确认 Bug",r.confirmed,"疑似异常 "+r.suspected,r.confirmed?"red":"green")+metric("已尝试控件",r.controls,"去重识别记录")+metric("测试时长",duration(r.elapsed),"包含等待与暂停");
 const percentage=r.total?Math.min(100,r.attempted/r.total*100):0;
 const roundPercentage=r.config.rounds?Math.min(100,r.rounds_finished/r.config.rounds*100):0;
 $("round-percent").textContent=roundPercentage.toFixed(1)+"%";$("round-bar").style.width=roundPercentage+"%";
 $("progress-percent").textContent=percentage.toFixed(1)+"%";$("progress-bar").style.width=percentage+"%";
 $("progress-caption").textContent="实际处理操作数 / 计划操作上限";
 $("progress-round").textContent="已结束 "+r.rounds_finished+"/"+r.config.rounds+" 轮"+(activeStates.has(r.status)?" · 当前第 "+r.round+" 轮":"");
 $("progress-count").textContent=r.attempted+" / "+r.total+" 次";
 $("progress-explanation").textContent=r.status==="completed"&&percentage<100?"轮次已完成，因目标退出或异常提前结束部分操作。":"计划上限，不等同于任务完成度。";
 const historical=!!r.latest_screenshot&&!r.window;
 $("window-title").textContent=r.window||(historical?"目标已退出或不可用 · 最近一次窗口截图":"未识别到目标窗口");
 $("window-tag").className="tag "+(r.responsive===true?"success":r.responsive===false?"warning":"neutral");$("window-tag").textContent=historical?"历史证据":r.responsive===true?"响应正常":r.responsive===false?"未响应":"未监测";
 const latest=r.latest_screenshot;
 if($("latest-shot").dataset.name!==(latest||"none")){$("latest-shot").dataset.name=latest||"none";$("latest-shot").innerHTML=latest?imageFrame(latest):'<div class="empty-mini">暂无窗口截图</div>'}
 const runtime=[["目标进程族",r.processes>0?r.processes+" 个运行进程":"无可用采样",r.processes>0?"green":""],["窗口响应",r.responsive===true?"响应正常":r.responsive===false?"未响应":"未知",r.responsive===true?"green":r.responsive===false?"orange":""],["确认崩溃",r.crash_occurrences?"已检测 "+r.crash_occurrences+" 次":"未检测到",r.crash_occurrences?"red":"green"],["疑似异常",r.suspected?r.suspected+" 类":"未记录",r.suspected?"orange":"green"]];
 $("runtime-list").innerHTML=runtime.map(x=>'<div class="runtime-item"><i class="statusdot '+x[2]+'"></i><span>'+esc(x[0])+'</span><strong>'+esc(x[1])+'</strong></div>').join("");
 const colors={click:"#3478df",input:"#16a085",scroll:"#dc9b38",observe:"#8da1bc"};
 $("action-distribution").innerHTML=Object.entries(r.action_counts).map(([key,val])=>'<div class="distribution-row"><span>'+esc(labels[key]||key)+'</span><div class="dist-track"><div style="width:'+(r.attempted?val/r.attempted*100:0)+'%;background:'+colors[key]+'"></div></div><strong>'+val+'</strong></div>').join("");
 $("cpu-value").textContent=r.cpu==null?"—":r.cpu+"%";$("mem-value").textContent=r.memory==null?"—":r.memory+" MB";
 drawChart($("cpu-chart"),current.metrics,"cpu","#377be0","%",100);drawChart($("mem-chart"),current.metrics,"memory","#199c79"," MB");
 $("recent-events").innerHTML=current.events.slice(0,7).map(rowHTML).join("")||'<tr><td colspan="6">等待测试事件…</td></tr>';bindEventButtons($("recent-events"));
}
function drawChart(canvas,points,key,color,unit,fixedMax){
 const rect=canvas.getBoundingClientRect();if(!rect.width)return;
 const w=rect.width,h=170,dpr=window.devicePixelRatio||1;canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);
 const c=canvas.getContext("2d");c.scale(dpr,dpr);c.clearRect(0,0,w,h);const l=47,top=12,right=w-10,base=h-26;
 const valid=points.filter(p=>typeof p[key]==="number");
 if(!valid.length){c.fillStyle="#8798ad";c.font="12px Segoe UI, sans-serif";c.textAlign="center";c.fillText("等待实际资源采样",w/2,80);return}
 const ymax=fixedMax||Math.max(10,Math.ceil(Math.max(...valid.map(p=>p[key]))/10)*10);
 c.font="10px Segoe UI, sans-serif";c.textAlign="right";
 for(let i=0;i<=4;i++){const y=top+(base-top)*i/4;c.strokeStyle="#e7edf5";c.beginPath();c.moveTo(l,y);c.lineTo(right,y);c.stroke();c.fillStyle="#7488a0";c.fillText(Math.round(ymax*(1-i/4))+unit,l-6,y+3)}
 const min=points[0].elapsed,max=Math.max(min+1,points.at(-1).elapsed),x=p=>l+(right-l)*(p.elapsed-min)/(max-min),y=p=>base-Math.min(ymax,p[key])*(base-top)/ymax;
 c.textAlign="left";c.fillStyle="#7488a0";c.fillText(Math.round(min)+"s",l,base+18);c.textAlign="right";c.fillText(Math.round(max)+"s",right,base+18);
 c.strokeStyle=color;c.lineWidth=2;c.beginPath();let begun=false;for(const p of points){if(typeof p[key]!=="number"){begun=false;continue}if(!begun){c.moveTo(x(p),y(p));begun=true}else c.lineTo(x(p),y(p))}c.stroke();const last=valid.at(-1);c.beginPath();c.arc(x(last),y(last),3,0,Math.PI*2);c.fillStyle=color;c.fill()
}
function renderBugs(){
 if(!current){$("bug-metrics").innerHTML="";$("bug-list").innerHTML='<div class="card empty-mini">选择测试任务以查看异常记录。</div>';return}
 const r=current.run,issues=current.issues;
 $("nav-count").textContent=issues.length;
 $("bug-metrics").innerHTML=metric("独立确认 Bug",r.confirmed,"去重结果",r.confirmed?"red":"green")+metric("确认崩溃次数",r.crash_occurrences,"真实崩溃证据",r.crash_occurrences?"red":"green")+metric("疑似异常",r.suspected,"需要进一步核实")+metric("所有异常事件",r.issue_occurrences,"含重复触发");
 $("export-json").classList.remove("hidden");$("export-json").href="/api/runs/"+r.id+"/report.json";
 $("export-bugs").classList.toggle("hidden",activeStates.has(r.status));$("export-bugs").href="/api/runs/"+r.id+"/report.zip";
 if(!issues.length){$("bug-list").innerHTML='<div class="card empty"><div class="empty-icon">'+(activeStates.has(r.status)?"◉":"✓")+'</div><h2>'+(activeStates.has(r.status)?"暂未发现异常":"本次未记录崩溃或疑似异常")+'</h2><p>已执行 '+r.attempted+' 次操作 · 成功 '+r.ok+' · 失败 '+r.failed+' · 跳过 '+r.skipped+'</p></div>';return}
 $("bug-list").innerHTML=issues.map(i=>'<article class="card bug-item"><div class="row-between"><div class="bug-heading"><div class="bug-icon '+(i.confirmed?"":"warning")+'">!</div><div><h2>'+esc(i.title)+'</h2><p>'+esc(i.id)+' · 第 '+i.round+' 轮 · 事件 #'+i.event_seq+' · '+esc(timeOnly(i.time))+'</p></div></div><div>'+tag(i.confirmed?"crash":i.category)+' <span class="tag neutral">'+i.count+' 次</span></div></div><div class="detail-grid" style="margin-top:16px"><div><small>触发操作</small>'+esc(labels[i.action]||i.action)+'</div><div><small>目标对象</small>'+esc(i.target)+'</div><div><small>退出码</small>'+esc(i.exit_code)+'</div><div><small>分类</small>'+esc(i.confirmed?"确认崩溃":"待核实异常")+'</div></div><div class="detail-shots"><div><span class="muted">异常前截图</span><div class="evidence-frame">'+imageFrame(i.before)+'</div></div><div><span class="muted">异常后截图</span><div class="evidence-frame">'+(i.after?imageFrame(i.after):'<span class="muted">异常后窗口已退出或截图不可用</span>')+'</div></div></div><h3>错误日志 / 检测证据</h3><pre>'+esc(i.detail)+'</pre><button data-seq="'+i.event_seq+'" class="text-button event-detail">查看触发事件 →</button></article>').join("");
 bindEventButtons($("bug-list"));
}
async function loadEvents(){
 if(!currentId){allEvents=[];renderEvents();return}
 try{const d=await api("/runs/"+currentId+"/events");allEvents=d.events;lastEventCount=allEvents.length;renderEvents()}catch(e){toast(e.message,true)}
}
function renderEvents(){
 const filter=$("event-filter").value;
 const filtered=allEvents.filter(e=>filter==="all"||filter===e.status||(filter==="issue"&&["crash","abnormal","hang"].includes(e.status)));
 const max=Math.max(1,Math.ceil(filtered.length/25));eventPage=Math.max(1,Math.min(eventPage,max));
 $("event-heading").textContent=current?current.run.target+" · 测试事件":"测试事件";$("event-count").textContent=filtered.length+" 条记录";
 $("all-events").innerHTML=filtered.slice((eventPage-1)*25,eventPage*25).map(rowHTML).join("");bindEventButtons($("all-events"));
 $("events-empty").classList.toggle("hidden",filtered.length>0);$("event-page").textContent=eventPage+" / "+max;$("prev-events").disabled=eventPage<=1;$("next-events").disabled=eventPage>=max
}
$("event-filter").onchange=()=>{eventPage=1;renderEvents()};$("prev-events").onclick=()=>{eventPage--;renderEvents()};$("next-events").onclick=()=>{eventPage++;renderEvents()};$("refresh-events").onclick=loadEvents;
async function showEvent(seq){
 if(!current)return;let e=current.events.find(x=>x.seq===seq)||allEvents.find(x=>x.seq===seq);
 if(!e){await loadEvents();e=allEvents.find(x=>x.seq===seq)}
 if(!e){toast("找不到此事件。",true);return}
 $("detail-title").textContent="事件 #"+String(seq).padStart(4,"0")+" · "+(labels[e.action]||e.action);
 const entries=[["执行时间",localTime(e.time)],["操作状态",states[e.status]?.[0]||e.status],["目标控件 / 窗口",e.target],["方法",e.method||e.kind],["控件类型",e.control_type],["坐标 / 控件区域",JSON.stringify(e.coordinates||e.rect||null)],["输入内容",e.value],["第几轮",e.round]];
 $("detail-content").innerHTML='<div class="detail-grid">'+entries.map(x=>'<div><small>'+esc(x[0])+'</small>'+esc(x[1])+'</div>').join("")+'</div><div class="detail-shots"><div><span class="muted">操作前</span><div class="evidence-frame">'+imageFrame(e.before)+'</div></div><div><span class="muted">操作后</span><div class="evidence-frame">'+imageFrame(e.after)+'</div></div></div><h3>执行记录</h3><pre class="code-panel">'+esc(e.detail)+'</pre>';
 $("detail-dialog").showModal();
}
$("close-dialog").onclick=()=>$("detail-dialog").close();
async function loadHistory(){
 try{const d=await api("/runs");$("history-rows").innerHTML=d.runs.map(r=>'<tr><td><span class="table-title">'+esc(r.target)+'</span><span class="table-sub">'+esc(r.id)+'</span></td><td>'+esc(localTime(r.created))+'</td><td>'+tag(r.status)+'</td><td>'+r.attempted+' / '+r.total+'</td><td>'+r.confirmed+' / '+r.suspected+'</td><td><button class="text-button history-select" data-id="'+esc(r.id)+'">查看任务 →</button></td></tr>').join("");$("history-empty").classList.toggle("hidden",d.runs.length>0);document.querySelectorAll(".history-select").forEach(b=>b.onclick=()=>selectRun(b.dataset.id))}catch(e){toast(e.message,true)}
}
$("refresh-history").onclick=loadHistory;
async function selectRun(id){
 currentId=id;current=null;allEvents=[];eventPage=1;lastEventCount=-1;$("latest-shot").dataset.name="";
 go("live");await refreshCurrent();
}
async function refreshCurrent(){
 if(!currentId||polling)return;polling=true;
 try{
  const d=await api("/runs/"+currentId);current=d;
  if(activePage==="live")renderLive();if(activePage==="bugs")renderBugs();if(activePage==="events"&&lastEventCount!==d.run.events)await loadEvents();
  $("nav-count").textContent=d.issues.length;
 }catch(e){console.error(e);$("connection").className="tag warning";$("connection").textContent="连接异常"}finally{polling=false}
}
async function control(action){
 if(!currentId)return;
 try{await api("/runs/"+currentId+"/"+action,{method:"POST",body:{}});toast(action==="stop"?"已请求停止；当前调用结束后保存任务。":action==="pause"?"已请求暂停。":"已请求恢复。");await refreshCurrent()}catch(e){toast(e.message,true)}
}
$("pause").onclick=()=>control(current?.run.status==="paused"?"resume":"pause");$("stop").onclick=()=>control("stop");
async function init(){
 try{const h=await api("/health");$("connection").className="tag success";$("connection").innerHTML="<i></i>本地服务在线";$("platform-status").textContent=h.windows?"Windows 已连接":"非 Windows · 仅网页检查";if(!h.windows){$("config-message").textContent="此环境不支持实际桌面测试，请在 Windows 启动。";$("start").disabled=true}if(h.active)await selectRun(h.active)}catch(e){$("connection").textContent="未连接";toast(e.message,true)}
}
document.querySelector('[data-page="bugs"]').addEventListener("click",renderBugs);
window.addEventListener("resize",()=>{if(activePage==="live"&&current)renderLive()});
setInterval(refreshCurrent,1300);init();
