"""The app under review, read in one place: config/app.json (app name, platform, the person using it, the recording
device, currencies, third-party UI). Everything that used to be fixed to one app and one phone comes from here:
the size screens are scaled to, the px-per-dp (or pt) scale the code checks measure with, the platform's touch-target
minimum, the system UI the gates drop, and the words filled into the prompts ({app}, {platform}, {user},
{min_target}, {system_ui}).
"""
import json, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W = 773   # every screen is scaled to this width; the height follows the device's shape after cropping

# Platform rules. Each entry:
#   name        shown in prompts ("the Example Shop Android app")
#   unit        the design unit the platform measures in
#   min_target  the platform's minimum touch target, in that unit
#   system_ui   what the platform itself draws (never the app's UI): prompts list it; gates drop findings about it
#   gate        regexes (lower case) that mark a finding as being about that system UI
PLATFORMS = {
    'android': {
        'name': 'Android', 'unit': 'dp', 'min_target': 48,
        'system_ui': 'Android system UI (permission dialogs, notifications, the share sheet, Google Play billing)',
        'gate': [r'google play', r'play billing', r'android (notification|permission|system) (dialog|prompt|sheet)'],
    },
    'ios': {
        'name': 'iOS', 'unit': 'pt', 'min_target': 44,
        'system_ui': 'iOS system UI (permission prompts, notifications, the share sheet, App Store / StoreKit billing)',
        'gate': [r'app store', r'apple pay', r'in-app purchase', r'storekit', r'ios (notification|permission|system) (dialog|prompt|sheet|alert)'],
    },
}


_app = None


def app():
    """config/app.json, checked once."""
    global _app
    if _app is None:
        p = os.path.join(ROOT, 'config', 'app.json')
        if not os.path.exists(p): raise SystemExit('config/app.json is missing: copy the example in the README and fill it in for your app')
        a = json.load(open(p, encoding='utf-8'))
        need = ['app', 'platform', 'user', 'device']
        miss = [k for k in need if not a.get(k)] + [f'device.{k}' for k in ('width_px', 'height_px', 'scale') if not a.get('device', {}).get(k)]
        if miss: raise SystemExit(f'config/app.json is missing: {", ".join(miss)}')
        if a['platform'] not in PLATFORMS:
            raise SystemExit(f'config/app.json: platform "{a["platform"]}" is not supported yet; use one of: {", ".join(PLATFORMS)}')
        a.setdefault('currency', [])
        a.setdefault('third_party_ui', [])
        _app = a
    return _app


def platform():
    return PLATFORMS[app()['platform']]


def screen_size(prepare_cfg=None):
    """(W, H) of every reviewed screen: 773 wide, and as tall as the device screen is after the status bar and gesture
    bar are cropped (the crop fractions in config/prepare.json), rounded the same way the frame cutter crops."""
    if app().get('screen_px'): return tuple(app()['screen_px'])   # an exact size, e.g. to match screens made earlier
    if prepare_cfg is None: prepare_cfg = json.load(open(os.path.join(ROOT, 'config', 'prepare.json')))
    d = app()['device']; h = d['height_px']
    kept = h - int(round(h * prepare_cfg['crop_top_fraction'])) - int(round(h * prepare_cfg['crop_bottom_fraction']))
    return W, int(W * kept / d['width_px'] + 0.5)


def px_per_unit():
    """Scaled-screen px per dp (Android) or pt (iOS): screen width in units = device px / scale."""
    d = app()['device']
    return round(W / (d['width_px'] / d['scale']), 2)


def min_target():
    p = platform(); return f'{p["min_target"]} {p["unit"]}'


def system_ui_text():
    extra = app()['third_party_ui']
    return platform()['system_ui'] + (' and third-party UI (' + ', '.join(extra) + ', payment gateway pages)' if extra
                                      else ' and third-party UI (sign-in providers, payment apps, payment gateway pages)')


def gate_patterns():
    import re
    return platform()['gate'] + [re.escape(x.lower()) for x in app()['third_party_ui']]


def fill(text):
    """The prompt text with the app's words filled in. Only these exact tokens are replaced, so JSON examples in the
    prompts (which use braces) are left alone."""
    a = app()
    for k, v in (('{app}', a['app']), ('{platform}', platform()['name']), ('{user}', a['user']),
                 ('{min_target}', min_target()), ('{system_ui}', system_ui_text())):
        text = text.replace(k, v)
    return text
