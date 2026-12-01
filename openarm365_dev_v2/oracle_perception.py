"""Visibility-gated, deterministic YOLO provider. No physics or model edits.

Only this trusted provider reads object/fixture centres. They leave the owner
only as camera-optical detections supported by >=40 visible segmentation pixels.
"""
import hashlib
import json
import math
import re
import time
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

import numpy as np

from tidybot_sdk.yolo import Detection, Detection3D, SegmentationResult, SegmentationResult3D
from .agent_probe import state_fingerprint

WIDTH, HEIGHT, MIN_PIXELS = 640, 480, 40
OCCLUDER_WINDOW = 15  # px radius around an occluded target's projected centre (overview only)
CAMERAS = MappingProxyType({
    'overview': 'robot0_agentview_left',
    # Same physical/logical left/right swap as extra_views / camera_views.json.
    'left_wrist': 'gripper0_right_eye_in_hand',
    'right_wrist': 'gripper0_left_eye_in_hand',
})
ROLE = re.compile(r'^(?:obj\d*|distr(?:actor)?(?:_.*)?|container)$')
RACK_BODY = re.compile(r'rack\d*')
RACK_NAME = re.compile(r'(?:top|middle|bottom) rack')
# 12-01 (owner, EASY15-luna kettle): every task-relevant actuator must be perceivable by name. RoboCasa names these
# parts in its fixture models; the words below are semantic qualifiers taken from those names (burner location,
# knob/button function), never instance ids. A part name keeps only these words, in model order.
QUALIFIERS = {'start': 'start', 'stop': 'stop', 'lid': 'lid', 'power': 'power', 'cancel': 'cancel', 'pulse': 'pulse',
              'head': 'head', 'lock': 'lock', 'front': 'front', 'rear': 'rear', 'left': 'left', 'right': 'right',
              'center': 'center', 'time': 'time', 'temp': 'temperature', 'function': 'function',
              'doneness': 'doneness', 'speed': 'speed'}
QUALIFIER_WORDS = frozenset(QUALIFIERS.values())
# Named part geoms that carry no handle/button/knob/spout/door word (ElectricKettle* switch_main).
NAMED_PARTS = ('switch',)
# Parts RoboCasa names only by body, with unnamed geoms (StandMixer* head), like racks.
PART_BODY = re.compile(r'head')


def normalize(text):
    words = re.sub(r'\s+', ' ', text.lower().strip()).split()
    words = [word for word in words if word not in {'a', 'an', 'the'}]
    if words:
        word = words[-1]
        if word.endswith('ies') and len(word) > 4: word = word[:-3] + 'y'
        elif word.endswith(('boxes', 'dishes', 'glasses')): word = word[:-2]
        elif word.endswith('s') and not word.endswith(('ss', 'us')): word = word[:-1]
        words[-1] = word
    return ' '.join(words)


_GROUPS = [[normalize(w) for w in group] for group in
           json.loads(Path(__file__).with_name('perception_synonyms.json').read_text())]
SYNONYMS = tuple(frozenset(group) for group in _GROUPS)


def _canonical(text):
    """One spelling per synonym group for a leading fixture phrase and a trailing part phrase, e.g.
    'electric kettle power switch' -> 'kettle switch', 'refrigerator door' -> 'fridge door' (first group member)."""
    for edge in ('lead', 'trail'):
        best = None
        for group in _GROUPS:
            for word in group:
                hit = text.startswith(word + ' ') if edge == 'lead' else text.endswith(' ' + word)
                if hit and (best is None or len(word) > len(best[0])): best = (word, group[0])
        if best:
            text = (best[1] + text[len(best[0]):]) if edge == 'lead' else (text[:-len(best[0])] + best[1])
    return text.replace(' burner knob', ' knob')


def _qualified(term, name, part):
    """A generic '<fixture> <part>' query selects '<fixture> <qualifier words> <part>' (front left knob, ...)."""
    stem = term[:-len(part)]
    if not (term.endswith(' ' + part) and name.startswith(stem) and name.endswith(' ' + part)): return False
    middle = name[len(stem):-len(part) - 1].split()
    return bool(middle) and all(word in QUALIFIER_WORDS for word in middle)


