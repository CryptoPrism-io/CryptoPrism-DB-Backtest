"""Local verdict page for the trading-signals research, built from the committed reports.

python -m signals.page [--out ~/cryptoprism-signals/index.html] [--rebuild] [--workers N]

The tables come from reports/signals/research. The two charts need daily curves that the reports
do not hold, so they are rebuilt once from the sealed load (walk-forward book, Bitcoin and the 200
random books) and cached in data/signals/page/. The rebuilt book must match the committed yearly
Sharpes, or the page is not written. Nothing here reads past the seal: the forward sample stays
sealed for v2.
"""
import argparse
import json
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd

from portfolio.metrics import metrics
from portfolio.page import TOKENS as BASE_TOKENS
from portfolio.page import dot, esc, md_inline, md_section, nice_date, pct, section, table, years_text
from signals.data import SEAL_DATE

REPORTS = Path("reports/signals/research")
SERIES_CACHE = Path("data/signals/page/series.parquet")
DEFAULT_OUT = Path.home() / "cryptoprism-signals" / "index.html"
TEST_START = "2018-01-01"
SERIES_COLS = ["book", "btc", "rand_p10", "rand_p50", "rand_p90"]
ENTRY_NAMES = {"B": "Breakout", "P": "Trend pullback", "S": "Relative strength", "R": "Reversal",
               "ALL": "All four, ranked"}
SOURCE_NAMES = {"frozen": "Frozen config, 2014–2025", "picks": "Yearly picks, own year, 2018–2025"}

# Series colours checked with the dataviz validate_palette.py on --surface, both modes, all pairs.
TOKENS = BASE_TOKENS + """
:root{--s-book:#3457c2;--s-btc:#c0631c;--s-rand:#00917a}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--s-book:#7f97f5;--s-btc:#d27a32;--s-rand:#1fa88e}}
:root[data-theme="dark"]{--s-book:#7f97f5;--s-btc:#d27a32;--s-rand:#1fa88e}
ol.steps b.lbl{display:inline;color:var(--ink)}
ol.steps .rules li{display:list-item;padding:0;border:0}
.rules{margin:10px 0 0;padding-left:18px;display:flex;flex-direction:column;gap:4px;color:var(--ink-2);font-size:14.5px}
@media (max-width:620px){table.stack td.n{text-align:left;white-space:normal}}
td code{white-space:nowrap}
@media (max-width:480px){th:has(.wide-only){display:none}}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:40px}
@media (max-width:760px){.pair{grid-template-columns:1fr;gap:56px}}
.pair h3{font-size:14.5px;font-weight:500;margin-bottom:10px}
"""

SERIES = {
    "book": {"label": "Walk-forward book", "color": "--s-book"},
    "rand": {"label": "Random coins, median of 200", "color": "--s-rand"},
    "btc": {"label": "Bitcoin buy and hold", "color": "--s-btc"},
}
EQ_KEYS = ["book", "rand", "btc"]
DD_KEYS = ["book", "btc"]

