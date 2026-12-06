"""./agent prepare --new <video> [--returning <video>] [--out DIR] [--yes] [--max-usd N] [--dry-run]

Turns screen recordings into a folder of masked screens the review can run on.

  01 frames          (code, free)  cut each recording into distinct screens            agents/01-frames
  02 masking         (code, free)  cover phone numbers, names, OTPs, IDs, emails        agents/02-masking
  02b repeat filter  (code, free)  set aside frames that repeat an earlier frame        agents/02b-repeats
  03 privacy check   (model)       Claude looks for anything the masking missed         agents/03-privacy-check
  04 journey map     (model)       Claude puts each screen in a journey, drops repeats  agents/04-journey-map
                                   and off-limits screens
  then: screen IDs (J1-01...), manifest.csv, this run's capture notes, and repeats.html (every frame left out,
  beside the frame it repeats)

Without --yes only steps 01, 02 and 02b run: nothing is sent to Claude and nothing is spent. Unmasked frames are
never written to disk. Recording file names are not written into any output (they can contain personal names).
"""
import base64, csv, hashlib, io, json, math, os, re, shutil, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
import llm, pipeline as pl, app_config

ROOT = llm.ROOT
CFG = json.load(open(os.path.join(ROOT, 'config', 'prepare.json')))
FRAMES_PY = os.path.join(ROOT, 'agents', '01-frames', 'frames.py')
MASK_PY = os.path.join(ROOT, 'agents', '02-masking', 'mask.py')
REPEATS_PY = os.path.join(ROOT, 'agents', '02b-repeats', 'repeats.py')
JOURNEY_CHUNK = 250     # frames per journey-map call (the API takes up to 600 images and 32 MB per request)
KIND_RULE = {'phone': 'phone', 'name': 'names', 'otp': 'otp', 'payment_id': 'payment_ids', 'email': 'email'}


def names():
    p = os.path.join(ROOT, 'config', 'private_names.txt')
    return [l.strip() for l in open(p, encoding='utf-8') if l.strip() and not l.lstrip().startswith('#')] if os.path.exists(p) else []


def _h(*parts):
    h = hashlib.sha256()
    for x in parts: h.update(x if isinstance(x, bytes) else json.dumps(x, sort_keys=True, ensure_ascii=False).encode())
    return h.hexdigest()[:16]


def _rec_key(recs):
    return [(p, lab, os.path.getsize(f), int(os.path.getmtime(f))) for p, lab, f in recs]


# ---------- 01 + 02: frames and local masking (free) ----------
def local(recs, out):
    fdir = os.path.join(out, 'frames'); mp = os.path.join(out, 'frames.json')
    key = _h(_rec_key(recs), {k: v for k, v in CFG.items() if not k.startswith('_') and k != 'repeats'}, _h(names()),
             open(FRAMES_PY).read(), open(MASK_PY).read())
    if os.path.exists(mp):
        meta = json.load(open(mp))
        if meta.get('key') == key and all(os.path.exists(os.path.join(fdir, f['id'] + '.png')) for f in meta['frames']):
            print(f'Frames and masks already made for these recordings: {len(meta["frames"])} screens (reused).')
            return meta
    frames_mod, mask_mod = pl._load('frames', FRAMES_PY), pl._load('mask', MASK_PY)
    shutil.rmtree(fdir, ignore_errors=True); os.makedirs(fdir)
    nm = names()
    meta = {'key': key, 'recordings': [], 'frames': []}
    for prefix, label, path in recs:
        inf = frames_mod.info(path)
        ratio = inf['width'] / max(1, inf['height'] * (1 - CFG['crop_top_fraction'] - CFG['crop_bottom_fraction']))
        SW, SH = app_config.screen_size(CFG)
        warn = abs(ratio / (SW / SH) - 1) > 0.04
        meta['recordings'].append({'prefix': prefix, 'label': label, 'seconds': inf['seconds'], 'size': [inf['width'], inf['height']]})
        print(f'{label} recording: {inf["seconds"]} s, {inf["width"]} x {inf["height"]}' +
              (f'  (NOTE: this recording is not shaped like the device in config/app.json; screens are stretched to {SW} x {SH} and touch-size checks will be off)' if warn else ''))
        k, t0 = 0, time.time()
        for fr in frames_mod.extract(path, CFG):
            k += 1; fid = f'{prefix}{k:03d}'
            boxes = mask_mod.find(fr['img'], CFG['mask'], nm)
            mask_mod.apply(fr['img'], boxes).save(os.path.join(fdir, fid + '.png'))
            meta['frames'].append({'id': fid, 'recording': label, 't': fr['t'], 'kind': fr['kind'],
                                   'masks': [{'kind': b['kind'], 'box': b['box'], 'by': 'local'} for b in boxes]})
            if k % 10 == 0: print(f'  {k} screens so far ({fr["t"]:.0f} s into the recording, {time.time() - t0:.0f} s elapsed)')
        print(f'  {k} screens kept from the {label} recording')
    llm.atomic_dump(meta, mp)
    return meta


