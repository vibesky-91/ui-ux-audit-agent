"""./eval run --set dev|heldout [--runs N] [--yes] [--resume DIR]   and   ./eval score <results dir>

Runs the agent on a test set with planted bugs, then scores each report against the frozen answer key:
  1 atomize   a model call splits the report into single claims
  2 match     a model call matches each claim to the key: planted bug (hit), known real issue (hit), known
              non-issue, or unlisted
  3 carry     a model call matches each unlisted claim to an issue you already ruled on (library), or NEW
  4 compute   code: plants found, must-find issues found, precision = true / (true + false), known non-issues
NEW claims are listed in pending_claims.csv. Rule them (valid / not an issue / deliberate), then run ./eval score:
until you do, precision is shown as a range (all pending false .. all pending true).

The scorer never sees the agent's prompts, and the agent refuses any input from key/, rulings/, reference/ or scorer/.
Keep the scorer prompts unchanged: changing them breaks comparability with the reference numbers.
"""
import csv, json, math, os, re, subprocess, sys, time, uuid

EVAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.environ.get('AGENT_DIR') or os.path.dirname(EVAL)   # the agent is the folder above eval/
if not os.path.isdir(os.path.join(ROOT, 'engine')): raise SystemExit(f'agent folder not found at {ROOT}; set AGENT_DIR')
sys.path.insert(0, os.path.join(ROOT, 'engine'))
import llm, pipeline as pl, estimate as es, app_config

SCORER_USD_PER_RUN = 1.0   # measured: atomize ~$0.39 + match ~$0.36 + carry ~$0.25 on a 30-screen report


# ---------- scorer calls (frozen: Opus 5.5 high, JSON output) ----------
def s_call(prompt, system='You are a careful, literal evaluator.', effort='high', model='claude-opus-5-5'):
    env = {k: v for k, v in os.environ.items() if k not in llm.STRIP}
    cmd = ['claude', '-p', '--output-format', 'json', '--model', model, '--effort', effort, '--tools', '',
           '--system-prompt', system, '--setting-sources', '', '--no-chrome', '--strict-mcp-config',
           '--disable-slash-commands', '--no-session-persistence', '--session-id', str(uuid.uuid4())]
    p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, env=env, cwd=llm.sandbox(), timeout=1200)
    d = json.loads(p.stdout)
    if d.get('is_error'): raise RuntimeError(d.get('result'))
    return d['result'], d['total_cost_usd']


def s_json(t):
    t = re.sub(r'^```(?:json)?\s*|\s*```$', '', t.strip()); return json.loads(t[t.find('{'):t.rfind('}') + 1])


def labels(vset):
    plants = [p['plant_id'] for p in csv.DictReader(open(f'{EVAL}/key/bug_key.csv')) if p['split'] == vset]
    gold = list(csv.DictReader(open(f'{EVAL}/key/gold_labels.csv')))
    must = [g['gold_id'] for g in gold if g['kind'] == 'issue' and g['sure'] == 'Y' and g['scored_in'].startswith('core')]
    return plants, must


