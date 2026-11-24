"""11-24: the agent view names each scene's seed for the operator's try chips (never for Dev); Franka has none per scene."""
from benchmarks.attention_harness.dev_agent_view import _scene_seeds

SLOTS = {'next_candidate': 2, 'slots': {'2': dict(seed=7, tier='x', replaced=0, verified=False), '3': dict(seed=9, tier='x', replaced=1, verified=True)}}


def test_scene_one_is_the_cells_own_seed_and_the_others_follow_the_slots():
    assert _scene_seeds(SLOTS, dict(seed=4), {}) == {1: 4, 2: 7, 3: 9}


def test_nothing_is_named_when_the_slots_or_the_cell_seed_are_missing_or_for_franka():
    assert _scene_seeds(None, dict(seed=4), {}) is None
    assert _scene_seeds({}, dict(seed=4), {}) is None
    assert _scene_seeds(SLOTS, dict(), {}) is None
    assert _scene_seeds(SLOTS, dict(seed=4), dict(embodiment='franka')) is None
    assert _scene_seeds({'slots': {'2': dict(seed='x'), '3': 'bad'}}, dict(seed=4), {}) is None
