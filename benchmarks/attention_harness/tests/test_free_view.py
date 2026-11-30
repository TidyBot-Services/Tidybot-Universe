"""3D replay route: built once, for people only, never inside what Dev can read."""
import gzip, os, time
import json
from pathlib import Path

import pytest

from benchmarks.attention_harness import dev_agent_view, free_view

EID = 'e000003'


def make_cell(tmp_path, sources=free_view.SOURCES, video=True, episode_name='openarm365-dev-abc123'):
    episode = tmp_path/'cell/agent/private/executions'/EID/episode_name
    episode.mkdir(parents=True)
    for name in sources:(episode/name).write_text('{}')
    if video:(episode/'advisor_replay.mp4').write_bytes(b'video')
    (tmp_path/'cell/agent/ws').mkdir()
    (tmp_path/'cell/agent/private/public').mkdir()
    return dict(dev_mode='agent', artifact_dir=str(tmp_path/'cell')), episode


def make_scene(tmp_path, robot='openarm365', number=2, seed=118):
    cell, _ = make_cell(tmp_path)
    private = Path(cell['artifact_dir'])/'agent/private'
    episode = private/'cross-seed/v0001'/str(seed)/f'{robot}-dev-abc123'
    episode.mkdir(parents=True)
    for name in free_view.SOURCES:(episode/name).write_text('{}')
    runs = [dict(seed=104, outcome='pass')]*(number-2)+[dict(seed=seed, outcome='pass')]
    (private/'cross-seed/v0001.json').write_text(json.dumps(dict(runs=runs)))
    return cell, episode, f'free-view/v0001/scene-{number}'


def exporter(calls, problem=None):
    def export(episode, out):
        calls.append(episode)
        if problem:return problem
        (out/'scene.json').write_text('{"format":"test"}')
        (out/'geom.bin').write_bytes(b'G'*5000)
        (out/'poses.bin').write_bytes(b'P'*3000)
    return export


@pytest.fixture
def calls(monkeypatch):
    made = []
    monkeypatch.setattr(free_view, '_export', exporter(made))
    monkeypatch.setattr(free_view, 'MIN_FREE_BYTES', 0)
    return made


@pytest.mark.parametrize('episode_name', ['openarm365-dev-abc', 'franka365-dev-abc'])
def test_first_request_builds_once_and_later_ones_read(tmp_path, calls, episode_name):
    cell, episode = make_cell(tmp_path, episode_name=episode_name)
    path, kind = dev_agent_view.artifact(cell, f'free-view/{EID}/geom.bin.gz')
    assert kind == 'application/octet-stream' and gzip.decompress(path.read_bytes()) == b'G'*5000
    assert gzip.decompress(dev_agent_view.artifact(cell, f'free-view/{EID}/poses.bin.gz')[0].read_bytes()) == b'P'*3000
    scene, kind = dev_agent_view.artifact(cell, f'free-view/{EID}/scene.json')
    assert kind == 'application/json' and scene.read_text() == '{"format":"test"}'
    assert calls == [episode]
    folder = episode/free_view.FOLDER
    assert sorted(p.name for p in folder.iterdir()) == ['geom.bin.gz', 'geom.sha256', 'poses.bin.gz', 'scene.json']  # 11-29: geometry fingerprint
    assert not folder.with_name(folder.name+'.tmp').exists()


@pytest.mark.parametrize('episode_name', ['openarm365-dev-abc', 'franka365-dev-abc', 'another-robot-dev-abc'])
def test_preview_finds_finished_and_live_recordings_without_a_server(tmp_path, monkeypatch, episode_name):
    import http.server
    import runpy
    import sys
    from types import SimpleNamespace

    root = tmp_path/'runs';cache = tmp_path/'cache'
    episode = root/'devexp-abc/artifacts/devexp-abc/cells/cell/agent/private/executions'/EID/episode_name
    episode.mkdir(parents=True)
    script = Path(__file__).resolve().parents[3]/'scripts/attentionbench/free_view_preview.py'
    monkeypatch.setattr(sys, 'argv', [str(script), str(tmp_path/'ui'), '0', str(root), 'unused-python', str(cache)])
    monkeypatch.setattr(http.server, 'ThreadingHTTPServer', lambda *a: SimpleNamespace(serve_forever=lambda: None))
    # run_path configures these module globals; let monkeypatch restore them afterwards.
    monkeypatch.setattr(free_view, 'LIVE_ROOT', free_view.LIVE_ROOT)
    monkeypatch.setattr(free_view, '_sim_python', free_view._sim_python)
    builds = []
    def build(source, out, export):
        builds.append(source)
        return out
    monkeypatch.setattr(free_view, 'build', build)
    preview = runpy.run_path(str(script))
    assert preview['live_cell']('devexp-abc', 'cell')['active_episode'] == str(episode)
    (episode/'native_result.json').write_text('{}')
    assert preview['live_cell']('devexp-abc', 'cell')['active_episode'] is None
    assert preview['bundle']('devexp-abc', 'cell', EID) == (cache/'devexp-abc/cell'/EID, None)
    assert builds == [episode]
    (episode.parent/'franka365-dev-other').mkdir()
    assert preview['bundle']('devexp-abc', 'cell', EID)[0] is None
    assert builds == [episode]


