"""./agent approve <run>: build runs/<run>/approve.html, a self-contained page for ruling on every finding.

You mark each finding Valid, Deliberate (the agent is right, the product chose it) or Not an issue, can change its
type (fix, improve, test) and add a note. The page saves as you go in this browser and exports approvals.json,
which ./agent publish turns into the approved report and the Jira CSV. Rulings already in runs/<run>/approvals.json
are pre-filled. Screenshot thumbnails are embedded small; click one to open the full screenshot.
"""
import base64, html, io, json, os, subprocess, sys, time
from PIL import Image

SEV = {4: 'Very high', 3: 'High', 2: 'Medium', 1: 'Low', 0: 'None'}


def thumb(path, width=220):
    im = Image.open(path).convert('RGB')
    h = round(im.height * width / im.width)
    b = io.BytesIO(); im.resize((width, h), Image.LANCZOS).save(b, 'JPEG', quality=78)
    return 'data:image/jpeg;base64,' + base64.b64encode(b.getvalue()).decode()


def findings_fp(fs):
    """Identifies this exact list of findings, so rulings can never be applied to a different list."""
    import hashlib
    return hashlib.sha256(json.dumps([(f['id'], f['title'], f['screens']) for f in fs], ensure_ascii=False).encode()).hexdigest()[:12]


def load_run(run):
    s = json.load(open(os.path.join(run, 'synth.json')))
    inp = json.load(open(os.path.join(run, 'inputs.json')))
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    screens = os.path.join(root, inp['screens_dir'])   # relative to the project, or absolute
    fs = []
    for i, f in enumerate(s['findings'], 1):
        fs.append({'id': f'R{i:03d}', 'title': f.get('title', ''), 'category': f.get('category', ''), 'screens': f.get('screens', []),
                   'element': f.get('element', ''), 'quote': f.get('quote', ''), 'problem': f.get('problem', ''), 'why': f.get('why', ''),
                   'recommendation': f.get('recommendation', ''), 'severity': int(f.get('severity') or 0), 'status': f.get('status', ''),
                   'action': f.get('action', ''), 'check_id': f.get('check_id', ''), 'principle': f.get('principle', '')})
    return s, fs, screens


def build(run, open_browser=True):
    run = run.rstrip('/')
    s, fs, screens = load_run(run)
    ids = sorted({x for f in fs for x in f['screens']})
    thumbs = {sid: thumb(os.path.join(screens, f'{sid}.png')) for sid in ids if os.path.exists(os.path.join(screens, f'{sid}.png'))}
    links = {sid: os.path.relpath(os.path.join(screens, f'{sid}.png'), run) for sid in ids}
    prior = {}
    ap = os.path.join(run, 'approvals.json')
    if os.path.exists(ap): prior = json.load(open(ap)).get('findings', {})
    fpv = findings_fp(fs)
    if prior and json.load(open(ap)).get('findings_fp') not in (None, fpv):
        print('Note: approvals.json in this run was made for a different list of findings; it is not pre-filled.'); prior = {}
    import pipeline as pl
    data = {'run': pl.run_name(run), 'fp': fpv, 'built': time.strftime('%d %b %Y %H:%M'), 'findings': fs, 'thumbs': thumbs, 'links': links,
            'prior': prior, 'sev': {str(k): v for k, v in SEV.items()}, 'standin': 'DRY RUN' in open(os.path.join(run, 'report.md')).read(),
            'privacy_skipped': json.load(open(os.path.join(run, 'inputs.json'))).get('privacy_check') == 'skipped'}
    page = TEMPLATE.replace('/*DATA*/null', json.dumps(data, ensure_ascii=False).replace('</', '<\\/'))
    out = os.path.join(run, 'approve.html')
    open(out, 'w', encoding='utf-8').write(page)
    print(f'Approval page: {os.path.relpath(out)}  ({len(fs)} findings, {sum(1 for e in prior.values() if e.get("verdict"))} already ruled)')
    print('Rule each finding, press "Download approvals.json", then run:  ./agent publish ' + os.path.relpath(run) + ' --approvals ~/Downloads/approvals.json')
    if open_browser and sys.platform == 'darwin':
        subprocess.run(['open', out])
    return 0


