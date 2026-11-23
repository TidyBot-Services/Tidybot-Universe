"""PandaOmron camera binding for the shared visibility-gated YOLO provider."""
from types import MappingProxyType

from openarm365_dev_v2.oracle_perception import (
    OraclePerception, camera_name as resolve_camera, _id, _data, _descendant,
    _Target, ROLE, normalize,
)
from .environment import CAMERAS as NATIVE_CAMERAS

CAMERAS = MappingProxyType({
    'overview': 'robot0_agentview_center',
    'right_wrist': 'robot0_eye_in_hand',
    **{name: name for name in NATIVE_CAMERAS},
})


def camera_name(camera_id):
    return resolve_camera(camera_id, cameras=CAMERAS)


class FrankaPerception(OraclePerception):
    def __init__(self, env, executor, evidence):
        super().__init__(env, executor, evidence, cameras=CAMERAS)

    def _targets(self, *, objects=True, fixtures=True):
        # RoboCasa's generic kitchen API supplies object semantics independently
        # of task role names. Resolve roots from env.objects, including envs that
        # have not populated obj_body_id. Fixture/interaction-part enumeration
        # is shared verbatim with OpenArm.
        targets = super()._targets(objects=False, fixtures=fixtures)
        if not objects:
            return targets
        m, d = self.env.sim.model, self.env.sim.data
        roots = dict(getattr(self.env, 'obj_body_id', {}))
        for name, obj in getattr(self.env, 'objects', {}).items():
            if name not in roots:
                roots[name] = _id(m, 'body', obj.root_body)
        for name, bid in sorted(roots.items()):
            if bid < 0:
                raise ValueError('object root missing')
            label = self.env.get_obj_lang(name)
            if not isinstance(label, str) or not label.strip() or ROLE.fullmatch(normalize(label)):
                continue
            geoms = [g for g in range(m.ngeom) if _descendant(m, int(m.geom_bodyid[g]), int(bid))]
            targets.append(_Target(label.strip(), geoms, _data(d, 'body_xpos')[bid].copy()))
        return targets
