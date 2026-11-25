"""Franka task cards stay consistent with RoboCasa's own per-task instruction (ep_meta["lang"]); no simulator needed."""
import json
import re

import pytest

from scripts.attentionbench import robocasa_lang

CARDS = json.loads(robocasa_lang.TEXT_PATH.read_text(encoding='utf-8'))
LOCATIONS = ('cabinet', 'fridge', 'drawer', 'sink', 'plate', 'toaster', 'ice bowl', 'dining counter')
MENTION = re.compile(r'\b(?:from|in|into|on|onto) (?:the |a )?(?:open )?(%s)\b' % '|'.join(LOCATIONS))


def card_text(task):
    return ' '.join(s['text'] for s in CARDS[task]['sentence']).lower()


@pytest.mark.parametrize('task', sorted(CARDS))
def test_card_stores_the_robocasa_instruction(task):
    lang = CARDS[task].get('robocasa_lang')
    assert lang and all(isinstance(t, str) and t.strip() for t in lang), (
        f'{task}: run `python scripts/attentionbench/robocasa_lang.py --write`, then re-read the card against it')


@pytest.mark.parametrize('task', sorted(CARDS))
def test_card_names_every_object_location_robocasa_names(task):
    """RoboCasa says where things come from / go ("from the cabinet", "in the sink"); the card must say it too."""
    text = card_text(task) + ' ' + CARDS[task]['title'].lower()
    for template in CARDS[task]['robocasa_lang']:
        for place in set(MENTION.findall(template.lower())):
            assert place in text, f'{task}: RoboCasa mentions the {place}; the card does not'


def test_robocasa_instruction_templates_match_the_installed_source():
    kitchen = robocasa_lang.find_kitchen()
    if kitchen is None:
        pytest.skip('RoboCasa kitchen source not found (set ROBOCASA_KITCHEN_DIR)')
    fresh = robocasa_lang.generate(kitchen)
    changed = {t: lang for t, lang in fresh.items() if CARDS[t].get('robocasa_lang') != lang}
    assert not changed, ('RoboCasa changed these instructions: re-read each card, fix steps.py/task_text.json if needed, '
                         f'then run robocasa_lang.py --write: {changed}')
