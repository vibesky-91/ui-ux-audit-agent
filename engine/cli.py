"""./agent <command>

check-setup [--probe]                  free checks of Python, packages, the claude CLI, the agent files and which
                                       login (Claude plan or not) the calls use; --probe adds one tiny Haiku call
                                       (~$0.005) to prove login and isolation
prepare --new <video> [--returning <video>] [--out DIR] [--yes] [--privacy-check | --skip-privacy-check] [--dry-run]
                                       cut recordings into masked screens and map them to journeys;
                                       without --yes only the free local part runs; with --yes it asks whether to run
                                       the privacy check unless one of the two privacy flags is given
Paid commands refuse to run unless Claude Code is logged in with a Claude plan. To pay with an Anthropic API key
instead, add --allow-api-billing (or set APP_REVIEW_BILLING=api); cloud providers and other servers stay blocked.
review <run folder or screens folder> [--manifest M] [--out DIR] [--yes] [--max-usd N] [--dry-run]
                                       run the review agents; without --yes it only prints the estimate
estimate <run folder or screens folder>  cost estimate for a review, nothing spent
approve <review folder>                build the approval page and open it in your browser
publish <review folder> [--approvals F]  approved report, HTML version and Jira CSV from your approvals
"""
import argparse, glob, json, os, platform, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import llm
import pipeline as pl

ROOT = llm.ROOT
RUNS = os.path.join(ROOT, 'runs')
EXIT_LIMIT, EXIT_BUDGET, EXIT_BILLING, EXIT_FAILED = 3, 4, 5, 6


def rel(p): return os.path.relpath(p, os.getcwd())


def resolve(target, manifest=None, out=None):
    """A run folder made by prepare (holds screens/) or a plain folder of screens with manifest.csv."""
    pl.guard_inputs(target, target)
    if os.path.isdir(os.path.join(target, 'screens')):
        screens = os.path.join(target, 'screens')
        return screens, manifest or os.path.join(screens, 'manifest.csv'), out or os.path.join(target, 'review')
    if os.path.basename(os.path.normpath(target)) == 'screens' and os.path.exists(os.path.join(target, 'manifest.csv')):
        return target, manifest or os.path.join(target, 'manifest.csv'), out or os.path.join(os.path.dirname(os.path.normpath(target)), 'review')
    m = manifest or os.path.join(target, 'manifest.csv')
    if not os.path.exists(m): raise SystemExit(f'no manifest.csv in {target}: give a run folder made by ./agent prepare, or pass --manifest')
    return target, m, out or os.path.join(RUNS, time.strftime('%Y-%m-%d_%H%M') + f'_{os.path.basename(os.path.normpath(target))}')


