"""Per-(task, seed) success criteria extracted from the code the simulator scores with (standard eval-vs-native-success v1).

Runs in the simulator Python, on the scene a real run gets (worker create_env path, then reset). Nothing here is copied by
hand from RoboCasa: the requirement list is the set of success paths of the task's own ``_check_success`` (AST walk over
branches, loops, negations and assignments, with configuration branches such as ``self.behavior == 'open'`` decided on
this scene), every threshold is the bound argument / signature default of the helper that is actually called, plus the
numeric constants inside that helper's source, and every object / fixture is resolved to this seed's instance. The
AttentionBench layer (worker ``native_evaluation`` -> ``fixture_success.evaluate`` rule v2, the sink special case read by
``trusted_completion``) is read from those functions the same way.

What is hand-written is only the *wording* per helper (``HELPERS``): a Chinese sentence template and whether the check can
be seen in a video. A helper the registry does not know is still listed, with its source line, and flagged
``auto_described: false`` so the report can name it.

The result is Eval-only. It is never published to Dev (benchmarks/attention_harness/dev_native_criteria.py).
"""
from __future__ import annotations

import ast
import hashlib
import inspect
import json
import math
import textwrap
from pathlib import Path

SCHEMA = 'attentionbench.native-criteria.v1'
VISIBLE, COARSE, HIDDEN, STRUCT = 'visible', 'coarse', 'hidden', 'structural'
VIS_TEXT = {VISIBLE: '画面可见', COARSE: '画面只能粗看（精确阈值无法从画面确认）', HIDDEN: '画面看不出来',
            STRUCT: '代码结构条件，不用看画面'}
OPS = {ast.Lt: '<', ast.LtE: '<=', ast.Gt: '>', ast.GtE: '>=', ast.Eq: '==', ast.NotEq: '!=', ast.In: 'in', ast.NotIn: 'not in'}
NEG_OPS = {'<': '>=', '<=': '>', '>': '<=', '>=': '<', '==': '!=', '!=': '==', 'in': 'not in', 'not in': 'in'}


# ------------------------------------------------------------------ helper wording (the only hand-written part)
# key: '<defining class or module>.<function>'.  text(args, want) -> sentence.  vis: how much a video shows.
# 'gripper': the helper measures robots[0].eef_site_id["right"] (decided from the helper's source, not from this table).
def _o(a, k):
    return a.get(k, {}).get('label', a.get(k)) if isinstance(a.get(k), dict) else a.get(k)


