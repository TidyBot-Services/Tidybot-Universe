"""Source-only Franka adapter for OpenArm's native-criteria AST walker and Eval document.

No RoboCasa imports, environment construction, success calls, or scene screening here.
Sampling captures only names/configuration, never a success verdict or dynamic task state.
Unknown syntax/bindings remain explicit unconfirmed conditions, with official source.
"""
from __future__ import annotations

import ast
from copy import deepcopy
from functools import lru_cache
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

from openarm365_dev_v2 import native_criteria as core
from .registry import TASKS_BY_ENV

# Configuration, not evolving success state. In particular never freeze washed_time,
# success_time, toaster_on, contact timers, etc. from their reset-time values.
CONFIG_ATTRS = {'behavior', 'food', 'choice', 'knob', 'should_pull', 'num_fruit',
                'target_pos', 'target_ori'}
MARKER = 'not extractable'


def source_root():
    spec = importlib.util.find_spec('robocasa')
    if spec is None or not spec.origin:
        raise FileNotFoundError('RoboCasa source package is not installed in this Python')
    return Path(spec.origin).parent


class Sources:
    """AST definitions and C3 inheritance, without executing package/class bodies."""
    def __init__(self, root):
        self.root = Path(root)
        self.classes, self.functions, self.ambiguous = {}, {}, set()
        exports = {}
        for node in ast.parse((self.root / '__init__.py').read_text()).body:
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith('robocasa.'):
                for alias in node.names:
                    exports[alias.name] = self.root.joinpath(*node.module.split('.')[1:]).with_suffix('.py')
        for folder in ('environments', 'models/fixtures'):
            for path in sorted((self.root / folder).rglob('*.py')):
                for node in ast.parse(path.read_text()).body:
                    if isinstance(node, ast.ClassDef):
                        if node.name in self.classes:
                            exported = exports.get(node.name)
                            if exported == self.classes[node.name][1]:
                                continue
                            if exported != path:
                                self.ambiguous.add(node.name)
                                continue
                        self.classes[node.name] = (node, path)
        path = self.root / 'utils/object_utils.py'
        for node in ast.parse(path.read_text()).body:
            if isinstance(node, ast.FunctionDef):
                self.functions[node.name] = (node, path)

    @lru_cache(None)
    def mro(self, name):
        if name in self.ambiguous:
            raise ValueError('ambiguous RoboCasa class: ' + name)
        if name not in self.classes:
            return (name,)
        bases = [ast.unparse(b).split('.')[-1] for b in self.classes[name][0].bases]
        seqs = [list(self.mro(b)) for b in bases] + [bases[:]]
        out = [name]
        while any(seqs):
            seqs = [s for s in seqs if s]
            head = next((s[0] for s in seqs if not any(s[0] in t[1:] for t in seqs)), None)
            if head is None:
                raise ValueError('unresolved C3 inheritance: ' + name)
            out.append(head)
            for seq in seqs:
                if seq[0] == head:
                    seq.pop(0)
        return tuple(out)

    def method(self, cls, method):
        for owner in self.mro(cls):
            if owner not in self.classes:
                continue
            node, path = self.classes[owner]
            for fn in node.body:
                if isinstance(fn, ast.FunctionDef) and fn.name == method:
                    return owner, fn, path
        raise LookupError(f'official method unavailable: {cls}.{method}')

    def function(self, call, ctx):
        if not isinstance(call.func, ast.Attribute):
            raise LookupError('local/builtin callable: ' + ast.unparse(call.func))
        if ast.unparse(call.func.value) in ('OU', 'object_utils'):
            fn, path = self.functions[call.func.attr]
            return 'object_utils.' + fn.name, fn, path, None
        receiver = ctx.value(call.func.value)
        if receiver is ctx.env:
            cls = ctx.env_class
        elif isinstance(receiver, SimpleNamespace) and getattr(receiver, '_fixture', False):
            cls = receiver.cls
        else:
            raise LookupError('unresolved helper receiver: ' + ast.unparse(call.func.value))
        owner, fn, path = self.method(cls, call.func.attr)
        return owner + '.' + fn.name, fn, path, receiver


@lru_cache(4)
def sources(root):
    return Sources(root)


