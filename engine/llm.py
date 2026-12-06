"""Model-call layer. Every agent call is one isolated headless Claude Code call (`claude -p`) on your Claude login:
no tools, no settings, no CLAUDE.md, no MCP servers, a clean system prompt, run from an empty temporary folder.

Also here: the billing check (calls run on a Claude plan login; in API mode also on an Anthropic API key, see billing()), the cost ledger
(<run>/calls.jsonl), a clean stop when the plan's usage limit or the run's budget is reached (the run can be resumed),
retries for transient failures, and a free dry-run mode (STAND_IN): calls return placeholder output so every step can
be exercised without spending; its report is marked DRY RUN.
"""
import base64, json, os, re, subprocess, tempfile, threading, time, uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = json.load(open(os.path.join(ROOT, 'config', 'stages.json')))

# Environment variables removed from every agent call. Claude Code uses these credentials BEFORE your Claude plan
# login, and each one bills elsewhere: a cloud provider (Bedrock, Vertex, Foundry), a bearer token, an API key, or a
# Console profile. Removing them leaves the Claude plan login (/login, or a CLAUDE_CODE_OAUTH_TOKEN from
# `claude setup-token`, which also uses the plan). Source: code.claude.com/docs/en/authentication, "Authentication precedence".
BILLING_VARS = ['CLAUDE_CODE_USE_BEDROCK', 'CLAUDE_CODE_USE_VERTEX', 'CLAUDE_CODE_USE_FOUNDRY', 'CLAUDE_CODE_USE_ANTHROPIC_AWS',
                'CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD', 'CLAUDE_CODE_USE_MANTLE', 'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_API_KEY',
                'ANTHROPIC_BASE_URL', 'ANTHROPIC_PROFILE', 'ANTHROPIC_FEDERATION_RULE_ID', 'ANTHROPIC_ORGANIZATION_ID']
STRIP = ['CLAUDE_PROJECT_UUID', 'CLAUDE_PROJECT_TOOL', 'SYSTEM_REMINDER_MEMORY_CONTEXT', 'CLAUDE_CODE_USER_EMAIL',
         'CLAUDE_CODE_POST_TURN_MEMORY', 'CLAUDE_CODE_POST_TURN_MEMORY_CONFIG'] + BILLING_VARS
PLAN_AUTH = ('claude.ai', 'oauth_token')   # `claude auth status` authMethod values that use a Claude plan
ALLOW_API_BILLING = False                  # API mode (--allow-api-billing, or APP_REVIEW_BILLING=api): an Anthropic API
                                           # key may pay; cloud providers and other servers stay blocked
API_KEEP = ('ANTHROPIC_API_KEY',)          # kept in the calls' environment in API mode only
_billing = None
_warned = False


def api_mode():
    return ALLOW_API_BILLING or os.environ.get('APP_REVIEW_BILLING', '').lower() == 'api'


def call_env():
    """The environment every agent call (and the billing check) runs with."""
    strip = [v for v in STRIP if not (api_mode() and v in API_KEEP)]
    return {k: v for k, v in os.environ.items() if k not in strip}

LEDGER = None          # set by the pipeline to runs/<run>/calls.jsonl
MAX_USD = None         # budget for this run; the run pauses cleanly before a call once spent >= MAX_USD
STAND_IN = False
_spent = 0.0
_reserved = 0.0
_lock = threading.Lock()
# Typical cost of one call per stage, held against the budget while calls run in parallel, so parallel calls cannot
# overshoot the budget by a whole wave. The estimate for each run overwrites these.
EXPECTED_USD = {'privacy': 0.35, 'journeys': 0.8, 'classifier': 0.15, 'reviewer': 2.0, 'checker': 1.2, 'recheck': 0.4, 'synth': 2.6}
_sandbox = None
LIMIT_RE = re.compile(r"hit your (session|usage|weekly|daily) limit|usage limit|rate[ _-]?limit", re.I)


class UsageLimit(Exception):
    """The plan's usage limit was reached. Not retried: the run stops cleanly and can be resumed."""


class BudgetStop(Exception):
    """The run's budget (--max-usd) was reached. Finished stages are saved; resume with a higher budget."""


class BillingStop(Exception):
    """Claude Code is not logged in with a Claude plan, so calls would be billed elsewhere (API, cloud provider)."""


def billing():
    """(ok, what, fix) for the login the agent's calls will use, from `claude auth status` run with the same environment
    as the calls. ok is True only for a Claude plan login: /login with a Pro, Max, Team or Enterprise account, or a
    plan token from `claude setup-token` in CLAUDE_CODE_OAUTH_TOKEN. Anything else is refused. Free: no model call."""
    global _billing
    if _billing is not None and _billing[0] == api_mode(): return _billing[1]
    _billing = (api_mode(), _billing_check())
    return _billing[1]


