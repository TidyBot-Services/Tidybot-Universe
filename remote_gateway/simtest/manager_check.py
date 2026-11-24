"""Local real check of the manager role (remote-manager.md v1): real gateway + real page in Chrome + fake harness, two users and a
shared manager account logged in with two emails. Nothing here touches qifei. Ports 8951/8952 (new, test only).
Usage: rr-sim/venv/bin/python -B -m remote_gateway.simtest.manager_check . OUTDIR   (needs playwright + Chrome)"""
import asyncio, json, os, subprocess, sys, time, urllib.request
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve(); OUT = Path(sys.argv[2]).resolve(); OUT.mkdir(parents=True, exist_ok=True)
GW, FAKE = 8951, 8952
sys.path.insert(0, str(ROOT))
from remote_gateway.simtest.run_sim import gateway_config, OPEN_LIMITS  # noqa

state = OUT / 'gateway-state'; state.mkdir(exist_ok=True, mode=0o700)
for n in ('gateway.sqlite3', 'audit.jsonl', 'gateway.secret', 'public-pause'):(state / n).unlink(missing_ok=True)
config = gateway_config(OUT, port=GW, upstream=f'http://127.0.0.1:{FAKE}', slots=3)
# Owner limits back to the defaults that matter here: one active run per person.
value = json.loads(config.read_text()); value['limits']['active_runs'] = 1; config.write_text(json.dumps(value, indent=2))
env = {**os.environ, 'PYTHONPATH': str(ROOT)}
def cli(*a, check=True):
    done = subprocess.run([sys.executable, '-B', '-m', 'remote_gateway', '--config', str(config), *a], cwd=ROOT, capture_output=True, text=True, env=env)
    if check and done.returncode:raise SystemExit(f'cli {a} failed rc={done.returncode}\n{done.stderr}')
    return done
cli('secret')
procs = [subprocess.Popen([sys.executable, '-B', '-m', 'remote_gateway.simtest.fake_harness', '--port', str(FAKE), '--secret-file', str(state / 'gateway.secret'),
                           '--speed', '1', '--think-seconds', '25', '--try-seconds', '40', '--tries', '3'], cwd=ROOT, env=env, stdout=open(OUT / 'fake.log', 'wb'), stderr=subprocess.STDOUT),
         subprocess.Popen([sys.executable, '-B', '-m', 'remote_gateway', '--config', str(config), 'serve'], cwd=ROOT, env=env, stdout=open(OUT / 'gateway.log', 'wb'), stderr=subprocess.STDOUT)]
results = []
def check(name, ok, detail=''):
    results.append(dict(check=name, ok=bool(ok), detail=detail)); print(('PASS ' if ok else 'FAIL ') + name, detail if not ok else '', flush=True)
def fake_state():
    with urllib.request.urlopen(f'http://127.0.0.1:{FAKE}/sim/state', timeout=5) as r:return json.load(r)
def wait_up(url):
    for _ in range(100):
        try:urllib.request.urlopen(url, timeout=1);return
        except Exception:time.sleep(.2)
    raise SystemExit('not up: ' + url)

FETCH = '''async ([method, path, body]) => {
  const token = document.getElementById('attentionbench-clear')?.dataset.controlToken || '';
  const r = await fetch(path, {method, credentials: 'same-origin', headers: {...(body === null ? {} : {'Content-Type': 'application/json'}), ...(token ? {'X-Attention-Token': token} : {})}, body: body === null ? undefined : JSON.stringify(body)});
  const text = await r.text(); let json = null; try { json = JSON.parse(text); } catch (e) {}
  return {status: r.status, json, text: text.slice(0, 300)};
}'''
LAB = dict(credential='lab', provider='parcc', model='parcc/GLM')
def selection(key):
    return dict(selection=dict(request_key=key, tasks=['pick_place_counter_to_sink'], seeds=[101], policies=['reactive_help'], mode='interactive', help_budget=1,
                               agent_provider=dict(roles=dict(dev=LAB, eval=LAB, advisor=LAB))))

async def shot(page, path):
    # The boot splash covers the page for a moment after each load; wait it out so the picture shows the run page.
    await page.wait_for_selector('#ab-boot', state='hidden', timeout=30000); await page.wait_for_timeout(800)
    await page.screenshot(path=path)

