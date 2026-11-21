"""Teleport the mobile base for screening: start-frame shifts, or RoboCasa's own 'stand in front of fixture X' pose."""
import math
import numpy as np


def mobile(env):
    m = env.sim.model
    j = {k: m.joint_name2id(f'mobilebase0_joint_mobile_{k}') for k in ('forward', 'side', 'yaw')}
    a = {k: m.get_joint_qpos_addr(f'mobilebase0_joint_mobile_{k}') for k in j}
    root = m.body_parentid[m.jnt_bodyid[j['forward']]]
    return j, a, root


def pivot(env):
    m, d = env.sim.model, env.sim.data
    j, _, _ = mobile(env)
    b = m.jnt_bodyid[j['yaw']]
    R = d.xmat[b].reshape(3, 3)
    return d.xpos[b].copy(), math.atan2(R[1, 0], R[0, 0])


def joints_for(env, home, P2, H2):
    """Mobile joint values (absolute) that put the yaw pivot at world xy P2 with heading H2."""
    import mujoco
    m, d = env.sim.model, env.sim.data
    j, a, root = mobile(env)
    d.qpos[:] = home
    mujoco.mj_kinematics(m._model, d._data)
    P1, H1 = pivot(env)
    Rr = d.xmat[root].reshape(3, 3)
    local = Rr.T @ np.r_[P2[0] - P1[0], P2[1] - P1[1], 0.]
    q = {k: float(home[a[k]]) for k in a}
    for k in ('forward', 'side'):
        axis = m.jnt_axis[j[k]]
        q[k] += float(local @ axis)
    q['yaw'] += (H2 - H1 + math.pi) % (2 * math.pi) - math.pi
    return q


def nav_joints(env, home, fixture):
    """Joint values for RoboCasa's placement in front of `fixture`, keeping the reset robot/anchor offset."""
    from robocasa.utils.env_utils import compute_robot_base_placement_pose
    import mujoco
    m, d = env.sim.model, env.sim.data
    d.qpos[:] = home
    mujoco.mj_kinematics(m._model, d._data)
    P1, H1 = pivot(env)
    A1, a1 = np.asarray(env.init_robot_base_pos_anchor, float), float(env.init_robot_base_ori_anchor[2])
    pos, ori = compute_robot_base_placement_pose(env, ref_fixture=fixture)
    A2, a2 = np.asarray(pos, float), float(ori[2])
    c, s = math.cos(-a1), math.sin(-a1)
    r = np.array([c * (P1[0] - A1[0]) - s * (P1[1] - A1[1]), s * (P1[0] - A1[0]) + c * (P1[1] - A1[1])])
    c2, s2 = math.cos(a2), math.sin(a2)
    P2 = A2[:2] + np.array([c2 * r[0] - s2 * r[1], s2 * r[0] + c2 * r[1]])
    return joints_for(env, home, P2, H1 - a1 + a2), (P2, H1 - a1 + a2)


def set_base(env, home, q, shift=(0., 0.), robot_ids=None):
    """Set mobile joints to q (+ a shift in the robot's own frame); return a contact note or None."""
    import mujoco
    m, d = env.sim.model, env.sim.data
    j, a, root = mobile(env)
    d.qpos[:] = home
    for k in a:
        d.qpos[a[k]] = q[k]
    if shift != (0., 0.):
        mujoco.mj_kinematics(m._model, d._data)
        P, H = pivot(env)
        w = np.array([math.cos(H) * shift[0] - math.sin(H) * shift[1], math.sin(H) * shift[0] + math.cos(H) * shift[1], 0.])
        local = d.xmat[root].reshape(3, 3).T @ w
        for k in ('forward', 'side'):
            d.qpos[a[k]] += float(local @ m.jnt_axis[j[k]])
    d.qvel[:] = 0
    mujoco.mj_kinematics(m._model, d._data)
    mujoco.mj_comPos(m._model, d._data)
    mujoco.mj_collision(m._model, d._data)
    if robot_ids is None:
        return None
    for i in range(d.ncon):
        c = d.contact[i]
        x, y = c.geom1 in robot_ids, c.geom2 in robot_ids
        if x != y and c.dist < 0.003:
            other = c.geom2 if x else c.geom1
            return f'chassis/arm contact with {m.geom_id2name(other) or m.body_id2name(m.geom_bodyid[other])}'
    return None