HELPERS = {
    'object_utils.check_obj_in_receptacle': dict(
        vis=HIDDEN, why='要求物体与容器有物理接触，接触与否画面看不出来；水平距离阈值也只能粗看',
        text=lambda a, w: (f"{_o(a, 'obj_name')} 与 {_o(a, 'receptacle_name')} 有接触，且两者中心的水平距离 < {a['th_value']:.4f} m"
                           f"（{a['th_note']}）")),
    'object_utils.obj_inside_of': dict(
        vis=COARSE, why='区域边界和外扩量是精确数值',
        text=lambda a, w: (f"{_o(a, 'obj_name')} 的中心点落在 {_o(a, 'fixture_id')} 的内部区域内（partial_check=True，只看中心点）"
                           if a.get('partial_check') else
                           f"{_o(a, 'obj_name')} 的整个包围盒（8 个角点）都在 {_o(a, 'fixture_id')} 的内部区域内，每个方向最多允许超出 {a.get('th')} m")),
    'object_utils.gripper_obj_far': dict(
        vis=HIDDEN, why='物体是否已离开夹爪、夹爪到物体中心的精确距离，画面看不出来',
        text=lambda a, w: f"夹爪（末端 site）到 {_o(a, 'obj_name')} 中心的距离 > {a.get('th')} m（物体必须已经松开、手离开）"),
    'object_utils.gripper_fxtr_far': dict(
        vis=HIDDEN, why='夹爪到部件的精确距离画面看不出来',
        text=lambda a, w: f"夹爪（末端 site）到部件 {a.get('fixture_name')} 的距离 > {a.get('th')} m（手已离开）"),
    'object_utils.check_obj_upright': dict(
        vis=COARSE, why='15 度以内的倾斜画面只能粗看',
        text=lambda a, w: f"{_o(a, 'obj_name')} 保持竖直：绕 x、y 轴的倾角都 < {a.get('th')} 度"),
    'object_utils.check_obj_fixture_contact': dict(
        vis=HIDDEN, why='接触与否画面看不出来',
        text=lambda a, w: f"{_o(a, 'obj_name')} 与装置 {_o(a, 'fixture_name')} 有物理接触"),
    'Fixture.is_closed': dict(
        vis=COARSE, why='关闭阈值是归一化开度的精确数值',
        text=lambda a, w: (f"{_o(a, 'self')} 的每个门关节（{a.get('joints')}）归一化开度都 <= {a.get('th')}（完全关上）" if w else
                           f"{_o(a, 'self')} 至少有一个门关节开度 > {a.get('th')}")),
    'Fixture.is_open': dict(
        vis=COARSE, why='打开阈值是归一化开度的精确数值',
        text=lambda a, w: (f"{_o(a, 'self')} 的每个门关节（{a.get('joints')}）归一化开度都 >= {a.get('th')}" if w else
                           f"{_o(a, 'self')} 不算打开：至少有一个门关节（{a.get('joints')}）归一化开度 < {a.get('th')}")),
    'CoffeeMachine.check_receptacle_placement_for_pouring': dict(
        vis=COARSE, why='对准出水口的水平/高度阈值是厘米级的',
        text=lambda a, w: (f"{_o(a, 'obj_name')} 放在咖啡机 {_o(a, 'self')} 出水口下方：中心到出水口放置点水平距离 < {a.get('xy_thresh')} m，"
                           f"高度差 < {a.get('_z')} m")),
    'CoffeeMachine.gripper_button_far': dict(
        vis=HIDDEN, why='夹爪到按钮的精确距离画面看不出来',
        text=lambda a, w: f"夹爪（末端 site）到咖啡机 {_o(a, 'self')} 每个开始按钮的距离都 > {a.get('th')} m（按完后手已离开）"),
    'Microwave.gripper_button_far': dict(
        vis=HIDDEN, why='夹爪到按钮的精确距离画面看不出来',
        text=lambda a, w: f"夹爪（末端 site）到微波炉 {_o(a, 'self')} 的 {a.get('button')} 的距离 > {a.get('th')} m（按完后手已离开）"),
    'Stove.is_burner_on': dict(
        vis=COARSE, why='旋钮角度阈值是弧度精确值',
        text=lambda a, w: (f"灶台 {_o(a, 'self')} 的 {a.get('burner_loc')} 旋钮处于打开：{a.get('th')} <= |角度| <= 2π-0.35 rad" if w else
                           f"灶台 {_o(a, 'self')} 的 {a.get('burner_loc')} 旋钮处于关闭：角度（取模 2π 后）< {a.get('th')} rad 或 > 2π-0.35 rad")),
    'Stove.get_knobs_state': dict(vis=COARSE, why='', text=lambda a, w: f"灶台 {_o(a, 'self')} 的旋钮角度表"),
    'ToasterOven.check_rack_contact': dict(
        vis=HIDDEN, why='接触与否画面看不出来',
        text=lambda a, w: f"{_o(a, 'obj_name')} 与烤箱 {_o(a, 'self')} 第 {a.get('rack_level')} 层烤架（没有该层时退回第 0 层）有物理接触"),
    'ToasterOven.get_state': dict(vis=COARSE, why='', text=lambda a, w: f"烤箱 {_o(a, 'self')} 的状态"),
    'Blender.get_state': dict(
        vis=COARSE, why='盖子到位的距离阈值和 7 度竖直阈值画面只能粗看',
        text=lambda a, w: f"搅拌机 {_o(a, 'self')} 的状态"),
    'Microwave.get_state': dict(
        vis=HIDDEN, why='“已开启”是仿真器内部状态，由按压接触触发，画面看不出来',
        text=lambda a, w: f"微波炉 {_o(a, 'self')} 的状态"),
    'Drawer.get_door_state': dict(
        vis=COARSE, why='开度阈值是精确比例',
        text=lambda a, w: f"抽屉 {_o(a, 'self')} 的开度（滑轨位移 / (抽屉深度×0.55)，抽屉深度 {a.get('_depth')} m）"),
    '_xy_dist': dict(vis=COARSE, why='水平距离阈值是厘米级的',
                     text=lambda a, w: f"{_o(a, 'obj_name1')} 与 {_o(a, 'obj_name2')} 中心的水平距离"),
}

# State keys read off fixture get_state(): wording and visibility, with the fixture method that sets the key.
STATE_KEYS = {
    ('Blender', 'lid_on_blender'): ('盖子盖在搅拌机上（盖子到闭合位置的距离 < {_BLENDER_LID_POS_THRESH} m，且盖子竖直 7 度以内）', COARSE, 'update_state'),
    ('Blender', 'turned_on'): ('搅拌机已开启', HIDDEN, 'update_state'),
    ('Microwave', 'turned_on'): ('微波炉已开启：门关着时按到了开始按钮（门一打开就自动关机）', HIDDEN, 'update_state'),
    ('ToasterOven', 'time'): ('烤箱定时旋钮的值', COARSE, 'get_state'),
}
STATE_ATTRS = {
    ('CoffeeMachine', '_turned_on'): ('咖啡机已开启：开始按钮被夹爪按到过（一旦开启不会关）', HIDDEN, 'update_state'),
}

