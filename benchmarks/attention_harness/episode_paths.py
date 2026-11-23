"""Episode discovery shared by Dev recording readers, for any robot."""
from pathlib import Path

from . import run_storage

# Kept for batch readers that enumerate legacy recording filenames.
EPISODE_GLOBS = ('openarm365-dev-*', 'franka365-dev-*')
RECORDING_SOURCES = ('native-physics.jsonl', 'scene.xml', 'reset_receipt.json', 'rpc-receipts.jsonl')


def episode_folders(root, *, require_sources=False):
    """Prefer source-backed recordings for any robot; retain source-less legacy folders.

    Return all candidates so callers can refuse ambiguous recordings. Symlinked
    episode directories are never candidates. Compacted sources count as present.
    Extra-scene 3D routes require sources even when a cached bundle exists.
    """
    folders = [p for p in Path(root).glob('*') if p.is_dir() and not p.is_symlink()]
    recorded = [p for p in folders if all(run_storage.exists(p/name) for name in RECORDING_SOURCES)]
    return recorded if require_sources else recorded or folders