def _namespace(value):
    if isinstance(value, dict):
        if value.get('_fixture'):
            return SimpleNamespace(**{k: _namespace(v) for k, v in value.items()})
        return {k: _namespace(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_namespace(v) for v in value]
    return value


def snapshot(env):
    """Small serializable scene binding receipt, callable after an ordinary reset.

    This reads configuration and model identities only. It never calls _check_success
    or any helper whose result is an episode-state predicate.
    """
    def plain(value):
        if hasattr(value, 'tolist'):
            value = value.tolist()
        if value is None or type(value) in (str, int, float, bool):
            return value
        if isinstance(value, (tuple, list)):
            return [plain(v) for v in value]
        if isinstance(value, dict):
            return {str(k): plain(v) for k, v in value.items()}
        raise TypeError(type(value).__name__)

    attrs, errors = {}, []
    for key in CONFIG_ATTRS:
        if hasattr(env, key):
            try:
                attrs[key] = plain(getattr(env, key))
            except TypeError:
                errors.append('scene configuration not serializable: ' + key)
    for cls in type(env).__mro__:
        for key, value in vars(cls).items():
            if key.isupper() and key not in attrs:
                try:
                    attrs[key] = plain(value)
                except TypeError:
                    pass
    fixtures = {}
    for key, fixture in vars(env).items():
        if not any(base.__name__ == 'Fixture' for base in type(fixture).__mro__):
            continue
        data = dict(_fixture=True, cls=type(fixture).__name__, name=fixture.name)
        for field in ('size', 'door_joint_names', 'burner_sites', '_BLENDER_LID_POS_THRESH'):
            try:
                data[field] = plain(getattr(fixture, field))
            except (AttributeError, TypeError):
                pass
        lid = getattr(fixture, 'blender_lid', None)
        if lid is not None:
            data['blender_lid'] = dict(_fixture=True, cls=type(lid).__name__, name=lid.name)
        fixtures[key] = data
    objects = {}
    for key, obj in env.objects.items():
        objects[key] = dict(name=obj.name)
        try:
            objects[key]['horizontal_radius'] = float(obj.horizontal_radius)
        except (TypeError, ValueError, AttributeError):
            errors.append('scene object radius unavailable: ' + key)
    return dict(config=attrs, fixture_attrs=fixtures, objects=objects, not_extractable=errors)


class Context(core._Ctx):
    """Read-only scene evaluator; only literal/configuration expressions can execute."""
    def __init__(self, record, index):
        binding = record.get('criteria_scene', {})
        meta = record.get('ep_meta', {})
        attrs = dict(binding.get('config', {}))
        fixtures = dict(binding.get('fixture_attrs', {}))
        for key, name in meta.get('fixture_refs', {}).items():
            if key not in fixtures:
                fixtures[key] = dict(_fixture=True, name=name,
                                     cls=meta.get('fixtures', {}).get(name, {}).get('cls', 'Fixture'))
        attrs.update({k: _namespace(v) for k, v in fixtures.items()})
        attrs['objects'] = {k: SimpleNamespace(**v) for k, v in binding.get('objects', {}).items()}
        env = SimpleNamespace(**attrs)
        super().__init__(env, {'self': env, 'env': env, 'len': len, 'range': range})
        self.adapter = self
        self.index, self.env_class = index, record['task_env_name']
        self.issues, self.dependencies = [], {}
        for error in binding.get('not_extractable', []):
            self.issue(error)
        self.scene = core.Scene(SimpleNamespace(object_cfgs=meta.get('object_cfgs', [])))
        self.fixture_attrs = fixtures
        self.objects = binding.get('objects', {})
        self.known_state = set()
        for base in index.mro(self.env_class):
            if base in index.classes and base != 'Kitchen':
                for node in ast.walk(index.classes[base][0]):
                    if (isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
                            and isinstance(node.value, ast.Name) and node.value.id == 'self'):
                        self.known_state.add(node.attr)
        for f in fixtures.values():
            self.fixture(_namespace(f))

    def issue(self, reason):
        if reason not in self.issues:
            self.issues.append(reason)

    def value(self, node):
        # No helper/simulator calls, imports, arbitrary builtins, or dynamic state.
        for n in ast.walk(node):
            if isinstance(n, ast.Call) and not (isinstance(n.func, ast.Name) and n.func.id in ('len', 'range')):
                raise ValueError('non-configuration call: ' + ast.unparse(n))
            if isinstance(n, (ast.Lambda, ast.NamedExpr)):
                raise ValueError('unsupported configuration expression')
            if isinstance(n, ast.Attribute) and n.attr.startswith('__'):
                raise ValueError('private Python attribute')
        return eval(compile(ast.fix_missing_locations(ast.Expression(node)), '<criteria-scene>', 'eval'),
                    {'__builtins__': {}}, self.ns)

    eval = value

    def is_static(self, test):
        if not core._static(test):
            return False
        for n in ast.walk(test):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == 'self':
                if n.attr not in CONFIG_ATTRS and not n.attr.isupper():
                    return False
        try:
            self.value(test)
            return True
        except (ValueError, AttributeError, KeyError, TypeError, IndexError, NameError):
            self.issue('scene configuration unavailable: ' + ast.unparse(test))
            return False

    def fixture(self, f):
        if not isinstance(f, SimpleNamespace) or not getattr(f, '_fixture', False):
            return None
        value = dict(name=f.name, cls=f.cls, label=f'{f.cls}「{f.name}」')
        if getattr(f, 'door_joint_names', None):
            value['door_joints'] = f.door_joint_names
        self.scene.fixtures[f.name] = value
        return value

    def expand(self, expr, assigns):
        # OpenArm's walker owns branching/negation/loop semantics. This front end
        # only lowers literal all/any/comprehensions and scene-config ternaries.
        ctx = self
        class Expand(ast.NodeTransformer):
            def visit_IfExp(self, node):
                node = self.generic_visit(deepcopy(node))
                try:
                    return node.body if ctx.value(_substitute(node.test, assigns)) else node.orelse
                except Exception:
                    return node

            def visit_Call(self, node):
                if isinstance(node.func, ast.Name) and node.func.id in ('all', 'any') and len(node.args) == 1:
                    arg = core._resolve(node.args[0], assigns)
                    values = None
                    if isinstance(arg, (ast.List, ast.Tuple)):
                        values = arg.elts
                    elif isinstance(arg, (ast.ListComp, ast.GeneratorExp)) and len(arg.generators) == 1:
                        gen = arg.generators[0]
                        try:
                            if gen.ifs or not isinstance(gen.target, ast.Name):
                                raise ValueError('unsupported comprehension')
                            def quantify(seq):
                                seq = _substitute(seq, assigns)
                                if isinstance(seq, ast.IfExp):
                                    return ast.IfExp(test=seq.test, body=quantify(seq.body), orelse=quantify(seq.orelse))
                                if isinstance(seq, ast.BinOp) and isinstance(seq.op, ast.Add):
                                    return ast.BoolOp(op=ast.And() if node.func.id == 'all' else ast.Or(),
                                                      values=[quantify(seq.left), quantify(seq.right)])
                                if isinstance(seq, (ast.List, ast.Tuple)):
                                    elements = seq.elts
                                else:
                                    elements = [ast.Constant(value=v) for v in ctx.value(seq)]
                                if len(elements) > 100:
                                    raise ValueError('comprehension too large')
                                terms = []
                                for element in elements:
                                    class Substitute(ast.NodeTransformer):
                                        def visit_Name(self, n):
                                            return deepcopy(element) if n.id == gen.target.id else n
                                    terms.append(self.visit(Substitute().visit(deepcopy(arg.elt))))
                                if not terms:
                                    return ast.Constant(value=node.func.id == 'all')
                                return terms[0] if len(terms) == 1 else ast.BoolOp(
                                    op=ast.And() if node.func.id == 'all' else ast.Or(), values=terms)
                            return quantify(gen.iter)
                        except Exception:
                            ctx.issue('comprehension iterable not resolved: ' + ast.unparse(arg))
                    if values is not None:
                        if not values:
                            return ast.Constant(value=node.func.id == 'all')
                        values = [self.visit(v) for v in values]
                        return values[0] if len(values) == 1 else ast.BoolOp(
                            op=ast.And() if node.func.id == 'all' else ast.Or(), values=values)
                return self.generic_visit(deepcopy(node))
        return Expand().visit(deepcopy(expr))

    def assignment(self, expr, assigns):
        return self.expand(_substitute(expr, assigns), {})

    def lower(self, fn):
        """Lower finite loops/list accumulators to scalar AST for the shared walker.

        Merging simple assignment branches avoids exponential success paths for
        composite counting tasks. Loops with break keep the shared quantifier walk.
        """
        ctx = self
        class Lower(ast.NodeTransformer):
            def __init__(self):
                self.literals = {}

            def visit_Assign(self, node):
                if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                    try:
                        self.literals[node.targets[0].id] = ast.literal_eval(node.value)
                    except (ValueError, TypeError):
                        self.literals.pop(node.targets[0].id, None)
                return node

            def visit_AugAssign(self, node):
                if isinstance(node.target, ast.Name):
                    return ast.Assign(targets=[node.target], value=ast.BinOp(
                        left=ast.Name(id=node.target.id, ctx=ast.Load()), op=node.op, right=node.value))
                return node

            def visit_Expr(self, node):
                call = node.value
                if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                        and isinstance(call.func.value, ast.Name) and call.func.attr == 'append'
                        and len(call.args) == 1 and not call.keywords):
                    name = call.func.value.id
                    return ast.Assign(targets=[ast.Name(id=name, ctx=ast.Store())], value=ast.BinOp(
                        left=ast.Name(id=name, ctx=ast.Load()), op=ast.Add(),
                        right=ast.List(elts=call.args, ctx=ast.Load())))
                return node

            def visit_If(self, node):
                node = self.generic_visit(node)
                if (node.body and all(isinstance(n, ast.Assign) and len(n.targets) == 1
                                      and isinstance(n.targets[0], ast.Name) for n in node.body + node.orelse)
                        and not ctx.is_static(node.test)):
                    names = list(dict.fromkeys(n.targets[0].id for n in node.body + node.orelse))
                    branches = []
                    for branch in (node.body, node.orelse):
                        values = {}
                        for n in branch:
                            values[n.targets[0].id] = (_substitute(n.value, values), ())
                        branches.append(values)
                    return [ast.Assign(targets=[ast.Name(id=name, ctx=ast.Store())], value=ast.IfExp(
                        test=deepcopy(node.test), body=branches[0].get(name, (ast.Name(id=name, ctx=ast.Load()),))[0],
                        orelse=branches[1].get(name, (ast.Name(id=name, ctx=ast.Load()),))[0])) for name in names]
                return node

            def visit_For(self, node):
                if isinstance(node.target, ast.Name) and not any(isinstance(n, ast.Break) for n in ast.walk(node)):
                    try:
                        iterable = ast.literal_eval(node.iter) if not isinstance(node.iter, ast.Name) else self.literals[node.iter.id]
                        if not isinstance(iterable, (tuple, list)) or len(iterable) > 100:
                            raise ValueError('not a finite literal loop')
                        out = []
                        for value in iterable:
                            class Replace(ast.NodeTransformer):
                                def visit_Name(self, n):
                                    return ast.Constant(value=value) if n.id == node.target.id else n
                            for stmt in node.body:
                                lowered = self.visit(Replace().visit(deepcopy(stmt)))
                                out.extend(lowered if isinstance(lowered, list) else [lowered])
                        return out + node.orelse
                    except (ValueError, TypeError, KeyError):
                        pass
                return self.generic_visit(node)
        return ast.fix_missing_locations(Lower().visit(deepcopy(fn)))

    def dependency(self, qual, fn, path):
        if qual in self.dependencies:
            return
        source = ast.unparse(fn)
        self.dependencies[qual] = dict(source=source, file=str(path.relative_to(self.index.root)),
                                       sha256=hashlib.sha256(source.encode()).hexdigest())
        # State readers often just return a field set in update_state. Include
        # that official implementation and same-class helper calls as evidence
        # definitions, never as observed state or a verdict.
        cls = qual.split('.')[0]
        for node in ast.walk(fn):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if isinstance(node.func.value, ast.Name) and node.func.value.id == 'self':
                    try:
                        owner, child, file = self.index.method(cls, node.func.attr)
                        self.dependency(owner + '.' + child.name, child, file)
                    except LookupError:
                        pass
        if fn.name in ('get_state', 'get_handle_state'):
            try:
                owner, child, file = self.index.method(cls, 'update_state')
                self.dependency(owner + '.update_state', child, file)
            except LookupError:
                pass

    def bound_call(self, call):
        qual, fn, path, receiver = self.index.function(call, self)
        self.dependency(qual, fn, path)
        names = [a.arg for a in (*fn.args.posonlyargs, *fn.args.args)]
        defaults = dict(zip(names[len(names)-len(fn.args.defaults):], fn.args.defaults))
        params = dict(defaults)
        if receiver is not None:
            names = names[1:]  # bound self
        if len(call.args) > len(names) or any(k.arg is None for k in call.keywords):
            raise ValueError('helper signature cannot be bound: ' + ast.unparse(call))
        params.update(zip(names, call.args))
        params.update({k.arg: k.value for k in call.keywords})
        required = set(names) - set(params)
        if required:
            raise ValueError('required helper arguments unavailable: ' + ', '.join(sorted(required)))
        shown = {}
        if receiver is not None and receiver is not self.env:
            shown['self'] = self.fixture(receiver)
        for name, expr in params.items():
            if name in ('self', 'env'):
                continue
            try:
                value = self.value(expr)
            except Exception:
                value = ast.unparse(expr)
                # A loop variable has a precise quantifier, but must retain its
                # binding instead of pretending its spelling is an object name.
                loop = next((l for l in self.loops if value in l['names']), None)
                if loop:
                    value = f"{value} ∈ {loop['iter']}"
                else:
                    self.issue('helper argument not resolved: ' + ast.unparse(expr))
            if name in ('obj_name', 'receptacle_name', 'obj_name1', 'obj_name2') and isinstance(value, str):
                if value not in self.scene.objects and ' ∈ ' not in value:
                    self.issue('scene object identity not resolved: ' + value)
                value = self.scene.obj(value)
            elif value is self.env:
                value = 'env (this PandaOmron scene)'
            elif isinstance(value, SimpleNamespace):
                value = self.fixture(value)
            shown[name] = value
        constants = [dict(value=n.value, line=ast.unparse(n)) for n in ast.walk(fn)
                     if isinstance(n, ast.Constant) and type(n.value) in (int, float) and n.value not in (0, 1)]
        item = dict(helper=qual, args=shown, helper_constants=constants, helper_source=ast.unparse(fn))
        if qual == 'object_utils.check_obj_in_receptacle':
            th = shown.get('th')
            if th is None:
                recep = shown['receptacle_name']['key']
                radius = self.objects.get(recep, {}).get('horizontal_radius')
                if radius is None or 'recep.horizontal_radius * 0.7' not in ast.unparse(fn):
                    raise ValueError('scene receptacle radius/default formula unavailable: ' + recep)
                shown.update(th_value=radius * .7, th_note=f'容器水平半径 {radius} m × 0.7')
            else:
                shown.update(th_value=th, th_note='调用时给定')
        if fn.name in ('is_open', 'is_closed'):
            shown['joints'] = getattr(receiver, 'door_joint_names', [])
        if fn.name == 'check_receptacle_placement_for_pouring':
            z = [n.value for n in ast.walk(fn) if isinstance(n, ast.Compare)
                 and 'obj_pos[2]' in ast.unparse(n) for n in n.comparators if isinstance(n, ast.Constant)]
            shown['_z'] = z[0] if z else '?'
            if not z:
                self.issue('pouring height threshold not extractable')
        if qual == 'Drawer.get_door_state':
            shown['_depth'] = getattr(receiver, 'size', [None, None])[1]
        return item