# AttentionBench rule v2 (fixture_success.evaluate) extra parts: wording + visibility, keyed by the parts[...] name in the code.
EXTRA_PARTS = {
    'mug_upright': ('杯子 obj 必须竖直：绕 x、y 轴倾角都 < {UPRIGHT_DEG} 度（AttentionBench 修正：上游接受侧躺的杯子）', COARSE),
    'started_with_mug_at_outlet': ('咖啡机开启的那一刻，杯子 obj 已经在出水口下方且竖直（AttentionBench 修正：先按按钮后放杯子不算）', HIDDEN),
    'door_closed': ('烤箱门必须关上：每个门关节归一化开度 <= {KEBAB_DOOR_CLOSED}（AttentionBench 修正：上游接受门开着 17–62%）', COARSE),
    'timer_set_with_door_closed_and_food_in': ('最后一次拧定时旋钮时，门是关着的，且两样食物都已在烤架上（AttentionBench 修正）', HIDDEN),
    'gripper_touching_head': ('两只手都不接触搅拌机头（松手后机头仍保持打开）', HIDDEN),
}


# ------------------------------------------------------------------ AST: success paths of _check_success
def _src(node):
    return ast.unparse(node)


def _static(test):
    """A configuration branch: no calls, only `self` attributes and constants (e.g. self.behavior == 'open')."""
    for n in ast.walk(test):
        if isinstance(n, ast.Call):
            return False
        if isinstance(n, ast.Name) and n.id != 'self':
            return False
    return True


class _State:
    def __init__(self, guards=(), assigns=None, loops=()):
        self.guards, self.assigns, self.loops = list(guards), dict(assigns or {}), tuple(loops)

    def copy(self, **kw):
        s = _State(self.guards, self.assigns, self.loops)
        for k, v in kw.items():
            setattr(s, k, v)
        return s


def _walk(stmts, st, k_normal, k_break, ctx):
    if not stmts:
        yield from k_normal(st)
        return
    s, rest = stmts[0], stmts[1:]

    def nxt(state):
        return _walk(rest, state, k_normal, k_break, ctx)

    if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name):
        value = ctx.assignment(s.value, st.assigns) if hasattr(ctx, 'assignment') else s.value
        yield from nxt(st.copy(assigns={**st.assigns, s.targets[0].id: (value, st.loops)}))
    elif isinstance(s, ast.If):
        if getattr(ctx, 'is_static', _static)(s.test):
            taken = bool(ctx.eval(s.test))
            ctx.branches.append(dict(test=_src(s.test), value=taken))
            yield from _walk(s.body if taken else s.orelse, st, nxt, k_break, ctx)
        else:
            yield from _walk(s.body, st.copy(guards=st.guards + [(s.test, True, st.loops)]), nxt, k_break, ctx)
            yield from _walk(s.orelse, st.copy(guards=st.guards + [(s.test, False, st.loops)]), nxt, k_break, ctx)
    elif isinstance(s, ast.For):
        loop = dict(id=len(ctx.loops), target=_src(s.target), iter=_src(s.iter), node=s.iter,
                    names=[n.id for n in ast.walk(s.target) if isinstance(n, ast.Name)])
        ctx.loops.append(loop)
        inner = st.copy(loops=st.loops + (loop['id'],))
        after = lambda state: nxt(state.copy(loops=st.loops))
        yield from _walk(s.body, inner, after, after, ctx)       # zero iterations is not a success path
    elif isinstance(s, ast.Break):
        yield from k_break(st)
    elif isinstance(s, ast.Return):
        yield st, s.value
    else:
        yield from nxt(st)


class _Ctx:
    def __init__(self, env, ns):
        self.env, self.ns, self.branches, self.loops = env, ns, [], []

    def eval(self, node):
        return eval(compile(ast.Expression(body=node), '<criteria>', 'eval'), dict(self.ns))


def _resolve(expr, assigns, depth=0):
    if isinstance(expr, ast.Name) and expr.id in assigns and depth < 20:
        return _resolve(assigns[expr.id][0], assigns, depth + 1)
    return expr


def _require(expr, want, assigns, out, adapter=None):
    """Flatten `expr must be `want`` into atoms. Returns False if the path is impossible (e.g. `return False`)."""
    e = _resolve(expr, assigns)
    if adapter is not None:
        e = adapter.expand(e, assigns)
    if isinstance(e, ast.Constant) and isinstance(e.value, bool):
        return e.value == want
    if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
        return _require(e.operand, not want, assigns, out, adapter)
    if isinstance(e, ast.BoolOp):
        conj = isinstance(e.op, ast.And) == want
        if conj:
            return all(_require(v, want, assigns, out, adapter) for v in e.values)
        groups = []
        for v in e.values:
            g = []
            if _require(v, want, assigns, g, adapter):
                groups.append(g)
        out.append(dict(kind='any', groups=groups))
        return bool(groups)
    if isinstance(e, ast.IfExp):
        if adapter is not None:
            groups = []
            for choice, branch in ((True, e.body), (False, e.orelse)):
                g = []
                if (_require(e.test, choice, assigns, g, adapter)
                        and _require(branch, want, assigns, g, adapter)):
                    groups.append(g)
            out.append(dict(kind='any', groups=groups))
            return bool(groups)
        out.append(dict(kind='atom', expr=e.test, want=True, assigns=assigns, note='（该条件在下式之前判断）'))
        return _require(e.body, want, assigns, out, adapter)
    out.append(dict(kind='atom', expr=e, want=want, assigns=assigns))
    return True


