"""./eval frontend --recordings <folder> --truth <file>: test the agent's frame picking and local masking on the original recordings.

Ground truth (the JSON file given with --truth): the screens a person picked by hand from the recordings (file and
second), and any grey masks drawn by hand on them. The test runs the agent's steps 01 (frames) and 02 (masking) on the
same recordings, on this computer, with no model calls ($0), and reports:
  - picking recall: how many of the hand-picked moments the agent also kept (a kept frame showing the same
    screen state: at most 5% of the comparison grid differs);
  - how many frames it kept in total (it is expected to keep more than a person picked; the journey map drops
    duplicates later);
  - masking recall: how much of each hand-drawn mask the local masking covers (the privacy check, a model step,
    is not part of this test);
  - the repeat filter (agent 02b): how many kept frames it sets aside, and each hand-picked screen whose every
    matching frame it set aside (the screen is then shown only by an earlier frame the filter judged the same).
    A person picked that moment as a screen, so each such case is a possible wrong drop to look at.
No frame is written to disk. The report goes to results/frontend_<time>/.
"""
import importlib.util, json, os, sys, time

EVAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENT = os.environ.get('AGENT_DIR') or os.path.dirname(EVAL)   # the agent is the folder above eval/


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def coverage(gt, masks):
    x0, y0, x1, y1 = gt; area = max(1, (x1 - x0) * (y1 - y0)); s = 0
    for m in masks:
        mx0, my0, mx1, my1 = m['box']
        s += max(0, min(x1, mx1) - max(x0, mx0)) * max(0, min(y1, my1) - max(y0, my0))
    return min(1.0, s / area)


