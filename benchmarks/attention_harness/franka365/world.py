"""Complete measured kitchen geometry in Panda's arm-mount frame."""
from curobo_v2.sapien_world import WorldError
from openarm365_dev.world import is_descendant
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


def movable_object_roots(env):
    from openarm365_dev.world import movable_object_roots as roots
    return roots(env, robot_root_name=MODEL_ROOT_BODY)


def snapshot(env, *, exempt_body_ids=None, attached_body_id=None):
    from openarm365_dev.world import snapshot as shared_snapshot
    env.sim.forward()
    # Validate the official mounting hierarchy before excluding the robot.
    robot_geom_ids(env.sim.model)
    return shared_snapshot(env, exempt_body_ids=exempt_body_ids,
                           attached_body_id=attached_body_id,
                           robot_root_name=MODEL_ROOT_BODY, mount_pose_provider=mount_pose, robot_label='PandaOmron')