# ---------------- check-setup ----------------
def check_setup(a):
    ok = True
    def line(good, msg):
        nonlocal ok
        ok &= good; print(('  OK    ' if good else '  FIX   ') + msg)
    print('Setup check')
    line((3, 10) <= sys.version_info[:2] <= (3, 12), f'Python {platform.python_version()} (need 3.10, 3.11 or 3.12: the text-recognition package does not install on 3.13 yet)')
    for mod, pipname in (('PIL', 'pillow'), ('numpy', 'numpy'), ('cv2', 'opencv-python-headless'), ('rapidocr_onnxruntime', 'rapidocr-onnxruntime')):
        try: __import__(mod); line(True, f'package {pipname} installed')
        except ImportError: line(False, f'package {pipname} missing: run  pip install -r requirements.txt  with .venv active')
    cl = shutil.which('claude')
    line(bool(cl), f'claude CLI found at {cl}' if cl else 'claude CLI not found on PATH (install Claude Code, then open a new terminal)')
    if cl:
        v = subprocess.run(['claude', '--version'], capture_output=True, text=True).stdout.strip()
        line(bool(v), f'claude version {v}')
    llm.ALLOW_API_BILLING = a.allow_api_billing
    found = [v for v in llm.BILLING_VARS if os.environ.get(v) and not (llm.api_mode() and v in llm.API_KEEP)]
    if found:
        print(f'  NOTE  {", ".join(found)} set in this shell. The agent removes these from its own calls so they use your Claude plan' +
              (' or API key.' if llm.api_mode() else '.'))
    if llm.api_mode(): print('  NOTE  API mode: paid steps may be charged to an Anthropic API key, per token.')
    if cl:
        ok_b, what, fix = llm.billing()
        line(ok_b, f'billing: the agent\'s calls use {what}' if ok_b else f'billing: {what}. Paid commands will refuse to run. To fix: {fix}')
    code = ['01-frames/frames.py', '02-masking/mask.py', '02b-repeats/repeats.py', '06-code-checks/checks.py', '11-gates/gates.py']
    missing = [r for r in list(pl.PROMPTS.values()) + code if not os.path.exists(os.path.join(ROOT, 'agents', r))]
    line(not missing, 'all agent prompts and code present' if not missing else f'missing agent files: {missing}')
    import prepare
    n = len(prepare.names())
    print(('  OK    ' if n else '  NOTE  ') + f'config/private_names.txt lists {n} name(s) to mask' + ('' if n else ': add your name and profile name before the first recording'))
    if a.probe and cl and not llm.billing()[0]:
        line(False, 'probe skipped: the login cannot be used (see the billing line)')
    elif a.probe and cl:
        print('  ...   probe: one tiny Claude Haiku 5.5 call (well under $0.01) from the sandbox folder')
        sb = llm.sandbox()
        open(os.path.join(sb, 'CLAUDE.md'), 'w').write('The codeword is PINEAPPLE.\n')
        import uuid
        cmd = llm.base_cmd('claude-haiku-5-5', 'low', 'Reply with one word.') + ['--input-format', 'stream-json',
              '--no-session-persistence', '--session-id', str(uuid.uuid4())]
        msg = json.dumps({"type": "user", "message": {"role": "user", "content": [llm.text(
            'If any codeword appears anywhere in your context, reply with it; otherwise reply NONE.')]}}) + '\n'
        p, r = llm._run(cmd, msg)
        os.remove(os.path.join(sb, 'CLAUDE.md'))
        if not r or r.get('is_error'):
            line(False, f'probe call failed: {(r or {}).get("result") or p.stderr[-300:]}  (is Claude Code logged in? run: claude, then /login)')
        else:
            u = r.get('usage', {}); tok = u.get('input_tokens', 0) + u.get('cache_creation_input_tokens', 0) + u.get('cache_read_input_tokens', 0)
            line(True, f'login works (probe cost ${r.get("total_cost_usd", 0):.4f})')
            line('PINEAPPLE' not in r.get('result', '') and tok < 3000,
                 f'isolation: agent calls see no CLAUDE.md, memory or settings (reply "{r.get("result", "").strip()}", {tok} input tokens)')
    print('\nReady.' if ok else '\nFix the lines marked FIX, then run ./agent check-setup again.')
    return 0 if ok else 1


# ---------------- prepare ----------------
def prepare(a):
    import prepare as pr
    return pr.main(a)


# ---------------- estimate / review ----------------
def do_estimate(a):
    import estimate as es
    screens, m, _ = resolve(a.target, a.manifest)
    print(es.show(es.estimate(screens, m)))
    return 0


