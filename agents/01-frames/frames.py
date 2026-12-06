"""Agent 01: frames (code, no model). Cuts a screen recording into the distinct screens a person would screenshot.

How a frame is chosen:
- The video is sampled `sample_fps` times a second on a fixed time grid (frame timestamps are used, so a variable
  frame rate is handled). Each sample is compared with the previous one on a coarse grid.
- A screen that has stayed still for `stable_seconds` is kept once (the settled frame after a tap, a transition
  or a scroll).
- Where the screen never settles (a video playing in the player, an auto-rotating banner), one frame is kept every
  `fallback_every_seconds`.
- A frame whose grid matches a frame already kept from this recording (almost no cell changed) is skipped;
  a new toast, sheet, message or toggle state changes enough cells to be kept.
- Near-blank frames (black screens) are skipped.
Every kept frame is cropped (status bar and gesture bar) and scaled to the review size: 773 px wide, as tall as the
device screen in config/app.json after cropping (engine/app_config.py), the size the code checks expect.
Frames exist only in memory here: nothing unmasked is written to disk.
"""
import cv2
import numpy as np
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'engine'))
import app_config

W, H = app_config.screen_size()


def _crop_scale(frame, cfg):
    h = frame.shape[0]
    top, bot = int(round(h * cfg['crop_top_fraction'])), int(round(h * cfg['crop_bottom_fraction']))
    c = frame[top:h - bot] if bot > 0 else frame[top:]
    return cv2.resize(c, (W, H), interpolation=cv2.INTER_AREA)


def _crop_scale_fast(frame, cfg):
    """Cropped frame at small size, for comparisons only (cheaper than the full-size scale)."""
    h = frame.shape[0]
    top, bot = int(round(h * cfg['crop_top_fraction'])), int(round(h * cfg['crop_bottom_fraction']))
    c = frame[top:h - bot] if bot > 0 else frame[top:]
    return cv2.resize(c, (round(W / 4), round(H / 4)), interpolation=cv2.INTER_AREA)


def _small(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, (48, 96), interpolation=cv2.INTER_AREA).astype(np.float32)


def _changed_fraction(a, b, cell=4, thresh=6.0):
    d = np.abs(a - b)
    cells = d.reshape(96 // cell, cell, 48 // cell, cell).mean(axis=(1, 3))
    return float((cells > thresh).mean())


def info(path):
    cap = cv2.VideoCapture(path)
    if not cap.isOpened(): raise SystemExit(f'cannot open video: {path}')
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    return {'fps': fps, 'frames': n, 'seconds': round(n / fps, 1) if fps else None, 'width': w, 'height': h}


def extract(path, cfg):
    """Yield {'t': seconds, 'img': BGR W x H, 'kind': 'settled'|'moving'} for each distinct screen, in time order.

    Samples are taken on a fixed time grid using each frame's timestamp, so recordings with a variable frame rate
    (Android writes no new frames while the screen is still) are handled: a still screen simply repeats."""
    cap = cv2.VideoCapture(path)
    if not cap.isOpened(): raise SystemExit(f'cannot open video: {path}')
    dt = 1.0 / cfg['sample_fps']
    need = max(2, int(round(cfg['stable_seconds'] * cfg['sample_fps'])))
    st = {'kept': [], 'prev': None, 'still': 0, 'captured_run': False, 'last_keep_t': -1e9}

    def sample(g, frame, sm):
        moving = st['prev'] is not None and _changed_fraction(sm, st['prev']) > cfg['still_fraction']
        st['prev'] = sm
        if moving: st['still'], st['captured_run'] = 0, False
        else: st['still'] += 1
        kind = None
        if not moving and st['still'] >= need and not st['captured_run']:
            kind, st['captured_run'] = 'settled', True
        elif moving and g - st['last_keep_t'] >= cfg['fallback_every_seconds']:
            kind = 'moving'
        if not kind or float(sm.std()) < cfg['blank_std']: return None
        if st['kept'] and min(_changed_fraction(sm, k) for k in st['kept']) <= cfg['duplicate_fraction']:   # same screen, same state
            if kind == 'moving': st['last_keep_t'] = g
            return None
        st['kept'].append(sm); st['last_keep_t'] = g
        return {'t': round(g, 2), 'img': _crop_scale(frame, cfg), 'kind': kind}

    last, last_sm, t, g = None, None, 0.0, 0.0
    while cap.grab():
        t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        while last is not None and g < t - 1e-6:          # grid times before this frame still show the previous one
            r = sample(g, last, last_sm); g += dt
            if r: yield r
        ok, fr = cap.retrieve()
        if not ok: continue
        last, last_sm = fr, _small(_crop_scale_fast(fr, cfg))
    if last is not None:                                   # let the final screen settle
        end = t + cfg['stable_seconds'] + dt
        while g <= end:
            r = sample(g, last, last_sm); g += dt
            if r: yield r
    cap.release()
