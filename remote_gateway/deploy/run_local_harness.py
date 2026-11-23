#!/usr/bin/env python3
"""Launch the serial local harness, preserving SIGUSR1 thread dumps and the live link."""
import argparse
import faulthandler
import os
from pathlib import Path
import runpy
import signal
import sys


VALUE_FLAGS = (
    'store', 'artifact-root', 'run-catalog', 'host', 'port', 'robosuite-url',
    'camera-name', 'dev-v2-root', 'memory-service-url', 'dev-v2-memory-store-id',
    'dev-v2-memory-namespace',
)


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument('--code', required=True)
    for name in VALUE_FLAGS:
        result.add_argument('--' + name, required=not name.startswith(('memory-', 'dev-v2-memory-')))
    result.add_argument('--dev-v2-per-run-budget', action='store_true', required=True)
    return result


def harness_argv(args):
    result = []
    for flag in VALUE_FLAGS:
        value = getattr(args, flag.replace('-', '_'))
        if value is not None:
            result.extend(['--' + flag, str(value)])
    result.append('--dev-v2-per-run-budget')
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    memory = [args.memory_service_url, args.dev_v2_memory_store_id, args.dev_v2_memory_namespace]
    if any(memory) and not all(memory):
        raise SystemExit('all three Memory flags are required together')
    code = Path(args.code)  # Deliberately not resolved: the service names the live release link.
    if not code.is_absolute():
        raise SystemExit('--code must be absolute')
    os.environ.update(PYTHONPATH=str(code), PYTHONDONTWRITEBYTECODE='1')
    sys.path.insert(0, str(code))  # runpy uses this process, so changing PYTHONPATH alone is insufficient.
    os.chdir(code)
    faulthandler.enable()
    faulthandler.register(signal.SIGUSR1, all_threads=True)
    sys.argv = ['benchmarks.attention_harness.ui_server', *harness_argv(args)]
    runpy.run_module('benchmarks.attention_harness.ui_server', run_name='__main__', alter_sys=True)


if __name__ == '__main__':
    main()
