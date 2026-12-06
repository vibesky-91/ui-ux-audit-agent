"""The review stage: the fixed order of the review agents. Called by ./agent review (see engine/cli.py).

  05 screen cards (model, one call per screen)      06 code checks (code)
  07-10 four lens reviewers (model, in parallel)    11 gates (code)
  12 checker + zoomed re-check (model)              13 synthesiser (model)      -> report.md, then you approve

Input: a prepared folder (./agent prepare): masked screens, manifest.csv and capture_notes.md.
Every model call gets only: the prompts in agents/, context/app_brief.md (+ the run's capture notes),
context/review_rubric.md, the manifest, the screens, and the earlier stages' outputs.

Each stage saves its output with a fingerprint of its prompt, model, effort and inputs, and reuses it when nothing
changed, so a stopped run resumes where it stopped without paying twice.
"""
import csv, hashlib, importlib.util, io, json, os, re, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import llm, app_config

ROOT = llm.ROOT
AGENTS = os.path.join(ROOT, 'agents')


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


CODE_CHECKS_PATH = os.path.join(AGENTS, '06-code-checks', 'checks.py')
code_checks = _load('code_checks', CODE_CHECKS_PATH)
_g = _load('gates', os.path.join(AGENTS, '11-gates', 'gates.py'))
gates, quote_found, texts_of = _g.gates, _g.quote_found, _g.texts_of

# Prompt names used by the stage code -> the file each agent owns.
PROMPTS = {
    'privacy.md': '03-privacy-check/prompt.md',
    'journeys.md': '04-journey-map/prompt.md',
    'classifier.md': '05-screen-cards/prompt.md',
    'reviewer_common.md': '_reviewer-shared/common.md',
    'split_scope.md': '_reviewer-shared/split_scope.md',
    'lens_ui.md': '07-reviewer-ui/prompt.md',
    'lens_comm.md': '08-reviewer-comm/prompt.md',
    'lens_flow.md': '09-reviewer-flow/prompt.md',
    'lens_whole.md': '10-reviewer-whole/prompt.md',
    'cross_pass.md': '10-reviewer-whole/cross_pass.md',
    'checker.md': '12-checker/prompt.md',
    'recheck.md': '12-checker/recheck.md',
    'synthesiser.md': '13-synthesiser/prompt.md',
    'merge.md': '13b-merge/prompt.md',
}
_ptext = {}
def P(n):
    if n not in _ptext: _ptext[n] = app_config.fill(open(os.path.join(AGENTS, PROMPTS[n]), encoding='utf-8').read())   # {app}, {platform}, {user}, ...
    return _ptext[n]


def severity_policy():
    """The severity policy section of the rubric: one source for every stage that sets severity."""
    r = app_config.fill(open(os.path.join(ROOT, 'context', 'review_rubric.md'), encoding='utf-8').read())
    m = re.search(r'^## Severity policy.*?(?=^## |\Z)', r, re.S | re.M)
    return m.group(0).strip() if m else ''


def SYNTH():
    """The synthesiser prompt plus the severity policy (the synthesiser call does not receive the rubric)."""
    return P('synthesiser.md') + '\n\nSEVERITY POLICY (from the review rubric)\n' + severity_policy()


IMG_JPEG = False        # part of the stage fingerprints; screens are always sent as PNG
SPLIT = False           # set per run: True above 30 screens (reviewers and checker then run per journey)
SPLIT_ABOVE = 30        # many PNGs in one request exceed the API's 32 MB limit; journeys keep each request under it
JOURNEY_MAX = 22        # a journey with more screens is reviewed in parts of at most this many screens
JOURNEYS = []           # set per run from the screen IDs (J1-01 -> J1), in manifest order
CHECK_MAX_IMAGES = 30   # cap on screens per checker batch
MAX_REQ_BYTES = 20_000_000   # screens per request are also capped by size (base64 adds a third; the API limit is 32 MB)
# Long runs (about 230 screens and more). Opus 5.5 reads up to 1M tokens and writes up to 128k per call.
CROSS_MAX_TOKENS = 750_000   # cross-journey pass input, estimated as characters / 2 (measured 2.2 on these cards)
CHECK_MAX_FINDINGS = 150     # findings per checker batch (about 260 output tokens each)
SYNTH_SINGLE_MAX = 380       # above this many checked findings (about 100 screens) one reply would near the 128k output limit
SYNTH_BATCH_MAX = 150        # findings per synthesiser batch (about 320 output tokens each)
CROSS_FACT_SKIP = ('contrast', 'cut-text', 'sibling-size')   # single-screen facts, dropped from a shortened cross pass


def _bytes(img_dir, rows):
    return sum(os.path.getsize(f'{img_dir}/{r["screen_id"]}.png') for r in rows)


def _chunks(rows, img_dir, max_n):
    """Consecutive groups of at most max_n screens and at most MAX_REQ_BYTES."""
    out, cur, size = [], [], 0
    for r in rows:
        b = os.path.getsize(f'{img_dir}/{r["screen_id"]}.png')
        if cur and (len(cur) >= max_n or size + b > MAX_REQ_BYTES): out.append(cur); cur, size = [], 0
        cur.append(r); size += b
    if cur: out.append(cur)
    return out
CROPS = None            # set per run: <run>/_crops (zoomed crops for the re-check)
CACHE = os.path.join(ROOT, 'runs', '_cache', 'cards')   # screen cards shared across runs, keyed by fingerprint

# ---------- guard: what may reach an agent ----------
# A folder holding answer keys or rulings carries a file named .no-agent-access; no input may come from inside it.
MARKER = '.no-agent-access'
FORBIDDEN_NAMES = re.compile(r'(bug_key|gold_labels|screen_list|human_labels|rulings[^/]*|library_groups|key_[a-z]+)\.(csv|json|txt|md)$', re.I)