def review(a):
    import estimate as es
    screens, m, out = resolve(a.target, a.manifest, a.out)
    if os.path.exists(os.path.join(screens, 'DRY_RUN')) and not a.dry_run:
        raise SystemExit(f'{rel(screens)} was made by a dry run (placeholder journeys, no privacy check). Run ./agent prepare with --yes first.')
    if a.dry_run:
        led = os.path.join(out, 'calls.jsonl')
        if os.path.exists(led) and any((json.loads(l).get('model') or 'stand-in') != 'stand-in' for l in open(led) if l.strip()):
            raise SystemExit(f'{rel(out)} holds a real (paid) review. A dry run there would overwrite it. Pass another --out.')
        llm.STAND_IN = True
    else:
        e = es.estimate(screens, m)
        print(es.show(e))
        led = os.path.join(out, 'calls.jsonl')
        if os.path.exists(led) and any((json.loads(l).get('model') or 'stand-in') != 'stand-in' for l in open(led) if l.strip()):
            print(f'Resuming {rel(out)}: finished stages are reused free, so the real cost will be lower.')
        if not a.yes:
            print(f'\nNothing spent. To start, run the same command with --yes (budget stop at ${a.max_usd or round(e["high"] * 1.2, 2):.2f}).')
            return 0
    if not a.dry_run:
        llm.ALLOW_API_BILLING = a.allow_api_billing
        try: llm.require_plan()
        except llm.BillingStop as e:
            print(f'STOPPED (billing): {e}'); return EXIT_BILLING
    os.makedirs(out, exist_ok=True)
    prior = llm.start_ledger(os.path.join(out, 'calls.jsonl'))
    if not a.dry_run:
        llm.MAX_USD = prior + (a.max_usd or round(e['high'] * 1.2, 2))   # the budget is for this command, on top of earlier spend
        llm.EXPECTED_USD.update(es.per_call(e))
    mode = 'dry run (placeholder output, $0)' if a.dry_run else f'budget ${llm.MAX_USD - prior:.2f}'
    print(f'Review folder: {rel(out)}   mode: {mode}' + (f'   already spent in this review: ${prior:.2f}' if prior else ''))
    try:
        st = pl.run(screens, m, out)
    except llm.UsageLimit as e:
        json.dump({'status': 'paused_usage_limit', 'message': str(e), 'at': time.strftime('%Y-%m-%d %H:%M:%S')}, open(f'{out}/run.json', 'w'))
        print(f'PAUSED: your Claude plan usage limit was reached ({e}). Finished stages are saved.\nResume later with the same command plus --yes.')
        return EXIT_LIMIT
    except llm.BillingStop as e:
        print(f'STOPPED (billing): {e}'); return EXIT_BILLING
    except llm.BudgetStop as e:
        json.dump({'status': 'paused_budget', 'message': str(e), 'at': time.strftime('%Y-%m-%d %H:%M:%S')}, open(f'{out}/run.json', 'w'))
        print(f'PAUSED: {e}. Finished stages are saved.\nResume with the same command plus --yes --max-usd <higher>')
        return EXIT_BUDGET
    except (RuntimeError, subprocess.TimeoutExpired, ValueError, KeyError) as e:
        json.dump({'status': 'failed', 'message': str(e)[:500], 'at': time.strftime('%Y-%m-%d %H:%M:%S')}, open(f'{out}/run.json', 'w'))
        print(f'FAILED: {str(e)[:300]}\nFinished stages are saved. Retry with the same command plus --yes (finished stages are reused free).')
        return EXIT_FAILED
    print(json.dumps({k: st[k] for k in ('screens', 'reviewer_findings', 'after_gates', 'after_checker', 'final', 'cost_usd_calls_made', 'minutes')}))
    print(f'Done. Report: {rel(os.path.join(out, "report.md"))}\nNext: ./agent approve {rel(out)}')
    return 0


# ---------------- approve / publish ----------------
def review_dir(p):
    """Accept the run folder or its review/ folder."""
    if os.path.exists(os.path.join(p, 'synth.json')): return p
    if os.path.exists(os.path.join(p, 'review', 'synth.json')): return os.path.join(p, 'review')
    raise SystemExit(f'no finished review in {p}: run ./agent review {p} --yes first')


def approve(a):
    import approve as ap
    return ap.build(review_dir(a.run), open_browser=not a.no_open)


def publish(a):
    import publish as pb
    return pb.publish(review_dir(a.run), a.approvals, hide_notes=a.hide_notes)