def score_run(run_dir, vset):
    """Atomize + match + carry one report. Saves scored.json and carry.json in the run folder (reused if present)."""
    sp = os.path.join(run_dir, 'scored.json')
    if not os.path.exists(sp):
        ap = os.path.join(run_dir, 'atoms.json')
        if os.path.exists(ap): atoms, c1 = json.load(open(ap)), 0.0
        else:
            rep = open(os.path.join(run_dir, 'report.md')).read()
            rep = f'# {app_config.app()["app"]} app review (agent v2, frozen; v2f runtime)\n\n' + rep[rep.index('## Findings'):]   # the header the scorer prompts were calibrated on
            raw, c1 = s_call(open(f'{EVAL}/scorer/atomize_prompt.txt').read() + rep)
            atoms = s_json(raw); llm.atomic_dump(atoms, ap)
        claims = atoms['claims']
        lines = [f"{c['cid']} | screens {', '.join(c['screens'])} | element: {c['element']} | problem: {c['problem']} | status: {c['status']}" for c in claims]
        mprompt = (open(f'{EVAL}/scorer/matcher_prompt.txt').read().replace('"fid":"F01"', '"fid":"1a"')
                   + '\n\nANSWER KEY:\n' + open(f'{EVAL}/key/key_{vset}.txt').read()
                   + '\n\nFINDINGS (fid = claim ID):\n' + '\n'.join(lines)
                   + '\n\nWHAT WORKS LIST:\n' + '\n'.join('- ' + s for s in atoms.get('strengths', [])))
        raw, c2 = s_call(mprompt)
        llm.atomic_dump({'claims': claims, 'match': s_json(raw), 'cost_usd': {'atomize': c1, 'match': c2}}, sp)
    d = json.load(open(sp))
    cp = os.path.join(run_dir, 'carry.json')
    if not os.path.exists(cp):
        lib = json.load(open(f'{EVAL}/rulings/library_groups.json'))
        libtxt = '\n'.join(f"{g['gid']} | {', '.join(g['screens'])} | {g['element']} | {g['issue']}" for g in lib)
        cl = {c['cid']: c for c in d['claims']}
        un = [m['fid'] for m in d['match']['findings'] if m['class'] == 'unlisted']
        if un:
            lines = '\n'.join(f"{i} | {', '.join(cl[i]['screens'])} | {cl[i]['element']} | {cl[i]['problem']}" for i in un)
            raw, c3 = s_call(open(f'{EVAL}/scorer/carry_prompt.txt').read() + libtxt + '\n\nNEW CLAIMS (cid | screens | element | problem):\n' + lines)
            res = s_json(raw)
            got = {x['cid'] for x in res['matches']}
            for cid in set(un) - got: res['matches'].append({'cid': cid, 'gid': 'NEW'})
        else: res, c3 = {'matches': []}, 0.0
        llm.atomic_dump({'matches': res['matches'], 'cost_usd': c3}, cp)
    return d, json.load(open(cp))


