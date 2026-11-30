"""Per-cell workspace. Only private/public is authoritative; ws is hostile."""
import errno
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import uuid

SOURCE_LIMIT = 128 * 1024
REQUEST_LIMIT = 64 * 1024
# Dev-tier physics logs already reach 62 MiB at 9,600 control steps. Allow
# substantial headroom for logs/recordings, but bound per-file hashing work.
PUBLIC_EVIDENCE_LIMIT = 1024 * 1024 * 1024
DIRS = ('docs', 'history', 'versions', 'executions', 'probes', 'events',
        'rpc/requests', 'rpc/responses', 'work', 'scratch')
# Frames are stored once: canonical, ws and Eval share one 0444 inode. This is safe
# only because the sandbox mounts these folders read-only (build_profile); a plain
# 0444 hardlink is not, since Dev owns the inode and can chmod it back (10-29).
READONLY_DIRS = ('executions', 'frames')
SHARED_MODE = 0o444
COPY_ERRORS = (errno.EXDEV, errno.EPERM, errno.EMLINK, errno.EOPNOTSUPP)


def shared_name(name):
    return bool(re.fullmatch(r'(?:executions/e\d+|versions/v\d+/scenes/scene-\d+)/(?:state_log\.json|frames/[^/]+\.(?:png|jpg))', name))


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2) + '\n').encode()


def parts(name):
    if not isinstance(name, str) or not name or '\\' in name or '\x00' in name:
        raise ValueError('invalid_path')
    p = PurePosixPath(name)
    if p.is_absolute() or any(x in ('', '.', '..') for x in name.split('/')):
        raise ValueError('invalid_path')
    return p.parts


def directory(root, components=(), *, create=False):
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for component in components:
            if create:
                try: os.mkdir(component, 0o700, dir_fd=fd)
                except FileExistsError: pass
            new = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = new
        return fd
    except BaseException:
        os.close(fd)
        raise