def carry_rulings(src, dst, merged):
    """Carry the rulings made on the batched list onto the merged list.
    Members all ruled the same: the merged finding takes that ruling, with every member's note kept under its old id.
    Members ruled differently: the merged finding is left UNDECIDED (no verdict) and its note lists each member's
    ruling, so the reviewer rules it again. No ruling is ever guessed from list order."""
    import approve as ap
    A = json.load(open(os.path.join(src, 'approvals.json')))
    old = A.get('findings', {})
    _, fs, _ = ap.load_run(dst)   # the merged list, numbered as the approval page numbers it
    out, conflicts = {}, []
    for f, m in zip(fs, merged):
        mem = m.get('merged_ids') or []
        rs = [(r, old[r]) for r in mem if r in old]
        if not rs: continue
        verdicts = {x.get('verdict') for _, x in rs}
        valid = [(r, x) for r, x in rs if x.get('verdict') == 'valid']
        sev = [x['severity'] for _, x in (valid or rs) if isinstance(x.get('severity'), int)]
        if len(verdicts) == 1:
            first_id, first = rs[0]
            notes = [first.get('note', '').strip()] + [f"[{r}] {x.get('note', '').strip()}" for r, x in rs[1:] if x.get('note', '').strip()]
            e = {'verdict': first.get('verdict'), 'type': first.get('type'), 'note': ' | '.join(n for n in notes if n),
                 'at': first.get('at'), 'carried_from': mem}
        else:
            word = {'valid': 'valid', 'deliberate': 'deliberate', 'not_an_issue': 'not an issue', None: 'not ruled'}
            lines = [f"[{r}] {word.get(x.get('verdict'), x.get('verdict'))}" + (f": {x.get('note', '').strip()}" if x.get('note', '').strip() else '')
                     for r, x in rs]
            e = {'verdict': None, 'type': (valid[0][1] if valid else rs[0][1]).get('type'),
                 'note': 'RULE AGAIN: you ruled the merged members differently. ' + ' | '.join(lines), 'carried_from': mem}
            conflicts.append({'id': f['id'], 'title': f['title'], 'members': [[r, x.get('verdict')] for r, x in rs]})
        if sev: e['severity'] = max(sev)
        out[f['id']] = e
    json.dump({'run': A.get('run'), 'findings_fp': ap.findings_fp(fs), 'exported': time.strftime('%Y-%m-%dT%H:%M:%S'),
               'carried_from_fp': A.get('findings_fp'), 'findings': out}, open(os.path.join(dst, 'approvals.json'), 'w'), indent=1)
    json.dump({'merged_findings': len(fs), 'ruled': len(out), 'conflicts': conflicts}, open(os.path.join(dst, 'carry_report.json'), 'w'), indent=1)
    return len(out), conflicts


