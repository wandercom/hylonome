"""Quoting a known answer still asks the person to type it."""
import pytest
from tests.test_attention import ask, assess, contract as contract, item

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


@pytest.mark.parametrize('statement', [
    'The reply now includes the map.',
    'The type now fits the legend.',
    'The reply "north" gives the direction.',
    'The file type ‘note’ is available.',
    'The legend uses “yes” and “no”.',
])
def test_ordinary_wording_does_not_ask_for_a_typed_answer(contract, statement):
    report = assess(contract, item(work='Map', replies_to='map-9', statement=statement))
    assert report['accepted'] and report['findings'] == []