def _blocked_dir(path):
    d = os.path.realpath(path if os.path.isdir(path) else os.path.dirname(path))
    while True:
        if os.path.exists(os.path.join(d, MARKER)): return d
        up = os.path.dirname(d)
        if up == d: return None
        d = up


def guard_inputs(img_dir, manifest):
    """Stop the run if an input comes from a protected folder (answer key, rulings, scorer) or is named like one."""
    for p in [img_dir, manifest]:
        rp = os.path.realpath(p)
        b = _blocked_dir(rp)
        if b: raise SystemExit(f'PRIVACY STOP: {p} is inside {b}, which is marked {MARKER}: no agent may read it.')
        if FORBIDDEN_NAMES.search(os.path.basename(rp)):
            raise SystemExit(f'PRIVACY STOP: {p} looks like an answer-key or rulings file, which no agent may read.')
    for n, rel in PROMPTS.items():
        rp = os.path.realpath(os.path.join(AGENTS, rel))
        if not rp.startswith(os.path.realpath(AGENTS) + os.sep):
            raise SystemExit(f'PRIVACY STOP: prompt {n} resolves outside agents/: {rp}')


def inputs(img_dir, manifest):
    """Rows of the manifest, the screenshots folder, the brief, the rubric, and the manifest text (the screen list)."""
    guard_inputs(img_dir, manifest)
    rows = list(csv.DictReader(open(manifest, encoding='utf-8-sig')))
    need = ['screen_id', 'journey', 'step', 'area', 'account', 'capture', 'review_scope']
    miss = [c for c in need if c not in (rows[0].keys() if rows else [])]
    if miss: raise SystemExit(f'manifest {manifest} is missing columns: {miss}')
    bad = []
    for r in rows:
        if not re.fullmatch(r'J\d+-\d+', r['screen_id']):
            bad.append(f'{r["screen_id"]!r}: screen IDs must look like J4-13 (journey, dash, step)'); continue
        f = f'{img_dir}/{r["screen_id"]}.png'
        if os.path.exists(f): guard_inputs(os.path.dirname(os.path.realpath(f)), f)   # a symlinked screenshot is checked where it really lives
        if not os.path.exists(f): bad.append(f'{r["screen_id"]}: no {f}')
        elif Image.open(f).size != (code_checks.W, code_checks.H): bad.append(f'{r["screen_id"]}: size {Image.open(f).size}, expected {(code_checks.W, code_checks.H)} (the device in config/app.json)')
    if bad: raise SystemExit('screens not ready:\n  ' + '\n  '.join(bad))
    ctx = os.path.join(ROOT, 'context')
    brief = app_config.fill(open(f'{ctx}/app_brief.md', encoding='utf-8').read())
    notes = os.path.join(os.path.dirname(os.path.abspath(manifest)), 'capture_notes.md')
    if os.path.exists(notes): brief = brief.rstrip('\n') + '\n\n' + open(notes).read()   # this run's capture notes
    return rows, img_dir, brief, app_config.fill(open(f'{ctx}/review_rubric.md', encoding='utf-8').read()), open(manifest, encoding='utf-8-sig').read()


def dump(o, p): llm.atomic_dump(o, p)


def fp(*parts):
    """Fingerprint of everything that determines a stage output: prompt text, model, effort, inputs."""
    h = hashlib.sha256()
    if llm.STAND_IN: h.update(b'STAND-IN')   # dry-run outputs can never be mistaken for, or reused as, real ones
    for x in parts: h.update(x if isinstance(x, bytes) else json.dumps(x, sort_keys=True, ensure_ascii=False).encode())
    return h.hexdigest()[:16]


def reuse(path, f):
    """Reuse a saved output only if it was made from the same prompt, model, effort and inputs."""
    if os.path.exists(path):
        o = json.load(open(path))
        if o.get('_fp') == f: return o
        print(f'  stale output ignored (inputs or settings changed): {path}')
    return None


def from_cache(f, p):
    """A screen card made in an earlier run from the same prompt, model, effort, metadata and screenshot."""
    c = os.path.join(CACHE, f'{f}.json')
    if not llm.STAND_IN and os.path.exists(c):
        card = json.load(open(c))
        if card.get('_fp') == f:
            dump(card, p); return card
    return None


def to_cache(card):
    if llm.STAND_IN: return
    os.makedirs(CACHE, exist_ok=True); dump(card, os.path.join(CACHE, f"{card['_fp']}.json"))


def labelled_images(rows, img_dir):
    b = [llm.text(f'=== SCREENSHOTS ({len(rows)}) ===')]
    for r in rows:
        b += [llm.text(f'Screen {r["screen_id"]}'), llm.image(f'{img_dir}/{r["screen_id"]}.png')]
    return b


# ---------- 05 screen cards (one call per screen, parallel) ----------
def classify(rows, img_dir, out):
    os.makedirs(f'{out}/cards', exist_ok=True)
    def one(r):
        p = f'{out}/cards/{r["screen_id"]}.json'
        meta = ', '.join(f'{k}: {v}' for k, v in r.items() if k != 'core_set')
        f = fp(P('classifier.md'), llm.CFG['classifier'], meta, open(f'{img_dir}/{r["screen_id"]}.png', 'rb').read())
        c = reuse(p, f) or from_cache(f, p)
        if c: return c
        res = llm.call([llm.text(f'Screen metadata: {meta}'), llm.image(f'{img_dir}/{r["screen_id"]}.png'),
                        llm.text('Describe this screen as the JSON object specified.')], P('classifier.md'), 'classifier', log_path=f'{out}/cards/{r["screen_id"]}.log.json')
        card = llm.parse_json(res['text']); card['screen_id'] = r['screen_id']; card['_fp'] = f
        dump(card, p); to_cache(card); return card
    with ThreadPoolExecutor(10) as ex:
        cards = list(ex.map(one, rows))
    return {c['screen_id']: c for c in cards}


