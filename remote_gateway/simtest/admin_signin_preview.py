"""Local preview of the Administrator sign-in (11-22 user): real gateway + real pages in Chrome + fake harness. Nothing here touches
qifei or 8769. Ports 8961/8962 (new, test only). Screenshots: login page with the entry, the admin form, a failed attempt, and the
signed-in administrator (Home and Run page) in Light and Dark.
Usage: rr-sim/venv/bin/python -B -m remote_gateway.simtest.admin_signin_preview . OUTDIR   (needs playwright + Chrome)"""
import asyncio, json, os, re, subprocess, sys, time, urllib.request
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve(); OUT = Path(sys.argv[2]).resolve(); OUT.mkdir(parents=True, exist_ok=True)
GW = int(os.environ.get('PREVIEW_PORT', 8961)); FAKE = GW + 1  # 11-22: a new port per preview, never an existing one
sys.path.insert(0, str(ROOT))
from remote_gateway.simtest.run_sim import gateway_config  # noqa

state = OUT / 'gateway-state'; state.mkdir(exist_ok=True, mode=0o700)
for n in ('gateway.sqlite3', 'audit.jsonl', 'gateway.secret', 'public-pause'):(state / n).unlink(missing_ok=True)
config = gateway_config(OUT, port=GW, upstream=f'http://127.0.0.1:{FAKE}', slots=3)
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
    results.append(dict(check=name, ok=bool(ok), detail=str(detail)[:300])); print(('PASS ' if ok else 'FAIL ') + name, detail if not ok else '', flush=True)
def wait_up(url):
    for _ in range(100):
        try:urllib.request.urlopen(url, timeout=1);return
        except Exception:time.sleep(.2)
    raise SystemExit('not up: ' + url)
LAB = dict(credential='lab', provider='parcc', model='parcc/GLM')
SELECTION = dict(selection=dict(request_key='bob-run-1-xyz', tasks=['pick_place_counter_to_sink'], seeds=[101], policies=['reactive_help'], mode='interactive', help_budget=1,
                                agent_provider=dict(roles=dict(dev=LAB, eval=LAB, advisor=LAB))), start=True)

