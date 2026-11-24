"""Only the disposable Overview changes; recorder evidence and execution survive live faults."""
import ast
import hashlib
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from PIL import Image

from openarm365_dev_v2 import extra_views as xv


@pytest.fixture(autouse=True)
def finish_live_publications(monkeypatch):
    yield
    # Finish before monkeypatch restores worker dependencies or tmp_path can be removed.
    assert xv.flush(5)


def recorder(tmp_path, size=(1920, 1080)):
    directory=tmp_path/'recording_frames';directory.mkdir()
    rgb=np.random.default_rng(4).integers(80, 120, (size[1], size[0], 3), dtype=np.uint8)
    Image.fromarray(rgb).save(directory/'000000.jpg', quality=95)
    (directory/'frames.jsonl').write_text('{"source":"recorded-q95"}\n')
    return NS(directory=directory, count=1, last_sequence=4)


def test_overview_live_copy_is_small_atomic_and_hashes_its_own_bytes(tmp_path):
    rec=recorder(tmp_path)
    before={p.name:(p.read_bytes(), p.stat().st_mtime_ns) for p in rec.directory.iterdir()}
    assert xv.publish_recorded_frame(rec,tmp_path,{'dev_version':'2'},'e'*32,4,keep=xv.LIVE_KEEP)
    assert xv.flush(5)
    row=json.loads((tmp_path/'live/latest.json').read_bytes());image=tmp_path/'live'/row['file']
    with Image.open(image) as preview:
        assert preview.size==(1280,720) and not preview.info.get('progressive')
        assert __import__('PIL.JpegImagePlugin',fromlist=['get_sampling']).get_sampling(preview)==2
    assert (row['source_width'],row['source_height'])==(1280,720)
    assert image.stat().st_size < min(150000,len(before['000000.jpg'][0]))
    assert row['sha256']==hashlib.sha256(image.read_bytes()).hexdigest()
    assert {p.name:(p.read_bytes(), p.stat().st_mtime_ns) for p in rec.directory.iterdir()}==before
    assert not list((tmp_path/'live').glob('*.tmp'))
    assert not xv.publish_recorded_frame(rec,tmp_path,{},'e'*32,5)
    rec.count=0
    assert not xv.publish_recorded_frame(rec,tmp_path,{},'e'*32,4)


@pytest.mark.parametrize('corrupt',[False,True])
def test_resize_failure_copies_original_atomically_with_source_dimensions(tmp_path,monkeypatch,corrupt):
    rec=recorder(tmp_path,(1600,900));source=rec.directory/'000000.jpg'
    if corrupt:source.write_bytes(b'corrupt JPEG')
    original=source.read_bytes()
    def fail(*args,**kwargs):raise RuntimeError('resize fault')
    monkeypatch.setattr(Image.Image,'resize',fail)
    assert xv.publish_recorded_frame(rec,tmp_path,{},'e'*32,4)
    assert xv.flush(5)
    row=json.loads((tmp_path/'live/latest.json').read_bytes());raw=(tmp_path/'live'/row['file']).read_bytes()
    assert raw==original==source.read_bytes()
    assert row['sha256']==hashlib.sha256(raw).hexdigest()
    assert (row['source_width'],row['source_height'])==((1920,1080) if corrupt else (1600,900))
    assert not list((tmp_path/'live').glob('*.tmp'))


def test_publication_returns_without_waiting_for_slow_encode(tmp_path, monkeypatch):
    rec = recorder(tmp_path)
    save = Image.Image.save
    started = threading.Event()

    def slow_encode(*args, **kwargs):
        started.set()
        time.sleep(.3)
        return save(*args, **kwargs)

    monkeypatch.setattr(Image.Image, 'save', slow_encode)
    start = time.perf_counter()
    assert xv.publish_recorded_frame(rec, tmp_path, {}, 'e'*32, 4)
    elapsed = time.perf_counter() - start
    assert elapsed < .1
    assert started.wait(2)
    assert not xv.flush(.01)
    assert xv.flush(5)
    assert (tmp_path/'live/frame-000004.jpg').is_file()