def compact_cards(cards):
    out = []
    for sid, c in cards.items():
        out.append(json.dumps({k: c.get(k) for k in ('screen_id', 'purpose', 'state', 'layers', 'texts', 'components', 'masked', 'system_or_third_party', 'unreadable')}, ensure_ascii=False, separators=(',', ':')))
    return '\n'.join(out)


def _r2(b): return [round(v, 2) for v in b] if isinstance(b, list) and all(isinstance(v, (int, float)) for v in b) else b


CROSS_LEVELS = [   # (what a shortened card keeps, the note the cross pass gets)
    None,
    (('text', 'role', 'colour', 'cut', 'box'), ('id', 'type', 'label', 'style', 'state', 'box'),
     'shortened for this long run: text IDs, layers and masked areas left out; boxes rounded'),
    (('text', 'role', 'colour'), ('type', 'label', 'style', 'state'),
     'shortened for this long run: no boxes, layers or text IDs. Give an empty box for your findings'),
    (('text', 'role'), ('type', 'label', 'state'),
     'shortened for this long run: texts and component names only, no styles or boxes. Give an empty box for your findings'),
]


def cross_cards(cards, level):
    if level == 0: return compact_cards(cards)
    tk, ck, _ = CROSS_LEVELS[level]
    out = []
    for sid, c in cards.items():
        d = {'screen_id': c.get('screen_id', sid), 'purpose': c.get('purpose'), 'state': c.get('state'),
             'texts': [{k: _r2(t.get(k)) for k in tk if t.get(k) not in (None, '', False, [])} for t in c.get('texts') or [] if isinstance(t, dict)],
             'components': [{k: _r2(x.get(k)) for k in ck if x.get(k) not in (None, '', [])} for x in c.get('components') or [] if isinstance(x, dict)]}
        out.append(json.dumps(d, ensure_ascii=False, separators=(',', ':')))
    return '\n'.join(out)


def _cross_ctx(brief, rubric, slist, cards, facts, level):
    note = '' if level == 0 else f' ({CROSS_LEVELS[level][2]})'
    fx = facts if level == 0 else [f for f in facts if f.get('kind') not in CROSS_FACT_SKIP]
    return (f'=== APP BRIEF ===\n{brief}\n\n=== REVIEW RUBRIC ===\n{rubric}\n\n=== SCREEN LIST (journey order) ===\n{slist}\n\n'
            f'=== SCREEN CARDS (one JSON per line){note} ===\n{cross_cards(cards, level)}\n\n=== CODE FACTS ===\n' +
            '\n'.join(f'{f["id"]} [{f["kind"]}] {f["fact"]}' for f in fx))