@pytest.mark.parametrize('robot', ['openarm365', 'franka365', 'another-robot'])
@pytest.mark.parametrize('number,seed', [(2, 118), (3, 124)])
def test_scene_route_resolves_receipt_seed_and_caches_any_embodiment(tmp_path, calls, robot, number, seed):
    cell, episode, base = make_scene(tmp_path, robot, number, seed)
    # Ignore directories that are not episodes, even if they contain display media.
    other = episode.parent/'unrelated';other.mkdir();(other/'advisor_replay.mp4').write_bytes(b'video')
    for filename, kind in free_view.TYPES.items():
        path, actual_kind = dev_agent_view.artifact(cell, base+'/'+filename)
        assert path == episode/free_view.FOLDER/filename and actual_kind == kind
        if filename.endswith('.gz'):assert gzip.decompress(path.read_bytes()) in (b'G'*5000, b'P'*3000)
        assert not dev_agent_view._public_name(base+'/'+filename)
    assert calls == [episode]
    assert list((Path(cell['artifact_dir'])/'agent/ws').rglob('*')) == []


@pytest.mark.parametrize('robot', ['franka365', 'another-robot'])
def test_own_scene_route_accepts_any_embodiment(tmp_path, calls, robot):
    cell, episode = make_cell(tmp_path)
    renamed = episode.with_name(f'{robot}-dev-abc123');episode.rename(renamed)
    (renamed.parent/'unrelated').mkdir()
    path, _ = dev_agent_view.artifact(cell, f'free-view/{EID}/scene.json')
    assert path == renamed/free_view.FOLDER/'scene.json' and calls == [renamed]


@pytest.mark.parametrize('robot', ['openarm365', 'franka365', 'another-robot'])
def test_scene_replay_evidence_reaches_the_bundle_for_any_embodiment(tmp_path, calls, robot):
    from benchmarks.attention_harness.dev_agent_ui_projection import scene_replay
    cell, episode, base = make_scene(tmp_path, robot)
    (episode/'advisor_replay.mp4').write_bytes(b'video')
    (episode/'camera_views.json').write_text(json.dumps(dict(views=dict(external=dict(status='saved', video='advisor_replay.mp4')))))
    replay = scene_replay(cell, 'x0001-1')
    video = replay['replays']['advisor_replay.mp4']
    assert replay['views']['external']['status'] == 'saved'
    name = video['uri'].split('/replays/', 1)[1]
    assert dev_agent_view.artifact(cell, 'replays/'+name)[0] == episode/'advisor_replay.mp4'
    assert dev_agent_view.artifact(cell, base+'/scene.json')[0] == episode/free_view.FOLDER/'scene.json'


@pytest.mark.parametrize('robot', ['openarm365', 'franka365', 'another-robot'])
@pytest.mark.parametrize('legacy', [False, True])
def test_recording_readers_share_episode_lookup_with_execution_route(tmp_path, calls, robot, legacy):
    from benchmarks.attention_harness import dev_agent_ui_projection as ui
    import hashlib
    cell, episode = make_cell(tmp_path, episode_name=f'{robot}-dev-abc',
                              sources=() if legacy else free_view.SOURCES)
    if not legacy:
        other = episode.parent/'unrelated';other.mkdir()
        (other/'advisor_replay.mp4').write_bytes(b'other video')
    assert ui.episode_file(cell, EID, 'advisor_replay.mp4') == b'video'
    assert ui.episode_digest(cell, EID, 'advisor_replay.mp4') == hashlib.sha256(b'video').hexdigest()
    assert ui.episode_path(cell, EID, 'advisor_replay.mp4') == episode/'advisor_replay.mp4'
    if legacy:
        with pytest.raises(FileNotFoundError, match='native-physics.jsonl'):
            dev_agent_view.artifact(cell, f'free-view/{EID}/scene.json')
        assert calls == []
    else:
        assert dev_agent_view.artifact(cell, f'free-view/{EID}/scene.json')[0] == episode/free_view.FOLDER/'scene.json'
        assert calls == [episode]


