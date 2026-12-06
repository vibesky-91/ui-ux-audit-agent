"""Cost estimate for a review, before anything is spent.

A token model of each stage: inputs are billed mostly at the 1-hour cache-write price ($8 per million tokens for
Claude Opus 5.5), outputs at $20 per million. Per-call sizes were measured on real review runs. The range is
+-35%: output length varies from run to run. Screen cards already made for the same screen, metadata, prompt and
settings are reused free.
"""
import csv, json, math, os
import pipeline as pl
import llm

CARD_USD = 0.127                     # one screen card, Opus 5.5 high (measured: 0.126-0.129)
IN_USD, OUT_USD = 8 / 1e6, 20 / 1e6  # per token


def _reviewer(n):                    # one lens reviewer call on n screens (screens, cards, code facts)
    return (8000 + 6000 * n) * IN_USD + 17000 * OUT_USD


def estimate(img_dir, manifest):
    rows = pl.inputs(img_dir, manifest)[0]   # same checks as a real run: privacy guard, columns, files, image size
    n = len(rows)
    cached = 0
    for r in rows:
        meta = ', '.join(f'{k}: {v}' for k, v in r.items() if k != 'core_set')
        f = pl.fp(pl.P('classifier.md'), llm.CFG['classifier'], meta, open(f'{img_dir}/{r["screen_id"]}.png', 'rb').read())
        if os.path.exists(os.path.join(pl.CACHE, f'{f}.json')): cached += 1
    split = n > pl.SPLIT_ABOVE or pl._bytes(img_dir, rows) > pl.MAX_REQ_BYTES
    st = {'screen cards': (n - cached) * CARD_USD}
    if split:
        js, parts = {}, []
        for r in rows: js.setdefault(r['screen_id'].split('-')[0], []).append(r)
        for jrows in js.values():   # same parts as the review: at most JOURNEY_MAX screens and MAX_REQ_BYTES per call
            if len(jrows) <= pl.JOURNEY_MAX and pl._bytes(img_dir, jrows) <= pl.MAX_REQ_BYTES: parts.append(len(jrows))
            else: parts += [len(c) for c in pl._chunks(jrows, img_dir, pl.JOURNEY_MAX)]
        js = {k: len(v) for k, v in js.items()}
        cross_calls = max(1, math.ceil((3500 * n + 120000) / 2 / pl.CROSS_MAX_TOKENS)) if 4000 * n > pl.CROSS_MAX_TOKENS else 1
        st['reviewers'] = sum(4 * _reviewer(k) for k in parts) + cross_calls * (min(4000 * n, pl.CROSS_MAX_TOKENS) * IN_USD + 25000 * OUT_USD)
        st['checker'] = sum(0.25 + 0.035 * k for k in js.values()) + math.ceil(n / 30) * 0.45
        st['synthesiser'] = 0.15 + 0.034 * n
    else:
        st['reviewers'] = 4 * _reviewer(n)
        st['checker'] = (5000 + 2500 * n + 150 * 4 * n) * IN_USD + max(4000, 170 * 4 * n) * OUT_USD   # ~4 findings per screen
        st['synthesiser'] = max(0.2, 0.15 + 0.03 * n)
    st['re-check'] = 0.25
    mid = sum(st.values())
    return {'screens': n, 'cached_cards': cached, 'split_by_journey': split, 'by_stage': {k: round(v, 2) for k, v in st.items()},
            'mid': round(mid, 2), 'low': round(mid * 0.65, 2), 'high': round(mid * 1.35, 2)}


def per_call(e):
    """Typical cost of one call per stage for this run, used to hold budget for calls that run in parallel."""
    n, split = e['screens'], e['split_by_journey']
    j = max(1, round(n / 18)) if split else 1
    rev_calls = 4 * max(j, -(-n // pl.JOURNEY_MAX)) + 1 if split else 4
    chk_calls = j + math.ceil(n / 30) if split else 1
    kept_guess = 3.75 * n                  # checked findings per screen, measured on earlier review runs
    synth_calls = 1 if not split or kept_guess <= pl.SYNTH_SINGLE_MAX else math.ceil(kept_guess / pl.SYNTH_BATCH_MAX) + 1
    b = e['by_stage']
    return {'classifier': CARD_USD, 'reviewer': round(b['reviewers'] / rev_calls, 2), 'checker': round(b['checker'] / chk_calls, 2),
            'recheck': 0.4, 'synth': round(b['synthesiser'] / synth_calls, 2)}


def show(e):
    lines = [f"Screens: {e['screens']} ({e['cached_cards']} screen cards already made, reused free)"
             + ('; reviewed journey by journey (over 30 screens)' if e['split_by_journey'] else '')]
    for k, v in e['by_stage'].items(): lines.append(f'  {k:<14} ${v:>6.2f}')
    lines.append(f"Estimated cost: about ${e['mid']:.2f} (range ${e['low']:.2f}-${e['high']:.2f}), drawn from your Claude plan's usage.")
    return '\n'.join(lines)