SCRIPT = r"""
(function(){
var DATA=__DATA__, SERIES=__SERIES__, KEYS={eq:__EQ__,dd:__DD__};
var MON=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
var NS="http://www.w3.org/2000/svg";
DATA.t=DATA.dates.map(function(s){return Date.parse(s+"T00:00:00Z")});

function fmtDate(ms){var d=new Date(ms);return d.getUTCDate()+" "+MON[d.getUTCMonth()]+" "+d.getUTCFullYear()}
function fmtEq(v){return v==null?"n/a":v.toLocaleString("en-US",{maximumFractionDigits:v<10?2:v<100?1:0})}
function fmtTick(v){return v>=1e3?v.toLocaleString("en-US"):String(+v.toPrecision(2))}
function fmtPct(v){return v==null?"n/a":(v*100).toFixed(1).replace("-","−")+"%"}
function key(k,w){var s=SERIES[k];return '<svg width="'+(w||18)+'" height="8" aria-hidden="true"><line x1="1" y1="4" x2="'+((w||18)-1)+'" y2="4" style="stroke:var('+s.color+');stroke-width:2;stroke-linecap:round"/></svg>'}

function setup(el){
  var kind=el.dataset.kind,keys=KEYS[kind],vis={},src=kind==="eq"?DATA.eq:DATA.dd;
  keys.forEach(function(k){vis[k]=true});
  var lo=Infinity,hi=-Infinity,dom=kind==="eq"?keys.concat(["p10","p90"]):keys;
  dom.forEach(function(k){src[k].forEach(function(v){if(v!=null&&(kind==="dd"||v>0)){lo=Math.min(lo,v);hi=Math.max(hi,v)}})});
  if(kind==="dd"){hi=0;lo=Math.floor(lo*10)/10}
  var c={el:el,kind:kind,src:src,keys:keys,vis:vis,lo:lo,hi:hi,idx:null,w:0};
  var lg=document.querySelector('.legend[data-for="'+el.id+'"]');
  lg.innerHTML=keys.map(function(k){return '<button type="button" data-k="'+k+'" aria-pressed="true">'+key(k)+SERIES[k].label+'</button>'}).join("")
    +(kind==="eq"?'<span class="cap" style="display:inline-flex;align-items:center;gap:7px;font-size:13px"><svg width="14" height="10" aria-hidden="true"><rect width="14" height="10" rx="2" style="fill:var(--s-rand);fill-opacity:.22"/></svg>Random books, 10th to 90th percentile</span>':"");
  lg.addEventListener("click",function(e){var b=e.target.closest("button");if(!b)return;var k=b.dataset.k;vis[k]=!vis[k];b.setAttribute("aria-pressed",vis[k]);draw(c,true)});
  el.addEventListener("pointermove",function(e){if(!c.g)return;var r=el.getBoundingClientRect();hover(c,nearest(c,e.clientX-r.left))});
  el.addEventListener("pointerleave",function(){hover(c,null)});
  el.addEventListener("blur",function(){hover(c,null)});
  el.addEventListener("keydown",function(e){var n=DATA.t.length-1,i=c.idx==null?n:c.idx;
    if(e.key==="ArrowLeft")i=Math.max(0,i-1);else if(e.key==="ArrowRight")i=Math.min(n,i+1);else if(e.key==="Home")i=0;else if(e.key==="End")i=n;else return;
    e.preventDefault();hover(c,i)});
  if(window.ResizeObserver)new ResizeObserver(function(){draw(c)}).observe(el);
  draw(c);
}
function nearest(c,px){var g=c.g,t=DATA.t,tv=g.t0+(px-g.m.l)/g.pw*(g.t1-g.t0),a=0,b=t.length-1;
  while(b-a>1){var m=(a+b)>>1;if(t[m]<tv)a=m;else b=m}return Math.abs(t[a]-tv)<Math.abs(t[b]-tv)?a:b}
function logTicks(lo,hi){var out=[],steps=[[1,2,5],[1,3],[1]];
  for(var s=0;s<steps.length;s++){out=[];for(var e=Math.floor(Math.log10(lo));e<=Math.ceil(Math.log10(hi));e++)steps[s].forEach(function(m){var v=m*Math.pow(10,e);if(v>=lo&&v<=hi)out.push(v)});if(out.length<=7)return out}
  return out.filter(function(v,i){return i%2===0})}
function draw(c,force){
  var el=c.el,W=el.clientWidth;if(!W||(W===c.w&&!force))return;c.w=W;
  var H=W<560?250:340,m={l:W<560?44:52,r:14,t:12,b:28},pw=W-m.l-m.r,ph=H-m.t-m.b,t=DATA.t,t0=t[0],t1=t[t.length-1];
  var log=c.kind==="eq",lo=c.lo,hi=c.hi;
  if(log){lo=lo*0.9;hi=hi*1.1}
  var L0=log?Math.log(lo):lo,L1=log?Math.log(hi):hi;
  function x(i){return m.l+(t[i]-t0)/(t1-t0)*pw}
  function y(v){var u=log?Math.log(v):v;return m.t+(1-(u-L0)/(L1-L0))*ph}
  c.g={m:m,pw:pw,ph:ph,t0:t0,t1:t1,x:x,y:y};
  var s='<svg xmlns="'+NS+'" viewBox="0 0 '+W+' '+H+'" height="'+H+'" role="img" aria-label="'+el.getAttribute("aria-label")+'">';
  s+='<defs><clipPath id="cp-'+el.id+'"><rect x="'+m.l+'" y="'+m.t+'" width="'+pw+'" height="'+ph+'"/></clipPath></defs>';
  var ticks=log?logTicks(lo,hi):[];
  if(!log){var step=lo<-0.5?0.2:0.1;for(var v=0;v>=lo-1e-9;v-=step)ticks.push(Math.round(v*10)/10)}
  ticks.forEach(function(v){var yy=y(v).toFixed(1);s+='<line class="'+(v===0&&!log?"axis":"grid")+'" x1="'+m.l+'" x2="'+(W-m.r)+'" y1="'+yy+'" y2="'+yy+'"/><text x="'+(m.l-8)+'" y="'+yy+'" dy="0.32em" text-anchor="end">'+(log?fmtTick(v):fmtPct(v).replace(".0",""))+'</text>'});
  if(log)s+='<line class="axis" x1="'+m.l+'" x2="'+(W-m.r)+'" y1="'+(m.t+ph)+'" y2="'+(m.t+ph)+'"/>';
  var y0=new Date(t0).getUTCFullYear(),y1=new Date(t1).getUTCFullYear(),short=pw<480;
  for(var yr=y0;yr<=y1;yr++){var a=Math.max(t0,Date.UTC(yr,0,1)),b=Math.min(t1,Date.UTC(yr+1,0,1)),xm=m.l+((a+b)/2-t0)/(t1-t0)*pw,xa=m.l+(a-t0)/(t1-t0)*pw;
    if(yr>y0)s+='<line class="grid" x1="'+xa.toFixed(1)+'" x2="'+xa.toFixed(1)+'" y1="'+(m.t+ph)+'" y2="'+(m.t+ph+5)+'"/>';
    s+='<text x="'+xm.toFixed(1)+'" y="'+(H-8)+'" text-anchor="middle">'+(short?"’"+String(yr).slice(2):yr)+'</text>'}
  s+='<g clip-path="url(#cp-'+el.id+')">';
  if(log&&c.vis.rand){var p=DATA.eq.p90,q=DATA.eq.p10,path="";
    for(var i=0;i<t.length;i++)path+=(i?"L":"M")+x(i).toFixed(1)+","+y(p[i]).toFixed(1);
    for(var j=t.length-1;j>=0;j--)path+="L"+x(j).toFixed(1)+","+y(q[j]).toFixed(1);
    s+='<path d="'+path+'Z" style="fill:var(--s-rand);fill-opacity:.14;stroke:none"/>'}
  c.keys.slice().reverse().forEach(function(k){if(!c.vis[k])return;var vals=c.src[k],path="",pen=false;
    for(var i=0;i<t.length;i++){var v=vals[i];if(v==null||(log&&v<=0)){pen=false;continue}path+=(pen?"L":"M")+x(i).toFixed(1)+","+y(v).toFixed(1);pen=true}
    s+='<path class="ln" d="'+path+'" style="stroke:var('+SERIES[k].color+')"/>'});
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
  var h="<b>"+fmtDate(DATA.t[i])+"</b>"+rows.map(function(r){return "<div>"+key(r[0],14)+SERIES[r[0]].label+'<span class="v">'+(log?fmtEq(r[1]):fmtPct(r[1]))+"</span></div>"}).join("");
  if(log&&c.vis.rand)h+='<div style="color:var(--ink-2)">Random 10th–90th<span class="v">'+fmtEq(DATA.eq.p10[i])+"–"+fmtEq(DATA.eq.p90[i])+"</span></div>";
  tip.innerHTML=h;tip.hidden=false;
  var W=el.clientWidth,tw=tip.offsetWidth,left=xx+14;if(left+tw>W-4)left=xx-14-tw;if(left<4)left=Math.max(4,Math.min(W-tw-4,xx-tw/2));
  tip.style.left=left+"px";
}
document.querySelectorAll(".chart").forEach(setup);

var root=document.documentElement,tk="prism-signals-theme";
function setTheme(mode){if(mode==="system")root.removeAttribute("data-theme");else root.setAttribute("data-theme",mode);
  ["light","system","dark"].forEach(function(m){document.getElementById("th-"+m).setAttribute("aria-pressed",m===mode?"true":"false")});
  try{localStorage.setItem(tk,mode)}catch(e){}}
["light","system","dark"].forEach(function(m){document.getElementById("th-"+m).addEventListener("click",function(){setTheme(m)})});
var saved="system";try{saved=localStorage.getItem(tk)||saved}catch(e){}
setTheme(saved);
})();
"""