@pytest.mark.parametrize('name', [
    'v0001/scene-1/scene.json', 'v0001/scene-0/scene.json', 'v0001/scene--2/scene.json',
    'v0001/scene-02/scene.json', 'v001/scene-2/scene.json', 'v0001/scene-2/scene.xml',
    'v0001/scene-2/geom.bin', 'v0001/scene-2/native-physics.jsonl', 'v0001/scene-2/../scene.json',
    '../v0001/scene-2/scene.json', 'v0001/scene-2/sub/scene.json', 'v0001/scene-2/scene.json/x',
    'v0001/scene-2/%2e%2e/scene.json', 'v0001/scene-2\\scene.json', '/v0001/scene-2/scene.json'])
def test_scene_route_refuses_bad_names(tmp_path, calls, name):
    cell, _, _ = make_scene(tmp_path)
    with pytest.raises(FileNotFoundError):dev_agent_view.artifact(cell, 'free-view/'+name)
    assert calls == []


@pytest.mark.parametrize('runs', [None, [], [{}], [dict(seed='../outside')], [dict(seed=True)], [dict(seed=-1)]])
def test_scene_route_refuses_missing_or_bad_receipt(tmp_path, calls, runs):
    cell, episode, base = make_scene(tmp_path)
    receipt = episode.parent.parent.with_suffix('.json')
    if runs is None:receipt.unlink()
    else:receipt.write_text(json.dumps(dict(runs=runs)))
    with pytest.raises(FileNotFoundError):dev_agent_view.artifact(cell, base+'/scene.json')
    assert calls == []


@pytest.mark.parametrize('bad', ['missing-source', 'missing-source-cached', 'multiple-episodes', 'unknown-scene', 'unknown-version', 'not-agent'])
def test_scene_route_refuses_unavailable_recordings(tmp_path, calls, bad):
    cell, episode, base = make_scene(tmp_path)
    if bad == 'missing-source-cached':
        dev_agent_view.artifact(cell, base+'/scene.json')
        calls.clear()
        (episode/'native-physics.jsonl').unlink()
    if bad == 'missing-source':(episode/'native-physics.jsonl').unlink()
    if bad == 'multiple-episodes':
        other = episode.with_name('franka365-dev-other');other.mkdir()
        for name in free_view.SOURCES:(other/name).write_text('{}')
    if bad == 'unknown-scene':base = 'free-view/v0001/scene-3'
    if bad == 'unknown-version':base = 'free-view/v0002/scene-2'
    if bad == 'not-agent':cell['dev_mode'] = 'one_call'
    with pytest.raises(FileNotFoundError):dev_agent_view.artifact(cell, base+'/scene.json')
    assert calls == []


@pytest.mark.parametrize('linked', ['version', 'seed', 'episode', 'source', 'receipt', 'cache', 'bundle-file'])
def test_scene_route_refuses_symlinks_and_escapes(tmp_path, calls, linked):
    cell, episode, base = make_scene(tmp_path)
    if linked in ('cache', 'bundle-file'):
        outside = tmp_path/'outside';outside.mkdir();(outside/'scene.json').write_text('{}')
        if linked == 'cache':(episode/free_view.FOLDER).symlink_to(outside)
        else:
            (episode/free_view.FOLDER).mkdir()
            (episode/free_view.FOLDER/'scene.json').symlink_to(outside/'scene.json')
    else:
        target = {'version': episode.parent.parent, 'seed': episode.parent, 'episode': episode,
                  'source': episode/'scene.xml', 'receipt': episode.parent.parent.with_suffix('.json')}[linked]
        outside = tmp_path/'outside';target.rename(outside);target.symlink_to(outside)
    with pytest.raises(FileNotFoundError):dev_agent_view.artifact(cell, base+'/scene.json')
    assert calls == []


def test_files_stay_outside_everything_dev_can_read(tmp_path, calls):
    cell, episode = make_cell(tmp_path)
    path, _ = dev_agent_view.artifact(cell, f'free-view/{EID}/scene.json')
    agent = Path(cell['artifact_dir'])/'agent'
    assert path.is_relative_to(agent/'private/executions')
    # Dev's workspace and the public copies mirrored into it get nothing.
    assert list((agent/'ws').rglob('*')) == [] and list((agent/'private/public').rglob('*')) == []
    # The public-copy route does not know these names, so they cannot be read as Dev evidence either.
    for name in ('scene.json', 'geom.bin.gz', 'poses.bin.gz'):
        assert not dev_agent_view._public_name(f'free-view/{EID}/{name}')
        assert not dev_agent_view._public_name(f'executions/{EID}/{free_view.FOLDER}/{name}')


