"""Switchable Dev capabilities (11-25, owner-approved optimization items 5-9).

Research framing: human attention unlocks (A) and accelerates (B) a run, so every capability that raises the
unaided baseline must be switchable and recorded. Each one is a key of `dev_capabilities` in the run's
selection, manifest and every config (own scene and cross-seed scenes). New Agent v2 runs get the default
(all applicable ON); a selection may switch any of them off. Configs without the key (every run created before
11-25, forks of them) have every capability OFF, so their behaviour and sealed docs stay as they were.
"""
import copy

# name -> (embodiments it applies to, one-line description for the manifest/report)
CAPABILITIES = {
    'motion_probes': (('franka',), 'ik_check and plan_dry_run probes served by the Franka broker (item 5)'),
    'base_placement': (('franka',), 'base_placement probe and SDK call: ranked feasible base poses for a target (item 6)'),
    'motion_primitives': (('franka',), 'arm.move_to / base.navigate_to / gripper.grasp light primitives (item 7)'),
    'python_extras': (('franka', 'openarm'), 'math module, common list/str methods in policies (item 8)'),
    'skill_notes': (('franka',), 'reviewed per-task-family skill notes in Memory (item 9)'),
    'held_base_motion': (('franka',), 'base moves while grasping: a grasped drawer/door handle is attached to the '
                         'gripper for the base clearance check (item 11)'),
    'uncapped_moves': (('franka', 'openarm'), 'no per-call arm/base move_delta size cap; collision, joint, velocity, '
                       'path and budget checks still bound each move (item 13)'),
    'no_curobo': (('franka',), 'default ON since 11-26 (owner): no cuRobo in the motion layer; arm moves use move_to '
                  '(kinematic IK + robosuite joint-position controller, stops on contact) (item 14)'),
    'python_full': (('franka',), 'ordinary Python in policies (owner 11-27): common builtins (isinstance, map, filter, '
                    'set, ...) and import math / numpy / json; still no files, network, eval/exec/getattr, _names or '
                    'classes, and the bubblewrap process sandbox is unchanged (item 15)'),
    'contact_details': (('franka',), 'an arm move stopped by contact returns which robot part touched which scene '
                        'body, the contact force and where the hand stopped, and says when that contact is at the '
                        "move's own target (11-28; default ON for new runs since 11-30)"),
    'contact_force_stop': (('franka',), 'default OFF: a new arm contact stops a move only above 10 N; lighter touches '
                           'are logged and the move continues (11-28)'),
    # 11-30 (owner): after EASY15-terra, Dev and Eval could not see why a run failed or passed.
    'public_success_rule': (('franka',), "task.json success_rule: the simulator's own success check for the task, in "
                            'plain words with its thresholds (e.g. the hand must end >25 cm from the placed food)'),
    'fixture_state': (('franka',), 'observe() and final_observation.json carry fixture_state: the task fixtures\' '
                      'on/off and open/closed state (kettle on, burner on, faucet water on, door/drawer/rack open 0-1)'),
    # 11-30 (owner, paper alignment): "按论文给 Eval 看" and "论文里没提到的就不要了".
    'eval_simulator_result': (('franka',), "each scene's Eval gets the simulator's own pass/fail for that scene "
                              '(simulator_result.json) and writes the diagnostic report around it (paper Sec. III-A)'),
    'paper_stops': (('franka',), 'a run ends only as the paper says: success (3/3), the $35 Dev+Eval token cap, or the '
                    'submission limit; no token caps, no Eval/simulator disagreement, no-progress, idle-turn, '
                    'repeated-rejection or help-policy stops (crashes, quota protection and the person\'s stop remain)'),
    'live_frame_cleanup': (('franka', 'openarm'), 'raw recording frames of finished executions are deleted while the run '
                           'goes, once their video decodes to the recorded count (storage only; Dev/Eval frames stay)'),
    # Experimental (owner 11-25): smaller context, not a new skill; switchable like the others.
    'fresh_session_per_version': (('franka', 'openarm'), 'experimental: a new Dev session after each accepted version, '
                                  'seeded with the brief, notes.md and a harness summary of that version (item 10)'),
}


def applicable(embodiment):
    return tuple(name for name, (where, _) in CAPABILITIES.items() if embodiment in where)


# Capabilities a new run gets OFF unless its selection switches them on. no_curobo was here for the 11-25 A/B
# experiment; the owner made it the default on 11-26 (switch it off per run to get the cuRobo motion layer back).
# 11-28: contact_force_stop loosens the owner's contact-stop safety rule (04-rules: owner in person), so it stays OFF
# until the owner decides. contact_details started OFF so EASY15c kept HARD15's switches; 11-30 (EASY15-terra
# review: 293 bare arm_contact stops) it is ON for new runs.
DEFAULT_OFF = frozenset({'contact_force_stop'})


def default(embodiment):
    return {name: name not in DEFAULT_OFF for name in applicable(embodiment)}


def normalize(value, embodiment):
    """Selection value -> the full block for a new run. None/absent = defaults; {name: bool} overrides."""
    block = default(embodiment)
    if value is None:return block
    if not isinstance(value, dict):raise ValueError('dev_capabilities must be an object of booleans')
    unknown = set(value) - set(CAPABILITIES)
    if unknown:raise ValueError('unknown dev_capabilities: ' + ', '.join(sorted(unknown)))
    for name, on in value.items():
        if type(on) is not bool:raise ValueError('dev_capabilities values must be true or false')
        if name not in block:
            if on:raise ValueError(f'dev_capabilities.{name} does not apply to {embodiment}')
            continue
        block[name] = on
    return block


# Capabilities added after runs with a dev_capabilities block already existed: a stored block may lack them
# (that run was created without them, so they are OFF there) and still validates. One name per line.
ADDED_LATER = frozenset({
    'held_base_motion',
    'uncapped_moves',
    'no_curobo',
    'python_full',
    'contact_details',
    'contact_force_stop',
    'public_success_rule',
    'fixture_state',
    'eval_simulator_result',
    'paper_stops',
    'live_frame_cleanup',
})


def validate(block, embodiment):
    """A stored config/manifest block: every applicable name (except ones added later) and nothing else, each a bool."""
    names = set(applicable(embodiment))
    if (not isinstance(block, dict) or not names - ADDED_LATER <= set(block) <= names
            or any(type(v) is not bool for v in block.values())):
        raise ValueError('invalid dev_capabilities block')
    return copy.deepcopy(block)


def enabled(config, name):
    if name not in CAPABILITIES:raise KeyError(name)
    return bool(((config or {}).get('dev_capabilities') or {}).get(name, False))


def embodiment_of(config):
    return 'franka' if (config or {}).get('embodiment') == 'franka' else 'openarm'


def manifest_record(block):
    return dict(switches=copy.deepcopy(block), descriptions={k: CAPABILITIES[k][1] for k in block})
