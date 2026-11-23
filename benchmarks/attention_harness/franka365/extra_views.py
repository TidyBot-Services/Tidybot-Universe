"""Display-only PandaOmron cameras, sharing OpenArm's encoding and timeline."""
import json
from pathlib import Path

from openarm365_dev_v2.extra_views import ExtraViews as SharedExtraViews
from openarm365_dev_v2.extra_views import finalize_extra_views as shared_finalize

EXTERNAL = dict(label='Overview', name='robot0_agentview_center', width=1920, height=1080)
VIEWS = {'left_wrist': dict(label='Wrist', camera='robot0_eye_in_hand')}


class ExtraViews(SharedExtraViews):
    def __init__(self, env, evidence, context, episode):
        super().__init__(env, evidence, context, episode, [0, 0, 0], views=VIEWS, external=EXTERNAL)


def finalize_extra_views(episode):
    external = dict(EXTERNAL)
    context = Path(episode) / 'recording_context.json'
    if context.is_file():
        external['name'] = json.loads(context.read_text()).get('camera_name', external['name'])
    return shared_finalize(episode, views=VIEWS, external=external)