@pytest.mark.parametrize('name', [
    'free-view/e000003/geom.bin', 'free-view/e000003/native-physics.jsonl', 'free-view/e000003/scene.xml', 'free-view/e000003/../scene.json',
    'free-view/../e000003/scene.json', 'free-view/e000003/sub/scene.json', 'free-view/x/scene.json', 'free-view/e000003/', 'free-view/e000003/scene.json/x'])
def test_only_the_three_files_have_names(tmp_path, calls, name):
    cell, _ = make_cell(tmp_path)
    with pytest.raises(FileNotFoundError):dev_agent_view.artifact(cell, name)
    assert calls == []


def test_unfinished_or_unknown_attempt_is_not_built(tmp_path, calls):
    cell, _ = make_cell(tmp_path, video=False)
    with pytest.raises(FileNotFoundError):dev_agent_view.artifact(cell, f'free-view/{EID}/scene.json')
    with pytest.raises(FileNotFoundError):dev_agent_view.artifact(cell, 'free-view/e000099/scene.json')
    with pytest.raises(FileNotFoundError):dev_agent_view.artifact(dict(cell, dev_mode='one_call'), f'free-view/{EID}/scene.json')
    assert calls == []


def test_missing_log_says_which_file(tmp_path, calls):
    cell, _ = make_cell(tmp_path, sources=('scene.xml', 'reset_receipt.json', 'rpc-receipts.jsonl'))
    with pytest.raises(FileNotFoundError, match='native-physics.jsonl'):dev_agent_view.artifact(cell, f'free-view/{EID}/scene.json')
    assert calls == []


@pytest.mark.parametrize('scene', [False, True])
def test_failed_build_is_reported_and_not_repeated_at_once(tmp_path, monkeypatch, scene):
    made = []
    monkeypatch.setattr(free_view, '_export', exporter(made, 'ValueError: mesh file missing'))
    monkeypatch.setattr(free_view, 'MIN_FREE_BYTES', 0)
    cell, episode = make_cell(tmp_path)
    base = f'free-view/{EID}'
    if scene:cell, episode, base = make_scene(tmp_path/'scene')
    for _ in range(3):
        with pytest.raises(FileNotFoundError, match='mesh file missing'):dev_agent_view.artifact(cell, base+'/scene.json')
    assert len(made) == 1 and not (episode/free_view.FOLDER).exists() and not (episode/(free_view.FOLDER+'.tmp')).exists()
    # After the wait a new try is made, and a good build clears the note.
    note = episode/(free_view.FOLDER+'.error.txt')
    old = time.time()-free_view.RETRY_SECONDS-5;os.utime(note, (old, old))
    monkeypatch.setattr(free_view, '_export', exporter(made))
    assert dev_agent_view.artifact(cell, base+'/scene.json')[0].is_file()
    assert len(made) == 2 and not note.exists()


@pytest.mark.parametrize('scene', [False, True])
def test_low_disk_refuses_to_build(tmp_path, monkeypatch, scene):
    made = []
    monkeypatch.setattr(free_view, '_export', exporter(made))
    monkeypatch.setattr(free_view, 'MIN_FREE_BYTES', 10**18)
    cell, _ = make_cell(tmp_path)
    base = f'free-view/{EID}'
    if scene:cell, _, base = make_scene(tmp_path/'scene')
    with pytest.raises(FileNotFoundError, match='free disk'):dev_agent_view.artifact(cell, base+'/scene.json')
    assert made == []


def test_a_linked_folder_is_refused(tmp_path, calls):
    cell, episode = make_cell(tmp_path)
    elsewhere = tmp_path/'elsewhere';elsewhere.mkdir();(elsewhere/'scene.json').write_text('{}')
    (episode/free_view.FOLDER).symlink_to(elsewhere)
    with pytest.raises(FileNotFoundError):dev_agent_view.artifact(cell, f'free-view/{EID}/scene.json')


