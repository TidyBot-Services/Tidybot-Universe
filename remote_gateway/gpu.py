"""GPU-memory admission for starting queued runs (11-24 owner rule).

Below the floor no new run starts; it stays queued and starts when memory frees. Same env var and default as
benchmarks/attention_harness/sim_timeshare.py (the gateway does not import the harness, see __init__.py).
A run's planners allocate a minute or more after its start, so each run started in the last start_reserve_seconds
counts start_reserve_mb against the reading, and at most one run starts per start_spacing_seconds.
Each value comes from the environment if set, else from gateway.json limits (see admission()).
"""
import os
import subprocess
import time

VRAM_FLOOR_ENV = 'ATTENTIONBENCH_VRAM_FLOOR_MB'
DEFAULT_VRAM_FLOOR_MB = 4096
_CACHE = [None, None]


def free_vram_mb():
    """Minimum free MiB over the host's GPUs, cached 2 s; None when unreadable (never blocks a start)."""
    now = time.monotonic()
    if _CACHE[0] is not None and now - _CACHE[0] < 2:return _CACHE[1]
    try:
        result = subprocess.run(['nvidia-smi', '--query-gpu=memory.free', '--format=csv,noheader,nounits'],
                                capture_output=True, text=True, timeout=5, check=True)
        value = min(int(line.strip()) for line in result.stdout.splitlines())
    except Exception:value = None  # any failure (no nvidia-smi, a test stubbing subprocess) means unknown, never a refused start
    _CACHE[:] = [now, value]
    return value


def vram_floor_mb():
    try:return max(0, int(os.environ.get(VRAM_FLOOR_ENV, DEFAULT_VRAM_FLOOR_MB)))
    except ValueError:return DEFAULT_VRAM_FLOOR_MB


def below_floor(value):
    return value is not None and value < vram_floor_mb()


RUN_SLOTS_ENV = 'ATTENTIONBENCH_RUN_SLOTS'
SPACING_ENV = 'ATTENTIONBENCH_START_SPACING_SECONDS'
RESERVE_ENV = 'ATTENTIONBENCH_START_RESERVE_MB'
RESERVE_SECONDS_ENV = 'ATTENTIONBENCH_START_RESERVE_SECONDS'


def _env(name, default, kind=int):
    try:return max(0, kind(os.environ[name]))
    except (KeyError, ValueError):return default


def admission(limits):
    """The values that decide a start now: environment overrides gateway.json limits."""
    return dict(run_slots=max(1, _env(RUN_SLOTS_ENV, limits.run_slots)), spacing=_env(SPACING_ENV, limits.start_spacing_seconds, float),
                reserve_mb=_env(RESERVE_ENV, limits.start_reserve_mb), reserve_seconds=_env(RESERVE_SECONDS_ENV, limits.start_reserve_seconds, float),
                floor_mb=vram_floor_mb())


def short_of_memory(free, started, now, values):
    """True when the reading minus the reservations of recent starts is below the floor; an unknown reading never blocks."""
    if free is None:return False
    recent = sum(now - at < values['reserve_seconds'] for at in started)
    return free - values['reserve_mb'] * recent < values['floor_mb']