# ---------- 02b: repeat filter (free) ----------
def repeat_filter(meta, out):
    """Frames that repeat an earlier frame of the same recording: {id: {'same_as', 'why'}}. Reads the masked frames."""
    rp = os.path.join(out, 'repeats.json')
    rc = CFG.get('repeats', {'on': False})
    f_ = _h(meta['key'], rc, open(REPEATS_PY).read())
    if os.path.exists(rp):
        saved = json.load(open(rp))
        if saved.get('_fp') == f_: return saved
    if not rc.get('on', True):
        saved = {'_fp': f_, 'repeats': {}}
    else:
        rmod, mask_mod = pl._load('repeats', REPEATS_PY), pl._load('mask', MASK_PY)
        fdir, sig, t0 = os.path.join(out, 'frames'), {}, time.time()
        print(f'Repeat filter: reading the text on {len(meta["frames"])} masked frames (about 1 s each)...')
        import cv2
        for i, f in enumerate(meta['frames'], 1):
            sig[f['id']] = rmod.signature(cv2.imread(os.path.join(fdir, f['id'] + '.png')), mask_mod.ocr(), rc)
            if i % 25 == 0: print(f'  {i} of {len(meta["frames"])} frames read ({time.time() - t0:.0f} s)')
        saved = {'_fp': f_, 'repeats': rmod.filter_frames(meta['frames'], sig, rc)}
    llm.atomic_dump(saved, rp)
    return saved


def audit_page(meta, rep, jm, out):
    """repeats.html in the run folder: every frame left out, beside the frame it repeats, with the reason."""
    import html
    byid = {f['id']: f for f in meta['frames']}
    rows = []
    for f in meta['frames']:
        fid = f['id']
        if fid in rep['repeats']:
            x = rep['repeats'][fid]; rows.append((f, 'repeat filter', 'repeat', x['why'], x['same_as']))
        elif jm and fid in jm['frames'] and jm['frames'][fid]['drop']:
            x = jm['frames'][fid]; rows.append((f, 'journey map', x['why'] or 'left out', x.get('note', ''), x.get('same_as') or ''))
    def img(fid, w=170):
        return (f'<img loading="lazy" src="frames/{fid}.png" width="{w}"><div class="cap">{fid} at {byid[fid]["t"]} s</div>'
                if fid in byid else '')
    counts = {}
    for r in rows: counts[f'{r[2]} ({r[1]})'] = counts.get(f'{r[2]} ({r[1]})', 0) + 1
    body = [f'<h1>Frames left out ({len(rows)} of {len(meta["frames"])})</h1>',
            '<p>Each frame the agent left out, beside the frame it repeats (when there is one). Look for a left-out frame '
            'that shows something the kept frame does not: a changed number, message, button or state. If you find one, '
            'tell Claude Code which frame it is.</p>',
            '<p>' + html.escape(', '.join(f'{v} {k}' for k, v in sorted(counts.items())) or 'Nothing left out.') + '</p>']
    for rec in meta['recordings']:
        rr = [r for r in rows if r[0]['recording'] == rec['label']]
        if not rr: continue
        body.append(f'<h2>{html.escape(rec["label"])} recording: {len(rr)} left out</h2><table>'
                    '<tr><th>Left out</th><th>Same as (kept)</th><th>Step</th><th>Why</th></tr>')
        for f, by, why, note, same in rr:
            body.append(f'<tr><td>{img(f["id"])}</td><td>{img(same) if same else ""}</td><td>{html.escape(by)}</td>'
                        f'<td><b>{html.escape(why)}</b><br>{html.escape(note)}</td></tr>')
        body.append('</table>')
    page = ('<!doctype html><meta charset="utf-8"><title>Frames left out</title><style>'
            'body{font:14px -apple-system,Segoe UI,sans-serif;margin:20px;background:#fff;color:#111}'
            'table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:6px;vertical-align:top;text-align:left}'
            'img{display:block;border:1px solid #999}.cap{font-size:12px;color:#555}</style>' + '\n'.join(body))
    open(os.path.join(out, 'repeats.html'), 'w', encoding='utf-8').write(page)