def test_run_page_and_viewer_use_the_route():
    ui = Path(free_view.__file__).with_name('ui')
    assert '/agent/files/free-view/${bundle}' in (ui/'live.js').read_text()
    page = (ui/'free_view.html').read_text()
    assert "get('geom.bin.gz'" in page and "'poses.bin.gz'" in page and "'geom.sha256'" in page
    import re
    # The route check in load(): found by its own text, since other `if (!/…/` checks exist in the page (11-23).
    allowed = re.compile(re.search(r"const BASE_RE = /(\^.*?)/;", page).group(1).replace('\\/', '/'))
    cell = '/api/dev-v2/experiments/devexp-'+'a'*24+'/cells/'+'b'*64+'/agent/files/free-view/'
    for route in ('e000003', 'live', 'v0001/scene-2', 'v0001/scene-3'):assert allowed.fullmatch(cell+route)
    for route in ('v0001/scene-1', 'v0001/scene-02', 'v0001/scene-2/..', 'v001/scene-2', '../e000003'):assert not allowed.fullmatch(cell+route)
    assert '/agent/files/free-view/live' in (ui/'live.js').read_text() and "'/poses-' + frames + '.bin'" in page
    assert 'method:' not in page and 'XMLHttpRequest' not in page and 'WebSocket' not in page  # GET only


# ---------------------------------------------------------------- live
class Proc:
    def __init__(self):self.code = None
    def poll(self):return self.code


def follower(started):
    """Stands in for free_view_export.py --live: writes what it would write, into `out` only."""
    def start(episode, out):
        started.append((episode, out))
        (out/'scene.json').write_text('{"moving_bodies":["a","b"]}')
        (out/'geom.bin.gz').write_bytes(gzip.compress(b'G'*100))
        (out/'poses.bin').write_bytes(bytes(range(3*2*28)))
        (out/'status.json').write_text('{"frames":3}')
        return Proc()
    return start


@pytest.fixture
def running(tmp_path, monkeypatch):
    monkeypatch.setattr(free_view, 'LIVE_ROOT', tmp_path/'cache')
    monkeypatch.setattr(free_view, 'MIN_FREE_BYTES', 0)
    monkeypatch.setattr(free_view, '_FOLLOWERS', {})
    started = []
    monkeypatch.setattr(free_view, '_start_follower', follower(started))
    cell, episode = make_cell(tmp_path, video=False)
    return dict(cell, key='k'*64, state='running', active_episode=str(episode)), episode, started


def test_live_starts_one_follower_and_serves_new_frames_only(tmp_path, running):
    cell, episode, started = running
    path, kind = dev_agent_view.artifact(cell, 'free-view/live/scene.json')
    assert kind == 'application/json' and path.read_text() == '{"moving_bodies":["a","b"]}'
    assert dev_agent_view.artifact(cell, 'free-view/live/status.json')[0].read_text() == '{"frames":3}'
    assert dev_agent_view.artifact(cell, 'free-view/live/poses-0.bin')[0] == bytes(range(168))
    assert dev_agent_view.artifact(cell, 'free-view/live/poses-2.bin')[0] == bytes(range(112, 168))
    assert dev_agent_view.artifact(cell, 'free-view/live/poses-3.bin')[0] == b''
    assert len(started) == 1 and started[0][0] == episode
    # The live files sit in the cache, not in the run store, and are marked as watched.
    out = started[0][1]
    assert out.is_relative_to(tmp_path/'cache') and not out.is_relative_to(tmp_path/'cell') and (out/'wanted').is_file()
    assert list((tmp_path/'cell/agent/ws').rglob('*')) == []
    assert not dev_agent_view._public_name('free-view/live/scene.json')


def test_live_needs_a_running_attempt(tmp_path, running):
    cell, episode, started = running
    for other in (dict(cell, state='completed'), dict(cell, state='stopped'), dict(cell, active_episode=str(tmp_path))):
        with pytest.raises(FileNotFoundError):dev_agent_view.artifact(other, 'free-view/live/scene.json')
    (episode/'native_result.json').write_text('{}')  # ended, nothing left running for it
    with pytest.raises(FileNotFoundError, match='ended'):dev_agent_view.artifact(cell, 'free-view/live/scene.json')
    assert started == []


@pytest.mark.parametrize('name', ['free-view/live/poses.bin', 'free-view/live/poses-x.bin', 'free-view/live/wanted', 'free-view/live/../scene.json',
                                  'free-view/live/geom.bin', 'free-view/live/scene.json/x', 'free-view/live/poses-12345678.bin'])
def test_live_has_only_its_own_names(running, name):
    cell, _, started = running
    with pytest.raises(FileNotFoundError):dev_agent_view.artifact(cell, name)
    assert started == []


def test_live_followers_are_capped(tmp_path, running, monkeypatch):
    cell, _, started = running
    monkeypatch.setattr(free_view, '_FOLLOWERS', {tmp_path/str(i): Proc() for i in range(free_view.MAX_FOLLOWERS)})
    with pytest.raises(FileNotFoundError, match='busy'):dev_agent_view.artifact(cell, 'free-view/live/scene.json')
    assert started == []


