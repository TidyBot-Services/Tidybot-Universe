"""GPU-memory floor for starting queued runs (11-24 owner rule).

Below the floor no new run starts; it stays queued and starts when memory frees. Same env var and default as
benchmarks/attention_harness/sim_timeshare.py (the gateway does not import the harness, see __init__.py).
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
