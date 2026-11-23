"""Same event and rejection value contract as the OpenArm Dev SDK."""
from types import SimpleNamespace
from .policy_validation import operations


def build_sdk(owner, record_event, *, config=None):
    def method(group, operation):
        def call(*args, **kwargs):
            event = dict(embodiment='franka', source=group, operation=operation, arguments=dict(args=list(args), kwargs=kwargs))
            try:
                value = owner.rpc(group, operation, args, kwargs)
                if group not in ('sensors', 'yolo'):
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