def cross_jobs(brief, rubric, slist, cards, facts):
    """The cross-journey pass: all cards in one call when they fit (unchanged for runs up to about 180 screens);
    otherwise shortened cards (level 1, then 2: styles kept, boxes dropped); if level 2 does not fit either, several
    calls, each with every k-th screen of every journey, so a pattern that recurs across journeys still meets in one
    call (a one-off pair of screens in different calls is not seen by this pass). Level 3 (no styles) is the last
    resort for very long runs."""
    for level in (0, 1, 2):
        t = _cross_ctx(brief, rubric, slist, cards, facts, level)
        if len(t) // 2 <= CROSS_MAX_TOKENS: return [('whole@cross', t)]
    byj = {}
    for sid in cards: byj.setdefault(sid.split('-')[0], []).append(sid)
    for level in (2, 3):
        for k in range(2, 9):
            groups = [[s for j in byj.values() for s in j[i::k]] for i in range(k)]
            texts = [_cross_ctx(brief, rubric, slist, {s: cards[s] for s in g}, facts, level) for g in groups]
            if all(len(t) // 2 <= CROSS_MAX_TOKENS for t in texts):
                return [(f'whole@cross{i + 1}', t) for i, t in enumerate(texts)]
    return [(f'whole@cross{i + 1}', t) for i, t in enumerate(texts)]   # beyond about 3,000 screens: sent as is


# ---------- 07-10 four reviewers in parallel ----------
def review(rows, img_dir, brief, rubric, slist, cards, facts, out):
    common = P('reviewer_common.md')
    ctx = [llm.text(f'=== APP BRIEF ===\n{brief}\n\n=== REVIEW RUBRIC ===\n{rubric}\n\n=== SCREEN LIST (journey order) ===\n{slist}\n\n'
                    f'=== SCREEN CARDS (one JSON per line) ===\n{compact_cards(cards)}\n\n=== CODE FACTS ===\n' +
                    '\n'.join(f'{f["id"]} [{f["kind"]}] {f["fact"]}' for f in facts))] + labelled_images(rows, img_dir)
    lenses = ['ui', 'comm', 'flow', 'whole']
    ctx_fp = fp(common, llm.CFG['reviewer'], IMG_JPEG, [b.get('text') for b in ctx if b['type'] == 'text'],
                [hashlib.sha256(open(f'{img_dir}/{r["screen_id"]}.png', 'rb').read()).hexdigest() for r in rows])
    done = {l: reuse(f'{out}/review_{l}.json', fp(ctx_fp, P(f'lens_{l}.md'))) for l in lenses}
    todo = [l for l in lenses if not done[l]]
    if not todo: return [done[l] for l in lenses]
    if llm.CFG['reviewer'].get('shared_input', 'none') != 'none':
        raise SystemExit('config: reviewer shared_input must be "none"')
    def one(lens):
        task = '=== YOUR TASK ===\n' + P(f'lens_{lens}.md') + '\nReturn the JSON object now.'
        res = llm.call(ctx + [llm.text(task)], common, 'reviewer', log_path=f'{out}/review_{lens}.log.json')
        r = llm.parse_json(res['text']); r['lens'] = lens; r['_fp'] = fp(ctx_fp, P(f'lens_{lens}.md')); dump(r, f'{out}/review_{lens}.json'); return r
    with ThreadPoolExecutor(4) as ex:
        new = dict(zip(todo, ex.map(one, todo)))
    return [done[l] or new[l] for l in lenses]


# ---------- 07-10 above 30 screens: reviewers per journey + one cross-journey pass on cards ----------
def review_split(rows, img_dir, brief, rubric, slist, cards, facts, out):
    """Per journey: the four unchanged lenses, each with that journey's screenshots, cards and code facts and the full
    screen list. Then one cross-journey pass: the whole-app lens on all cards and code facts, no screenshots."""
    common = P('reviewer_common.md')
    lenses = ['ui', 'comm', 'flow', 'whole']
    jobs = []
    parts = []
    for j in JOURNEYS:
        allj = [r for r in rows if r['screen_id'].split('-')[0] == j]
        if len(allj) <= JOURNEY_MAX and _bytes(img_dir, allj) <= MAX_REQ_BYTES: parts.append((j, j, allj))
        else:   # a long journey is reviewed in consecutive parts so each request stays under the size limit
            n = max(-(-len(allj) // JOURNEY_MAX), -(-_bytes(img_dir, allj) // MAX_REQ_BYTES))
            size = -(-len(allj) // n)
            chunks = [c for i in range(n) for c in _chunks(allj[i * size:(i + 1) * size], img_dir, JOURNEY_MAX)]
            for i, chunk in enumerate(chunks):
                parts.append((f'{j}p{i + 1}', f'{j} (part {i + 1} of {len(chunks)}: {chunk[0]["screen_id"]} to {chunk[-1]["screen_id"]})', chunk))
    for j, label, jrows in parts:
        jids = {r['screen_id'] for r in jrows}
        jcards = {k: v for k, v in cards.items() if k in jids}
        jfacts = [f for f in facts if set(f.get('screens', [])) & jids]
        scope = P('split_scope.md').replace('{journey}', label).replace('{n}', str(len(jrows)))
        ctx = [llm.text(f'=== APP BRIEF ===\n{brief}\n\n=== REVIEW RUBRIC ===\n{rubric}\n\n=== SCREEN LIST (journey order) ===\n{slist}\n\n'
                        f'{scope}\n\n=== SCREEN CARDS (one JSON per line) ===\n{compact_cards(jcards)}\n\n=== CODE FACTS ===\n' +
                        '\n'.join(f'{f["id"]} [{f["kind"]}] {f["fact"]}' for f in jfacts))] + labelled_images(jrows, img_dir)
        ctx_fp = fp(common, llm.CFG['reviewer'], 'split', [b.get('text') for b in ctx if b['type'] == 'text'],
                    [hashlib.sha256(open(f'{img_dir}/{r["screen_id"]}.png', 'rb').read()).hexdigest() for r in jrows])
        for l in lenses:
            jobs.append((f'{l}@{j}', ctx, ctx_fp, '=== YOUR TASK ===\n' + P(f'lens_{l}.md') + '\nReturn the JSON object now.'))
    for name, xt in cross_jobs(brief, rubric, slist, cards, facts):
        xctx = [llm.text(xt)]
        xfp = fp(common, llm.CFG['reviewer'], 'cross', xctx[0]['text'])
        jobs.append((name, xctx, xfp, '=== YOUR TASK ===\n' + P('lens_whole.md') + '\n\n' + P('cross_pass.md') + '\nReturn the JSON object now.'))

    def one(job):
        name, ctx, cfp, task = job
        path = f'{out}/review_{name.replace("@", "_")}.json'
        f_ = fp(cfp, task)
        r = reuse(path, f_)
        if r: return r
        res = llm.call(ctx + [llm.text(task)], common, 'reviewer', log_path=path.replace('.json', '.log.json'))
        r = llm.parse_json(res['text']); r['lens'] = name; r['_fp'] = f_; dump(r, path); return r
    with ThreadPoolExecutor(6) as ex:
        return list(ex.map(one, jobs))


def check_split(rows, img_dir, brief, rubric, slist, found, out):
    """Checker in batches: findings inside one journey are checked with that journey's screenshots; findings spanning
    journeys are checked with only the screenshots they name, at most CHECK_MAX_IMAGES per batch. Same checker prompt."""
    p = f'{out}/check.json'
    cf = fp(P('checker.md'), P('recheck.md'), llm.CFG['checker'], llm.CFG['recheck'], 'split', [fline(f) for f in found])
    c = reuse(p, cf)
    if c: return c
    rub_rules = rubric.split('## Severity')[0]
    byid = {r['screen_id']: r for r in rows}
    batches = []
    big = set()
    for j in JOURNEYS:
        jrows = [r for r in rows if r['screen_id'].split('-')[0] == j]
        fs = [f for f in found if f['screens'] and all(s.split('-')[0] == j for s in f['screens'])]
        if len(jrows) > CHECK_MAX_IMAGES or _bytes(img_dir, jrows) > MAX_REQ_BYTES: big.add(j); continue   # too big for one request: batch by named screens below
        for i in range(0, len(fs), CHECK_MAX_FINDINGS):   # more findings than one reply can hold: same screens, several calls
            batches.append((j if i == 0 else f'{j}_{i // CHECK_MAX_FINDINGS + 1}', jrows, fs[i:i + CHECK_MAX_FINDINGS]))
    cross = [f for f in found if not (f['screens'] and len({s.split('-')[0] for s in f['screens']}) == 1) or f['screens'][0].split('-')[0] in big]
    cur, cur_ids, k = [], set(), 0
    for f in cross:
        ids = set(f['screens'])
        if cur and (len(cur_ids | ids) > CHECK_MAX_IMAGES or len(cur) >= CHECK_MAX_FINDINGS
                    or _bytes(img_dir, [byid[x] for x in cur_ids | ids]) > MAX_REQ_BYTES):
            k += 1; batches.append((f'cross{k}', [byid[s] for s in sorted(cur_ids, key=lambda x: list(byid).index(x))], cur)); cur, cur_ids = [], set()
        cur.append(f); cur_ids |= ids
    if cur:
        k += 1; batches.append((f'cross{k}', [byid[s] for s in sorted(cur_ids, key=lambda x: list(byid).index(x))], cur))
    def one(batch):
        name, brows, fs = batch
        lp = f'{out}/check_{name}.log.json'
        bf = fp(cf, name, [fline(f) for f in fs])
        if os.path.exists(lp) and json.load(open(lp)).get('_fp') == bf:
            res = json.load(open(lp))
        else:
            res = llm.call([llm.text(f'=== APP BRIEF ===\n{brief}\n\n=== RUBRIC: EVIDENCE RULES AND CHECKER QUESTIONS ===\n{rub_rules}\n\n=== SCREEN LIST ===\n{slist}')]
                           + labelled_images(brows, img_dir)
                           + [llm.text('=== FINDINGS TO CHECK (one JSON per line) ===\n' + '\n'.join(fline(f) for f in fs) + '\n\nReturn the JSON object now.')],
                           P('checker.md'), 'checker', log_path=lp)
            got = {x['fid']: x for x in llm.parse_json(res['text'])['verdicts']}   # an unreadable reply is not saved as done
            res['_fp'] = bf; dump(res, lp); return got
        return {x['fid']: x for x in llm.parse_json(res['text'])['verdicts']}
    v = {}
    with ThreadPoolExecutor(4) as ex:   # batches are independent; each saves its own reply, so a stopped run resumes
        for got in ex.map(one, batches): v.update(got)
    no_ev = [f for f in found if v.get(f['fid'], {}).get('q1') == 'no' and f.get('box') and len(f['box']) == 4]
    rv = {}
    if no_ev:
        rv = recheck(no_ev, img_dir, out)
    dump({'verdicts': v, 'recheck': rv, 'batches': [(n, len(br), len(fs)) for n, br, fs in batches], '_fp': cf}, p)
    return {'verdicts': v, 'recheck': rv}


# ---------- 11 gates live in agents/11-gates/gates.py ----------


# ---------- 12 checker (+ one re-check with zoomed crops for "no evidence") ----------
def fline(f):
    keys = ['fid', 'lens', 'screens', 'element', 'box', 'quote', 'quote_check', 'problem', 'why', 'check_id', 'severity', 'principle', 'status', 'action', 'measurement']
    return json.dumps({k: f.get(k) for k in keys if f.get(k) not in (None, '')}, ensure_ascii=False)


def crop_block(img_dir, sid, box):
    im = Image.open(f'{img_dir}/{sid}.png').convert('RGB'); W, H = im.size
    x0, y0, x1, y1 = box
    pad = 0.06
    c = im.crop((max(0, int((x0 - pad) * W)), max(0, int((y0 - pad) * H)), min(W, int((x1 + pad) * W)), min(H, int((y1 + pad) * H))))
    if c.width < 400: c = c.resize((400, max(1, int(c.height * 400 / c.width))))
    b = io.BytesIO(); c.save(b, 'PNG'); os.makedirs(CROPS, exist_ok=True); p = f'{CROPS}/{sid}_{abs(hash(tuple(box)))}.png'
    tmp = f'{p}.{threading.get_ident()}.tmp'; open(tmp, 'wb').write(b.getvalue()); os.replace(tmp, p)   # parallel re-checks can write the same crop
    return llm.image(p)


def check(rows, img_dir, brief, rubric, slist, found, out):
    p = f'{out}/check.json'
    cf = fp(P('checker.md'), P('recheck.md'), llm.CFG['checker'], llm.CFG['recheck'], IMG_JPEG, [fline(f) for f in found])
    c = reuse(p, cf)
    if c: return c
    rub_rules = rubric.split('## Severity')[0]
    lp = f'{out}/check.log.json'
    if os.path.exists(lp) and json.load(open(lp)).get('_fp') == cf:   # resume: reuse the first checker call if it completed
        res = json.load(open(lp))
    else:
      res = llm.call([llm.text(f'=== APP BRIEF ===\n{brief}\n\n=== RUBRIC: EVIDENCE RULES AND CHECKER QUESTIONS ===\n{rub_rules}\n\n=== SCREEN LIST ===\n{slist}')]
                   + labelled_images(rows, img_dir)
                   + [llm.text('=== FINDINGS TO CHECK (one JSON per line) ===\n' + '\n'.join(fline(f) for f in found) + '\n\nReturn the JSON object now.')],
                   P('checker.md'), 'checker', log_path=f'{out}/check.log.json')
      llm.parse_json(res['text'])['verdicts']   # an unreadable reply is not saved as done
      res['_fp'] = cf; dump(res, lp)
    v = {x['fid']: x for x in llm.parse_json(res['text'])['verdicts']}
    # one send-back for findings whose evidence the checker could not see
    no_ev = [f for f in found if v.get(f['fid'], {}).get('q1') == 'no' and f.get('box') and len(f['box']) == 4]
    rv = {}
    if no_ev:
        rv = recheck(no_ev, img_dir, out)
    dump({'verdicts': v, 'recheck': rv, '_fp': cf}, p)
    return {'verdicts': v, 'recheck': rv}


def decide(found, chk):
    kept, dropped = [], []
    for f in found:
        v = chk['verdicts'].get(f['fid'])
        if not v:
            dropped.append((f, 'no checker verdict')); continue
        q1, q2, q3 = v.get('q1'), v.get('q2'), v.get('q3')
        if q1 == 'no':
            if chk['recheck'].get(f['fid'], {}).get('visible') == 'yes':
                q1 = 'yes'; f['checker_note'] = 'evidence confirmed on re-check'
            else:
                dropped.append((f, 'evidence not visible (after re-check)')); continue
        if q2 == 'no':
            dropped.append((f, 'not a real problem: ' + v.get('note', ''))); continue
        if q1 == 'unsure' or q2 == 'unsure':
            f['status'] = 'hypothesis'
        if q3 == 'no' and v.get('severity'):
            f['severity_original'] = f['severity']; f['severity'] = v['severity']
        f['checker_note'] = f.get('checker_note') or v.get('note', '')
        kept.append(f)
    return kept, dropped


def recheck(no_ev, img_dir, out):
    """One second look for findings whose evidence the checker could not see: full screen + zoomed crop each,
    in as few calls as the request size allows."""
    groups, cur, size = [], [], 0
    for f in no_ev:
        b = os.path.getsize(f'{img_dir}/{f["screens"][0]}.png') + 300_000
        if cur and size + b > MAX_REQ_BYTES: groups.append(cur); cur, size = [], 0
        cur.append(f); size += b
    if cur: groups.append(cur)
    def one(kg):
        k, g = kg
        blocks = []
        for f in g:
            sid = f['screens'][0]
            blocks += [llm.text('FINDING ' + fline(f)), llm.text(f'Full screenshot {sid}:'), llm.image(f'{img_dir}/{sid}.png'),
                       llm.text(f'Zoomed crop of the box on {sid}:'), crop_block(img_dir, sid, f['box'])]
        lp = f'{out}/recheck.log.json' if k == 0 else f'{out}/recheck_{k + 1}.log.json'
        rf = fp(P('recheck.md'), llm.CFG['recheck'], [fline(f) for f in g])
        if os.path.exists(lp) and json.load(open(lp)).get('_fp') == rf:   # resume: this group was re-checked already
            r2 = json.load(open(lp))
        else:
            r2 = llm.call(blocks + [llm.text('Return the JSON object now.')], P('recheck.md'), 'recheck', log_path=lp)
            llm.parse_json(r2['text'])['verdicts']   # an unreadable reply is not saved as done
            r2['_fp'] = rf; dump(r2, lp)
        return {x['fid']: x for x in llm.parse_json(r2['text'])['verdicts']}
    rv = {}
    with ThreadPoolExecutor(4) as ex:
        for got in ex.map(one, list(enumerate(groups))): rv.update(got)
    return rv


# ---------- 13 synthesiser ----------
def synth(kept, reviews, cards, out):
    p = f'{out}/synth.json'
    sf = fp(SYNTH(), llm.CFG['synth'], [fline(f) for f in kept])
    s = reuse(p, sf)
    if s: return s
    works = [w for r in reviews for w in r.get('works', [])]
    purposes = {sid: c.get('purpose', '') for sid, c in cards.items()}
    res = llm.call([llm.text('=== CHECKED FINDINGS (one JSON per line) ===\n' + '\n'.join(fline(f) for f in kept) +
                             '\n\n=== REVIEWERS\' STRENGTHS ===\n' + json.dumps(works, ensure_ascii=False) +
                             '\n\n=== SCREEN PURPOSES (from the screen cards) ===\n' + json.dumps(purposes, ensure_ascii=False) + '\n\nReturn the JSON object now.')],
                   SYNTH(), 'synth', log_path=f'{out}/synth.log.json')
    s = llm.parse_json(res['text'])
    # guard: the synthesiser may merge but never drop. Any kept finding it did not reference is added back unchanged.
    referenced = {x for f in s.get('findings', []) for x in (f.get('merged_from') or [])}
    missing = [f for f in kept if f['fid'] not in referenced] if llm.CFG.get('synth_guard') else []   # guard off by default (config: synth_guard)
    for f in missing:
        s.setdefault('findings', []).append({k: f.get(k) for k in ('screens', 'element', 'box', 'quote', 'problem', 'why', 'severity', 'status', 'action', 'check_id', 'principle')} | {'merged_from': [f['fid']], 'added_by_guard': True})
    s['guard'] = {'kept': len(kept), 'referenced': len(referenced & {f['fid'] for f in kept}), 'added_back': len(missing)}
    s['_fp'] = sf; dump(s, p); return s


def synth_split(kept, reviews, cards, out):
    """Above 30 screens: one synthesiser call when its reply fits the output limit (up to SYNTH_SINGLE_MAX checked
    findings); if that reply cannot be parsed, or there are more findings, synthesise in batches by journey (plus one
    batch for findings that span journeys), at most SYNTH_BATCH_MAX findings each, and merge. Same prompt. Two
    batches of one journey cannot merge each other's duplicates; so a duplicate can reach the approval page."""
    lp = f'{out}/synth.log.json'
    if not os.path.exists(f'{out}/synth_batches.json') and len(kept) <= SYNTH_SINGLE_MAX:
        try:
            if os.path.exists(lp) and not os.path.exists(f'{out}/synth.json'):
                raise ValueError('previous single synthesiser reply exists but was not parsed')
            return synth(kept, reviews, cards, out)
        except (ValueError, KeyError, json.JSONDecodeError) as e:
            print(f'single synthesiser call unusable ({str(e)[:80]}); falling back to journey batches')
    groups = {}
    for f in kept:
        js = {x.split('-')[0] for x in f['screens']}
        groups.setdefault(js.pop() if len(js) == 1 else 'cross', []).append(f)
    order = {sid: i for i, sid in enumerate(cards)}
    jobs = []
    for g in [j for j in JOURNEYS if j in groups] + (['cross'] if 'cross' in groups else []):
        fs = groups[g]
        n = -(-len(fs) // SYNTH_BATCH_MAX)
        if n > 1: fs = sorted(fs, key=lambda f: min(order.get(x, 10 ** 6) for x in f['screens']))   # consecutive screens share a batch
        size = -(-len(fs) // n)
        for i in range(n):
            jobs.append((g if n == 1 else f'{g}_{i + 1}', g, i, fs[i * size:(i + 1) * size]))

    def one(job):
        name, g, i, fs = job
        p = f'{out}/synth_{name}.json'
        sf = fp(SYNTH(), llm.CFG['synth'], name, [fline(f) for f in fs])
        s = reuse(p, sf)
        if s: return s
        ids = {x for f in fs for x in f['screens']}
        works = [w for r in reviews for w in r.get('works', []) if re.sub(r'p\d+$', '', r['lens'].split('@')[-1]) == g] if g != 'cross' and i == 0 else []
        purposes = {sid: c.get('purpose', '') for sid, c in cards.items() if sid in ids}
        res = llm.call([llm.text('=== CHECKED FINDINGS (one JSON per line) ===\n' + '\n'.join(fline(f) for f in fs) +
                                 '\n\n=== REVIEWERS\' STRENGTHS ===\n' + json.dumps(works, ensure_ascii=False) +
                                 '\n\n=== SCREEN PURPOSES (from the screen cards) ===\n' + json.dumps(purposes, ensure_ascii=False) + '\n\nReturn the JSON object now.')],
                       SYNTH(), 'synth', log_path=f'{out}/synth_{name}.log.json')
        s = llm.parse_json(res['text']); s['_fp'] = sf; dump(s, p); return s

    merged = {'categories': [], 'findings': [], 'works': [], 'screen_purposes': {}, 'batches': {}}
    with ThreadPoolExecutor(3) as ex:
        results = list(ex.map(one, jobs))
    for (name, g, i, fs), s in zip(jobs, results):
        for c in s.get('categories', []):
            if c not in merged['categories']: merged['categories'].append(c)
        merged['findings'] += s.get('findings', []); merged['works'] += s.get('works', [])
        merged['screen_purposes'].update(s.get('screen_purposes', {}) or {})
        merged['batches'][name] = {'kept_in': len(fs), 'findings_out': len(s.get('findings', []))}
    merged['guard'] = {'kept': len(kept), 'referenced': None, 'added_back': 0}
    dump(merged, f'{out}/synth_batches.json'); dump(merged, f'{out}/synth.json')
    return merged


def merge_line(rid, f, batch):
    return json.dumps({'id': rid, 'batch': batch, 'check': f.get('check_id', ''), 'severity': f.get('severity'),
                       'category': f.get('category', ''), 'title': f.get('title', ''), 'element': f.get('element', ''),
                       'screens': f.get('screens', []), 'problem': (f.get('problem') or '')[:300]}, ensure_ascii=False)


def merge_batches(s, out):
    """Agent 13b: after batched synthesis, group duplicates across batches, make one set of categories and set severity by
    the policy. Never adds or drops a finding. Ids R001... are the approval page's numbering of the batched list."""
    fs = s['findings']
    batch_of = [b for b, v in s.get('batches', {}).items() for _ in range(v.get('findings_out', 0))]
    batch_of += ['?'] * (len(fs) - len(batch_of))
    ids = [f'R{i:03d}' for i in range(1, len(fs) + 1)]
    by_id = dict(zip(ids, fs))
    lines = [merge_line(r, f, b) for r, f, b in zip(ids, fs, batch_of)]
    prompt = P('merge.md') + '\n\nSEVERITY POLICY (from the review rubric)\n' + severity_policy()
    mf = fp(prompt, llm.CFG['merge'], lines)
    g = reuse(f'{out}/merge.json', mf)
    if not g:
        res = llm.call([llm.text(f'=== FINAL FINDINGS FROM {len(set(batch_of))} BATCHES (one JSON per line) ===\n' + '\n'.join(lines) +
                                 '\n\nReturn the JSON object now.')], prompt, 'merge', log_path=f'{out}/merge.log.json')
        g = llm.parse_json(res['text']); g['_fp'] = mf; dump(g, f'{out}/merge.json')
    seen, groups = set(), []
    for grp in g.get('groups', []):
        mem = sorted(m for m in dict.fromkeys(grp.get('members', [])) if m in by_id and m not in seen)
        if mem: seen.update(mem); groups.append(dict(grp, members=mem))
    for r in ids:   # the model left an id out: keep it on its own, unchanged
        if r not in seen: groups.append({'members': [r], 'category': by_id[r].get('category', ''), 'severity': by_id[r].get('severity'), 'unassigned': True})
    merged = []
    for grp in sorted(groups, key=lambda x: x['members'][0]):
        m = [by_id[r] for r in grp['members']]; f = dict(m[0])
        f['screens'] = list(dict.fromkeys(x for q in m for x in q.get('screens', [])))
        if len(m) > 1:
            f['title'] = grp.get('title') or f.get('title', ''); f['problem'] = grp.get('problem') or f.get('problem', '')
        f['category'] = grp.get('category') or f.get('category', '')
        if grp.get('severity') in (1, 2, 3, 4): f['severity'] = grp['severity']
        f['merged_from'] = [x for q in m for x in (q.get('merged_from') or [])]
        f['merged_ids'] = grp['members']
        merged.append(f)
    cats = [c for c in g.get('categories', []) if c] or list(dict.fromkeys(f['category'] for f in merged))
    for f in merged:
        if f['category'] not in cats: cats.append(f['category'])
    info = {'in': len(fs), 'out': len(merged), 'groups_2plus': sum(1 for x in groups if len(x['members']) > 1),
            'unassigned': sum(1 for x in groups if x.get('unassigned'))}
    return dict(s, categories=cats, findings=merged, merge=info)


def md_table(findings, key_title=None):
    lines = [f'| # | Screen IDs | Element | What is wrong | Why it matters to the {app_config.app()["user"]} | Severity |', '|---|---|---|---|---|---|']
    for i, f in enumerate(findings, 1):
        st = f' ({f["status"]})' if f.get('status') == 'hypothesis' else ''
        prob = (f.get('title', '') + ': ' if f.get('title') else '') + f.get('problem', '')
        lines.append(f'| {i} | {", ".join(f["screens"])} | {f.get("element", "")} | {prob}{st} | {f.get("why", "")} | {f.get("severity", "")} |'.replace('\n', ' '))
    return '\n'.join(lines)

def run_name(out):
    """A review lives in <run>/review (or review_merged, review_2, ...): name it after the run."""
    b = os.path.basename(os.path.normpath(out))
    return os.path.basename(os.path.dirname(os.path.normpath(out))) if b == 'review' or b.startswith('review_') else b


PRIVACY_SKIPPED_NOTE = ('**Privacy check skipped.** These screens were masked on your computer only (phone numbers, listed names, '
                        'one-time codes, payment IDs, emails); Claude did not check them for anything the masking missed. '
                        'Look at each screenshot for personal data before sharing.')


def render(s, out, meta):
    title = f'# {app_config.app()["app"]} app review' + (' (DRY RUN: placeholder output, not a real review)' if llm.STAND_IN else '')
    md = [title, '', f'Run `{run_name(out)}` · {meta["screens"]} screens · {meta["date"]}', '',
          'These are the agent\'s findings before your approval. Approve them with `./agent approve` before sharing.', '',
          *([PRIVACY_SKIPPED_NOTE, ''] if meta.get('privacy_check') == 'skipped' else []),
          '## Findings', '', md_table(s['findings']), '', '## What works well', '']
    md += [f'- {", ".join(w.get("screens", []))}: {w.get("what", "")}' for w in s.get('works', [])]
    open(f'{out}/report.md', 'w').write('\n'.join(md) + '\n')


def run(img_dir, manifest, out, until=None):
    """Run every stage in order. Finished stages are reused, so a stopped run resumes where it stopped."""
    global SPLIT, JOURNEYS, CROPS
    t0 = time.time()
    rows, img_dir, brief, rubric, slist = inputs(img_dir, manifest)
    SPLIT = len(rows) > SPLIT_ABOVE or _bytes(img_dir, rows) > MAX_REQ_BYTES
    JOURNEYS = list(dict.fromkeys(r['screen_id'].split('-')[0] for r in rows))
    CROPS = f'{out}/_crops'
    os.makedirs(out, exist_ok=True)
    relroot = lambda p: os.path.relpath(os.path.abspath(p), ROOT) if os.path.abspath(p).startswith(ROOT + os.sep) else os.path.abspath(p)
    pj = os.path.join(img_dir, 'prepare.json')   # written by ./agent prepare: was the privacy check run or skipped?
    privacy = json.load(open(pj)).get('privacy_check') if os.path.exists(pj) else None
    dump({'screens_dir': relroot(img_dir), 'manifest': relroot(manifest), 'screens': len(rows),
          'split_by_journey': SPLIT, 'privacy_check': privacy, 'started': time.strftime('%Y-%m-%d %H:%M:%S')}, f'{out}/inputs.json')
    cards = classify(rows, img_dir, out)
    if until == 'classify': print('stopped after screen cards'); return
    facts_path, ff = f'{out}/code_facts.json', fp(sorted(c.get('_fp', '') for c in cards.values()), open(CODE_CHECKS_PATH).read())
    saved = reuse(facts_path, ff)
    facts = saved['facts'] if saved else code_checks.run(cards, img_dir)
    dump({'facts': facts, '_fp': ff}, facts_path)
    reviews = (review_split if SPLIT else review)(rows, img_dir, brief, rubric, slist, cards, facts, out)
    found, glog = gates(reviews, cards, facts)
    dump({'passed': found, 'dropped': glog}, f'{out}/gates.json')
    open(f'{out}/prechecker.md', 'w').write('# Findings after the code gates, before the checker\n\n' + md_table(found) + '\n')
    chk = (check_split if SPLIT else check)(rows, img_dir, brief, rubric, slist, found, out)
    kept, dropped = decide(found, chk)
    dump({'kept': kept, 'dropped': [dict(f, drop_reason=r) for f, r in dropped]}, f'{out}/decisions.json')
    s = (synth_split if SPLIT else synth)(kept, reviews, cards, out)
    if len(s.get('batches') or {}) > 1:   # batched: merge duplicates across batches (agent 13b)
        dump(s, f'{out}/synth_unmerged.json'); s = merge_batches(s, out); dump(s, f'{out}/synth.json')
    render(s, out, {'screens': len(rows), 'date': time.strftime('%d %b %Y'), 'privacy_check': privacy})
    calls = [json.loads(l) for l in open(llm.LEDGER)] if llm.LEDGER and os.path.exists(llm.LEDGER) else []
    calls = [c for c in calls if c.get('cost') is not None]
    by_stage = {}
    for c in calls: by_stage[c['stage']] = round(by_stage.get(c['stage'], 0) + c['cost'], 4)
    stats = dict(screens=len(rows), split_by_journey=SPLIT, cards=len(cards), facts=len(facts),
                 reviewer_findings=sum(len(r.get('findings', [])) for r in reviews), after_gates=len(found), gate_drops=len(glog),
                 after_checker=len(kept), checker_drops=len(dropped), final=len(s['findings']), guard=s.get('guard'),
                 cost_usd_calls_made=round(sum(by_stage.values()), 2), cost_by_stage=by_stage, calls_made=len(calls),
                 stand_in=llm.STAND_IN, settings={k: v for k, v in llm.CFG.items() if not k.startswith('_')},
                 minutes=round((time.time() - t0) / 60, 1))
    dump(stats, f'{out}/stats.json'); dump({'status': 'done', 'at': time.strftime('%Y-%m-%d %H:%M:%S')}, f'{out}/run.json')
    return stats