# daily curves (rebuilt from the sealed load, cached) ---------------------------------------------

def build_series(workers: int = 1, seeds=range(200)) -> pd.DataFrame:
    """Walk-forward long-only book, Bitcoin and the random books' 10/50/90th percentile equity.

    Re-runs only the yearly picks in picks.json, then checks the rebuilt book and random medians
    against the committed year table so the charts can never drift from the tables.
    """
    from signals import research
    from signals.data import load
    from signals.features import features
    from signals.sim import simulate

    picks_raw = json.loads((REPORTS / "picks.json").read_text())["long_only"]
    cfgs = {c.name: c for c in research.all_configs()}
    picks = {int(y): cfgs[n] for y, n in picks_raw.items()}
    inp = load()
    feat = features(inp)
    runs = {(c.name, research.RANK_FUNDING): simulate(inp, feat, c, research.START, research.END,
                                                      funding=research.RANK_FUNDING)
            for c in {c.name: c for c in picks.values()}.values()}
    book = research.chain(picks, {n: r.equity for (n, _), r in runs.items()})
    randoms = research.controls(inp, feat, picks, runs, seeds, workers)
    btc = research.btc_equity(inp)

    yt = pd.read_csv(REPORTS / "year_table.csv").set_index("year")
    mine = research.yearly_sharpe(book)
    rand = [research.yearly_sharpe(r.equity) for r in randoms]
    for y in research.TEST_YEARS:
        med = np.nanmedian([r[y] for r in rand]) if any(not np.isnan(r[y]) for r in rand) else np.nan
        for got, want in ((mine[y], yt.at[y, "book_sharpe"]), (med, yt.at[y, "random_median_sharpe"])):
            if not (np.isnan(got) and np.isnan(want)) and not np.isclose(got, want, atol=1e-9):
                raise RuntimeError(f"rebuilt {y} Sharpe {got} does not match the committed {want}")

    eqs = pd.concat([r.equity["equity"] for r in randoms], axis=1)
    out = pd.DataFrame({"book": book["equity"], "btc": btc["equity"],
                        "rand_p10": eqs.quantile(0.10, axis=1), "rand_p50": eqs.median(axis=1),
                        "rand_p90": eqs.quantile(0.90, axis=1)})
    return checked(out)