def matches(prompt, class_name):
    name = normalize(class_name)
    canon = _canonical(name)
    # Frozen, directional synonym rule: a generic fixture button query also
    # selects its qualified buttons; a start query never selects a stop button.
    return any(term == name or any(term in group and name in group for group in SYNONYMS)
               or (term.endswith(' button') and name.startswith(term[:-6])
                   and name.endswith(' button'))
               # Likewise a generic fixture rack query selects its top/bottom racks.
               or (term.endswith(' rack') and name.startswith(term[:-4])
                   and RACK_NAME.fullmatch(name[len(term) - 4:]))
               # 12-01: fixture/part synonyms (electric kettle, lever, power switch) and per-burner knobs.
               or (_canonical(term) == canon) or _qualified(_canonical(term), canon, 'knob')
               or (_canonical(term) != term and _qualified(_canonical(term), canon, 'button'))
               for term in (normalize(p) for p in prompt.split(',')) if term)


def _part_name(part, stem):
    """'knob_front_left' -> 'front left knob', 'button_lid' -> 'lid button'; unqualified parts keep their word."""
    words = [QUALIFIERS[w] for w in stem.split('_') if w != part and w in QUALIFIERS]
    return ' '.join(words + [part]) if words and part in ('button', 'knob') else part


def camera_name(camera_id, *, cameras=CAMERAS):
    camera_id = 'overview' if camera_id is None else camera_id
    if camera_id not in cameras:
        raise ValueError('camera_id must be overview, left_wrist or right_wrist' if cameras is CAMERAS
                         else 'camera_id must be ' + ', '.join(cameras))
    return camera_id, cameras[camera_id]


def _id(model, kind, name):
    method = getattr(model, kind + '_name2id', None)
    if method is not None: return int(method(name))
    import mujoco
    return int(mujoco.mj_name2id(model, getattr(mujoco.mjtObj, 'mjOBJ_' + kind.upper()), name))


def _name(model, kind, index):
    method = getattr(model, kind + '_id2name', None)
    if method is not None: return method(index) or ''
    import mujoco
    return mujoco.mj_id2name(model, getattr(mujoco.mjtObj, 'mjOBJ_' + kind.upper()), index) or ''


def _data(data, name):
    aliases = {'body_xpos': 'xpos', 'body_xmat': 'xmat'}
    return getattr(data, name, None) if hasattr(data, name) else getattr(data, aliases.get(name, name))


def _descendant(model, body, root):
    while body != root and body > 0: body = int(model.body_parentid[body])
    return body == root


def _fixture_class(fixture):
    # Use type information only, never instance/task reference names.
    types = {'HingeCabinet': 'cabinet', 'SingleCabinet': 'cabinet', 'Cabinet': 'cabinet',
             'Drawer': 'drawer', 'Sink': 'sink', 'Microwave': 'microwave', 'Stove': 'stove',
             'Fridge': 'fridge', 'Oven': 'oven', 'Dishwasher': 'dishwasher', 'Counter': 'counter',
             'CoffeeMachine': 'coffee machine', 'ToasterOven': 'toaster oven', 'Toaster': 'toaster',
             'ElectricKettle': 'kettle', 'Blender': 'blender', 'StandMixer': 'stand mixer'}
    return next((types[c.__name__] for c in type(fixture).__mro__ if c.__name__ in types), None)


class _Target(NamedTuple):
    label: str
    geoms: list
    centre: np.ndarray
    collision_only: bool = False


