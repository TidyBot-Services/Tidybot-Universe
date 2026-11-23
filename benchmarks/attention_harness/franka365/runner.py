"""Franka Dev runner using the same owner, receipts and sandbox protocol."""
import json
from openarm365_dev_v2.runner import OpenArm365DevRunnerV2
from .owner import FrankaOwner
from .agent_sandbox import execute_agent_policy
from .agent_sdk import build_sdk


class FrankaRunnerV2(OpenArm365DevRunnerV2):
    robot = 'PandaOmron'
    execution_arm = 'single'
    episode_prefix = 'franka365-dev-'
    recording_camera = 'robot0_agentview_center'
    recording_origin = 'native_pipe://owned-franka365-v2'

    def __init__(self, *, service_source_root, **kwargs):
        super().__init__(service_source_root=service_source_root, **kwargs)
        self.source_root = service_source_root

    def load_config(self, request):
        # Job B owns the config contract. Missing validation must fail closed.
        from openarm365_dev_v2.dev_config import validate_franka_config
        return validate_franka_config(json.loads(request.config_path.read_bytes()))

    def make_owner(self, **kwargs):
        return FrankaOwner(**kwargs, source_root=self.source_root)

    def policy_runtime(self, agent):
        if not agent:
            raise ValueError('Franka requires agent mode')
        return execute_agent_policy, build_sdk

    def instruction_fields(self, ready):
        return dict(instruction=ready['instruction'], instruction_source=ready.get('instruction_source', 'scene'))

    def result_metadata(self):
        return dict(robot=self.robot, execution_arm=self.execution_arm)

    def finalize_extra_views(self, episode):
        from .extra_views import finalize_extra_views
        return finalize_extra_views(episode)

    def safety_limits(self, config):
        # FrankaExecutor enforces these fixed bounds; this is receipt metadata,
        # not an execution override or a fallback around any physical check.
        from openarm365_dev.base_motion import BASE_TRANSLATION_LIMIT_M, BASE_YAW_LIMIT_RAD
        return dict(arm_delta_per_axis_m=.05, arm_rotation_per_axis_rad=.5,
                    gripper_width_m=[0., .08], base_translation_per_call_m=BASE_TRANSLATION_LIMIT_M,
                    base_yaw_per_call_rad=BASE_YAW_LIMIT_RAD)

    def execute(self, request, prespawned=None):
        if prespawned is not None:
            raise ValueError('Franka prespawn is unsupported')
        return super().execute(request)
