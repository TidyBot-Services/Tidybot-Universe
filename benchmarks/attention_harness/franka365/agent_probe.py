"""Read-only reset-scene probes; planning probes are not exposed for Franka."""


SUPPORTED_PROBES = ('observe', 'segment_camera_3d')  # dev_agent_tools.FRANKA_PROBES lists the same in Dev's CLI.


def validate(op, payload, *, config=None):
    if op not in SUPPORTED_PROBES:
        raise ValueError('unsupported_probe')
    if not isinstance(payload, dict):
        raise ValueError('probe payload must be a mapping')
    if op == 'observe':
        if payload:
            raise ValueError('observe takes no arguments')
    else:
        from .oracle_perception import camera_name
        if set(payload) - {'text_prompt', 'camera_id'} or not isinstance(payload.get('text_prompt'), str):
            raise ValueError('text_prompt_required')
        if len(payload['text_prompt']) > 4096:
            raise ValueError('invalid_text_prompt')
        camera_name(payload.get('camera_id'))


def probe(env, executor, observe, *, op, payload, vision=False):
    from openarm365_dev_v2.agent_probe import state_fingerprint
    validate(op, payload)
    if executor.sequence != 0 or executor.physics_steps != 0:
        raise ValueError('probe_owner_must_be_reset')
    before = state_fingerprint(env, executor)
    try:
        if op == 'segment_camera_3d':
            from openarm365_dev_v2.worker import perception_call
            return dict(embodiment='franka', state_basis='reset_scene', physics_steps=0,
                        perception=perception_call(executor.perception, op, kwargs=payload))
        value = observe()
        from ..dev_agent_vision import camera_images
        return dict(embodiment='franka', state_basis='reset_scene', physics_steps=0,
                    observation=value['robot'], instruction=value['instruction'], instruction_source='scene',
                    **(camera_images(env,franka=True) if vision else {}),
                    **({'perception': value['perception']} if 'perception' in value else {}))
    finally:
        if state_fingerprint(env, executor) != before:
            raise RuntimeError('probe_mutated_scene')
