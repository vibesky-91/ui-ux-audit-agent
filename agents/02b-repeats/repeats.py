"""Agent 02b: repeat filter (code, no model, free). Sets aside frames that repeat an earlier frame of the same
recording, before anything is sent to Claude.

A frame is a repeat of an earlier kept frame from the same recording when all three hold:
1. Same text: every word that text recognition reads with confidence on either frame is also on the other.
   Clocks and timers (12:40, -03:05, 1:05:10, 00:12 / 45:00) are ignored, in the text and in the pixels. A new or
   changed word, number, percentage, price, balance, badge, toast or error keeps the frame.
2. Same layout: each of those words sits in the same place. A scroll moves them, so a scrolled frame is never a
   repeat here (the journey map judges small scrolls later).
3. Only media changed. Every patch of pixels that differs (in colour, not only brightness) is one of:
   - a large, solid block that changed unevenly, as a new video frame or other artwork does, and whose text, if
     any, reads the same on both frames (a playing video, a trailer, animated artwork behind an unchanged title).
     A block that changed evenly is a UI change (a button turning grey, a card selected);
   - a thin line no more than about 16 px tall with no text on it (a progress or seek bar moving on);
   - an ignored timer.
   Any other change keeps the frame: an icon, a toggle, a play/pause button, a selection outline or fill, a button
   turning grey, a badge.
The first frame of each screen state is kept; later ones point to it ("same as N012"). Frames of different
recordings are never compared, so each account keeps its own copy of a screen. When in doubt the frame is kept.

It reads the masked frames, so it never sees personal data; the text it reads stays in memory.
"""
import re
import cv2
import numpy as np

TIMER_RE = re.compile(r'[-+]?\d{1,2}:\d{2}(?::\d{2})?(?:\s*/\s*[-+]?\d{1,2}:\d{2}(?::\d{2})?)?')
GW, GH, CELL = 192, 392, 8                     # comparison image (colour) and cell size: 24 x 49 cells
READ = 0.5                                     # words read at least this confidently count inside a media block


def signature(img_bgr, ocr, cfg):
    """What the filter compares: the words read with their positions, the timer boxes to ignore and a small colour
    copy of the frame. Built from a masked frame."""
    H, W = img_bgr.shape[:2]
    res, _ = ocr(img_bgr)
    words, ignore = [], []
    for pts, text, score in (res or []):
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        box = [min(xs) / W, min(ys) / H, max(xs) / W, max(ys) / H]
        text = str(text)
        for m in TIMER_RE.finditer(text):       # a clock or timer (12:40, 00:12 / 45:00): ignored, text and pixels
            w = box[2] - box[0]
            ignore.append([box[0] + w * m.start() / len(text), box[1], box[0] + w * m.end() / len(text), box[3]])
        raw = re.sub(r'\s+', '', TIMER_RE.sub(' ', text)).lower()
        norm = re.sub(r'[\W_]', '', raw.replace('%', 'pct'))   # a percentage stays: "15% bonus" and "25% bonus" differ
        if not norm or norm == 'masked': continue
        words.append({'w': norm, 'x': (box[0] + box[2]) / 2, 'y': (box[1] + box[3]) / 2, 'box': box, 's': float(score),
                      'solid': float(score) >= cfg['text_confidence'] and (len(norm) >= 2 or norm.isdigit())})
    small = cv2.resize(img_bgr, (GW, GH), interpolation=cv2.INTER_AREA)
    return {'words': words, 'ignore': ignore, 'img': cv2.GaussianBlur(small, (3, 3), 0).astype(np.float32)}


def _text_same(a, b, cfg):
    """Every solid word of each frame is on the other at the same place (any confidence there), and the words did
    not shift together (a scroll)."""
    tol_x, tol_y = cfg['position_tolerance'] * 2, cfg['position_tolerance']
    dys = []
    for s, o in ((a, b), (b, a)):
        for w in s['words']:
            if not w['solid']: continue
            best = None
            for v in o['words']:
                if v['w'] == w['w'] and abs(v['x'] - w['x']) <= tol_x and abs(v['y'] - w['y']) <= tol_y:
                    if best is None or abs(v['y'] - w['y']) < abs(best['y'] - w['y']): best = v
            if best is None: return False, 'text or layout differs'
            dys.append(best['y'] - w['y'])
    if dys and abs(float(np.median(dys))) > tol_y / 2: return False, 'scrolled'
    return True, ''