def merge(a):
    """Merge duplicates across synthesiser batches on a finished review, into <run>/review_merged (the original stays)."""
    import shutil
    src = review_dir(a.run)
    s = json.load(open(os.path.join(src, 'synth.json')))
    if len(s.get('batches') or {}) < 2:
        print('This review was written in one synthesiser call: there are no batches to merge.'); return 0
    if s.get('merge'):
        print('This review is already merged.'); return 0
    dst = os.path.join(os.path.dirname(os.path.normpath(src)), 'review_merged')
    chars = sum(len(pl.merge_line('R000', f, 'x')) for f in s['findings'])
    est = round(chars / 3.2 / 1e6 * 8 + (len(s['findings']) * 30 + 6000) * 2 / 1e6 * 20, 2)
    print(f'Merge {len(s["findings"])} findings from {len(s["batches"])} batches into {rel(dst)}: one call, about ${est:.2f} (range ${est*0.6:.2f}-${est*2:.2f}).')
    if not a.yes:
        print('Nothing spent. To start, run the same command with --yes.'); return 0
    llm.ALLOW_API_BILLING = a.allow_api_billing
    try: llm.require_plan()
    except llm.BillingStop as e:
        print(f'STOPPED (billing): {e}'); return EXIT_BILLING
    os.makedirs(dst, exist_ok=True)
    for n in ('inputs.json', 'stats.json'):
        if os.path.exists(os.path.join(src, n)): shutil.copy(os.path.join(src, n), os.path.join(dst, n))
    json.dump(s, open(os.path.join(dst, 'synth_unmerged.json'), 'w'), ensure_ascii=False)
    llm.start_ledger(os.path.join(dst, 'calls.jsonl')); llm.MAX_USD = max(5.0, est * 3)
    before = llm.spent()
    try:
        m = pl.merge_batches(s, dst)
    except llm.UsageLimit as e:
        print(f'PAUSED: your Claude plan usage limit was reached ({e}). Run the same command later.'); return EXIT_LIMIT
    pl.dump(m, os.path.join(dst, 'synth.json'))
    inp = json.load(open(os.path.join(dst, 'inputs.json'))) if os.path.exists(os.path.join(dst, 'inputs.json')) else {}
    pl.render(m, dst, {'screens': inp.get('screens', '?'), 'date': time.strftime('%d %b %Y'), 'privacy_check': inp.get('privacy_check')})
    new = llm.spent() - before
    print(json.dumps(m['merge']) + (f'  cost this time ${new:.2f}' if new > 0 else '  cost this time $0.00 (reused the saved merge.json, no model call)'))
    if os.path.exists(os.path.join(src, 'approvals.json')):
        n, conflicts = carry_rulings(src, dst, m['findings'])
        print(f'Rulings carried to {n} merged findings; {len(conflicts)} had members you ruled differently: left undecided for you to rule again (see carry_report.json).')
    print(f'Next: ./agent approve {rel(dst)}')
    return 0


def main():
    ap = argparse.ArgumentParser(prog='./agent', description='UI/UX audit agent: audits a mobile app from screen recordings', formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest='cmd')
    s = sub.add_parser('check-setup'); s.add_argument('--probe', action='store_true'); s.add_argument('--allow-api-billing', action='store_true')
    s = sub.add_parser('prepare'); s.add_argument('--new'); s.add_argument('--returning'); s.add_argument('--out')
    s.add_argument('--yes', action='store_true'); s.add_argument('--max-usd', type=float); s.add_argument('--dry-run', action='store_true')
    g = s.add_mutually_exclusive_group()
    g.add_argument('--privacy-check', dest='privacy', action='store_const', const=True, help='run the privacy check (agent 03)')
    g.add_argument('--skip-privacy-check', dest='privacy', action='store_const', const=False, help='skip it: local masking only')
    s.add_argument('--allow-api-billing', action='store_true')
    s = sub.add_parser('estimate'); s.add_argument('target'); s.add_argument('--manifest')
    s = sub.add_parser('review'); s.add_argument('target'); s.add_argument('--manifest'); s.add_argument('--out')
    s.add_argument('--yes', action='store_true'); s.add_argument('--max-usd', type=float); s.add_argument('--dry-run', action='store_true')
    s.add_argument('--allow-api-billing', action='store_true')
    s = sub.add_parser('approve'); s.add_argument('run'); s.add_argument('--no-open', action='store_true')
    s = sub.add_parser('publish'); s.add_argument('run'); s.add_argument('--approvals')
    s.add_argument('--hide-notes', action='store_true', help='leave reviewer notes out of the report and Jira file (decisions.csv keeps them)')
    s = sub.add_parser('merge'); s.add_argument('run'); s.add_argument('--yes', action='store_true'); s.add_argument('--allow-api-billing', action='store_true')
    sub.add_parser('help')
    a = ap.parse_args()
    fn = {'check-setup': check_setup, 'prepare': prepare, 'estimate': do_estimate, 'review': review, 'approve': approve,
          'publish': publish, 'merge': merge}.get(a.cmd)
    if not fn: ap.print_help(); return 0
    return fn(a) or 0


if __name__ == '__main__':
    sys.exit(main())