def main(recordings, truth_path=None):
    import cv2
    import numpy as np
    frames = _load('frames', os.path.join(AGENT, 'agents', '01-frames', 'frames.py'))
    mask = _load('mask', os.path.join(AGENT, 'agents', '02-masking', 'mask.py'))
    rp = os.path.join(AGENT, 'agents', '02b-repeats', 'repeats.py')
    repeats = _load('repeats', rp) if os.path.exists(rp) else None
    cfg = json.load(open(os.path.join(AGENT, 'config', 'prepare.json')))
    np_ = os.path.join(AGENT, 'config', 'private_names.txt')
    names = [l.strip() for l in open(np_) if l.strip() and not l.startswith('#')] if os.path.exists(np_) else []
    truth = json.load(open(truth_path or os.path.join(EVAL, 'frontend', 'truth.json')))['screens']   # your hand-picked screens
    files = sorted({t['recording'] for t in truth})
    missing = [f for f in files if not os.path.exists(os.path.join(recordings, f))]
    if missing: print('Not found in', recordings, ':', missing, '(those screens are skipped)')
    rows, kept_count, mask_rows, set_aside, merged = [], {}, [], {}, []
    rcfg = cfg.get('repeats', {'on': False})
    for f in files:
        if f in missing: continue
        path = os.path.join(recordings, f)
        kept, sigs, fl = [], {}, []
        for k in frames.extract(path, cfg):
            kept.append((k['t'], frames._small(k['img'])))
            if repeats and rcfg.get('on', True):   # the filter reads masked frames, as in ./agent prepare
                fid = f'F{len(kept):03d}'
                masked = np.array(mask.apply(k['img'], mask.find(k['img'], cfg['mask'], names)))[:, :, ::-1].copy()
                sigs[fid] = repeats.signature(masked, mask.ocr(), rcfg); fl.append({'id': fid, 'recording': f})
        kept_count[f] = len(kept)
        rep = repeats.filter_frames(fl, sigs, rcfg) if sigs else {}
        set_aside[f] = len(rep)
        resolve = lambda i: rep.get(f'F{i + 1:03d}', {}).get('same_as') or f'F{i + 1:03d}'
        per_t = []
        cap = cv2.VideoCapture(path)
        for t in [x for x in truth if x['recording'] == f]:
            cap.set(cv2.CAP_PROP_POS_MSEC, t['t'] * 1000); ok, fr = cap.read()
            if not ok: rows.append({'screen': t['screen'], 'recording': f, 't': t['t'], 'found': False, 'note': 'could not read frame'}); continue
            img = frames._crop_scale(fr, cfg); sm = frames._small(img)
            near = min(kept, key=lambda k: abs(k[0] - t['t'])) if kept else None
            same_i = [i for i, k in enumerate(kept) if frames._changed_fraction(sm, k[1]) <= 0.05]
            same = [kept[i] for i in same_i]
            found = bool(same)   # a kept frame shows the same screen state (at most 5% of the grid differs)
            per_t.append((t['screen'], {f'F{i + 1:03d}' for i in same_i}, {resolve(i) for i in same_i}))
            rows.append({'screen': t['screen'], 'recording': f, 't': t['t'], 'found': found,
                         'nearest_kept_s': near[0] if near else None})
            if t['masks']:
                boxes = mask.find(img, cfg['mask'], names)
                for g in t['masks']:
                    mask_rows.append({'screen': t['screen'], 'box': g, 'covered': round(coverage(g, boxes), 2)})
        cap.release()
        for sa, ma, ra in per_t:
            if ma and not (ma & ra):   # every frame matching this hand-picked moment was set aside as a repeat
                merged.append({'recording': f, 'screen': sa, 'shown_by': sorted(ra)[0]})
        print(f'{f}: kept {kept_count[f]} frames; {sum(1 for r in rows if r["recording"] == f and r["found"])} of '
              f'{sum(1 for r in rows if r["recording"] == f)} hand-picked moments matched')
    found = sum(r['found'] for r in rows)
    out = os.path.join(EVAL, 'results', 'frontend_' + time.strftime('%Y-%m-%d_%H%M')); os.makedirs(out, exist_ok=True)
    rep = {'picked_by_hand': len(rows), 'matched': found, 'recall': round(found / max(1, len(rows)), 3),
           'kept_by_agent': sum(kept_count.values()), 'kept_per_recording': kept_count,
           'masks_by_hand': len(mask_rows), 'masks_covered_80pct': sum(m['covered'] >= 0.8 for m in mask_rows),
           'misses': [r for r in rows if not r['found']], 'masks': mask_rows,
           'repeat_filter': {'set_aside': sum(set_aside.values()), 'set_aside_per_recording': set_aside,
                             'hand_picked_screens_set_aside': merged}}
    json.dump(rep, open(os.path.join(out, 'frontend.json'), 'w'), indent=1)
    md = ['# Front-end test on the original recordings', '',
          f"Picking: {found} of {len(rows)} hand-picked screens were also kept by the agent ({100 * rep['recall']:.0f}%). "
          f"The agent kept {rep['kept_by_agent']} frames in total from these recordings.",
          f"Masking (local only, before the privacy check): {rep['masks_covered_80pct']} of {len(mask_rows)} hand-drawn masks are at least 80% covered.",
          f"Repeat filter: set aside {sum(set_aside.values())} of the {rep['kept_by_agent']} kept frames; "
          f"{len(merged)} of {len(rows)} hand-picked screens are shown only by an earlier frame after the filter (possible wrong drops, listed below).", '',
          '| Missed screen | Recording | Second | Nearest kept frame (s) |', '|---|---|---|---|']
    md += [f"| {r['screen']} | {r['recording']} | {r['t']} | {r.get('nearest_kept_s')} |" for r in rep['misses']]
    md += ['', '| Hand mask on | Box (px) | Covered |', '|---|---|---|'] + [f"| {m['screen']} | {m['box']} | {m['covered']:.0%} |" for m in mask_rows]
    md += ['', '| Hand-picked screen set aside by the repeat filter | Recording |', '|---|---|'] + \
          [f"| {m['screen']} | {m['recording']} |" for m in merged]
    open(os.path.join(out, 'report.md'), 'w').write('\n'.join(md) + '\n')
    print('\n'.join(md[:5])); print(f'Report: {os.path.relpath(out)}/report.md')
    return 0


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument('--recordings', required=True); ap.add_argument('--truth', required=True)
    a = ap.parse_args(); sys.exit(main(a.recordings, a.truth))
