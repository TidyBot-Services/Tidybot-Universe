"""3D replay of a finished attempt, for people only (display only).

Route: cells/<cell>/agent/files/free-view/<eNNNNNN>/<scene.json|geom.bin.gz|poses.bin.gz>
       cells/<cell>/agent/files/free-view/<vNNNN>/scene-<n>/<scene.json|geom.bin.gz|poses.bin.gz>
       cells/<cell>/agent/files/free-view/live/<scene.json|geom.bin.gz|status.json|poses-<from frame>.bin>

The first request for an attempt builds the three files once (a few seconds, one
build at a time) with scripts/attentionbench/free_view_export.py under the sim
Python; later requests read them.  They live beside the attempt's own recording
(agent/private/executions/<e>/<episode>/free_view_v2), which is outside the Dev
workspace and goes away with the run.  Nothing here writes to a simulation, and
there is no route that accepts anything from the browser.

Live (the attempt that is running now): the first request starts one follower process for that attempt
(free_view_export.py --live).  It reads the attempt's logs as they grow and writes into a cache folder outside
the run store (ATTENTIONBENCH_FREE_VIEW_LIVE_DIR).  Every request marks the attempt as watched; the follower stops
a minute after the last request, or shortly after the attempt ends, and removes its folder.  Doors and drawers
stay where they started until the attempt ends (their final position is only known then).
"""
from . import run_storage
from .episode_paths import RECORDING_SOURCES as SOURCES, episode_folders
import gzip, json, os, re, shutil, subprocess, threading, time
from pathlib import Path

NAME = re.compile(r'free-view/(e\d+)/(scene\.json|geom\.bin\.gz|poses\.bin\.gz|geom\.sha256)')
SCENE = re.compile(r'free-view/(v[0-9]{4})/scene-([2-9]|[1-9][0-9]+)/(scene\.json|geom\.bin\.gz|poses\.bin\.gz|geom\.sha256)')
# geom.sha256 (11-29, owner: switching tries in 3D lagged): the SHA-256 of the unpacked geometry. Tries of one scene usually
# share it, so the page reuses the geometry it already has and fetches only the poses (~100 KB instead of ~8 MB).
TYPES = {'scene.json': 'application/json', 'geom.bin.gz': 'application/octet-stream', 'poses.bin.gz': 'application/octet-stream',
         'geom.sha256': 'text/plain; charset=utf-8'}
FOLDER = 'free_view_v3'  # v2: rebuild bundles that predate recorded fixture/object reset poses. v3: bundles that predate scene.json's "overview" camera pose.
EXPORT = Path(__file__).resolve().parents[2]/'scripts/attentionbench/free_view_export.py'
TIMEOUT = 180
RETRY_SECONDS = 600  # A failed build is remembered this long, so a broken attempt is not rebuilt on every click.
MIN_FREE_BYTES = int(os.environ.get('ATTENTIONBENCH_FREE_VIEW_MIN_FREE_GB', '50'))*1024**3
_LOCK = threading.Lock()
LIVE = re.compile(r'free-view/live/(scene\.json|geom\.bin\.gz|status\.json|poses-(\d{1,7})\.bin)')
LIVE_TYPES = {'scene.json': 'application/json', 'status.json': 'application/json', 'geom.bin.gz': 'application/octet-stream'}
LIVE_ROOT = Path(os.environ.get('ATTENTIONBENCH_FREE_VIEW_LIVE_DIR') or Path.home()/'.cache/attentionbench/free-view-live')
LIVE_WAIT = 40       # seconds a first request waits for the follower to write the scene
MAX_FOLLOWERS = 4    # at most this many attempts are followed at once on one host
_FOLLOWERS = {}      # live folder -> Popen


def _sim_python():
    from openarm365_dev_v2.dev_config import SIM_PYTHON
    return str(SIM_PYTHON)


def _export(episode, out):
    """Run the exporter. Returns None, or one line saying what went wrong."""
    try:
        run = subprocess.run([_sim_python(), '-I', str(EXPORT), str(episode), str(out)], capture_output=True, text=True, timeout=TIMEOUT,
                             env={'MUJOCO_GL': 'egl', 'PATH': '/usr/bin:/bin'})
    except subprocess.TimeoutExpired:
        return f'the build took longer than {TIMEOUT} s'
    except OSError as exc:
        return f'the build could not start ({exc.__class__.__name__})'
    if run.returncode == 0 and (out/'scene.json').is_file():return None
    return (run.stderr.strip().splitlines() or ['the build failed'])[-1][:300]


