"""Agent 06: code checks. Measurements only, never verdicts. Input: screen cards + screens. Output: list of code facts."""
import re
import numpy as np
from PIL import Image
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'engine'))
import app_config

W, H = app_config.screen_size()
DP = app_config.px_per_unit()  # scaled px per dp (Android) or pt (iOS), from the device in config/app.json
_CUR = sorted(app_config.app()['currency'], key=len, reverse=True)   # price symbols, longest first ('US$' before '$')
_KEEP = ''.join(re.escape(c) for c in sorted(set(''.join(_CUR))) if not c.isalnum())   # symbols norm() must not strip
PRICE_RE = re.compile('(' + '|'.join(map(re.escape, _CUR)) + r')\s?(\d+(?:\.\d+)?)\s*(/\s*\w+)?') if _CUR else None
UI_ROLES = {'heading', 'body', 'button', 'link', 'tab', 'nav', 'label', 'placeholder', 'input', 'toast', 'banner', 'badge', 'price', 'chip', 'other'}


def _lum(rgb):
    c = np.asarray(rgb, dtype=float) / 255.0
    c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]


def _ratio(l1, l2):
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _px(box):
    x0, y0, x1, y1 = box
    return max(0, int(x0 * W)), max(0, int(y0 * H)), min(W, int(round(x1 * W))), min(H, int(round(y1 * H)))