def compute(eval_dir):
    meta = json.load(open(os.path.join(eval_dir, 'eval.json')))
    vset = meta['set']; plants, must = labels(vset)
    rul = json.load(open(f'{EVAL}/rulings/rulings.json'))['rulings']
    pend_f = os.path.join(eval_dir, 'pending_claims.csv')
    ruled_new = {}
    if os.path.exists(pend_f):
        for r in csv.DictReader(open(pend_f)):
            v = (r.get('verdict') or '').strip().lower().replace(' ', '_')
            if v in ('valid', 'not_an_issue', 'deliberate'): ruled_new[f"{r['run']}:{r['cid']}"] = v
    rows, pending_rows, hitsets = [], [], []
    for run in meta['runs']:
        rd = os.path.join(eval_dir, run)
        if not os.path.exists(os.path.join(rd, 'carry.json')): continue
        d = json.load(open(os.path.join(rd, 'scored.json'))); carry = {x['cid']: x['gid'] for x in json.load(open(os.path.join(rd, 'carry.json')))['matches']}
        cl = {c['cid']: c for c in d['claims']}
        hits, ni, T, F, P = set(), set(), set(), set(), set()
        for m in d['match']['findings']:
            if m['class'] == 'hit': hits |= set(m['labels'])
            elif m['class'] == 'non_issue': ni |= set(m['labels'])
            elif m['class'] == 'unlisted':
                g = carry.get(m['fid'], 'NEW')
                if g == 'NEW':
                    v = ruled_new.get(f"{run}:{m['fid']}")
                    if v == 'valid': T.add('new:' + m['fid'])
                    elif v == 'not_an_issue': F.add('new:' + m['fid'])
                    elif v == 'deliberate': pass
                    else:
                        P.add('new:' + m['fid']); c = cl[m['fid']]
                        pending_rows.append({'run': run, 'cid': m['fid'], 'screens': ' '.join(c['screens']), 'element': c['element'], 'problem': c['problem'], 'verdict': ''})
                    continue
                v = rul.get(g)
                (T if v == 'valid' else F if v == 'fp' else P).add(g)
        t, f, p = len(hits) + len(T), len(ni) + len(F), len(P)
        rows.append({'run': run, 'plants': len(hits & set(plants)), 'plants_found': sorted(hits & set(plants)), 'must': len(hits & set(must)),
                     'known_non_issues': sorted(ni), 'true': t, 'false': f, 'pending': p,
                     'precision_lo': round(100 * t / max(1, t + f + p), 1), 'precision_hi': round(100 * (t + p) / max(1, t + f + p), 1)})
        hitsets.append(hits)
    if not rows: raise SystemExit('no scored runs in ' + eval_dir)
    n = len(rows); avg = lambda k: round(sum(r[k] for r in rows) / n, 2)
    card = {'set': vset, 'runs': n, 'plants_avg': avg('plants'), 'plants_of': len(plants), 'must_avg': avg('must'), 'must_of': len(must),
            'precision_lo_avg': avg('precision_lo'), 'precision_hi_avg': avg('precision_hi'),
            'known_non_issues_total': sum(len(r['known_non_issues']) for r in rows),
            'plants_in_2_of_3': sorted(p for p in plants if sum(p in h for h in hitsets) >= 2) if n >= 2 else None,
            'pending_claims': sum(r['pending'] for r in rows), 'per_run': rows}
    ref = json.load(open(f'{EVAL}/reference/reference_scorecard.json'))[vset]
    verdict = []
    def cmp(name, new, old, higher=True):
        worse = new < old if higher else new > old
        verdict.append((name, new, old, 'worse' if worse else 'same or better')); return not worse
    ok_other = all([cmp('plants found (avg)', card['plants_avg'], ref['plants_avg']), cmp('must-find found (avg)', card['must_avg'], ref['must_avg']),
                    cmp('known non-issues flagged (total)', card['known_non_issues_total'], ref['known_non_issues_total'], higher=False)])
    ok_prec = cmp('precision, pending counted false (avg %)', card['precision_lo_avg'], ref['precision_avg'])
    card['vs_v2'] = verdict
    if not ok_other: card['keep_change'] = 'no: a recall or non-issue metric is worse than the reference'
    elif ok_prec: card['keep_change'] = 'yes: no metric is worse than the reference'
    elif card['pending_claims'] and card['precision_hi_avg'] >= ref['precision_avg']: card['keep_change'] = 'undecided: rule the pending claims'
    else: card['keep_change'] = 'no: precision is worse than the reference'
    llm.atomic_dump(card, os.path.join(eval_dir, 'scorecard.json'))
    if pending_rows and not os.path.exists(pend_f):
        with open(pend_f, 'w', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=['run', 'cid', 'screens', 'element', 'problem', 'verdict']); w.writeheader(); w.writerows(pending_rows)
    md = [f"# Eval: {vset} set, {n} run(s)", '', f"Compared with the reference agent ({ref['runs']} run(s)). Change rule: {json.load(open(f'{EVAL}/reference/reference_scorecard.json'))['change_rule']}", '',
          '| Metric | This eval | Reference | |', '|---|---|---|---|']
    md += [f'| {a} | {b} | {c} | {d} |' for a, b, c, d in verdict]
    md += ['', f"Precision range: {card['precision_lo_avg']}% (pending claims all false) to {card['precision_hi_avg']}% (all true); {card['pending_claims']} claims pending your ruling.",
           (f"Plants found in at least 2 runs: {', '.join(card['plants_in_2_of_3'])}" if n >= 2 else 'Plant stability needs 2 or more runs.'), '', f"Keep the change: {card['keep_change']}", '',
           'Per run: ' + '; '.join(f"{r['run']}: plants {r['plants']}/{len(plants)}, must-find {r['must']}/{len(must)}, precision {r['precision_lo']}-{r['precision_hi']}%, non-issues {len(r['known_non_issues'])}" for r in rows)]
    if card['pending_claims']: md += ['', f"Rule the pending claims in {os.path.relpath(pend_f)} (verdict: valid, not an issue or deliberate), then run ./eval score {os.path.relpath(eval_dir)}"]
    open(os.path.join(eval_dir, 'scorecard.md'), 'w').write('\n'.join(md) + '\n')
    print('\n'.join(md))
    return card


