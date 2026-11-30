"""11-27: Franka docs say what every SDK call really returns (revision 2026-11-27); sealed runs keep their text.

EASY15 (11-26): the docs said motion calls return None and gave no shape for get_eef_pose / get_base_pose; agents
indexed get_eef_pose()[0] (KeyError) or read .position off a dict. Shapes below were measured from 11-26 traces.
"""
import pytest

from benchmarks.attention_harness import dev_capability_switches as caps
from benchmarks.attention_harness.dev_tasks import SDK_DOCS_REVISION, SDK_DOCS_REVISIONS, sdk_docs_revised
from benchmarks.attention_harness.franka365 import sdk


def config(revision):
    c = dict(embodiment='franka', arm_motion='long', dev_capabilities=caps.default('franka'))
    if revision:c['sdk_docs_revision'] = revision
    return c


def test_new_runs_get_the_measured_return_shapes():
    assert SDK_DOCS_REVISIONS[:2] == ('2026-11-25', '2026-11-27') and SDK_DOCS_REVISION == SDK_DOCS_REVISIONS[-1]
    text = sdk.prompt(config(SDK_DOCS_REVISION))
    assert sdk.MOTION_RETURNS_OLD not in text and sdk.MOTION_RETURNS_20261127 in text
    assert '{"position": [x, y, z], "quaternion_xyzw": [x, y, z, w]}' in text


def test_the_27_revision_keeps_its_sealed_text_without_dropped():
    text = sdk.prompt(config('2026-11-27'))
    assert sdk.MOTION_RETURNS_20261127 in text and sdk.DROPPED_TEXT not in text
    assert sdk.DROPPED_TEXT in sdk.prompt(config('2026-11-27b'))


@pytest.mark.parametrize('revision', [None, '2026-11-25'])
def test_older_runs_keep_their_sealed_text(revision):
    text = sdk.prompt(config(revision))
    assert sdk.MOTION_RETURNS_OLD in text and sdk.MOTION_RETURNS_20261127 not in text


def test_revision_order_and_unknown_revisions():
    assert sdk_docs_revised(config('2026-11-25')) and sdk_docs_revised(config('2026-11-27'))
    assert not sdk_docs_revised(config('2026-11-25'), '2026-11-27') and not sdk_docs_revised(config(None))
    with pytest.raises(ValueError):sdk_docs_revised(config('2026-12-01'))


def test_27c_documents_the_velocity_stop_and_27b_keeps_its_text():
    old = sdk.prompt(config('2026-11-27b'))
    assert sdk.VELOCITY_STOPPED_TEXT not in old
    new = sdk.prompt(config('2026-11-27c'))
    assert sdk.VELOCITY_STOPPED_TEXT in new and sdk.DROPPED_TEXT in new
    if sdk.MOTION_ABORTED_OLD in old:
        assert sdk.MOTION_ABORTED_OLD not in new and sdk.MOTION_ABORTED_20261127C in new


def test_27d_documents_the_owner_limits_and_27c_keeps_its_text():
    # A 27c run has no contact_details (ON by default only since 11-30; its text names contact=True in the hint).
    old = dict(config('2026-11-27c'), dev_capabilities=dict(caps.default('franka'), contact_details=False))
    assert 'contact=True' not in sdk.prompt(old)
    long = sdk.prompt(config('2026-11-27d'))
    assert sdk.limits_text_20261127d(config('2026-11-27d')) in long
    assert 'contact=True' in long and '12 mrad' in long and '25 mm / 0.25 rad' in long and 'endpoint_not_reached' in long
    short = sdk.prompt(dict(config('2026-11-27d'), arm_motion='short'))
    assert '4 mrad' in short and '10 mm / 0.1 rad' in short
