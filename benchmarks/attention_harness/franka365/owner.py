"""Franka worker with the shared durable owner RPC and lifetime protocol."""
import json

from openarm365_dev.owner import NativeOwner
from openarm365_dev_v2.owner import NativeOwnerV2
from .sdk import OPERATIONS, operations


class FrankaOwner(NativeOwnerV2):
    worker_module = 'benchmarks.attention_harness.franka365.worker'

    @property
    def public_operations(self):
        # 11-25: the run's config decides which switched-on motion tools exist; without it, the frozen table.
        cached = self.__dict__.get('_public_operations')
        if cached is None:
            try:config = json.loads(self.config.read_bytes())
            except (AttributeError, OSError, ValueError, TypeError):config = None
            cached = operations(config) if isinstance(config, dict) else OPERATIONS
            self.__dict__['_public_operations'] = cached
        return cached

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