def success_paths(cls, env, ns):
    """[(atoms, ctx)] for every way _check_success can return true on this scene."""
    owner = next(k for k in cls.__mro__ if '_check_success' in k.__dict__)
    fn = ast.parse(textwrap.dedent(inspect.getsource(owner._check_success))).body[0]
    ctx = _Ctx(env, ns)
    return owner, fn, ctx, ast_success_paths(fn, ctx)


def ast_success_paths(fn, ctx):
    """Shared AST walk; an optional source/embodiment adapter leaves legacy output unchanged."""
    paths = []
    adapter = getattr(ctx, 'adapter', None)
    for st, value in _walk(fn.body, _State(), lambda s: iter(()), lambda s: iter(()), ctx):
        atoms = []
        ok = True
        for test, want, loops in st.guards:
            ok = ok and _require(test, want, st.assigns, atoms, adapter)
            for a in atoms:
                a.setdefault('loops', loops)
                a.setdefault('return_loops', st.loops)
        if value is not None:
            tail = []
            ok = ok and _require(value, True, st.assigns, tail, adapter)
            for a in tail:
                a.setdefault('loops', st.loops)
                a.setdefault('return_loops', st.loops)
            atoms += tail
        if ok:
            paths.append(atoms)
    return paths


# ------------------------------------------------------------------ atom -> structured item
def _numbers_in(fn):
    """Numeric constants in a helper's source, with the line they sit on (0 and 1 left out)."""
    try:
        src = textwrap.dedent(inspect.getsource(fn))
    except (OSError, TypeError):
        return []
    lines = src.splitlines()
    out = []
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float) and n.value not in (0, 1):
            out.append(dict(value=n.value, line=lines[n.lineno - 1].strip()))
    return out


def _owner_key(func):
    f = getattr(func, '__func__', func)
    qual = getattr(f, '__qualname__', getattr(f, '__name__', '?'))
    mod = getattr(f, '__module__', '') or ''
    if mod.endswith('object_utils'):
        return 'object_utils.' + f.__name__, f
    return qual, f


def _helper_key(qual):
    if qual in HELPERS:
        return qual
    tail = qual.split('.')[-1]
    for k in HELPERS:
        if k == tail or k.endswith('.' + tail) and k.split('.')[0] == qual.split('.')[0]:
            return k
    return '_xy_dist' if tail == '_xy_dist' else None


class Scene:
    """Names a seed's objects and fixtures."""

    def __init__(self, env):
        self.env = env
        self.objects = {}
        for c in env.object_cfgs:
            info = c.get('info', {}) or {}
            mjcf = str(info.get('mjcf_path', ''))
            model = Path(mjcf).parent.name if mjcf else None
            place = c.get('placement', {}) or {}
            fx = place.get('fixture')
            self.objects[c['name']] = dict(key=c['name'], category=str(info.get('cat', '')), model=model,
                                           start_fixture=getattr(fx, 'name', fx if isinstance(fx, str) else None))
        self.fixtures = {}

    def obj(self, key):
        o = self.objects.get(key)
        if not o:
            return dict(key=key, label=f'物体「{key}」')
        return dict(o, label=f"物体「{key}」（{o['category']}，模型 {o['model']}）")

    def fixture(self, f):
        from robocasa.models.fixtures import Fixture
        if not isinstance(f, Fixture):
            return None
        joints = list(getattr(f, 'door_joint_names', None) or [])
        d = dict(name=f.name, cls=type(f).__name__, label=f'{type(f).__name__}「{f.name}」')
        if joints:
            d['door_joints'] = joints
        self.fixtures[f.name] = d
        return d


def _value(ctx, node):
    try:
        return True, ctx.eval(node)
    except Exception:
        return False, _src(node)


def _jsonable(v):
    import numpy as np
    if isinstance(v, (bool, int, str)) or v is None:
        return v
    if isinstance(v, float):
        return round(v, 6)
    if isinstance(v, np.generic):
        return _jsonable(v.item())
    if isinstance(v, (list, tuple, np.ndarray)):
        return [_jsonable(x) for x in list(v)]
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    return str(v)