def checked(series: pd.DataFrame) -> pd.DataFrame:
    s = series.loc[TEST_START:, SERIES_COLS]
    if s.index.max() > SEAL_DATE:
        raise ValueError("series runs past the seal")
    return s


def load_series(cache: Path = SERIES_CACHE, rebuild: bool = False, workers: int = 1) -> pd.DataFrame:
    if cache.exists() and not rebuild:
        return checked(pd.read_parquet(cache))
    s = build_series(workers)
    cache.parent.mkdir(parents=True, exist_ok=True)
    s.to_parquet(cache)
    return s


def chart_data(s: pd.DataFrame) -> dict:
    """Weekly points (plus the last day); the weekly minimum for drawdown so troughs survive."""
    grp = np.arange(len(s)) // 7
    first = s.groupby(grp).head(1)
    if first.index[-1] != s.index[-1]:
        first = pd.concat([first, s.iloc[[-1]]])
        grp[-1] = grp[-2] + 1
    sig = lambda v: None if pd.isna(v) else float(f"{v:.4g}")
    eq = {"book": first["book"], "rand": first["rand_p50"], "btc": first["btc"],
          "p10": first["rand_p10"], "p90": first["rand_p90"]}
    dd = (s[DD_KEYS] / s[DD_KEYS].cummax() - 1).groupby(grp).min()
    return {"dates": [t.date().isoformat() for t in first.index],
            "eq": {k: [sig(v) for v in col] for k, col in eq.items()},
            "dd": {k: [None if pd.isna(v) else round(float(v), 4) for v in dd[k]] for k in DD_KEYS}}


# reports -------------------------------------------------------------------------------------------

def load_reports(root: Path = REPORTS) -> dict:
    rd = lambda n: json.loads((root / n).read_text())
    return {"bar": rd("bar.json"), "checks": rd("checks.json"), "frozen": rd("frozen_rules.json"),
            "picks": rd("picks.json"), "yt": pd.read_csv(root / "year_table.csv"),
            "stats": pd.read_csv(root / "entry_stats.csv"), "grid": pd.read_csv(root / "grid.csv"),
            "verdict": (root / "verdict.md").read_text()}


def num(x, d=2) -> str:
    return "n/a" if x is None or pd.isna(x) else f"{x:.{d}f}".replace("-", "−")


def entries_rows(r: dict) -> dict:
    """The three entry-swap rows of checks.json by role, plus Bitcoin."""
    ent = r["checks"]["entries"]
    by = {"breakout": next(e for e in ent if e["label"].startswith("breakout")),
          "random": next(e for e in ent if e["label"].startswith("random")),
          "fill": next(e for e in ent if e["label"].startswith("fill"))}
    return by


def btc_cagr(verdict: str) -> float | None:
    m = re.search(r"^\| bitcoin buy-and-hold \| [^|]+ \| ([−\-\d.]+)% \|", verdict, re.M)
    return float(m.group(1).replace("−", "-")) / 100 if m else None


LABEL = "Lower risk than holding Bitcoin in our tests; coin picks not yet proven better than random."


def median_path(series: pd.DataFrame | None) -> tuple[float, float, float] | None:
    """Max drawdown and end value of the random books' day-by-day median path, and Bitcoin's end value."""
    if series is None:
        return None
    m = series["rand_p50"]
    return float((m / m.cummax() - 1).min()), float(m.iloc[-1]), float(series["btc"].iloc[-1])