# ---------- 03: privacy check (model) ----------
def _clean_leaks(text, batch):
    """Turn the model's reply into boxes that can be applied. Unreadable replies stop the run; a leak that names no
    screen of this batch covers every screen of the batch at that box (the safe side). Boxes given in pixels are
    converted; reversed corners are put in order."""
    d = llm.parse_json(text)
    items = d if isinstance(d, list) else d.get('leaks', []) if isinstance(d, dict) else None
    if items is None: raise ValueError('privacy check reply is not a list of leaks')
    out = []
    for l in items:
        if not isinstance(l, dict): continue
        b = l.get('box') or []
        try: b = [float(v) for v in b]
        except (TypeError, ValueError): b = []
        if len(b) != 4: b = [0.0, 0.0, 1.0, 1.0]                     # no usable box: cover the whole screen
        if max(b) > 1.5: SW, SH = app_config.screen_size(CFG); b = [b[0] / SW, b[1] / SH, b[2] / SW, b[3] / SH]
        b = [min(1.0, max(0.0, v)) for v in b]
        b = [min(b[0], b[2]), min(b[1], b[3]), max(b[0], b[2]), max(b[1], b[3])]
        kind = l.get('kind') if l.get('kind') in KIND_RULE else 'name'
        screens = [l['screen']] if l.get('screen') in batch else list(batch)
        out += [{'screen': sc, 'kind': kind, 'box': b} for sc in screens]
    return out


def privacy_check(meta, out, ids, call=True):
    """ids: the frames that go on to Claude (repeats are never sent). Each frame's result is kept once checked, so a
    retry, or a change in which frames go on (for example after changing the repeat filter), pays only for new frames.
    call=False (the user skipped the check): no calls; masks already found for some of these frames on an earlier,
    unfinished run are still applied."""
    fdir = os.path.join(out, 'frames'); pp = os.path.join(out, 'privacy.json')
    base = pl.fp(pl.P('privacy.md'), llm.CFG['privacy'], meta['key'], CFG['mask'])
    f_ = pl.fp(base, ids)
    saved = pl.reuse(pp, f_)
    if saved: return saved
    if not call: f_ = 'skipped:' + f_
    B = CFG['privacy_check_batch']
    part_p = os.path.join(out, 'privacy_frames.json')
    done = json.load(open(part_p)) if os.path.exists(part_p) else {}
    if done.get('_fp') != base: done = {'_fp': base, 'frames': {}}
    todo = [i for i in ids if i not in done['frames']] if call else []
    if call and len(todo) < len(ids): print(f'  privacy check: {len(ids) - len(todo)} of {len(ids)} frames checked before (reused)')
    lock, count = threading.Lock(), [0]

    def one(batch):
        blocks = [llm.text(f'=== SCREENS TO CHECK ({len(batch)}) ===')]
        for fid in batch: blocks += [llm.text(f'Screen {fid}'), llm.image(os.path.join(fdir, fid + '.png'))]
        res = llm.call(blocks + [llm.text('Return the JSON object now.')], pl.P('privacy.md'), 'privacy', log_path=None)
        ls = _clean_leaks(res['text'], batch)
        with lock:   # each finished batch is saved at once, so a stop or a retry never pays for it again
            for fid in batch: done['frames'][fid] = [l for l in ls if l['screen'] == fid]
            llm.atomic_dump(done, part_p); count[0] += len(batch)
            print(f'  privacy check: {count[0]} of {len(todo)} frames')
    with ThreadPoolExecutor(4) as ex:   # 4 batches at a time
        list(ex.map(one, [todo[i:i + B] for i in range(0, len(todo), B)]))
    leaks = {}
    for fid in ids:
        for l in done['frames'].get(fid, []):
            if CFG['mask'].get(KIND_RULE.get(l['kind'], 'names'), True): leaks.setdefault(fid, []).append(l)
    mask_mod = pl._load('mask', MASK_PY)
    from PIL import Image
    import numpy as np
    byid = {f['id']: f for f in meta['frames']}
    for fid, ls in leaks.items():
        p = os.path.join(fdir, fid + '.png'); im = Image.open(p).convert('RGB'); W, H = im.size
        boxes = [{'kind': l['kind'], 'box': [max(0, int(l['box'][0] * W) - 10), max(0, int(l['box'][1] * H) - 10),
                                             min(W, max(int(l['box'][2] * W) + 10, int(l['box'][0] * W) + 12)),
                                             min(H, max(int(l['box'][3] * H) + 10, int(l['box'][1] * H) + 12))]} for l in ls]
        had = [(m['kind'], m['box']) for m in byid[fid]['masks'] if m.get('by') == 'privacy check']
        boxes = [b for b in boxes if (b['kind'], b['box']) not in had]   # already covered on an earlier run
        if not boxes: continue
        mask_mod.apply(np.array(im)[:, :, ::-1], boxes).save(p)
        byid[fid]['masks'] += [dict(b, by='privacy check') for b in boxes]
    saved = {'_fp': f_, 'screens_fixed': len(leaks), 'boxes_added': sum(len(v) for v in leaks.values()),
             'by_kind': {k: sum(1 for v in leaks.values() for l in v if l['kind'] == k) for k in KIND_RULE}}
    if not call: saved.update(skipped=True, checked_before=sum(1 for i in ids if i in done['frames']))
    llm.atomic_dump(meta, os.path.join(out, 'frames.json')); llm.atomic_dump(saved, pp)
    return saved


