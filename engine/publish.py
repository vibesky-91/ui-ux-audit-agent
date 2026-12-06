"""./agent publish <run> [--approvals FILE]: turn your approvals into what you share.

Writes runs/<run>/published/:
  approved_report.md     only findings you marked Valid, most severe first, with your notes
  approved_report.html   the same, self-contained with masked screenshot thumbnails (email or open anywhere)
  jira_import.csv        one row per valid finding: Summary, Issue Type, Priority, Labels, Description
  decisions.csv          every finding with your verdict, type and note (the audit trail)
Deliberate and Not-an-issue findings are counted in the report but not listed as work.
"""
import csv, html, json, os, shutil, time
import approve as ap, app_config
import pipeline as pl

TYPE_TO_ISSUE = {'fix': 'Bug', 'improve': 'Improvement', 'test': 'Task'}
SEV_TO_PRIORITY = {4: 'Highest', 3: 'High', 2: 'Medium', 1: 'Low', 0: 'Lowest'}
VERDICT_WORD = {'valid': 'Valid', 'deliberate': 'Deliberate', 'not_an_issue': 'Not an issue'}


def publish(run, approvals=None, hide_notes=False):
    run = run.rstrip('/')
    dst = os.path.join(run, 'approvals.json')
    s, fs, screens = ap.load_run(run)
    src = approvals or dst
    if not os.path.exists(src):
        raise SystemExit(f'no approvals for this run: run ./agent approve {run}, rule the findings, download approvals.json, '
                         f'then ./agent publish {run} --approvals ~/Downloads/approvals.json')
    A = json.load(open(src))
    # check the file belongs to this run BEFORE it replaces anything
    if A.get('run') not in (None, pl.run_name(run)):
        raise SystemExit(f'{src} is for run {A.get("run")}, not {pl.run_name(run)}. Nothing was changed.')
    if A.get('findings_fp') and A['findings_fp'] != ap.findings_fp(fs):
        raise SystemExit(f'{src} was made for a different set of findings than this run now has. Nothing was changed.')
    if approvals and os.path.abspath(approvals) != os.path.abspath(dst):
        if os.path.exists(dst): shutil.copy(dst, os.path.join(run, 'approvals.previous.json'))   # keep the earlier rulings
        shutil.copy(approvals, dst)
    print(f'Using rulings from {os.path.relpath(src)} (saved {time.strftime("%d %b %H:%M", time.localtime(os.path.getmtime(src)))})')
    A = A.get('findings', {})
    for f in fs:
        a = A.get(f['id'], {})
        f['verdict'], f['type'], f['note'] = a.get('verdict'), a.get('type') or f['action'], a.get('note', '')
        if isinstance(a.get('severity'), int): f['severity'] = a['severity']   # a severity the reviewer set wins
    valid = sorted([f for f in fs if f['verdict'] == 'valid'], key=lambda f: (-f['severity'], f['category'], f['id']))
    undecided = [f for f in fs if not f['verdict']]
    cnt = {v: sum(1 for f in fs if f['verdict'] == v) for v in VERDICT_WORD}
    out = os.path.join(run, 'published'); os.makedirs(out, exist_ok=True)
    stand = 'DRY RUN' in open(os.path.join(run, 'report.md')).read()
    nrev = sum(1 for x in s['findings'] if x.get('origin') == 'reviewer')
    head = (f"Run {pl.run_name(run)} · {len(fs) - nrev} findings from the agent" + (f" and {nrev} added by the reviewer" if nrev else '')
            + f" · published {time.strftime('%d %b %Y')}")
    ip = os.path.join(run, 'inputs.json')
    skipped = os.path.exists(ip) and json.load(open(ip)).get('privacy_check') == 'skipped'
    warn = ('Privacy check skipped: these screens were masked on the reviewer\'s computer only, and Claude did not check them for '
            'personal data the masking missed. Look at each screenshot before sharing.') if skipped else ''
    tally = (f"{cnt['valid']} valid, {cnt['deliberate']} deliberate (the agent was right; the product chose it), "
             f"{cnt['not_an_issue']} not an issue" + (f", {len(undecided)} not yet decided (left out)" if undecided else ''))
    by_sev = {}
    for f in valid: by_sev[f['severity']] = by_sev.get(f['severity'], 0) + 1
    sev_line = ', '.join(f"{n} {ap.SEV.get(k, k).lower()}" for k, n in sorted(by_sev.items(), reverse=True))

    # --- markdown ---
    md = [('# DRY RUN report (placeholder output, not a real review)' if stand else f'# {app_config.app()["app"]} app review: approved findings'), '',
          head, '', *([f'> **{warn}**', ''] if warn else []), f'Human review: {tally}.', '', f'Valid findings by severity: {sev_line or "none"}.', '']
    for f in valid:
        md += [f"## {f['id']} · {ap.SEV.get(f['severity'])} · {f['type']} · {f['title']}", '',
               f"Screens: {', '.join(f['screens'])} · {f['category']} · {f['element']}", '',
               f"**What is wrong.** {f['problem']}", '', f"**Why it matters.** {f['why']}", '', f"**Recommendation.** {f['recommendation']}", '']
        if f['note'] and not hide_notes: md += [f"**Reviewer note.** {f['note']}", '']
    open(os.path.join(out, 'approved_report.md'), 'w').write('\n'.join(md))

    # --- html ---
    ids = sorted({x for f in valid for x in f['screens']})
    th = {sid: ap.thumb(os.path.join(screens, f'{sid}.png'), 180) for sid in ids if os.path.exists(os.path.join(screens, f'{sid}.png'))}
    e = html.escape
    cards = []
    for f in valid:
        imgs = ''.join(f'<figure><img src="{th[s]}" alt="{e(s)}"><figcaption>{e(s)}</figcaption></figure>' for s in f['screens'] if s in th)
        cards.append(f'''<article><h2><span class="id">{f['id']}</span> {e(f['title'])}</h2>
<p class="meta"><span class="chip sev-{f['severity']}">{e(ap.SEV.get(f['severity'], ''))}</span><span class="chip">{e(f['type'])}</span> {e(f['category'])} · {e(f['element'])}</p>
<div class="imgs">{imgs}</div><p><b>What is wrong.</b> {e(f['problem'])}</p><p><b>Why it matters.</b> {e(f['why'])}</p>
<p><b>Recommendation.</b> {e(f['recommendation'])}</p>{f'<p class="note"><b>Reviewer note.</b> {e(f["note"])}</p>' if f['note'] and not hide_notes else ''}</article>''')
    page = HTML.replace('%TITLE%', 'DRY RUN report' if stand else f'{app_config.app()["app"]} app review: approved findings').replace('%HEAD%', e(head)) \
               .replace('%TALLY%', e(tally)).replace('%SEV%', e(sev_line or 'none')).replace('%CARDS%', '\n'.join(cards)) \
               .replace('%WARN%', f'<p class="lead" style="border:2px solid #b3261e;padding:8px 12px;font-weight:600">{e(warn)}</p>' if warn else '')
    open(os.path.join(out, 'approved_report.html'), 'w', encoding='utf-8').write(page)

    # --- Jira CSV and audit trail ---
    with open(os.path.join(out, 'jira_import.csv'), 'w', newline='') as fh:
        w = csv.writer(fh); w.writerow(['Summary', 'Issue Type', 'Priority', 'Labels', 'Description'])
        for f in valid:
            labels = ' '.join(['ui-ux-audit', f['category'].lower().replace(' ', '-').replace(',', '')] + sorted({x.split('-')[0] for x in f['screens']})
                              + (['privacy-check-skipped'] if warn else []))
            desc = (f"{warn}\n\n" if warn else '') + (f"{f['problem']}\n\nWhy it matters: {f['why']}\n\nRecommendation: {f['recommendation']}\n\n"
                    f"Screens: {', '.join(f['screens'])} (run {pl.run_name(run)}, finding {f['id']})" + (f"\n\nReviewer note: {f['note']}" if f['note'] and not hide_notes else ''))
            w.writerow([f['title'][:250], TYPE_TO_ISSUE.get(f['type'], 'Task'), SEV_TO_PRIORITY.get(f['severity'], 'Medium'), labels, desc])
    with open(os.path.join(out, 'decisions.csv'), 'w', newline='') as fh:
        w = csv.writer(fh); w.writerow(['finding', 'verdict', 'type', 'severity', 'title', 'screens', 'note'])
        for f in fs: w.writerow([f['id'], VERDICT_WORD.get(f['verdict'], 'not decided'), f['type'], ap.SEV.get(f['severity']), f['title'], ' '.join(f['screens']), f['note']])
    print(f'Published {len(valid)} valid findings ({tally}).' + (' Reviewer notes left out of the report and Jira file; decisions.csv keeps them.' if hide_notes else ''))
    for n in ('approved_report.md', 'approved_report.html', 'jira_import.csv', 'decisions.csv'): print('  ' + os.path.relpath(os.path.join(out, n)))
    return 0