# ---------------------------------------------------------------- 11-12 user reports
def test_live_3d_button_is_offered_on_every_camera_view():
    """Other camera views poll .../live?view=<name>; the live 3D button must match those too, not only Overview."""
    import re as _re
    js = (Path(__file__).resolve().parents[1] / 'ui' / 'live.js').read_text(encoding='utf-8')
    body = js[js.index('function liveFreeViewButton'):][:900]
    start = body.index('station.camera_monitor_v2&&/') + len('station.camera_monitor_v2&&/')
    rx = _re.compile(body[start:body.index('/.exec(station.camera_state_url')].replace('\\/', '/'))
    cell = '/api/dev-v2/experiments/devexp-' + 'a' * 24 + '/cells/' + 'b' * 64
    for url in (cell + '/live', cell + '/live?view=side', cell + '/live?view=left_wrist'):
        assert rx.match(url), url


def test_close_stays_above_the_loading_and_waiting_screen():
    """While the page shows LOADING / WAITING / NO 3D VIEW, the Close button must stay clickable."""
    import re as _re
    html = (Path(__file__).resolve().parents[1] / 'ui' / 'free_view.html').read_text(encoding='utf-8')
    z = lambda sel: int(_re.search(_re.escape(sel) + r'\{[^}]*z-index:(\d+)', html)[1])
    assert z('#close') > z('#loading')


def test_live_finds_the_running_try_of_an_agent_run(tmp_path, running):
    """Agent runs do not fill active_episode; the try in progress is the newest one without a public result."""
    cell, episode, started = running
    agent = dict(cell, active_episode=None)
    for name in ('scene.xml', 'reset_receipt.json'):(episode/name).write_text('{}')
    assert dev_agent_view.artifact(agent, 'free-view/live/status.json')[0].read_text() == '{"frames":3}'
    assert started[0][0] == episode
    # Once the try has its public result it is no longer the running one.
    result = tmp_path/'cell/agent/private/public/executions'/EID/'result.json'
    result.parent.mkdir(parents=True);result.write_text('{}')
    with pytest.raises(FileNotFoundError, match='No attempt is running'):dev_agent_view.artifact(agent, 'free-view/live/scene.json')


@pytest.mark.parametrize('prefix', ['openarm365-dev-', 'franka365-dev-', 'another-robot-dev-'])
def test_running_episode_finds_both_embodiments(tmp_path, running, prefix):
    cell, episode, _ = running
    renamed = episode.with_name(prefix + 'test')
    episode.rename(renamed)
    (renamed.parent/'unrelated').mkdir()
    assert free_view.running_episode(dict(cell, active_episode=None)) == renamed


def test_live_waits_until_the_try_has_its_scene(tmp_path, running):
    cell, episode, started = running
    (episode/'scene.xml').unlink()
    with pytest.raises(FileNotFoundError, match='first step'):dev_agent_view.artifact(dict(cell, active_episode=None), 'free-view/live/scene.json')
    assert started == []


def test_live_header_names_the_try_and_phone_tools_clear_the_live_message():
    """User 11-12: live 3D must say which try is running (run page wording "Try N"), and on a phone the tool
    stack must sit above the live message instead of on top of it."""
    html = (Path(__file__).resolve().parents[1] / 'ui' / 'free_view.html').read_text(encoding='utf-8')
    assert "'Try ' + parseInt(sc.source.attempt.slice(1), 10)" in html
    narrow = html[html.index('@media (max-width:720px)'):][:600]
    assert 'body:has(#livemsg:not([hidden])) #tools{bottom:150px}' in narrow


def test_live_view_says_when_the_robot_is_standing_still():
    """User 11-12: live 3D looked frozen while the robot paused between moves; it now says how long ago it last moved."""
    html = (Path(__file__).resolve().parents[1] / 'ui' / 'free_view.html').read_text(encoding='utf-8')
    assert 'lastMoveAt = Date.now(); }' in html  # new frames reset the clock
    assert "'Robot is still · last moved '" in html


