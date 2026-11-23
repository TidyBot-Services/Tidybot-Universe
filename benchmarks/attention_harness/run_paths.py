"""Find a run's files again after the data directory was renamed, moved or reached through a symlink (data-paths.md).

Run records hold absolute paths from the day the run was written. A recorded path is only a hint: take what follows
`.../runs/<run id>/` and join it to the runs root this process serves now. The result is inside a known runs root by
construction; callers still refuse symlinks and escapes exactly as before."""
import os
from pathlib import Path
import re

RUNS_ROOT_ENV = 'ATTENTIONBENCH_RUNS_ROOT'
RUN_ID = re.compile(r'devexp-[0-9a-f]{24}')
_ROOTS = []


def register_runs_root(path):
    """The runs root this process serves (DailyDevV2 registers its own). Kept as the resolved real directory."""
    root = Path(path).resolve()
    if root not in _ROOTS:
        _ROOTS.append(root)


def runs_roots():
    extra = [Path(p).resolve() for p in filter(None, os.environ.get(RUNS_ROOT_ENV, '').split(os.pathsep))]
    return [*_ROOTS, *(r for r in extra if r not in _ROOTS)]


def reanchor(path):
    """Same path if it is already under a current runs root (or names no run); otherwise the same run's file under the
    current runs root when that exists there; otherwise the recorded path unchanged."""
    path = Path(os.path.abspath(path))
    roots = runs_roots()
    if not roots or any(path == r or r in path.parents for r in roots):
        return path
    parts = path.parts
    for i in range(len(parts)-1, 0, -1):
        if parts[i-1] == 'runs' and RUN_ID.fullmatch(parts[i]):
            for root in roots:
                candidate = root.joinpath(*parts[i:])
                if os.path.lexists(root/parts[i]):
                    return candidate
            break
    return path


def anchored(path):
    """reanchor, then the older host-declared alias (ATTENTIONBENCH_DATA_ROOT_ALIAS) for paths that carry no run id."""
    new = reanchor(path)
    if new != Path(os.path.abspath(path)):
        return new
    from .frame_cleanup import _unalias
    return _unalias(new)