def lead(r: dict, series: pd.DataFrame | None = None) -> tuple[str, str, list[str]]:
    b = r["bar"]
    t1, t2, t3 = b["test1"], b["test2"], b["test3"]
    n = len(t1["detail"])
    btc_s = t2["btc_sharpe"]
    rand_s = t1["whole_period_random_median_sharpe"]
    rand_u = b["uncapped_check"]["whole_period_random_median_sharpe"]
    if b["verdict"] == "yes":
        plain, quiet = "The breakout signals pass all three tests,", "timing and coin choice both."
    elif t2["pass"] and t3["pass"] and not t1["pass"]:
        plain, quiet = LABEL.split("; ")[0] + ";", LABEL.split("; ")[1]
    else:
        k = sum(t["pass"] for t in (t1, t2, t3))
        plain, quiet = "The breakout signals do not pass the bar:", f"{k} of 3 tests pass."
    ratio = t3["book_max_dd"] / t3["btc_max_dd"]
    mp = median_path(series)
    rand_tail = "" if mp is None else (
        f" The median path of the random books has a worst drawdown of {pct(mp[0])} and grows 100 to "
        f"{mp[1]:.0f}, where Bitcoin grows 100 to {mp[2]:.0f}.")
    reasons = [
        f"Out of sample (walk-forward, 2018 to 2025, with costs), the book's Sharpe is {num(t2['book_sharpe'])} "
        f"against Bitcoin's {num(btc_s)}, and its worst drawdown is {pct(t3['book_max_dd'])} against "
        f"{pct(t3['btc_max_dd'])}, {ratio * 100:.0f}% of Bitcoin's.",
        f"Random coins bought on the walk-forward book's breakout days have a median Sharpe of {num(rand_s)} "
        f"({num(rand_u)} without the slot cap). That is about Bitcoin's {num(btc_s)}, with a much smaller "
        f"drawdown.{rand_tail}",
        f"The coins it picks beat the random median in {t1['n_years']} of {n} years, and {t1['need']} are needed. "
        f"Over the whole period they add about {t2['book_sharpe'] - rand_s:.2f} Sharpe ({num(t2['book_sharpe'])} vs "
        f"{num(rand_s)}), but not year by year. So coin choice is not yet proven.",
    ]
    return plain, quiet, reasons


def ships(r: dict) -> str:
    f = r["frozen"]
    floor = "none" if f["risk_floor"] is None else f"{f['risk_floor']:g}"
    m = f["metrics_2014_2025"]
    t2, t3 = r["bar"]["test2"], r["bar"]["test3"]
    rules = [
        "Market mode: bull when Bitcoin closes above its 200-day average, bear otherwise. No new entries in bear mode.",
        "Entry: a breakout, a close above the 55-day high after a calm base, with the 5-day vs 50-day ratio of "
        "close × volume at least 1.5 (volume is already in USD, so this also rises with price).",
        f"Risk filter: Prism grade at least {floor}.",
        f"Stop: {f['k']:g} times the 14-day ATR below entry, trailed after a partial profit at 2R. "
        "Exit after 21 days without +1R, on a trend break, or when the mode turns bear.",
        "Size: 1% of the book at risk to the stop, at most 20% of the book in one coin, at most 10 positions.",
        "Long only. Shorts were tested and did not help.",
    ]
    items = [
        ("keep", "Entry window and watchlist",
         "Each day: the market mode, whether the entry window is open (a bull day with at least one eligible "
         "breakout), and when it is open, today's breakout coins with entry zone, stop, trail rule and size. "
         f"Label: <b class=lbl>{esc(LABEL)}</b> Out of sample the walk-forward book scores Sharpe "
         f"{num(t2['book_sharpe'])} with max drawdown {pct(t3['book_max_dd'])}, against Bitcoin's "
         f"{num(t2['btc_sharpe'])} and {pct(t3['btc_max_dd'])}.", ""),
        ("keep", f"Frozen rules <code>{esc(f['config'])}</code>",
         f"Chosen before any forward data, as the best of 180 by with-cost Sharpe over 2014–2025. That is in-sample, "
         f"since the window holds every test year: Sharpe {num(m['sharpe'])}, CAGR {pct(m['cagr'])}, max drawdown "
         f"{pct(m['max_dd'])}. In plain words:",
         '<ul class="rules">' + "".join(f"<li>{esc(x)}</li>" for x in rules) + "</ul>"),
        ("review", "The forward sample stays sealed",
         f"Data after {nice_date(SEAL_DATE.date().isoformat())} (Dec 2025 to Dec 2026) has not been read. "
         "It is kept for v2's coin-choice rules, so they get a clean test.", ""),
    ]
    return '<ol class="steps">' + "".join(
        f'<li><span class="dot d-{st}"></span><div><b>{t}</b><span>{d}</span>{extra}</div></li>'
        for st, t, d, extra in items) + "</ol>"


def bar_table(r: dict) -> str:
    b = r["bar"]
    t1, t2, t3 = b["test1"], b["test2"], b["test3"]
    years = sorted(int(y) for y in t1["detail"])
    rows = [
        (f"1. Beat the random median Sharpe in at least {t1['need']} of {len(years)} years",
         f"{t1['n_years']} of {len(years)}", t1["pass"],
         f"Whole period {num(t2['book_sharpe'])} vs {num(t1['whole_period_random_median_sharpe'])}",
         years_text([y for y in years if y not in t1["years_passed"]])),
        ("2. Whole-period Sharpe above Bitcoin's", "Whole period", t2["pass"],
         f"{num(t2['book_sharpe'])} vs {num(t2['btc_sharpe'])}", "none" if t2["pass"] else "whole period"),
        ("3. Whole-period max drawdown smaller than Bitcoin's", "Whole period", t3["pass"],
         f"{pct(t3['book_max_dd'])} vs {pct(t3['btc_max_dd'])}", "none" if t3["pass"] else "whole period"),
    ]
    heads = ["Test", "Years passed", "Result", "Book vs other", "Failing years"]
    out = table(heads, [[f'<td data-l="{h}">{c}</td>' for h, c in zip(heads, [esc(a), y, dot(ok), esc(mg), fy])]
                        for a, y, ok, mg, fy in rows])
    note = ("2022 counts as a fail: the long-only book sat in cash all year (bear mode), so it has no Sharpe. "
            f"Random medians come from {b['seeds']} random books that open a random eligible coin each time the real book opens a trade.")
    return out.replace("<table>", '<table class="stack">', 1) + f'<p class="note" style="margin-top:12px">{esc(note)}</p>'


