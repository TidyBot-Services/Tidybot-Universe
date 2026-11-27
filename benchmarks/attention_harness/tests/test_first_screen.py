"""11-27: the page performance gate measures the same first screen live.js draws (firstScreenScope in ui/live.js)."""
import importlib.util
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def perf_check():
    spec = importlib.util.spec_from_file_location('perf_check_fs', ROOT / 'scripts/attentionbench/perf_check.py')
    module = importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def view(versions, tries, unexecuted=()):
    return dict(dev_v2_compat=dict(versions=[dict(version=v) for v in range(1, versions + 1)],
                                   jobs=[dict(kind='execute', version=v, receipt=dict(bundle=dict(sha256='b')))
                                         for v in range(1, versions + 1) if v not in unexecuted]),
                agent=dict(tries=[dict(number=n) for n in range(1, tries + 1)]))


def test_gate_scope_matches_the_page():
    pc = perf_check()
    assert pc.first_screen_scope(ROOT, view(16, 78)) == ({15, 16}, {75, 76, 77, 78})
    assert pc.first_screen_scope(ROOT, view(16, 78, unexecuted={16})) == ({14, 15}, {75, 76, 77, 78})
    assert pc.first_screen_scope(ROOT, view(2, 4)) is None


def test_a_release_without_the_constants_is_measured_whole(tmp_path):
    ui = tmp_path / 'benchmarks/attention_harness/ui';ui.mkdir(parents=True)
    (ui / 'live.js').write_text('// before 11-27\n')
    assert perf_check().first_screen_scope(tmp_path, view(16, 78)) is None


def test_js_and_python_agree_on_random_shapes():
    import random
    rng = random.Random(7);pc = perf_check()
    shapes = [(rng.randint(0, 20), rng.randint(0, 90), set(rng.sample(range(1, 21), rng.randint(0, 4)))) for _ in range(40)]
    js = r'''
const fs=require('fs'),vm=require('vm');const src=fs.readFileSync(process.argv[1],'utf8');
const a=src.indexOf('  const FIRST_SCREEN_VERSIONS='),b=src.indexOf('  async function agentWorkspaceSnapshot(',a);
const ctx=vm.createContext({});vm.runInContext(src.slice(a,b)+';this.f=firstScreenScope;',ctx);
const out=JSON.parse(process.argv[2]).map(v=>{const s=ctx.f(v);return s&&[[...s.versions].sort((x,y)=>x-y),[...s.tries].sort((x,y)=>x-y)];});
console.log(JSON.stringify(out));'''
    views = [view(v, t, u) for v, t, u in shapes]
    done = subprocess.run(['node', '-e', js, str(ROOT / 'benchmarks/attention_harness/ui/live.js'), json.dumps(views)],
                          capture_output=True, text=True, check=True)
    expected = [None if (s := pc.first_screen_scope(ROOT, v)) is None else [sorted(s[0]), sorted(s[1])] for v in views]
    assert json.loads(done.stdout) == expected
