"""RoboCasa human demo for the Franka `demo_first` policy.

Under the `demo_first` policy a Franka run gets, before Dev starts, ONE RoboCasa human teleop demo of its task:
demo.mp4 (three camera views side by side), captioned keyframes and demo.json, placed in the Dev workspace under
docs/demo/. Only Dev gets it (Eval's workspace never sees docs/). It is NOT help: no help credit is taken and no help
job is written, so help and attention counts are the same as without it. Other policies and OpenArm are untouched.

The data lives OUTSIDE the release tree (default ~/ab-demo-data/demo_first/<task_id>/, or $ATTENTIONBENCH_DEMO_DATA)
and the manifest records its path and file hashes, so adding a demo never changes the release identity or the locked
resource sources. A task whose demo is missing, or whose text would trip a reserved-word screen, falls back to the
generic demo the policy had before (the run is never ended for it, 11-24 rule).
"""
import hashlib
import json
import os
import re
from pathlib import Path

KIND = 'robocasa_human_demo'
ENV_ROOT = 'ATTENTIONBENCH_DEMO_DATA'
RECORD = 'demo-first.json'
PUBLIC_DIR = 'docs/demo'
BRIEF = ('A human demo of this task, recorded in another kitchen, is in docs/demo/ (read docs/demo/README.md). '
         'Look at the keyframes with view_image if you can see images; demo.json has a caption for every keyframe, '
         'and you may cut more frames from docs/demo/demo.mp4 with ffmpeg. '
         'Use it to learn the approach: step order, where the base stops, approach direction, grasp spot. '
         'Do not copy its positions: your scene is different.')
README = '''# Human demo (another kitchen)

One human teleoperated demo of this task, recorded in a different scene from yours. It shows the approach, not your scene.

- demo.json: the instruction and one caption per keyframe (time in seconds, frame number).
- keyframes/kf_*.jpg: about one frame per second. Each image shows three views side by side: agentview_left, agentview_right, eye_in_hand (wrist). The caption is printed under the image.
- demo.mp4: the same three views as video at 20 fps. Cut more frames with ffmpeg, for example `ffmpeg -i docs/demo/demo.mp4 -vf fps=2 work/demo_%03d.jpg`, then open them with view_image.

Learn the step order, where the base stops, the approach direction and where the gripper grasps. Do not copy positions or joint values: object and robot placement differ in your scene.
'''
PUBLIC_KEYS = ('task_id', 'robocasa_task', 'task_kind', 'robot', 'fps', 'n_frames', 'duration_sec', 'instruction',
               'video', 'video_layout', 'keyframes_fps')


class DemoUnavailable(ValueError):
    """No usable demo for this task; the caller falls back."""


def default_root():
    return Path(os.environ.get(ENV_ROOT) or Path.home() / 'ab-demo-data' / 'demo_first')


def screen(value, where='demo', paths=True):
    """Raise DemoUnavailable if a string or key would be reserved, withheld or redacted at the Dev boundary.
    paths=False is for our own fixed lines, which name docs/ paths on purpose (docs/guide.md does too)."""
    from .dev_help import FORBIDDEN as help_words
    from .dev_loop import FORBIDDEN as loop_words
    from .dev_agent_diagnostics import FORBIDDEN as diagnostic_words, safe_text
    if isinstance(value, dict):
        for k, v in value.items():
            screen(str(k), where + '.key', paths); screen(v, where + '.' + str(k), paths)
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            screen(v, f'{where}[{i}]', paths)
    elif isinstance(value, str):
        if any(rx.search(value) for rx in (help_words, loop_words, diagnostic_words)) or (paths and not safe_text(value)):
            raise DemoUnavailable(f'reserved_text:{where}')
    return value


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def freeze(task_id, root=None):
    """Read one task's demo into a manifest record: public view, source path and per-file hashes."""
    base = (Path(root) if root else default_root()) / task_id
    try:
        meta = json.loads((base / 'demo.json').read_bytes())
    except (OSError, ValueError) as exc:
        raise DemoUnavailable('demo_missing') from exc
    if meta.get('task_id') != task_id:
        raise DemoUnavailable('demo_task_mismatch')
    public = {k: meta[k] for k in PUBLIC_KEYS if k in meta}
    public['keyframes'] = [{k: f[k] for k in ('frame', 't_sec', 'file', 'caption')} for f in meta.get('frames', [])]
    if not public['keyframes']:
        raise DemoUnavailable('demo_no_keyframes')
    screen(public)
    screen(BRIEF, 'brief', False); screen(README, 'readme', False)
    names = [meta.get('video', 'demo.mp4')]
    for f in public['keyframes']:
        if not re.fullmatch(r'keyframes/kf_\d{4}\.jpg', f['file']):
            raise DemoUnavailable('demo_bad_keyframe_name')
        names.append(f['file'])
    try:
        files = {n: _sha((base / n).read_bytes()) for n in names}
    except OSError as exc:
        raise DemoUnavailable('demo_file_missing') from exc
    return dict(provider='demo', kind=KIND, content=BRIEF, public=public, task_id=task_id,
                robocasa_task=meta.get('robocasa_task'), episode_index=meta.get('episode_index'),
                dataset_source=meta.get('source'), source_dir=str(base), files=files,
                demo_json_sha256=_sha((base / 'demo.json').read_bytes()),
                provenance='RoboCasa365 human teleop demo of this task, randomly picked, another kitchen; not help',
                visibility='Dev only')


def check(frozen):
    """Drift check used wherever a frozen demo is re-read: every file must still match its recorded hash."""
    base = Path(frozen['source_dir'])
    try:
        if _sha((base / 'demo.json').read_bytes()) != frozen['demo_json_sha256']:
            raise ValueError('demo drift')
        for name, digest in frozen['files'].items():
            if _sha((base / name).read_bytes()) != digest:
                raise ValueError('demo drift')
    except OSError as exc:
        raise ValueError('demo drift') from exc
    return frozen


def deliver(workspace, frozen):
    """Place the demo in the Dev workspace and write the private record. Takes no help credit and writes no help job."""
    check(frozen)
    base = Path(frozen['source_dir'])
    for name in frozen['files']:
        dest = PUBLIC_DIR + '/' + ('demo.mp4' if name == frozen['public'].get('video', 'demo.mp4') else name)
        workspace.publish(dest, (base / name).read_bytes())
    workspace.publish(PUBLIC_DIR + '/demo.json', frozen['public'])
    workspace.publish(PUBLIC_DIR + '/README.md', README.encode())
    guide = (workspace.canonical / 'docs/guide.md').read_bytes()
    if BRIEF.encode() not in guide:
        workspace.publish('docs/guide.md', guide + (BRIEF + '\n').encode())
    from .dev_agent_workspace import atomic_write, encode
    record = {k: frozen[k] for k in ('task_id', 'robocasa_task', 'episode_index', 'dataset_source', 'source_dir', 'files')}
    record.update(demo_first=True, kind=KIND, counts_as_help=False, counts_as_attention=False)
    atomic_write(workspace.private, RECORD, encode(record))
    return dict(status='delivered', kind=KIND, system_injected=True, delivered=True, help_count=0,
                content=BRIEF, task_id=frozen['task_id'])
