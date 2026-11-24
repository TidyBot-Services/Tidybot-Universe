import pytest


@pytest.fixture(autouse=True)
def back_to_back_starts(monkeypatch):
    """The line tests start runs one after another on a fake clock; GPU admission spacing is tested on its own
    (test_gpu_admission.py, which removes these)."""
    monkeypatch.setenv('ATTENTIONBENCH_START_SPACING_SECONDS', '0')
    monkeypatch.setenv('ATTENTIONBENCH_START_RESERVE_MB', '0')
