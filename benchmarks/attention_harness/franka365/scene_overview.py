"""Private, coarse Advisor context from the read-only Franka vision provider."""
from openarm365_dev_v2.scene_overview import build_scene_overview as shared_overview
from .names import MOBILE_BASE_BODY
from .oracle_perception import FrankaPerception


CAMERA_LABELS = {
    'overview': 'overview',
    'right_wrist': 'wrist',
    'robot0_agentview_left': 'left overview',
    'robot0_agentview_right': 'right overview',
    'robot0_agentview_center': 'center overview',
    'robot0_eye_in_hand': 'wrist',
}


def build_scene_overview(env, executor, instruction, *, oracle=None):
    # Omron base +x is forward and +y is left. Read current derived transforms;
    # never forward or step the simulator, nor invoke the counted SDK API.
    return shared_overview(env, executor, instruction,
        oracle=oracle if oracle is not None else FrankaPerception(env, executor, '.'),
        robot_body=MOBILE_BASE_BODY, camera_labels=CAMERA_LABELS)


def save_scene_overview(env, executor, instruction, directory, phase, *, oracle=None):
    """An optional overview must never fail startup, execution or cleanup."""
    try:
        from benchmarks.attention_harness.dev_advisor_overview import write_overview
        write_overview(directory, build_scene_overview(env, executor, instruction, oracle=oracle), phase)
    except Exception:
        # Replace an earlier initial overview so it cannot masquerade as final.
        try:
            from benchmarks.attention_harness.dev_advisor_overview import write_overview
            write_overview(directory, '', 'unavailable')
        except Exception:
            pass  # Includes unwritable evidence directories.
