"""RoboCasa's own per-task instruction templates, parsed from the installed source (no simulator needed).

Each Franka task card (franka365/task_text.json) stores the template(s) as `robocasa_lang`; a test regenerates them and
flags tasks whose RoboCasa instruction changed, so the card is re-read against the new wording.

    python scripts/attentionbench/robocasa_lang.py            # check task_text.json against the source
    python scripts/attentionbench/robocasa_lang.py --write    # refresh `robocasa_lang` (then re-read the cards)
    python scripts/attentionbench/robocasa_lang.py --kitchen DIR   # .../robocasa/environments/kitchen

A template is the non-novel `ep_meta["lang"] = ...` assignment(s) of the env's `get_ep_meta` (inherited from a base
class when the env has none); f-string fields stay as `{expr}` because scene objects fill them at run time.
"""
import argparse
import ast
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEXT_PATH = ROOT / 'benchmarks/attention_harness/franka365/task_text.json'
TASKS_PATH = ROOT / 'benchmarks/attention_harness/franka365/tasks.json'
CANDIDATES = (
    '/home/qifei/ab-remote-20261107/sim/runtime/robocasa/robocasa/environments/kitchen',
    '~/文档/Tidybot-Universe/sim/robocasa/robocasa/environments/kitchen',
)


def find_kitchen(path=None):
    for candidate in (path, os.environ.get('ROBOCASA_KITCHEN_DIR'), *CANDIDATES):
        if candidate and (Path(candidate).expanduser() / 'kitchen.py').is_file():
            return Path(candidate).expanduser()
    try:
        import robocasa
        guess = Path(robocasa.__file__).parent / 'environments/kitchen'
        return guess if (guess / 'kitchen.py').is_file() else None
    except ImportError:
        return None


def render(node):
    """String constant, or f-string with `{expr}` fields; None for anything else."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return ''.join(v.value if isinstance(v, ast.Constant) else '{' + ast.unparse(v.value) + '}'
                       for v in node.values)
    return None


def class_index(kitchen):
    classes = {}
    for path in sorted(kitchen.rglob('*.py')):
        for node in ast.parse(path.read_text(encoding='utf-8')).body:
            if isinstance(node, ast.ClassDef):
                classes.setdefault(node.name, node)
    return classes


def templates(classes, name):
    """Instruction template(s) of env `name`: its own get_ep_meta, else the nearest base class that has one."""
    node = classes.get(name)
    while node is not None:
        method = next((n for n in node.body if isinstance(n, ast.FunctionDef) and n.name == 'get_ep_meta'), None)
        found = []
        for sub in ast.walk(method) if method else ():
            if (isinstance(sub, ast.Assign) and len(sub.targets) == 1 and isinstance(sub.targets[0], ast.Subscript)
                    and ast.unparse(sub.targets[0]) == "ep_meta['lang']"):
                text = render(sub.value)
                if text:  # skips `rng.choice(self.novel_instructions)` and the base class's empty string
                    found.append(text)
        if found:
            return found
        node = next((classes[b.id] for b in node.bases if isinstance(b, ast.Name) and b.id in classes), None)
    return []


def generate(kitchen):
    classes = class_index(kitchen)
    return {t['id']: templates(classes, t['env_name']) for t in json.loads(TASKS_PATH.read_text())}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--kitchen')
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args(argv)
    kitchen = find_kitchen(args.kitchen)
    if kitchen is None:
        sys.exit('RoboCasa kitchen source not found; pass --kitchen or set ROBOCASA_KITCHEN_DIR')
    fresh = generate(kitchen)
    cards = json.loads(TEXT_PATH.read_text(encoding='utf-8'))
    stale = [task for task, lang in fresh.items() if cards[task].get('robocasa_lang') != lang]
    if args.write:
        for task, lang in fresh.items():
            cards[task]['robocasa_lang'] = lang
        TEXT_PATH.write_text(json.dumps(cards, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        print(f'wrote robocasa_lang for {len(fresh)} tasks ({len(stale)} changed); re-read these cards: {stale}')
        return 0
    for task in stale:
        print(f'{task}: RoboCasa now says {fresh[task]!r}; card has {cards[task].get("robocasa_lang")!r}')
    return 1 if stale else 0


if __name__ == '__main__':
    sys.exit(main())