# ---------- 04: journey map (model) ----------
def _thumb(path, width):
    from PIL import Image
    im = Image.open(path).convert('RGB'); h = round(im.height * width / im.width)
    b = io.BytesIO(); im.resize((width, h), Image.LANCZOS).save(b, 'JPEG', quality=72)
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(b.getvalue()).decode()}}


def journey_map(meta, out, ids):
    """ids: the frames that passed the repeat filter. One call per recording; a recording with more than
    JOURNEY_CHUNK frames is sent in consecutive parts (a repeat can then only point to a frame of the same part)."""
    fdir = os.path.join(out, 'frames'); jp = os.path.join(out, 'journeys.json')
    brief = app_config.fill(open(os.path.join(ROOT, 'context', 'app_brief.md'), encoding='utf-8').read())
    keep = set(ids)
    frames = [f for f in meta['frames'] if f['id'] in keep]
    hashes = {f['id']: hashlib.sha256(open(os.path.join(fdir, f['id'] + '.png'), 'rb').read()).hexdigest() for f in frames}
    f_ = pl.fp(pl.P('journeys.md'), llm.CFG['journeys'], brief, [hashes[f['id']] for f in frames], CFG['journey_thumb_width'])
    saved = pl.reuse(jp, f_)
    if saved: return saved
    result = {}
    part_p = os.path.join(out, 'journeys_parts.json')   # finished parts, each with its own fingerprint, so a retry or a
    parts = json.load(open(part_p)) if os.path.exists(part_p) else {}   # change in another recording does not pay again
    if parts.get('_v') != 2: parts = {'_v': 2}
    for rec in meta['recordings']:
        fs_all = [f for f in frames if f['recording'] == rec['label']]
        if not fs_all: continue
        n = -(-len(fs_all) // JOURNEY_CHUNK); size = -(-len(fs_all) // n)
        chunks = [fs_all[i:i + size] for i in range(0, len(fs_all), size)]
        prev, areas = 0, []
        for c, fs in enumerate(chunks):
            key = rec['prefix'] if len(chunks) == 1 else f'{rec["prefix"]}{c + 1}'
            head = f'=== RECORDING: {rec["label"]} ({len(fs_all)} frames, in time order) ==='
            if len(chunks) > 1:
                head = (f'=== RECORDING: {rec["label"]}, part {c + 1} of {len(chunks)} ({len(fs)} of {len(fs_all)} frames, in time order) ===\n'
                        'This recording is long, so its frames come in parts. ' +
                        (f'The earlier parts were sorted already; the last frame before this part was in journey {prev}, and these '
                         f'area names were used: {", ".join(areas) or "none"}. Reuse them for the same parts of the app. ' if c else '') +
                        'A repeat can only point to a frame of this part.')
            pf = pl.fp(pl.P('journeys.md'), llm.CFG['journeys'], brief, CFG['journey_thumb_width'], head,
                       [(f['id'], f['t'], hashes[f['id']]) for f in fs])
            if parts.get(key, {}).get('_fp') == pf:
                mine = parts[key]['frames']
            else:
                blocks = [llm.text(f'=== APP BRIEF ===\n{brief}\n\n{head}')]
                for f in fs: blocks += [llm.text(f'Frame {f["id"]} at {f["t"]} s'), _thumb(os.path.join(fdir, f['id'] + '.png'), CFG['journey_thumb_width'])]
                res = llm.call(blocks + [llm.text('Return the JSON object now.')], pl.P('journeys.md'), 'journeys',
                               log_path=os.path.join(out, f'journeys_{key}.log.json'))
                d = llm.parse_json(res['text'])
                items = d if isinstance(d, list) else d.get('frames', []) if isinstance(d, dict) else []
                got = {x['id']: x for x in items if isinstance(x, dict) and 'id' in x}
                mine, p_ = {}, prev
                for f in fs:   # a frame the model left out keeps the journey of the frame before it
                    x = got.get(f['id']) or {'journey': p_, 'area': '', 'drop': False, 'why': '', 'filled_in': True}
                    try: j = int(x.get('journey') or 0)
                    except (TypeError, ValueError): j = 0
                    j = j if 0 <= j <= 99 else 0; p_ = j if j else p_
                    why = str(x.get('why') or '').strip().lower()
                    why = 'repeat' if why in ('duplicate', 'repeat') else why
                    same = x.get('same_as') if x.get('same_as') in mine and not mine[x.get('same_as')]['drop'] else ''   # an earlier, kept frame
                    drop = bool(x.get('drop')) or j == 0
                    if drop and why == 'repeat' and not same:   # a repeat must name the kept frame it repeats; otherwise keep it
                        drop, why = False, ''
                    mine[f['id']] = {'journey': j, 'area': str(x.get('area', ''))[:40], 'drop': drop,
                                     'why': why if drop else '', 'same_as': same if drop else '',
                                     'filled_in': x.get('filled_in', False)}
                    if drop and not why: mine[f['id']]['why'] = 'no journey' if j == 0 else 'left out'
                parts[key] = {'_fp': pf, 'frames': mine}; llm.atomic_dump(parts, part_p)
                print(f'  journey map: {rec["label"]} recording' + (f' part {c + 1} of {len(chunks)}' if len(chunks) > 1 else '') + f' done ({len(fs)} frames)')
            result.update(mine)
            for fid in [f['id'] for f in fs]:
                x = mine[fid]; prev = x['journey'] or prev
                if x['area'] and x['area'] not in areas: areas.append(x['area'])
    saved = {'_fp': f_, 'frames': result}
    llm.atomic_dump(saved, jp)
    return saved


def effective(jm, rep):
    """The journey map's decisions, except that a frame standing for frames the repeat filter set aside is never
    dropped as unusable: those frames show the same state, so the state itself would be lost."""
    anchors = {x['same_as'] for x in rep['repeats'].values()}
    return {'frames': {fid: (dict(x, drop=False, why='') if x['drop'] and x['why'] == 'unusable' and fid in anchors else x)
                       for fid, x in jm['frames'].items()}}


# ---------- screens, manifest, capture notes ----------
def journey_names():
    brief = open(os.path.join(ROOT, 'context', 'app_brief.md'), encoding='utf-8').read()
    return {int(m.group(1)): m.group(2).strip() for m in re.finditer(r'^(\d{1,2})\.\s+([^:\n]+):', brief, re.M)}


def capture_notes(labels, paid=False):
    two = len(labels) > 1
    return '\n'.join([
        '## Capture notes (this run)', '',
        ('- Two screen recordings of the same account: one as a new user, one as a returning user. The account column of the screen list says which. '
         'Never compare offers, balances or history across the two as if they were one state.') if two else
        f'- One screen recording, as a {labels[0]}.',
        '- Every screen is a single frame from a screen recording; the capture column gives the recording and the second. A frame can catch a '
        'transition, for example a bar hidden while scrolling or a sheet mid-animation. Something missing from one frame is a hypothesis, not a fact.',
        '- Personal data is masked with grey boxes labelled "masked"; the status bar and gesture bar are cropped. Neither is a UI element.',
        f'- {app_config.system_ui_text()[0].upper() + app_config.system_ui_text()[1:]}: not reviewed. For payments and sign-in, review how '
        f'{app_config.app()["app"]} hands over to them and what {app_config.app()["app"]} shows after.',
        *([f'- The recordings may include a real purchase: a completed payment\'s result, balance and subscription screens show what the {app_config.app()["user"]} actually got.']
          if paid else []),
        '- Only what the recordings show is in scope. Anything they do not show is "not captured", never "missing".', ''])


def build_screens(meta, jm, rep, out, privacy='done'):
    fdir, sdir = os.path.join(out, 'frames'), os.path.join(out, 'screens')
    shutil.rmtree(sdir, ignore_errors=True); os.makedirs(sdir)
    jn = journey_names(); order = {r['label']: i for i, r in enumerate(meta['recordings'])}
    rows, trace, dropped = [], {}, {}
    for j in sorted(jn):
        fs = sorted([f for f in meta['frames'] if f['id'] in jm['frames'] and jm['frames'][f['id']]['journey'] == j
                     and not jm['frames'][f['id']]['drop']],
                    key=lambda f: (order[f['recording']], f['t']))
        wd = 3 if len(fs) >= 100 else 2   # J2-001 ... J2-120 keeps the IDs in order when sorted as text
        for k, f in enumerate(fs, 1):
            sid = f'J{j}-{k:0{wd}d}'
            shutil.copy(os.path.join(fdir, f['id'] + '.png'), os.path.join(sdir, sid + '.png'))
            rows.append({'screen_id': sid, 'journey': f'J{j} {jn[j]}', 'step': k, 'area': jm['frames'][f['id']]['area'],
                         'account': f['recording'], 'capture': f'video {f["recording"]} recording at {f["t"]} s', 'review_scope': 'full'})
            trace[sid] = f['id']
    same_as = {}
    for f in meta['frames']:
        if f['id'] in rep['repeats']:
            dropped.setdefault('repeat (repeat filter)', []).append(f['id']); same_as[f['id']] = rep['repeats'][f['id']]['same_as']; continue
        x = jm['frames'][f['id']]
        if x['drop'] or x['journey'] not in jn:
            why = 'repeat (journey map)' if x['why'] == 'repeat' else (x['why'] or 'no journey')
            dropped.setdefault(why, []).append(f['id'])
            if x.get('same_as'): same_as[f['id']] = x['same_as']
    with open(os.path.join(sdir, 'manifest.csv'), 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=['screen_id', 'journey', 'step', 'area', 'account', 'capture', 'review_scope'])
        w.writeheader(); w.writerows(rows)
    open(os.path.join(sdir, 'capture_notes.md'), 'w').write(capture_notes([r['label'] for r in meta['recordings']],
                                                                          paid=any(re.search(r'\b(pay|checkout|purchase|buy)', r['journey'], re.I) for r in rows)))
    llm.atomic_dump({'privacy_check': privacy}, os.path.join(sdir, 'prepare.json'))   # read by the review: the report says if it was skipped
    if llm.STAND_IN:   # the review refuses these screens unless it is a dry run too
        open(os.path.join(sdir, 'DRY_RUN'), 'w').write('Made by ./agent prepare --dry-run: placeholder journeys, no privacy check. Not for a real review.\n')
    llm.atomic_dump({'screen_to_frame': trace, 'dropped': dropped, 'repeat_of': same_as}, os.path.join(out, 'screens_map.json'))
    return rows, dropped


def estimate_model_steps(meta, ids):
    keep = set(ids); frames = [f for f in meta['frames'] if f['id'] in keep]
    n = len(frames); B = CFG['privacy_check_batch']
    privacy = sum((min(B, n - i) * 1650 + 1200) * 8e-6 + 2500 * 2e-5 for i in range(0, n, B))
    per_rec = [sum(1 for f in frames if f['recording'] == r['label']) for r in meta['recordings']]
    call = lambda k: 3000 * 8e-6 + k * (430 * 8e-6 + 45 * 2e-5) + 1500 * 2e-5
    journeys = sum(call(k) for k in per_rec if k)
    return {'privacy check': round(privacy, 2), 'journey map': round(journeys, 2),
            'journey call': round(max([call(min(k, JOURNEY_CHUNK)) for k in per_rec if k] or [0]), 2)}


def main(a):
    recs = [(p, lab, f) for p, lab, f in (('N', 'new user', a.new), ('R', 'returning user', a.returning)) if f]
    if not recs: raise SystemExit('give at least one recording: --new <video> and/or --returning <video>')
    for _, _, f in recs:
        if not os.path.isfile(f): raise SystemExit(f'no such file: {f}')
        pl.guard_inputs(f, f)
    out = a.out or os.path.join(ROOT, 'runs', 'rec_' + _h(_rec_key(recs))[:8] + ('_dryrun' if a.dry_run else ''))
    os.makedirs(out, exist_ok=True)
    if a.dry_run: llm.STAND_IN = True
    print(f'Run folder: {os.path.relpath(out)}')
    if not names() and CFG['mask'].get('names'):
        print('NOTE: config/private_names.txt lists no names, so names are masked only by the privacy check. Add your name and profile name there.')
    meta = local(recs, out)
    mk = {}
    for f in meta['frames']:
        for m in f['masks']: mk[m['kind']] = mk.get(m['kind'], 0) + 1
    print(f'{len(meta["frames"])} frames, masked on this computer: ' + (', '.join(f'{v} {k}' for k, v in sorted(mk.items())) or 'nothing found to mask'))
    rep = repeat_filter(meta, out)
    ids = [f['id'] for f in meta['frames'] if f['id'] not in rep['repeats']]
    print(f'Repeat filter: {len(rep["repeats"])} of {len(meta["frames"])} frames set aside as repeats of an earlier frame of the same '
          f'recording (same text and layout; only a video, artwork, a progress bar or a timer changed). {len(ids)} frames go on.')
    audit_page(meta, rep, None, out)
    if rep['repeats']: print(f'  Every frame set aside, beside the frame it repeats: {os.path.relpath(os.path.join(out, "repeats.html"))}')
    est = estimate_model_steps(meta, ids)
    secs = 10 * math.ceil(math.ceil(len(ids) / CFG['privacy_check_batch']) / 4)   # about 5-10 s per call of 20 frames, 4 calls at a time
    ptime = f'about {secs} s' if secs < 90 else f'about {round(secs / 60)} min'
    review_guess = round(len(ids) * 0.7 * 0.5, 2)
    print(f'Next, sent to Claude with --yes:\n'
          f'  privacy check (optional; looks for personal data the local masking missed): about ${est["privacy check"]:.2f}, {ptime}\n'
          f'  journey map: about ${est["journey map"]:.2f}')
    print(f'The review after it: roughly ${review_guess:.0f} if the journey map keeps about 70% of these frames (exact estimate once the journeys are mapped).')
    if not (a.yes or a.dry_run):
        b_with = a.max_usd or max(0.5, round((est['privacy check'] + est['journey map']) * 1.35 * 1.2, 2))
        b_without = a.max_usd or max(0.5, round(est['journey map'] * 1.35 * 1.2, 2))
        print(f'\nNothing has been sent to Claude and nothing spent. The masked screens are in {os.path.relpath(os.path.join(out, "frames"))}.'
              f'\nTo continue: the same command with --yes (budget stop at ${b_with:.2f} with the privacy check, ${b_without:.2f} without). '
              'It asks whether to run the privacy check; answer in advance with --privacy-check or --skip-privacy-check.')
        return 0
    if a.dry_run:
        led = os.path.join(out, 'calls.jsonl')
        if os.path.exists(led) and any((json.loads(l).get('model') or 'stand-in') != 'stand-in' for l in open(led) if l.strip()):
            raise SystemExit(f'{os.path.relpath(out)} holds a paid prepare. A dry run there would overwrite it. Leave out --out.')
    if not a.dry_run:
        llm.ALLOW_API_BILLING = a.allow_api_billing
        try: llm.require_plan()
        except llm.BillingStop as e:
            print(f'STOPPED (billing): {e}'); return 5
    run_check = a.privacy
    done_before = pl.reuse(os.path.join(out, 'privacy.json'), pl.fp(pl.fp(pl.P('privacy.md'), llm.CFG['privacy'], meta['key'], CFG['mask']), ids))
    if done_before:                                     # already checked for exactly these frames: nothing to pay
        if run_check is False: print('The privacy check already ran for these frames on an earlier run; its masks stay.')
        run_check = True
    if run_check is None:
        if a.dry_run: run_check = True                    # free in a dry run
        elif sys.stdin.isatty():
            try:
                ans = input(f'Run the privacy check first? About ${est["privacy check"]:.2f}, {ptime}. It covers personal data the local '
                            'masking missed before any other agent sees the screens. Type yes to run it; anything else skips it: ')
            except EOFError: ans = ''
            run_check = ans.strip().lower().startswith('y')
        else:
            print('Choose whether to run the privacy check: run the same command with --privacy-check or --skip-privacy-check.')
            return 2
    mid = est['journey map'] + (est['privacy check'] if run_check else 0)
    budget = max(0.5, round(mid * 1.35 * 1.2, 2))       # the high estimate plus 20%
    prior = llm.start_ledger(os.path.join(out, 'calls.jsonl'))
    if not a.dry_run:
        llm.MAX_USD = prior + (a.max_usd or budget)      # the budget is for this command, on top of earlier spend
        llm.EXPECTED_USD.update({'privacy': 0.4, 'journeys': max(0.3, est['journey call'])})   # held per call, calls run one at a time
    try:
        if run_check:
            pc = privacy_check(meta, out, ids)
            print(f'Privacy check: {pc["boxes_added"]} more boxes on {pc["screens_fixed"]} screens' +
                  (' (' + ', '.join(f'{v} {k}' for k, v in pc['by_kind'].items() if v) + ')' if pc['boxes_added'] else ''))
        else:
            pc = privacy_check(meta, out, ids, call=False)
            print('Privacy check skipped: the screens carry local masking only. The review report, the approval page and the published '
                  'report say so.' + (f' ({pc["checked_before"]} frames checked on an earlier run keep the masks found then.)' if pc['checked_before'] else ''))
        jm = effective(journey_map(meta, out, ids), rep)
        rows, dropped = build_screens(meta, jm, rep, out, privacy='skipped' if pc.get('skipped') else 'done')
        audit_page(meta, rep, jm, out)
    except llm.BillingStop as e:
        print(f'STOPPED (billing): {e}'); return 5
    except llm.UsageLimit as e:
        print(f'PAUSED: your Claude plan usage limit was reached ({e}). Finished steps are saved; run the same command again later.'); return 3
    except llm.BudgetStop as e:
        print(f'PAUSED: {e}. Finished steps are saved; run the same command with a higher --max-usd.'); return 4
    except (RuntimeError, ValueError, KeyError, AttributeError, TypeError, subprocess.TimeoutExpired) as e:
        print(f'FAILED: {str(e)[:300]}\nFinished steps are saved; run the same command again to retry.'); return 6
    per = {}
    for r in rows: per[r['journey']] = per.get(r['journey'], 0) + 1
    print(f'Screens ready for review: {len(rows)} (' + ', '.join(f'{k}: {v}' for k, v in per.items()) + ')')
    print('Left out: ' + (', '.join(f'{len(v)} {k}' for k, v in dropped.items()) or 'none') +
          (f'. Every frame left out (a repeat beside the frame it repeats): {os.path.relpath(os.path.join(out, "repeats.html"))}' if dropped else ''))
    print(f'Spent on this step: ${max(0.0, llm.spent() - prior):.2f}' + (' (dry run: placeholder journeys, placeholder privacy check)' if a.dry_run else ''))
    print(f'Next: ./agent review {os.path.relpath(out)}' + (' --dry-run' if a.dry_run else ''))
    return 0
