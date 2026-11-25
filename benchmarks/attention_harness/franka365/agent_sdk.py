"""OpenArm event/rejection contract for PandaOmron.

Long motion: arm translation <= 0.30 m per coordinate, rotation <= 0.5 rad;
base translation <= 0.60 m, yaw <= 0.60 rad. Every path stays collision checked.
"""
from types import SimpleNamespace
from .policy_validation import operations


def build_sdk(owner, record_event, *, config=None):
    def method(group, operation):
        def call(*args, **kwargs):
            event = dict(embodiment='franka', source=group, operation=operation, arguments=dict(args=list(args), kwargs=kwargs))
            try:
                value = owner.rpc(group, operation, args, kwargs)
                if group not in ('sensors', 'yolo') and (group, operation) != ('base', 'placements'):
                    from openarm365_dev_v2.perception_boundary import public_action_result
                    value = public_action_result(value)
                rejected = isinstance(value, dict) and value.get('rejected') is True
                event.update(status='rejected' if rejected else 'completed', result=value)
                record_event(event)
                return value
            except Exception as exc:
                event.update(status='failed', error=dict(type=type(exc).__name__, message=str(exc)[:1200]))
                record_event(event)
                raise
        return call
    return SimpleNamespace(**{group: SimpleNamespace(**{op: method(group, op) for op in ops})
                              for group, ops in operations(config).items()})
