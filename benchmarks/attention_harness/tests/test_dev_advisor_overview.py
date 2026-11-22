"""Private overview delivery and frozen prompt compatibility, offline providers."""
import hashlib
import json
import time
from pathlib import Path

import pytest
from benchmarks.attention_harness import dev_advisor_proxy as advisor
from benchmarks.attention_harness.dev_advisor_overview import advisor_evidence, read_overview, write_overview, LIMIT
from benchmarks.attention_harness.dev_agent_workspace import Workspace
from benchmarks.attention_harness.dev_agent_view import _public_name, artifact
from benchmarks.attention_harness.tests.test_eval_advisor_split import FakeClient, evidence
from benchmarks.attention_harness.dev_request_view import build_request_view

TEXT='bell pepper: front-right; a step away; next to: counter; overview: visible now no (out of view).'


def legacy_config():
    return advisor.normalize(dict(prompt_version=advisor.LEGACY_PROMPT_VERSION))


def test_default_v4_and_frozen_v3_sha_cache():
    assert advisor.normalize({})['prompt_version']=='advisor-vision-v4'
    saved=legacy_config()
    assert saved['prompt_sha256']==hashlib.sha256(advisor.LEGACY_SYSTEM.encode()).hexdigest()
    assert saved['cache_version']=='advisor-image-cache-v1'
    assert advisor.normalize(saved)==saved
    assert advisor.normalize(saved,agent=True)==saved
    assert saved['prompt_sha256']!=advisor.default_config()['prompt_sha256']
    assert saved['cache_version']!=advisor.default_config()['cache_version']
    old=advisor.text_only(advisor.default_config())
    assert advisor.normalize(old)==old
    with pytest.raises(ValueError):advisor.normalize(dict(saved,prompt_sha256='bad'))
    with pytest.raises(ValueError):advisor.normalize(dict(saved,prompt_version='unknown'))


@pytest.mark.parametrize('answer',[
    '(0.42, -1.1, 0.9)', 'x=0.4', '[1.2 0.3]', '0.35 m', '35cm', '1.2 metres',
    '30 degrees', 'yaw=-.3rad', 'Move ３５ cm.', 'try 2 more angles', 'See line 12.',
    'Move thirty degrees.', 'Move half a metre.', 'Advance twenty centimetres.',
    'move_delta(0.05, 0, 0)', '向右转三十度。', '移动半米。',
])
def test_numeric_guard_safe_fallback(answer):
    result,record=advisor.guard_answer(answer)
    assert result==advisor.SAFE_SEARCH_HINT and record==dict(fired=True,action='refused')


def test_guard_keeps_useful_sentences():
    answer,record=advisor.guard_answer('Look further right. Move to (0.42, -1.1, 0.9). Raise the wrist and look down.')
    assert answer=='Look further right. Raise the wrist and look down.'
    assert record==dict(fired=True,action='redacted')
    assert advisor.guard_answer('Look behind the sink.')[1]==dict(fired=False,action='none')


@pytest.mark.parametrize('version',['v4','v3','v2'])
def test_overview_only_in_v4_request_and_guard_record(tmp_path,version):
    config=advisor.default_config() if version=='v4' else legacy_config() if version=='v3' else advisor.text_only(advisor.default_config())
    view=build_request_view(task=evidence()['task'],question='Where should I look?',frames=evidence()['frames'],shown_video_seconds=2)
    client=FakeClient('Look further right. x=0.4')
    result=advisor.ask(dict(view,scene_overview=TEXT),config,client,cache_dir=tmp_path)
    request=json.dumps(client.calls[0]['messages'])
    assert (TEXT in request)==(version=='v4')
    assert client.calls[0]['messages'][0]['content']==({'v4':advisor.SYSTEM,'v3':advisor.LEGACY_SYSTEM,'v2':advisor.OLD_SYSTEM}[version])
    if version=='v4':
        assert 'scene_overview (simulator ground truth, coarse)' in request
        assert result['feedback']=='Look further right.' and result['numerical_guard']['fired']
        assert advisor.ask(dict(view,scene_overview=TEXT),config,FakeClient('bad'),cache_dir=tmp_path)['numerical_guard']['fired']
        other=advisor.ask(dict(view,scene_overview=TEXT+' Look left.'),config,client,cache_dir=tmp_path)
        assert not other['cache_hit']
    else:
        assert result['feedback'].endswith('x=0.4') and 'numerical_guard' not in result


def test_private_exact_execution_bounded_read_and_initial(tmp_path,monkeypatch):
    ws=Workspace(tmp_path/'agent')
    write_overview(ws.private/'executions/e000001',TEXT,'final')
    write_overview(ws.private/'initial-overview','Initial scene: front; within reach.','initial')
    view={'question':'Where?'}
    assert advisor_evidence(view,advisor.default_config(),ws.private,'e000001')['scene_overview']==TEXT
    assert view=={'question':'Where?'}
    assert 'unavailable' in advisor_evidence(view,advisor.default_config(),ws.private,'e000002')['scene_overview']
    assert advisor_evidence(view,advisor.default_config(),ws.private)['scene_overview'].startswith('Initial')
    assert 'scene_overview' not in advisor_evidence(view,legacy_config(),ws.private,'e000001')
    assert not list(ws.ws.rglob('scene-overview.json')) and not list(ws.canonical.rglob('scene-overview.json'))
    name='executions/e000001/scene-overview.json'
    assert not _public_name(name)
    with pytest.raises(FileNotFoundError):artifact(dict(dev_mode='agent',artifact_dir=str(tmp_path)),name)
    with pytest.raises(ValueError):advisor_evidence(view,advisor.default_config(),ws.private,'../e000001')
    (ws.private/name).write_bytes(b' '*(LIMIT+1))
    assert 'unavailable' in advisor_evidence(view,advisor.default_config(),ws.private,'e000001')['scene_overview']
    with pytest.raises(ValueError):write_overview(ws.private,'x=0.4','final')


