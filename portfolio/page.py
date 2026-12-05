"""Local verdict page built from the committed portfolio-sim reports.

python -m portfolio.page [--out ~/cryptoprism-portfolio-sim/index.html]
"""
import argparse
import html
import json
import re
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from portfolio.run import COST, OUT_ROOT, summary_rows

DEFAULT_OUT = Path.home() / "cryptoprism-portfolio-sim" / "index.html"
RUNS = [
    ("run2", "Run 2 (fixed rules)", "run2-fixed-rules",
     "Grades rebuilt on the fixed universe rules, with clean prices. This is the score that will ship."),
    ("run1b", "Run 1b", "run1b-today-rules-clean",
     "Today's universe rules with clean prices. Same grades as run 1; only the prices changed."),
    ("run1", "Run 1 (raw)", "run1-today-rules",
     "Today's universe rules with raw prices, as first committed. Bad one-day price spikes are still in."),
]
EQ_KEYS = ["P1", "P2", "P3", "P4", "B1", "B2", "B3", "B4", "C1", "C2 median"]
DD_KEYS = ["P1", "B3", "C2 median"]
BAND = ["C2 p10", "C2 p90"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
FOLLOW_UPS = [
    ("fix", "Four coins are still graded that should not be",
     "vai, djed, vndc and venus-dai. Together they are 0.25% of P1, too small to move the verdict, but the rule should catch them."),
    ("review", "htx needs a look", "Check whether its price is real before the score ships."),
    ("fix", "Same rule fix in the API",
     "The fixed universe rules must also go into the API's asset_class.py, or the live score will differ from run 2."),
]

# professional-design tokens.css, copied so the page renders without the skill folder.
# --s-* are the series colours, checked with the dataviz validate_palette.js (see the task-8 report).
TOKENS = """
:root{--bg:#efe9df;--surface:#f5f0e7;--ink:#2a2823;--ink-2:#6b655b;--ink-3:#948d82;--line:#dcd4c6;--line-2:#e5ded2;
--accent:#3457c2;--accent-soft:#e2e3dc;--drop:#c4504a;--fix:#b8831f;--change:#7f5bc4;--keep:#3d9361;--review:#948d82;
--font:"Instrument Sans",ui-sans-serif,system-ui,-apple-system,sans-serif;
--s-p1:#3457c2;--s-p2:#22367f;--s-p3:#7088d8;--s-p4:#7088d8;--s-b1:#57514a;--s-b2:#57514a;--s-b3:#a59d90;--s-b4:#a59d90;
--s-c1:#c0504a;--s-c2:#2e8b7a;color-scheme:light}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){
--bg:#1c1b19;--surface:#242321;--ink:#e9e4db;--ink-2:#a39c90;--ink-3:#776f63;--line:#36342f;--line-2:#2c2a26;
--accent:#9db1ff;--accent-soft:#2b2d33;--drop:#ee7a72;--fix:#dfa844;--change:#b394ea;--keep:#5dbd83;--review:#857d71;
--s-p1:#9db1ff;--s-p2:#c9d3ff;--s-p3:#6079d6;--s-p4:#6079d6;--s-b1:#d6cfc3;--s-b2:#d6cfc3;--s-b3:#7d756a;--s-b4:#7d756a;
--s-c1:#e07a70;--s-c2:#4fb3a0;color-scheme:dark}}
:root[data-theme="dark"]{
--bg:#1c1b19;--surface:#242321;--ink:#e9e4db;--ink-2:#a39c90;--ink-3:#776f63;--line:#36342f;--line-2:#2c2a26;
--accent:#9db1ff;--accent-soft:#2b2d33;--drop:#ee7a72;--fix:#dfa844;--change:#b394ea;--keep:#5dbd83;--review:#857d71;
--s-p1:#9db1ff;--s-p2:#c9d3ff;--s-p3:#6079d6;--s-p4:#6079d6;--s-b1:#d6cfc3;--s-b2:#d6cfc3;--s-b3:#7d756a;--s-b4:#7d756a;
--s-c1:#e07a70;--s-c2:#4fb3a0;color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:var(--font);font-size:15.5px;line-height:1.55;-webkit-font-smoothing:antialiased}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
h1,h2,h3{margin:0;font-weight:600;letter-spacing:-.01em;text-wrap:balance}
h1{font-size:15px;white-space:nowrap}
h2{font-size:13px;color:var(--ink-3);font-weight:500;margin-bottom:14px}
h3{font-size:16px}
p{margin:0}
code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13px;color:var(--ink)}
.note{color:var(--ink-2);font-size:14px;max-width:68ch}
.bar{position:sticky;top:env(safe-area-inset-top,0px);z-index:10;background:color-mix(in srgb,var(--bg) 88%,transparent);backdrop-filter:blur(10px);border-bottom:1px solid var(--line-2)}
body::before{content:"";position:fixed;inset:0 0 auto;height:env(safe-area-inset-top,0px);background:var(--bg);z-index:11}
.bar .in{max-width:980px;margin:0 auto;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px));height:52px;display:flex;align-items:center;justify-content:space-between;gap:16px}
nav[role=tablist]{display:flex;gap:4px}
nav button{font:500 14px var(--font);color:var(--ink-2);background:none;border:0;padding:8px 10px;border-radius:6px;cursor:pointer;white-space:nowrap}
nav button:hover{color:var(--ink)}
nav button[aria-selected=true]{color:var(--ink);background:var(--accent-soft)}
nav button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.right{display:flex;align-items:center;gap:14px}
.theme{display:flex;border:1px solid var(--line);border-radius:6px;overflow:hidden}
.theme button{font:500 12.5px var(--font);color:var(--ink-2);background:none;border:0;padding:5px 9px;cursor:pointer}
.theme button+button{border-left:1px solid var(--line)}
.theme button[aria-pressed=true]{background:var(--surface);color:var(--ink)}
.theme button:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
@media (max-width:860px){.bar .in{height:auto;flex-wrap:wrap;padding-block:10px 6px;row-gap:4px}
 nav[role=tablist]{order:3;width:100%;overflow-x:auto;scrollbar-width:none;margin-left:-10px}nav[role=tablist]::-webkit-scrollbar{display:none}}
@media (max-width:560px){.theme{display:none}}
main{max-width:980px;margin:0 auto;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px));padding-block:48px 96px}
.panel{display:flex;flex-direction:column;gap:56px}
.panel[hidden]{display:none}
.prose{max-width:68ch}
.lead{font-size:clamp(24px,3.4vw,32px);font-weight:600;line-height:1.2;letter-spacing:-.015em;max-width:26ch}
.lead em{font-style:normal;color:var(--ink-2)}
.deck{color:var(--ink-2);margin-top:14px;font-size:16px}
.when{display:flex;flex-wrap:wrap;gap:6px 24px;margin-top:24px;color:var(--ink-2);font-size:14px}
.when b{color:var(--ink);font-weight:500}
ul.tight{margin:0;padding-left:18px;display:flex;flex-direction:column;gap:8px}
ul.reasons{margin:20px 0 0;padding-left:18px;display:flex;flex-direction:column;gap:6px;font-size:16px}
.tw{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:14.5px}
th{text-align:left;font-weight:500;color:var(--ink-3);font-size:13px;padding:0 12px 10px 0;border-bottom:1px solid var(--line);vertical-align:bottom}
td{padding:11px 12px 11px 0;border-bottom:1px solid var(--line-2);vertical-align:top}
tr:last-child td{border-bottom:0}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
td.n:last-child,th.n:last-child{padding-right:0}
td.sub{padding-left:16px;color:var(--ink-2)}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:9px;vertical-align:1px}
.d-drop{background:var(--drop)}.d-fix{background:var(--fix)}.d-change{background:var(--change)}.d-keep{background:var(--keep)}.d-review{background:var(--review)}
ol.steps{list-style:none;margin:0;padding:0}
ol.steps li{display:grid;grid-template-columns:18px minmax(0,1fr);gap:8px;padding:14px 0;border-bottom:1px solid var(--line-2)}
ol.steps li:first-child{padding-top:0}ol.steps li:last-child{border-bottom:0}
ol.steps .dot{margin:7px 0 0}
ol.steps b{display:block;font-weight:600}
ol.steps span{display:block;color:var(--ink-2);font-size:14.5px;margin-top:2px}
.dash{width:100%;border:1px solid var(--line);border-radius:8px;background:var(--surface);display:block}
.cap{color:var(--ink-2);font-size:14px}
.legend{display:flex;flex-wrap:wrap;gap:2px 16px;margin:8px 0 10px}
.legend button{font:500 13px var(--font);color:var(--ink-2);background:none;border:0;padding:4px 0;cursor:pointer;display:inline-flex;align-items:center;gap:7px}
.legend button[aria-pressed=false]{color:var(--ink-3)}
.legend button[aria-pressed=false] svg{opacity:.3}
.legend button:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:4px}
.chart{position:relative;touch-action:pan-y;min-height:240px}
.chart:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.chart svg{display:block;width:100%}
.chart text{font:12.5px var(--font);fill:var(--ink-3);font-variant-numeric:tabular-nums}
.chart .grid{stroke:var(--line-2);stroke-width:1}
.chart .axis{stroke:var(--line);stroke-width:1}
.chart .ln{fill:none;stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.chart .rule{stroke:var(--ink-3);stroke-width:1}
.tip{position:absolute;top:8px;pointer-events:none;background:var(--surface);border:1px solid var(--line);border-radius:6px;padding:8px 10px;font-size:13px;line-height:1.45;white-space:nowrap;z-index:2}
.chart .tip svg{width:auto;flex:none}
.tip b{display:block;font-weight:600;margin-bottom:2px}
.tip div{display:flex;align-items:center;gap:7px}
.tip .v{margin-left:auto;padding-left:14px;font-variant-numeric:tabular-nums}
.chart-block .note{margin-top:10px}
@media (max-width:620px){table.stack thead{display:none}table.stack,table.stack tbody,table.stack tr,table.stack td{display:block;width:100%}
 table.stack tr{padding:12px 0;border-bottom:1px solid var(--line-2)}table.stack tr:first-child{padding-top:0}table.stack tr:last-child{border-bottom:0}
 table.stack td{border:0;padding:2px 0;display:grid;grid-template-columns:96px minmax(0,1fr);gap:10px}
 table.stack td::before{content:attr(data-l);color:var(--ink-3);font-size:13px;padding-top:1px}
 table.stack td:first-child{display:block;font-weight:600;padding-bottom:6px}table.stack td:first-child::before{content:none}}
@media (max-width:480px){.wide-only{display:none}nav button{padding:8px 8px}}
@media (prefers-reduced-motion:no-preference){nav button{transition:background .15s,color .15s}}
"""

SCRIPT = r"""
(function(){
var DATA=__DATA__, SERIES=__SERIES__;
var MON=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
var NS="http://www.w3.org/2000/svg";
Object.keys(DATA).forEach(function(r){DATA[r].t=DATA[r].dates.map(function(s){return Date.parse(s+"T00:00:00Z")})});

function fmtDate(ms){var d=new Date(ms);return d.getUTCDate()+" "+MON[d.getUTCMonth()]+" "+d.getUTCFullYear()}
function fmtEq(v){if(v==null)return"n/a";if(v>=1e6)return(v/1e6).toLocaleString("en-US",{maximumFractionDigits:1})+"M";
  return v.toLocaleString("en-US",{maximumFractionDigits:v<10?2:v<100?1:0})}
function fmtTick(v){return v>=1e3?v.toLocaleString("en-US"):String(+v.toPrecision(2))}
function fmtPct(v){return v==null?"n/a":(v*100).toFixed(1).replace("-","−")+"%"}
function key(k,w){var s=SERIES[k];return '<svg width="'+(w||18)+'" height="8" aria-hidden="true"><line x1="1" y1="4" x2="'+((w||18)-1)+'" y2="4" style="stroke:var('+s.color+');stroke-width:2;stroke-linecap:round'+(s.dash?';stroke-dasharray:'+s.dash:'')+'"/></svg>'}

var charts={};
function setup(el){
  var kind=el.dataset.kind, run=el.dataset.run, d=DATA[run];
  var keys=kind==="eq"?__EQ__:__DD__, vis={};
  keys.forEach(function(k){vis[k]=kind==="dd"||SERIES[k].on});
  var lo=Infinity,hi=-Infinity;
  var src=kind==="eq"?d.eq:d.dd;
  var dom=kind==="eq"?keys.filter(function(k){return k!=="C1"}).concat(["C2 p10","C2 p90"]):keys;
  dom.forEach(function(k){src[k].forEach(function(v){if(v!=null&&(kind==="dd"||v>0)){lo=Math.min(lo,v);hi=Math.max(hi,v)}})});
  if(kind==="dd"){hi=0;lo=Math.floor(lo*10)/10}
  var c={el:el,kind:kind,d:d,src:src,keys:keys,vis:vis,lo:lo,hi:hi,idx:null,w:0};
  charts[el.id]=c;
  var lg=document.querySelector('.legend[data-for="'+el.id+'"]');
  lg.innerHTML=keys.map(function(k){return '<button type="button" data-k="'+k+'" aria-pressed="'+vis[k]+'">'+key(k)+SERIES[k].label+'</button>'}).join("")
    +(kind==="eq"?'<span class="cap" style="display:inline-flex;align-items:center;gap:7px;font-size:13px"><svg width="14" height="10" aria-hidden="true"><rect width="14" height="10" rx="2" style="fill:var(--s-c2);fill-opacity:.22"/></svg>C2 middle 80% (10th to 90th percentile)</span>':"");
  lg.addEventListener("click",function(e){var b=e.target.closest("button");if(!b)return;var k=b.dataset.k;vis[k]=!vis[k];b.setAttribute("aria-pressed",vis[k]);draw(c,true)});
  el.addEventListener("pointermove",function(e){var g=c.g;if(!g)return;var r=el.getBoundingClientRect();hover(c,nearest(c,e.clientX-r.left))});
  el.addEventListener("pointerleave",function(){hover(c,null)});
  el.addEventListener("blur",function(){hover(c,null)});
  el.addEventListener("keydown",function(e){var n=c.d.t.length-1,i=c.idx==null?n:c.idx;
    if(e.key==="ArrowLeft")i=Math.max(0,i-1);else if(e.key==="ArrowRight")i=Math.min(n,i+1);else if(e.key==="Home")i=0;else if(e.key==="End")i=n;else return;
    e.preventDefault();hover(c,i)});
  if(window.ResizeObserver)new ResizeObserver(function(){draw(c)}).observe(el);
  draw(c);
}
function nearest(c,px){var g=c.g,t=c.d.t,tv=g.t0+(px-g.m.l)/g.pw*(g.t1-g.t0),a=0,b=t.length-1;
  while(b-a>1){var m=(a+b)>>1;if(t[m]<tv)a=m;else b=m}return Math.abs(t[a]-tv)<Math.abs(t[b]-tv)?a:b}
function logTicks(lo,hi){var out=[],steps=[[1,2,5],[1,3],[1]];
  for(var s=0;s<steps.length;s++){out=[];for(var e=Math.floor(Math.log10(lo));e<=Math.ceil(Math.log10(hi));e++)steps[s].forEach(function(m){var v=m*Math.pow(10,e);if(v>=lo&&v<=hi)out.push(v)});if(out.length<=7)return out}
  return out.filter(function(v,i){return i%2===0})}
function draw(c,force){
  var el=c.el,W=el.clientWidth;if(!W||(W===c.w&&!force))return;c.w=W;
  var H=W<560?250:350,m={l:W<560?46:52,r:14,t:12,b:28},pw=W-m.l-m.r,ph=H-m.t-m.b,d=c.d,t=d.t,t0=t[0],t1=t[t.length-1];
  var log=c.kind==="eq",lo=c.lo,hi=c.hi;
  if(log){lo=lo*0.9;hi=hi*1.1}
  var L0=log?Math.log(lo):lo,L1=log?Math.log(hi):hi;
  function x(i){return m.l+(t[i]-t0)/(t1-t0)*pw}
  function y(v){var u=log?Math.log(v):v;return m.t+(1-(u-L0)/(L1-L0))*ph}
  c.g={m:m,pw:pw,ph:ph,t0:t0,t1:t1,x:x,y:y};
  var s='<svg xmlns="'+NS+'" viewBox="0 0 '+W+' '+H+'" height="'+H+'" role="img" aria-label="'+el.getAttribute("aria-label")+'">';
  s+='<defs><clipPath id="cp-'+el.id+'"><rect x="'+m.l+'" y="'+m.t+'" width="'+pw+'" height="'+ph+'"/></clipPath></defs>';
  var ticks=log?logTicks(lo,hi):[];
  if(!log){for(var v=0;v>=lo-1e-9;v-=0.2)ticks.push(Math.round(v*10)/10)}
  ticks.forEach(function(v){var yy=y(v).toFixed(1);s+='<line class="'+(v===0&&!log?"axis":"grid")+'" x1="'+m.l+'" x2="'+(W-m.r)+'" y1="'+yy+'" y2="'+yy+'"/><text x="'+(m.l-8)+'" y="'+yy+'" dy="0.32em" text-anchor="end">'+(log?fmtTick(v):fmtPct(v).replace(".0",""))+'</text>'});
  if(log)s+='<line class="axis" x1="'+m.l+'" x2="'+(W-m.r)+'" y1="'+(m.t+ph)+'" y2="'+(m.t+ph)+'"/>';
  var y0=new Date(t0).getUTCFullYear(),y1=new Date(t1).getUTCFullYear(),short=pw<480;
  for(var yr=y0;yr<=y1;yr++){var a=Math.max(t0,Date.UTC(yr,0,1)),b=Math.min(t1,Date.UTC(yr+1,0,1)),xm=m.l+((a+b)/2-t0)/(t1-t0)*pw,xa=m.l+(a-t0)/(t1-t0)*pw;
    if(yr>y0)s+='<line class="grid" x1="'+xa.toFixed(1)+'" x2="'+xa.toFixed(1)+'" y1="'+(m.t+ph)+'" y2="'+(m.t+ph+5)+'"/>';
    s+='<text x="'+xm.toFixed(1)+'" y="'+(H-8)+'" text-anchor="middle">'+(short?"’"+String(yr).slice(2):yr)+'</text>'}
  s+='<g clip-path="url(#cp-'+el.id+')">';
  if(log&&c.vis["C2 median"]){var p=d.eq["C2 p90"],q=d.eq["C2 p10"],path="";
    for(var i=0;i<t.length;i++)path+=(i?"L":"M")+x(i).toFixed(1)+","+y(p[i]).toFixed(1);
    for(var j=t.length-1;j>=0;j--)path+="L"+x(j).toFixed(1)+","+y(q[j]).toFixed(1);
    s+='<path d="'+path+'Z" style="fill:var(--s-c2);fill-opacity:.14;stroke:none"/>'}
  c.keys.slice().reverse().forEach(function(k){if(!c.vis[k])return;var vals=c.src[k],path="",pen=false;
    for(var i=0;i<t.length;i++){var v=vals[i];if(v==null||(log&&v<=0)){pen=false;continue}path+=(pen?"L":"M")+x(i).toFixed(1)+","+y(v).toFixed(1);pen=true}
    var se=SERIES[k];s+='<path class="ln" d="'+path+'" style="stroke:var('+se.color+')'+(se.dash?';stroke-dasharray:'+se.dash:'')+'"/>'});
  s+='</g><g class="hov"></g></svg>';
  var tip=el.querySelector(".tip");el.innerHTML=s;el.appendChild(tip||mk("div","tip"));el.querySelector(".tip").hidden=true;
  if(c.idx!=null)hover(c,c.idx);
}
function mk(tag,cls){var e=document.createElement(tag);e.className=cls;return e}
function hover(c,i){
  c.idx=i;var el=c.el,g=c.g,hv=el.querySelector(".hov"),tip=el.querySelector(".tip");if(!hv)return;
  if(i==null){hv.innerHTML="";tip.hidden=true;return}
  var xx=g.x(i),log=c.kind==="eq",rows=[],s='<line class="rule" x1="'+xx.toFixed(1)+'" x2="'+xx.toFixed(1)+'" y1="'+g.m.t+'" y2="'+(g.m.t+g.ph)+'"/>';
  c.keys.forEach(function(k){if(!c.vis[k])return;var v=c.src[k][i];if(v==null)return;rows.push([k,v]);
    var yy=g.y(v);if(yy>=g.m.t&&yy<=g.m.t+g.ph)s+='<circle cx="'+xx.toFixed(1)+'" cy="'+yy.toFixed(1)+'" r="4" style="fill:var('+SERIES[k].color+');stroke:var(--surface);stroke-width:2"/>'});
  hv.innerHTML=s;rows.sort(function(a,b){return b[1]-a[1]});
  var h="<b>"+fmtDate(c.d.t[i])+"</b>"+rows.map(function(r){return "<div>"+key(r[0],14)+SERIES[r[0]].label+'<span class="v">'+(log?fmtEq(r[1]):fmtPct(r[1]))+"</span></div>"}).join("");
  if(log&&c.vis["C2 median"])h+='<div style="color:var(--ink-2)">C2 10–90%<span class="v">'+fmtEq(c.d.eq["C2 p10"][i])+"–"+fmtEq(c.d.eq["C2 p90"][i])+"</span></div>";
  if(log&&c.vis.C1&&c.src.C1[i]>c.hi*1.1)h+='<div style="color:var(--ink-2)">C1 is above the chart</div>';
  tip.innerHTML=h;tip.hidden=false;
  var W=el.clientWidth,tw=tip.offsetWidth,left=xx+14;if(left+tw>W-4)left=xx-14-tw;if(left<4)left=Math.max(4,Math.min(W-tw-4,xx-tw/2));
  tip.style.left=left+"px";
}
document.querySelectorAll(".chart").forEach(setup);

var tabs={};document.querySelectorAll("nav[role=tablist] button").forEach(function(b){tabs[b.getAttribute("aria-controls")]=b});
function show(name){Object.keys(tabs).forEach(function(k){var on=k===name;tabs[k].setAttribute("aria-selected",on?"true":"false");tabs[k].tabIndex=on?0:-1;document.getElementById(k).hidden=!on});
  Object.keys(charts).forEach(function(id){if(!charts[id].el.closest("[hidden]"))draw(charts[id])});
  try{history.replaceState(null,"","#"+name)}catch(e){}}
Object.keys(tabs).forEach(function(k){tabs[k].addEventListener("click",function(){show(k)})});
var h=location.hash.slice(1);show(tabs[h]?h:Object.keys(tabs)[0]);

var root=document.documentElement,tk="prism-sim-theme";
function setTheme(mode){if(mode==="system")root.removeAttribute("data-theme");else root.setAttribute("data-theme",mode);
  ["light","system","dark"].forEach(function(m){document.getElementById("th-"+m).setAttribute("aria-pressed",m===mode?"true":"false")});
  try{localStorage.setItem(tk,mode)}catch(e){}}
["light","system","dark"].forEach(function(m){document.getElementById("th-"+m).addEventListener("click",function(){setTheme(m)})});
var saved=root.getAttribute("data-theme")||"system";try{saved=localStorage.getItem(tk)||saved}catch(e){}
setTheme(saved);
})();
"""

SERIES = {
    "P1": {"label": "P1 top 25, equal weight", "color": "--s-p1", "on": True},
    "P2": {"label": "P2", "color": "--s-p2", "dash": "6 4", "on": False},
    "P3": {"label": "P3 GA weights", "color": "--s-p3", "on": True},
    "P4": {"label": "P4", "color": "--s-p4", "dash": "6 4", "on": False},
    "B1": {"label": "B1 Bitcoin", "color": "--s-b1", "on": True},
    "B2": {"label": "B2", "color": "--s-b2", "dash": "6 4", "on": False},
    "B3": {"label": "B3 top 10 by market cap", "color": "--s-b3", "on": True},
    "B4": {"label": "B4", "color": "--s-b4", "dash": "6 4", "on": False},
    "C1": {"label": "C1 bottom 25", "color": "--s-c1", "on": True},
    "C2 median": {"label": "C2 random 25, median", "color": "--s-c2", "on": True},
}


def esc(x) -> str:
    return html.escape(str(x), quote=True)


def md_inline(s: str) -> str:
    s = esc(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    return re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)


def pct(x, d=1) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "n/a"
    return f"{x * 100:,.{d}f}%".replace("-", "−")


def pts(x) -> str:
    return f"{abs(x) * 100:.1f}"


def nice_date(s: str) -> str:
    d = date.fromisoformat(s)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def years_text(ys) -> str:
    return ", ".join(map(str, ys)) if ys else "none"


def load_run(root: Path, folder: str) -> dict:
    d = root / folder
    rd = lambda n: json.loads((d / n).read_text())
    yt = pd.read_csv(d / "year_table.csv")
    yt = yt[np.isclose(yt["cost"], COST)]
    eq = pd.read_csv(d / "equity_curves.csv", parse_dates=["date"]).set_index("date")
    out = {"bar": rd("bar.json"), "rank": rd("c2_rank.json"), "leaks": rd("leaks.json"),
           "info": rd("run_info.json"), "jumps": rd("price_jumps.json"), "yt": yt, "eq": eq}
    out["bad"] = rd("bad_prices.json") if (d / "bad_prices.json").exists() else None
    c2 = sorted(p for p in yt["portfolio"].unique() if p.startswith("C2_"))
    out["summ"] = summary_rows(yt, c2)
    return out


def chart_data(eq: pd.DataFrame) -> dict:
    """Weekly points for the equity chart; the weekly minimum for drawdown so troughs survive."""
    grp = np.arange(len(eq)) // 7
    first = eq.groupby(grp).head(1)
    sig = lambda v: None if pd.isna(v) else float(f"{v:.4g}")
    eqd = {k: [sig(v) for v in first[k]] for k in EQ_KEYS + BAND}
    dd = (eq[DD_KEYS] / eq[DD_KEYS].cummax() - 1).groupby(grp).min()
    ddd = {k: [None if pd.isna(v) else round(float(v), 4) for v in dd[k]] for k in DD_KEYS}
    return {"dates": [t.date().isoformat() for t in first.index], "eq": eqd, "dd": ddd}


def year_dd(r: dict, name: str, year) -> float:
    yt = r["yt"]
    row = yt[(yt["portfolio"] == name) & (yt["year"].astype(str) == str(year))]
    return float(row["max_dd"].iloc[0])


def bar_rows(r: dict) -> list[dict]:
    b = r["bar"]
    det = b["test1"]["detail"]
    years = sorted(det, key=int)
    n = len(years)
    t1, t2, t3 = b["test1"], b["test2"], b["test3"]

    def t1_gap(y):
        x = det[y]
        gaps = {"max drawdown vs B3": x["P1_max_dd"] - x["B3_max_dd"],
                "max drawdown vs C2 median": x["P1_max_dd"] - x["C2_median_max_dd"],
                "vol vs B3": x["B3_vol"] - x["P1_vol"], "vol vs C2 median": x["C2_median_vol"] - x["P1_vol"]}
        k = min(gaps, key=gaps.get)
        return gaps[k], k

    def spare(k):
        s = k - 6
        return f"{s} year{'s' if s != 1 else ''} to spare" if s >= 0 else f"{-s} short"

    m1 = ""
    if t1["years_passed"]:
        y = min(map(str, t1["years_passed"]), key=lambda y: t1_gap(y)[0])
        g, what = t1_gap(y)
        m1 = f"{spare(t1['n_years'])}. Closest pass {y}: {what.split(' vs ')[0]} {pts(g)} points better than {what.split(' vs ')[1]}."
    m3 = ""
    if t3["years_passed"]:
        gaps = {str(y): det[str(y)]["P1_max_dd"] - year_dd(r, "C1", y) for y in t3["years_passed"]}
        y = min(gaps, key=gaps.get)
        m3 = (f"{spare(t3['n_years'])}. Closest pass {y}, by {pts(gaps[y])} points. "
              f"Whole period: {pct(t3['C1_max_dd'])} vs {pct(t3['P1_max_dd'])}, {pts(t3['P1_max_dd'] - t3['C1_max_dd'])} points.")
    return [
        {"test": "1. P1 safer than B3 and the C2 median (drawdown and vol), need 6 of 9 years",
         "years": f"{t1['n_years']} of {n}", "pass": t1["pass"], "margin": m1,
         "fail": years_text([int(y) for y in years if int(y) not in t1["years_passed"]])},
        {"test": "2. P1 whole-period Sharpe at least B3's", "years": "whole period", "pass": t2["pass"],
         "margin": f"{t2['P1_sharpe']:.2f} vs {t2['B3_sharpe']:.2f}, {t2['P1_sharpe'] - t2['B3_sharpe']:+.2f}",
         "fail": "none" if t2["pass"] else "whole period"},
        {"test": "3. C1 drawdown worse than P1, need 6 of 9 years and the whole period",
         "years": f"{t3['n_years']} of {n}", "pass": t3["pass"], "margin": m3,
         "fail": years_text([int(y) for y in years if int(y) not in t3["years_passed"]])},
    ]


def lead(r: dict) -> tuple[str, str, list[str]]:
    """The opening sentence (plain, quiet half) and three reasons, worded from run 2's numbers."""
    b, s = r["bar"], r["summ"]
    p1, b1, c2 = s.loc["P1"], s.loc["B1"], s.loc["C2 median"]
    det = b["test1"]["detail"]
    n = len(det)
    t1n, t3n = b["test1"]["n_years"], b["test3"]["n_years"]
    rk = r["rank"]["rank"]["all"]
    sharpe_beat, dd_beat, vol_beat = rk["sharpe"], rk["max_dd"], rk["vol"]
    btc_safer = b1["max_dd"] > p1["max_dd"] and b1["vol"] < p1["vol"]
    just = t1n == 6 and t3n == 6
    safer_than_random = dd_beat >= 0.95 and vol_beat >= 0.95
    # Sharpe vs the random median, by P1's percentile among the 200 runs: 40-60% reads as "about the same".
    sharpe_word = ("about the same as" if 0.4 <= sharpe_beat <= 0.6
                   else "better than" if sharpe_beat > 0.6 else "worse than")
    q = "Does the Prism Score make sense?"
    if b["verdict"] == "yes" and just and btc_safer:
        plain, quiet = f"{q} Yes, as a safety grade,", "but only just."
        if safer_than_random:
            quiet += f" It cuts drawdowns and swings, but its risk-adjusted return (Sharpe) is {sharpe_word} random picks."
        else:
            quiet += f" Its risk-adjusted return (Sharpe) is {sharpe_word} random picks."
    elif b["verdict"] == "yes":
        plain, quiet = f"{q} Yes,", f"it passes {b['passes']} of 3 tests."
    else:
        plain, quiet = f"{q} {b['verdict'].capitalize()}:", f"it passes {b['passes']} of 3 tests."

    m = bar_rows(r)
    reasons = [
        f"P1 was safer than B3 and the random 25 in {t1n} of {n} years, and 6 is the minimum to pass. "
        f"{m[0]['margin'].split('. ', 1)[1] if '. ' in m[0]['margin'] else ''}".strip(),
        f"Its Sharpe is {p1['sharpe']:.2f} against {c2['sharpe']:.2f} for the random median: "
        f"P1 beats {sharpe_beat * 100:.1f}% of the 200 random runs (n = 200). "
        f"Over the whole period its max drawdown beats {dd_beat * 100:.1f}% of them and its vol beats {vol_beat * 100:.1f}%.",
        f"Bitcoin alone (B1) was safer: max drawdown {pct(b1['max_dd'])} vs {pct(p1['max_dd'])}, "
        f"vol {pct(b1['vol'])} vs {pct(p1['vol'])}, Sharpe {b1['sharpe']:.2f} vs {p1['sharpe']:.2f}."
        if btc_safer else
        f"Bitcoin alone (B1): max drawdown {pct(b1['max_dd'])} vs {pct(p1['max_dd'])} for P1.",
    ]
    return plain, quiet, reasons


def table(head: list[str], rows: list[list[str]], num_cols=()) -> str:
    th = "".join(f'<th{" class=n" if i in num_cols else ""}>{h}</th>' for i, h in enumerate(head))
    body = "".join("<tr>" + "".join(c if c.startswith("<td") else f'<td{" class=n" if i in num_cols else ""}>{c}</td>'
                                    for i, c in enumerate(row)) + "</tr>" for row in rows)
    return f'<div class="tw"><table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def dot(ok: bool, yes="Pass", no="Fail") -> str:
    return f'<span style="white-space:nowrap"><span class="dot d-{"keep" if ok else "drop"}"></span>{yes if ok else no}</span>'


def tab_label(label: str) -> str:
    """'Run 2 (fixed rules)' keeps only 'Run 2' on phones so all four tabs fit."""
    if " (fixed" in label:
        a, b = label.split(" (", 1)
        return f'{esc(a)}<span class="wide-only"> ({esc(b)}</span>'
    return esc(label)


def section(label: str, body: str) -> str:
    return f"<div><h2>{esc(label)}</h2>{body}</div>"


def chart_block(cid, run, kind, label, caption, note) -> str:
    return (f'<div class="chart-block"><p class="cap">{caption}</p><div class="legend" data-for="{cid}"></div>'
            f'<div class="chart dash" id="{cid}" data-run="{run}" data-kind="{kind}" tabindex="0" '
            f'aria-label="{esc(label)}"><div class="tip" hidden></div></div><p class="note">{note}</p></div>')


def run_panel(rid: str, tab: str, desc: str, r: dict, first: bool) -> str:
    b, info, s = r["bar"], r["info"], r["summ"]
    span = f"{nice_date(info['first_day'])} to {nice_date(info['last_day'])}"
    when = (f'<div class="when"><span><b>Period</b> {span} (2026 partial)</span>'
            f'<span><b>Rebalance</b> every 7 days, {info["rebalance_days"]} days</span>'
            f'<span><b>Cost</b> {COST * 100:.1f}% of turnover</span><span><b>Random runs</b> n = {info["c2_runs"]}</span></div>')
    if first:
        plain, quiet, reasons = lead(r)
        top = (f'<div class="prose"><p class="lead">{esc(plain)} <em>{esc(quiet)}</em></p>'
               f'<ul class="reasons">{"".join(f"<li>{esc(x)}</li>" for x in reasons)}</ul>'
               f'<p class="deck">{esc(desc)}</p>{when}</div>')
    else:
        top = (f'<div class="prose"><p class="lead">{esc(tab)}: {esc(b["verdict"])}, '
               f'<em>{b["passes"]} of 3 tests pass.</em></p><p class="deck">{esc(desc)}</p>{when}</div>')

    heads = ["Test", "Years passed", "Result", "Margin", "Failing years"]
    bt = table(heads, [[f'<td data-l="{h}">{c}</td>' for h, c in zip(
        heads, [esc(x["test"]), x["years"], dot(x["pass"]), esc(x["margin"]), x["fail"]])] for x in bar_rows(r)])
    bt = bt.replace("<table>", '<table class="stack">', 1)

    c1 = s.loc["C1"]
    jumps = r["jumps"]["C1"]
    eq_note = (f"C1 runs off the top of the chart: its CAGR of {pct(c1['cagr'])} comes from one-day price jumps "
               f"(C1 held {jumps['n']} coin-days with a gain above +900%) and means nothing. Its drawdowns are the part that counts. "
               "Click a legend entry to show or hide a line; B2, B4, P2 and P4 start hidden. "
               "Points are weekly. 2026 is partial, to 1 Dec.")
    eq_chart = chart_block(f"eq-{rid}", rid, "eq", f"Equity curves, {tab}, log scale",
                           "Value of 100 put in on 1 Jan 2018, with cost, log scale", esc(eq_note))
    dd_chart = chart_block(f"dd-{rid}", rid, "dd", f"Drawdown, {tab}",
                           "Drawdown from the previous high, with cost",
                           esc("Weekly lowest point. The C2 line is the drawdown of the median curve of 200 random runs, "
                               "not the median of 200 drawdowns."))

    n_days = len(r["eq"])
    rows = []
    for name, x in s.iterrows():
        rows.append([esc(name), pct(x["cagr"]), pct(x["vol"]), f"{x['sharpe']:.2f}", pct(x["max_dd"]),
                     pct(x["worst_week"]), f"{x['turnover'] / ((pd.Timestamp(info['last_day']) - pd.Timestamp('2018-01-01')).days / 365):.1f}"])
    whole = table(["Portfolio", "CAGR", "Vol", "Sharpe", "Max drawdown", "Worst week", "Turnover / yr"], rows, (1, 2, 3, 4, 5, 6))
    whole += (f'<p class="note" style="margin-top:12px">Daily returns, n = {n_days:,} days. C2 median is the median of '
              f'{info["c2_runs"]} random-25 runs, metric by metric. C1\'s CAGR and Sharpe come from price jumps.</p>')

    det = b["test1"]["detail"]
    yrows = []
    for y in sorted(det, key=int):
        x = det[y]
        yl = f"{y} (partial)" if y == "2026" else y
        yrows.append([yl, pct(x["P1_max_dd"]), pct(x["B3_max_dd"]), pct(x["C2_median_max_dd"]),
                      pct(x["P1_vol"]), pct(x["B3_vol"]), pct(x["C2_median_vol"]), dot(x["pass"], "Yes", "No")])
    ytab = table(["Year", "P1 max DD", "B3 max DD", "C2 med max DD", "P1 vol", "B3 vol", "C2 med vol", "Test 1"],
                 yrows, (1, 2, 3, 4, 5, 6))

    lk = r["leaks"]
    lrows = [["Known leaks (stock, pre-IPO and gold tokens)", pct(lk["P1"]["known_leaks_share"], 2), pct(lk["P3"]["known_leaks_share"], 2)]]
    for c in sorted(set(lk["P1"]["known_leaks_per_coin"]) | set(lk["P3"]["known_leaks_per_coin"])):
        lrows.append([f'<td class="sub">{esc(c)}</td>', pct(lk["P1"]["known_leaks_per_coin"].get(c, 0.0), 2),
                      pct(lk["P3"]["known_leaks_per_coin"].get(c, 0.0), 2)])
    lrows.append(["Suspect calm coins (kept, see Comparison)", pct(lk["P1"]["suspect_calm_share"], 2), pct(lk["P3"]["suspect_calm_share"], 2)])
    for c in lk["P1"]["suspect_calm_per_coin"]:
        lrows.append([f'<td class="sub">{esc(c)}</td>', pct(lk["P1"]["suspect_calm_per_coin"][c], 2),
                      pct(lk["P3"]["suspect_calm_per_coin"].get(c, 0.0), 2)])
    leaks = table(["Coins", "P1 share", "P3 share"], lrows, (1, 2))
    leaks += '<p class="note" style="margin-top:12px">Share of weight-days: the schedule weight times the days held, summed over all weeks.</p>'

    parts = [top, section("The three bar tests (with cost)", bt), section("Equity curves", eq_chart),
             section("Drawdown: P1, B3 and the C2 median", dd_chart),
             section("Whole period, with cost, all portfolios", whole),
             section("Year by year: P1, B3 and the C2 median", ytab), section("Leaks", leaks)]
    if info.get("no_grade_weeks") is not None:
        ng = info["no_grade_weeks"]
        days = " and ".join(nice_date(w["date"]) for w in ng)
        held = sorted({k for w in ng for k, v in w["held"].items() if not v["rebalanced"]}, key=lambda k: list(SERIES).index(k))
        hd = sorted({v["held_days"] for w in ng for v in w["held"].values() if not v["rebalanced"]})
        hold = " and ".join(map(str, hd))
        txt = (f"{len(ng)} of {info['rebalance_days']} rebalance days had no grades at all: {days}. "
               f"On those days {', '.join(held[:-1])} and {held[-1]} skipped the rebalance and kept the previous week's weights for {hold} days. "
               "B1, B2 and P4 do not depend on weekly grades."
               + (" Run 1's own files do not record this; the dates come from run 1b, which uses the same panel and grades."
                  if r.get("ng_borrowed") else "")) if ng else "Every rebalance day had grades."
        parts.append(section("Weeks with no grades", f'<p class="note">{esc(txt)}</p>'))
    hidden = "" if first else " hidden"
    return f'<section id="{rid}" class="panel" role="tabpanel" aria-labelledby="t-{rid}"{hidden}>{"".join(parts)}</section>'


def md_section(text: str, heading: str) -> str:
    m = re.search(rf"^## {re.escape(heading)}.*?$(.*?)(?=^## |\Z)", text, re.S | re.M)
    if not m:
        raise ValueError(f"section not found: {heading}")
    return m.group(1)


def md_table(block: str) -> str:
    lines = [ln.strip() for ln in block.splitlines() if ln.strip().startswith("|")]
    cells = [[c.strip() for c in ln.strip("|").split("|")] for ln in lines]
    head, body = cells[0], [c for c in cells[2:]]
    th = "".join(f"<th>{md_inline(h)}</th>" for h in head)
    rows = "".join("<tr>" + "".join(f"<td>{md_inline(c)}</td>" for c in row) + "</tr>" for row in body)
    return f'<div class="tw"><table><thead><tr>{th}</tr></thead><tbody>{rows}</tbody></table></div>'


def comparison_panel(root: Path, runs: dict) -> str:
    comp = (root / "comparison.md").read_text()
    sus = (root / "suspect-coins.md").read_text()
    verdicts = {runs[k]["bar"]["verdict"] for k in runs}
    same = len(verdicts) == 1
    top = ('<div class="prose"><p class="lead">'
           + (f"All three runs say {verdicts.pop()}. <em>Neither the leak fix nor the bad-price filter moved the verdict.</em>"
              if same else "The runs disagree. <em>See the table below.</em>")
           + '</p><p class="deck">Run 1 is today\'s rules with raw prices, run 1b the same grades with clean prices, '
             "and run 2 the fixed rules with clean prices. Run 2 is the one to rely on.</p></div>")

    three = md_table(md_section(comp, "Verdict and bar tests"))
    excl_block = md_section(comp, "Coins newly excluded")
    excl = md_table(excl_block)
    first_para = next(p for p in excl_block.strip().split("\n\n") if not p.startswith("|"))
    excl = f'<p class="note" style="margin-bottom:14px">{md_inline(first_para.split(". The other")[0])}.</p>' + excl

    findings = md_section(sus, "Findings")
    items = re.findall(r"^- \*\*(.+?)\*\*\s*(.*)$", findings, re.M)
    calm = runs["run2"]["leaks"]["P1"]["suspect_calm_per_coin"]
    sus_html = ('<p class="note" style="margin-bottom:14px">Four coins look calm enough to be pegs or deposit tokens. '
                f"None has evidence of a peg, a yield token or a stale price, so all stay graded. In run 2 they are "
                f"{pct(runs['run2']['leaks']['P1']['suspect_calm_share'], 2)} of P1 ("
                + ", ".join(f"{esc(k)} {pct(v, 2)}" for k, v in calm.items()) + ").</p>"
                + '<ol class="steps">' + "".join(
                    f'<li><span class="dot d-{"fix" if "note" in head.lower() else "keep"}"></span>'
                    f"<div><b>{esc(head)}</b><span>{md_inline(body)}</span></div></li>" for head, body in items) + "</ol>")

    bad = runs["run2"]["bad"]
    top_coins = sorted(bad["per_coin"].items(), key=lambda kv: -(kv[1]["spikes"] + kv[1]["dips"]))[:8]
    j1, j2 = runs["run1"]["jumps"]["C1"]["n"], runs["run2"]["jumps"]["C1"]["n"]
    spike = (f'<p class="note" style="margin-bottom:14px">A close more than 10 times the last good close that falls back '
             f"below 2 times within 7 days is a spike; a close below a tenth that returns above half within 7 days is a dip. "
             f"Both are replaced by the last good close in the simulation only (a 0% day; the coin stays buyable, so the filter never changes a pick or a weight); the Prism grades are unchanged. Run 2 found "
             f"<b>{bad['n_spikes']} spikes and {bad['n_dips']} dips on {bad['n_coins']} coins</b> (the same in run 1b). "
             f"C1 held {j1} coin-days with a gain above +900% in run 1 and {j2} in run 2.</p>"
             + table(["Coin", "Spikes", "Dips"], [[esc(c), str(v["spikes"]), str(v["dips"])] for c, v in top_coins], (1, 2)))

    fu = '<ol class="steps">' + "".join(
        f'<li><span class="dot d-{st}"></span><div><b>{esc(t)}</b><span>{esc(d)}</span></div></li>' for st, t, d in FOLLOW_UPS) + "</ol>"

    parts = [top, section("Three runs side by side", three), section("Coins newly excluded by the fixed rules", excl),
             section("Suspect calm coins", sus_html), section("Bad-price filter", spike), section("Open follow-ups", fu)]
    return f'<section id="comparison" class="panel" role="tabpanel" aria-labelledby="t-comparison" hidden>{"".join(parts)}</section>'


def render(root: Path = OUT_ROOT) -> str:
    runs = {rid: load_run(root, folder) for rid, _, folder, _ in RUNS}
    data = {rid: chart_data(runs[rid]["eq"]) for rid in runs}
    tabs = [(rid, label) for rid, label, _, _ in RUNS] + [("comparison", "Comparison")]
    nav = "".join(f'<button id="t-{rid}" role="tab" aria-selected="{"true" if i == 0 else "false"}" '
                  f'aria-controls="{rid}">{tab_label(label)}</button>' for i, (rid, label) in enumerate(tabs))
    if "no_grade_weeks" not in runs["run1"]["info"]:
        runs["run1"]["info"] = {**runs["run1"]["info"], "no_grade_weeks": runs["run1b"]["info"]["no_grade_weeks"]}
        runs["run1"]["ng_borrowed"] = True
    panels = "".join(run_panel(rid, label, desc, runs[rid], i == 0) for i, (rid, label, _, desc) in enumerate(RUNS))
    panels += comparison_panel(root, runs)
    script = (SCRIPT.replace("__DATA__", json.dumps(data, separators=(",", ":")))
              .replace("__SERIES__", json.dumps(SERIES, separators=(",", ":")))
              .replace("__EQ__", json.dumps(EQ_KEYS)).replace("__DD__", json.dumps(DD_KEYS)))
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="robots" content="noindex">
<title>Prism portfolio backtest</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400;500;600&display=swap">
<style>{TOKENS}</style>
</head>
<body>
<header class="bar"><div class="in">
<h1>Prism portfolio backtest</h1>
<nav role="tablist" aria-label="Runs">{nav}</nav>
<div class="right"><div class="theme" role="group" aria-label="Theme">
<button id="th-light" aria-pressed="false">Light</button><button id="th-system" aria-pressed="true">Auto</button><button id="th-dark" aria-pressed="false">Dark</button>
</div></div>
</div></header>
<main>{panels}</main>
<script>{script}</script>
</body>
</html>
"""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--root", type=Path, default=OUT_ROOT)
    args = ap.parse_args(argv)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(args.root))
    print(args.out)


if __name__ == "__main__":
    main()
