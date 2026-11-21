"""Scene-owned language, separate from the frozen task prompt and identity."""
import unicodedata


def valid_language(value):
    return (isinstance(value, str) and bool(value.strip()) and len(value) <= 400
            and not any(c.isdigit() or unicodedata.category(c).startswith('C')
                        or c in '\u2028\u2029' for c in value))


def scene_instruction(env, config):
    value = (env.get_ep_meta() or {}).get('lang')
    if valid_language(value):
        return dict(instruction=value, instruction_source='scene')
    return dict(instruction=config['task_prompt'], instruction_source='task_prompt')


def public_instruction(value):
    """Explicit semantic metadata projection; retain all existing text guards."""
    from benchmarks.attention_harness.dev_agent_diagnostics import screen_text
    text = value.get('instruction')
    source = value.get('instruction_source')
    if (source in ('scene', 'task_prompt') and valid_language(text)
            and screen_text(text) == text):
        return dict(instruction=text, instruction_source=source)
    return {}