def chart_block(cid, kind, label, caption, note) -> str:
    return (f'<div class="chart-block"><p class="cap">{caption}</p><div class="legend" data-for="{cid}"></div>'
            f'<div class="chart dash" id="{cid}" data-kind="{kind}" tabindex="0" '
            f'aria-label="{esc(label)}"><div class="tip" hidden></div></div><p class="note">{note}</p></div>')


def charts(series: pd.DataFrame | None) -> list[str]:
    if series is None:
        msg = '<p class="note">No daily curves cached. Run <code>python -m signals.page</code> to rebuild them.</p>'
        return [section("Equity: book, random coins and Bitcoin", msg), section("Drawdown: book and Bitcoin", msg)]
    first, last = (nice_date(d.date().isoformat()) for d in (series.index[0], series.index[-1]))
    eq = chart_block("eq", "eq", "Equity of the walk-forward book, the random books and Bitcoin, log scale",
                     f"Value of 100 put in on {first}, with costs, log scale",
                     esc(f"Points are weekly, to {last}. The random line is the day-by-day median of the 200 random "
                         "books' values, and the band holds the middle 80% of them. Click a legend entry to hide a line."))
    dd = chart_block("dd", "dd", "Drawdown of the walk-forward book and Bitcoin",
                     "Drawdown from the previous high, with costs",
                     esc("Weekly lowest point. The flat stretch in 2022 is the book in cash during bear mode."))
    return [section("Equity: book, random coins and Bitcoin", eq), section("Drawdown: book and Bitcoin", dd)]


def year_table(r: dict) -> str:
    rows = []
    heads = ["Year", "Pick", "Book Sharpe", "Random median", "Bitcoin Sharpe", "Beats random",
             "Book return", "Book max DD", "Bitcoin max DD"]
    for _, x in r["yt"].iterrows():
        y = int(x["year"])
        yl = f"{y} (to 30 Nov)" if y == 2025 else str(y)
        cash = pd.isna(x["book_sharpe"])
        cells = [yl, f"<code>{esc(x['pick'])}</code>", "n/a, in cash" if cash else num(x["book_sharpe"]),
                 num(x["random_median_sharpe"]), num(x["btc_sharpe"]), dot(bool(x["beats_random"]), "Yes", "No"),
                 pct(x["book_cagr"]), pct(x["book_max_dd"]), pct(x["btc_max_dd"])]
        rows.append([f'<td data-l="{h}"{" class=n" if i in (2, 3, 4, 6, 7, 8) else ""}>{c}</td>'
                     for i, (h, c) in enumerate(zip(heads, cells))])
    out = table(heads, rows, (2, 3, 4, 6, 7, 8)).replace("<table>", '<table class="stack">', 1)
    return out + ('<p class="note" style="margin-top:12px">Each year uses the config with the best with-cost Sharpe '
                  "on all earlier days, from 2014. Book return is that year's growth; 2025 runs to 30 Nov.</p>")


def entries_table(r: dict) -> str:
    e = entries_rows(r)
    b3 = r["bar"]["test3"]
    bc = btc_cagr(r["verdict"])
    beat = e["random"]["seed_sharpes"]
    share = np.mean([s < e["breakout"]["sharpe"] for s in beat])
    rows = [
        ["Breakout entries (the frozen rules)", num(e["breakout"]["sharpe"]), pct(e["breakout"]["max_dd"]),
         pct(e["breakout"]["cagr"]), f"{e['breakout']['trades_per_year']:.0f}"],
        [f"Random coins on breakout days (median of {len(beat)})", num(e["random"]["sharpe"]),
         pct(e["random"]["max_dd"]), pct(e["random"]["cagr"]), f"{e['random']['trades_per_year']:.0f}"],
        [f"Fill every free slot, no signal (median of {r['checks']['fill_seeds']})", num(e["fill"]["sharpe"]),
         pct(e["fill"]["max_dd"]), pct(e["fill"]["cagr"]), f"{e['fill']['trades_per_year']:.0f}"],
        ["Bitcoin buy and hold", num(e["breakout"]["btc_sharpe"]), pct(b3["btc_max_dd"]), pct(bc), "0"],
    ]
    heads = ["Entry", "Sharpe 2018–25", "Max drawdown", "CAGR", "Trades a year"]
    rows = [[f'<td data-l="{h}"{" class=n" if i else ""}>{c}</td>' for i, (h, c) in enumerate(zip(heads, row))] for row in rows]
    out = table(heads, rows, (1, 2, 3, 4)).replace("<table>", '<table class="stack">', 1)
    note = ("In-sample: the frozen config was chosen as the best of 180 over 2014–2025, which holds every test "
            "year, so these rows are not out-of-sample evidence. The out-of-sample version is the walk-forward random "
            f"median, {num(r['bar']['test1']['whole_period_random_median_sharpe'])}, in the bar above. "
            f"All rows keep the frozen config's exits, stops, sizing and Bitcoin mode; only the entry changes. "
            f"Breakout entries beat {share * 100:.0f}% of the {len(beat)} random books over the whole period, "
            f"but only {e['breakout']['test1_years']} of 8 single years. In this in-sample run the coin choice adds "
            f"about {e['breakout']['sharpe'] - e['random']['sharpe']:.1f} Sharpe over random coins on the same days. "
            "Part of the fill row's drop is cost: it trades about 9 times as often.")
    return out + f'<p class="note" style="margin-top:12px">{esc(note)}</p>'


