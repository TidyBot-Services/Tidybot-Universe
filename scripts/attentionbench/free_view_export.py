#!/usr/bin/env python3
"""Export one finished execution as a read-only 3D replay bundle (demo, P0).

Display only.  Reads an execution folder, writes three files for the browser
viewer; nothing is sent back to a simulation and no simulation is started.

  scene.json  body ranges, wall list, frame count, notes on what is real
  geom.bin    vertices (pos f32x3, normal i8x3+pad, rgba u8x4) then u32 indices
  poses.bin   f32 [frames, moving bodies, 7] world position + quaternion (wxyz)

What is real and what is reconstructed (also written into scene.json):
  - robot arms, grippers, base: logged joint values of the real run, replayed
    through forward kinematics of the saved scene model;
  - fixture joints (doors, drawers): legacy public observations / reset receipt,
    or recovered from identified collision geometry in the first/last planner
    world snapshots, linear in between. These snapshots can follow reset or
    precede the end; fixtures without recorded evidence retain the model default;
  - free objects: reset world poses (including orientation) from scene-condition.json,
    then logged find_objects positions. While held, objects are carried rigidly
    with the hand. Motion between observations is reconstructed, not physics;
    old runs without reset poses retain the upright find_objects fallback.

Usage: free_view_export.py <execution_dir> <out_dir>
       free_view_export.py --live <execution_dir> <out_dir>   (attempt still running; see follow())
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from benchmarks.attention_harness import run_storage

import mujoco
import numpy as np

VISUAL_GROUP = 1
DEFAULT_RGBA = np.array([0.5, 0.5, 0.5, 1.0], dtype=np.float32)


def quat_mul(a, b):
    out = np.zeros(4)
    mujoco.mju_mulQuat(out, np.asarray(a, dtype=float), np.asarray(b, dtype=float))
    return out


def quat_rot(q, v):
    out = np.zeros(3)
    mujoco.mju_rotVecQuat(out, np.asarray(v, dtype=float), np.asarray(q, dtype=float))
    return out


def quat_conj(q):
    return np.array([q[0], -q[1], -q[2], -q[3]])


# ---------------------------------------------------------------- colours
def texture_means(m):
    means = np.ones((m.ntex, 3), dtype=np.float32)
    for t in range(m.ntex):
        n = int(m.tex_width[t]) * int(m.tex_height[t]) * int(m.tex_nchannel[t])
        data = m.tex_data[int(m.tex_adr[t]): int(m.tex_adr[t]) + n]
        data = data.reshape(-1, int(m.tex_nchannel[t]))[::97, :3]
        if len(data):
            # average in linear light, back to display values
            means[t] = (np.mean((data / 255.0) ** 2.2, axis=0)) ** (1 / 2.2)
    return means


def geom_colour(m, g, tex_mean):
    rgba = m.geom_rgba[g].astype(np.float32)
    mat = int(m.geom_matid[g])
    if mat >= 0 and np.allclose(rgba, DEFAULT_RGBA):
        rgba = m.mat_rgba[mat].astype(np.float32).copy()
        tex = int(m.mat_texid[mat, int(mujoco.mjtTextureRole.mjTEXROLE_RGB)])
        if tex >= 0:
            rgba[:3] *= tex_mean[tex]
    return rgba


# ---------------------------------------------------------------- shapes
def box(size):
    sx, sy, sz = size
    v, n, f = [], [], []
    for axis in range(3):
        for sign in (-1, 1):
            a, b = [(1, 2), (2, 0), (0, 1)][axis]
            base = len(v)
            for da, db in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = [0, 0, 0]
                p[axis] = sign * (sx, sy, sz)[axis]
                p[a] = da * (sx, sy, sz)[a]
                p[b] = db * (sx, sy, sz)[b]
                v.append(p)
                nn = [0, 0, 0]
                nn[axis] = sign
                n.append(nn)
            f += [[base, base + 1, base + 2], [base, base + 2, base + 3]]
    return np.array(v, np.float32), np.array(n, np.float32), np.array(f, np.uint32)


def cylinder(radius, half, seg=24):
    v, n, f = [], [], []
    ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    for z in (-half, half):
        for a in ang:
            v.append([radius * np.cos(a), radius * np.sin(a), z])
            n.append([np.cos(a), np.sin(a), 0])
    for i in range(seg):
        j = (i + 1) % seg
        f += [[i, j, seg + j], [i, seg + j, seg + i]]
    for z, sign in ((-half, -1), (half, 1)):
        base = len(v)
        v.append([0, 0, z])
        n.append([0, 0, sign])
        for a in ang:
            v.append([radius * np.cos(a), radius * np.sin(a), z])
            n.append([0, 0, sign])
        for i in range(seg):
            f.append([base, base + 1 + i, base + 1 + (i + 1) % seg])
    return np.array(v, np.float32), np.array(n, np.float32), np.array(f, np.uint32)


def sphere(radius, seg=16):
    v, f = [], []
    for i in range(seg + 1):
        th = np.pi * i / seg
        for j in range(seg * 2):
            ph = np.pi * j / seg
            v.append([np.sin(th) * np.cos(ph), np.sin(th) * np.sin(ph), np.cos(th)])
    w = seg * 2
    for i in range(seg):
        for j in range(w):
            a, b = i * w + j, i * w + (j + 1) % w
            f += [[a, b, b + w], [a, b + w, a + w]]
    v = np.array(v, np.float32)
    return v * radius, v.copy(), np.array(f, np.uint32)


def mesh(m, mid):
    va, fa, na = int(m.mesh_vertadr[mid]), int(m.mesh_faceadr[mid]), int(m.mesh_normaladr[mid])
    nf = int(m.mesh_facenum[mid])
    fv = m.mesh_face[fa: fa + nf].reshape(-1)
    fn = m.mesh_facenormal[fa: fa + nf].reshape(-1)
    pairs, inv = np.unique(np.stack([fv, fn], axis=1), axis=0, return_inverse=True)
    v = m.mesh_vert[va + pairs[:, 0]]
    n = m.mesh_normal[na + pairs[:, 1]]
    return v.astype(np.float32), n.astype(np.float32), inv.reshape(-1, 3).astype(np.uint32)


def geom_shape(m, g):
    t, size = int(m.geom_type[g]), m.geom_size[g]
    if t == mujoco.mjtGeom.mjGEOM_BOX:
        return box(size)
    if t == mujoco.mjtGeom.mjGEOM_CYLINDER:
        return cylinder(size[0], size[1])
    if t == mujoco.mjtGeom.mjGEOM_SPHERE:
        return sphere(size[0])
    if t == mujoco.mjtGeom.mjGEOM_MESH:
        return mesh(m, int(m.geom_dataid[g]))
    return None


def mat_from(pos, quat):
    r = np.zeros(9)
    mujoco.mju_quat2Mat(r, np.asarray(quat, dtype=float))
    return r.reshape(3, 3), np.asarray(pos, dtype=float)


# ---------------------------------------------------------------- motion
def jsonl(path: Path):
    """Complete rows of a log that may still be written to (a half-written last line is left out)."""
    if not run_storage.exists(path):
        return []
    text = run_storage.read_text(path, encoding="utf-8")
    rows = text.split("\n")[:-1]  # the part after the last newline is not finished yet
    out = []
    for line in rows:
        if line.strip():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def planner_fixture_joints(m, path):
    """Invert saved collision-geom transforms, not a simulated reset or semantic detections.

    World boxes retain the geom rotation (even for mesh bounding boxes). Recover
    scalar joints in model order so articulated parents are already positioned.
    Multiple joints on one body are underdetermined here and are left alone.
    """
    world = json.loads(run_storage.read_text(path))
    boxes = {b['name']: b for b in world.get('unexempted_cuboids', world['cuboids'])}
    transform = np.asarray(world['planner_from_world'], dtype=float)
    rotation = transform[:3, :3].T
    geoms = {}
    for item in world.get('unexempted_inventory', world['inventory']):
        g = int(item['geom_id'])
        if (g < m.ngeom and item['name'] in boxes
                and item['body_name'] == m.body(int(m.geom_bodyid[g])).name
                and item['name'] == f'mujoco:{g}:{m.geom(g).name}'):
            geoms[g] = boxes[item['name']]
    d = mujoco.MjData(m)
    out = {}
    for j in range(m.njnt):
        b, kind = int(m.jnt_bodyid[j]), m.jnt_type[j]
        if (m.body_jntnum[b] != 1 or kind not in (mujoco.mjtJoint.mjJNT_HINGE, mujoco.mjtJoint.mjJNT_SLIDE)
                or m.body(b).name.startswith(('robot0_', 'gripper0_', 'mobilebase0_'))):
            continue
        # Geoms welded to this body also identify its pose; do not cross another joint.
        candidates = []
        for g in geoms:
            parent = int(m.geom_bodyid[g])
            while parent != b and parent and m.body_jntnum[parent] == 0:
                parent = int(m.body_parentid[parent])
            if parent == b:
                candidates.append(g)
        if not candidates:
            continue
        mujoco.mj_kinematics(m, d)
        g = candidates[0]
        box = geoms[g]
        actual_r, _ = mat_from([0, 0, 0], box['quat_wxyz'])
        actual_r = rotation @ actual_r
        actual_p = rotation @ (np.asarray(box['center']) - transform[:3, 3])
        local_center = np.zeros(3)
        if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH:
            mid = int(m.geom_dataid[g])
            start, count = int(m.mesh_vertadr[mid]), int(m.mesh_vertnum[mid])
            vertices = m.mesh_vert[start:start + count]
            local_center = (vertices.min(axis=0) + vertices.max(axis=0)) / 2
        actual_p -= actual_r @ local_center
        a, axis = int(m.jnt_qposadr[j]), d.xaxis[j]
        if kind == mujoco.mjtJoint.mjJNT_HINGE:
            q = np.zeros(4)
            mujoco.mju_mat2Quat(q, (actual_r @ d.geom_xmat[g].reshape(3, 3).T).reshape(-1))
            delta = 2 * np.arctan2(np.dot(q[1:], axis), q[0])
            delta = (delta + np.pi) % (2 * np.pi) - np.pi
        else:
            delta = np.dot(actual_p - d.geom_xpos[g], axis)
        d.qpos[a] = m.qpos0[a] + delta
        mujoco.mj_kinematics(m, d)
        if (np.allclose(d.geom_xpos[g], actual_p, atol=1e-5, rtol=0)
                and np.allclose(d.geom_xmat[g].reshape(3, 3), actual_r, atol=1e-5, rtol=0)):
            out[m.joint(j).name] = float(d.qpos[a])
        else:
            d.qpos[a] = m.qpos0[a]
    return out


def load_franka_motion(m, exe: Path, reset, live=False, physics=None, prev=None):
    """PandaOmron logs one native row per control step; full scene rows supply objects and fixtures.
    prev (live only): (xpos, xquat, info) of the previous tick. Frames before the first one any new log row can change
    are copied from it instead of recomputed (11-26: each live tick reran the whole attempt, so the 3D lagged more
    the longer the attempt ran)."""
    from bisect import bisect_right
    from benchmarks.attention_harness.franka365.names import ARM_JOINTS, BASE_JOINTS

    records = jsonl(exe / 'native-physics.jsonl') if physics is None else [json.loads(line) for line in physics if line.strip()]
    records = sorted(records, key=lambda r: int(r['sequence']))
    receipts = jsonl(exe / 'rpc-receipts.jsonl')
    last_seq = max((int(r['sequence']) for r in records), default=0)
    if not live:
        last_seq = max(last_seq, max((int(r.get('response', {}).get('sequence', 0)) for r in receipts), default=0))
    frames = last_seq + 1
    # The row count is a control-step count, not a physics-step count as in OpenArm.
    ratios = [float(r['physics_steps']) / int(r['sequence']) for r in records
              if int(r['sequence']) > 0 and r.get('physics_steps', 0) > 0]
    per_seq = max(1, round(ratios[-1])) if ratios else 25
    scene = sorted(jsonl(exe / 'scene-qpos.jsonl'), key=lambda r: int(r['sequence']))
    scene_sequences = [int(r['sequence']) for r in scene]
    native_sequences = [int(r['sequence']) for r in records]
    arm = [int(m.joint(n).qposadr[0]) for n in ARM_JOINTS]
    base = [int(m.joint(n).qposadr[0]) for n in BASE_JOINTS]
    # FrankaExecutor.finger_addresses and sensors use this same sorted joint1 / joint2 order.
    fingers = [int(m.joint(n).qposadr[0]) for n in ('gripper0_right_finger_joint1', 'gripper0_right_finger_joint2')]
    d = mujoco.MjData(m)
    xpos = np.zeros((frames, m.nbody, 3), np.float32)
    xquat = np.zeros((frames, m.nbody, 4), np.float32)
    start = 0
    if prev is not None:
        pxpos, pxquat, pinfo = prev
        # A frame uses the latest scene row and native row at or before it; new rows only come after the ones already
        # read, so every frame before the first new row's sequence is unchanged.
        new_scene = [q for q in scene_sequences if q > pinfo.get('_last_scene_seq', -1)]
        start = min(len(pxpos), frames, *(new_scene[:1] or [frames]))
        xpos[:start], xquat[:start] = pxpos[:start], pxquat[:start]
    for seq in range(start, frames):
        scene_index = bisect_right(scene_sequences, seq) - 1
        d.qpos[:] = scene[scene_index]['qpos'] if scene_index >= 0 else m.qpos0
        native_index = bisect_right(native_sequences, seq) - 1
        if native_index >= 0:
            rec = records[native_index]
            d.qpos[arm] = rec['qpos']
            d.qpos[base] = rec['base_qpos']
            d.qpos[fingers] = rec['gripper_qpos']
        mujoco.mj_kinematics(m, d)
        xpos[seq], xquat[seq] = d.xpos, d.xquat
    info = dict(frames=frames, seconds_per_frame=float(m.opt.timestep) * per_seq,
                physics_steps_per_frame=per_seq, task_id=reset.get('task_id'), seed=reset.get('seed'),
                robot='PandaOmron', holds=[], carry_checks=[], object_observations={},
                fixture_joints={}, fixture_world_snapshots=[], object_reset_pose_source='scene-qpos.jsonl',
                scene_state_source='scene-qpos.jsonl: latest full qpos at or before each control step; model defaults before first row',
                scene_state_rows=len(scene))
    if live:
        info['_last_scene_seq'] = scene_sequences[-1] if scene_sequences else -1
    return xpos, xquat, info


def load_motion(m, exe: Path, live=False, physics=None, prev=None):
    """Poses of every body for each frame.  live=True: the attempt is still running, so the logs are read
    as far as they go, there is no final observation yet and doors and drawers stay where they started."""
    reset = json.loads((exe / "reset_receipt.json").read_text())
    if reset.get('capabilities', {}).get('robot') == 'PandaOmron':
        return load_franka_motion(m, exe, reset, live=live, physics=physics, prev=prev)
    cond = reset["execution_conditions"]
    to_native = reset["physical_to_native"]
    if live:
        receipts = [r for r in jsonl(exe / "rpc-receipts.jsonl") if isinstance(r.get("response"), dict) and isinstance(r.get("request"), dict)]
        physics = run_storage.read_text(exe / "native-physics.jsonl").split("\n")[:-1] if physics is None else physics
        # One frame is one control step.  The finished bundle derives the ratio from the whole log; while running it
        # comes from the latest receipt that has both counts (25 physics steps per control step in every run so far).
        ratios = [int(r["response"]["physics_steps"]) / int(r["response"]["sequence"]) for r in receipts
                  if int(r["response"].get("sequence") or 0) > 0 and int(r["response"].get("physics_steps") or 0) > 0]
        per_seq = max(1, round(ratios[-1])) if ratios else 25
        frames = max(1, len(physics) // per_seq + 1)
        last_seq = frames - 1
    else:
        receipts = [json.loads(line) for line in run_storage.read_text(exe / "rpc-receipts.jsonl").splitlines() if line.strip()]
        last_seq = max(int(r["response"].get("sequence", 0)) for r in receipts)
        physics = run_storage.read_text(exe / "native-physics.jsonl").splitlines()
        per_seq = max(1, round(len(physics) / max(1, last_seq)))
        frames = last_seq + 1

    def adr(name):
        return int(m.joint(name).qposadr[0])

    arm_adr = [adr("robot0_" + n) for n in cond["joint_names"]]
    base_adr = [adr("mobilebase0_joint_mobile_" + n) for n in ("forward", "side", "yaw")]
    # logged "left" drives the model's gripper0_<native> fingers
    finger_adr = {}
    for logged, native in to_native.items():
        names = [m.joint(j).name for j in range(m.njnt) if m.joint(j).name.startswith(f"gripper0_{native}_") and "finger" in m.joint(j).name]
        finger_adr[logged] = [adr(n) for n in sorted(names)]
    hand_body = {logged: int(m.site_bodyid[m.site(f"gripper0_{native}_grip_site").id]) for logged, native in to_native.items()}
    hand_site = {logged: int(m.site(f"gripper0_{native}_grip_site").id) for logged, native in to_native.items()}

    # Direct joint measurements take precedence over geometry reconstruction.
    def fixture_joints(obs):
        out = {}
        for fx in obs.get("fixtures", []):
            for part in fx.get("interaction_parts", []):
                for ax in part.get("axes", []):
                    if ax.get("joint") and ax.get("position") is not None:
                        out[ax["joint"]] = float(ax["position"])
        return out

    initial = json.loads((exe / "initial_public_observation.json").read_text())
    # Preserve the legacy fixture replay exactly when its observations are available.
    worlds = [] if initial.get('fixtures') else [p for p in (exe / 'planner').glob('world-*.json*')
                                               if p.name.endswith(('.json', '.json.zst'))]
    # run_storage resolves compressed snapshots by their logical name.
    worlds = sorted({p.with_suffix('') if p.suffix == '.zst' else p for p in worlds})
    fix0 = planner_fixture_joints(m, worlds[0]) if worlds else {}
    fix0.update(fixture_joints(reset.get('fixture_scene_condition', {})))
    fix0.update(fixture_joints(initial))
    final = exe / "final_public_observation.json"
    fix1 = planner_fixture_joints(m, worlds[-1]) if worlds and not live else {}
    if final.is_file() and not live:
        fix1.update(fixture_joints(json.loads(final.read_text())))

    # free objects: observed positions
    free = {}
    for j in range(m.njnt):
        if m.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE:
            name = m.joint(j).name
            free[name.replace("_joint0", "")] = int(m.jnt_qposadr[j])
    observed = {k: [] for k in free}
    condition = exe / 'scene-condition.json'
    reset_objects = json.loads(condition.read_text()).get('state', {}).get('objects', {}) if condition.is_file() else {}
    reset_quats = {}
    for name in free:
        if name + '_pos' in reset_objects:
            observed[name].append((0, np.asarray(reset_objects[name + '_pos'], dtype=float)))
            if name + '_quat' in reset_objects:
                # scene_contract.capture_state writes xyzw; MuJoCo free joints use wxyz.
                reset_quats[name] = np.asarray(reset_objects[name + '_quat'], dtype=float)[[3, 0, 1, 2]]
    for r in receipts:
        if r["request"]["operation"] == "find_objects" and isinstance(r["response"].get("value"), list):
            for o in r["response"]["value"]:
                if o.get("name") in observed and o.get("frame") == "world":
                    observed[o["name"]].append((int(r["response"]["sequence"]), np.array(o["position"], dtype=float)))

    # gripper close -> open intervals
    holds = []
    open_close = {}
    for r in receipts:
        grp, op = r["request"].get("group", ""), r["request"]["operation"]
        if grp.endswith("_gripper"):
            arm = grp[: -len("_gripper")]
            if op == "close":
                open_close[arm] = int(r["response"]["sequence"])
            elif op == "open" and arm in open_close:
                holds.append({"arm": arm, "start": open_close.pop(arm), "end": int(r["response"]["start_sequence"]),
                              "released": int(r["response"]["sequence"])})
    for arm, start in open_close.items():
        holds.append({"arm": arm, "start": start, "end": frames - 1, "released": frames - 1})
    if live:  # a receipt may name a step the physics log has not reached yet
        holds = [h for h in holds if h["start"] <= frames - 1]
        for h in holds:
            h["end"], h["released"] = min(h["end"], frames - 1), min(h["released"], frames - 1)

    def observed_at(name, seq):
        obs = observed[name]
        if not obs:
            return None
        before = [o for o in obs if o[0] <= seq]
        after = [o for o in obs if o[0] > seq]
        if not before:
            return after[0][1]
        if not after:
            return before[-1][1]
        return before[-1][1]

    d = mujoco.MjData(m)
    xpos = np.zeros((frames, m.nbody, 3), np.float32)
    xquat = np.zeros((frames, m.nbody, 4), np.float32)
    checks = []
    for hold in holds:
        hold["object"] = None
    for seq in range(frames):
        d.qpos[:] = m.qpos0
        if physics:
            rec = json.loads(physics[min(len(physics) - 1, max(0, seq * per_seq - 1))])
            d.qpos[arm_adr] = rec["qpos"]
            d.qpos[base_adr] = rec["base_qpos"]
            for logged, adrs in finger_adr.items():
                vals = rec["gripper_qpos"][logged]
                for a, v in zip(adrs, vals):
                    d.qpos[a] = v
        u = seq / max(1, frames - 1)
        for joint, v0 in fix0.items():
            d.qpos[adr(joint)] = v0 + (fix1.get(joint, v0) - v0) * u
        for name, a in free.items():
            p = observed_at(name, seq)
            if p is not None:
                d.qpos[a: a + 3] = p
            d.qpos[a + 3: a + 7] = reset_quats.get(name, [1, 0, 0, 0])
        mujoco.mj_kinematics(m, d)
        for hold in holds:
            if hold["start"] <= seq <= hold["released"]:
                hb = hand_body[hold["arm"]]
                hp, hq = d.xpos[hb].copy(), d.xquat[hb].copy()
                if hold["object"] is None and seq == hold["start"]:
                    tcp = d.site_xpos[hand_site[hold["arm"]]]
                    best = None
                    for name, a in free.items():
                        dist = float(np.linalg.norm(d.qpos[a: a + 3] - tcp))
                        if dist < 0.12 and (best is None or dist < best[1]):
                            best = (name, dist)
                    if best:
                        a = free[best[0]]
                        hold["object"] = best[0]
                        hold["grasp_distance_m"] = round(best[1], 4)
                        hold["rel_p"] = quat_rot(quat_conj(hq), d.qpos[a: a + 3] - hp)
                        hold["rel_q"] = quat_mul(quat_conj(hq), d.qpos[a + 3: a + 7])
                if hold["object"]:
                    a = free[hold["object"]]
                    carried_p = hp + quat_rot(hq, hold["rel_p"])
                    carried_q = quat_mul(hq, hold["rel_q"])
                    if seq <= hold["end"]:
                        d.qpos[a: a + 3], d.qpos[a + 3: a + 7] = carried_p, carried_q
                        for oseq, opos in observed[hold["object"]]:
                            if oseq == seq and seq > hold["start"]:
                                checks.append({"object": hold["object"], "sequence": seq,
                                               "error_m": round(float(np.linalg.norm(opos - carried_p)), 4)})
                    else:  # fingers opening: blend to the next observed place
                        after = [o for o in observed[hold["object"]] if o[0] >= hold["released"]]
                        target = after[0][1] if after else carried_p
                        w = (seq - hold["end"]) / max(1, hold["released"] - hold["end"])
                        d.qpos[a: a + 3] = carried_p * (1 - w) + target * w
                        d.qpos[a + 3: a + 7] = carried_q
                        hold["release_q"] = carried_q
                        hold["release_p"] = carried_p * (1 - w) + target * w
        # after release keep the orientation the object was let go with
        for hold in holds:
            if hold["object"] and seq > hold["released"] and "release_q" in hold:
                a = free[hold["object"]]
                d.qpos[a + 3: a + 7] = hold["release_q"]
                # Until the object is seen again it stays where it was let go; an observation made
                # while it was still in the hand must not pull it back.
                if not any(hold["released"] <= o[0] <= seq for o in observed[hold["object"]]):
                    d.qpos[a: a + 3] = hold["release_p"]
        mujoco.mj_kinematics(m, d)
        xpos[seq], xquat[seq] = d.xpos, d.xquat

    info = {
        "frames": frames,
        "seconds_per_frame": float(m.opt.timestep) * per_seq,
        "physics_steps_per_frame": per_seq,
        "task_id": reset.get("task_id"),
        "seed": reset.get("seed"),
        "holds": [{k: (v if not isinstance(v, np.ndarray) else None) for k, v in h.items() if k in ("arm", "start", "end", "released", "object", "grasp_distance_m")} for h in holds],
        "carry_checks": checks,
        "object_observations": {k: len(v) for k, v in observed.items()},
        "fixture_joints": {k: [round(v, 4), round(fix1.get(k, v), 4)] for k, v in fix0.items()},
        "fixture_world_snapshots": [str(p.relative_to(exe)) for p in ([worlds[0]] if live else [worlds[0], worlds[-1]])] if worlds else [],
        "object_reset_pose_source": 'scene-condition.json:state.objects' if reset_objects else None,
    }
    return xpos, xquat, info


ROOT = Path(__file__).resolve().parents[2]


def load_model(exe: Path, out: Path):
    """Compile the saved scene.  It names its model files by absolute path inside the release that ran it;
    when that release has been removed, the same file of the release running this script is used instead."""
    text = (exe / "scene.xml").read_text(encoding="utf-8")
    moved = 0

    def fix(match):
        nonlocal moved
        path = Path(match[2])
        if not path.is_absolute() or path.exists():
            return match[0]
        parts = path.parts
        for i in range(1, len(parts)):
            here = ROOT.joinpath(*parts[i:])
            if here.is_file():
                moved += 1
                return match[1] + str(here) + '"'
        return match[0]

    patched = re.sub(r'(\bfile=")([^"]+)"', fix, text)
    if not moved:
        return mujoco.MjModel.from_xml_path(str(exe / "scene.xml")), 0
    copy = out / "scene.patched.xml"
    copy.write_text(patched, encoding="utf-8")
    try:
        return mujoco.MjModel.from_xml_path(str(copy)), moved
    finally:
        copy.unlink(missing_ok=True)


# ---------------------------------------------------------------- bundle
def geometry(m, xpos0, xquat0, moving):
    """Visible geoms as one vertex/index buffer: still parts placed at their frame-0 pose, moving bodies in body frame."""
    moving_index = {int(b): i for i, b in enumerate(moving)}
    tex_mean = texture_means(m)

    # groups: key -> list of (v, n, f, rgba).  key = ("static",) | ("wall", g) | ("body", b)
    groups: dict = {}
    walls = {}
    skipped = 0
    for g in range(m.ngeom):
        if int(m.geom_group[g]) != VISUAL_GROUP:
            continue
        rgba = geom_colour(m, g, tex_mean)
        if rgba[3] < 0.05:
            continue
        shape = geom_shape(m, g)
        if shape is None:
            skipped += 1
            continue
        v, n, f = shape
        gr, gp = mat_from(m.geom_pos[g], m.geom_quat[g])
        v = v @ gr.T + gp
        n = n @ gr.T
        b = int(m.geom_bodyid[g])
        name = m.geom(g).name
        if b in moving_index:
            key = ("body", b)
        else:
            br, bp = mat_from(xpos0[b], xquat0[b])
            v = v @ br.T + bp
            n = n @ br.T
            if name.startswith("wall_"):
                key = ("wall", g)
                thin = int(np.argmin(m.geom_size[g]))
                walls[g] = {"name": name, "centre": (bp + br @ gp).round(4).tolist(), "normal": (br @ gr)[:, thin].round(4).tolist()}
            else:
                key = ("static",)
        # 11-28 (DIY hint): the still parts are one range; each part keeps its body's name so a click can say what it hit.
        groups.setdefault(key, []).append((v.astype(np.float32), n.astype(np.float32), f, rgba, m.body(b).name))

    verts, idx, ranges = [], [], []
    vcount = icount = 0
    for key in sorted(groups, key=lambda k: (0 if k[0] == "static" else 1 if k[0] == "wall" else 2, k[1:] )):
        first = icount
        parts = []
        for v, n, f, rgba, body in groups[key]:
            if parts and parts[-1][2] == body:parts[-1][1] += f.size
            else:parts.append([icount, f.size, body])
            rec = np.zeros(len(v), dtype=[("p", "<f4", 3), ("n", "i1", 4), ("c", "u1", 4)])
            rec["p"] = v
            ln = np.linalg.norm(n, axis=1, keepdims=True)
            rec["n"][:, :3] = np.clip(np.round(n / np.maximum(ln, 1e-9) * 127), -127, 127)
            rec["c"] = np.clip(np.round(rgba * 255), 0, 255)
            verts.append(rec)
            idx.append((f + vcount).astype("<u4").reshape(-1))
            vcount += len(v)
            icount += f.size
        entry = {"kind": key[0], "first": first, "count": icount - first}
        if key[0] == "body":
            entry["pose"] = moving_index[key[1]]
            entry["name"] = m.body(key[1]).name
        if key[0] == "wall":
            entry.update(walls[key[1]])
        if key[0] == "static":
            entry["parts"] = parts  # [first index, index count, body name], in draw order
        ranges.append(entry)

    vbytes = np.concatenate(verts).tobytes()
    ibytes = np.concatenate(idx).tobytes()
    return vbytes, ibytes, ranges, vcount, icount, skipped


NOTES = {
    "robot": "real: logged joint values of the run, forward kinematics on the saved scene model",
    "fixtures": "legacy public joint observations / reset receipt, otherwise recovered from first/last planner collision geometry; linear in between; planning snapshots can follow reset or precede end; unrecorded joints use model defaults",
    "objects": "reset world poses and xyzw orientations from scene-condition.json state.objects; later positions from find_objects; motion reconstructed by carrying rigidly with the closed hand; without reset poses, legacy upright fallback",
    "colours": "material colour times mean texture colour; no textures, no shadows",
}
LIVE_NOTES = dict(NOTES, fixtures="legacy initial observation / reset receipt, otherwise first planner collision geometry (may follow reset); doors and drawers stay at that pose while the attempt runs; unrecorded joints use model defaults",
                  live="about one second behind the simulation; nothing on this page reaches the robot")


# Franka cameras robocasa adds to the robot after the scene is written: (parent body, position in it, quaternion wxyz).
FRANKA_CAMERA_MOUNTS = {
    "robot0_agentview_center": ("mobilebase0_support", (-0.6, 0.0, 1.15), (0.636945903301239, 0.3325185477733612, -0.3199238181114197, -0.6175596117973328)),
    "robot0_agentview_left": ("mobilebase0_support", (-0.5, 0.35, 1.05), (0.55623853, 0.29935253, -0.37678665, -0.6775092)),
    "robot0_agentview_right": ("mobilebase0_support", (-0.5, -0.35, 1.05), (0.6775091886520386, 0.3767866790294647, -0.2993525564670563, -0.55623859167099)),
}


def _camera_world(body_pos, body_quat, pos, quat):
    offset = np.zeros(3)
    mujoco.mju_rotVecQuat(offset, np.asarray(pos, dtype=np.float64), np.asarray(body_quat, dtype=np.float64))
    world = np.zeros(4)
    mujoco.mju_mulQuat(world, np.asarray(body_quat, dtype=np.float64), np.asarray(quat, dtype=np.float64))
    forward = np.zeros(3)
    mujoco.mju_rotVecQuat(forward, np.array([0., 0., -1.]), world)   # a MuJoCo camera looks along its -Z axis
    return np.asarray(body_pos, dtype=np.float64) + offset, forward


def _mounted_camera(m, name, xpos0, xquat0):
    """(eye, forward) of a camera that is in the model, or of a known Franka mount whose parent body is; else (None, None)."""
    quat0 = (lambda b: np.asarray(xquat0[b], dtype=np.float64)) if xquat0 is not None else (lambda b: np.array([1., 0, 0, 0]))
    cid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_CAMERA, name)
    if cid >= 0:
        body = int(m.cam_bodyid[cid])
        return _camera_world(xpos0[body], quat0(body), m.cam_pos[cid], m.cam_quat[cid])
    mount = FRANKA_CAMERA_MOUNTS.get(name)
    body = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, mount[0]) if mount else -1
    if body < 0:
        return None, None
    return _camera_world(xpos0[body], quat0(body), mount[1], mount[2])


def overview_pose(m, exe, xpos0, xquat0, centre, robot):
    """11-23 (user): the 3D view opens where the Overview camera stands. Returns {eye, target} in world metres, or None.

    The Overview camera is the model camera the Overview recording was made with (the recording context names it; otherwise
    the embodiment's default). Its world pose is its parent body's pose at the first frame composed with its own offset.
    The target is the point of its optical axis closest to the robot, so the robot stays where the video puts it."""
    # 1) The pose the recording saved from the running simulator (the only source for OpenArm, whose camera is aimed when the
    #    episode is set up, and the exact one for Franka).
    eye = forward = None
    try:
        saved = json.loads((Path(exe) / 'overview_camera.json').read_text())
        eye, forward = np.array(saved['eye'], dtype=np.float64), np.array(saved['forward'], dtype=np.float64)
        if eye.shape != (3,) or forward.shape != (3,) or not np.linalg.norm(forward) > 0.5:
            eye = forward = None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        eye = forward = None
    if eye is None and robot == 'PandaOmron':
        # 2) A Franka try recorded before the pose was saved: the camera is robocasa's, mounted on the base support at a fixed
        #    offset (robocasa/utils/camera_utils.py CAM_CONFIGS DEFAULT); the saved scene.xml does not contain it.
        name = 'robot0_agentview_center'
        try:
            name = json.loads((Path(exe) / 'recording_context.json').read_text()).get('camera_name', name)
        except (OSError, ValueError, AttributeError):
            pass
        eye, forward = _mounted_camera(m, str(name), xpos0, xquat0)
    if eye is None:
        return None
    forward = forward / np.linalg.norm(forward)
    ahead = float(np.dot(np.asarray(centre, dtype=np.float64) - eye, forward))
    target = eye + forward * ahead if ahead > 0.5 else np.asarray(centre, dtype=np.float64)
    if not (np.all(np.isfinite(eye)) and np.all(np.isfinite(target))):
        return None
    return {"eye": [round(float(x), 3) for x in eye], "target": [round(float(x), 3) for x in target]}


def scene_json(m, exe, moving, xpos0, geom, info, live=False, xquat0=None):
    vbytes, ibytes, ranges, vcount, icount, skipped = geom
    robot = [i for i, b in enumerate(moving) if m.body(int(b)).name.startswith(("robot0_", "mobilebase0_"))]
    centre = xpos0[moving[robot]].mean(axis=0) if robot else xpos0.mean(axis=0)
    notes = LIVE_NOTES if live else NOTES
    if info.get('robot') == 'PandaOmron':
        notes = dict(notes, fixtures='real: full scene qpos from scene-qpos.jsonl at/before each frame; model defaults before first row',
                     objects='real: full scene qpos from scene-qpos.jsonl at/before each frame; no hold/carry or planner-world reconstruction; model defaults before first row')
    overview = overview_pose(m, exe, xpos0, xquat0, centre, info.get('robot'))
    return {
        "format": "attentionbench-free-view-demo-1",
        "display_only": True,
        "live": live,
        "vertices": vcount,
        "vertex_bytes": len(vbytes),
        "indices": icount,
        "ranges": ranges,
        "moving_bodies": [m.body(int(b)).name for b in moving],
        "focus": [round(float(x), 3) for x in centre],
        **({"overview": overview} if overview else {}),
        "skipped_geoms": skipped,
        "source": {"execution": exe.name, "attempt": exe.parent.name, "task_id": info["task_id"], "seed": info["seed"]},
        "motion": info,
        "notes": notes,
    }


def export(exe: Path, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    m, moved = load_model(exe, out)
    if moved:
        print(f"{moved} model files read from {ROOT} (the run's own release is gone)", file=sys.stderr)
    xpos, xquat, info = load_motion(m, exe)
    moving = np.where((np.ptp(xpos, axis=0).max(axis=1) > 1e-5) | (np.ptp(xquat, axis=0).max(axis=1) > 1e-5))[0]
    geom = geometry(m, xpos[0], xquat[0], moving)
    vbytes, ibytes, ranges, vcount, icount, skipped = geom
    (out / "geom.bin").write_bytes(vbytes + ibytes)
    poses = np.concatenate([xpos[:, moving], xquat[:, moving]], axis=2).astype("<f4")
    (out / "poses.bin").write_bytes(poses.tobytes())
    scene = scene_json(m, exe, moving, xpos[0], geom, info, xquat0=xquat[0])
    (out / "scene.json").write_text(json.dumps(scene, ensure_ascii=False))
    sizes = {p.name: p.stat().st_size for p in out.iterdir() if p.is_file()}
    print(json.dumps({"vertices": vcount, "triangles": icount // 3, "moving_bodies": len(moving), "frames": info["frames"],
                      "seconds_per_frame": info["seconds_per_frame"], "holds": info["holds"], "carry_checks": info["carry_checks"],
                      "fixture_joints": info["fixture_joints"], "skipped_geoms": skipped, "bytes": sizes}, ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- live
IDLE_SECONDS = 60      # stop when no page has asked for this attempt for this long
AFTER_END_SECONDS = 20  # after the attempt ends, keep the last frames this long so open pages can fetch them
MAX_SECONDS = 4 * 3600


def write_atomic(path: Path, data: bytes):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def follow(exe: Path, out: Path, tick=0.25, clock=None, sleep=None):
    """Live 3D of a running attempt.  Reads the attempt's logs as they grow and writes, into `out` only:
    scene.json and geom.bin.gz once, then poses.bin and status.json about four times a second.  Never writes
    beside the run's own files and never talks to the simulation.  Removes `out` when it stops."""
    import gzip
    import shutil
    import time
    clock, sleep = clock or time.time, sleep or time.sleep
    started = clock()
    out.mkdir(parents=True, exist_ok=True)
    (out / "wanted").touch()
    try:
        m, moved = load_model(exe, out)
        # Everything that is not welded to the world may move: robot, base, doors and drawers, loose objects.
        moving = np.array([b for b in range(1, m.nbody) if int(m.body_weldid[b]) != 0], dtype=int)
        lines, offset = [], 0

        def pull():
            nonlocal offset
            log = exe / "native-physics.jsonl"
            if run_storage.exists(log):
                with run_storage.open_binary(log) as f:
                    if log.is_file():
                        f.seek(offset)
                    else:
                        left = offset
                        while left:
                            skipped = f.read(min(left, 65536))
                            if not skipped:break
                            left -= len(skipped)
                    chunk = f.read()
                cut = chunk.rfind(b"\n") + 1  # only whole lines
                if cut:
                    lines.extend(chunk[:cut].decode("utf-8").split("\n")[:-1])
                    offset += cut

        # Before the first logged step the robot still sits where the model parks it, far from the kitchen,
        # and the camera would aim there; wait for the first step.
        pull()
        while not lines:
            if (exe / "native_result.json").is_file() or clock() - (out / "wanted").stat().st_mtime > IDLE_SECONDS:
                return "no step was logged"
            sleep(tick)
            pull()
        xpos, xquat, info = load_motion(m, exe, live=True, physics=lines)
        geom = geometry(m, xpos[0], xquat[0], moving)
        vbytes, ibytes = geom[0], geom[1]
        write_atomic(out / "geom.bin.gz", gzip.compress(vbytes + ibytes, 6))
        write_atomic(out / "scene.json", json.dumps(scene_json(m, exe, moving, xpos[0], geom, info, live=True, xquat0=xquat[0]), ensure_ascii=False).encode())
        ended_at = None
        shown = -1
        last = None  # the previous tick's (xpos, xquat, info): Franka recomputes only the new frames
        while True:
            pull()
            ended = (exe / "native_result.json").is_file()
            if len(lines) != shown or ended:
                last = load_motion(m, exe, live=True, physics=lines, prev=last)
                xpos, xquat, info = last
                poses = np.concatenate([xpos[:, moving], xquat[:, moving]], axis=2).astype("<f4")
                write_atomic(out / "poses.bin", poses.tobytes())
                status = {"frames": info["frames"], "seconds_per_frame": info["seconds_per_frame"], "holds": info["holds"],
                          "ended": ended, "attempt": exe.parent.name, "execution": exe.name}
                write_atomic(out / "status.json", json.dumps(status).encode())
                shown = len(lines)
            now = clock()
            if ended and ended_at is None:
                ended_at = now
            if ended_at is not None and now - ended_at > AFTER_END_SECONDS:
                return "ended"
            if now - (out / "wanted").stat().st_mtime > IDLE_SECONDS:
                return "nobody is watching"
            if now - started > MAX_SECONDS:
                return "time limit"
            sleep(tick)
    finally:
        shutil.rmtree(out, ignore_errors=True)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--live":
        print("live 3D stopped:", follow(Path(sys.argv[2]), Path(sys.argv[3])), file=sys.stderr)
    elif len(sys.argv) == 3:
        export(Path(sys.argv[1]), Path(sys.argv[2]))
    else:
        sys.exit(__doc__)
