"""data-paths.md: a run's files are found again by run id after its data directory was renamed, moved or linked."""
import pytest
from benchmarks.attention_harness import frame_cleanup as cleanup, run_paths

RID = 'devexp-' + 'ab12cd34'*3


@pytest.fixture(autouse=True)
def roots(monkeypatch):
    monkeypatch.setattr(run_paths, '_ROOTS', [])
    monkeypatch.delenv(run_paths.RUNS_ROOT_ENV, raising=False)
    monkeypatch.delenv(cleanup.DATA_ROOT_ALIAS_ENV, raising=False)


def make(tmp_path, name='ab-live-data'):
    runs = tmp_path/name/'harness/runs'
    (runs/RID/'artifacts'/RID/'cells/k/agent').mkdir(parents=True)
    (runs/RID/'artifacts'/RID/'cells/k/agent/a.txt').write_text('x')
    run_paths.register_runs_root(runs)
    return runs


def test_old_absolute_path_through_a_renamed_symlink_is_found_without_any_alias_declaration(tmp_path):
    runs = make(tmp_path)
    (tmp_path/'ab-campus-data').symlink_to('ab-live-data')
    old = tmp_path/'ab-campus-data/harness/runs'/RID/'artifacts'/RID/'cells/k/agent/a.txt'
    with pytest.raises(ValueError, match='refuses symlink'):
        run_paths._ROOTS.clear(); cleanup.safe(old)
    run_paths.register_runs_root(runs)
    assert cleanup.safe(old) == runs/RID/'artifacts'/RID/'cells/k/agent/a.txt'


def test_run_moved_to_another_root_and_recorded_path_from_a_dead_machine(tmp_path):
    runs = make(tmp_path, 'moved-here')
    for old in ('/home/qifei/ab-campus-data/harness/runs', '/gone/elsewhere/runs'):
        assert cleanup.safe(f'{old}/{RID}/artifacts/{RID}/cells/k/agent/a.txt').read_text() == 'x'
    assert run_paths.reanchor(f'/home/o/runs/{RID}/artifacts') == runs/RID/'artifacts'


def test_unknown_run_or_no_run_id_is_left_alone(tmp_path):
    make(tmp_path)
    other = 'devexp-' + 'f'*24
    assert run_paths.reanchor(f'/old/runs/{other}/x') == run_paths.Path(f'/old/runs/{other}/x')
    assert run_paths.reanchor('/old/state/attention.sqlite3') == run_paths.Path('/old/state/attention.sqlite3')


def test_a_symlink_inside_the_run_is_still_refused(tmp_path):
    runs = make(tmp_path)
    outside = tmp_path/'elsewhere'; outside.mkdir(); (outside/'s.txt').write_text('secret')
    (runs/RID/'artifacts'/RID/'cells/k/agent/link').symlink_to(outside)
    with pytest.raises(ValueError, match='refuses symlink'):
        cleanup.safe(f'/old/runs/{RID}/artifacts/{RID}/cells/k/agent/link/s.txt')
    (runs/RID/'artifacts'/RID/'cells/k/agent/a.txt').rename(tmp_path/'a'); (runs/RID/'artifacts'/RID/'cells/k/agent/a.txt').symlink_to(tmp_path/'a')
    with pytest.raises(ValueError, match='refuses symlink'):cleanup.safe(f'/old/runs/{RID}/artifacts/{RID}/cells/k/agent/a.txt')


def test_a_run_that_is_itself_a_symlink_out_of_the_root_is_refused(tmp_path):
    runs = make(tmp_path)
    real = runs/RID; moved = tmp_path/'outside-run'; real.rename(moved); real.symlink_to(moved)
    with pytest.raises(ValueError, match='refuses symlink'):cleanup.safe(f'/old/runs/{RID}/artifacts')


def test_dotdot_cannot_escape_the_runs_root(tmp_path):
    runs = make(tmp_path)
    (tmp_path/'secret.txt').write_text('s')
    assert run_paths.reanchor(f'/old/runs/{RID}/../../../secret.txt') == run_paths.Path('/secret.txt')  # .. folded first: no run id, left alone
    assert run_paths.reanchor(f'/old/runs/{RID}/a/../../{RID}/x') == runs/RID/'x'   # folded path still inside the run id's tree
    assert run_paths.reanchor(f'/old/runs/{RID}/../other') == run_paths.Path('/old/runs/other')


def test_declared_alias_still_works_as_a_supplement_for_paths_without_a_run_id(tmp_path, monkeypatch):
    real = tmp_path/'ab-live-data'; (real/'harness').mkdir(parents=True); (tmp_path/'ab-campus-data').symlink_to('ab-live-data')
    monkeypatch.setenv(cleanup.DATA_ROOT_ALIAS_ENV, f'{tmp_path}/ab-campus-data/harness={real}/harness')
    assert cleanup.safe(tmp_path/'ab-campus-data/harness/attention.sqlite3') == real/'harness/attention.sqlite3'


def test_replay_video_found_by_run_id_with_no_alias(tmp_path):
    from benchmarks.attention_harness import dev_agent_ui_projection as p
    from benchmarks.attention_harness.tests.test_cross_seed import make_scene_cell
    real = tmp_path/'ab-live-data'; real.mkdir()
    runs = real/'harness/runs'; runs.mkdir(parents=True)
    make_scene_cell(runs/RID)
    run_paths.register_runs_root(runs)
    (tmp_path/'ab-campus-data').symlink_to('ab-live-data')
    cell = {'artifact_dir': str(tmp_path/'ab-campus-data/harness/runs'/RID)}
    digest = p.scene_replay(cell, 'x0003-2')['replays']['advisor_replay.mp4']['sha256']
    path, mime = p.evidence(cell, f'replays/x0003-2/{digest}/advisor_replay.mp4')
    assert mime == 'video/mp4' and path.read_bytes() == b'video-122' and path.is_relative_to(runs)
    cell2 = {'artifact_dir': f'/home/qifei/ab-campus-data/harness/runs/{RID}'}   # a path that does not exist on this host
    assert p.evidence(cell2, f'replays/x0003-2/{digest}/advisor_replay.mp4')[0] == path