def _call_item(ctx, scene, call):
    """Resolve one helper call: function, bound arguments with defaults, instances, thresholds."""
    env = ctx.env
    ok, func = _value(ctx, call.func)
    if not ok or not callable(func):
        return dict(source=_src(call), helper=None)
    qual, raw = _owner_key(func)
    args, kwargs = [], {}
    for a in call.args:
        args.append(_value(ctx, a)[1])
    for kw in call.keywords:
        kwargs[kw.arg] = _value(ctx, kw.value)[1]
    try:
        bound = inspect.signature(func).bind(*args, **kwargs)
        bound.apply_defaults()
        params = dict(bound.arguments)
    except TypeError:
        params = dict(enumerate(args), **kwargs)
    shown = {}
    owner = getattr(func, '__self__', None)
    if owner is not None and owner is not env:
        shown['self'] = scene.fixture(owner) or str(owner)
    for k, v in params.items():
        if v is env:
            continue
        if k in ('obj_name', 'receptacle_name', 'obj_name1', 'obj_name2') and isinstance(v, str):
            shown[k] = scene.obj(v)
        elif k in ('fixture_id', 'fixture_name', 'fixture') and not isinstance(v, str):
            shown[k] = scene.fixture(v) or str(v)
        elif k == 'fixture_name' and isinstance(v, str) and getattr(env, 'get_fixture', None):
            try:
                shown[k] = scene.fixture(env.get_fixture(v)) or v
            except Exception:
                shown[k] = v
        else:
            shown[k] = _jsonable(v)
    src = ''
    try:
        src = inspect.getsource(raw)
    except (OSError, TypeError):
        pass
    item = dict(source=_src(call), helper=qual, args=shown, helper_constants=_numbers_in(raw),
                measures_native_right_gripper='eef_site_id["right"]' in src or 'gripper["right"]' in src)
    # Seed-specific derived thresholds, each guarded by the exact source expression it mirrors.
    if qual == 'object_utils.check_obj_in_receptacle':
        if shown.get('th') is None:
            guard = 'recep.horizontal_radius * 0.7'
            if guard in src:
                recep = env.objects[params['receptacle_name']]
                shown['th_value'] = float(recep.horizontal_radius) * 0.7
                shown['th_note'] = f"默认阈值 = 容器水平半径 {float(recep.horizontal_radius):.4f} m × 0.7"
            else:
                item['drift'] = guard
        else:
            shown['th_value'] = float(shown['th']); shown['th_note'] = '调用时给定'
    if qual.endswith(('is_closed', 'is_open')) and owner is not None:
        shown['joints'] = list(params.get('joint_names') or getattr(owner, 'door_joint_names', []) or [])
    if qual.endswith('check_receptacle_placement_for_pouring'):
        z = [c['value'] for c in item['helper_constants'] if 'obj_pos[2]' in c['line']]
        shown['_z'] = z[0] if z else '?'
    if qual.endswith('Drawer.get_door_state'):
        guard = 'self.size[1] * 0.55'
        if guard in src:
            shown['_depth'] = round(float(owner.size[1]), 4)
        else:
            item['drift'] = guard
    return item


def _first_call(node):
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            return n
    return None


def _definition_chain(expr, assigns):
    """Assignments a compare/attribute leans on, for the generic wording."""
    seen, out = set(), []
    stack = [expr]
    while stack:
        e = stack.pop()
        for n in ast.walk(e):
            if isinstance(n, ast.Name) and n.id in assigns and n.id not in seen:
                seen.add(n.id)
                out.append(f'{n.id} = {_src(assigns[n.id][0])}')
                stack.append(assigns[n.id][0])
    return out


def _generic(expr, want, item):
    """A comparison the wording table does not cover: the code itself, with the assignments it uses (still extracted)."""
    numeric = any(isinstance(n, ast.Constant) and type(n.value) in (int, float) and not isinstance(n.value, bool)
                  for n in ast.walk(expr))
    chain = f"，其中 {'; '.join(item['chain'])}" if item['chain'] else ''
    text = (f"数值条件 `{_src(expr)}` 必须{'成立' if want else '不成立'}{chain}" if numeric else
            f"代码条件 `{_src(expr)}` 必须{'成立' if want else '不成立'}{chain}")
    return dict(visibility=COARSE if numeric else STRUCT, auto_described=True, generic=True, text=text,
                why_not_visible='精确数值阈值画面看不出来' if numeric else '')


def _state_text(fixture, key, ctx):
    cls = type(fixture)
    for (cname, k), (text, vis, method) in STATE_KEYS.items():
        if k == key and any(c.__name__ == cname for c in cls.__mro__):
            consts = {}
            for name in ('_BLENDER_LID_POS_THRESH',):
                if '{' + name + '}' in text:
                    consts[name] = getattr(fixture, name, '?')
            src = inspect.getsource(getattr(cls, method))
            pressed = key == 'turned_on'          # set by a gripper press in update_state; the lid / timer keys are not
            return text.format(**consts), vis, _numbers_in(getattr(cls, method)), pressed and ('gripper["right"]' in src)
    return None