def _billing_check():
    env = call_env()
    api = api_mode()
    relogin = 'run  claude  in a terminal, type  /login , and choose your Claude account with a subscription (not the Console account)'
    try:
        j = subprocess.run(['claude', 'auth', 'status', '--json'], capture_output=True, text=True, env=env, cwd=sandbox(), timeout=60)
        t = subprocess.run(['claude', 'auth', 'status', '--text'], capture_output=True, text=True, env=env, cwd=sandbox(), timeout=60)
        d = json.loads(j.stdout[j.stdout.find('{'):])
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        return (False, f'the Claude Code login could not be read ({type(e).__name__})', 'check that Claude Code is installed, then run  claude auth status --text')
    rows = {k.strip().lower(): v.strip() for k, v in (l.split(':', 1) for l in t.stdout.splitlines() if ':' in l)}
    how, key, prov = d.get('authMethod'), d.get('apiKeySource'), d.get('apiProvider')
    base = rows.get('anthropic base url', 'https://api.anthropic.com').rstrip('/')
    token = rows.get('auth token', '')
    if not d.get('loggedIn'):
        res = (False, 'Claude Code is not logged in', relogin)
    elif prov not in (None, 'firstParty'):
        res = (False, f'Claude Code sends calls to a cloud provider ({prov}), billed there', 'remove the cloud-provider settings, then ' + relogin)
    elif api and (key or 'profile' in rows) and base == 'https://api.anthropic.com':
        res = (True, f'an Anthropic API key or Console login ({key or rows.get("profile")}), billed per token to your API account', '')
    elif key == 'apiKeyHelper':
        res = (False, 'an apiKeyHelper script in your Claude Code settings supplies an API key (billed per token)',
                    'remove "apiKeyHelper" from ~/.claude/settings.json, then run ./agent check-setup again')
    elif key:
        res = (False, f'an API key is in use ({key}), billed per token', 'remove it from your shell and settings, then ' + relogin + '; or, to pay with it, add --allow-api-billing (or set APP_REVIEW_BILLING=api)')
    elif 'profile' in rows:
        res = (False, f'an Anthropic Console profile is in use ({rows["profile"]}), billed as API usage', 'type  /logout  in claude, then ' + relogin)
    elif base != 'https://api.anthropic.com':
        res = (False, f'calls go through another server ({base}), not your Claude plan', 'remove ANTHROPIC_BASE_URL from your settings, then ' + relogin)
    elif how == 'claude.ai':
        res = (True, 'your Claude plan', '')
    elif how == 'oauth_token' and env.get('CLAUDE_CODE_OAUTH_TOKEN') and (not token or 'CLAUDE_CODE_OAUTH_TOKEN' in token):
        res = (True, 'your Claude plan (a plan token from claude setup-token)', '')
    else:
        res = (False, f'the login is not a Claude plan (login method: {rows.get("login method") or how})', relogin)
    return res


def require_plan():
    """Stop before spending unless the calls will use a Claude plan, or, in API mode, an Anthropic API key."""
    global _warned
    if STAND_IN: return
    ok, what, fix = billing()
    if not ok:
        raise BillingStop(f'{what}. Nothing was spent. To fix: {fix}.')
    if 'API account' in what and not _warned:
        _warned = True
        print(f'BILLING: these calls use {what}, not a Claude plan. The estimate above is what your API account will be charged.')


def sandbox():
    """An empty folder outside this project, used as the working directory of every agent call, so no project file
    (CLAUDE.md, .claude/, eval/) can be picked up by an agent."""
    global _sandbox
    if _sandbox is None:
        _sandbox = tempfile.mkdtemp(prefix='ui-ux-audit-sandbox-')
    return _sandbox


def start_ledger(path):
    """Point the ledger at a run and load what the run has already spent (for resume and the budget)."""
    global LEDGER, _spent
    LEDGER = path
    _spent = 0.0
    if os.path.exists(path):
        for l in open(path):
            try: _spent += json.loads(l).get('cost') or 0
            except json.JSONDecodeError: pass
    return _spent


def spent(): return round(_spent, 4)


def text(t): return {"type": "text", "text": t}


def image(path):
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png",
            "data": base64.b64encode(open(path, 'rb').read()).decode()}}