def contrast(img, box):
    """Text contrast inside a box: background = dominant colour, text = the pixels furthest from it."""
    x0, y0, x1, y1 = _px(box)
    if x1 - x0 < 6 or y1 - y0 < 6:
        return None
    px = img[y0:y1, x0:x1].reshape(-1, 3).astype(float)
    # background: median of the most common coarse colour bucket
    q = (px // 24).astype(int)
    keys, inv, counts = np.unique(q, axis=0, return_inverse=True, return_counts=True)
    bg = np.median(px[inv.ravel() == counts.argmax()], axis=0)
    d = np.linalg.norm(px - bg, axis=1)
    if (d > 60).sum() < 12:
        return None
    fg_px = px[d >= np.percentile(d, 95)]
    fg = np.median(fg_px, axis=0)
    return round(_ratio(_lum(fg), _lum(bg)), 2), '#%02x%02x%02x' % tuple(int(v) for v in fg), '#%02x%02x%02x' % tuple(int(v) for v in bg)


def fill_region(img, box):
    """Refine a filled button's true bounds: flood the fill colour sampled just inside its left edge."""
    x0, y0, x1, y1 = _px(box)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None
    cy = (y0 + y1) // 2
    sx = min(x1 - 1, x0 + max(3, (x1 - x0) // 12))
    seed = img[cy, sx].astype(float)
    pad = 30
    X0, Y0, X1, Y1 = max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad), min(H, y1 + pad)
    sub = img[Y0:Y1, X0:X1].astype(float)
    mask = np.linalg.norm(sub - seed, axis=2) < 38
    # rows/cols where the fill covers a decent share, contiguous around the seed
    rows = mask.mean(axis=1) > 0.35
    cols = mask.mean(axis=0) > 0.25
    r0 = cy - Y0
    if not rows[r0]:
        return None
    top = r0
    while top > 0 and rows[top - 1]: top -= 1
    bot = r0
    while bot < len(rows) - 1 and rows[bot + 1]: bot += 1
    c0 = sx - X0
    left = c0
    while left > 0 and cols[left - 1]: left -= 1
    right = c0
    while right < len(cols) - 1 and cols[right + 1]: right += 1
    h, w = bot - top + 1, right - left + 1
    return dict(h_px=h, w_px=w, h_dp=round(h / DP, 1), w_dp=round(w / DP, 1), fill='#%02x%02x%02x' % tuple(int(v) for v in seed))


def norm(s):
    return re.sub(r'\s+', ' ', re.sub(r'[^\w%/ ' + _KEEP + ']', '', s.lower())).strip()


def run(cards, img_dir):
    imgs = {sid: np.asarray(Image.open(f'{img_dir}/{sid}.png').convert('RGB')) for sid in cards}
    facts = []

    def add(kind, screens, text, data):
        facts.append({'id': f'CF{len(facts) + 1:02d}', 'kind': kind, 'screens': screens, 'fact': text, 'data': data})

    # 1. Contrast of UI text (WCAG 1.4.3: 4.5:1, or 3:1 for large text)
    for sid, c in cards.items():
        for t in c.get('texts', []):
            if t.get('role') not in UI_ROLES or not t.get('box') or len(t.get('text', '')) < 2:
                continue
            r = contrast(imgs[sid], t['box'])
            if not r:
                continue
            ratio, fg, bg = r
            h_dp = (t['box'][3] - t['box'][1]) * H / DP
            need = 3.0 if h_dp >= 24 else 4.5
            if ratio < need:
                add('contrast', [sid], f'{sid} {t["id"]} "{t["text"][:60]}" ({t.get("role")}): measured contrast {ratio}:1 '
                    f'(text {fg} on {bg}); WCAG 1.4.3 needs {need}:1. Measured from the described box; approximate.',
                    {'text_id': t['id'], 'ratio': ratio, 'need': need})

    # 2. Filled buttons: true size, siblings on one row, same label across screens
    btns = []
    for sid, c in cards.items():
        for comp in c.get('components', []):
            if comp.get('type') in ('button', 'chip', 'tab', 'toggle') and comp.get('box') and comp.get('label'):
                m = fill_region(imgs[sid], comp['box'])
                if m and m['h_px'] >= 12:
                    btns.append(dict(sid=sid, id=comp['id'], label=comp['label'], key=norm(comp['label']), **m,
                                     y=(comp['box'][1] + comp['box'][3]) / 2, style=comp.get('style', '')))
    for sid in cards:
        row = [b for b in btns if b['sid'] == sid]
        for i, a in enumerate(row):
            for b in row[i + 1:]:
                if abs(a['y'] - b['y']) * H < 20 and min(a['h_px'], b['h_px']) / max(a['h_px'], b['h_px']) < 0.8:
                    add('sibling-size', [sid], f'{sid}: "{a["label"][:30]}" is {a["h_dp"]} dp tall and "{b["label"][:30]}" beside it is '
                        f'{b["h_dp"]} dp (measured fill heights).', {'a': a['id'], 'b': b['id']})
    by_label = {}
    for b in btns:
        by_label.setdefault(b['key'], []).append(b)
    for key, bs in by_label.items():
        if len({b['sid'] for b in bs}) < 2:
            continue
        cols = np.array([[int(b['fill'][i:i + 2], 16) for i in (1, 3, 5)] for b in bs], dtype=float)
        hs = [b['h_px'] for b in bs]
        spread = max(np.linalg.norm(cols[i] - cols[j]) for i in range(len(bs)) for j in range(len(bs)))
        if spread > 80 or min(hs) / max(hs) < 0.8:
            desc = '; '.join(f'{b["sid"]}: fill {b["fill"]}, {b["h_dp"]}x{b["w_dp"]} dp' for b in bs)
            add('same-label-variants', sorted({b['sid'] for b in bs}), f'Button/chip "{bs[0]["label"][:40]}" differs across screens: {desc}.',
                {'label': bs[0]['label']})

    # 3. The same UI string written with different capitalisation or punctuation across the app
    groups = {}
    for sid, c in cards.items():
        for t in c.get('texts', []):
            if t.get('role') in UI_ROLES and 2 < len(t.get('text', '')) < 80:
                groups.setdefault(norm(t['text']), {}).setdefault(t['text'].strip(), set()).add(sid)
    for k, forms in groups.items():
        if len(forms) > 1 and k:
            add('string-variants', sorted({s for v in forms.values() for s in v}),
                'Same string written differently: ' + ' | '.join(f'"{f}" ({", ".join(sorted(s))})' for f, s in forms.items()), {})
    # word-level: a word lower-case in one UI string and capitalised mid-string in another
    words = {}
    for sid, c in cards.items():
        for t in c.get('texts', []):
            if t.get('role') not in UI_ROLES or t.get('role') == 'body':
                continue
            toks = re.findall(r"[A-Za-z]{3,}", t.get('text', ''))
            if len(toks) > 1 and all(w[0].isupper() for w in toks):
                continue  # Title Case string: a house style, not a mid-text capital
            for i, w in enumerate(toks):
                if i == 0:
                    continue
                words.setdefault(w.lower(), {}).setdefault(w, set()).add((sid, t['text'][:50]))
    n = 0
    for w, forms in sorted(words.items()):
        if len(forms) > 1 and any(f.islower() for f in forms) and n < 20:
            ex = ' | '.join(f'"{f}" in ' + '; '.join(f'{s}: "{tx}"' for s, tx in sorted(v)[:2]) for f, v in forms.items())
            add('word-case', sorted({s for v in forms.values() for s, _ in v}), f'The word "{w}" appears with different capitalisation mid-text: {ex}.', {})
            n += 1

    # 4. Prices: the same kind of price with different amounts
    prices = {}
    for sid, c in cards.items():
        for t in c.get('texts', []):
            for m in (PRICE_RE.finditer(t.get('text', '')) if PRICE_RE else ()):
                prices.setdefault((m.group(3) or '').replace(' ', ''), []).append((sid, m.group(1) + m.group(2), t['text'][:60]))
    for unit, lst in prices.items():
        if unit and len({a for _, a, _ in lst}) > 1:
            add('price-variants', sorted({s for s, _, _ in lst}), f'Prices per "{unit}" differ: ' + ' | '.join(f'{s}: {a} ("{tx}")' for s, a, tx in lst), {})
    allp = '; '.join(f'{s}: {a} ("{tx}")' for lst in prices.values() for s, a, tx in lst)
    if allp:
        add('price-list', sorted({s for lst in prices.values() for s, _, _ in lst}), 'All prices on screen: ' + allp[:1500], {})

    # 5. UI text cut off
    for sid, c in cards.items():
        for t in c.get('texts', []):
            if t.get('cut') and t.get('role') in ('button', 'heading', 'tab', 'nav', 'label', 'link', 'chip', 'toast', 'banner'):
                add('cut-text', [sid], f'{sid} {t["id"]} "{t["text"][:60]}" ({t["role"]}) is cut off (per the screen card).', {'text_id': t['id']})
    return facts