def main(a):
    if a.resume:
        a.set = json.load(open(os.path.join(a.resume, 'eval.json')))['set']
        a.runs = len(json.load(open(os.path.join(a.resume, 'eval.json')))['runs'])
        print(f'Resuming {os.path.relpath(a.resume)}: finished runs and scores are reused free; the estimate below is an upper bound.')
    screens = os.path.join(EVAL, 'sets', a.set); manifest = os.path.join(screens, 'manifest.csv')
    e = es.estimate(screens, manifest)
    later = e['mid'] - e['by_stage']['screen cards']
    mid = e['mid'] + later * (a.runs - 1) + SCORER_USD_PER_RUN * a.runs
    print(f"Eval on the {a.set} set: {a.runs} run(s) of the agent + scoring.\n" + es.show(e).split('\nEstimated')[0])
    print(f"Estimated cost for the whole eval: about ${mid:.2f} (range ${mid * 0.65:.2f}-${mid * 1.35:.2f}); scoring about ${SCORER_USD_PER_RUN:.2f} per run.")
    if a.set == 'heldout': print('Warning: the held-out set is the one-time test. Every look at it teaches you something about it; use dev for tuning.')
    budget = a.max_usd or round(mid * 1.35 * 1.2, 2)
    llm.EXPECTED_USD.update(es.per_call(e))
    if not a.yes:
        print(f'\nNothing spent. To start, run the same command with --yes (budget stop at ${budget:.2f}).'); return 0
    llm.ALLOW_API_BILLING = getattr(a, 'allow_api_billing', False)
    try: llm.require_plan()   # the agent's calls and the scorer's calls use the same login
    except llm.BillingStop as e:
        print(f'STOPPED (billing): {e}'); return 5
    if a.resume:
        ed = a.resume; runs = json.load(open(os.path.join(ed, 'eval.json')))['runs']
    else:
        ed = os.path.join(EVAL, 'results', time.strftime('%Y-%m-%d_%H%M') + f'_{a.set}')
        runs = [f'run{i + 1}' for i in range(a.runs)]
        os.makedirs(ed, exist_ok=True); llm.atomic_dump({'set': a.set, 'runs': runs, 'started': time.strftime('%Y-%m-%d %H:%M:%S')}, os.path.join(ed, 'eval.json'))
    total = 0.0
    try:
        for r in runs:
            out = os.path.join(ed, r); os.makedirs(out, exist_ok=True)
            prior = llm.start_ledger(os.path.join(out, 'calls.jsonl'))
            llm.MAX_USD = prior + max(0.0, budget - total)          # one budget for the whole eval
            print(f'--- {r}: agent (spent so far ${total:.2f} of ${budget:.2f})'); pl.run(screens, manifest, out)
            total += llm.spent() - prior
            print(f'--- {r}: scoring'); d, c = score_run(out, a.set)
            total += sum(d.get('cost_usd', {}).values()) + (c.get('cost_usd') or 0)
    except (llm.UsageLimit, llm.BudgetStop, RuntimeError, subprocess.TimeoutExpired, ValueError, KeyError) as e:
        print(f'STOPPED: {str(e)[:300]}\nEverything finished so far is saved in {os.path.relpath(ed)}.\n'
              f'Continue with: ./eval run --resume {os.path.relpath(ed)} --yes   (finished parts are reused free)')
        return 3 if isinstance(e, llm.UsageLimit) else 4 if isinstance(e, llm.BudgetStop) else 6
    print(f'Eval spent about ${total:.2f}.')
    compute(ed)
    return 0


def rescore(eval_dir):
    """Free: recompute the scorecard from runs already scored (after you rule pending claims). Never calls a model."""
    if not os.path.exists(os.path.join(eval_dir, 'eval.json')): raise SystemExit(f'{eval_dir} is not a results folder made by ./eval run')
    meta = json.load(open(os.path.join(eval_dir, 'eval.json')))
    unscored = [r for r in meta['runs'] if not os.path.exists(os.path.join(eval_dir, r, 'carry.json'))]
    if unscored: print(f'Not scored yet (left out): {unscored}. Finish them with ./eval run --resume {os.path.relpath(eval_dir)} --yes')
    compute(eval_dir); return 0
