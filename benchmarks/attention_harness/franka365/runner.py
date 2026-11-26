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
        # 11-25: report the limits the executor actually applies for this run's arm_motion (long: 0.30 m arm,
        # 0.60 m / 0.60 rad base); the receipt used to say 0.05 m even for long runs.
        from openarm365_dev.base_motion import base_limits
        from ..dev_capability_switches import enabled
        if enabled(config, 'uncapped_moves'):
            # 11-25 (owner, item 13): no per-call delta cap in this run; the physical checks still apply.
            return dict(arm_delta_per_axis_m=None, arm_rotation_per_axis_rad=None, gripper_width_m=[0., .08],
                        base_translation_per_call_m=None, base_yaw_per_call_rad=None, uncapped_moves=True)
        motion = config.get('arm_motion', 'short')
        translation, yaw = base_limits(motion)
        return dict(arm_delta_per_axis_m=.30 if motion == 'long' else .05, arm_rotation_per_axis_rad=.5,
                    gripper_width_m=[0., .08], base_translation_per_call_m=translation,
                    base_yaw_per_call_rad=yaw)
