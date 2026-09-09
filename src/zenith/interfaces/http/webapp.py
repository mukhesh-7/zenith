"""The Zenith web application, as a template.

Self-contained by requirement, not by preference: no CDN, no build step, no framework.
The page must render on a laptop with no internet, inside an air-gapped deployment, and
behind a CSP that forbids remote script.

Phase 13 owns the real dashboard and is the phase where TypeScript enters the project.
Introducing a Node toolchain now would be a technology decision needing its own ADR, so
this is deliberately plain ES2020 with hash routing — an application shell good enough
to use, small enough to throw away when Phase 13 replaces it.

Kept in a Python module rather than a file on disk so rendering involves no filesystem
read: no import-time side effect, and no packaging question about data files.
"""

from __future__ import annotations

APP_TEMPLATE = """<!doctype html>
<html lang="en" data-base="__BASE__">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Zenith</title>
<style>
:root{
  --bg:#f6f7f9; --surface:#fff; --surface-2:#fbfcfd; --line:#e3e6ea; --line-soft:#eef1f4;
  --ink:#12151a; --ink-2:#4a5260; --ink-3:#79828f;
  --brand:#3b5bdb; --brand-ink:#fff; --brand-soft:#e7ecfd;
  --ok:#0f7b43; --ok-soft:#dcfce7;
  --warn:#9a6700; --warn-soft:#fff4d6;
  --bad:#b42318; --bad-soft:#fee4e2;
  --shadow:0 1px 2px rgba(16,24,40,.05),0 1px 3px rgba(16,24,40,.06);
  --shadow-lg:0 8px 24px rgba(16,24,40,.10);
  --r:10px; --r-sm:7px; --r-lg:14px;
  --sp:4px;
}
@media (prefers-color-scheme:dark){
  :root{
    --bg:#0c0f14; --surface:#141920; --surface-2:#181e26; --line:#252c37; --line-soft:#1d232c;
    --ink:#e8edf4; --ink-2:#a4afbe; --ink-3:#6f7b8b;
    --brand:#7d97f4; --brand-ink:#0c0f14; --brand-soft:#1b2440;
    --ok:#4ade80; --ok-soft:#0f2a1b;
    --warn:#fbbf24; --warn-soft:#2b2210;
    --bad:#f87171; --bad-soft:#2d1416;
    --shadow:0 1px 2px rgba(0,0,0,.4); --shadow-lg:0 12px 32px rgba(0,0,0,.5);
  }
}
*{box-sizing:border-box}
html,body{height:100%}
body{
  margin:0;background:var(--bg);color:var(--ink);
  font:14px/1.55 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
  -webkit-font-smoothing:antialiased;
}
a{color:var(--brand);text-decoration:none}
a:hover{text-decoration:underline}
h1,h2,h3{margin:0;font-weight:640;letter-spacing:-.011em}

/* ── shell ─────────────────────────────────────────────────────────────── */
.app{display:grid;grid-template-columns:216px 1fr;min-height:100vh}
.side{
  background:var(--surface);border-right:1px solid var(--line);
  padding:18px 12px;display:flex;flex-direction:column;gap:2px;position:sticky;top:0;height:100vh;
}
.brand{display:flex;align-items:center;gap:9px;padding:4px 10px 16px}
.brand .dot{width:9px;height:9px;border-radius:50%;background:var(--brand);flex:none}
.brand b{font-size:15px;letter-spacing:-.02em}
.nav{display:flex;flex-direction:column;gap:1px}
.nav a{
  display:flex;align-items:center;gap:9px;padding:8px 10px;border-radius:var(--r-sm);
  color:var(--ink-2);font-weight:520;font-size:13.5px;
}
.nav a:hover{background:var(--line-soft);color:var(--ink);text-decoration:none}
.nav a.on{background:var(--brand-soft);color:var(--brand);font-weight:600}
.nav .ico{width:16px;text-align:center;opacity:.85;font-size:13px}
.nav .badge{margin-left:auto;font-size:11px;color:var(--ink-3);font-variant-numeric:tabular-nums}
.side-foot{margin-top:auto;padding:10px;font-size:11.5px;color:var(--ink-3);line-height:1.5}

.main{min-width:0;display:flex;flex-direction:column}
.top{
  display:flex;align-items:center;gap:12px;padding:16px 24px;
  border-bottom:1px solid var(--line);background:var(--surface);position:sticky;top:0;z-index:5;
}
.top h1{font-size:16px}
.top .sub{color:var(--ink-3);font-size:12.5px}
.spacer{flex:1}
.content{padding:22px 24px 80px;max-width:1240px;width:100%}

/* ── controls ──────────────────────────────────────────────────────────── */
button,.btn{
  font:inherit;font-weight:540;padding:7px 13px;border-radius:var(--r-sm);
  border:1px solid var(--line);background:var(--surface);color:var(--ink);cursor:pointer;
  transition:background .12s,border-color .12s,transform .06s;
}
button:hover:not(:disabled){border-color:var(--brand);color:var(--brand)}
button:active:not(:disabled){transform:translateY(1px)}
button:disabled{opacity:.45;cursor:not-allowed}
button.primary{background:var(--brand);border-color:var(--brand);color:var(--brand-ink)}
button.primary:hover:not(:disabled){opacity:.9;color:var(--brand-ink)}
button.ghost{border-color:transparent;background:transparent;color:var(--ink-2)}
button.sm{padding:4px 9px;font-size:12.5px}
input[type=search],input[type=text],select{
  font:inherit;padding:7px 11px;border-radius:var(--r-sm);border:1px solid var(--line);
  background:var(--surface);color:var(--ink);min-width:0;
}
input:focus,select:focus{outline:2px solid var(--brand-soft);border-color:var(--brand)}
label.chk{display:flex;align-items:center;gap:7px;cursor:pointer;user-select:none}

/* ── pieces ────────────────────────────────────────────────────────────── */
.card{background:var(--surface);border:1px solid var(--line);border-radius:var(--r);box-shadow:var(--shadow)}
.card .hd{padding:13px 16px;border-bottom:1px solid var(--line-soft);display:flex;align-items:center;gap:10px}
.card .hd h2{font-size:13.5px}
.card .hd .note{color:var(--ink-3);font-size:12px;font-weight:400}
.card .bd{padding:16px}
.grid{display:grid;gap:14px}
.g4{grid-template-columns:repeat(4,1fr)}
.g3{grid-template-columns:repeat(3,1fr)}
.g2{grid-template-columns:1fr 1fr}
@media(max-width:1080px){.g4{grid-template-columns:repeat(2,1fr)}.g3,.g2{grid-template-columns:1fr}}
@media(max-width:820px){.app{grid-template-columns:1fr}.side{position:static;height:auto;flex-direction:row;overflow-x:auto;align-items:center}.brand{padding:0 12px 0 4px}.nav{flex-direction:row}.side-foot{display:none}.g4{grid-template-columns:1fr 1fr}}

.kpi{padding:15px 16px}
.kpi .k{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--ink-3);font-weight:600}
.kpi .v{font-size:26px;font-weight:660;letter-spacing:-.02em;font-variant-numeric:tabular-nums;margin-top:3px}
.kpi .d{font-size:12px;color:var(--ink-3);margin-top:1px}

.pill{display:inline-flex;align-items:center;gap:5px;padding:2px 9px;border-radius:999px;font-size:11.5px;font-weight:600;white-space:nowrap}
.pill.significant,.pill.sent,.pill.ok{background:var(--ok-soft);color:var(--ok)}
.pill.marginal,.pill.pending,.pill.suppressed{background:var(--warn-soft);color:var(--warn)}
.pill.noise,.pill.failed{background:var(--bad-soft);color:var(--bad)}
.pill.t1,.pill.neutral{background:var(--brand-soft);color:var(--brand)}

table{border-collapse:collapse;width:100%;font-size:13.2px}
th,td{text-align:left;padding:9px 14px;border-bottom:1px solid var(--line-soft);white-space:nowrap}
th{font-size:10.5px;text-transform:uppercase;letter-spacing:.06em;color:var(--ink-3);font-weight:650;
   position:sticky;top:0;background:var(--surface);z-index:1;cursor:default}
th.sortable{cursor:pointer;user-select:none}
th.sortable:hover{color:var(--ink)}
tbody tr:hover{background:var(--surface-2)}
tbody tr:last-child td{border-bottom:0}
td.wrap{white-space:normal;min-width:220px}
.num{text-align:right;font-variant-numeric:tabular-nums}
.scroll{overflow-x:auto}
.muted{color:var(--ink-3)}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}

.meter{display:inline-block;width:46px;height:5px;border-radius:3px;background:var(--line);overflow:hidden;vertical-align:middle}
.meter i{display:block;height:100%;background:var(--brand)}

.empty{padding:44px 20px;text-align:center;color:var(--ink-3)}
.empty .big{font-size:15px;color:var(--ink-2);margin-bottom:6px;font-weight:560}
.empty code{background:var(--bg);border:1px solid var(--line);padding:2px 7px;border-radius:5px;font-size:12.5px}
.skel{height:12px;border-radius:6px;background:linear-gradient(90deg,var(--line-soft),var(--line),var(--line-soft));
      background-size:200% 100%;animation:sh 1.1s linear infinite}
@keyframes sh{to{background-position:-200% 0}}

.bars{display:flex;align-items:flex-end;gap:3px;height:56px}
.bars i{flex:1;background:var(--brand);border-radius:2px 2px 0 0;min-height:2px;opacity:.85}
.bars i:hover{opacity:1}

.rank{display:flex;flex-direction:column;gap:9px}
.rank .row{display:grid;grid-template-columns:1fr auto;gap:8px;align-items:center;font-size:13px}
.rank .bar{grid-column:1/-1;height:5px;border-radius:3px;background:var(--line)}
.rank .bar i{display:block;height:100%;border-radius:3px;background:var(--brand)}

.selbar{
  position:fixed;left:50%;transform:translateX(-50%);bottom:22px;z-index:20;
  background:var(--surface);border:1px solid var(--line);border-radius:var(--r-lg);
  box-shadow:var(--shadow-lg);padding:10px 12px 10px 16px;display:flex;align-items:center;gap:12px;
}
.selbar.hide{display:none}
.selbar .n{font-weight:600}

.cmp{width:100%;border-collapse:separate;border-spacing:0}
.cmp th,.cmp td{border-bottom:1px solid var(--line-soft);padding:11px 14px;white-space:normal}
.cmp thead th{background:var(--surface);font-size:12.5px;text-transform:none;letter-spacing:0;color:var(--ink);font-weight:640}
.cmp td.lbl{color:var(--ink-2);font-weight:560;width:170px;white-space:nowrap}
.cmp tr.diff td.lbl{color:var(--ink)}
.cmp tr.same{opacity:.62}
.cmp td.ext{font-weight:650}
.cmp td.ext::after{content:" ▲";color:var(--brand);font-size:10px;vertical-align:2px}
.cmp td.none{color:var(--ink-3)}
.cmp tr.incmp td{background:var(--surface-2)}
.note-box{background:var(--warn-soft);border:1px solid transparent;color:var(--warn);
  padding:11px 14px;border-radius:var(--r-sm);font-size:12.6px;line-height:1.6}
.note-box b{font-weight:650}
.chips{display:flex;gap:6px;flex-wrap:wrap}
.chip{padding:4px 11px;border-radius:999px;border:1px solid var(--line);background:var(--surface);
  font-size:12.5px;cursor:pointer;color:var(--ink-2)}
.chip.on{background:var(--brand);border-color:var(--brand);color:var(--brand-ink);font-weight:600}
.bar-row{display:flex;gap:9px;align-items:center;flex-wrap:wrap;margin-bottom:14px}
.reasons{font-size:11.8px;color:var(--ink-3);line-height:1.5}
.toast{position:fixed;right:20px;bottom:20px;z-index:40;background:var(--surface);border:1px solid var(--line);
  border-radius:var(--r);box-shadow:var(--shadow-lg);padding:12px 15px;font-size:13px;max-width:380px}
.toast.err{border-color:var(--bad);color:var(--bad)}
</style>
</head>
<body>
<div class="app">
  <aside class="side">
    <div class="brand"><span class="dot"></span><b>Zenith</b></div>
    <nav class="nav" id="nav"></nav>
    <div class="side-foot">
      Discovery &amp; catalogue only.<br>Benchmarks, charts and reports are later phases.
    </div>
  </aside>
  <div class="main">
    <header class="top">
      <h1 id="title">Overview</h1>
      <span class="sub" id="subtitle"></span>
      <span class="spacer"></span>
      <span class="sub" id="stamp"></span>
      <button id="refresh" class="sm">Refresh</button>
      <button id="discover" class="primary sm">Discover now</button>
    </header>
    <div class="content" id="view"></div>
  </div>
</div>
<div class="selbar hide" id="selbar">
  <span class="n" id="selcount">0 selected</span>
  <button class="sm ghost" id="selclear">Clear</button>
  <button class="sm primary" id="selcompare">Compare</button>
</div>

<script>
const BASE=document.documentElement.dataset.base||"";
const $=(id)=>document.getElementById(id);
const esc=(s)=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const nn=(n)=>(n===null||n===undefined)?"—":Number(n).toLocaleString();
const state={models:[],selected:new Set(),sort:{key:"first",dir:-1},q:"",sig:"all",counts:null};

const ROUTES=[
  {id:"overview", icon:"◈", label:"Overview"},
  {id:"models",   icon:"◆", label:"Models"},
  {id:"compare",  icon:"⇄", label:"Compare"},
  {id:"feed",     icon:"≡", label:"Feed"},
  {id:"sources",  icon:"⟳", label:"Sources"},
  {id:"alerts",   icon:"◎", label:"Alerts"},
];

function params(n){
  if(n===null||n===undefined)return "—";
  if(n>=1e12)return (n/1e12).toFixed(n%1e12?1:0)+"T";
  if(n>=1e9) return (n/1e9).toFixed(n%1e9?1:0)+"B";
  if(n>=1e6) return (n/1e6).toFixed(0)+"M";
  return String(n);
}
function ago(iso){
  if(!iso)return "never";
  const s=(Date.now()-new Date(iso).getTime())/1000;
  if(s<60)return Math.max(0,Math.round(s))+"s ago";
  if(s<3600)return Math.round(s/60)+"m ago";
  if(s<86400)return Math.round(s/3600)+"h ago";
  return Math.round(s/86400)+"d ago";
}
async function api(path,opts){
  const r=await fetch(BASE+path,Object.assign({headers:{Accept:"application/json"}},opts||{}));
  if(!r.ok){const e=new Error("HTTP "+r.status);e.status=r.status;e.path=path;throw e;}
  return r.json();
}
function toast(msg,isErr){
  const t=document.createElement("div");
  t.className="toast"+(isErr?" err":"");t.textContent=msg;document.body.appendChild(t);
  setTimeout(()=>t.remove(),5200);
}
const SKEL=`<div class="card"><div class="bd">
  <div class="skel" style="width:38%"></div><div style="height:10px"></div>
  <div class="skel" style="width:88%"></div><div style="height:10px"></div>
  <div class="skel" style="width:66%"></div></div></div>`;

function empty(title,hint){
  return `<div class="card"><div class="empty">
    <div class="big">${esc(title)}</div><div>${hint}</div></div></div>`;
}

/* ── overview ───────────────────────────────────────────────────────────── */
async function viewOverview(){
  const [counts,models,sources,releases]=await Promise.all([
    api("/api/counts"),api("/api/models?limit=200"),api("/api/sources"),api("/api/releases?limit=12"),
  ]);
  state.counts=counts;

  const kpis=[
    ["Models",counts.models,"catalogued"],
    ["Releases",counts.releases,"deduplicated"],
    ["Announcements",counts.announcements,"seen, including filtered"],
    ["Providers",counts.providers,"organisations"],
  ].map(([k,v,d])=>`<div class="card kpi"><div class="k">${k}</div>
      <div class="v">${nn(v)}</div><div class="d">${d}</div></div>`).join("");

  const byProvider={};
  for(const m of models) byProvider[m.provider]=(byProvider[m.provider]||0)+1;
  const top=Object.entries(byProvider).sort((a,b)=>b[1]-a[1]).slice(0,8);
  const max=top.length?top[0][1]:1;
  const rank=top.length?top.map(([p,c])=>`<div class="row"><span>${esc(p)}</span>
      <span class="muted num">${c}</span>
      <span class="bar"><i style="width:${(c/max*100).toFixed(1)}%"></i></span></div>`).join("")
    :`<div class="muted">Nothing yet.</div>`;

  const days={};
  for(const m of models){const d=(m.release_date||"").slice(0,10); if(d)days[d]=(days[d]||0)+1;}
  const keys=Object.keys(days).sort().slice(-14);
  const dmax=Math.max(1,...keys.map(k=>days[k]));
  const bars=keys.length
    ? `<div class="bars">${keys.map(k=>`<i title="${esc(k)}: ${days[k]}" style="height:${(days[k]/dmax*100).toFixed(0)}%"></i>`).join("")}</div>
       <div class="muted" style="font-size:11.5px;margin-top:7px">${esc(keys[0])} → ${esc(keys[keys.length-1])}</div>`
    : `<div class="muted">No dated releases yet.</div>`;

  const src=sources.map(s=>{
    const bad=s.consecutive_failures>0;
    return `<div class="row" style="display:flex;justify-content:space-between;gap:10px;padding:7px 0;border-bottom:1px solid var(--line-soft)">
      <div><b>${esc(s.display_name)}</b><div class="muted" style="font-size:11.8px">
        rung ${s.rung} · ${esc(s.trust_tier)} · every ${Math.round(s.poll_interval_s/60)}m</div></div>
      <div style="text-align:right"><span class="pill ${bad?"failed":"ok"}">${bad?s.consecutive_failures+" failing":"healthy"}</span>
        <div class="muted" style="font-size:11.8px;margin-top:3px">${ago(s.last_success_at)}</div></div></div>`;
  }).join("")||`<div class="muted">No connector registered.</div>`;

  const rel=releases.length?`<div class="scroll"><table><thead><tr>
      <th>Release</th><th>Detected</th><th>Significance</th><th class="num">Sources</th></tr></thead><tbody>
      ${releases.map(r=>`<tr><td class="wrap">${esc(r.title)}</td>
        <td class="muted">${ago(r.first_detected_at)}</td>
        <td><span class="pill ${esc(r.significance)}">${esc(r.significance)}</span></td>
        <td class="num muted">${r.sources.length}</td></tr>`).join("")}
      </tbody></table></div>`
    :`<div class="empty"><div class="big">Nothing discovered yet</div>
        <div>Press <b>Discover now</b>, or run <code>make discover</code>.</div></div>`;

  return `<div class="grid g4" style="margin-bottom:14px">${kpis}</div>
    <div class="grid g2" style="margin-bottom:14px">
      <div class="card"><div class="hd"><h2>Releases by date</h2><span class="note">last 14 dated days</span></div>
        <div class="bd">${bars}</div></div>
      <div class="card"><div class="hd"><h2>Top providers</h2><span class="note">by catalogued models</span></div>
        <div class="bd"><div class="rank">${rank}</div></div></div>
    </div>
    <div class="grid g2">
      <div class="card"><div class="hd"><h2>Recent releases</h2></div>${rel}</div>
      <div class="card"><div class="hd"><h2>Connectors</h2></div><div class="bd">${src}</div></div>
    </div>`;
}

/* ── models ─────────────────────────────────────────────────────────────── */
const COLS=[
  {key:"name",  label:"Model",     get:m=>m.name},
  {key:"prov",  label:"Provider",  get:m=>m.provider},
  {key:"params",label:"Params",    get:m=>m.parameters_total,num:true},
  {key:"ctx",   label:"Context",   get:m=>m.context_length,num:true},
  {key:"lic",   label:"Licence",   get:m=>m.licence},
  {key:"arch",  label:"Arch",      get:m=>m.architecture},
  {key:"dl",    label:"Downloads", get:m=>m.downloads,num:true},
  {key:"first", label:"Seen",      get:m=>m.release_date},
  {key:"cmpl",  label:"Complete",  get:m=>m.completeness,num:true},
];

async function viewModels(){
  const models=await api("/api/models?limit=200");
  state.models=models;
  return renderModels();
}
function renderModels(){
  const q=state.q.trim().toLowerCase();
  let rows=state.models.filter(m=>!q||m.name.toLowerCase().includes(q)||(m.provider||"").toLowerCase().includes(q)
    ||(m.licence||"").toLowerCase().includes(q)||(m.architecture||"").toLowerCase().includes(q));

  const col=COLS.find(c=>c.key===state.sort.key)||COLS[0];
  rows=rows.slice().sort((a,b)=>{
    const x=col.get(a),y=col.get(b);
    if(x===null||x===undefined)return 1;
    if(y===null||y===undefined)return -1;
    return (x>y?1:x<y?-1:0)*state.sort.dir;
  });

  const head=`<th style="width:34px"></th>`+COLS.map(c=>
    `<th class="sortable${c.num?" num":""}" data-sort="${c.key}">${c.label}${
      state.sort.key===c.key?(state.sort.dir>0?" ↑":" ↓"):""}</th>`).join("");

  const body=rows.map(m=>{
    const on=state.selected.has(m.canonical_id);
    return `<tr><td><label class="chk"><input type="checkbox" data-id="${esc(m.canonical_id)}" ${on?"checked":""}></label></td>
      <td class="wrap"><a href="${esc(m.source_url||"#")}" target="_blank" rel="noopener noreferrer">${esc(m.name)}</a></td>
      <td>${esc(m.provider)}</td>
      <td class="num">${params(m.parameters_total)}</td>
      <td class="num">${nn(m.context_length)}</td>
      <td>${esc(m.licence||"—")}</td>
      <td>${esc(m.architecture||"—")}</td>
      <td class="num">${nn(m.downloads)}</td>
      <td class="muted">${m.release_date?esc(m.release_date):"—"}</td>
      <td class="num"><span class="meter"><i style="width:${Math.round(m.completeness*100)}%"></i></span>
        <span class="muted"> ${Math.round(m.completeness*100)}%</span></td></tr>`;
  }).join("");

  const bar=`<div class="bar-row">
      <input type="search" id="q" placeholder="Search name, provider, licence, architecture…"
        value="${esc(state.q)}" style="flex:1;max-width:420px">
      <span class="muted">${rows.length} of ${state.models.length}</span></div>`;

  if(!state.models.length) return bar+empty("No models catalogued yet",
    'Press <b>Discover now</b>, or run <code>make discover</code>.');

  return bar+`<div class="card"><div class="scroll"><table id="mt">
    <thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div></div>`;
}

/* ── compare ────────────────────────────────────────────────────────────── */
async function viewCompare(){
  const ids=[...state.selected];
  if(ids.length<2) return empty("Select two or more models",
    'Go to <b>Models</b>, tick the boxes, then press <b>Compare</b>. Up to six at once.');

  let cmp;
  try{ cmp=await api("/api/compare?ids="+encodeURIComponent(ids.join(","))); }
  catch(e){ return empty("Could not compare these models","HTTP "+e.status); }

  const head=`<th style="width:170px"></th>`+cmp.subjects.map(s=>
    `<th><div>${esc(s.name)}</div><div class="muted" style="font-weight:400;font-size:12px">${esc(s.provider)}</div></th>`).join("");

  const rows=cmp.rows.map(r=>{
    const cls=r.comparable?(r.differs?"diff":"same"):"incmp";
    const cells=r.cells.map(c=>{
      if(c.value===null) return `<td class="none">—</td>`;
      return `<td class="${c.is_extreme?"ext":""}">${esc(c.value)}</td>`;
    }).join("");
    const label=r.comparable?esc(r.label)
      :`${esc(r.label)}<div class="muted" style="font-weight:400;font-size:11.5px">${esc(r.incomparable_reason||"")}</div>`;
    return `<tr class="${cls}"><td class="lbl">${label}</td>${cells}</tr>`;
  }).join("");

  const caveats=cmp.caveats.map(c=>esc(c)).join("<br>");

  return `<div class="note-box" style="margin-bottom:14px"><b>Specifications, not performance.</b><br>${caveats}</div>
    <div class="card"><div class="hd"><h2>Comparison</h2>
      <span class="note">${cmp.differing_rows} of ${cmp.comparable_rows} comparable fields differ</span></div>
      <div class="scroll"><table class="cmp"><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div></div>`;
}

/* ── feed ───────────────────────────────────────────────────────────────── */
async function viewFeed(){
  const items=await api("/api/announcements?limit=200");
  const chips=["all","significant","marginal","noise"].map(s=>
    `<span class="chip${state.sig===s?" on":""}" data-sig="${s}">${s}</span>`).join("");
  const rows=items.filter(a=>state.sig==="all"||a.significance===state.sig);

  if(!items.length) return `<div class="bar-row"><div class="chips">${chips}</div></div>`
    +empty("Nothing seen yet",'Run a discovery pass to populate the feed.');

  return `<div class="bar-row"><div class="chips">${chips}</div>
      <span class="muted">${rows.length} of ${items.length}</span></div>
    <div class="card"><div class="scroll"><table><thead><tr>
      <th>Announcement</th><th>Seen</th><th>Verdict</th><th class="num">Score</th><th>Why</th><th>Capture</th>
      </tr></thead><tbody>${rows.map(a=>`<tr>
        <td class="wrap"><a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">${esc(a.title)}</a></td>
        <td class="muted">${ago(a.observed_at)}</td>
        <td><span class="pill ${esc(a.significance)}">${esc(a.significance)}</span></td>
        <td class="num">${a.significance_score.toFixed(2)}</td>
        <td class="wrap reasons">${esc(a.significance_reasons.join(" · "))}</td>
        <td class="muted mono">${a.capture_ref?esc(a.capture_ref.slice(-10)):"—"}</td></tr>`).join("")}
      </tbody></table></div></div>`;
}

/* ── sources ────────────────────────────────────────────────────────────── */
async function viewSources(){
  const sources=await api("/api/sources");
  if(!sources.length) return empty("No connector registered","Discovery is disabled in this build.");
  return `<div class="grid g2">${sources.map(s=>{
    const bad=s.consecutive_failures>0;
    return `<div class="card"><div class="hd"><h2>${esc(s.display_name)}</h2>
        <span class="spacer"></span><span class="pill ${bad?"failed":"ok"}">${bad?"failing":"healthy"}</span></div>
      <div class="bd"><table><tbody>
        <tr><td class="muted">Identifier</td><td class="mono">${esc(s.source_id)}</td></tr>
        <tr><td class="muted">Rung</td><td>${s.rung} — official API</td></tr>
        <tr><td class="muted">Trust tier</td><td><span class="pill t1">${esc(s.trust_tier)}</span></td></tr>
        <tr><td class="muted">Egress domain</td><td class="mono">${esc(s.egress_domain)}</td></tr>
        <tr><td class="muted">Cadence</td><td>every ${Math.round(s.poll_interval_s/60)} minutes</td></tr>
        <tr><td class="muted">Last run</td><td>${ago(s.last_run_at)}</td></tr>
        <tr><td class="muted">Last success</td><td>${ago(s.last_success_at)}</td></tr>
        <tr><td class="muted">Yield last run</td><td>${s.items_last_run}</td></tr>
        <tr><td class="muted">Consecutive failures</td><td>${s.consecutive_failures}${
          s.last_error_class?` <span class="muted">(${esc(s.last_error_class)})</span>`:""}</td></tr>
      </tbody></table></div></div>`;}).join("")}</div>`;
}

/* ── alerts ─────────────────────────────────────────────────────────────── */
async function viewAlerts(){
  const [status,items]=await Promise.all([
    api("/api/notifications/status"),api("/api/notifications?limit=100"),
  ]);

  const configured=status.channels.length>0;
  const chanHtml=configured
    ? status.channels.map(c=>`<span class="pill ok">${esc(c)}</span>`).join(" ")
    : `<span class="pill failed">none configured</span>`;

  const setup=configured?"":`<div class="note-box" style="margin-bottom:14px">
      <b>No channel is configured, so nothing will be sent.</b><br>
      Set these in <code>.env</code> and restart:<br>
      <span class="mono">ZENITH_NOTIFY_TELEGRAM_BOT_TOKEN</span> +
      <span class="mono">ZENITH_NOTIFY_TELEGRAM_CHAT_ID</span>, or
      <span class="mono">ZENITH_NOTIFY_DISCORD_WEBHOOK_URL</span>.
    </div>`;

  const counts=Object.entries(status.counts||{});
  const kpis=(counts.length?counts:[["sent",0],["suppressed",0],["failed",0]])
    .map(([k,v])=>`<div class="card kpi"><div class="k">${esc(k)}</div><div class="v">${nn(v)}</div></div>`).join("");

  const rows=items.length?`<div class="scroll"><table><thead><tr>
      <th>Release</th><th>Channel</th><th>State</th><th>When</th><th>Detail</th></tr></thead><tbody>
      ${items.map(n=>`<tr><td class="wrap">${esc(n.release_key)}</td>
        <td>${esc(n.channel)}</td>
        <td><span class="pill ${esc(n.state)}">${esc(n.state)}</span></td>
        <td class="muted">${ago(n.sent_at||n.created_at)}</td>
        <td class="wrap reasons">${esc(n.last_error||n.suppressed_reason||"")}</td></tr>`).join("")}
      </tbody></table></div>`
    :`<div class="empty"><div class="big">Nothing sent yet</div>
        <div>Notifications go out when a discovery pass finds something that clears the rule.</div></div>`;

  return setup+`<div class="grid g3" style="margin-bottom:14px">${kpis}</div>
    <div class="card" style="margin-bottom:14px"><div class="hd"><h2>Channels</h2></div><div class="bd">
      <div style="margin-bottom:12px">${chanHtml}</div>
      <table><tbody>
        <tr><td class="muted">Minimum significance</td><td><span class="pill ${esc(status.min_significance)}">${esc(status.min_significance)}</span></td></tr>
        <tr><td class="muted">Include derivatives</td><td>${status.include_derivatives?"yes":"no"}</td></tr>
        <tr><td class="muted">Muted</td><td>${status.quiet?"yes":"no"}</td></tr>
      </tbody></table>
      <div style="margin-top:13px"><button id="testnotify" class="sm" ${configured?"":"disabled"}>Send test message</button>
        <span class="muted" style="margin-left:8px">or <code>zenith admin notify --test</code></span></div>
    </div></div>
    <div class="card"><div class="hd"><h2>Delivery log</h2>
      <span class="note">append-only; suppressed entries say why</span></div>${rows}</div>`;
}

/* ── router ─────────────────────────────────────────────────────────────── */
const VIEWS={overview:viewOverview,models:viewModels,compare:viewCompare,
             feed:viewFeed,sources:viewSources,alerts:viewAlerts};
const TITLES={overview:["Overview","what has been discovered"],
  models:["Models","catalogued, with provenance"],compare:["Compare","specifications side by side"],
  feed:["Feed","everything seen, including what was filtered"],
  sources:["Sources","connectors and their health"],alerts:["Alerts","notification channels and delivery log"]};

function route(){return (location.hash.replace(/^#\\/?/,"")||"overview").split("?")[0];}

function paintNav(){
  const cur=route();
  $("nav").innerHTML=ROUTES.map(r=>{
    const badge=r.id==="models"&&state.counts?`<span class="badge">${state.counts.models}</span>`
      :r.id==="compare"&&state.selected.size?`<span class="badge">${state.selected.size}</span>`:"";
    return `<a href="#/${r.id}" class="${cur===r.id?"on":""}"><span class="ico">${r.icon}</span>${r.label}${badge}</a>`;
  }).join("");
}
function paintSel(){
  const n=state.selected.size;
  $("selbar").className="selbar"+(n?"":" hide");
  $("selcount").textContent=n+" selected";
  $("selcompare").disabled=n<2;
}

async function render(){
  const r=route(), fn=VIEWS[r]||viewOverview;
  const [t,s]=TITLES[r]||TITLES.overview;
  $("title").textContent=t; $("subtitle").textContent=s;
  paintNav(); paintSel();
  $("view").innerHTML=SKEL;
  try{ $("view").innerHTML=await fn(); }
  catch(e){ $("view").innerHTML=empty("Could not load this view",esc(e.message||String(e))); }
  $("stamp").textContent="updated "+new Date().toLocaleTimeString();
  wire();
}

function wire(){
  const q=$("q");
  if(q){ q.oninput=()=>{state.q=q.value; const t=$("view");
    const pos=q.selectionStart; t.innerHTML=renderModels(); wire();
    const nq=$("q"); if(nq){nq.focus(); nq.setSelectionRange(pos,pos);} }; }

  document.querySelectorAll("th.sortable").forEach(th=>{
    th.onclick=()=>{const k=th.dataset.sort;
      state.sort = state.sort.key===k?{key:k,dir:-state.sort.dir}:{key:k,dir:1};
      $("view").innerHTML=renderModels(); wire();};
  });

  document.querySelectorAll('input[type=checkbox][data-id]').forEach(cb=>{
    cb.onchange=()=>{ const id=cb.dataset.id;
      if(cb.checked){ if(state.selected.size>=6){cb.checked=false;toast("Compare holds at most six models.",true);return;}
        state.selected.add(id);} else state.selected.delete(id);
      paintSel(); paintNav(); };
  });

  document.querySelectorAll(".chip[data-sig]").forEach(c=>{
    c.onclick=async()=>{state.sig=c.dataset.sig; $("view").innerHTML=await viewFeed(); wire();};
  });

  const test=$("testnotify");
  if(test) test.onclick=async()=>{
    test.disabled=true; test.textContent="Sending…";
    try{ const r=await fetch(BASE+"/api/notifications/test",{method:"POST"});
      if(r.status===404) toast("Test messages are debug-only. Use: zenith admin notify --test",true);
      else{ const j=await r.json(); toast(j.ok?"Test sent: "+j.summary:"Failed: "+(j.failures[0]||""),!j.ok); }
    }catch(e){ toast("Failed: "+e.message,true); }
    test.disabled=false; test.textContent="Send test message"; render();
  };
}

$("selclear").onclick=()=>{state.selected.clear();paintSel();paintNav();
  if(route()==="models"){$("view").innerHTML=renderModels();wire();}else render();};
$("selcompare").onclick=()=>{location.hash="#/compare";};
$("refresh").onclick=render;
$("discover").onclick=async()=>{
  const b=$("discover"); b.disabled=true; b.textContent="Fetching…";
  try{
    const r=await fetch(BASE+"/api/discover",{method:"POST"});
    if(r.status===404) toast("Manual discovery is debug-only. Run: make discover",true);
    else{ const j=await r.json(); toast(j.summary); await render(); }
  }catch(e){ toast("Failed: "+e.message,true); }
  b.disabled=false; b.textContent="Discover now";
};
window.addEventListener("hashchange",render);
render();
</script>
</body>
</html>
"""


def render_app(base_path: str) -> str:
    """Inject the mount prefix so the app works behind a proxy that adds one."""
    return APP_TEMPLATE.replace("__BASE__", base_path.rstrip("/"))
