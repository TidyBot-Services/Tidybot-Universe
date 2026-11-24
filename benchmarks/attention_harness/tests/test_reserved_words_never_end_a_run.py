"""11-24 (user: "以后不要出现这种问题"): agent-written text with a reserved word never ends a run, and an error message keeps its meaning."""
import pytest
from benchmarks.attention_harness import dev_help, dev_version_history, dev_agent_diagnostics as diag


def test_eval_advice_with_a_reserved_word_is_kept_with_the_word_replaced():
    # devexp-916d… / b13d… / ecfd… / aba6…: Eval wrote this and the whole run ended at the version history.
    advice = 'Advance in short steps, close only after reaching the knob, and verify the final OFF state with the native evaluator.'
    history = dev_version_history.bounded([{'version': 2, 'eval': {'passed': False, 'reason': advice}}])
    reason = history['entries'][0]['eval']['reason']
    assert 'evaluator' not in reason and dev_help.RESERVED in reason and reason.startswith('Advance in short steps')


def test_a_private_field_name_still_raises():
    with pytest.raises(ValueError):dev_help.public_screen(dev_help.withhold_words({'native_success': True}))


def test_an_error_message_keeps_its_type_and_says_when_it_is_not_the_code():
    # 11-24 01:45: the Dev only saw "[artifact withheld by public screening]" and kept rewriting working code.
    text = diag.redact_text('ValueError: resource source drift: /home/qifei/ab-remote/releases/d51895d03e0f/benchmarks/attention_harness/ui/live.js')
    assert text.startswith('ValueError: resource source drift') and '/home' not in text and 'not your code' in text
    assert diag.safe_text(text)
    assert 'not your code' in diag.redact_text('RuntimeError: Native startup failed: HTTPError: HTTP Error 503: Service Unavailable')
    assert diag.redact_text('KeyError: reward') == 'KeyError: [reserved word]'