async def main():
    from playwright.async_api import async_playwright
    wait_up(f'http://127.0.0.1:{FAKE}/sim/state'); wait_up(f'http://127.0.0.1:{GW}/login')
    codes = [cli('invite', '--days', '1').stdout.split()[1] for _ in range(3)]
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel='chrome', headless=True, args=['--disable-gpu'])
        errors = []
        async def person(code, email, name):
            ctx = await browser.new_context(viewport=dict(width=1440, height=1000)); page = await ctx.new_page()
            page.on('pageerror', lambda e:errors.append(f'{email}: {e}'))
            await page.goto(f'http://127.0.0.1:{GW}/login')
            await page.fill('input[name=email]', email); await page.fill('input[name=code]', code)
            if name:await page.fill('input[name=name]', name)
            await page.click('button[type=submit], input[type=submit]'); await page.wait_for_url('**/ui/home.html')
            await page.goto(f'http://127.0.0.1:{GW}/ui/')
            await page.wait_for_selector('#attentionbench-clear[data-control-token]')
            page.call = lambda m, p, b=None:page.evaluate(FETCH, [m, p, b])
            return page
        alice = await person(codes[0], 'alice@example.org', 'Alice')
        bob = await person(codes[1], 'bob@example.org', 'Bob')
        ops1 = await person(codes[2], 'ops-zhang@example.org', 'Lab manager')  # the shared account, first person
        ops2 = await person(codes[2], 'ops-li@example.org', '')                 # same invite code, another person's email
        # Flag the shared account from the command line only, exactly as on qifei (abctl manager add wraps this).
        added = cli('manager', 'add', 'ops-zhang@example.org'); check('CLI manager add by email', added.returncode == 0 and added.stdout.startswith('add: u-'), added.stdout)
        listed = cli('manager', 'list').stdout; check('CLI manager list shows the account with both emails', 'ops-li@example.org' in listed and 'ops-zhang@example.org' in listed, listed)
        bad = cli('manager', 'add', 'nobody@example.org', check=False); check('CLI unknown user exits non-zero with a message', bad.returncode != 0 and 'Unknown user' in bad.stderr, bad.stderr.strip())
        s1 = await ops1.call('GET', '/api/session'); s2 = await alice.call('GET', '/api/session')
        check('/api/session: manager true for shared account, false for Alice', s1['json']['manager'] is True and s2['json']['manager'] is False, [s1, s2])
        # No web path grants the flag
        for method, path in (('POST', '/api/session'), ('PUT', '/api/session'), ('POST', '/api/manager'), ('POST', '/api/managers')):
            r = await alice.call(method, path, {'manager': True}); check(f'no web grant: {method} {path} -> {r["status"]}', r['status'] in (404, 405))
        # Bob starts a run; Alice makes one she never starts.
        made = await bob.call('POST', '/api/dev-v2/experiments', dict(selection('bob-run-1-xyz'), start=True))
        check('Bob starts a run', made['status'] == 200, made); bob_run = made['json']['experiment_id']
        made = await alice.call('POST', '/api/dev-v2/experiments', dict(selection('alice-run-1-xyz'), start=False))
        check('Alice creates a run without starting it', made['status'] == 200, made); alice_run = made['json']['experiment_id']
        for _ in range(100):
            if fake_state()['runs'].get(bob_run, {}).get('state') == 'running':break
            await asyncio.sleep(.2)
        check("Bob's run is running on the fake host", fake_state()['runs'][bob_run]['state'] == 'running')
        base = f'/api/dev-v2/experiments/{bob_run}'
        # A non-manager still gets UNOWNED on someone else's run.
        for cmd in ('pause', 'run', 'cancel'):
            r = await alice.call('POST', f'{base}/{cmd}', {}); check(f'Alice (not manager) {cmd} Bob\'s run -> 404', r['status'] == 404, r)
        r = await alice.call('POST', f'{base}/help-reply', dict(cell='a' * 64, execution_id='e000001', content='hi')); check("Alice help-reply Bob's run -> 404", r['status'] == 404, r)
        # Manager view of Bob's run: Pause / Stop visible.
        await ops1.goto(f'http://127.0.0.1:{GW}/ui/#exp={bob_run}'); await ops1.reload()
        await ops1.wait_for_selector('[data-dev-pause]', state='visible', timeout=20000)
        view = await ops1.evaluate("document.getElementById('attentionbench-clear').dataset.lobbyView")
        check('manager page marks lobbyView=manager', view == 'manager', view)
        await shot(ops1, str(OUT / '1-manager-sees-pause-on-bobs-run.png'))
        await ops1.click('[data-dev-pause]')
        for _ in range(100):
            if fake_state()['runs'][bob_run]['state'] == 'paused':break
            await asyncio.sleep(.2)
        check('manager (ops-zhang) Pause click -> Bob\'s run paused on the host', fake_state()['runs'][bob_run]['state'] == 'paused')
        await ops1.wait_for_selector('[data-managed-by="pause"]', timeout=20000)
        await shot(ops1, str(OUT / '2-paused-by-manager-manager-view.png'))
        # Bob sees it too.
        await bob.goto(f'http://127.0.0.1:{GW}/ui/#exp={bob_run}'); await bob.reload()
        await bob.wait_for_selector('[data-managed-by="pause"]', timeout=20000)
        check('Bob sees "Paused by manager"', 'Paused by manager' in await bob.inner_text('[data-managed-by]'))
        await shot(bob, str(OUT / '3-paused-by-manager-owner-view.png'))
        # The manager cannot answer Bob's help, nor start Alice's never-started run.
        r = await ops1.call('POST', f'{base}/help-reply', dict(cell='a' * 64, execution_id='e000001', content='hi')); check('manager help-reply Bob\'s run -> 404', r['status'] == 404, r)
        r = await ops1.call('POST', f'/api/dev-v2/experiments/{alice_run}/run', {}); check("manager start Alice's never-started run -> 403 manager_cannot_start", r['status'] == 403 and r['json'].get('code') == 'manager_cannot_start', r)
        # Second person on the shared account resumes it (signed as Bob; Bob's limits).
        await ops2.goto(f'http://127.0.0.1:{GW}/ui/#exp={bob_run}'); await ops2.reload()
        await ops2.wait_for_selector('[data-dev-resume]:not([disabled])', state='visible', timeout=20000)
        await ops2.click('[data-dev-resume]')
        for _ in range(100):
            if fake_state()['runs'][bob_run]['state'] == 'running':break
            await asyncio.sleep(.2)
        check('manager (ops-li) Resume click -> Bob\'s run running again', fake_state()['runs'][bob_run]['state'] == 'running')
        await ops2.wait_for_selector('[data-managed-by="resume"]', timeout=20000)
        await shot(ops2, str(OUT / '4-resumed-by-manager.png'))
        # Stop through the existing End run dialog, no other confirmation.
        await ops2.wait_for_selector('#ab-emergency-interrupt:not([disabled]), #ab-cancel-run:not([disabled])', timeout=20000)
        await ops2.click('#ab-emergency-interrupt, #ab-cancel-run')
        await ops2.wait_for_selector('[data-end-run-dialog]', timeout=10000)
        await shot(ops2, str(OUT / '5-end-run-dialog-manager.png'))
        await ops2.click('[data-end-run-confirm]')
        for _ in range(100):
            if fake_state()['runs'][bob_run]['state'] == 'cancelled':break
            await asyncio.sleep(.2)
        check('manager End run -> Bob\'s run cancelled', fake_state()['runs'][bob_run]['state'] == 'cancelled')
        await bob.reload(); await bob.wait_for_selector('[data-managed-by="stop"]', timeout=20000)
        check('Bob sees "Stopped by manager"', 'Stopped by manager' in await bob.inner_text('[data-managed-by]'))
        await shot(bob, str(OUT / '6-stopped-by-manager-owner-view.png'))
        convo = await bob.inner_text('body'); check('Bob conversation says "A manager stopped this run."', 'A manager stopped this run.' in convo and 'You stopped this run.' not in convo)
        # Public data never carries the manager's email or id.
        runs = await alice.call('GET', '/api/runs'); lobby = await alice.call('GET', '/api/lobby')
        check('no manager email in /api/runs or /api/lobby', all('ops-' not in json.dumps(x['json']) for x in (runs, lobby)))
        # Audit
        log = [json.loads(l) for l in cli('manager', 'log', '--run', bob_run).stdout.splitlines()]
        (OUT / 'manager-log.json').write_text(json.dumps(log, indent=1))
        ok = [(r['action'], r['email'], r['status']) for r in reversed(log)]
        check('audit: pause by ops-zhang, help? no row, resume+stop by ops-li, all 200',
              [x for x in ok if x[2] == 200] == [('pause', 'ops-zhang@example.org', 200), ('resume', 'ops-li@example.org', 200), ('stop', 'ops-li@example.org', 200)], ok)
        check('audit rows name owner Bob and the manager account', len({r['owner_id'] for r in log}) == 1 and len({r['manager_id'] for r in log}) == 1, log)
        calls = [l for l in open(OUT / 'fake.log', errors='replace')]  # fake log, for the record
        st = fake_state()
        # The fake host answers 403 'not owner' to any command not signed as the run's owner, so the pause/resume/stop above prove Bob's signature.
        check('fake host recorded no time-share violation', not st['violations'], st['violations'])
        check('no page script errors', not errors, errors)
        await browser.close()

try:asyncio.run(main())
except Exception as error:
    check('script finished without exception', False, f'{type(error).__name__}: {error}')
finally:
    for p in procs:p.terminate()
    for p in procs:p.wait(timeout=10)
    (OUT / 'results.json').write_text(json.dumps(results, indent=1, ensure_ascii=False))
    print(f"{sum(r['ok'] for r in results)}/{len(results)} passed")