def atomic_dump(obj, path):
    tmp = f'{path}.tmp'
    with open(tmp, 'w') as f: json.dump(obj, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def _ledger(row):
    if LEDGER:
        with _lock, open(LEDGER, 'a') as f: f.write(json.dumps(row, ensure_ascii=False) + '\n')


def _cfg(stage):
    c = CFG[stage]; return c['model'], c['effort']


def _run(cmd, stdin):
    env = call_env()
    p = subprocess.run(cmd, input=stdin, capture_output=True, text=True, env=env, cwd=sandbox(), timeout=1800)
    ev = [json.loads(l) for l in p.stdout.splitlines() if l.strip().startswith('{')]
    res = [e for e in ev if e.get('type') == 'result']
    return p, (res[-1] if res else None)


STOPPED = None   # set once the plan's usage limit is hit, so calls still queued in parallel do not start


def _exec(cmd, stdin, stage, model, effort, log_path, retries=2):
    global _spent, _reserved
    if STAND_IN:
        import standin
        out = {'text': standin.reply(stage, stdin), 'cost': 0.0, 'sec': 0, 'out_tokens': 0, 'in_uncached': 0, 'cache_write': 0,
               'cache_read': 0, 'model': 'stand-in', 'effort': effort, 'stage': stage, 'attempt': 1, 'session_id': None}
        if log_path: atomic_dump(out, log_path)
        _ledger({k: v for k, v in out.items() if k != 'text'})
        return out
    if STOPPED: raise UsageLimit(STOPPED)
    require_plan()   # checked once per run (the result is kept); a second guard behind the commands' own check
    hold = EXPECTED_USD.get(stage, 1.0)
    with _lock:
        if MAX_USD is not None and _spent + _reserved + hold > MAX_USD:
            raise BudgetStop(f'spent ${_spent:.2f} (plus ${_reserved:.2f} in calls still running) of the ${MAX_USD:.2f} budget; '
                             f'the next {stage} call (about ${hold:.2f}) would pass it')
        _reserved += hold
    try:
        return _attempts(cmd, stdin, stage, model, effort, log_path, retries)
    finally:
        with _lock: _reserved -= hold


def _attempts(cmd, stdin, stage, model, effort, log_path, retries):
    global _spent, STOPPED
    for attempt in range(retries + 1):
        t0 = time.time()
        p, r = _run(cmd, stdin)
        blob = (str(r.get('result', '')) if r else '') + ' ' + p.stderr[-300:]
        failed = (r is None) or bool(r.get('is_error'))   # only a failed call can be a limit stop (a review may mention "limit")
        if failed and ((r and r.get('api_error_status') == 429) or LIMIT_RE.search(blob)):
            _ledger({'stage': stage, 'event': 'usage_limit', 'message': blob.strip()[:200], 'at': time.strftime('%H:%M:%S')})
            STOPPED = blob.strip()[:200]
            raise UsageLimit(STOPPED)
        if r and r.get('is_error') and r.get('total_cost_usd'):   # a failed attempt can still cost something: count it
            with _lock: _spent += r['total_cost_usd']
            _ledger({'stage': stage, 'event': 'failed_attempt', 'cost': round(r['total_cost_usd'], 4), 'message': blob.strip()[:200]})
        if r and not r.get('is_error'):
            u = r.get('usage', {})
            out = {'text': r['result'], 'cost': round(r['total_cost_usd'], 4), 'sec': round(time.time() - t0),
                   'out_tokens': u.get('output_tokens', 0), 'in_uncached': u.get('input_tokens', 0),
                   'cache_write': u.get('cache_creation_input_tokens', 0), 'cache_read': u.get('cache_read_input_tokens', 0),
                   'model': model, 'effort': effort, 'stage': stage, 'attempt': attempt + 1, 'session_id': r.get('session_id')}
            with _lock: _spent += out['cost']
            if log_path: atomic_dump(out, log_path)
            _ledger({k: v for k, v in out.items() if k != 'text'})
            return out
        if attempt < retries:
            time.sleep([30, 120][attempt])
    raise RuntimeError(f'call failed after {retries + 1} attempts ({stage}): {p.stderr[-300:]} {p.stdout[-300:]}')


def base_cmd(model, effort, system):
    return ['claude', '-p', '--output-format', 'stream-json', '--verbose', '--model', model, '--effort', effort,
            '--tools', '', '--system-prompt', system, '--setting-sources', '', '--no-chrome', '--strict-mcp-config',
            '--disable-slash-commands']


def call(blocks, system, stage, log_path=None):
    """One independent call (no session kept)."""
    model, effort = _cfg(stage)
    cmd = base_cmd(model, effort, system) + ['--input-format', 'stream-json', '--no-session-persistence', '--session-id', str(uuid.uuid4())]
    msg = json.dumps({"type": "user", "message": {"role": "user", "content": blocks}}) + '\n'
    return _exec(cmd, msg, stage, model, effort, log_path)


def parse_json(t):
    t = t.strip(); t = re.sub(r'^```(?:json)?\s*|\s*```$', '', t)
    i = min([x for x in (t.find('{'), t.find('[')) if x >= 0]); j = max(t.rfind('}'), t.rfind(']'))
    return json.loads(t[i:j + 1])
