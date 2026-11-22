"""Small actual MuJoCo scene: no RoboCasa construction or physics stepping."""
import json
from types import SimpleNamespace as NS
import numpy as np
import pytest

from openarm365_dev_v2.tests.test_oracle_perception import TinySim, MJCF, Sink
from openarm365_dev_v2.oracle_perception import OraclePerception, _id
from openarm365_dev_v2.agent_probe import state_fingerprint
from openarm365_dev_v2.scene_overview import build_scene_overview, save_scene_overview, _relative
from benchmarks.attention_harness.dev_advisor_overview import read_overview


@pytest.fixture
def scene(tmp_path):
    xml = MJCF.replace('<light ', '<body name="robot0_openarm_body_link0"/><light ', 1)
    camera = '<camera name="{name}" pos="0.1 -0.2 3" euler="0 0 0.3" fovy="50"/>'
    xml = xml.replace('<light ', camera.format(name='gripper0_right_eye_in_hand') + camera.format(name='gripper0_left_eye_in_hand') + '<light ', 1)
    sim = TinySim(xml)
    names = {'obj':'visible', 'distr_counter':'hidden', 'container':'outside'}
    labels = {'obj':'apple', 'distr_counter':'mug', 'container':'bin'}
    env = NS(sim=sim, obj_body_id={k:_id(sim.model,'body',v) for k,v in names.items()},
             get_obj_lang=labels.__getitem__, fixtures={'sink':Sink()})
    executor = NS(sequence=0, physics_steps=0, held=None)
    oracle = OraclePerception(env,executor,tmp_path)
    try: yield env,executor,oracle
    finally: sim.close()


def test_overview_visibility_matches_oracle_and_has_no_side_effects(scene,tmp_path):
    env,executor,oracle = scene
    before = state_fingerprint(env,executor)
    text = build_scene_overview(env,executor,'Put the apple, mug and bin near the sink',oracle=oracle)
    assert not any(c.isdigit() for c in text)
    for word in ('front','left','within reach','across the room','next to: sink',
                 'overview: visible now yes','left wrist: visible now','right wrist: visible now'):
        assert word in text
    assert 'mug:' in text and 'no (occluded' in next(r for r in text.splitlines() if r.startswith('- mug:'))
    assert 'no (out of view)' in next(r for r in text.splitlines() if r.startswith('- bin:'))
    assert state_fingerprint(env,executor) == before
    assert oracle.calls == 0 and not (tmp_path/'perception').exists()
    assert oracle.segment_camera_3d('apple, mug, bin',mask_format='none').class_names == ['apple']
    save_scene_overview(env,executor,'Put the apple near the sink',tmp_path,'initial',oracle=oracle)
    assert read_overview(tmp_path).startswith('- apple:')
    assert not any(c.isdigit() for c in json.loads((tmp_path/'scene-overview.json').read_text())['text'])


def test_only_instruction_targets_included_and_digit_labels_cleaned(scene):
    env,executor,oracle = scene
    env.get_obj_lang = lambda name: {'obj':'apple seven 7','distr_counter':'mug','container':'bin'}[name]
    text=build_scene_overview(env,executor,'Move apple seven 7 to sink',oracle=oracle)
    assert 'apple seven' in text and '- mug:' not in text and '- bin:' not in text
    assert not any(c.isdigit() for c in text)


def test_oracle_threshold_is_shared_at_boundary(scene,monkeypatch):
    env,executor,oracle=scene
    gid=oracle._targets(fixtures=False)[0].geoms[0]
    # Resolve the apple explicitly; object roles are sorted by their private keys.
    target=next(t for t in oracle._targets(fixtures=False) if t.label=='apple');gid=target.geoms[0]
    ids=np.full((480,640),-1);ids.flat[:40]=gid
    monkeypatch.setattr(oracle,'_render',lambda name:(np.zeros((480,640,3)),ids))
    assert all(status=='visible' for _,status,_ in oracle.overview_visibility([target])[0])
    assert oracle.segment_camera_3d('apple',mask_format='none').class_names==['apple']
    ids.flat[0]=-1
    assert all(status=='occluded' for _,status,_ in oracle.overview_visibility([target])[0])
    assert oracle.segment_camera_3d('apple',mask_format='none').class_names==[]


