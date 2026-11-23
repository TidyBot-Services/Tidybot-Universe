"""Franka worker with the shared durable owner RPC and lifetime protocol."""
from openarm365_dev.owner import NativeOwner
from openarm365_dev_v2.owner import NativeOwnerV2
from .sdk import OPERATIONS


class FrankaOwner(NativeOwnerV2):
    worker_module = 'benchmarks.attention_harness.franka365.worker'
    public_operations = OPERATIONS

    def __init__(self, *args, prespawn=False, **kwargs):
        if prespawn:
            raise ValueError('Franka prespawn is unsupported')
        super().__init__(*args, prespawn=False, **kwargs)

    def rpc(self, group, operation, args=(), kwargs=None, *, request_id=None):
        if group == 'yolo':
            if operation not in self.public_operations['yolo']:
                raise ValueError('Unauthorized public SDK operation')
            return NativeOwner.rpc(self, 'owner', 'yolo_' + operation, args, kwargs, request_id=request_id)
        if group == 'owner':
            allowed = {'observe', 'evaluate', 'stop'}
            if self.agent_mode:
                allowed.add('agent_probe')
            if operation not in allowed:
                raise ValueError('Unauthorized owner operation')
        # Bypass OpenArm-specific aliases; preserve the base ledger/identity checks.
        return NativeOwner.rpc(self, group, operation, args, kwargs, request_id=request_id)