def test_latest_wins_is_monotonic_and_uses_captured_bytes_and_version(tmp_path, monkeypatch):
    rec = recorder(tmp_path)
    context = {'dev_version': '2'}
    started, release = threading.Event(), threading.Event()
    published = []
    publish = xv._publish_live_job

    def blocked_publish(job):
        if job.sequence == 4:
            started.set()
            assert release.wait(3)
        publish(job)
        published.append(job.sequence)

    monkeypatch.setattr(xv, '_publish_live_job', blocked_publish)
    try:
        assert xv.publish_recorded_frame(rec, tmp_path, context, 'e'*32, 4, keep=2)
        assert started.wait(2)
        for sequence in (8, 12, 8, 4):
            rec.last_sequence = sequence
            assert xv.publish_recorded_frame(rec, tmp_path, context, 'e'*32, sequence, keep=2)
        (rec.directory/'000000.jpg').unlink()
        context['dev_version'] = '99'
    finally:
        release.set()
    assert xv.flush(5)
    assert published == [4, 12]
    row = json.loads((tmp_path/'live/latest.json').read_text())
    assert (row['sequence'], row['version']) == (12, 2)
    with Image.open(tmp_path/'live'/row['file']) as preview:
        assert preview.size == (1280, 720)

    (rec.directory/'000000.jpg').write_bytes(b'next JPEG')
    for sequence in (8, 12):  # Older and duplicate submissions cannot replace latest after flush either.
        rec.last_sequence = sequence
        assert xv.publish_recorded_frame(rec, tmp_path, context, 'e'*32, sequence, keep=2)
    assert xv.flush(5)
    assert published == [4, 12]
    rec.last_sequence = 16
    assert xv.publish_recorded_frame(rec, tmp_path, context, 'e'*32, 16, keep=2)
    assert xv.flush(5)
    assert published == [4, 12, 16]
    assert sorted(p.name for p in (tmp_path/'live').glob('frame-*.jpg')) == [
        'frame-000012.jpg', 'frame-000016.jpg']


def test_worker_fault_is_quiet_and_next_frame_still_publishes(tmp_path):
    rec = recorder(tmp_path)
    live = tmp_path/'live'
    live.mkdir()
    (live/'latest.tmp').mkdir()
    assert xv.publish_recorded_frame(rec, tmp_path, {}, 'e'*32, 4)
    assert xv.flush(5)
    assert 'IsADirectoryError' in xv.last_live_error
    assert not (live/'error.json').exists()
    assert not (live/'latest.json').exists()
    (live/'latest.tmp').rmdir()
    rec.last_sequence = 8
    assert xv.publish_recorded_frame(rec, tmp_path, {}, 'e'*32, 8)
    assert xv.flush(5)
    assert json.loads((live/'latest.json').read_text())['sequence'] == 8
    assert (rec.directory/'000000.jpg').is_file()


def test_openarm_live_publication_fault_cannot_reach_execution_or_disable_extra_views():
    # Exercise the actual nested callback without loading the simulator/worker process.
    tree=ast.parse((Path(__file__).parents[1]/'worker.py').read_text())
    callback=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='capture')
    calls=[]
    def fail(*args):raise OSError('live publication fault')
    scope=dict(stride=4,recorder=NS(count=1,last_sequence=4),env=None,episode='e'*32,context={},
               args=NS(evidence=None),capture_human_view=lambda *args:calls.append('recorded'),
               publish_recorded_frame=fail,extra=NS(capture=lambda seq:calls.append(('extra',seq))))
    exec(compile(ast.Module(body=[callback],type_ignores=[]),'worker capture','exec'),scope)
    scope['capture'](4)
    assert calls==['recorded',('extra',4)]
