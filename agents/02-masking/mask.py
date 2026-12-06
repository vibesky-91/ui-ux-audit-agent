"""Agent 02: masking (code, no model). Covers personal data on a screen before any model sees it.

Local text recognition (RapidOCR, runs on this computer) reads every text box on the screen. Then:
- phone: a run of 10 or more digits (spaces, dashes and +91 allowed inside, but not times or dates), or a partly
  hidden number such as 98XXXXXX10; plus the value next to a label such as "Mobile", "Phone" or "sent to".
  When the recognised text joins a label and its value ("Enter OTP sent to +91 98..."), only the value part is
  covered, so the reviewers still see the label.
- names: any text containing a name listed in config/private_names.txt (case and spaces ignored), or any part of
  such a name of 4 or more letters as a whole word ("Hi Sam" is caught when "Sam Taylor" is listed).
- otp: on a screen that mentions an OTP or a verification code, the whole row of code digits under that label,
  whether or not every digit was read (text recognition misses single digits in boxes).
- payment_ids: the value next to "Payment ID", "Order ID", "Transaction ID", "UPI ID", "UTR" or "Reference", and any
  UPI ID on its own (name@bank, 98XXXXXX10@ybl), which the email rule misses because it has no dot after the @.
- email: any text shaped like an email address.
Each covered area gets a grey box labelled "masked" (the reviewers are told these are not app UI). Masking errs
towards covering too much: a box on harmless text costs little; a missed phone number is a leak.
"""
import re
import numpy as np
from PIL import Image, ImageDraw, ImageFont

_ocr = None
GREY, LABEL = (43, 43, 43), (150, 150, 150)
PHONE_LABELS = ['mobile number', 'phone number', 'mobile', 'phone', 'sent to', 'registered number', 'contact number', 'whatsapp number']
ID_LABELS = ['payment id', 'order id', 'transaction id', 'txn id', 'upi id', 'utr', 'reference id', 'reference no', 'ref no', 'transaction ref', 'bank ref no']
OTP_WORDS = ['otp', 'verificationcode', 'enterthecode', 'enter4digit', 'enter6digit']


def ocr():
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR()
    return _ocr


def _items(img_bgr):
    res, _ = ocr()(img_bgr)
    out = []
    for pts, text, score in (res or []):
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        out.append({'box': [min(xs), min(ys), max(xs), max(ys)], 'text': text, 'norm': re.sub(r'\s+', '', text).lower()})
    return out


def _same_line(a, b):
    ay0, ay1, by0, by1 = a['box'][1], a['box'][3], b['box'][1], b['box'][3]
    ov = min(ay1, by1) - max(ay0, by0)
    return ov > 0.5 * min(ay1 - ay0, by1 - by0)


PHONE_RUN = re.compile(r'\+?\d[\d \-()]{8,}\d')
UPI_RE = re.compile(r'(?<![\w.@-])[a-z0-9][a-z0-9.\-_]{1,}@[a-z][a-z0-9]{1,}(?![a-z0-9]*\.[a-z])')   # a UPI ID: name@bank, no dot after the @; "Rs 99 @ checkout" is not one


def _label_re(labels):
    # whole words only, spaces optional (text recognition often drops them): "PhonePe" and "iMobile" are not labels
    return re.compile('|'.join(r'(?<![a-z])' + r'\s*'.join(map(re.escape, l.split())) + r'(?![a-z])' for l in labels), re.I)


PHONE_RE, ID_RE = _label_re(PHONE_LABELS), _label_re(ID_LABELS)


def _label_end(it, rx):
    """Character position where a label ends in this text box, or None if the box holds no label."""
    m = rx.search(it['text'])
    return m.end() if m else None


def _value_part(it, start=0):
    """The part of a box from its first digit or '+' at or after `start`, by character position (label kept visible)."""
    t = it['text']; m = re.search(r'[+\d]', t[start:])
    if not m: return it['box']
    k = start + m.start()
    if k == 0: return it['box']
    x0, y0, x1, y1 = it['box']
    return [x0 + (x1 - x0) * k / max(1, len(t)) - 6, y0, x1, y1]


def _value_after(label, items, H):
    """The text next to a label: to its right on the same line, else the nearest text just below it."""
    right = [i for i in items if i is not label and _same_line(i, label) and i['box'][0] >= label['box'][2] - 5]
    if right: return right
    lh = label['box'][3] - label['box'][1]
    below = [i for i in items if i is not label and 0 <= i['box'][1] - label['box'][3] <= 1.6 * lh
             and min(i['box'][2], label['box'][2] + 400) > max(i['box'][0], label['box'][0] - 50)]
    return sorted(below, key=lambda i: i['box'][1])[:1]