# ---------------------------------------------------------------- recorded scene state (FK only, no physics steps)
@pytest.fixture
def motion_recording(tmp_path):
    import mujoco
    from scripts.attentionbench import free_view_export as export

    model = mujoco.MjModel.from_xml_string('''<mujoco><worldbody>
      <body name="mobilebase0_base"><joint name="mobilebase0_joint_mobile_forward" type="slide" axis="1 0 0"/>
        <joint name="mobilebase0_joint_mobile_side" type="slide" axis="0 1 0"/>
        <joint name="mobilebase0_joint_mobile_yaw" axis="0 0 1"/><geom size=".01"/>
        <body name="robot0_arm"><joint name="robot0_arm"/><geom size=".01"/>
          <body name="gripper0_r_hand"><joint name="gripper0_r_finger" type="slide"/>
            <geom size=".01"/><site name="gripper0_r_grip_site"/>
          </body>
        </body>
      </body>
      <body pos="1 2 3" quat=".9238795325 0 0 .3826834324">
        <body name="cabinet_door" pos=".3 0 0"><joint name="door" pos="-.2 .1 0" axis="0 0 1" ref=".2"/>
          <geom name="door_collision" type="box" pos=".2 0 0" size=".2 .02 .3"/>
          <body name="drawer"><joint name="drawer" type="slide" axis="0 1 0"/>
            <geom name="drawer_collision" type="box" size=".1 .1 .1"/>
          </body>
        </body>
      </body>
      <body name="obj_main" pos="9 8 7"><freejoint name="obj_joint0"/><geom size=".02"/></body>
      <body name="distr_main" pos="7 8 9"><freejoint name="distr_joint0"/><geom size=".02"/></body>
    </worldbody></mujoco>''')
    def write(name, value):
        path = tmp_path/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))
    def receipt(seq, op='get_observation', value=None, group='sensors', **extra):
        return dict(request=dict(operation=op, group=group), response=dict(sequence=seq, value=value, **extra))
    def receipts(rows):
        (tmp_path/'rpc-receipts.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in rows))
    write('reset_receipt.json', dict(execution_conditions=dict(joint_names=['arm']), physical_to_native=dict(left='r')))
    write('initial_public_observation.json', dict(sequence=0, perception=dict(provider='oracle', result=dict(detections=[]))))
    write('final_public_observation.json', dict(sequence=4, perception=dict(provider='oracle', result=dict(detections=[]))))
    receipts([receipt(4)])
    (tmp_path/'native-physics.jsonl').write_text((json.dumps(dict(qpos=[0], base_qpos=[0, 0, 0], gripper_qpos=dict(left=[0])))+'\n')*4)
    def world(name, door, drawer):
        # Save the real geometry in a rotated/translated planner frame, as the recorder does.
        import numpy as np
        data = mujoco.MjData(model)
        data.qpos[model.joint('door').qposadr[0]] = door
        data.qpos[model.joint('drawer').qposadr[0]] = drawer
        mujoco.mj_kinematics(model, data)
        transform = np.array([[0, -1, 0, 4], [1, 0, 0, -2], [0, 0, 1, .5], [0, 0, 0, 1]])
        boxes, inventory = [], []
        for geom_name in ['door_collision', 'drawer_collision']:
            g = model.geom(geom_name).id
            key = f'mujoco:{g}:{geom_name}'
            quat = np.zeros(4)
            mujoco.mju_mat2Quat(quat, (transform[:3, :3] @ data.geom_xmat[g].reshape(3, 3)).reshape(-1))
            boxes.append(dict(name=key, center=(transform[:3, :3] @ data.geom_xpos[g] + transform[:3, 3]).tolist(), quat_wxyz=quat.tolist()))
            inventory.append(dict(name=key, geom_id=g, body_name=model.body(int(model.geom_bodyid[g])).name))
        write(name, dict(cuboids=boxes, inventory=inventory, planner_from_world=transform.tolist()))
        return data
    return export, model, tmp_path, write, receipt, receipts, world


def test_oracle_format_restores_open_reset_fixture_and_last_recorded_fixture(motion_recording):
    import numpy as np
    export, model, path, write, receipt, receipts, world = motion_recording
    reset = world('planner/world-0001.json', 1.1, .15)
    final = world('planner/world-0002.json', .4, .05)
    xpos, xquat, info = export.load_motion(model, path)
    for body in ['cabinet_door', 'drawer']:
        b = model.body(body).id
        np.testing.assert_allclose(xpos[0, b], reset.xpos[b], atol=1e-6)
        np.testing.assert_allclose(xquat[0, b], reset.xquat[b], atol=1e-6)
        np.testing.assert_allclose(xpos[-1, b], final.xpos[b], atol=1e-6)
    assert info['fixture_joints']['door'] == [1.1, .4]
    assert info['fixture_joints']['drawer'] == [.15, .05]
    live_pos, live_quat, _ = export.load_motion(model, path, live=True, physics=(path/'native-physics.jsonl').read_text().splitlines())
    np.testing.assert_allclose(live_pos[-1, model.body('drawer').id], reset.xpos[model.body('drawer').id], atol=1e-6)


def test_oracle_format_restores_every_object_reset_pose_before_later_find_objects(motion_recording):
    import numpy as np
    export, model, path, write, receipt, receipts, world = motion_recording
    write('scene-condition.json', dict(state=dict(objects=dict(
        obj_pos=[.05, .01, .02], obj_quat=[0, 0, .6, .8],
        distr_pos=[1, 2, 3], distr_quat=[.6, 0, 0, .8]))))
    receipts([receipt(3, 'find_objects', [dict(name='obj', frame='world', position=[.2, .3, .4])]), receipt(4)])
    xpos, xquat, info = export.load_motion(model, path)
    np.testing.assert_allclose(xpos[0, model.body('obj_main').id], [.05, .01, .02])
    np.testing.assert_allclose(xquat[0, model.body('obj_main').id], [.8, 0, 0, .6])
    np.testing.assert_allclose(xpos[3, model.body('obj_main').id], [.2, .3, .4])
    np.testing.assert_allclose(xpos[:, model.body('distr_main').id], [[1, 2, 3]]*5)
    np.testing.assert_allclose(xquat[:, model.body('distr_main').id], [[.8, .6, 0, 0]]*5)
    assert info['object_reset_pose_source'] == 'scene-condition.json:state.objects'


def test_reset_object_orientation_survives_grasp_and_release(motion_recording):
    import numpy as np
    export, model, path, write, receipt, receipts, world = motion_recording
    write('scene-condition.json', dict(state=dict(objects=dict(obj_pos=[.05, 0, 0], obj_quat=[0, 0, .6, .8]))))
    receipts([receipt(1, 'close', group='left_gripper'), receipt(3, 'open', group='left_gripper', start_sequence=2), receipt(4)])
    xpos, xquat, info = export.load_motion(model, path)
    assert info['holds'][0]['object'] == 'obj'
    np.testing.assert_allclose(xquat[:, model.body('obj_main').id], [[.8, 0, 0, .6]]*5)
    np.testing.assert_allclose(xpos[:, model.body('obj_main').id], [[.05, 0, 0]]*5)


@pytest.mark.parametrize('planner_snapshots', [False, True])
def test_legacy_fixture_observations_and_upright_find_objects_still_work(motion_recording, planner_snapshots):
    import numpy as np
    export, model, path, write, receipt, receipts, world = motion_recording
    def fixtures(value):
        return dict(fixtures=[dict(interaction_parts=[dict(axes=[dict(joint='door', position=value)])])])
    # Direct joint readings override a geometry snapshot if both exist.
    if planner_snapshots:
        world('planner/world-0001.json', .7, 0)
        world('planner/world-0002.json', .8, 0)
    write('initial_public_observation.json', fixtures(1.2))
    write('final_public_observation.json', fixtures(.2))
    receipts([receipt(2, 'find_objects', [dict(name='obj', frame='world', position=[1, 2, 3])]), receipt(4)])
    xpos, xquat, info = export.load_motion(model, path)
    assert info['fixture_joints']['door'] == [1.2, .2]
    b = model.body('cabinet_door').id
    # The midpoint is a linear joint interpolation, including a nonzero model reference.
    np.testing.assert_allclose(xquat[2, b], world('expected.json', .7, 0).xquat[b], atol=1e-6)
    np.testing.assert_allclose(xpos[:, model.body('obj_main').id], [[1, 2, 3]]*5)
    np.testing.assert_allclose(xquat[:, model.body('obj_main').id], [[1, 0, 0, 0]]*5)


def test_geometry_fingerprint_is_the_unpacked_geometry(tmp_path):
    """11-29: geom.sha256 hashes geom.bin unpacked (gzip headers differ between builds of the same geometry)."""
    import gzip, hashlib, time
    from benchmarks.attention_harness import free_view
    for i, folder in enumerate((tmp_path/'a', tmp_path/'b')):
        folder.mkdir()
        with gzip.GzipFile(folder/'geom.bin.gz', 'wb', mtime=1000+i) as handle:handle.write(b'G'*5000)
        assert free_view.geom_hash(folder).read_text() == hashlib.sha256(b'G'*5000).hexdigest()
    assert (tmp_path/'a'/'geom.bin.gz').read_bytes() != (tmp_path/'b'/'geom.bin.gz').read_bytes()
    assert (tmp_path/'a'/'geom.sha256').read_text() == (tmp_path/'b'/'geom.sha256').read_text()
