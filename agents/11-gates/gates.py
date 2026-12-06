"""Agent 11: gates (code, no model). Two checks on every reviewer finding before the checker sees it.

Contract gate: the finding must have every required field, name real screens and give a valid evidence box.
Scope gate: drop findings about things outside the review (the platform's system UI and the third-party UI listed in
config/app.json, masked areas, status and
gesture bars, things the captures never show), and contrast or touch-size claims without a code measurement.
Also: a severity 3 or 4 finding without a named principle is lowered to 2, and each quote is checked against the
text the screen cards read.

"""
import difflib, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'engine'))
import app_config

REQ = ['screens', 'element', 'problem', 'check_id', 'severity', 'status', 'action']
SYSTEM_UI = app_config.gate_patterns() + [r'\bmasked\b', r'status bar', r'gesture bar', r'home indicator']
NOT_CAPTURED = [r'not captured', r'no captured screen', r'isn.t captured', r'never shown in (the|these) (screens|captures)']


def texts_of(cards, screens):
    return [t['text'] for s in screens for t in cards.get(s, {}).get('texts', [])]


def quote_found(q, cands):
    n = lambda s: re.sub(r'\s+', ' ', s).strip()
    q = n(q)
    if not q: return True
    for c in cands:
        c = n(c)
        if q in c or c in q and len(c) > 0.6 * len(q): return True
        if difflib.SequenceMatcher(None, q, c).ratio() >= 0.9: return True
    return False


def gates(reviews, cards, facts):
    fmap = {f['id']: f for f in facts}
    kept, log = [], []
    i = 0
    for r in reviews:
        for f in r.get('findings', []):
            i += 1; f['fid'] = f'F{i:02d}'; f['lens'] = r['lens']
            miss = [k for k in REQ if f.get(k) in (None, '', [])]
            bad_scr = [s for s in f.get('screens', []) if s not in cards]
            box = f.get('box') or []
            bad_box = bool(box) and (len(box) != 4 or not all(isinstance(v, (int, float)) and -0.01 <= v <= 1.01 for v in box))
            if miss or bad_scr or not f.get('screens') or bad_box:
                log.append({'fid': f['fid'], 'gate': 'contract', 'why': f'missing {miss} unknown screens {bad_scr} bad box {bad_box}'}); continue
            if int(f['severity']) >= 3 and not f.get('principle'):
                f['severity'] = 2; f['gate_note'] = 'severity 3+ without a principle: lowered to 2'
            el_blob = ' '.join(str(f.get(k, '')) for k in ('element', 'quote')).lower()   # system UI is judged on the element itself
            pr_blob = str(f.get('problem', '')).lower()
            hit = next((p for p in SYSTEM_UI if re.search(p, el_blob)), None) or next((p for p in NOT_CAPTURED if re.search(p, pr_blob)), None)
            if hit:
                log.append({'fid': f['fid'], 'gate': 'scope', 'why': f'matches out-of-scope pattern "{hit}"'}); continue
            cid = str(f.get('check_id', '')).upper()
            if cid in ('CONTRAST-FAIL', 'TOUCH-TARGET'):
                cf = fmap.get(f.get('code_fact', ''))
                if not cf:
                    log.append({'fid': f['fid'], 'gate': 'scope', 'why': 'contrast/size claim without a code measurement'}); continue
                f['measurement'] = cf['fact']
            f['quote_check'] = 'found in screen card' if quote_found(f.get('quote', ''), texts_of(cards, f['screens'])) else 'NOT found in the screen cards: verify on the screenshot'
            if f.get('code_fact') in fmap: f['measurement'] = fmap[f['code_fact']]['fact']
            kept.append(f)
    return kept, log