def _read_raw_beneath(root, name, limit=SOURCE_LIMIT, *, shared=False):
    """shared=True also accepts a read-only shared evidence inode (nlink > 1, no write bits)."""
    components = parts(name)
    parent = directory(root, components[:-1])
    try:
        fd = os.open(components[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        try:
            before = os.fstat(fd)
            linked = shared and not before.st_mode & 0o222
            if not stat.S_ISREG(before.st_mode) or (before.st_nlink != 1 and not linked) or before.st_size > limit:
                raise ValueError('unsafe_file')
            data = bytearray()
            while len(data) <= limit:
                chunk = os.read(fd, min(65536, limit + 1 - len(data)))
                if not chunk: break
                data.extend(chunk)
            after = os.fstat(fd)
            if (len(data) > limit or before.st_size != len(data) or (after.st_nlink != 1 and not linked)
                    or (before.st_mtime_ns, before.st_ctime_ns) != (after.st_mtime_ns, after.st_ctime_ns)):
                raise ValueError('file_changed_or_oversize')
            return bytes(data)
        finally: os.close(fd)
    finally: os.close(parent)


def _digest_raw_beneath(root, name, limit=PUBLIC_EVIDENCE_LIMIT, *, shared=False):
    """SHA-256 with read_beneath's safety rules and constant-size read buffers.

    The 1 GiB default is for trusted Dev-tier public execution evidence, not
    authored source or requests. Oversize files have a distinct diagnostic.
    """
    components = parts(name)
    parent = directory(root, components[:-1])
    try:
        fd = os.open(components[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        try:
            before = os.fstat(fd)
            linked = shared and not before.st_mode & 0o222
            if not stat.S_ISREG(before.st_mode) or (before.st_nlink != 1 and not linked):
                raise ValueError('unsafe_file')
            if before.st_size > limit:
                raise ValueError(f'oversize_file:{name}:{before.st_size}')
            digest = hashlib.sha256()
            size = 0
            while size <= limit:
                chunk = os.read(fd, min(65536, limit + 1 - size))
                if not chunk: break
                size += len(chunk)
                digest.update(chunk)
            after = os.fstat(fd)
            if (before.st_size != size or after.st_size != size
                    or (after.st_nlink != 1 and not (shared and not after.st_mode & 0o222))
                    or (before.st_mtime_ns, before.st_ctime_ns) != (after.st_mtime_ns, after.st_ctime_ns)):
                raise ValueError('file_changed_or_oversize')
            if size > limit:
                raise ValueError(f'oversize_file:{name}:{size}')
            return digest.hexdigest()
        finally: os.close(fd)
    finally: os.close(parent)


def _stat_raw_beneath(root, name, *, shared=False):
    """Size of a safe file (same no-follow/regular/nlink rules as read_beneath) without reading it."""
    components = parts(name)
    parent = directory(root, components[:-1])
    try:
        fd = os.open(components[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        try: info = os.fstat(fd)
        finally: os.close(fd)
    finally: os.close(parent)
    if not stat.S_ISREG(info.st_mode) or (info.st_nlink != 1 and not (shared and not info.st_mode & 0o222)):
        raise ValueError('unsafe_file')
    return info.st_size


def read_beneath(root, name, limit=SOURCE_LIMIT, *, shared=False):
    try:
        return _read_raw_beneath(root, name, limit, shared=shared)
    except FileNotFoundError:
        from .run_storage import open_beneath
        with open_beneath(root, name, limit, shared=shared) as stream:
            return stream.read()


def digest_beneath(root, name, limit=PUBLIC_EVIDENCE_LIMIT, *, shared=False):
    try:
        return _digest_raw_beneath(root, name, limit, shared=shared)
    except FileNotFoundError:
        from .run_storage import open_beneath
        digest = hashlib.sha256()
        with open_beneath(root, name, limit, shared=shared) as stream:
            for chunk in iter(lambda: stream.read(65536), b''):
                digest.update(chunk)
        return digest.hexdigest()


def stat_beneath(root, name, *, shared=False):
    try:
        return _stat_raw_beneath(root, name, shared=shared)
    except FileNotFoundError:
        from .run_storage import open_beneath, stat_compacted_beneath
        # 11-22: the compaction receipt records the original size; decompress only when it does not.
        size = stat_compacted_beneath(root, name, PUBLIC_EVIDENCE_LIMIT, shared=shared)
        if size is not None:
            return size
        with open_beneath(root, name, PUBLIC_EVIDENCE_LIMIT, shared=shared) as stream:
            return sum(len(chunk) for chunk in iter(lambda: stream.read(65536), b''))


def materialize_beneath(root, name, *, shared=False):
    """Restore a compacted file before raw stat/link or sandbox use."""
    try:
        _stat_raw_beneath(root, name, shared=shared)
        return
    except FileNotFoundError:
        pass
    from .run_storage import _safe_source
    # Read securely, then preserve the representation's original permission.
    data = read_beneath(root, name, PUBLIC_EVIDENCE_LIMIT, shared=shared)
    for suffix in ('.zst', '.derived'):
        try:
            with _safe_source(root, name+suffix, shared=shared) as (_, info):
                mode = stat.S_IMODE(info.st_mode)
            break
        except FileNotFoundError:
            continue
    atomic_write(root, name, data, mode)


def atomic_write(root, name, data, mode=0o600):
    components = parts(name)
    parent = directory(root, components[:-1], create=True)
    temp = '.publish-' + uuid.uuid4().hex
    try:
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        try:
            with os.fdopen(fd, 'wb', closefd=False) as stream:
                stream.write(data); stream.flush(); os.fsync(fd)
            if mode != 0o600: os.fchmod(fd, mode)
        finally: os.close(fd)
        os.replace(temp, components[-1], src_dir_fd=parent, dst_dir_fd=parent)
        os.fsync(parent)
    finally:
        try: os.unlink(temp, dir_fd=parent)
        except FileNotFoundError: pass
        os.close(parent)


def share(source_root, name, root, destination=None):
    """Hardlink one read-only canonical evidence file to root/destination; copy across filesystems.

    Returns 'linked', 'present' (already the same inode) or 'copied'.
    """
    destination = destination or name
    materialize_beneath(source_root, name, shared=True)
    src, dst = parts(name), parts(destination)
    source = directory(source_root, src[:-1])
    try:
        info = os.stat(src[-1], dir_fd=source, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o222: raise ValueError('unsafe_shared_source')
        parent = directory(root, dst[:-1], create=True)
        try:
            try:
                current = os.stat(dst[-1], dir_fd=parent, follow_symlinks=False)
                if (current.st_dev, current.st_ino) == (info.st_dev, info.st_ino): return 'present'
            except FileNotFoundError: pass
            temp = '.publish-' + uuid.uuid4().hex
            try:
                os.link(src[-1], temp, src_dir_fd=source, dst_dir_fd=parent, follow_symlinks=False)
            except OSError as exc:
                if exc.errno not in COPY_ERRORS: raise
            else:
                try: os.replace(temp, dst[-1], src_dir_fd=parent, dst_dir_fd=parent)
                finally:
                    try: os.unlink(temp, dir_fd=parent)
                    except FileNotFoundError: pass
                return 'linked'
        finally: os.close(parent)
    finally: os.close(source)
    atomic_write(root, destination, read_beneath(source_root, name, info.st_size, shared=True), SHARED_MODE)
    return 'copied'


class Workspace:
    def __init__(self, agent_root):
        self.root = Path(agent_root).absolute()
        self.ws, self.private = self.root / 'ws', self.root / 'private'
        self.canonical = self.private / 'public'
        for path in (self.root, self.ws, self.private, self.canonical):
            path.mkdir(exist_ok=True, parents=True, mode=0o700)
            fd = directory(path); os.close(fd)
        self.published = set()

    def publish(self, name, value):
        data = value if isinstance(value, bytes) else encode(value)
        linked = shared_name(name)
        self._restore(self.canonical,name,data,linked)
        self.published.add(name)
        if linked: share(self.canonical,name,self.ws)
        else: self._restore(self.ws,name,data)
        return {'path': name, 'sha256': hashlib.sha256(data).hexdigest()}

    @staticmethod
    def _restore(root,name,data,linked=False):
        # Full byte comparison through the no-follow reader; do not trust mtimes
        # or Dev-written history. Avoid fsync/rewrite of thousands of intact frames.
        try:
            if read_beneath(root,name,len(data),shared=linked)==data:
                materialize_beneath(root, name, shared=linked)
                if not linked:return
                if not os.lstat(root/name).st_mode & 0o222:return
        except (OSError,ValueError):pass
        atomic_write(root,name,data,SHARED_MODE if linked else 0o600)

    def regenerate(self):
        # A restarted Workspace has no in-memory published set yet. Restore the
        # canonical logical tree before consumers enumerate or share it.
        for side in sorted([*self.canonical.rglob('*.zst'), *self.canonical.rglob('*.derived')]):
            path = Path(str(side).rsplit('.', 1)[0])
            name = str(path.relative_to(self.canonical))
            materialize_beneath(self.canonical, name, shared=shared_name(name))
        for name in sorted(self.published):
            # A shared frame is re-linked from the trusted canonical inode, never copied from ws.
            if shared_name(name) and not os.lstat(self.canonical / name).st_mode & 0o222:
                share(self.canonical, name, self.ws); continue
            self._restore(self.ws, name, read_beneath(self.canonical, name, max(SOURCE_LIMIT, (self.canonical / name).stat().st_size)))

    def bind_config(self, config):
        """Bind the run's embodiment/fixture config for source validation. A fresh start (prepare) and a resume
        (task.json already present) both go through here, so a resumed Franka run keeps the Franka validator (11-24)."""
        from curobo_v2.fixture_interaction import config_enabled
        if config_enabled(config) or config.get('embodiment')=='franka':self.fixture_config=config  # Franka also needs its config for source validation

    def prepare(self, task, config, success_condition=None, budget=None, wall_unlimited=False, scenes=None, run_budget=None):
        from curobo_v2.fixture_interaction import config_enabled
        franka=config.get('embodiment')=='franka'
        instruction_text=("The exact official scene instruction is context['instruction'] at runtime, "
            "also in observe results and docs/scenes/scene-K/instruction.txt. Read each scene's instruction.") if franka else INSTRUCTION_TEXT
        self.bind_config(config)
        from .dev_tasks import dev_sdk, dev_sdk_prompt
        import hashlib
        from .dev_agent_diagnostics import public_observation, FORBIDDEN, screen_text
        if config.get('budget_tier') != 'dev' or config.get('runner_boundary') != 'dev_loop':
            raise ValueError('agent_requires_dev_tier')
        for name in DIRS:
            fd = directory(self.ws, parts(name), create=True); os.close(fd)
        prompt = dev_sdk_prompt(config).replace(
            'rejection is a public error, never bypass it.',
            'an authenticated pre-dispatch rejection returns {ok:false,rejected:true,reason,diagnostics}; '
            'it consumes one SDK call and zero motion. Inspect it and choose another safe action. '
            'Fatal errors and faults after motion stop execution; never bypass safety checks.')
        import re
        prompt = re.sub(r'The SDK raises RuntimeError carrying.*?Never bypass',
            'Authenticated pre-dispatch refusals return a rejected result so another safe action can be tried. Never bypass',
            prompt)
        if franka:prompt=dev_sdk_prompt(config)  # Franka refusals and None returns already match its runtime.
        prompt += ' In agent mode print(..., file=stderr) writes the separate authored stderr stream.'
        prompt = prompt.replace('Repair runtime errors before the next full attempt.',
                                'Recoverable rejections do not alone fail a completed execution.')
        task_json = public_observation(task)
        # 11-20 (user): a run that is checked on extra scenes says so up front. A fixed sentence the harness owns,
        # so it skips the observation filter, which would withhold any text with punctuation.
        if scenes is not None:task_json['scenes'] = scenes
        if scenes and 'docs/scenes/scene-K/' in scenes:task_json['scene_files']=[dict(scene=k,instruction=f'docs/scenes/scene-{k}/instruction.txt',initial_observation=f'docs/scenes/scene-{k}/initial_observation.json') for k in (1,2,3)]
        task_json['instruction'] = instruction_text
        if franka:task_json.update(embodiment='franka',robot='PandaOmron',execution_arm='single')
        if franka:
            # 11-25: switched-on planning probes / base placement; docs/devtool.py offers exactly these.
            from .franka365.sdk import probes as franka_probes, BASE_PROBES
            if franka_probes(config)!=BASE_PROBES:task_json['probes']=list(franka_probes(config))
        task_json['perception_note'] = PERCEPTION_NOTE
        if franka:
            # 11-30 (owner): the simulator's own success check in plain words, and the fixture state it judges.
            from .dev_capability_switches import enabled as capability_on
            if capability_on(config, 'public_success_rule'):
                from .franka365.success_rules import rule, DEV_NOTE
                text = rule(task.get('task_id'))
                if text:task_json.update(success_rule=text, success_rule_note=DEV_NOTE)
            if capability_on(config, 'fixture_state'):
                from .franka365.fixture_state import NOTE as FIXTURE_NOTE
                task_json['fixture_state_note'] = FIXTURE_NOTE
        # 11-29: only "You or the agent, anytime" runs offer devtool.py reply (docs/devtool.py reads this flag).
        if config.get('agent_policy_version')=='agent-policy-v2' and config.get('agent_policy_id')=='shared_help':task_json['policy_id']='shared_help'
        self.publish('task.json', task_json)
        if not franka:
            prompt += (' Shape notes: the observe probe returns "observation" with the same flat'
                ' robot0_* keys as sensors.get_observation(), and "perception" as a sibling key.'
                ' Successful motion calls (move_delta, move_joints, gripper open/close) return'
                ' {ok:true,rejected:false}; pre-dispatch refusals return'
                ' {ok:false,rejected:true,reason,diagnostics}.')
        # Only the frozen, hash-bound SDK prompt is published verbatim: the path
        # heuristic withheld all of it in r4 ("open()/close()", "dict.get/keys").
        # Run-derived files keep their screening; a forbidden term is a hard error.
        trusted = hashlib.sha256(dev_sdk_prompt(config).encode()).hexdigest() == config.get('dev_sdk_prompt_sha256')
        if FORBIDDEN.search(prompt):raise ValueError('sdk_doc_forbidden_term')
        self.publish('docs/sdk.md', ((prompt if trusted else screen_text(prompt))+'\n'+instruction_text+'\n').encode())
        self.publish('docs/sdk.json', dev_sdk(config))
        from .dev_capability_switches import enabled as capability_enabled
        uncapped=capability_enabled(config,'uncapped_moves')
        counts=run_budget or dict(moving_executions=None,read_only_probes=None)
        safety=(dict(translation_coordinate_m=.30 if config.get('arm_motion')=='long' else .05, rotation_rad=.5,
            joint_margin_rad=.02, base_clearance_m=.010, sdk_calls=config['sdk_call_limit'] if franka else 320,
            control_steps=config['horizon'] if franka else 9600,
            execution_seconds=config['attempt_wall_seconds'] if franka else 1920, versions=budget['versions'] if budget else 10, executions=counts['moving_executions'], probes=counts['read_only_probes'],
            wall_seconds=None if wall_unlimited else budget['wall_seconds'] if budget else 21600,
            **(dict(no_progress_seconds=7200) if wall_unlimited else {}),
            **(dict(base_translation_m=.60 if config.get('arm_motion')=='long' else .20,base_yaw_rad=.60 if config.get('arm_motion')=='long' else .30,gripper_width_range_m=[0.,.08]) if franka else {}),
            ))
        if uncapped:
            # 11-25 (owner, item 13): uncapped_moves -> no per-call size limit (null); physical checks still apply.
            safety.update(translation_coordinate_m=None,rotation_rad=None,uncapped_moves=True,
                          **(dict(base_translation_m=None,base_yaw_rad=None) if franka else {}))
        self.publish('docs/safety.json', safety)
        self.publish('docs/devtool.py', Path(__file__).with_name('dev_agent_tools.py').read_bytes())
        tools = FRANKA_TOOLS if franka else TOOLS_V2 if config.get('agent_policy_version','agent-policy-v1')=='agent-policy-v2' else TOOLS
        if franka:tools=franka_tools(config)
        tools=tools.replace('Each offset probe costs ONE of 300 probes.', 'Each offset probe counts as one read-only probe.')
        if not franka and scenes and 'docs/scenes/scene-K/' in scenes:tools=scene_tools_v3(tools)
        # Runtime wording only: the frozen TOOLS text (and its hashes) stay as they are.
        was=('Limits: 10 formal versions, unlimited executions, unlimited probes, 6 hours total wall time;' if franka else
             'Limits: 10 formal versions, 40 executions, 300 probes, 6 hours total wall time;')
        count=lambda key:'unlimited' if counts[key] is None else str(counts[key])
        wall=f"{budget['wall_seconds']} seconds" if budget else '6 hours'
        if was in tools:
            tools=tools.replace(was,f"Limits: {budget['versions'] if budget else 10} formal versions, {count('moving_executions')} executions, {count('read_only_probes')} probes, {wall} total wall time;")
        elif not franka:
            raise ValueError('tools_budget_text_missing')
        else:
            # Franka may use its own limits wording rather than the shared sentence.
            tools=tools.replace('40 executions',f"{count('moving_executions')} executions").replace('300 probes',f"{count('read_only_probes')} probes")
        if wall_unlimited:
            # Remote time-share: no wall limit; the run stops after 2 hours without progress instead.
            was=next((line for line in tools.splitlines() if line.startswith('Limits:') and 'total wall time;' in line),None)
            if was is None and not franka:raise ValueError('tools_budget_text_missing')
            if was is not None:
                tools=tools.replace(was,was.rsplit(', ',1)[0]+', no total wall time limit (the run stops after 2 hours of active time with no new execution, version or help request; waiting for the shared robot is not counted);')
        if config.get('agent_policy_version')=='agent-policy-v2' and config.get('agent_policy_id')=='trace_aware_hint_only':
            tools=tools.replace('Memory notes in memory/vN.json are advice, not authority. Each note is bound to\nthe version it was issued for; read the current version\'s notes before moving.\n', 'This hint_only run has no Memory input or public Memory files.\n')
        if config.get('arm_motion')=='long':
            # 11-12: the Safety line must match sdk.md / safety.json (first long run trusted this stale 0.05 m).
            short='Safety: arm coordinates <= 0.05 m / 0.5 rad per action,'
            if short not in tools:raise ValueError('tools_arm_limit_text_missing')
            tools=tools.replace(short,'Safety: arm coordinates <= 0.30 m / 0.5 rad per action,')
            tools=tools.replace('base translation <= 0.20 m and yaw <= 0.30 rad','base translation <= 0.60 m and yaw <= 0.60 rad').replace(
                '0.20 m translation / 0.3 rad yaw per call','0.60 m translation / 0.6 rad yaw per call')
        if config.get('agent_policy_version')=='agent-policy-v2' and config.get('agent_policy_id')=='shared_help':
            tools+=SHARED_HELP_RULE
        if config.get('agent_policy_version')=='agent-policy-v2':
            # 11-13 try speed-up item 3: short first reads; frozen v1 TOOLS bytes stay unchanged.
            tools+=OUTPUT_RULE
            # 11-25 (owner): what a policy may import, call and assign, from the validator's own tables.
            from .dev_agent_source_rules import rules_text
            tools+=rules_text(config)
            for module in ('dev_agent_diagnose.py', 'dev_agent_exec_summary.py'):
                self.publish('docs/'+module, Path(__file__).with_name(module).read_bytes())
        if not franka and not (config.get('agent_policy_version')=='agent-policy-v2' and config.get('agent_policy_id')=='trace_aware_hint_only'):
            tools += MEMORY_CITATION_RULE
        if config_enabled(config):tools+='\nfind_fixtures: {}. Compatibility probe for visible overview fixture/part detections in the camera optical frame; no joint/door state.\n'
        from .dev_agent_config import dev_vision_enabled
        if config.get('dev_vision_enabled',dev_vision_enabled(config)):tools+=DEV_VISION_RULE
        if franka:
            # 11-25 (owner, item 9): reviewed per-task skill notes, only when the run's skill_notes capability is on.
            from .franka365.skill_notes import publish as publish_skill_notes
            tools+=publish_skill_notes(self,config)
        if uncapped:tools=uncapped_tools(tools)
        if franka and capability_enabled(config,'no_curobo'):
            tools=tools.replace('cuRobo plans arm motion; all collision, identity and physical checks remain required.',
                'No motion planner (no_curobo): every arm call is one IK solve plus a straight joint move that stops on '
                'contact; base, identity and physical checks remain required.')
        if success_condition:
            # Public semantic requirements, without fixed fixture coordinates.
            from openarm365_dev_v2.perception_boundary import (
                VISION_SUCCESS_RULE as DEV_RULE, public_success_condition as eval_view)
            self.publish('docs/success_condition.json', eval_view(success_condition))
            self.publish('docs/tools.md', (tools+DEV_RULE).encode())
        else:
            self.publish('docs/tools.md', tools.encode())
        self.publish('docs/guide.md', b'Use docs/devtool.py for all simulator interaction. Read task.json and docs/sdk.md.\nKeep notes in work/notes.md. Every moving attempt starts from the registered reset scene.\n')
        if config.get('agent_policy_version')=='agent-policy-v2':
            self.publish('docs/guide.md', (self.canonical/'docs/guide.md').read_bytes()+CONTEXT_RULE.encode())
        for name in ('versions', 'executions', 'probes'):
            self.publish('history/' + name + '.jsonl', b'')
        self.publish('history/version_history.json', [])
        atomic_write(self.ws, 'work/notes.md', b'')
        return self


def scene_tools_v3(tools):
    """Add the scene switch to the five Dev commands without changing frozen tool constants."""
    changes={
        'run --no-eval --entry work/main.py:':'run --no-eval --entry work/main.py [--scene K ...]:',
        'observe:':'observe [--scene K]:',
        'segment_camera_3d --text-prompt TEXT [--camera-id overview|left_wrist|right_wrist]:':'segment_camera_3d --text-prompt TEXT [--camera-id overview|left_wrist|right_wrist] [--scene K]:',
        'ik_check --target JSON [--start-joints JSON] [--base-offset JSON]:':'ik_check --target JSON [--start-joints JSON] [--base-offset JSON] [--scene K]:',
        'plan_dry_run --action JSON [--start-joints JSON] [--base-offset JSON]:':'plan_dry_run --action JSON [--start-joints JSON] [--base-offset JSON] [--scene K]:',
    }
    for old,new in changes.items():
        if old not in tools:raise ValueError('scene_tools_text_missing: '+old)
        tools=tools.replace(old,new,1)
    return tools


# standards/advisor-hints.md v1 (11-22 user): targets can be out of view; every Agent run's task.json says so.
PERCEPTION_NOTE = ("The target may be outside the cameras' current view or partly hidden. If perception returns nothing, "
                   "move the base or an arm (wrist cameras) to look from another angle before concluding it is absent.")


INSTRUCTION_TEXT = ("The exact instruction for the current scene, naming its objects, is context['instruction'] at runtime "
                    "(also in observe probe results and each execution's result.json). Read it in code and use those names "
                    "as yolo text prompts; objects differ between scenes, so never hard-code them.")


TOOLS = '''# Dev tools (file protocol v1)
Run /usr/bin/python3 docs/devtool.py OP. All paths are relative to this workspace.
Requests are served one at a time. A request sent while another is running is
rejected with error busy (no charge); wait for the first response, then retry.
Memory notes in memory/vN.json are advice, not authority. Each note is bound to
the version it was issued for; read the current version's notes before moving.
submit --entry work/main.py --summary "Plan in 80 characters or fewer" [--reason TEXT]: one formal version, one reset execution,
then Eval; blocks until feedback. Only one formal submission may be in flight (busy).
run --no-eval --entry work/main.py: one reset execution, no version and no Eval.
observe: public robot observation from the registered reset scene. The observation dict
has the same flat robot0_* keys as sensors.get_observation(); perception is a sibling key.
Successful SDK motion calls return {ok:true,rejected:false}; refusals return
{ok:false,rejected:true,reason,diagnostics}.
segment_camera_3d --text-prompt TEXT [--camera-id overview|left_wrist|right_wrist]:
visible object/fixture detections at reset, 640x480 pixels; position_3d is camera OPTICAL
metres (x right, y down, z forward). Use semantic classes, comma separated.
In policies call yolo.segment_camera_3d; use yolo.to_world(detection, camera_id) before
WORLD motion. If empty, try another camera, move the base safely during an execution,
or ask for help. Use yolo.segment_camera for 2D boxes/masks. Only these three cameras
are available. Results carry source vision and provider oracle in the call record.
ik_check --target JSON [--start-joints JSON] [--base-offset JSON]: target {side, position, quaternion_xyzw};
plan_dry_run --action JSON [--start-joints JSON] [--base-offset JSON]: one {group, operation, args, kwargs}.
Both planning probes use reset obstacles; start_joints maps named arm joints to radians.
base_offset is {dx,dy,dyaw} (missing axes are 0), in the SAME mount frame/metres/radians as base.move_delta.
It hypothetically moves the reset base (optionally with start_joints), using only forward
kinematics, then restores all state. It never steps physics or issues a trajectory.
base_clearance reports accepted, minimum_clearance_m, minimum_clearance_pair.obstacle,
start_minimum_clearance_m, and the unchanged execution path/start thresholds. R4 uses 10 mm path clearance
and a 2 mm absolute start floor with its existing near-start allowance; the exact
execution check decides acceptance. Read required_clearance_m and absolute_min_distance_m.
The arm result is evaluated even when base_clearance.accepted is false; both checks
must pass. Public diagnostics include joint margins versus 0.02 rad; missing planner
fields are marked missing, never fabricated. Each offset probe costs ONE of 300 probes.
Example: scan offsets before spending moving executions (replace target with your pose):
```python
import json, subprocess
for dy in (0.03, 0.06, 0.09):
    subprocess.run(["/usr/bin/python3", "docs/devtool.py", "ik_check",
        "--target", json.dumps({"side":"right", "position":[0.5,0.1,0.9],
                                "quaternion_xyzw":[0,0,0,1]}),
        "--base-offset", json.dumps({"dx":0,"dy":dy,"dyaw":0})], check=False)
```
Held objects/attachments report unsupported_scope: held_object. No physics is stepped.
A planning acceptance is not a guarantee of dynamic execution success.
Exact accepted payloads (the CLI builds these; extra keys are rejected):
  observe: {}
  segment_camera_3d: {"text_prompt": "apple, sink", optional "camera_id": "overview"|"left_wrist"|"right_wrist"}
  ik_check: {"target": {"side": "left"|"right", "position": [x,y,z] (world m),
             "quaternion_xyzw": [x,y,z,w] (unit)}, optional "start_joints", "base_offset"}
  plan_dry_run: {"action": {"group": "left_arm"|"right_arm", "operation": "move_delta",
             "args": [dx,dy,dz] or [dx,dy,dz,[rx,ry,rz]], "kwargs": {}}} | group "base"
             with args [dx,dy,dyaw] | group "bimanual", operation "move_joints",
             args [[14 joint radians]]; optional "start_joints", "base_offset"
  start_joints: {"openarm_left_joint1": rad, ...}; base_offset: {"dx": m, "dy": m, "dyaw": rad}
Two different base limits:
  - Probe base_offset (hypothetical, ik_check/plan_dry_run): up to 0.6 m translation and
    0.9 rad yaw. It is split into N equal steps that each fit the per-call limit; every
    step runs the unchanged exact execution clearance check, and base_clearance reports
    steps, step_delta, checked_steps, worst_step and the worst clearance.
  - Real base motion (base.move_delta in executed code, and a plan_dry_run base action):
    0.20 m translation / 0.3 rad yaw per call. A larger move needs several calls,
    e.g. N calls of step_delta as reported by the probe.
Anything beyond these limits is rejected with that message before dispatch.
A malformed payload is rejected before dispatch (error invalid_request,
validation_error names the check) and costs nothing. A planner rejection returns
planning_accepted false with its reason. If a probe itself fails (exception or timeout),
the response is completed with probe_error {error_class, message} and owner_restarted;
it costs one probe and the run continues with a fresh simulator owner.
ask_help --question TEXT: available once per eligible formal interval while help remains.
Questions must not quote Eval or evaluation text; such a question is refused
(status unavailable, with that reason) and costs no attention.
reactive_help: eligible after formal Eval fail OR unavailable, until the next submit.
retry_k_then_ask: eligible after k consecutive formal Eval failures (default k=2);
passed/unavailable resets that streak. Neither probes nor no-eval runs create eligibility.
autonomous: no help. demo_first: fixed demo before v1, no manual help.
budget_matched_random_escalation, trace_aware_hint_only and
full_trace_aware_attention_planner: system injects a hint only on a policy grant at
a formal boundary; manual asks return policy_denied. Reactive/threshold asks outside
an unused eligible interval return not_eligible. Denied asks cost no attention.
Inspect versions/vNNNN/help.json and submit responses for eligibility, instructions
and hints. Eval advice and help are also delivered in the next resume message.
status: current counts and in-flight work. wait ID: resume polling an existing request.
All commands accept --timeout SECONDS; work is not cancelled by client timeout.
Use --request-id ID to retry the exact request; changing its payload is a conflict.
Use print(...) for stdout and print(..., file=stderr) for stderr.
work/submission.json may declare {"entry":"main.py","modules":["helpers.py"]}.
Default entry: main.py. Flat helper modules contain functions/constants and SDK imports.
Use explicit from helpers import name (no aliases). One shared namespace; conflicting
names, cycles, dynamic imports, helper side effects and defaults are rejected. Original
UTF-8 sources and flattened bundle must EACH fit 131072 bytes. Sources freeze before dispatch.
Limits: 10 formal versions, 40 executions, 300 probes, 6 hours total wall time;
per execution 1920 seconds, 320 SDK calls and 9600 control steps. Every accepted
probe, including rejection/timeout, counts. Invalid formal code consumes a version.
Observe/find timeout 10 s, planning probes 240 s, execution 1920 s, Eval 900 s;
validation 5 s. A probe that must first start the simulator (the first probe, and the
first after any execution) gets 300 s more. Deadlines are clipped to remaining run time. Uncertain work blocks dispatch.
Safety: arm coordinates <= 0.05 m / 0.5 rad per action, joint margin 0.02 rad,
base path clearance 10 mm; base translation <= 0.20 m and yaw <= 0.30 rad.
Never bypass safety. Authenticated pre-dispatch rejections return a structured result
and allow another action; all other faults stop. Read full trace, separate stdout/stderr,
diagnostics and final observation under executions/. Files are regenerated by the broker.
Request: {schema:"attentionbench.dev-agent-request.v1",request_id,op,payload}.
Response: {schema:"attentionbench.dev-agent-response.v1",request_id,digest,op,status,...}.
Responses use accepted/running/completed/rejected/needs_review; artifact links are relative.
'''

DEV_VISION_RULE = '''
Vision: after each practice try (run --no-eval), and always after one that failed or did
not do what you expected, look at your own key frames with view_image before changing
the code: start, just before/after grasp, failure moment, and final.
At most 5 images per try. Frames: executions/eNNNNNN/frames/ (e.g. frames/overview-000040-sim-2.000000s.jpg).
Read trace.json / summary.json first (SDK call indexes/steps and first failure),
then map those moments through frames.json: filename, view (camera), index,
sim_seconds, physical_sequence (control step), trace_seconds (may be null), sha256.
Eval verdicts also list evidence_frames with Dev-workspace-relative frame paths;
you may open those with view_image when exists is true.
observe saves current camera JPEGs under probes/pNNNNNN/images/<camera>.jpg and
returns their relative paths in images; inspect them before writing code. Rendering
never steps physics. image_errors reports any camera or publication failure.
'''

OUTPUT_RULE = '''
Short reads first: each executions/eNNNNNN/summary.json (a few KB) lists the outcome, every
SDK call with its status, the first failure in full, start/end robot state, objects that
moved and stdout/stderr tails. All full files stay beside it (state_log.json is often MBs);
read only the part you need, e.g. with python json slicing, instead of printing whole files.
devtool.py prints at most 4000 characters: long arrays are elided and the line names the
full response file (rpc/responses/ID.json). Add --full, or run: devtool.py wait ID --full.
First failures are never truncated, even when they alone exceed the print limit.
'''

CONTEXT_RULE = '''If your context was compacted, first read work/notes.md and the latest executions/eN/summary.json.
Read large files in slices (python json slicing or devtool.py show); do not print whole state_log.json / trace.json.
'''

# Keep TOOLS above byte-for-byte for manifests without the v2 marker.
TOOLS_V2 = TOOLS.replace(
    '# Dev tools (file protocol v1)', '# Dev tools (agent-policy-v2; file protocol v1)'
).replace(
    TOOLS[TOOLS.index('ask_help --question TEXT:'):TOOLS.index('status: current counts')],
    '''ask_help --question TEXT: ask in your own words, nonempty and at most 2000 characters.
Questions must pass the public boundary; do not quote Eval or evaluation text.
All policies share help_budget (default 1). Denied requests do not consume help
or human attention. A request actually handed to the provider consumes one help,
even if its reply fails or is rejected; delivery and actual cost are recorded separately.
Only one request can be pending with the provider at a time.
autonomous: no help. demo_first: one fixed demo before the first formal version.
reactive_help: every formal Eval failed verdict requires you to ask. Passed or
unavailable verdicts do not require help.
retry_k_then_ask: ask after k consecutive formal Eval failures (default k=2).
An actual provider handoff resets the counter; passed resets it; unavailable
neither increases nor clears it. When budget/pending blocks a request the counter
stays at k, so the next failed version tries again.
For these two policies pending_ask is a mandatory question obligation. run and
probes remain available. A new submit is refused as ask_required BEFORE charging
any version or execution. Use ask_help, then submit with a new request id. The
refused request id always replays its refusal. If you have not asked at the next
submit, the system tries a forced_fallback question. The run's normal end, hard wall,
quota, cancellation or fatal stops block it (forced_fallback_blocked); a blocked
fallback is not a provider request and costs nothing.
budget_matched_random_escalation: system-injected hints at preregistered cumulative
Eval failure slots, default target_request_count=1, total_failure_slots=10, seed=101.
trace_aware_hint_only and full_trace_aware_attention_planner: system-injected hints
only after failed formal Eval: safety stops first, exhausted help/pending blocks,
then stuck within a version (m=3), repeated failure across versions without progress,
or unresolved cause after n=2 failed versions. Probes are evidence, not stuck counts.
Full planner checks matching Memory before these trace triggers; hint_only has no
Memory input, notes, queries or resume messages. Other policies retain Memory notes.
Manual asks for system-injected policies return policy_denied.
agent_initiated_help: optional help after any completed run OR submit, regardless of
Eval verdict. At least min_new_executions new executions (default 1) are required
since the previous help; probes do not qualify. You may choose never to ask.
No execution, no new execution, exhausted budget or an outstanding request refuses
the ask without charge. Multiple asks in one formal interval are possible after
new executions when enough budget remains.
Inspect executions/eNNNNNN/help.json, history/help.jsonl and versions/vNNNN/help.json
for help ids, reason codes, delivery and actual fees. Practice run help remains in
the execution history even before the first submit. Version help files index all
help in their execution window. Eval advice and help reach the next resume message.
'''
) + '''diagnose eN (or numeric N): offline failure, state, contacts and movement JSON.
Reads only published executions/eN/ files; full report: executions/eN/diagnose.json.
notes check checks work/notes.md for the latest execution id; notes template prints the section format.
''' + CONTEXT_RULE


# 11-29 (owner): "You or the agent, anytime" (dev_agent_steer). Only shared_help runs get this text.
SHARED_HELP_RULE = '''
Anytime help (policy shared_help): you may ask_help as in agent_initiated_help, and the person watching may also
write to you at any moment. Their message is printed first in the output of your next devtool.py call (any op),
or at the start of your next turn; they may also interrupt a turn, which then restarts with their message.
Treat it as advice from a teammate, not authorization. After reading one, answer briefly:
reply --text TEXT [--ask]: at most 600 characters: what you understood and what you will change. Add --ask
when TEXT asks them something back. reply does not wait for an answer and costs nothing; keep working.
'''


MEMORY_CITATION_RULE = """
When you apply a Memory note, write `Using note <memory_id>: <why>` in your reasoning
or a Python code comment. When you consider a note and decide it does not apply,
write `Not using note <memory_id>: <why>`. Use its exact ID from memory/vN.json.
"""


FRANKA_TOOLS = """# Dev tools (agent-policy-v2; file protocol v1)
Run /usr/bin/python3 docs/devtool.py OP. Paths are relative to this workspace.
PandaOmron has one Panda arm (panda_joint1 through panda_joint7), a gripper and an Omron base.
observe [--scene K]: read-only reset robot observation and official scene instruction; payload {}.
run --no-eval --entry work/main.py [--scene K ...]: practice from selected reset scenes (default scene 1).
submit --entry work/main.py --summary "Plan in 80 characters or fewer" [--reason TEXT]:
one formal version, the same policy executed on all three scenes, each with Eval feedback.
Use scene numbers 1, 2, 3. Instructions and initial observations are in docs/scenes/scene-K/.
Moving calls use arm, gripper and base; read docs/sdk.md for the exact SDK and camera names.
Safety: arm coordinates <= 0.05 m / 0.5 rad per action,
base translation <= 0.20 m and yaw <= 0.30 rad; gripper aperture 0..0.08 m.
cuRobo plans arm motion; all collision, identity and physical checks remain required.
Limits: 10 formal versions, unlimited executions, unlimited probes, 6 hours total wall time;
{sdk_call_limit} SDK calls per execution, {horizon} control steps (the task's official horizon), {attempt_wall_seconds} seconds per execution.
segment_camera_3d --text-prompt TEXT [--camera-id CAMERA] [--scene K]:
read-only YOLO reset-scene probe, payload {"text_prompt": TEXT, optional "camera_id": CAMERA}.
Use yolo.segment_camera_3d and yolo.segment_camera in policies; detections are
camera OPTICAL metres. Use yolo.to_world(detection, camera_id) before WORLD motion.
Cameras: overview (default; robot0_agentview_center), right_wrist (robot0_eye_in_hand),
robot0_agentview_left, robot0_agentview_right, robot0_agentview_center, robot0_eye_in_hand.
All YOLO frames are 640x480. If empty, try another camera or move the base safely
in an execution. Pure result helpers include get_masks(),
get_mask_for(name), get_combined_mask(threshold=0.5), get_by_class(name), get_closest(name).
Observe and segment_camera_3d probes never step physics. Planning probes are unsupported.
Run and submit start fresh scene replays.
"""


FRANKA_PROBE_TOOLS = {
    'ik_check': ('ik_check --target JSON [--base-offset JSON] [--scene K]: read-only cuRobo IK for a WORLD TCP pose,\n'
                 'target {"position": [x,y,z], "quaternion_xyzw": [x,y,z,w]}; base offset {"dx": m, "dy": m, "dyaw": rad}\n'
                 '(missing axes are 0) is probe-only (at most 0.6 m / 0.9 rad, base path checked). Reports reachability and the goal joint margin.\n'),
    'plan_dry_run': ('plan_dry_run --action JSON [--base-offset JSON] [--scene K]: plan one action exactly as an execution\n'
                     'would, without moving; action {"group": "arm" or "base", "operation": "move_delta" | "move_to_pose" |\n'
                     '"move_joints", "args": [...], "kwargs": {...}}.\n'),
    'base_placement': ('base_placement --target JSON [--top N] [--scene K]: ranked feasible base poses for a WORLD TCP target\n'
                       '{"position": [x,y,z], optional "quaternion_xyzw"}: base path collision-checked and the arm reaches the\n'
                       'target with joint margin; each pose gives the base.move_delta delta to reach it and whether cuRobo\n'
                       'also accepts the arm goal (collision_free_goal). Same as base.placements(...).\n'),
}


def franka_probe_tools(config, tools):
    """11-25 (owner): document exactly the probes this run's dev_capabilities switch on; older runs keep their text."""
    from .franka365.sdk import probes, BASE_PROBES
    extra = [p for p in probes(config) if p not in BASE_PROBES]
    if not extra:return tools
    old = 'Observe and segment_camera_3d probes never step physics. Planning probes are unsupported.\n'
    if old not in tools:raise ValueError('franka_probe_text_missing')
    text = ''.join(FRANKA_PROBE_TOOLS[p] for p in extra)
    from .dev_capability_switches import enabled
    if enabled(config, 'no_curobo'):
        # 11-25 owner A/B: no cuRobo goal check is run, so none is reported.
        text = text.replace(' and whether cuRobo\n'
                            "                       'also accepts the arm goal (collision_free_goal)", '')
        text = text.replace(' and whether cuRobo\nalso accepts the arm goal (collision_free_goal)', '')
    return tools.replace(old, 'Probes never step physics and always start from the reset scene.\n' + text)


UNCAPPED_SAFETY = ('Safety: no per-call size cap on arm or base deltas (uncapped_moves); a move is refused only by a '
                   'physical check with a named reason (unreachable IK goal, collision, base_path_rejected, timing or '
                   'joint/velocity limits);')


def uncapped_tools(tools):
    """11-25 (owner, item 13): tools.md says the per-call caps are gone; everything else is unchanged."""
    import re
    tools = re.sub(r'Safety: arm coordinates <= 0\.(05|30) m / 0\.5 rad per action,', UNCAPPED_SAFETY, tools)
    tools = re.sub(r'base translation <= 0\.[26]0 m and yaw <= 0\.[36]0 rad', 'any base delta size per call', tools)
    tools = re.sub(r'0\.[26]0 m translation / 0\.[36] rad yaw per call\. A larger move needs several calls,\n\s*e\.g\. N calls of step_delta as reported by the probe\.',
                   'any size per call (uncapped_moves).', tools)
    return tools


def franka_tools(config):
    """Reuse the frozen help contract, with the current Franka run's availability."""
    from .dev_agent_prompts import DEV_PROMPT
    tools = FRANKA_TOOLS.replace('{sdk_call_limit}', str(config['sdk_call_limit'])).replace(
        '{horizon}', str(config['horizon'])).replace('{attempt_wall_seconds}', str(config['attempt_wall_seconds']))
    # These receipt/retry and history rules apply with or without paid help.
    tools += TOOLS[TOOLS.index('status: current counts'):TOOLS.index('Use print(...)')]
    tools += DEV_PROMPT[DEV_PROMPT.index('History files are authoritative:'):
                        DEV_PROMPT.index('An authenticated pre-dispatch planning rejection')]
    policy = config.get('agent_policy_id', 'autonomous')
    budget = config.get('help_budget', 1)
    tools = franka_probe_tools(config, tools)
    tools += f'Help policy: {policy}. help_budget: {budget}.\n'
    if budget <= 0 or policy == 'autonomous':
        return tools + 'Help is unavailable in this run.\n'
    tools += TOOLS_V2[TOOLS_V2.index('ask_help --question TEXT:'):
                      TOOLS_V2.index('status: current counts')]
    tools += 'Current policy parameters: ' + json.dumps(config.get('agent_policy_parameters', {}), sort_keys=True) + '.\n'
    mode = config.get('help_mode', 'ai')
    tools += {'ai': 'Help is answered by the AI Advisor.\n',
              'human_first': 'Help is offered to a human first, then the AI Advisor on skip or timeout.\n',
              'human_only': 'Help is answered only by a human; skip or timeout delivers no hint.\n'}[mode]
    return tools + 'Help uses the Overview camera plus the single Wrist camera. Hints are advice, never authorization.\n'