def find(img_bgr, rules, names):
    """Return [{'box': [x0,y0,x1,y1] in pixels, 'kind': ...}] for everything to cover on this screen."""
    H, W = img_bgr.shape[:2]
    items = _items(img_bgr)
    hits = []
    names_n = [re.sub(r'\s+', '', n).lower() for n in names if len(re.sub(r'\s+', '', n)) >= 3]
    parts = sorted({p.lower() for n in names for p in re.findall(r'[^\W\d_]{4,}', n)})
    part_re = re.compile('|'.join(r'(?<![^\W\d_])' + re.escape(p) + r'(?![^\W\d_])' for p in parts), re.I) if parts else None
    lines = []
    for it in sorted(items, key=lambda i: (i['box'][1], i['box'][0])):
        for ln in lines:
            if _same_line(ln[0], it): ln.append(it); break
        else: lines.append([it])
    for it in items:
        n = it['norm']
        digits = re.sub(r'\D', '', n)
        run = max((len(re.sub(r'\D', '', m.group())) for m in PHONE_RUN.finditer(it['text'])), default=0)
        if rules.get('phone') and (run >= 10 or re.search(r'\d{2,}[x*•●]{3,}\d{2,}', n)):
            hits.append((_value_part(it), 'phone'))
        if rules.get('names') and (any(k in n for k in names_n) or (part_re and part_re.search(it['text']))):
            hits.append((it['box'], 'name'))
        if rules.get('email') and re.search(r'[\w.+-]+@[\w-]+\.[\w.]+', n):
            hits.append((it['box'], 'email'))
        if rules.get('payment_ids') and UPI_RE.search(it['text'].lower()):
            hits.append((it['box'], 'payment_id'))
        e = _label_end(it, PHONE_RE) if rules.get('phone') else None
        if e is not None:
            rest = it['text'][e:]
            if len(re.sub(r'\D', '', rest)) >= 4: hits.append((_value_part(it, e), 'phone'))   # value joined to the label
            else:
                for v in _value_after(it, items, H): hits.append((v['box'], 'phone'))
        e = _label_end(it, ID_RE) if rules.get('payment_ids') else None
        if e is not None:
            rest = it['text'][e:].strip(' :#-')
            if len(rest) >= 5: hits.append((_value_part(it, e) if re.search(r'[+\d]', rest) else it['box'], 'payment_id'))
            else:
                for v in _value_after(it, items, H): hits.append((v['box'], 'payment_id'))
    if rules.get('phone'):   # a number split over several boxes on one line
        for ln in lines:
            if len(ln) > 1 and len(re.sub(r'\D', '', ''.join(i['norm'] for i in ln))) >= 10 and \
                    all(re.fullmatch(r'[+\d\-()x*•]+', i['norm']) for i in ln):
                hits += [(i['box'], 'phone') for i in ln]
    if rules.get('otp'):
        labels = [i for i in items if any(w in i['norm'] for w in OTP_WORDS)]
        for lab in labels:
            y_top = lab['box'][3]
            digit_boxes = [i for i in items if re.fullmatch(r'\d{1,6}', i['norm']) and 0 <= i['box'][1] - y_top <= 0.2 * H]
            if digit_boxes:
                y0 = min(i['box'][1] for i in digit_boxes); y1 = max(i['box'][3] for i in digit_boxes)
                pad = 0.5 * (y1 - y0) + 10
                hits.append(([0.05 * W, y0 - pad, 0.95 * W, y1 + pad], 'otp'))
            elif any(w in lab['norm'] for w in ('enter', 'sent', 'verify', 'code')):
                hits.append(([0.05 * W, y_top + 5, 0.95 * W, y_top + 0.1 * H], 'otp'))   # digits unread: cover the row where they sit
    out = []
    for box, kind in hits:
        x0, y0, x1, y1 = box
        b = [max(0, int(x0 - 8)), max(0, int(y0 - 8)), min(W, int(x1 + 8)), min(H, int(y1 + 8))]
        if b[2] > b[0] and b[3] > b[1] and (b, kind) not in [(o['box'], o['kind']) for o in out]:
            out.append({'box': b, 'kind': kind})
    return out


def apply(img_bgr, boxes):
    """Draw the grey 'masked' boxes. Returns an RGB PIL image."""
    im = Image.fromarray(img_bgr[:, :, ::-1].copy())
    d = ImageDraw.Draw(im)
    try: font = ImageFont.truetype('Arial.ttf', 20)
    except OSError:
        try: font = ImageFont.truetype('DejaVuSans.ttf', 20)
        except OSError: font = ImageFont.load_default()
    for m in boxes:
        x0, y0, x1, y1 = m['box']
        d.rectangle([x0, y0, x1, y1], fill=GREY)
        d.text((x0 + 6, y0 + 2), 'masked', fill=LABEL, font=font)
    return im
