"""Digest-bound scene artifacts, generated only in the configured simulation Python."""
import hashlib
import json
from pathlib import Path
import subprocess


def read_scene(ref, *, task_env=None, base_seed=None, scene_index=None):
    if not isinstance(ref, dict) or set(ref) != {'uri', 'sha256'}:
        raise ValueError('Franka scene_ref requires uri and sha256')
    path = Path(ref['uri'])
    if not path.is_absolute() or not path.is_file():
        raise ValueError('Franka scene file must be absolute and present')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != ref['sha256']:
        raise ValueError('Franka scene digest drift')
    scene = json.loads(raw)
    if (scene.get('robots') != 'PandaOmron' or scene.get('split') != 'pretrain'
            or not isinstance(scene.get('instruction'), str) or not scene['instruction'].strip()
            or not isinstance(scene.get('model_xml'), str) or not scene['model_xml']
            or not isinstance(scene.get('initial_state'), list) or not scene['initial_state']
            or not isinstance(scene.get('ep_meta'), dict)):
        raise ValueError('Franka scene record incomplete')
    import math
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in scene['initial_state']):
        raise ValueError('Franka scene state must be finite')
    for key, expected in (('task_env_name', task_env), ('base_seed', base_seed), ('index', scene_index)):
        if expected is not None and (scene.get(key) != expected or type(scene[key]) is not type(expected)):
            raise ValueError('Franka scene identity mismatch: ' + key)
    return scene


def generate(directory, task_env, base_seed, source_root):
    from benchmarks.attention_harness.workspace_paths import get
    directory = Path(directory).resolve() / 'scenes'
    directory.mkdir(parents=True, exist_ok=True)
    result = directory / 'sampling.json'
    with (directory / 'sampling.log').open('ab') as log:
        subprocess.run([str(get('sim.python')), '-B', '-m', __name__,
                        str(directory), task_env, str(base_seed), str(source_root)],
                       cwd=Path(__file__).resolve().parents[3], stdout=log, stderr=log, check=True, timeout=1800)
    value = json.loads(result.read_bytes())
    if len(value['scenes']) != 3:
        raise ValueError('Franka attempt requires three scene artifacts')
    for i, ref in enumerate(value['scenes']):
        if Path(ref['uri']).resolve().parent != directory:
            raise ValueError('Franka scene must be under experiment directory')
        read_scene(ref, task_env=task_env, base_seed=base_seed, scene_index=i)
    return value


def main():
    import sys
    from .scenes import sample_scenes, attempt_scenes
    from .planner import deployment
    directory, task_env, seed, source_root = sys.argv[1:]
    directory = Path(directory)
    refs = []
    # Keep all three official pretrain draws, with no screening or redraws.
    for scene in attempt_scenes(sample_scenes(task_env, 3, int(seed))):
        path = directory / ('scene-%d.json' % scene['index'])
        raw = (json.dumps(scene, sort_keys=True, allow_nan=False) + '\n').encode()
        if path.exists():
            if path.read_bytes() != raw:
                raise ValueError('Franka immutable scene conflict')
        else:
            with path.open('xb') as stream:
                stream.write(raw)
            path.chmod(0o444)
        refs.append(dict(uri=str(path.resolve()), sha256=hashlib.sha256(raw).hexdigest()))
    value = dict(scenes=refs, planner=deployment(source_root))
    (directory / 'sampling.json').write_text(json.dumps(value, sort_keys=True) + '\n')

if __name__ == '__main__':
    main()