HTML = r'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>%TITLE%</title><style>
:root{--bg:#f7f7f5;--card:#fff;--ink:#1d1d1b;--muted:#6b6b66;--line:#e2e1dc;--chip:#efeee9}
@media (prefers-color-scheme: dark){:root{--bg:#161615;--card:#1f1f1d;--ink:#ecebe6;--muted:#a3a29b;--line:#34332f;--chip:#2a2a27}}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
main{max-width:900px;margin:0 auto;padding:24px 16px}h1{font-size:24px;margin:0 0 6px}.lead{color:var(--muted);margin:2px 0}
article{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 18px;margin:14px 0}
h2{font-size:17px;margin:0 0 4px}.id{color:var(--muted);font-weight:400;font-size:13px}.meta{color:var(--muted);font-size:13px;margin:4px 0 8px}
.chip{display:inline-block;font-size:12px;padding:2px 8px;border-radius:99px;background:var(--chip);color:var(--ink);margin-right:6px}
.sev-4,.sev-3{background:#a3312a;color:#fff}.sev-2{background:#c98a14;color:#1d1d1b}
.imgs{display:flex;gap:10px;overflow-x:auto}figure{margin:0;text-align:center;font-size:11px;color:var(--muted)}img{width:120px;border:1px solid var(--line);border-radius:6px;display:block}
.note{border-left:3px solid var(--line);padding-left:10px;color:var(--muted)}
</style></head><body><main><h1>%TITLE%</h1><p class="lead">%HEAD%</p>%WARN%<p class="lead">Human review: %TALLY%.</p><p class="lead">Valid findings by severity: %SEV%.</p>
%CARDS%</main></body></html>'''