TEMPLATE = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Approve findings</title>
<style>
:root{--bg:#f7f7f5;--card:#fff;--ink:#1d1d1b;--muted:#6b6b66;--line:#e2e1dc;--accent:#2f5bd3;--valid:#1f7a45;--delib:#8a5a00;--nope:#a3312a;--chip:#efeee9}
@media (prefers-color-scheme: dark){:root{--bg:#161615;--card:#1f1f1d;--ink:#ecebe6;--muted:#a3a29b;--line:#34332f;--accent:#7d9bff;--valid:#4cc281;--delib:#e0a93a;--nope:#ef7b72;--chip:#2a2a27}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
@media (min-width:601px){header{position:sticky;top:0;z-index:5}}
header{background:var(--bg);border-bottom:1px solid var(--line);padding:12px 16px}
h1{font-size:18px;margin:0 0 4px}.sub{color:var(--muted);font-size:13px}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px}
.bar select,.bar input{font:inherit;padding:6px 8px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink)}
.bar input{flex:1;min-width:160px}
button{font:inherit;cursor:pointer;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);padding:6px 12px}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff}
.counts{display:flex;gap:14px;flex-wrap:wrap;font-size:13px;margin-top:8px}.counts b{font-variant-numeric:tabular-nums}
main{max-width:1000px;margin:0 auto;padding:16px}
.f{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin-bottom:12px}
.f.done{border-left:4px solid var(--muted)}.f.v-valid{border-left-color:var(--valid)}.f.v-deliberate{border-left-color:var(--delib)}.f.v-not_an_issue{border-left-color:var(--nope)}
.top{display:flex;gap:8px;align-items:baseline;flex-wrap:wrap}.id{color:var(--muted);font-size:12px;font-variant-numeric:tabular-nums}
.title{font-weight:600;font-size:16px;flex:1;min-width:220px}
.chip{display:inline-block;font-size:12px;padding:2px 8px;border-radius:99px;background:var(--chip);color:var(--ink);margin-right:4px}
.sev-4,.sev-3{background:#a3312a;color:#fff}.sev-2{background:#c98a14;color:#1d1d1b}
.meta{margin:6px 0;font-size:13px;color:var(--muted)}
.body p{margin:6px 0}.body b{font-weight:600}
.thumbs{display:flex;gap:8px;overflow-x:auto;padding:6px 0}.thumbs a{flex:0 0 auto;text-align:center;font-size:11px;color:var(--muted);text-decoration:none}
.thumbs img{display:block;width:110px;border:1px solid var(--line);border-radius:6px}
.rule{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px;padding-top:10px;border-top:1px dashed var(--line)}
.rule button.on[data-v=valid]{background:var(--valid);border-color:var(--valid);color:#fff}
.rule button.on[data-v=deliberate]{background:var(--delib);border-color:var(--delib);color:#fff}
.rule button.on[data-v=not_an_issue]{background:var(--nope);border-color:var(--nope);color:#fff}
.rule select{font:inherit;padding:5px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink)}
.rule textarea{flex:1 1 100%;font:inherit;padding:6px 8px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);min-height:38px}
.warn{background:#a3312a;color:#fff;padding:8px 16px;font-weight:600}
@media (max-width:600px){.title{min-width:0}}
</style></head><body>
<div id="warn"></div>
<header><h1>Approve findings</h1><div class="sub" id="sub"></div>
<div class="counts" id="counts"></div>
<div class="bar"><select id="fsev"><option value="">All severities</option><option value="4">Very high</option><option value="3">High</option><option value="2">Medium</option><option value="1">Low</option></select>
<select id="fstate"><option value="">All</option><option value="todo">To decide</option><option value="valid">Valid</option><option value="deliberate">Deliberate</option><option value="not_an_issue">Not an issue</option></select>
<input id="q" placeholder="Search title, screen, text"><button class="primary" id="dl">Download approvals.json</button></div></header>
<main id="list"></main>
<script>
const D=/*DATA*/null;
const KEY='approvals:'+D.run+':'+D.fp; let A={};
try{A=JSON.parse(localStorage.getItem(KEY)||'{}')}catch(e){A={}}
for(const [k,v] of Object.entries(D.prior)){if(!A[k])A[k]=v}
function save(){try{localStorage.setItem(KEY,JSON.stringify(A))}catch(e){}counts()}
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
if(D.standin)document.getElementById('warn').innerHTML='<div class="warn">DRY RUN: placeholder output, not a real review.</div>';
if(D.privacy_skipped)document.getElementById('warn').innerHTML+='<div class="warn">Privacy check skipped: these screens carry local masking only. Look at each screenshot for personal data before sharing.</div>';
document.getElementById('sub').textContent=`Run ${D.run} · ${D.findings.length} findings · page built ${D.built}`;
function counts(){const c={valid:0,deliberate:0,not_an_issue:0};for(const f of D.findings){const v=(A[f.id]||{}).verdict;if(v)c[v]++}
const done=c.valid+c.deliberate+c.not_an_issue;
document.getElementById('counts').innerHTML=`<span>To decide <b>${D.findings.length-done}</b></span><span>Valid <b>${c.valid}</b></span><span>Deliberate <b>${c.deliberate}</b></span><span>Not an issue <b>${c.not_an_issue}</b></span>`}
function card(f){const a=A[f.id]||{};const v=a.verdict||'';const type=a.type||f.action||'fix';const sv=a.severity||f.severity;
const th=f.screens.map(s=>D.thumbs[s]?`<a href="${esc(D.links[s])}" target="_blank" title="Open full screenshot"><img src="${D.thumbs[s]}" alt="${esc(s)}">${esc(s)}</a>`:`<span class="chip">${esc(s)}</span>`).join('');
return `<article class="f ${v?'done v-'+v:''}" id="${f.id}"><div class="top"><span class="id">${f.id}</span><span class="title">${esc(f.title)}</span>
<span class="chip sev-${sv}" title="${a.severity?'Severity set by you (the agent said '+esc(D.sev[f.severity]||f.severity)+')':''}">${esc(D.sev[sv]||sv)}${a.severity&&a.severity!==f.severity?' (yours)':''}</span><span class="chip">${esc(f.status)}</span></div>
<div class="meta">${esc(f.category)} · ${esc(f.element)}${f.quote?` · quote: “${esc(f.quote)}”`:''}</div>
<div class="thumbs">${th}</div>
<div class="body"><p><b>What is wrong.</b> ${esc(f.problem)}</p><p><b>Why it matters.</b> ${esc(f.why)}</p><p><b>Recommendation.</b> ${esc(f.recommendation)}</p></div>
<div class="rule"><button data-v="valid" class="${v==='valid'?'on':''}">Valid</button><button data-v="deliberate" class="${v==='deliberate'?'on':''}" title="The agent is right on the facts; the product chose this">Deliberate</button><button data-v="not_an_issue" class="${v==='not_an_issue'?'on':''}">Not an issue</button>
<label>Type <select>${['fix','improve','test'].map(t=>`<option ${t===type?'selected':''}>${t}</option>`).join('')}</select></label>
<textarea placeholder="Note (optional): why, or context the agent could not see">${esc(a.note||'')}</textarea></div></article>`}
function render(){const s=document.getElementById('fsev').value,st=document.getElementById('fstate').value,q=document.getElementById('q').value.toLowerCase();
const L=D.findings.filter(f=>(!s||String((A[f.id]||{}).severity||f.severity)===s)&&(!st||(st==='todo'?!(A[f.id]||{}).verdict:(A[f.id]||{}).verdict===st))&&(!q||JSON.stringify(f).toLowerCase().includes(q)));
document.getElementById('list').innerHTML=L.map(card).join('')||'<p>No findings match.</p>';
for(const el of document.querySelectorAll('article.f')){const id=el.id;const f=D.findings.find(x=>x.id===id);
el.querySelectorAll('button[data-v]').forEach(b=>b.onclick=()=>{A[id]=Object.assign({type:f.action||'fix',note:''},A[id]||{},{verdict:b.dataset.v,at:new Date().toISOString()});save();el.outerHTML=card(f);render()});
el.querySelector('select').onchange=e=>{A[id]=Object.assign({note:''},A[id]||{},{type:e.target.value});save()};
el.querySelector('textarea').onchange=e=>{A[id]=Object.assign({type:f.action||'fix'},A[id]||{},{note:e.target.value});save()}}counts()}
['fsev','fstate'].forEach(i=>document.getElementById(i).onchange=render);document.getElementById('q').oninput=render;
document.getElementById('dl').onclick=()=>{const out={run:D.run,findings_fp:D.fp,exported:new Date().toISOString(),findings:A};
const b=new Blob([JSON.stringify(out,null,1)],{type:'application/json'});const u=URL.createObjectURL(b);const a=document.createElement('a');a.href=u;a.download='approvals.json';document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),1000)};
render();
</script></body></html>'''