def test_direction_rotates_with_base_heading_and_distance_words():
    assert _relative(np.array([1.,1.,0]),np.zeros(3),np.array([1.,0.]))==('front-left','a step away')
    assert _relative(np.array([1.,-1.,0]),np.zeros(3),np.array([0.,1.]))==('behind-right','a step away')


def test_mutation_is_rejected(scene,monkeypatch):
    env,executor,oracle=scene
    original=oracle._render
    def render(name):
        value=original(name);env.sim.data.qpos[0]+=.01;return value
    monkeypatch.setattr(oracle,'_render',render)
    with pytest.raises(RuntimeError,match='mutated_scene'):
        build_scene_overview(env,executor,'Move apple',oracle=oracle)


def test_actual_mount_heading_changes_direction(scene):
    import mujoco
    env,executor,oracle=scene
    assert '- apple: front;' in build_scene_overview(env,executor,'Move apple',oracle=oracle)
    root=_id(env.sim.model,'body','robot0_openarm_body_link0')
    env.sim.model.body_quat[root]=[np.sqrt(.5),0,0,np.sqrt(.5)]
    mujoco.mj_forward(env.sim.model,env.sim.data)
    assert '- apple: right;' in build_scene_overview(env,executor,'Move apple',oracle=oracle)


def test_task_fixture_reference_selects_correct_destination(scene,monkeypatch):
    from openarm365_dev_v2.oracle_perception import _Target
    env,executor,oracle=scene
    class Cabinet:
        root_body='fixture'
    env.cab=Cabinet()
    # Real root/geoms distinguish two fixtures with identical semantic labels.
    selected=next(t for t in oracle._targets(objects=False) if t.label=='sink')
    other=next(t for t in oracle._targets(fixtures=False) if t.label=='bin')
    selected=_Target('cabinet',selected.geoms,selected.centre)
    other=_Target('cabinet',other.geoms,other.centre)
    original=oracle._targets
    monkeypatch.setattr(oracle,'_targets',lambda *,objects=True,fixtures=True:
                        [selected,other] if not objects else original(objects=objects,fixtures=fixtures))
    text=build_scene_overview(env,executor,'Put apple in cabinet',oracle=oracle)
    assert '- task cabinet:' in text
    assert '- cabinet:' not in text


def test_occluder_is_named_from_existing_segmentation(scene,monkeypatch):
    env,executor,oracle=scene
    mug=next(t for t in oracle._targets(fixtures=False) if t.label=='mug')
    sink=next(t for t in oracle._targets(objects=False) if t.label=='sink')
    renders=[]
    def render(name):
        renders.append(name);return np.zeros((480,640,3)),np.full((480,640),sink.geoms[0])
    monkeypatch.setattr(oracle,'_render',render)
    rows=oracle.overview_visibility([mug],oracle._targets())[0]
    assert len(renders)==3  # one render per camera, no extra renders for occluder naming
    occluded=[r for r in rows if r[1]=='occluded']
    assert occluded and all(r[2]=='sink' for r in occluded)
    text=build_scene_overview(env,executor,'Put the mug near the sink',oracle=oracle)
    assert 'occluded, behind sink' in next(r for r in text.splitlines() if r.startswith('- mug:'))
    assert not any(c.isdigit() for c in text)


def test_occluder_omitted_when_nothing_identifiable(scene,monkeypatch):
    env,executor,oracle=scene
    mug=next(t for t in oracle._targets(fixtures=False) if t.label=='mug')
    monkeypatch.setattr(oracle,'_render',lambda name:(np.zeros((480,640,3)),np.full((480,640),-1)))
    assert all(r[2] is None for r in oracle.overview_visibility([mug],oracle._targets())[0])


def test_fixture_row_does_not_repeat_its_own_label(scene):
    env,executor,oracle=scene
    text=build_scene_overview(env,executor,'Put the apple near the sink',oracle=oracle)
    sink_row=next(r for r in text.splitlines() if 'sink:' in r)
    assert 'next to: sink' not in sink_row
