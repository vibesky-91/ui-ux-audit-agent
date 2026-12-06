"""Dry-run replies (./agent prepare --dry-run, ./agent review --dry-run): $0, no model is called.

Each stage gets a placeholder answer in the shape its prompt asks for, so every step after it (code checks, gates,
checker decisions, synthesiser, report, approval page, publishing) can be exercised without spending anything.
Every placeholder says STAND-IN. None of it is a review of the app, and no journey assignment is real.
"""
import json, re


def _screens(stdin):
    return list(dict.fromkeys(re.findall(r'Screen (J\d+-\d+)', stdin))) or list(dict.fromkeys(re.findall(r'(J\d+-\d+)', stdin)))


def _lines_after(stdin, marker):
    msg = json.loads(stdin)['message']['content']
    txt = '\n'.join(b.get('text', '') for b in msg if b.get('type') == 'text')
    part = txt.split(marker, 1)[1] if marker in txt else ''
    out = []
    for l in part.strip().split('\n'):
        l = l.strip()
        if not l.startswith('{'): break
        out.append(json.loads(l))
    return out


def reply(stage, stdin):
    if stage == 'privacy':
        return json.dumps({'leaks': []})
    if stage == 'journeys':
        ids = re.findall(r'Frame ([A-Z]\d{3}) at', stdin)
        nj = max(1, len(set(re.findall(r'\\n(\d{1,2})\. [^:]+:', stdin))))   # the journeys in the brief
        return json.dumps({'frames': [{'id': fid, 'journey': 1 + (i * nj) // max(1, len(ids)), 'area': 'STAND-IN area',
                                       'drop': i % 7 == 6, 'why': 'repeat' if i % 7 == 6 else '', 'same_as': ids[i - 1] if i % 7 == 6 else ''}
                                      for i, fid in enumerate(ids)]})   # every 7th frame a stand-in repeat, to exercise that path
    if stage == 'classifier':
        sid = re.search(r'screen_id: (J\d+-\d+)', stdin).group(1)
        return json.dumps({'screen_id': sid, 'purpose': f'STAND-IN card for {sid}', 'state': 'stand-in', 'layers': [],
                           'texts': [{'id': 't1', 'text': 'STAND-IN text', 'role': 'body', 'box': [0.1, 0.1, 0.5, 0.15]}],
                           'components': [], 'masked': [], 'system_or_third_party': [], 'unreadable': []})
    if stage == 'reviewer':
        ids = _screens(stdin)
        lens = 'stand-in'
        f = {'screens': ids[:1], 'element': 'STAND-IN element', 'component_ids': [], 'box': [0.1, 0.1, 0.5, 0.2],
             'quote': 'STAND-IN text', 'problem': 'STAND-IN finding: placeholder, not a real issue.',
             'why': 'Tests the plumbing only.', 'check_id': 'COPY-CONSISTENCY', 'severity': 1, 'principle': '',
             'status': 'likely', 'action': 'fix', 'code_fact': ''}
        return json.dumps({'lens': lens, 'findings': [f, dict(f, screens=ids[-1:], severity=2, action='improve')],
                           'works': [{'screens': ids[:1], 'what': 'STAND-IN strength.'}]})
    if stage == 'checker':
        fs = _lines_after(stdin, '=== FINDINGS TO CHECK (one JSON per line) ===')
        return json.dumps({'verdicts': [{'fid': f['fid'], 'q1': 'yes', 'q2': 'yes' if i % 3 else 'unsure', 'q3': 'yes',
                                         'severity': f.get('severity', 1), 'note': 'STAND-IN verdict'} for i, f in enumerate(fs)]})
    if stage == 'recheck':
        return json.dumps({'verdicts': []})
    if stage == 'synth':
        fs = _lines_after(stdin, '=== CHECKED FINDINGS (one JSON per line) ===')
        out = []
        for i, f in enumerate(fs, 1):
            out.append({'id': f'R{i:02d}', 'category': 'STAND-IN category', 'title': f'STAND-IN finding {i}', 'screens': f['screens'],
                        'element': f.get('element', ''), 'box': f.get('box', []), 'quote': f.get('quote', ''), 'problem': f.get('problem', ''),
                        'why': f.get('why', ''), 'recommendation': 'STAND-IN recommendation.', 'severity': f.get('severity', 1),
                        'status': f.get('status', 'likely'), 'action': f.get('action', 'fix'), 'check_id': f.get('check_id', ''),
                        'principle': '', 'merged_from': [f['fid']]})
        return json.dumps({'categories': ['STAND-IN category'], 'findings': out,
                           'works': [{'screens': out[0]['screens'] if out else [], 'what': 'STAND-IN strength.'}], 'screen_purposes': {}})
    if stage == 'merge':
        ids = list(dict.fromkeys(re.findall(r'id\\*": \\*"(R\d{3})', stdin)))
        groups = [{'members': ids[i:i + 2], 'category': 'STAND-IN category', 'severity': 2, 'title': 'STAND-IN merged finding',
                   'problem': 'STAND-IN: placeholder merge.'} if len(ids[i:i + 2]) > 1 else {'members': ids[i:i + 1], 'category': 'STAND-IN category', 'severity': 1}
                  for i in range(0, len(ids), 2)]   # pairs neighbours, to exercise the merge path
        return json.dumps({'categories': ['STAND-IN category'], 'groups': groups})
    raise ValueError(f'no stand-in for stage {stage}')
