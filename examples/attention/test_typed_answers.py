"""A quoted yes or no can report an answer. Asking for one requires a button."""
import pytest
from tests.test_attention import appearance, ask, assess, contract as contract, item

YES = ['"yes"', "'yes'", '“yes”', '‘yes’']
NO = ['"no"', "'no'", '“no”', '‘no’']


def assert_rejected(report, rule, pointer='/items/0/statement'):
    assert not report['accepted']
    finding, = report['findings']
    assert (finding['type'], finding['rule'], finding['pointer']) == ('violation', rule, pointer)


@pytest.mark.parametrize('yes', YES)
def test_a_choice_cannot_also_request_a_quoted_yes_by_reply(contract, yes):
    answer = {'form': 'choose', 'options': [{'label': 'Publish map'}, {'label': 'Keep draft'}]}
    report = assess(contract, item(work='Map', statement=f'Reply {yes} to publish the map.', ask=ask(answer=answer)))
    assert_rejected(report, 'answer-in-text')


@pytest.mark.parametrize('no', NO)
def test_a_choice_cannot_also_ask_for_a_typed_no(contract, no):
    answer = {'form': 'choose', 'options': [{'label': 'Keep sketch'}, {'label': 'Remove sketch'}]}
    report = assess(contract, item(work='Sketch', statement=f'Type {no} to keep the sketch.', ask=ask(answer=answer)))
    assert_rejected(report, 'answer-in-text')


@pytest.mark.parametrize('no', NO)
def test_a_reply_cannot_request_a_quoted_no(contract, no):
    report = assess(contract, item(work='Sketch', replies_to='sketch-4',
                                   statement=f'Reply {no} to leave the sketch alone.'))
    assert_rejected(report, 'ask-in-prose')


@pytest.mark.parametrize('yes', YES)
def test_news_cannot_ask_for_a_typed_yes(contract, yes):
    report = assess(contract, item(work='Palette', changes='The palette is ready',
                                   statement=f'Type {yes} to accept the palette.'))
    assert_rejected(report, 'ask-in-prose')


def test_a_quoted_answer_in_a_reply_points_to_the_text_shown(contract):
    shown = [{'place': 'conversation', 'text': 'REPLY “YES” TO SEND THE MAP.'}]
    report = assess(contract, item(work='Map', replies_to='map-9', statement='The map is ready.', shown=shown))
    assert_rejected(report, 'ask-in-prose', '/items/0/shown/0/text')


def test_a_reply_cannot_request_a_quoted_yes_mid_sentence(contract):
    report = assess(contract, item(work='Map', replies_to='map-9', statement='Please reply “yes” to send the map.'))
    assert_rejected(report, 'ask-in-prose')


@pytest.mark.parametrize('answer', YES + NO)
def test_an_answered_ask_can_show_the_recorded_reply(contract, answer):
    outcome = f'The reply {answer} was recorded.'
    shown = [appearance('record', None, None, state='answered', control=False, text=outcome)]
    report = assess(contract, item(ask=ask('answered', outcome=outcome), shown=shown))
    assert report['accepted'] and report['findings'] == []


@pytest.mark.parametrize('statement', [
    'The reply “yes” was recorded',
    'The reply "no" took a minute.',
    "The answer type 'yes' was added.",
    'The answer type ‘no’ is available.',
    'The reply now includes the map.',
    'The type now fits the legend.',
    'The reply "north" gives the direction.',
    'The file type ‘note’ is available.',
    'The legend uses “yes” and “no”.',
])
def test_ordinary_wording_does_not_ask_for_a_typed_answer(contract, statement):
    report = assess(contract, item(work='Map', replies_to='map-9', statement=statement))
    assert report['accepted'] and report['findings'] == []