def test_ai_handoff_augments_copy_human_view_and_public_artifacts_unchanged(tmp_path,monkeypatch):
    from benchmarks.attention_harness.tests.test_dev_agent_policy_v2_flow import Rig
    rig=Rig(tmp_path,'agent_initiated_help');human_views=[]
    monkeypatch.setattr(rig.helper,'_human_reply',lambda eid,view,deadline:human_views.append(dict(view)))
    try:
        rig.call('run')
        write_overview(rig.ws.private/'executions/e000001',TEXT,'final')
        assert rig.call('ask_help',{'question':'Where should I look?'})['result']['delivered']
        assert rig.advisor.calls[0]['scene_overview']==TEXT
        assert 'scene_overview' not in human_views[0]
        saved=json.loads((rig.ws.private/'help/e000001/request-view.json').read_text())
        assert 'scene_overview' not in saved
        for root in (rig.ws.ws,rig.ws.canonical):
            assert not list(root.rglob('scene-overview.json'))
            for path in root.rglob('*.json'):
                assert TEXT not in path.read_text()
    finally:rig.close()


# Exercise the real executor/runner handoff with an entirely fake native owner.
from openarm365_dev_v2.tests.test_scene_instruction import fake_native


def test_exact_episode_sidecar_copied_without_public_projection(tmp_path,fake_native,monkeypatch):
    from openarm365_dev_v2.tests.test_scene_instruction import CONFIG
    from benchmarks.attention_harness.dev_agent_adapters import Executor
    Owner,_=fake_native
    original=Owner.stop
    def stop(owner,*args):
        write_overview(owner.evidence,TEXT,'final')
        return original(owner,*args)
    monkeypatch.setattr(Owner,'stop',stop)
    executor=Executor(CONFIG,sim_python='unused')
    directory=tmp_path/'private/executions/e000001';directory.mkdir(parents=True)
    result=executor.execute(b'print(context["instruction"])\n',directory,deadline=time.monotonic()+30)
    assert read_overview(directory,phases=('final',))==TEXT
    assert 'scene_overview' not in result and TEXT not in json.dumps(result)


def test_reset_sidecar_cannot_be_used_as_final_or_follow_symlinks(tmp_path):
    ws=Workspace(tmp_path/'agent')
    directory=ws.private/'executions/e000001'
    write_overview(directory,TEXT,'initial')
    assert 'unavailable' in advisor_evidence({},advisor.default_config(),ws.private,'e000001')['scene_overview']
    outside=tmp_path/'outside';outside.write_text(json.dumps(dict(schema='attentionbench.scene-overview.v1',phase='final',text=TEXT)))
    (directory/'scene-overview.json').unlink()
    (directory/'scene-overview.json').symlink_to(outside)
    assert 'unavailable' in advisor_evidence({},advisor.default_config(),ws.private,'e000001')['scene_overview']


def test_help_time_reads_one_bounded_sidecar_and_no_logs(tmp_path,monkeypatch):
    from benchmarks.attention_harness import dev_advisor_overview as sidecar
    ws=Workspace(tmp_path/'agent')
    write_overview(ws.private/'executions/e000001',TEXT,'final')
    calls=[];read=sidecar.read_beneath
    def bounded(root,name,limit):
        calls.append((Path(root),name,limit));return read(root,name,limit)
    monkeypatch.setattr(sidecar,'read_beneath',bounded)
    assert advisor_evidence({},advisor.default_config(),ws.private,'e000001')['scene_overview']==TEXT
    assert calls==[(ws.private/'executions/e000001','scene-overview.json',LIMIT)]


@pytest.mark.parametrize('legacy',[False,True])
@pytest.mark.parametrize('missing_execution',[False,True])
def test_v1_agent_help_also_gets_v4_overview_with_public_view_unchanged(tmp_path,legacy,missing_execution):
    from benchmarks.attention_harness.tests.test_dev_agent_d4 import helper, seed_record
    from benchmarks.attention_harness.tests.test_dev_agent_d2 import CONFIG
    ws=Workspace(tmp_path/'agent').prepare(dict(task_id='fake',task_prompt='Move object.'),CONFIG)
    h,ledger,client=helper(ws)
    if legacy:h.config['advisor_proxy']=legacy_config()
    write_overview(ws.private/'executions/e000001',TEXT,'final')
    try:
        execution=seed_record(ws)
        if missing_execution:
            h.context['execution_id']='e000001';execution['execution_id']=None
        h.boundary(execution,deadline=time.monotonic()+5)
        assert h.ask({'question':'Where should I look?'},deadline=time.monotonic()+5)['delivered']
        assert (TEXT in json.dumps(client.calls)) is not legacy
        assert 'scene_overview' not in json.loads((ws.private/'help/v0001/request-view.json').read_text())
        assert TEXT not in (ws.ws/'versions/v0001/help.json').read_text()
    finally:h.cancel()