def robustness_table(r: dict) -> str:
    res = r["checks"]["results"]
    heads = ["Check", "Book", "Sharpe", "Max DD", "Test 1", "Test 2", "Test 3", "Bar"]
    rows = []
    for x in res:
        t1 = (f'<span style="white-space:nowrap"><span class="dot d-{"keep" if x["test1"] else "drop"}"></span>'
              f'{x["test1_years"]} of {len(x["years"])}</span>')
        cells = [esc(x["label"][:1].upper() + x["label"][1:]), esc(x["book"]), num(x["sharpe"]), pct(x["max_dd"]), t1, dot(x["test2"]),
                 dot(x["test3"]), dot(x["all_pass"], "Yes", "No")]
        rows.append([f'<td data-l="{h}"{" class=n" if i in (2, 3) else ""}>{c}</td>' for i, (h, c) in enumerate(zip(heads, cells))])
    n = len(res)
    t3 = sum(x["test3"] for x in res)
    t1f = sum(not x["test1"] for x in res)
    passed = [f"{x['label']} ({x['book']})" for x in res if x["all_pass"]]
    intro = (f'<p class="note" style="margin-bottom:14px">Each check changes one setting and re-runs both the '
             f"walk-forward book and the frozen config, with fresh random controls. The drawdown test passes in "
             f"{t3} of {n} rows. Test 1 fails in {t1f} of {n}. The full bar passes only in "
             f"{esc(', '.join(passed) or 'none')}, and the same setting fails for the frozen config. One pass in "
             f"{n} tries is what luck alone would give.</p>")
    return intro + table(heads, rows, (2, 3)).replace("<table>", '<table class="stack">', 1)


def stats_table(r: dict) -> str:
    rows = []
    for _, x in r["stats"].iterrows():
        src = SOURCE_NAMES.get(x["source"], f"Best {ENTRY_NAMES.get(x['rule'], x['rule']).lower()} config")
        cfg = x["config"] if isinstance(x["config"], str) else (r["frozen"]["config"] if x["source"] == "frozen" else "yearly picks")
        rows.append([esc(src), esc(ENTRY_NAMES.get(x["rule"], x["rule"])), esc(x["side"]), f"<code>{esc(cfg)}</code>",
                     f"{int(x['trades']):,}", pct(x["win_rate"]), num(x["avg_r"]), f"{x['avg_hold_days']:.1f}",
                     f"{x['trades_per_year']:.0f}"])
    heads = ["Source", "Entry", "Side", "Config", "Trades", "Win rate", "Avg R", "Avg days held", "Trades a year"]
    rows = [[f'<td data-l="{h}"{" class=n" if i >= 4 else ""}>{c}</td>' for i, (h, c) in enumerate(zip(heads, row))]
            for row in rows]
    out = table(heads, rows, (4, 5, 6, 7, 8)).replace("<table>", '<table class="stack">', 1)
    return out + ('<p class="note" style="margin-top:12px">Win means net profit above zero. R is the gross profit over '
                  "the risk at entry. The best config for each entry is ranked on 2014–2025 at 10% short funding.</p>")


def same(d: pd.DataFrame, which: str) -> str:
    kinds = d["entry"].unique()
    if len(kinds) == 1:
        return f"Every {which} config uses {ENTRY_NAMES.get(kinds[0], kinds[0]).lower()} entries."
    return ""