def describe_atom(ctx, scene, atom, rule_v2):
    env = ctx.env
    expr, want, assigns = atom['expr'], atom['want'], atom['assigns']
    item = dict(source=_src(expr), required=want, chain=_definition_chain(expr, assigns))
    if atom.get('note'):
        item['note'] = atom['note']
    loops_open = [l for l in atom.get('loops', ()) if l in atom.get('return_loops', ())]
    loops_closed = [l for l in atom.get('loops', ()) if l not in atom.get('return_loops', ())]
    quant = []
    for l in loops_open:
        L = ctx.loops[l]; quant.append(f"存在某个 {L['target']} ∈ {L['iter']} 使下式成立（同一个 {L['target']} 要同时满足本组里带这个前缀的条目）")
    for l in loops_closed:
        L = ctx.loops[l]; quant.append(f"对每个 {L['target']} ∈ {L['iter']} 都要成立")
    if quant:
        item['quantifier'] = quant
    e = expr
    op = const = None
    if isinstance(e, ast.Compare) and len(e.ops) == 1 and isinstance(e.comparators[0], ast.Constant):
        op, const = OPS.get(type(e.ops[0])), e.comparators[0].value
        if not want:
            op, want_eff = NEG_OPS.get(op, op), True
        lhs = _resolve(e.left, assigns)
        item['compare'] = dict(op=op, value=const)
        target = lhs
        loop = next((L for L in ctx.loops if isinstance(lhs, ast.Name) and lhs.id in L['names']), None)
        if loop is not None:
            base = next((n for n in ast.walk(loop['node']) if isinstance(n, ast.Name) and n.id in assigns), None)
            if base is not None:
                target = _resolve(base, assigns)
                item['per_value_of'] = loop['iter']
    else:
        target = e
    # what the compare/atom is about
    sub_key = None
    t = _resolve(target, assigns)
    if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant):
        sub_key = t.slice.value
        t = _resolve(t.value, assigns)
    call = t if isinstance(t, ast.Call) else None
    attr_state = None
    if call is None and isinstance(t, ast.Attribute):
        ok, fx = _value(ctx, t.value)
        if ok:
            for (cname, k), spec in STATE_ATTRS.items():
                if k == t.attr and any(c.__name__ == cname for c in type(fx).__mro__):
                    attr_state = (fx, spec)
    if call is None and attr_state is None:
        call = _first_call(t)
    if attr_state:
        fx, (text, vis, method) = attr_state
        src = inspect.getsource(getattr(type(fx), method))
        f = scene.fixture(fx)
        item.update(helper=f'{type(fx).__name__}.{t.attr}', args=dict(self=f), visibility=vis, auto_described=True,
                    helper_constants=_numbers_in(getattr(type(fx), method)),
                    text=f"{f['label'] if f else ''}：{text}" + ('' if want else '（必须不成立）'))
        if 'gripper["right"]' in src:
            item['press_by'] = 'either' if rule_v2 else 'native_right'
            item['text'] += '；任一只手按都算（AttentionBench 规则 v2）' if rule_v2 else '；只有 native right 夹爪（物理左臂）按才算'
        return item
    if call is None:
        item.update(helper=None, **_generic(expr, want, item))
        return item
    c = _call_item(ctx, scene, call)
    item.update({k: v for k, v in c.items() if k != 'source'})
    key = _helper_key(c.get('helper') or '')
    spec = HELPERS.get(key)
    if spec is None and isinstance(expr, ast.Compare):
        item.update(_generic(expr, want, item))
        return item
    if spec is None:
        item.update(visibility=HIDDEN, auto_described=False,
                    text=f"未识别的判定：`{item['source']}`" + (f"（其中 {'; '.join(item['chain'])}）" if item['chain'] else ''))
        return item
    base = spec['text'](c['args'], True)
    vis, why = spec['vis'], spec['why']
    if sub_key is not None:
        owner = getattr(_value(ctx, call.func)[1], '__self__', None)
        st = _state_text(owner, sub_key, ctx) if owner is not None else None
        if st:
            base = f"{base}：{st[0]}"; vis = st[1]; item['helper_constants'] = st[2]
            if st[3]:
                item['press_by'] = 'either' if rule_v2 else 'native_right'
        else:
            base = f"{base}中的 {sub_key}"
    if 'compare' in item:
        cmpop = item['compare']['op']
        each = '的每个值 ' if item.get('per_value_of') else ' '
        text = f"{base}{each}{cmpop} {item['compare']['value']}"
    else:
        neg = spec['text'](c['args'], False)
        text = base if want else (neg if neg != base else f'以下必须不成立：{base}')
    if c.get('measures_native_right_gripper') and key and 'far' in key:
        item['grippers'] = 'both' if rule_v2 else 'native_right'
        text += ('；两只手都必须满足（AttentionBench 规则 v2：任一只手还拿着或贴着都算失败）' if rule_v2 else
                 '；仿真器只量 native right 夹爪，也就是机器人的物理左臂（PHYSICAL_TO_NATIVE）')
    if item.get('press_by') == 'either':
        text += '；任一只手按都算'
    if c.get('drift'):
        item['auto_described'] = False
        text += f'（提取失败：源码里找不到 `{c["drift"]}`）'
    else:
        item['auto_described'] = True
    item.update(visibility=vis, why_not_visible=why if vis != VISIBLE else '', text=text)
    return item


