"""Numbered overlay marks for the Franka task cards, projected into the 960x540 Overview picture.

Same shapes as OpenArm's manifest ``marks`` (``kind`` move/press/part, ``n``, ``circle``, ``region``, ``arrow``;
see scripts/attentionbench/task_picker_goals.derive_marks) so the picker draws them unchanged. Positions come
from the scene itself: a step's circle sits at the object (or button / door / knob) as it is at the start, a move
step's dashed region at the object's goal box (or a named fixture), both projected through the real
``robot0_agentview_center`` camera that rendered the pictures.
"""
from __future__ import annotations

import math
import re

import numpy as np

from .steps import STEPS

WIDTH, HEIGHT = 960, 540
CAMERA = 'robot0_agentview_center'
CIRCLED = '①②③④⑤⑥'


def _pictures():
    from scripts.attentionbench import task_picker_pictures as pictures
    return pictures


class Camera:
    """Pinhole projection of the render camera (MuJoCo cameras look along -z with y up)."""

    def __init__(self, env):
        model, data = env.sim.model, env.sim.data
        cid = model.camera_name2id(CAMERA)
        self.pos = np.array(data.cam_xpos[cid], float)
        self.rot = np.array(data.cam_xmat[cid], float).reshape(3, 3)
        self.focal = (HEIGHT / 2) / math.tan(math.radians(float(model.cam_fovy[cid])) / 2)

    def project(self, point):
        rel = self.rot.T @ (np.asarray(point, float) - self.pos)
        depth = -float(rel[2])
        if depth <= 1e-6:
            raise ValueError('point behind the camera')
        return [round(WIDTH / 2 + self.focal * float(rel[0]) / depth, 1),
                round(HEIGHT / 2 - self.focal * float(rel[1]) / depth, 1)]


def find_geom(env, fixture, *needles):
    """First visible geom of `fixture` whose name contains every needle."""
    model = env.sim.model
    prefix = fixture.name + '_'
    for gid in range(model.ngeom):
        name = (model.geom_id2name(gid) or '')
        if name.startswith(prefix) and model.geom_rgba[gid][3] > 0 and all(n in name[len(prefix):] for n in needles):
            return gid
    raise KeyError(f'no geom {needles} in {fixture.name}')


def obj_name(env, name):
    return env._CUTTING_MAP[env.food] if name == '$tool' else name


def corners(env, ref):
    """World corners of a reference: ('obj', name) | ('fx', attr) | ('geom', attr, needle...) | ('site', name)."""
    pictures = _pictures()
    kind = ref[0]
    if kind == 'obj':
        return pictures.object_corners(env, obj_name(env, ref[1]))
    if kind == 'fx':
        return pictures.fixture_corners(env, getattr(env, ref[1]))
    if kind == 'geom':
        needles = [env._goal_info[n[1:]] if n.startswith('$') else n for n in ref[2:]]
        return pictures.geom_corners(env, find_geom(env, getattr(env, ref[1]), *needles))
    if kind == 'site_of':
        name = getattr(env, ref[1]).naming_prefix + ref[2]
        p = np.array(env.sim.data.site_xpos[env.sim.model.site_name2id(name)], float)
        return pictures.box_corners(p, (0.08, 0.08, 0.03))
    raise ValueError(ref)


def grow(points, scale=1.6, pad=0.02):
    """OpenArm's goal box: the object's box a little larger, so the dashed outline frames it."""
    c = np.mean(points, axis=0)
    return [c + (p - c) * scale + np.sign(p - c) * pad for p in points]


def prepare(env, task_id):
    """Before the teleport: start-state corners for every step. None for tasks without steps."""
    steps = STEPS.get(task_id)
    if not steps:
        return None
    env._goal_info = dict(getattr(env, '_goal_info', {}), knob=getattr(env, 'knob', None))
    plan = []
    for step in steps:
        entry = dict(step=step, src=None, ref=step['src'] if step.get('src') else
                     (('obj', step['obj']) if step['kind'] == 'move' else step['at']))
        try:
            entry['src'] = corners(env, entry['ref'])
        except (KeyError, AttributeError):  # e.g. `$burner`, known only once the goal function has chosen
            pass
        plan.append(entry)
    return plan


def finish(env, plan, goal_reached):
    """After the teleport: dst corners and projection. Returns (marks, step_texts, sentence segments)."""
    if not plan:
        return None
    pictures, camera = _pictures(), Camera(env)
    marks = []
    for index, entry in enumerate(plan, 1):
        step = entry['step']
        if entry['src'] is None:
            try:
                entry['src'] = corners(env, entry['ref'])
            except (KeyError, AttributeError):
                entry['src'] = None
        mark = dict(kind=step['kind'])
        if step['kind'] == 'move':
            mark['object'] = obj_name(env, step['obj'])
        else:
            mark['part'] = '/'.join(str(x) for x in step['at'][1:])
        try:
            if entry['src'] is None:
                raise ValueError('unresolved')
            mark['circle'] = pictures.circle_of(camera, entry['src'], minimum=18 if step['kind'] == 'press' else 14)
            if not (0 <= mark['circle']['cx'] <= WIDTH and 0 <= mark['circle']['cy'] <= HEIGHT):
                raise ValueError('outside the picture')
            if step['kind'] == 'move':
                dst = None
                if step.get('dst'):
                    dst = corners(env, step['dst'])
                elif goal_reached:
                    dst = grow(corners(env, ('obj', step['obj'])))
                if dst is not None:
                    mark['region'] = pictures.region_of(camera, dst)
                    pts = mark['region']['points']
                    mark['arrow'] = [mark['circle']['cx'], mark['circle']['cy'],
                                     round(sum(p[0] for p in pts) / len(pts), 1),
                                     round(sum(p[1] for p in pts) / len(pts), 1)]
        except (ValueError, KeyError, AttributeError):
            # Behind the camera (the Overview picture does not show it): the step keeps its number, no drawing.
            mark.pop('circle', None)
            mark.pop('region', None)
            mark.pop('arrow', None)
        if len(plan) > 1:
            mark['n'] = index
        marks.append(mark)
    return marks


MARKUP = re.compile(r'\[([ob]):([^\]]+)\]')


def segments(text):
    out, last = [], 0
    for m in MARKUP.finditer(text):
        if m.start() > last:
            out.append(dict(text=text[last:m.start()]))
        out.append(dict(text=m.group(2), mark=m.group(1)))
        last = m.end()
    if last < len(text):
        out.append(dict(text=text[last:]))
    return out


def plain(text):
    return MARKUP.sub(lambda m: m.group(2), text)


def texts(task_id):
    """(step list for the card, sentence segments with ① ②); the sentence is None for a single step."""
    steps = STEPS[task_id]
    plains = [plain(s['text']) for s in steps]
    if len(steps) < 2:
        return plains, None
    parts = []
    for i, s in enumerate(steps):
        t = s['text'] if i == 0 else re.sub(r'^(\[[ob]:)?([A-Z])', lambda m: (m.group(1) or '') + m.group(2).lower(), s['text'])
        parts.append(f'{CIRCLED[i]} {t}')
    return plains, segments(', '.join(parts) + '.')