def build(episode, out, export=None):
    """Build the bundle of one execution folder into `out`. Returns `out`; raises FileNotFoundError with the reason."""
    episode, out = Path(episode), Path(out)
    if (out/'scene.json').is_file():return out
    note = out.with_name(out.name+'.error.txt')
    with _LOCK:
        if (out/'scene.json').is_file():return out
        if note.is_file() and not note.is_symlink() and time.time()-note.stat().st_mtime < RETRY_SECONDS:
            raise FileNotFoundError(note.read_text(encoding='utf-8'))
        missing = [n for n in SOURCES if not run_storage.exists(episode/n)]
        if missing:
            raise FileNotFoundError('This attempt cannot be shown in 3D: it has no '+', '.join(missing)+' on this machine.')
        if out.is_symlink() or note.is_symlink():raise FileNotFoundError('3D view unavailable')
        if shutil.disk_usage(episode).free < MIN_FREE_BYTES:
            raise FileNotFoundError(f'3D view not built: the run host has less than {MIN_FREE_BYTES//1024**3} GB of free disk.')
        tmp = out.with_name(out.name+'.tmp')
        shutil.rmtree(tmp, ignore_errors=True);tmp.mkdir(parents=True)
        problem = (export or _export)(episode, tmp)
        if not problem:
            try:
                for name in ('geom.bin', 'poses.bin'):
                    with (tmp/name).open('rb') as source, gzip.open(tmp/(name+'.gz'), 'wb', compresslevel=6) as target:
                        shutil.copyfileobj(source, target, 1024*1024)
                    (tmp/name).unlink()
                geom_hash(tmp)
            except OSError as exc:
                problem = f'the built files could not be packed ({exc.__class__.__name__})'
        if problem:
            shutil.rmtree(tmp, ignore_errors=True)
            message = '3D view could not be built for this submission: '+problem
            note.write_text(message, encoding='utf-8')
            raise FileNotFoundError(message)
        note.unlink(missing_ok=True)
        shutil.rmtree(out, ignore_errors=True)
        tmp.rename(out)
    return out


def geom_hash(out):
    """Write <out>/geom.sha256 once (bundles built before 11-29 have none): hash of geom.bin.gz unpacked."""
    target = out/'geom.sha256'
    if target.is_file() and not target.is_symlink():return target
    source = out/'geom.bin.gz'
    if source.is_symlink() or not source.is_file():raise FileNotFoundError('3D view unavailable')
    import hashlib
    digest = hashlib.sha256()
    with gzip.open(source, 'rb') as handle:
        for block in iter(lambda: handle.read(1024*1024), b''):digest.update(block)
    tmp = out/f'.geom.sha256.{os.getpid()}.{threading.get_ident()}'
    tmp.write_text(digest.hexdigest(), encoding='utf-8');tmp.replace(target)
    return target


def scene_episode(cell, vid, number):
    """Scene 1 is the own execution; extra scenes are stored by their receipt's seed, not scene number."""
    from .dev_agent_ui_projection import scene_record
    from .run_paths import anchored
    record = scene_record(cell, vid[1:])
    try:
        seed = record['runs'][int(number)-2]['seed']
    except (TypeError, KeyError, IndexError, ValueError):
        raise FileNotFoundError('Scene run unavailable') from None
    if type(seed) is not int or seed < 0:raise FileNotFoundError('Scene run unavailable')
    cell_root = anchored(cell['artifact_dir'])
    root = cell_root/'agent/private/cross-seed'/vid/str(seed)
    _inside_cell(cell_root, root)
    episodes = episode_folders(root, require_sources=True)
    if len(episodes) != 1:raise FileNotFoundError('Scene recording unavailable')
    return episodes[0]


def _inside_cell(root, path):
    if not path.resolve().is_relative_to(root.resolve()) or any(p.is_symlink() for p in (path, *path.parents)):
        raise FileNotFoundError('3D view unavailable')


def bundle_file(cell, name):
    """(Path, content type) of one bundle file of a finished attempt of this cell."""
    if name.startswith('free-view/live/'):return live_file(cell, name)
    match = SCENE.fullmatch(name) or NAME.fullmatch(name)
    if not match:raise FileNotFoundError('Not a 3D view file')
    from .dev_agent_ui_projection import episode_path
    from .run_paths import anchored
    if match.re is SCENE:
        episode, filename = scene_episode(cell, match[1], match[2]), match[3]
    else:
        # The own recording must pass the same check as its videos.
        episode, filename = episode_path(cell, match[1], 'advisor_replay.mp4').parent, match[2]
    _inside_cell(anchored(cell['artifact_dir']), episode)
    for source in SOURCES:
        for suffix in ('', '.zst', '.derived'):
            if (episode/(source+suffix)).is_symlink():raise FileNotFoundError('3D view unavailable')
    out = build(episode, episode/FOLDER)
    if filename == 'geom.sha256':geom_hash(out)
    path = out/filename
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(episode.resolve()):
        raise FileNotFoundError('3D view unavailable')
    return path, TYPES[filename]