# ------------------------------------------------------------------ AttentionBench layer
def rule_v2_extras(env):
    """parts[...] that fixture_success.evaluate adds for this env class, read from that function's AST."""
    from . import fixture_success as FS
    tree = ast.parse(textwrap.dedent(inspect.getsource(FS.evaluate)))
    name = type(env).__name__
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue
        t = node.test
        names = []
        if isinstance(t, ast.Compare) and isinstance(t.left, ast.Name) and t.left.id == 'name':
            comp = t.comparators[0]
            if isinstance(comp, ast.Constant):
                names = [comp.value]
            elif isinstance(comp, (ast.Tuple, ast.List)):
                names = [x.value for x in comp.elts if isinstance(x, ast.Constant)]
        if name not in names:
            continue
        for sub in ast.walk(node):
            if (isinstance(sub, ast.Subscript) and isinstance(sub.value, ast.Name) and sub.value.id == 'parts'
                    and isinstance(sub.slice, ast.Constant) and isinstance(sub.ctx, ast.Store)):
                key = sub.slice.value
                if key == 'door_fraction':
                    continue
                spec = EXTRA_PARTS.get(key)
                consts = dict(UPRIGHT_DEG=FS.UPRIGHT_DEG, KEBAB_DOOR_CLOSED=FS.KEBAB_DOOR_CLOSED)
                if spec:
                    found.append(dict(part=key, text=spec[0].format(**consts), visibility=spec[1], auto_described=True,
                                      required=key != 'gripper_touching_head'))
                else:
                    found.append(dict(part=key, text=f'未识别的 AttentionBench 附加条件：{key}', visibility=HIDDEN, auto_described=False))
    return found


def worker_alternatives(task_id):
    """Extra fields of worker.native_evaluation that trusted_completion also accepts as a success (sink: object_in_sink)."""
    from . import worker
    tree = ast.parse(textwrap.dedent(inspect.getsource(worker.native_evaluation)))
    try:
        from benchmarks.attention_harness import dev_agent_loop
        accepted = inspect.getsource(dev_agent_loop.trusted_completion)
    except Exception:
        accepted = ''
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue
        if not any(isinstance(n, ast.Constant) and n.value == task_id for n in ast.walk(node.test)):
            continue
        for st in node.body:
            if (isinstance(st, ast.Assign) and isinstance(st.targets[0], ast.Subscript)
                    and isinstance(st.targets[0].slice, ast.Constant) and not st.targets[0].slice.value.endswith('_source')):
                field = st.targets[0].slice.value
                call = next((n for n in ast.walk(st.value) if isinstance(n, ast.Call) and _src(n.func).endswith('obj_inside_of')), None)
                out.append(dict(field=field, condition_source=_src(st.value), counts_as_success=f"'{field}'" in accepted,
                                test=_src(node.test), call=call))
    return out


# ------------------------------------------------------------------ one scene
def build_env(task_id, seed):
    """The worker's create_env path (standard seed-screening 4.1): fixture tasks with scene_reset_seed and the R5 profile."""
    from benchmarks.attention_harness.dev_tasks import FIXTURE_TASKS, get_task
    from openarm365_dev_v2.environment import create_env
    from curobo_v2.fixture_interaction import PROFILE
    fixture = task_id in FIXTURE_TASKS and task_id != 'pick_place_counter_to_sink'
    official = (FIXTURE_TASKS[task_id] if fixture else get_task(task_id)).official_env
    env = create_env(official, robots='OpenArm365', seed=seed, obj_instance_split='pretrain',
                     **({'fixture_profile': PROFILE, 'scene_reset_seed': seed} if fixture else {}),
                     layout_and_style_ids=[(11, 34)], camera_widths=128, camera_heights=128, randomize_cameras=False,
                     generative_textures=None, control_freq=20, horizon=2400)
    env.reset()
    if fixture:
        from .fixture_success import install
        install(env)
    return env, fixture, official


def initial_verdict(env, task_id, fixture):
    """What the worker would report right after reset (native_evaluation, without running any step)."""
    from . import worker
    value = worker.native_evaluation(env, {'task_id': task_id, 'execution_settings': {'profile': 'criteria-check'}})
    try:
        from benchmarks.attention_harness.dev_agent_loop import trusted_completion  # noqa: F401
        scored = value.get('native_success') is True or value.get('object_in_sink') is True
    except Exception:
        scored = value.get('native_success') is True
    return dict(value, scored_success=scored)


