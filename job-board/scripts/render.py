#!/usr/bin/env python3
"""render.py —— 统一总账 → 只读 HTML 看板(2026-09-13,job-board-skill)

产物:`看板数据/求职看板.html`,`file://` 双击直接打开。
红线:纯展示 —— 页面无按钮/表单/开关/任何数据回写通道;
筛选、搜索、展开抽屉都是"看",允许。视觉参考 `../求职看板原型/index.html`。
"""

import json
import os

OUT = os.environ.get("JOB_BOARD_OUT") or os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "..", "..", "看板数据", "求职看板.html"))

STAGE_CN = {
    "discovered": ("发现岗位", "t-gray"), "greeted": ("已打招呼", "t-blue"),
    "replied": ("HR 回复", "t-orange"), "intent": ("有意向", "t-purple"),
    "interview_set": ("已约面试", "t-green"), "interviewed": ("面试完成", "t-deepgreen"),
    "offer": ("offer", "t-offer"), "closed": ("结束", "t-end"),
}
REPLY_TAG = {
    "未回复": "t-gray", "草拟": "t-yellow", "已回复": "t-green",
    "已发简历(按钮)": "t-blue", "已交换联系方式(按钮)": "t-blue",
    "待人工": "t-red", "失败": "t-red",
}


def render(records, out_path=None):
    out = out_path or OUT
    data = {
        "jobs": records.get("jobs", []),
        "chats": records.get("chats", []),
        "meta": records.get("meta", {}),
        "stageCN": {k: v[0] for k, v in STAGE_CN.items()},
        "stageTag": {k: v[1] for k, v in STAGE_CN.items()},
        "replyTag": REPLY_TAG,
    }
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = _TEMPLATE.replace("/*__DATA__*/", payload)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(html)
    os.replace(tmp, out)
    return out