class OraclePerception:
    source = 'vision'
    provider = 'oracle'
    frame = 'camera_optical'

    def __init__(self, env, executor, evidence, *, cameras=CAMERAS):
        self.env, self.executor = env, executor
        self.cameras = CAMERAS if cameras is CAMERAS else MappingProxyType(dict(cameras))
        self.evidence = Path(evidence)
        self.calls = 0
        self.last_record = None

    def _targets(self, *, objects=True, fixtures=True):
        m, d = self.env.sim.model, self.env.sim.data
        targets = []
        for name, bid in sorted(getattr(self.env, 'obj_body_id', {}).items()) if objects else []:
            label = self.env.get_obj_lang(name)
            if not isinstance(label, str) or not label.strip() or ROLE.fullmatch(normalize(label)): continue
            label = label.strip()
            geoms = [g for g in range(m.ngeom) if _descendant(m, int(m.geom_bodyid[g]), int(bid))]
            targets.append(_Target(label, geoms, _data(d, 'body_xpos')[bid].copy()))
        if not fixtures: return targets
        fixtures = {}
        for value in [*getattr(self.env, 'fixtures', {}).values(), *vars(self.env).values(),
                      *getattr(self.env, 'fixture_refs', {}).values()]:
            if isinstance(value, (tuple, list)): value = value[0] if value else None
            if _fixture_class(value) and hasattr(value, 'root_body'):
                fixtures.setdefault(value.root_body, value)
        for root_name, f in sorted(fixtures.items()):
            root = _id(m, 'body', root_name)
            if root < 0: raise ValueError('fixture root missing')
            label = _fixture_class(f)
            groups = {}
            for gid in range(m.ngeom):
                bid = int(m.geom_bodyid[gid])
                if not _descendant(m, bid, root): continue
                name = _name(m, 'geom', gid)
                suffix = name.removeprefix(f.name + '_')
                part = next((p for p in ('handle', 'button', 'knob', 'spout', 'door') if p in suffix), None)
                if not part: part = next((p for p in NAMED_PARTS if p in suffix.split('_')), None)
                body_suffix = _name(m, 'body', bid).removeprefix(f.name + '_')
                if (not part and RACK_BODY.fullmatch(body_suffix)
                        and not suffix.startswith('reg_')):
                    # RoboCasa names rack bodies (rack0, rack1) but not their
                    # wire geoms; region volumes stay with the fixture.
                    groups.setdefault(('rack', bid, body_suffix), []).append(gid)
                    continue
                if not part and PART_BODY.fullmatch(body_suffix) and not suffix.startswith('reg_'):
                    groups.setdefault((body_suffix, bid, body_suffix), []).append(gid)
                    continue
                if part:
                    stem = re.sub(r'(?:_g?\d+|_main|_visual|_collision)+$', '', suffix)
                    # 12-01: buttons and knobs carry their model qualifier (kettle lid button, stove front left
                    # knob), so a fixture's buttons/knobs are told apart; start/stop as before.
                    part = _part_name(part, stem)
                    # Multiple render/collision geoms of one part form one mask.
                    key = (part, bid, stem)
                else: key = ('fixture', root, '')
                groups.setdefault(key, []).append(gid)
            racks = sorted((key for key in groups if key[0] == 'rack'),
                           key=lambda key: float(np.mean(d.geom_xpos[groups[key]][:, 2])))
            rack_names = ({racks[0]: 'bottom rack', racks[-1]: 'top rack',
                           **{key: 'middle rack' for key in racks[1:-1]}} if len(racks) > 1 else {})
            for (part, bid, _), geoms in sorted(groups.items()):
                if part == 'rack': part = rack_names.get((part, bid, _), 'rack')
                collision_only = False
                if part != 'fixture':
                    visual = [gid for gid in geoms if m.geom_group[gid] == 1]
                    collision_only = not visual
                    if visual: geoms = visual
                centre = (_data(d, 'body_xpos')[root] if part == 'fixture'
                          else np.mean(d.geom_xpos[geoms], axis=0))
                targets.append(_Target(label if part == 'fixture' else label + ' ' + part,
                                       geoms, centre.copy(), collision_only))
        return targets

    def _render(self, name):
        sim = self.env.sim
        # robosuite's segmentation channels are (object type, object id), and
        # its read_pixels rows are bottom-up just like its RGB frames.
        rgb = sim.render(WIDTH, HEIGHT, camera_name=name, depth=False)
        seg = sim.render(WIDTH, HEIGHT, camera_name=name, depth=False, segmentation=True)
        return np.asarray(rgb)[::-1].copy(), self._segmentation_ids(seg)

    @staticmethod
    def _segmentation_ids(seg):
        import mujoco
        ids = np.where(seg[..., 0] == int(mujoco.mjtObj.mjOBJ_GEOM), seg[..., 1], -1)
        return ids[::-1].copy()

    def _render_part_ids(self, name):
        """Add collision occluders for part masks only, restoring owner options."""
        sim = self.env.sim
        groups = sim._render_context_offscreen.vopt.geomgroup
        saved = groups.copy()
        try:
            groups[0] = 1
            seg = sim.render(WIDTH, HEIGHT, camera_name=name, depth=False, segmentation=True)
            return self._segmentation_ids(seg)
        finally:
            groups[:] = saved

    def _camera(self, camera_id):
        _, name = camera_name(camera_id, cameras=self.cameras)
        m, d = self.env.sim.model, self.env.sim.data
        cid = _id(m, 'camera', name)
        if cid < 0: raise ValueError('camera unavailable')
        # MuJoCo camera: x right, y up, -z forward. Optical: x right, y down, z forward.
        rotation = np.asarray(d.cam_xmat[cid]).reshape(3, 3) @ np.diag([1., -1., -1.])
        return np.asarray(d.cam_xpos[cid]).copy(), rotation

    def _intrinsics(self, camera_id):
        _, name = camera_name(camera_id, cameras=self.cameras)
        model = self.env.sim.model
        cid = _id(model, 'camera', name)
        if cid < 0: raise ValueError('camera unavailable')
        focal = HEIGHT / (2 * math.tan(math.radians(float(model.cam_fovy[cid])) / 2))
        return dict(fx=focal, fy=focal, ppx=WIDTH / 2, ppy=HEIGHT / 2, width=WIDTH, height=HEIGHT, depth_scale=1.0)

    @staticmethod
    def _visible_pixels(target, ids, part_ids, origin, rotation):
        """Single visibility rule shared by public detections and private overview."""
        pixels = np.isin(part_ids if target.collision_only else ids, target.geoms)
        point = rotation.T @ (target.centre - origin)
        return pixels, point, int(pixels.sum()) >= MIN_PIXELS and point[2] > 0

    def overview_visibility(self, targets, occluders=()):
        """Owner-only, no perception records/images or public SDK side effects.

        Returns per target a list of (camera, status, occluder_label_or_None). For an
        in-frame but occluded target, the occluder is the candidate (from `occluders`,
        or the robot) covering most pixels in a small window at the projected centre,
        using the segmentation already rendered here; no extra renders.
        """
        before = state_fingerprint(self.env, self.executor)
        m = self.env.sim.model
        robot = [g for g in range(m.ngeom)
                 if _name(m, 'body', int(m.geom_bodyid[g])).startswith(('robot0', 'gripper0', 'mobilebase0'))]
        candidates = [(t.label, t.geoms) for t in occluders] + ([('the robot', robot)] if robot else [])
        try:
            result = [[] for _ in targets]
            for camera, name in self.cameras.items():
                rgb, ids = self._render(name)
                if rgb.shape != (HEIGHT, WIDTH, 3) or ids.shape != (HEIGHT, WIDTH):
                    raise ValueError('oracle requires 640x480 RGB and segmentation')
                part_ids = self._render_part_ids(name) if any(t.collision_only for t in targets) else None
                origin, rotation = self._camera(camera)
                intr = self._intrinsics(camera)
                for target, row in zip(targets, result):
                    _, point, visible = self._visible_pixels(target, ids, part_ids, origin, rotation)
                    # Centre projection gives a coarse frustum classification.
                    u = intr['fx'] * point[0] / point[2] + intr['ppx'] if point[2] > 0 else -1
                    v = intr['fy'] * point[1] / point[2] + intr['ppy'] if point[2] > 0 else -1
                    inside = point[2] > 0 and 0 <= u < WIDTH and 0 <= v < HEIGHT
                    occluder = None
                    if inside and not visible:
                        r, cu, cv = OCCLUDER_WINDOW, int(u), int(v)
                        window = ids[max(0, cv - r):cv + r + 1, max(0, cu - r):cu + r + 1]
                        own = set(target.geoms)
                        best = 0
                        for label, geoms in candidates:
                            if label == target.label: continue
                            count = int(np.isin(window, [g for g in geoms if g not in own]).sum())
                            if count > best: best, occluder = count, label
                    row.append((camera, 'visible' if visible else 'occluded' if inside else 'out of view', occluder))
            return result
        finally:
            if state_fingerprint(self.env, self.executor) != before:
                raise RuntimeError('perception_mutated_scene')

    def _segment(self, text_prompt, camera_id, confidence, save_visualization, mask_format, three_d):
        started = time.perf_counter()
        if not isinstance(text_prompt, str) or len(text_prompt) > 4096: raise ValueError('invalid text_prompt')
        if type(confidence) not in (int, float) or not math.isfinite(confidence) or not 0 <= confidence <= 1:
            raise ValueError('confidence must be in [0, 1]')
        if mask_format not in ('npz', 'raw', 'none'): raise ValueError('unsupported mask_format')
        if type(save_visualization) is not bool: raise ValueError('save_visualization must be a bool')
        camera_id, name = camera_name(camera_id, cameras=self.cameras)
        before = state_fingerprint(self.env, self.executor)
        try:
            rgb, ids = self._render(name)
            if rgb.shape != (HEIGHT, WIDTH, 3) or ids.shape != (HEIGHT, WIDTH):
                raise ValueError('oracle requires 640x480 RGB and segmentation')
            origin, rotation = self._camera(camera_id)
            intrinsics = self._intrinsics(camera_id)
            targets = [target for target in self._targets() if matches(text_prompt, target.label)]
            part_ids = self._render_part_ids(name) if any(t.collision_only for t in targets) else None
            if part_ids is not None and part_ids.shape != (HEIGHT, WIDTH):
                raise ValueError('oracle requires 640x480 part segmentation')
            detections = []
            for target in targets:
                label = target.label
                pixels, point, visible = self._visible_pixels(target, ids, part_ids, origin, rotation)
                if not visible: continue
                y, x = np.where(pixels)
                bbox = [int(x.min()), int(y.min()), int(x.max()) + 1, int(y.max()) + 1]
                mask = self._mask(pixels, mask_format)
                fields = dict(class_name=label, confidence=1.0, bbox=bbox, area=float(pixels.sum()),
                              has_mask=mask is not None, mask=mask)
                # Oracle difference: use the actual body/part centre, rather
                # than sampling depth at the bbox centre as hardware does.
                pixel_center = [int(intrinsics['fx'] * point[0] / point[2] + intrinsics['ppx']),
                                int(intrinsics['fy'] * point[1] / point[2] + intrinsics['ppy'])]
                detections.append(Detection3D(**fields, position_3d=point.tolist(), depth_meters=float(point[2]),
                                              pixel_center=pixel_center) if three_d else
                                  Detection(**fields, mask_shape=list(mask.shape) if mask is not None else None))
            metadata = dict(detections=detections, image_shape=rgb.shape,
                            inference_time=time.perf_counter() - started,
                            total_masks=sum(d.mask is not None for d in detections))
            result = (SegmentationResult3D(**metadata, intrinsics=intrinsics) if three_d else
                      SegmentationResult(**metadata, classes=[p.strip() for p in text_prompt.split(',') if p.strip()]))
            self._record(rgb, result, camera_id, text_prompt, three_d, save_visualization)
            result.source, result.provider = self.source, self.provider
            result.camera_id = camera_id
            result.annotated_frame = dict(self.last_record['annotated_frame'])
            return result
        finally:
            if state_fingerprint(self.env, self.executor) != before: raise RuntimeError('perception_mutated_scene')

    @staticmethod
    def _mask(pixels, mask_format):
        if mask_format == 'none': return None
        # Both real formats decode to the same (H, W) float32 SDK array.
        return pixels.astype(np.float32)

    def _record(self, rgb, result, camera_id, prompt, three_d, save_visualization):
        from PIL import Image, ImageDraw
        folder = self.evidence / 'perception'; folder.mkdir(exist_ok=True)
        self.calls += 1
        file = f'perception/{self.calls:06d}-{camera_id}.jpg'
        picture = Image.fromarray(rgb.astype(np.uint8)); draw = ImageDraw.Draw(picture)
        for det in result.detections:
            draw.rectangle(det.bbox, outline='lime', width=2)
            draw.text((det.bbox[0], max(0, det.bbox[1] - 12)), det.class_name, fill='lime')
        picture.save(self.evidence / file, 'JPEG', quality=88)
        digest = hashlib.sha256((self.evidence / file).read_bytes()).hexdigest()
        self.last_record = dict(source=self.source, provider=self.provider, frame=self.frame,
            camera_id=camera_id, text_prompt=prompt, operation='segment_camera_3d' if three_d else 'segment_camera',
            result=result.to_dict(), save_visualization=save_visualization, annotated_frame={'file': file, 'sha256': digest})
        with (folder / 'calls.jsonl').open('a') as stream:
            stream.write(json.dumps(self.last_record, allow_nan=False) + '\n')

    def segment_camera_3d(self, text_prompt, camera_id=None, confidence=0.3,
                          save_visualization=True, depth_region_size=5, mask_format="npz"):
        # Accepted for API compatibility. The oracle centre needs no depth sampling.
        if type(depth_region_size) is not int or depth_region_size <= 0:
            raise ValueError('depth_region_size must be a positive integer')
        return self._segment(text_prompt, camera_id, confidence, save_visualization, mask_format, True)

    def segment_camera(self, text_prompt, camera_id=None, confidence=0.3,
                       save_visualization=True, mask_format="none"):
        return self._segment(text_prompt, camera_id, confidence, save_visualization, mask_format, False)

    def to_world(self, detection, camera_id):
        before = state_fingerprint(self.env, self.executor)
        try:
            point = detection.position_3d if isinstance(detection, Detection3D) else detection['position_3d']
            if not isinstance(point, (list, tuple)) or len(point) != 3 or any(
                    type(v) not in (int, float) or not math.isfinite(v) for v in point):
                raise ValueError('finite optical position_3d required')
            origin, rotation = self._camera(camera_id)
            return (origin + rotation @ np.asarray(point)).tolist()
        finally:
            if state_fingerprint(self.env, self.executor) != before: raise RuntimeError('perception_mutated_scene')

    def snapshot(self):
        """Public overview log: all semantic classes, still visibility-gated."""
        labels = sorted({target.label for target in self._targets()})
        self.segment_camera_3d(', '.join(labels), 'overview', mask_format='none')
        return dict(self.last_record)