def extract(task_id, seed, env=None):
    import numpy as np
    from robocasa.utils import object_utils as OU
    if env is None:
        env, fixture, official = build_env(task_id, seed)
    else:
        fixture, official = getattr(env, '_attentionbench_success', None) is not None, type(env).__name__
    rule_v2 = getattr(env, '_attentionbench_success', None)
    scene = Scene(env)
    owner, fn, ctx, paths = success_paths(type(env), env, {'self': env, 'env': env, 'OU': OU, 'object_utils': OU, 'np': np})
    groups = []
    for atoms in paths:
        items = []
        for a in atoms:
            if a['kind'] == 'any':
                items.append(dict(any_of=[[describe_atom(ctx, scene, x, rule_v2) for x in g if x['kind'] == 'atom'] for g in a['groups']]))
            else:
                items.append(describe_atom(ctx, scene, a, rule_v2))
        groups.append(dict(source='RoboCasa 原生成功判定', items=items))
    extras = rule_v2_extras(env) if rule_v2 else []
    alts = []
    for alt in worker_alternatives(task_id):
        if not alt['counts_as_success']:
            continue
        item = describe_atom(ctx, scene, dict(expr=alt['call'], want=True, assigns={}), rule_v2) if alt['call'] else \
            dict(text=alt['condition_source'], visibility=HIDDEN, auto_described=False)
        alts.append(dict(source=f"worker 另记的字段 {alt['field'].replace('object_in_sink', '物体在水槽内')}，run 的成功判定也接受", items=[item]))
    lang = (env.get_ep_meta() or {}).get('lang')
    src = inspect.getsource(owner._check_success)
    doc = dict(schema=SCHEMA, task_id=task_id, seed=seed, env_class=official, success_code_owner=owner.__name__,
               success_code_sha256=hashlib.sha256(src.encode()).hexdigest(),
               rule=rule_v2 or 'robocasa-native', instruction=lang,
               objects=[scene.obj(k) for k in scene.objects], fixtures=list(scene.fixtures.values()),
               config_branches=ctx.branches,
               success_paths=[dict(g, items=g['items'] + [dict(x) for x in extras]) for g in groups] + alts,
               extras_rule_v2=extras, initial=_jsonable(initial_verdict(env, task_id, fixture)))
    doc['complete'] = bool(groups) and all(_auto(i) for g in doc['success_paths'] for i in g['items'])
    doc['text'] = render(doc)
    return _jsonable(doc)


def _auto(item):
    if 'any_of' in item:
        return all(_auto(x) for g in item['any_of'] for x in g)
    return item.get('auto_described', False)


# ------------------------------------------------------------------ human-readable
def _line(i, item):
    if 'any_of' in item:
        parts = [' 并且 '.join(x['text'] for x in g) for g in item['any_of']]
        return f"{i}. 以下任一组成立：" + ' 或者 '.join(f'（{p}）' for p in parts) + '　[' + VIS_TEXT[HIDDEN] + ']'
    q = ('；'.join(item.get('quantifier', [])) + '：') if item.get('quantifier') else ''
    tag = VIS_TEXT[item.get('visibility', HIDDEN)]
    why = f"（{item['why_not_visible']}）" if item.get('why_not_visible') and item.get('visibility') != VISIBLE else ''
    flag = '' if item.get('auto_described', False) else '　【未能自动提取，Eval 必须按“无法确认”处理】'
    if item.get('required') is False and item.get('part') == 'gripper_touching_head':
        pass
    return f"{i}. {q}{item['text']}　[{tag}{why}]{flag}"


def render(doc):
    out = [f"# 成功条件说明：{doc['task_id']} / seed {doc['seed']}", '',
           f"仿真器判定：{doc['env_class']} 的成功判定函数（定义在 {doc['success_code_owner']}）" +
           (f" + AttentionBench 规则 {doc['rule']}" if doc['rule'] != 'robocasa-native' else '（无 AttentionBench 附加规则）'),
           f"任务指令（本 seed）：{doc.get('instruction') or '（无）'}", '', '## 本 seed 的物体和装置']
    for o in doc['objects']:
        out.append(f"- 「{o['key']}」：{o.get('category')}（模型 {o.get('model')}），开局放在 {o.get('start_fixture')}")
    for f in doc['fixtures']:
        out.append(f"- {f['label']}" + (f"，门关节 {f['door_joints']}" if f.get('door_joints') else ''))
    if doc['config_branches']:
        out.append('')
        out.append('本 seed 走的配置分支：' + '；'.join(f"`{b['test']}` = {b['value']}" for b in doc['config_branches']))
    for n, g in enumerate(doc['success_paths'], 1):
        out += ['', f"## 成功方式 {n}（{g['source']}）：以下全部满足才算成功" if len(doc['success_paths']) > 1 else
                '## 成功条件：以下全部满足才算成功']
        for i, item in enumerate(g['items'], 1):
            out.append(_line(i, item))
    if len(doc['success_paths']) > 1:
        out += ['', '满足上面任意一种成功方式，仿真器就判成功。']
    out += ['', '标注说明：[画面可见] 可以直接看画面判断；[画面只能粗看] 画面能看出大致是否满足，但精确阈值要靠日志里的数值；'
            '[画面看不出来] 只看画面无法确认（接触、物体是否离开夹爪、内部状态、精确距离），必须有日志里的数值证据，否则写“这一项从画面无法确认”并判不通过。']
    return '\n'.join(out) + '\n'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def extractor_sha256():
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


if __name__ == '__main__':
    import argparse
    import sys
    p = argparse.ArgumentParser()
    p.add_argument('task'); p.add_argument('seed', type=int)
    a = p.parse_args()
    try:
        d = extract(a.task, a.seed)
    except Exception as exc:
        import traceback
        d = dict(schema=SCHEMA, task_id=a.task, seed=a.seed, error=f'{type(exc).__name__}: {exc}', traceback=traceback.format_exc()[-2000:])
    sys.stdout.write('\n@@CRITERIA@@' + json.dumps(d, ensure_ascii=False) + '\n')