def _start_follower(episode, out):
    return subprocess.Popen([_sim_python(), '-I', str(EXPORT), '--live', str(episode), str(out)], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                            env={'MUJOCO_GL': 'egl', 'PATH': '/usr/bin:/bin'})


def live_folder(episode, out, start=None, wait=LIVE_WAIT, sleep=time.sleep):
    """Make sure one follower runs for this attempt; mark it watched; wait for its scene. Returns `out`."""
    with _LOCK:
        for folder, proc in list(_FOLLOWERS.items()):
            if proc.poll() is not None:_FOLLOWERS.pop(folder)
        if out not in _FOLLOWERS and not (episode/'native_result.json').is_file():
            if len(_FOLLOWERS) >= MAX_FOLLOWERS:
                raise FileNotFoundError('Live 3D is busy on this host (too many attempts are being watched). Try again later.')
            LIVE_ROOT.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(LIVE_ROOT).free < MIN_FREE_BYTES:
                raise FileNotFoundError(f'Live 3D not started: the run host has less than {MIN_FREE_BYTES//1024**3} GB of free disk.')
            out.mkdir(parents=True, exist_ok=True)
            _FOLLOWERS[out] = (start or _start_follower)(episode, out)
    if out.is_dir() and not out.is_symlink():
        (out/'wanted').touch()
    waited = 0.0
    while not (out/'scene.json').is_file():
        proc = _FOLLOWERS.get(out)
        if waited >= wait or proc is None or proc.poll() is not None:
            raise FileNotFoundError('This attempt has ended.' if (episode/'native_result.json').is_file()
                                    else 'The robot has not taken its first step yet.' if proc is not None and proc.poll() is None
                                    else 'Live 3D could not start for this submission.')
        sleep(0.25);waited += 0.25
    return out


TERMINAL = {'completed', 'failed', 'cancelled', 'needs_review', 'stopped'}


def running_episode(cell):
    """The execution folder of the attempt this cell runs now.  A dev-v2 cell names it (active_episode); an Agent
    cell does not, so it is found the way its live camera finds it (the newest try without a public result)."""
    if cell.get('state') in TERMINAL:raise FileNotFoundError('No attempt is running right now.')
    root = Path(cell['artifact_dir']).resolve()
    if cell.get('active_episode'):
        episode = Path(cell['active_episode']).resolve()
    elif cell.get('dev_mode') == 'agent':
        from .dev_agent_try_story import active_execution
        private = root/'agent/private'
        eid = active_execution(private)
        found = episode_folders(private/'executions'/eid) if eid else []
        if len(found) != 1:raise FileNotFoundError('No attempt is running right now.')
        episode = found[0].resolve()
    else:
        raise FileNotFoundError('No attempt is running right now.')
    if not episode.is_relative_to(root) or not episode.is_dir() or not re.fullmatch(r'e\d+', episode.parent.name):
        raise FileNotFoundError('3D view unavailable')
    if not ((episode/'scene.xml').is_file() and (episode/'reset_receipt.json').is_file()):
        raise FileNotFoundError('The robot has not taken its first step yet.')
    return episode


def live_file(cell, name, start=None):
    """Content and type of one live file of the attempt this cell is running now (display only)."""
    match = LIVE.fullmatch(name)
    if not match:raise FileNotFoundError('Not a 3D view file')
    episode = running_episode(cell)
    out = LIVE_ROOT/cell['key']/f'{episode.parent.name}-{episode.name}'
    live_folder(episode, out, start)
    if match[2] is not None:
        # poses.bin from frame <n> on; the page asks only for frames it does not have yet.
        try:
            data = (out/'poses.bin').read_bytes()
            bodies = len(json.loads((out/'scene.json').read_bytes())['moving_bodies'])
        except (OSError, ValueError, KeyError) as exc:
            raise FileNotFoundError('3D view unavailable') from exc
        return data[int(match[2])*bodies*28:], 'application/octet-stream'
    path = out/match[1]
    if path.is_symlink() or not path.is_file():raise FileNotFoundError('3D view unavailable')
    return path, LIVE_TYPES[match[1]]