def _substitute(expr, assigns):
    """Resolve nested assignment references too (helper arguments and arithmetic)."""
    class Substitute(ast.NodeTransformer):
        def __init__(self):
            self.active = set()
        def visit_Name(self, node):
            if node.id not in assigns or node.id in self.active:
                return node
            self.active.add(node.id)
            out = self.visit(deepcopy(assigns[node.id][0]))
            self.active.remove(node.id)
            return out
    return Substitute().visit(deepcopy(expr))


def _describe(ctx, atom):
    if atom['kind'] == 'any':
        groups = [[_describe(ctx, a) for a in g] for g in atom['groups']]
        return dict(any_of=groups, text='以下任一组成立：' + ' 或者 '.join(
            '（' + ' 并且 '.join(i['text'] for i in g) + '）' for g in groups))
    expr = _substitute(atom['expr'], atom['assigns'])
    item = dict(source=ast.unparse(expr), required=atom['want'], visibility=core.HIDDEN,
                auto_described=True, chain=core._definition_chain(atom['expr'], atom['assigns']))
    item['text'] = f"代码条件 `{item['source']}` 必须{'成立' if atom['want'] else '不成立'}"
    loop_calls = []
    for loop_id in atom.get('loops', ()):
        loop = ctx.loops[loop_id]
        iterable = _substitute(loop['node'], atom['assigns'])
        loop_calls.extend(n for n in ast.walk(iterable) if isinstance(n, ast.Call)
                          and not (isinstance(n.func, ast.Attribute) and n.func.attr in ('values', 'items', 'keys')))
        quant = '存在同一个' if loop_id in atom.get('return_loops', ()) else '对每个'
        item.setdefault('quantifier', []).append(f"{quant} {loop['target']} ∈ {ast.unparse(iterable)}")
    calls = [n for n in ast.walk(expr) if isinstance(n, ast.Call)] + loop_calls
    bindings = []
    for call in calls:
        try:
            detail = ctx.bound_call(call)
            bindings.append(detail)
        except Exception as exc:
            # Numeric operations/builtins are readable as code. Local helpers and
            # unresolved receivers are not silently treated as understood.
            if isinstance(call.func, ast.Attribute) and ast.unparse(call.func.value).startswith(('np', 'T')):
                continue
            if isinstance(call.func, ast.Name) and call.func.id in ('max', 'min', 'len', 'all', 'any', 'set', 'range'):
                continue
            ctx.issue(str(exc))
    if bindings:
        item['helper_bindings'] = bindings
        if isinstance(expr, ast.Call) and len(bindings) == 1:
            detail = bindings[0]
            spec = core.HELPERS.get(core._helper_key(detail['helper']))
            if spec:
                try:
                    text = spec['text'](detail['args'], atom['want'])
                    if not atom['want'] and text == spec['text'](detail['args'], True):
                        text = '以下必须不成立：' + text
                    item.update(detail, text=text, visibility=spec['vis'], why_not_visible=spec['why'])
                except (KeyError, TypeError, ValueError) as exc:
                    ctx.issue('helper wording/bindings not extractable: ' + detail['helper'] + ': ' + str(exc))
            else:
                item['text'] += '；参数（含官方默认值）：' + json.dumps(detail['args'], ensure_ascii=False)
        else:
            item['text'] += '；调用参数（含官方默认值）：' + json.dumps(
                [{k: b[k] for k in ('helper', 'args')} for b in bindings], ensure_ascii=False)
    # Histories/state are deliberately not resolved to reset-time booleans.
    for node in ast.walk(expr):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == 'self':
            if (node.attr not in vars(ctx.env) and node.attr not in ('sim', 'obj_body_id', 'objects')
                    and not (node.attr in ctx.known_state and node.attr not in CONFIG_ATTRS)):
                try:
                    ctx.index.method(ctx.env_class, node.attr)
                except LookupError:
                    ctx.issue('dynamic state/config binding not extractable: self.' + node.attr)
    return item


