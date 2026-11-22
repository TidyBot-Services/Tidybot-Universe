"""Small owner-only sidecar, never a public execution artifact."""
import json
import re
from pathlib import Path
from .dev_agent_workspace import atomic_write, encode, read_beneath

FILENAME = 'scene-overview.json'
LIMIT = 64 * 1024
SCHEMA = 'attentionbench.scene-overview.v1'


def write_overview(directory, text, phase):
    if not isinstance(text, str) or any(c.isdigit() for c in text):
        raise ValueError('scene overview must be digit-free text')
    if phase not in ('initial', 'final', 'unavailable'):
        raise ValueError('invalid overview phase')
    raw = encode(dict(schema=SCHEMA, phase=phase, text=text))
    if len(raw) > LIMIT: raise ValueError('scene overview exceeds small-file limit')
    Path(directory).mkdir(parents=True, exist_ok=True, mode=0o700)
    atomic_write(directory, FILENAME, raw)


def read_overview(directory, *, phases=('initial', 'final')):
    value = json.loads(read_beneath(directory, FILENAME, LIMIT))
    if not isinstance(value, dict) or value.get('schema') != SCHEMA or value.get('phase') not in phases:
        raise ValueError('scene overview unavailable')
    text = value.get('text')
    if not isinstance(text, str) or not text.strip() or any(c.isdigit() for c in text):
        raise ValueError('invalid overview text')
    return text


def advisor_evidence(view, config, private, eid=None):
    """AI branch only. Exact execution, never fall back to another scene/state."""
    from .dev_advisor_proxy import PROMPT_VERSION
    result = {k: v for k, v in view.items() if k != 'scene_overview'}
    if config['prompt_version'] == PROMPT_VERSION:
        if eid is not None and not re.fullmatch(r'e\d{6}', eid):
            raise ValueError('invalid overview execution id')
        directory = private / 'executions' / eid if eid is not None else private / 'initial-overview'
        try:
            text = read_overview(directory, phases=('final',) if eid is not None else ('initial',))
        except (OSError, ValueError):
            text = 'Scene overview unavailable; use the supplied camera frames and perception.'
        result['scene_overview'] = text
    return result