async def main():
    from playwright.async_api import async_playwright
    wait_up(f'http://127.0.0.1:{FAKE}/sim/state'); wait_up(f'http://127.0.0.1:{GW}/login')
    bob_code, spare_code = [cli('invite', '--days', '14').stdout.split()[1] for _ in range(2)]
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel='chrome', headless=True, args=['--disable-gpu'])
        errors = []
        async def context(theme='light'):
            ctx = await browser.new_context(viewport=dict(width=1440, height=900))
            await ctx.add_init_script(f"try{{localStorage.setItem('attention.theme','{theme}')}}catch(e){{}}")
            page = await ctx.new_page(); page.on('pageerror', lambda e:errors.append(str(e))); return page
        async def invite_login(page, code, email, name):
            await page.goto(f'http://127.0.0.1:{GW}/login'); await page.fill('input[name=email]', email); await page.fill('input[name=code]', code)
            if name:await page.fill('input[name=name]', name)
            await page.click('button[type=submit]'); await page.wait_for_url('**/ui/home.html')
        # Bob has a running run, so the admin's Run page has something to show.
        bob = await context(); await invite_login(bob, bob_code, 'bob@example.org', 'Bob')
        made = await bob.evaluate('''async body => { const r = await fetch('/api/dev-v2/experiments', {method:'POST', headers:{'Content-Type':'application/json','X-Attention-Token': (await (await fetch('/ui/')).text()).match(/data-control-token="([^"]+)"/)[1]}, body: JSON.stringify(body)}); return {status: r.status, json: await r.json()}; }''', SELECTION)
        check('Bob starts a run', made['status'] == 200, made)
        # 11-22 (user): the shared administrator account is created from the command line, with no invite.
        added = cli('manager', 'add', '--name', 'HAIL admin'); lines = added.stdout.split('\n')
        admin_code = lines[1].split(': ', 1)[1] if len(lines) > 1 and lines[1].startswith('administrator code: ') else None
        check('CLI manager add --name creates the account and prints a HAIL code once', added.stdout.startswith('add: u-') and '(HAIL admin)' in lines[0] and re.fullmatch(r'HAIL-[a-z]+-[a-z]+-[a-z]+-\d\d', admin_code or ''), added.stdout.replace(admin_code or '-', '<code>'))
        check('no invite was used for the administrator account', len([l for l in cli('invites').stdout.splitlines() if l.strip()]) == 2)
        for theme in ('dark', 'light'):
            page = await context(theme); await page.emulate_media(color_scheme=theme)
            await page.goto(f'http://127.0.0.1:{GW}/login'); await page.wait_for_timeout(600)
            check(f'login page has the Administrator sign-in entry ({theme})', await page.locator('.more a[href="/login?mode=admin"]').count() == 1)
            await page.screenshot(path=str(OUT / f'1-login-with-admin-entry-{theme}.png'), full_page=True)
            await page.click('.more a[href="/login?mode=admin"]'); await page.wait_for_url('**/login?mode=admin'); await page.wait_for_timeout(400)
            check(f'admin form takes only the administrator code ({theme})', await page.locator('input[name=email]').count() == 0)
            await page.screenshot(path=str(OUT / f'2-admin-form-{theme}.png'), full_page=True)
            # A wrong code, and an invite code in the admin form: both give the same generic message.
            for label, code in (('wrong code', 'HAIL-river-orbit-table-07'), ('invite code', bob_code)):
                await page.fill('input[name=code]', code)
                await page.click('button[type=submit]'); await page.wait_for_url('**/login?failed=admin&mode=admin')
                msg = await page.inner_text('strong[role=alert]')
                check(f'admin form with {label} -> generic failure ({theme})', msg == 'That administrator code is not valid.', msg)
            await page.screenshot(path=str(OUT / f'3-admin-failed-{theme}.png'), full_page=True)
            # Dark: typed loosely (lower case, spaces); light: as printed.
            await page.fill('input[name=code]', admin_code.lower().replace('-', ' ') if theme == 'dark' else admin_code)
            await page.click('button[type=submit]'); await page.wait_for_url('**/ui/home.html')
            await page.wait_for_selector('[data-shell-admin]', timeout=10000); await page.wait_for_timeout(3500)
            check(f'Home header shows Administrator ({theme})', (await page.inner_text('[data-shell-admin]')).strip().lower() == 'administrator')
            check(f'Home shows no status error ({theme})', not (await page.locator('text=Could not read').count()))
            await page.screenshot(path=str(OUT / f'4-admin-home-{theme}.png'))
            s = await page.evaluate("fetch('/api/session').then(r => r.json())"); check(f'admin session manager=true ({theme})', s['manager'] is True, s)
            if theme == 'light':
                # 11-22 (user): pause Bob's run from the admin page with its session's CSRF token; CLI audit identifies the session.
                paused = await page.evaluate('''async id => { const r = await fetch('/api/dev-v2/experiments/' + id + '/pause', {method:'POST', headers:{'Content-Type':'application/json','X-Attention-Token': (await (await fetch('/ui/')).text()).match(/data-control-token="([^"]+)"/)[1]}, body:'{}'}); return {status:r.status, json:await r.json()}; }''', made['json']['experiment_id'])
                check(f'admin pauses Bob\'s run with CSRF ({theme})', paused['status'] == 200, paused)
                rows = []
                for _ in range(20):
                    rows = [json.loads(line) for line in cli('manager', 'log').stdout.splitlines()]
                    if rows:break
                    await asyncio.sleep(.05)
                check(f'manager log shows null email and session tags ({theme})', len(rows) == 1 and all(r['email'] is None and re.fullmatch('[0-9a-f]{12}', r.get('session_tag') or '') and r['action'] == 'pause' and r['status'] == 200 for r in rows), rows)
            await page.goto(f'http://127.0.0.1:{GW}/ui/'); await page.wait_for_selector('#ab-boot', state='hidden', timeout=30000)
            await page.wait_for_selector('[data-lb-admin]', timeout=20000); await page.wait_for_timeout(1200)
            check(f'Run page header chip shows Administrator ({theme})', 'ADMINISTRATOR' in (await page.inner_text('[data-lb-me]')).upper())
            await page.screenshot(path=str(OUT / f'5-admin-run-page-{theme}.png'))
        # Same login rate limit: hammer the admin form from one address until 429.
        statuses = []
        for _ in range(40):
            req = urllib.request.Request(f'http://127.0.0.1:{GW}/login', data=b'mode=admin&code=guess', method='POST')
            try:
                class NoRedirect(urllib.request.HTTPRedirectHandler):
                    def redirect_request(self, *a, **k):return None
                statuses.append(urllib.request.build_opener(NoRedirect).open(req, timeout=5).status)
            except urllib.error.HTTPError as error:statuses.append(error.code)
            if statuses[-1] == 429:break
        check('repeated admin-form failures hit the existing login rate limit (429)', statuses[-1] == 429, statuses)
        audit = (state / 'audit.jsonl').read_text()
        check('administrator code never appears in the audit log', admin_code not in audit)
        check('no page errors', not errors, errors)
        await browser.close()

try:asyncio.run(main())
finally:
    for p in procs:p.terminate()
    (OUT / 'results.json').write_text(json.dumps(results, indent=2))
print(f"{sum(r['ok'] for r in results)}/{len(results)} passed")
sys.exit(0 if all(r['ok'] for r in results) else 1)
