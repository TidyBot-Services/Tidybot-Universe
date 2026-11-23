"""Complete measured kitchen geometry in Panda's arm-mount frame."""
import hashlib
import json

import numpy as np
from curobo_v2.sapien_world import transformed_box, WorldError
from openarm365_dev.world import shape_box, is_descendant
from .environment import mount_pose
from .names import MODEL_ROOT_BODY, MOBILE_BASE_BODY, ARM_MOUNT_BODY, LINK_NAMES


def robot_geom_ids(model):
    root = model.body_name2id(MODEL_ROOT_BODY)
    # Fail if the official mounting hierarchy changed; never exclude a fixture
    # just because its name happens to look like a robot name.
    for body in (MOBILE_BASE_BODY, ARM_MOUNT_BODY, *LINK_NAMES):
        if not is_descendant(model, model.body_name2id(body), root):
            raise WorldError('PandaOmron body is outside its model root: ' + body)
    return {gid for gid in range(model.ngeom)
            if (model.geom_contype[gid] or model.geom_conaffinity[gid])
            and is_descendant(model, int(model.geom_bodyid[gid]), root)}


def snapshot(env):
    env.sim.forward()
    model, data = env.sim.model, env.sim.data
    excluded_ids = robot_geom_ids(model)
    transform = np.linalg.inv(mount_pose(env))
    cuboids, inventory, excluded = [], [], []
    for gid in range(model.ngeom):
        if not (model.geom_contype[gid] or model.geom_conaffinity[gid]):
            continue
        bid = int(model.geom_bodyid[gid])
        name = model.geom_id2name(gid) or 'unnamed'
        item = dict(geom_id=gid, name=name, body_id=bid, body_name=model.body_id2name(bid))
        if gid in excluded_ids:
            excluded.append(dict(item, reason='named PandaOmron robot body'))
            continue
        center, half = shape_box(model, gid)
        pose = np.eye(4)
        pose[:3, :3] = data.geom_xmat[gid].reshape(3, 3)
        pose[:3, 3] = data.geom_xpos[gid]
        box = transformed_box(f'mujoco:{gid}:{name}', center, half, pose, transform)
        cuboids.append(box)
        inventory.append(dict(item, name=box['name'], geom_type=int(model.geom_type[gid])))
    if not cuboids or len(cuboids) > 4096 or not excluded:
        raise WorldError('Incomplete PandaOmron collision inventory')
    identity = dict(cuboids=cuboids, planner_from_world=transform.tolist())
    return dict(identity, inventory=inventory, excluded_robot_geoms=excluded,
                complete_shape_count=len(cuboids), world_sha256=hashlib.sha256(
                    json.dumps(identity, sort_keys=True, allow_nan=False).encode()).hexdigest())