_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>求职看板</title>
<style>
:root{--bg:#f7f8fa;--card:#fff;--border:#e8eaed;--bstrong:#dcdfe4;--text:#1f2329;
--t2:#646a73;--t3:#8f959e;--blue:#3370ff;--blue-bg:#eaf1ff;--orange:#f2762a;--orange-bg:#fdf0e6;
--purple:#7b61ff;--purple-bg:#f1edff;--yellow:#c28200;--yellow-bg:#fdf6e3;--green:#2ea44f;
--green-bg:#e8f6ec;--gdeep:#1a7f4b;--red:#e5484d;--red-bg:#fdebec;--gray-bg:#f2f3f5;
--r:12px;--shadow:0 1px 2px rgba(31,35,41,.04),0 1px 6px rgba(31,35,41,.05)}
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;
background:var(--bg);color:var(--text);font-size:14px;line-height:1.55;-webkit-font-smoothing:antialiased}
.app{display:flex;min-height:100vh}
.side{width:200px;flex-shrink:0;background:var(--card);border-right:1px solid var(--border);
padding:20px 12px;position:sticky;top:0;height:100vh}
.logo{display:flex;align-items:center;gap:9px;padding:2px 10px 22px;font-weight:600;font-size:15px}
.logo-mark{width:26px;height:26px;border-radius:7px;background:var(--blue);color:#fff;
display:flex;align-items:center;justify-content:center;font-size:13px;font-weight:700}
.nav{display:flex;align-items:center;gap:9px;padding:8px 10px;border-radius:8px;color:var(--t2);
cursor:pointer;margin-bottom:2px;font-size:13.5px}
.nav:hover{background:var(--gray-bg)}.nav.on{background:var(--blue-bg);color:var(--blue);font-weight:500}
.nav .badge{margin-left:auto;background:var(--red-bg);color:var(--red);font-size:11px;
border-radius:9px;padding:0 6px;font-weight:600}
.main{flex:1;min-width:0;padding:28px 36px 60px;max-width:1180px}
.page{display:none}.page.on{display:block}
.ptitle{font-size:22px;font-weight:700}.psub{color:var(--t2);margin:4px 0 20px;font-size:13px}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:20px}
.scard{background:var(--card);border:1px solid var(--border);border-radius:var(--r);
padding:16px 18px;box-shadow:var(--shadow)}
.scard .lb{font-size:12.5px;color:var(--t2)}.scard .num{font-size:28px;font-weight:700;margin-top:2px}
.scard .nt{font-size:12px;color:var(--t3);margin-top:2px}
.card{background:var(--card);border:1px solid var(--border);border-radius:var(--r);
box-shadow:var(--shadow);margin-bottom:16px}
.card-h{padding:14px 18px 10px;font-size:14.5px;font-weight:600}
.card-h .cnt{color:var(--t3);font-weight:400;margin-left:4px;font-size:12.5px}
.tag{display:inline-flex;font-size:11.5px;border-radius:5px;padding:1.5px 7px;font-weight:500;white-space:nowrap}
.t-gray{background:var(--gray-bg);color:var(--t2)}.t-blue{background:var(--blue-bg);color:var(--blue)}
.t-orange{background:var(--orange-bg);color:var(--orange)}.t-purple{background:var(--purple-bg);color:var(--purple)}
.t-yellow{background:var(--yellow-bg);color:var(--yellow)}.t-green{background:var(--green-bg);color:var(--green)}
.t-deepgreen{background:#d9f0e2;color:var(--gdeep)}.t-offer{background:var(--green);color:#fff}
.t-end{background:#f4f0ee;color:#a39b95}.t-red{background:var(--red-bg);color:var(--red)}
.todo{padding:12px 18px;border-top:1px solid var(--border);display:flex;gap:12px;align-items:baseline}
.todo .co{font-weight:600}.todo .ms{color:var(--t2);font-size:12.5px;margin-top:2px}
.ev{padding:8px 18px;border-top:1px solid var(--border);font-size:12.5px;color:var(--t2);display:flex;gap:10px}
.ev .t{color:var(--t3);white-space:nowrap}
.ev:first-child,.todo:first-child{border-top:none}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px}
.chip{padding:4px 12px;border-radius:14px;font-size:12.5px;background:var(--card);
border:1px solid var(--bstrong);color:var(--t2);cursor:pointer}
.chip.on{background:var(--blue-bg);border-color:var(--blue);color:var(--blue);font-weight:600}
.search{width:240px;height:32px;border:1px solid var(--bstrong);border-radius:8px;
padding:0 11px;font-size:13px;outline:none;margin-bottom:12px;background:var(--card)}
.search:focus{border-color:var(--blue)}
table{width:100%;border-collapse:collapse;font-size:13px}
th{text-align:left;font-weight:500;color:var(--t3);font-size:12px;padding:9px 14px;
background:#fafbfc;border-top:1px solid var(--border);white-space:nowrap}
td{padding:11px 14px;border-top:1px solid var(--border);vertical-align:top}
tr.lk{cursor:pointer}tr.lk:hover td{background:#f8faff}
.salary{color:var(--orange);font-weight:600;white-space:nowrap}
.star{color:#f5a623}.co-name{font-weight:600}.role{color:var(--t2);font-size:12.5px}
.ov{position:fixed;inset:0;background:rgba(0,0,0,.25);opacity:0;pointer-events:none;transition:.2s;z-index:40}
.ov.on{opacity:1;pointer-events:auto}
.drawer{position:fixed;top:0;right:0;bottom:0;width:480px;max-width:92vw;background:var(--card);
box-shadow:-4px 0 16px rgba(0,0,0,.08);transform:translateX(100%);transition:.22s;z-index:50;
display:flex;flex-direction:column}
.drawer.on{transform:none}
.dr-h{padding:18px 22px;border-bottom:1px solid var(--border)}
.dr-h .co{font-size:17px;font-weight:700}.dr-h .sub{color:var(--t2);font-size:12.5px;margin-top:3px}
.dr-close{position:absolute;top:14px;right:16px;font-size:18px;color:var(--t3);cursor:pointer;padding:4px}
.dr-b{flex:1;overflow-y:auto;padding:16px 22px}
.sec-t{font-size:12.5px;font-weight:600;color:var(--t3);margin:14px 0 6px}
.kv{display:flex;font-size:13px;padding:3px 0}.kv .k{width:72px;color:var(--t3);flex-shrink:0}
.jd{font-size:12.5px;color:var(--text);background:var(--gray-bg);border-radius:8px;
padding:10px 12px;white-space:pre-wrap;max-height:260px;overflow-y:auto}
.msg{font-size:12.5px;white-space:pre-wrap;background:var(--gray-bg);border-radius:8px;padding:10px 12px}
.tl-item{display:flex;gap:10px;font-size:12.5px;padding:4px 0;color:var(--t2)}
.tl-item .t{color:var(--t3);white-space:nowrap;font-size:12px}
.meta-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:14px}
.meta-kv{font-size:12.5px;color:var(--t2);padding:2px 0}
.empty{padding:40px;text-align:center;color:var(--t3)}
</style>
</head>
<body>
<div class="app">
<aside class="side">
  <div class="logo"><div class="logo-mark">职</div>求职看板</div>
  <div class="nav on" data-p="home">⌂ 求职首页</div>
  <div class="nav" data-p="jobs">☰ 全部岗位 <span class="badge" id="nb-jobs" style="display:none"></span></div>
  <div class="nav" data-p="chats">✉ 沟通记录 <span class="badge" id="nb-chats" style="display:none"></span></div>
  <div class="nav" data-p="auto">⚙ 自动求职</div>
</aside>
<main class="main">
  <section class="page on" id="p-home">
    <div class="ptitle">求职首页</div>
    <div class="psub" id="home-sub"></div>
    <div class="stats" id="home-stats"></div>
    <div class="card"><div class="card-h">待办<span class="cnt" id="todo-cnt"></span></div><div id="todo"></div></div>
    <div class="card"><div class="card-h">最新动态</div><div id="feed"></div></div>
  </section>
  <section class="page" id="p-jobs">
    <div class="ptitle">全部岗位</div>
    <div class="psub">点行看 JD 与时间线(只读)</div>
    <input class="search" id="jobs-q" placeholder="搜索 公司 / 岗位 / 城市">
    <div class="chips" id="jobs-chips"></div>
    <div class="card"><table><thead><tr>
      <th></th><th>公司</th><th>岗位</th><th>薪资</th><th>城市</th><th>阶段</th><th>平台</th><th>匹配理由</th><th>更新</th>
    </tr></thead><tbody id="jobs-tb"></tbody></table></div>
  </section>
  <section class="page" id="p-chats">
    <div class="ptitle">沟通记录</div>
    <div class="psub">点行看消息全文(只读)</div>
    <div class="card"><table><thead><tr>
      <th>公司</th><th>HR</th><th>岗位</th><th>回复状态</th><th>平台</th><th>最后消息</th>
    </tr></thead><tbody id="chats-tb"></tbody></table></div>
  </section>
  <section class="page" id="p-auto">
    <div class="ptitle">自动求职</div>
    <div class="psub">各平台运行仪表(只读;发起/改配置请走对话)</div>
    <div class="meta-grid" id="auto-grid"></div>
  </section>
</main>
</div>
<div class="ov" id="ov"></div>
<div class="drawer" id="drawer">
  <span class="dr-close" id="dr-x">✕</span>
  <div class="dr-h"><div class="co" id="dr-co"></div><div class="sub" id="dr-sub"></div></div>
  <div class="dr-b" id="dr-b"></div>
</div>
<script>
const DATA = /*__DATA__*/;
const esc = s => String(s==null?"":s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const tag = (txt,cls)=>`<span class="tag ${cls||"t-gray"}">${esc(txt)}</span>`;
const stageTag = s => tag(DATA.stageCN[s]||s, DATA.stageTag[s]);
const replyTag = s => tag(s, DATA.replyTag[s]);
const short = (s,n)=>{s=String(s||"");return s.length>n?s.slice(0,n)+"…":s};

/* 导航 */
document.querySelectorAll(".nav").forEach(n=>n.onclick=()=>{
  document.querySelectorAll(".nav").forEach(x=>x.classList.toggle("on",x===n));
  document.querySelectorAll(".page").forEach(p=>p.classList.toggle("on",p.id==="p-"+n.dataset.p));
});

/* 抽屉(只读) */
const drawer=document.getElementById("drawer"),ov=document.getElementById("ov");
function openDrawer(co,sub,body){
  document.getElementById("dr-co").textContent=co;
  document.getElementById("dr-sub").innerHTML=sub;
  document.getElementById("dr-b").innerHTML=body;
  drawer.classList.add("on");ov.classList.add("on");
}
ov.onclick=()=>{drawer.classList.remove("on");ov.classList.remove("on")};
document.getElementById("dr-x").onclick=ov.onclick;
document.addEventListener("keydown",e=>{if(e.key==="Escape")ov.onclick()});

/* ---------- 首页 ---------- */
(function(){
  const jobs=DATA.jobs,chats=DATA.chats;
  const by=s=>jobs.filter(j=>j.stage===s).length;
  const manual=chats.filter(c=>c["回复状态"]==="待人工");
  const unreplied=chats.filter(c=>c["回复状态"]==="未回复");
  document.getElementById("home-sub").textContent=
    `共 ${jobs.length} 个岗位 · ${chats.length} 个会话 · 数据为只读快照`;
  document.getElementById("home-stats").innerHTML=[
    ["岗位总数",jobs.length,`已打招呼 ${by("greeted")+by("replied")+by("intent")+by("interview_set")+by("interviewed")+by("offer")}`],
    ["HR 回复",by("replied")+by("intent")+by("interview_set")+by("interviewed")+by("offer"),"含推进中的"],
    ["已约面试",by("interview_set")+by("interviewed"),`offer ${by("offer")}`],
    ["待人工",manual.length,"高风险话题需你处理"],
  ].map(x=>`<div class="scard"><div class="lb">${x[0]}</div><div class="num">${x[1]}</div><div class="nt">${x[2]}</div></div>`).join("");
  const todos=[
    ...manual.map(c=>({k:"待人工",t:`${c["公司"]} · ${c["HR"]}`,m:short((c["消息内容"]||"").split("\\n").pop(),60),tag:replyTag("待人工")})),
    ...unreplied.map(c=>({k:"待回复",t:`${c["公司"]} · ${c["HR"]}`,m:short((c["消息内容"]||"").split("\\n").pop(),60),tag:replyTag("未回复")})),
    ...jobs.filter(j=>j.stage==="interview_set").map(j=>({k:"面试",t:`${j["公司"]} · ${j["岗位"]}`,m:"面试时间:"+(j.interview_time||"待定"),tag:stageTag("interview_set")})),
  ];
  document.getElementById("todo-cnt").textContent=todos.length?`${todos.length} 项`:"";
  document.getElementById("todo").innerHTML=todos.length?todos.map(t=>
    `<div class="todo"><div style="flex:1"><span class="co">${esc(t.t)}</span> ${t.tag}<div class="ms">${esc(t.m)}</div></div></div>`).join("")
    :'<div class="empty">没有待办,一切就绪</div>';
  const evs=[];
  jobs.forEach(j=>(j.events||[]).forEach(e=>evs.push({t:e.t,x:`${j["公司"]} · ${j["岗位"]}:${e.x}`})));
  evs.sort((a,b)=>b.t.localeCompare(a.t));
  document.getElementById("feed").innerHTML=evs.slice(0,12).map(e=>
    `<div class="ev"><span class="t">${esc(e.t)}</span><span>${esc(e.x)}</span></div>`).join("")||'<div class="empty">暂无动态</div>';
  const nb=manual.length+unreplied.length;
  if(nb){const b=document.getElementById("nb-chats");b.textContent=nb;b.style.display="";}
  if(jobs.length){const b=document.getElementById("nb-jobs");b.textContent=jobs.length;b.style.display="";}
})();

/* ---------- 全部岗位 ---------- */
let jobStage="all";
(function(){
  const chips=[["all","全部"],...Object.entries(DATA.stageCN)];
  document.getElementById("jobs-chips").innerHTML=chips.map(([k,v])=>
    `<span class="chip ${k==="all"?"on":""}" data-s="${k}">${v}</span>`).join("");
  document.querySelectorAll("#jobs-chips .chip").forEach(c=>c.onclick=()=>{
    document.querySelectorAll("#jobs-chips .chip").forEach(x=>x.classList.toggle("on",x===c));
    jobStage=c.dataset.s;drawJobs();
  });
  document.getElementById("jobs-q").oninput=drawJobs;
})();
function drawJobs(){
  const q=document.getElementById("jobs-q").value.trim().toLowerCase();
  const rows=DATA.jobs.filter(j=>(jobStage==="all"||j.stage===jobStage)&&(!q||
    (j["公司"]+j["岗位"]+j["城市"]).toLowerCase().includes(q)))
    .sort((a,b)=>(b.updated_at||"").localeCompare(a.updated_at||""));
  document.getElementById("jobs-tb").innerHTML=rows.map((j,i)=>
    `<tr class="lk" data-id="${j._rid}"><td>${j.star?'<span class="star">★</span>':""}</td>
     <td class="co-name">${esc(j["公司"])}${j.is_client_co?" "+tag("客户公司","t-purple"):""}</td>
     <td>${esc(j["岗位"])}</td><td class="salary">${esc(j["薪资"])}</td><td>${esc(j["城市"])}</td>
     <td>${stageTag(j.stage)}</td><td>${esc(j.platform)}</td>
     <td class="role">${esc(short(j["匹配理由"],18))}</td>
     <td class="role">${esc((j.updated_at||"").slice(5,16))}</td></tr>`).join("")
    ||'<tr><td colspan="9" class="empty">没有匹配的岗位</td></tr>';
  document.querySelectorAll("#jobs-tb tr.lk").forEach(tr=>tr.onclick=()=>showJob(tr.dataset.id));
}
function showJob(id){
  const j=DATA.jobs.find(x=>x._rid===id);if(!j)return;
  const kv=[["薪资",j["薪资"]],["城市",j["城市"]],["地址",j["地址"]],["匹配理由",j["匹配理由"]],["匹配状态",j["匹配状态"]],["来源搜索词",j["来源搜索词"]],
    ["发送状态",j["发送状态"]],["发送时间",j["发送时间"]],["面试时间",j.interview_time],
    ["JD 链接",j["JD链接"]]].filter(x=>x[1]).map(x=>
    `<div class="kv"><span class="k">${x[0]}</span><span>${esc(x[1])}</span></div>`).join("");
  const tl=(j.events||[]).slice().reverse().map(e=>
    `<div class="tl-item"><span class="t">${esc(e.t)}</span><span>${esc(e.x)}</span></div>`).join("");
  openDrawer(j["公司"],`${esc(j["岗位"])} · ${stageTag(j.stage)}`,
    `<div class="sec-t">概况</div>${kv}
     <div class="sec-t">职位描述</div><div class="jd">${esc(j["职位描述"]||"（无）")}</div>
     <div class="sec-t">时间线</div>${tl||"（无）"}`);
}

/* ---------- 沟通记录 ---------- */
(function(){
  const rows=DATA.chats.slice().sort((a,b)=>(b["最后消息时间"]||"").localeCompare(a["最后消息时间"]||""));
  document.getElementById("chats-tb").innerHTML=rows.map(c=>
    `<tr class="lk" data-id="${c._rid}"><td class="co-name">${esc(c["公司"])}</td><td>${esc(c["HR"])}</td>
     <td class="role">${esc(c["岗位"])}</td><td>${replyTag(c["回复状态"])}</td><td>${esc(c.platform)}</td>
     <td class="role">${esc(c["最后消息时间"])}</td></tr>`).join("")
    ||'<tr><td colspan="6" class="empty">暂无会话</td></tr>';
  document.querySelectorAll("#chats-tb tr.lk").forEach(tr=>tr.onclick=()=>{
    const c=DATA.chats.find(x=>x._rid===tr.dataset.id);if(!c)return;
    openDrawer(`${c["公司"]} · ${c["HR"]}`,`${esc(c["岗位"]||"")} · ${replyTag(c["回复状态"])}`,
      `<div class="sec-t">消息全文</div><div class="msg">${esc(c["消息内容"]||"（无）")}</div>`);
  });
})();

/* ---------- 自动求职 ---------- */
(function(){
  const g=document.getElementById("auto-grid");
  const names={boss:"BOSS 直聘",liepin:"猎聘",yupao:"鱼泡"};
  const html=Object.entries(DATA.meta||{}).map(([p,m])=>{
    const kv=Object.entries(m).filter(([k])=>k!=="updated").map(([k,v])=>
      `<div class="meta-kv">${esc(k)}:${esc(typeof v==="object"?JSON.stringify(v):v)}</div>`).join("");
    return `<div class="card"><div class="card-h">${esc(names[p]||p)}</div>
      <div style="padding:0 18px 14px">${kv}
      <div class="meta-kv" style="color:var(--t3)">更新:${esc(m.updated||"—")}</div></div></div>`;
  }).join("");
  g.innerHTML=html||'<div class="card"><div class="empty">还没有平台推送运行数据</div></div>';
})();

drawJobs();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    import board
    print("✓", render(board._load()))
