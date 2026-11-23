"""Read-only reset-scene probes; planning probes are not exposed for Franka."""


def validate(op, payload, *, config=None):
    if op != 'observe':
        raise ValueError('unsupported_probe')
    if not isinstance(payload, dict) or payload:
        raise ValueError('observe takes no arguments')


def probe(env, executor, observe, *, op, payload):
    from openarm365_dev_v2.agent_probe import state_fingerprint
    validate(op, payload)
    if executor.sequence != 0 or executor.physics_steps != 0:
        raise ValueError('probe_owner_must_be_reset')
    before = state_fingerprint(env, executor)
    try:
        value = observe()
        return dict(embodiment='franka', state_basis='reset_scene', physics_steps=0,
                    observation=value['robot'], instruction=value['instruction'], instruction_source='scene')
    finally:
        if state_fingerprint(env, executor) != before:
            raise RuntimeError('probe_mutated_scene')
