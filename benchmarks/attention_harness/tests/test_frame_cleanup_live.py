"""11-30 (owner): a paused-then-cancelled run is cleaned, and finished executions' raw recording frames go while
the run is still going."""
import json
import os
import sqlite3
import time
from pathlib import Path

import pytest
from benchmarks.attention_harness import frame_cleanup as cleanup
from benchmarks.attention_harness.tests.test_frame_cleanup import write, run  # noqa: F401  (fixture)


def set_experiment(cell, **fields):
    ledger = cell.parent.parent/'ledger.sqlite3'
    with sqlite3.connect(ledger) as db:
        (p,), = db.execute('SELECT payload FROM v2_experiments').fetchall()
        e = json.loads(p); e.update(fields)
        db.execute('DELETE FROM v2_experiments'); db.execute('INSERT INTO v2_experiments VALUES (?)', (json.dumps(e),))


def set_cell(cell, **fields):
    ledger = cell.parent.parent/'ledger.sqlite3'
    with sqlite3.connect(ledger) as db:
        (p,), = db.execute('SELECT payload FROM v2_cells').fetchall()
        c = json.loads(p); c.update(fields)
        db.execute('DELETE FROM v2_cells'); db.execute('INSERT INTO v2_cells VALUES (?)', (json.dumps(c),))


def test_paused_then_cancelled_run_is_not_paused(run):
    cell, episode = run
    set_cell(cell, state='cancelled', reason='operator_cancel')
    set_experiment(cell, state='cancelled', cancelled=True, pause_requested_at=1.0)
    assert cleanup.state(cell)['paused'] is False
    result = cleanup.apply(cell)
    assert result['status'] == 'completed' and result['frames_deleted'] == 2


def test_a_still_paused_run_stays_refused(run):
    cell, _ = run
    set_cell(cell, state='planned', reason='operator_paused')
    set_experiment(cell, state='paused', pause_requested_at=1.0)
    with pytest.raises(ValueError, match='terminal, unpaused'):cleanup.apply(cell)


def agent_episodes(cell, n):
    eps = []
    for i in range(n):
        ep = cell/'agent/private/executions'/f'e{i+1:06d}'/'franka365-dev-x'
        rows = [dict(file=f'{k:06d}.jpg', physical_sequence=k) for k in range(3)]
        for k, row in enumerate(rows):
            p = ep/'recording_frames'/row['file']; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(bytes([k])*100)
        (ep/'recording_frames/frames.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
        write(ep/'camera_recording.json', dict(video_saved=True, frame_count=3))
        (ep/'advisor_replay.mp4').write_bytes(b'video'); write(ep/'native_result.json', dict(native_success=False))
        os.utime(ep/'camera_recording.json', (1000+i, 1000+i))
        eps.append(ep)
    return eps


def test_sweep_deletes_old_finished_recordings_and_keeps_first_frame_newest_and_journals(run):
    cell, _ = run
    set_cell(cell, state='running')  # the run is still going
    eps = agent_episodes(cell, 5)
    total = cleanup.sweep_recordings(cell, now=10_000)
    assert total['episodes'] == 2 and total['deleted'] == 4  # the newest 3 are never touched
    for ep in eps[:2]:
        assert sorted(p.name for p in (ep/'recording_frames').iterdir()) == ['000000.jpg', 'frames.jsonl']
        assert json.loads((ep/cleanup.SWEEP_RECEIPT).read_text())['views']['overview']['deleted'] == 2
        assert (ep/'advisor_replay.mp4').is_file()
    for ep in eps[2:]:
        assert len(list((ep/'recording_frames').glob('*.jpg'))) == 3
    assert cleanup.sweep_recordings(cell, now=10_000)['episodes'] == 0  # once per execution


def test_sweep_waits_for_age_and_result_and_skips_a_bad_video(run, monkeypatch):
    cell, _ = run
    eps = agent_episodes(cell, 5)
    assert cleanup.sweep_recordings(cell, now=1001+60)['episodes'] == 0  # younger than 30 min
    (eps[0]/'native_result.json').unlink()
    monkeypatch.setattr(cleanup, 'probe_count', lambda path: 2)  # decodes fewer frames than recorded
    total = cleanup.sweep_recordings(cell, now=10_000)
    assert total['deleted'] == 0
    assert 'mismatch' in json.loads((eps[1]/cleanup.SWEEP_RECEIPT).read_text())['views']['overview']['skipped']
    assert not (eps[0]/cleanup.SWEEP_RECEIPT).exists() and len(list((eps[1]/'recording_frames').glob('*.jpg'))) == 3


def test_end_cleanup_after_a_sweep_still_completes(run):
    cell, _ = run
    eps = agent_episodes(cell, 4)
    cleanup.sweep_recordings(cell, now=10_000)
    result = cleanup.apply(cell)
    assert result['status'] == 'completed'
    assert (eps[0]/'recording_frames/000000.jpg').is_file()


def test_wiring():
    root = Path(cleanup.__file__).parent
    loop = (root/'dev_agent_loop.py').read_text()
    assert "cap_enabled(manifest['configs'][f\"{cell['task_id']}:{cell['seed']}\"],'live_frame_cleanup')" in loop
    assert "if locals().get('sweep_stop') is not None:sweep_stop.set()" in loop
    exp = (root/'dev_experiment.py').read_text()
    assert "schedule(artifact,wait_parent=False)" in exp
    from benchmarks.attention_harness import dev_capability_switches as caps
    assert caps.default('franka')['live_frame_cleanup'] and caps.default('openarm')['live_frame_cleanup']
    assert not caps.enabled({}, 'live_frame_cleanup')