def extract(record, *, root=None):
    """One document for this exact recorded pretrain scene; no native success verdict."""
    task = TASKS_BY_ENV[record['task_env_name']]
    doc = dict(schema=core.SCHEMA, embodiment='franka', task_id=task.id,
               seed=record['base_seed'], scene_index=record['index'], env_class=task.env_name,
               success_code_owner=task.env_name, rule='robocasa-native', instruction=record['instruction'],
               objects=[], fixtures=[], config_branches=[], success_paths=[], extras_rule_v2=[])
    issues = []
    try:
        index = sources(str(Path(root) if root is not None else source_root()))
        owner, fn, path = index.method(task.env_name, '_check_success')
        ctx = Context(record, index)
        ctx.dependency(owner + '._check_success', fn, path)
        # The legacy walker deliberately supports only scalar local assignments.
        # Never claim completeness for mutations/state updates it cannot model.
        lowered = ctx.lower(fn)
        for node in ast.walk(lowered):
            if isinstance(node, ast.AugAssign) or (isinstance(node, ast.Assign) and
                    any(not isinstance(t, ast.Name) for t in node.targets)):
                ctx.issue('state/mutation not extractable: ' + ast.unparse(node))
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                ctx.issue('mutation/call statement not extractable: ' + ast.unparse(node))
            if isinstance(node, ast.FunctionDef) and node is not lowered:
                ctx.issue('nested local helper not extractable: ' + node.name)
                ctx.dependency(owner + '._check_success.' + node.name, node, path)
        paths = core.ast_success_paths(lowered, ctx)
        groups = [dict(source='RoboCasa 原生成功判定', items=[_describe(ctx, a) for a in atoms]) for atoms in paths]
        # Include supporting task methods, including history updates, so incomplete
        # items have their actual implementation beside the honest marker.
        for base in index.mro(task.env_name):
            if base == 'Kitchen' or base not in index.classes:
                continue
            cls, file = index.classes[base]
            for method in cls.body:
                if isinstance(method, ast.FunctionDef) and method.name not in ('__init__', '_check_success'):
                    if method.name == 'update_state' or method.name.startswith(('_check_', '_post_action', '_update')):
                        ctx.dependency(base + '.' + method.name, method, file)
        issues = ctx.issues
        doc.update(success_code_owner=owner, success_code_sha256=ctx.dependencies[owner+'._check_success']['sha256'],
                   success_paths=groups, objects=[ctx.scene.obj(k) for k in ctx.scene.objects],
                   fixtures=list(ctx.scene.fixtures.values()), config_branches=ctx.branches,
                   scene_configuration=record.get('criteria_scene', {}).get('config', {}),
                   source_dependencies=ctx.dependencies)
    except Exception as exc:
        issues.append(f'{type(exc).__name__}: {exc}')
    if not doc['success_paths']:
        issues.append('no complete success-return path extracted')
        doc['success_paths'] = [dict(source='RoboCasa 原生成功判定', items=[])]
    if issues:
        marker = dict(text='not extractable（未能自动提取）：' + '; '.join(issues),
                      visibility=core.HIDDEN, auto_described=False)
        for group in doc['success_paths']:
            group['items'].append(dict(marker))
    doc.update(complete=not issues and all(g['items'] for g in doc['success_paths']), not_extractable=issues)
    doc['text'] = core.render(doc)
    doc['text'] = doc['text'].replace('\n\n', f"\n\nFranka pretrain scene index: {record['index']} (base seed {record['base_seed']})\n\n", 1)
    if doc.get('scene_configuration'):
        doc['text'] += '\n本场景配置（不是运行状态）：' + json.dumps(doc['scene_configuration'], ensure_ascii=False) + '\n'
    doc['text'] += '\n## 官方代码（仅作 Eval 条件解释，不能代替日志证据）\n'
    for qual, dep in doc.get('source_dependencies', {}).items():
        doc['text'] += f"\n### {qual} ({dep['file']}, sha256 {dep['sha256']})\n```python\n{dep['source']}\n```\n"
    doc['sha256'] = core.digest(doc)
    return doc


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--robocasa-root', type=Path)
    parser.add_argument('--scene-file', type=Path)
    parser.add_argument('--rebuild', action='store_true', help='GPU only: replay the scene, refresh real bindings')
    args = parser.parse_args()
    if args.rebuild and not args.scene_file:
        parser.error('--rebuild requires --scene-file')
    if args.scene_file:
        record = json.loads(args.scene_file.read_bytes())
        if args.rebuild:
            from .scenes import rebuild_scene
            env = rebuild_scene(record)
            try:
                record['criteria_scene'] = snapshot(env)
            finally:
                env.close()
        result = extract(record, root=args.robocasa_root)
    else:
        # Source audit of all official environments: no simulator/package import.
        from .registry import TASKS
        result = {t.id: extract(dict(task_env_name=t.env_name, base_seed=7, index=0,
                  instruction='Source audit; no scene supplied.', ep_meta={}), root=args.robocasa_root) for t in TASKS}
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