def configs_tables(r: dict) -> str:
    g = r["grid"]
    w = g[(g["period"] == "2014-2025") & np.isclose(g["funding"], 0.10)].dropna(subset=["sharpe"])
    w = w.assign(_n=-w["sharpe"]).sort_values(["_n", "config"])
    fmt = lambda d: [[f"<code>{esc(x['config'])}</code>", num(x["sharpe"]), pct(x["cagr"]), pct(x["max_dd"]),
                      f"<td class='n wide-only'>{int(x['trades']):,}</td>"] for _, x in d.iterrows()]
    heads = ["Config", "Sharpe", "CAGR", "Max DD", "<span class=wide-only>Trades</span>"]
    top = table(heads, fmt(w.head(10)), (1, 2, 3, 4))
    bot = table(heads, fmt(w.tail(10)), (1, 2, 3, 4))
    return (f'<p class="note" style="margin-bottom:14px">All {len(w)} configs ranked by with-cost Sharpe on 2014–2025 '
            "at 10% short funding. Names read regime, entry, stop width, grade floor, book: "
            "<code>A-B-k3-f50-L</code> is Bitcoin-trend mode, breakout entries, a 3-ATR stop, grade floor 50, long only. "
            f"{same(w.head(10), 'top')} {same(w.tail(10), 'bottom')}</p>"
            f'<div class="pair"><div><h3>Top 10</h3>{top}</div><div><h3>Bottom 10</h3>{bot}</div></div>')


def bullets(verdict: str, heading: str) -> list[str]:
    return re.findall(r"^- (.+)$", md_section(verdict, heading), re.M)


def limits(r: dict) -> str:
    sealed = "The forward sample (Dec 2025 to Dec 2026). It stays sealed for v2's coin-choice rules."
    untested = [sealed if b.startswith("The forward sample") else b for b in bullets(r["verdict"], "What was not tested")]
    simple = bullets(r["verdict"], "Known simplifications") + [
        "On this page the random line is the day-by-day median of 200 random books' values, not one book."]
    ul = lambda xs: '<ul class="tight">' + "".join(f"<li>{md_inline(x)}</li>" for x in xs) + "</ul>"
    return (f'<div class="pair"><div><h3>What was not tested</h3>{ul(untested)}</div>'
            f"<div><h3>Known simplifications</h3>{ul(simple)}</div></div>")


def render(root: Path = REPORTS, series: pd.DataFrame | None = None) -> str:
    r = load_reports(root)
    plain, quiet, reasons = lead(r, series)
    seal = nice_date(SEAL_DATE.date().isoformat())
    when = (f'<div class="when"><span><b>Test period</b> 1 Jan 2018 to {seal}</span>'
            f'<span><b>Book</b> walk-forward, long only</span><span><b>Costs</b> 0.2% a side</span>'
            f'<span><b>Random books</b> n = {r["bar"]["seeds"]}</span></div>')
    top = (f'<div class="prose"><p class="lead">{esc(plain)} <em>{esc(quiet)}</em></p>'
           f'<ul class="reasons">{"".join(f"<li>{esc(x)}</li>" for x in reasons)}</ul>'
           '<p class="deck">The rules failed the full bar. What ships is the entry window and its watchlist, under the '
           "label above. Coin choice goes back to research for v2.</p>" + when + "</div>")
    parts = [top, section("What ships", ships(r)), section("The bar: three tests on the walk-forward book", bar_table(r)),
             *charts(series), section("Year by year: book, random median and Bitcoin", year_table(r)),
             section("Entries or exits: frozen config, in-sample (2014–2025 choice)", entries_table(r)),
             section("Robustness: one setting changed at a time", robustness_table(r)),
             section("Per-entry trade stats", stats_table(r)),
             section("Top 10 and bottom 10 configs", configs_tables(r)),
             section("Limits", limits(r))]
    data = chart_data(series) if series is not None else {"dates": [], "eq": {}, "dd": {}}
    script = (SCRIPT.replace("__DATA__", json.dumps(data, separators=(",", ":")))
              .replace("__SERIES__", json.dumps(SERIES, separators=(",", ":")))
              .replace("__EQ__", json.dumps(EQ_KEYS)).replace("__DD__", json.dumps(DD_KEYS)))
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="robots" content="noindex">
<title>Trading signals verdict</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400;500;600&display=swap">
<style>{TOKENS}</style>
</head>
<body>
<header class="bar"><div class="in">
<h1>Trading signals verdict</h1>
<div class="right"><div class="theme" role="group" aria-label="Theme">
<button id="th-light" aria-pressed="false">Light</button><button id="th-system" aria-pressed="true">Auto</button><button id="th-dark" aria-pressed="false">Dark</button>
</div></div>
</div></header>
<main><section class="panel">{"".join(parts)}</section></main>
<script>{script}</script>
</body>
</html>
"""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--root", type=Path, default=REPORTS)
    ap.add_argument("--rebuild", action="store_true", help="rebuild the cached daily curves")
    ap.add_argument("--no-charts", action="store_true", help="render from the reports only")
    ap.add_argument("--workers", type=int, default=max(1, min(6, (os.cpu_count() or 2) - 2)))
    args = ap.parse_args(argv)
    series = None if args.no_charts else load_series(rebuild=args.rebuild, workers=args.workers)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(args.root, series))
    print(args.out)


if __name__ == "__main__":
    main()