def _diff(a, b, cfg):
    """Changed pixels (largest change over the colour channels) and changed cells, timers left out."""
    px = np.abs(a['img'] - b['img']).max(axis=2)
    for box in a['ignore'] + b['ignore']:
        x0, y0 = max(0, int(box[0] * GW) - 3), max(0, int(box[1] * GH) - 3)
        x1, y1 = int(box[2] * GW) + 3, int(box[3] * GH) + 3
        px[y0:y1 + 1, x0:x1 + 1] = 0
    strong = px > 2 * cfg['cell_threshold']
    blocks = (GH // CELL, CELL, GW // CELL, CELL)
    cells = (px.reshape(blocks).mean(axis=(1, 3)) > cfg['cell_threshold']) | (strong.reshape(blocks).sum(axis=(1, 3)) >= 3)
    return strong & np.repeat(np.repeat(cells, CELL, axis=0), CELL, axis=1), cells   # a lone noisy pixel is not a change


def _words_in(s, x0, y0, x1, y1):
    return sorted(w['w'] for w in s['words'] if w['s'] >= READ and w['box'][0] < x1 and w['box'][2] > x0
                  and w['box'][1] < y1 and w['box'][3] > y0)


def _varied(a, b, cells, cfg):
    """Media changes unevenly (a new video frame, other artwork); a UI fill or colour change (a button turning grey,
    a selected card) changes evenly. True when the change inside these cells is uneven."""
    m = np.repeat(np.repeat(cells, CELL, axis=0), CELL, axis=1)
    d = (a['img'] - b['img'])[m]                         # signed change per pixel and channel
    d = d[np.abs(d).max(axis=1) > cfg['cell_threshold']]
    if len(d) < 20: return False
    med = np.median(d, axis=0)
    even = (np.abs(d - med).max(axis=1) <= max(12.0, 0.25 * float(np.abs(med).max()))).mean()
    return even < cfg.get('media_max_even', 0.5)


def _only_media(a, b, cfg):
    """True when every changed patch is a media block, a thin bar, or an ignored timer."""
    px, ch = _diff(a, b, cfg)
    if not ch.any(): return True, 'nothing changed'
    rows, cols = ch.shape
    grid = ch.astype(np.uint8)
    n, lab = cv2.connectedComponents(cv2.dilate(grid, np.ones((3, 3), np.uint8)), connectivity=8)
    kinds, lines = set(), []
    for i in range(1, n):
        cells = (grid > 0) & (lab == i)
        if not cells.any(): continue
        ys, xs = np.nonzero(cells)
        cy0, cy1, cx0, cx1 = ys.min(), ys.max(), xs.min(), xs.max()
        fx0, fy0, fx1, fy1 = cx0 / cols, cy0 / rows, (cx1 + 1) / cols, (cy1 + 1) / rows
        pm = px[cy0 * CELL:(cy1 + 1) * CELL, cx0 * CELL:(cx1 + 1) * CELL] & np.repeat(np.repeat(cells[cy0:cy1 + 1, cx0:cx1 + 1], CELL, axis=0), CELL, axis=1)
        pys, pxs = np.nonzero(pm)
        wa, wb = _words_in(a, fx0, fy0, fx1, fy1), _words_in(b, fx0, fy0, fx1, fy1)
        if len(pys):
            ly0, ly1, lx0, lx1 = cy0 * CELL + pys.min(), cy0 * CELL + pys.max(), cx0 * CELL + pxs.min(), cx0 * CELL + pxs.max()
            box = (lx0 / GW, ly0 / GH, (lx1 + 1) / GW, (ly1 + 1) / GH)
            if ly1 - ly0 + 1 <= 4 and lx1 - lx0 + 1 >= 2 * (ly1 - ly0 + 1) and not _words_in(a, *box) and not _words_in(b, *box):
                lines.append((ly0 + ly1) / 2)               # a line at most 4 px tall here (about 16 px on screen), no text on it
                kinds.add('a progress bar'); continue
        c = cells[cy0:cy1 + 1, cx0:cx1 + 1]
        area, dens = c.size, c.sum() / c.size
        if area >= cfg['media_min_area'] * rows * cols and dens >= cfg['media_min_density'] and wa == wb \
                and _varied(a, b, cells, cfg):
            kinds.add('video or artwork'); continue
        return False, 'part of the UI changed'
    lines.sort()
    if any(b - a <= 3 for a, b in zip(lines, lines[1:])):   # two thin lines on one row: an indicator moved (a tab), not a bar growing
        return False, 'part of the UI changed'
    return True, ' and '.join(sorted(kinds)) + ' changed' if kinds else 'only a timer changed'


def is_repeat(a, b, cfg):
    """(True, reason) when frame a repeats frame b under the three rules above."""
    ok, why = _text_same(a, b, cfg)
    if not ok: return False, why
    return _only_media(a, b, cfg)


def filter_frames(frames, sig, cfg):
    """frames: [{'id', 'recording', ...}] in time order. sig: id -> signature. Returns {id: {'same_as', 'why'}}."""
    out, kept = {}, {}
    for f in frames:
        pool = kept.setdefault(f['recording'], [])
        s = sig[f['id']]
        solid = {w['w'] for w in s['words'] if w['solid']}
        allw = {w['w'] for w in s['words']}
        for k in pool:                      # earliest first: a repeat points to the first frame of its state
            t = sig[k]
            if not (solid <= {w['w'] for w in t['words']} and {w['w'] for w in t['words'] if w['solid']} <= allw): continue
            rep, why = is_repeat(s, t, cfg)
            if rep:
                out[f['id']] = {'same_as': k, 'why': 'same text and layout; ' + why}
                break
        else:
            pool.append(f['id'])
    return out
