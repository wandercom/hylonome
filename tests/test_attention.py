"""Attention contract: facts decide the level, and every surface shows it the same way.

Expected levels, places and marks are authored here from docs/design/ATTENTION.md, never read
back from the contract under test. Fixtures are invented messages.
"""
from copy import deepcopy
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread
import time
import pytest
from kinbase_design import attention
from kinbase_design.findings import location

ROOT = Path(__file__).parents[1]
AT = '2027-03-02T09:00:00-06:00'
BUTTONS = {'form': 'choose', 'options': [{'label': 'Send it'}, {'label': 'Keep the draft'}]}


@pytest.fixture
def contract():
    return attention.load(ROOT/'library')


def item(id='a', **facts):
    value = {'id': id, 'work': 'Invoice', 'statement': 'The invoice is ready.', 'at': AT, **deepcopy(facts)}
    if 'ask' in value:
        value['ask'].setdefault('decision', id)
    return value


def ask(state='open', **facts):
    return {'state': state, 'answer': deepcopy(BUTTONS), **facts}


def loss(by, what='the discount ends'):
    return {'what': what, 'by': by}


def assess(contract, *items, **feed):
    value = {'schema': 'kinbase-attention/1', 'at': AT, 'items': list(items), 'work': [], **feed}
    report = attention.assess(contract, value)
    for finding in report['findings']:
        assert location(value, finding['pointer']) == (finding['pointer'], finding['observed'])
    return report


def rules(report):
    return {finding['rule'] for finding in report['findings']}


@pytest.mark.parametrize('facts, level, place, delivery', [
    ({'ask': ask(loss=loss('2027-03-02T17:00:00-06:00'))}, 'now', 'asks', 'interrupt'),
    ({'ask': ask(loss=loss('2027-03-03T09:00:00-06:00'))}, 'now', 'asks', 'interrupt'),
    ({'ask': ask(loss=loss('2027-03-05T17:00:00-06:00'))}, 'can-wait', 'asks', 'list'),
    ({'ask': ask()}, 'can-wait', 'asks', 'list'),
    ({'changes': 'They were about to pay the old total.'}, 'news', 'conversation', 'batch'),
    ({'replies_to': 'q1'}, 'reply', 'conversation', 'answer'),
    ({'ask': ask('answered', outcome='The invoice went out.')}, 'record', 'record', 'never'),
    ({}, 'record', 'record', 'never'),
])
def test_level_place_and_delivery_follow_from_facts(contract, facts, level, place, delivery):
    report = assess(contract, item(**facts))
    assert report['accepted']
    assert report['items'] == [{'id': 'a', 'level': level, 'delivery': delivery, 'place': place}]


def test_quiet_holds_news_and_still_lets_now_through(contract):
    report = assess(contract, item('n', changes='The total moved.'),
                    item('u', ask=ask(loss=loss('2027-03-02T10:00:00-06:00'))), quiet=True)
    assert {i['id']: i['delivery'] for i in report['items']} == {'n': 'hold', 'u': 'interrupt'}


def test_a_sender_cannot_declare_a_level(contract):
    assert rules(assess(contract, item(level='now'))) == {'level-declared'}


@pytest.mark.parametrize('by', ['2027-03-01T17:00:00-06:00', AT])
def test_a_loss_that_already_happened_never_interrupts(contract, by):
    late = item(ask=ask(loss=loss(by)), shown=[appearance(marker='🔴', word='Now')])
    report = assess(contract, late)
    assert rules(report) == {'loss-elapsed', 'place', 'marker'} and report['cost']['read_for_nothing'] == 1
    assert report['items'] == [{'id': 'a', 'level': 'record', 'delivery': 'never', 'place': 'record'}]
    assert assess(contract, item(ask=ask('expired', outcome='The discount ended.', loss=loss(by))))['accepted']


def test_one_decision_interrupts_once_whoever_asks_and_in_whatever_words(contract):
    urgent = ask(decision='invoice-7', loss=loss('2027-03-02T12:00:00-06:00'))
    report = assess(contract, item('chat', statement='Shall the bill go out today?', ask=ask(decision='invoice-7')),
                    item('list', ask=urgent), item('mail', statement='Approve invoice 7.', ask=urgent))
    assert not report['accepted'] and 'one-decision' in rules(report)
    assert [i['id'] for i in report['items'] if i['delivery'] != 'never'] == ['list']


def test_an_answered_decision_is_not_asked_again_but_a_closed_ask_can_be_replaced(contract):
    again = item('b', ask=ask(decision='invoice-7'))
    answered = assess(contract, again, item(ask=ask('answered', decision='invoice-7', outcome='Sent.')))
    assert rules(answered) == {'one-decision'} and {i['delivery'] for i in answered['items']} == {'never'}
    assert assess(contract, again, item(ask=ask('replaced', decision='invoice-7', outcome='Asked again as b.')))['accepted']


def test_a_decision_id_in_other_capitals_is_the_same_decision(contract):
    assert rules(assess(contract, item(ask=ask(decision='INV-7')), item('b', ask=ask(decision='inv-7')))) == {'one-decision'}


@pytest.mark.parametrize('facts, expected', [
    ({'ask': ask('replaced', outcome='Asked again.')}, {'control-without-ask'}),
    ({'ask': ask('answered', outcome='Sent.')}, {'control-without-ask'}),
    ({}, {'control-without-ask'}),
])
def test_only_an_open_ask_has_a_control(contract, facts, expected):
    state = facts.get('ask', {}).get('state')
    seen = appearance('record', None, None, state=state, text=facts.get('ask', {}).get('outcome', 'The invoice is ready.'))
    assert rules(assess(contract, item(**facts, shown=[seen]))) == expected
    assert rules(assess(contract, item(**facts, shown=[{**seen, 'control': False}]))) == set()


def test_an_ask_without_a_decision_id_cannot_be_told_from_a_repeat(contract):
    for decision in (None, ' ', ['invoice-7'], 'invoice-7 ', ' invoice-7', 'invoice\u200b-7', 'invoice-7\n'):
        assert rules(assess(contract, item(ask=ask(decision=decision)))) == {'decision'}


def test_crowding_the_top_level_is_sent_back_for_review(contract):
    urgent = [item(f'u{n}', ask=ask(loss=loss('2027-03-02T12:00:00-06:00'))) for n in range(2)]
    crowded = assess(contract, *urgent)
    assert crowded['accepted'] and crowded['needs_review'] == 1 and rules(crowded) == {'now-crowded'}
    assert assess(contract, *urgent, *(item(f'w{n}', ask=ask()) for n in range(8)))['needs_review'] == 0


def test_order_is_level_then_loss_then_age_and_new_items_do_not_move_old_ones(contract):
    old, new = item('old', ask=ask(), at='2027-03-01T09:00:00-06:00'), item('new', ask=ask())
    later = item('later', ask=ask(loss=loss('2027-03-02T20:00:00-06:00')))
    sooner = item('sooner', ask=ask(loss=loss('2027-03-02T11:00:00-06:00')))
    report = assess(contract, item('kept'), new, later, item('news', changes='x'), old, sooner)
    assert [i['id'] for i in report['items']] == ['sooner', 'later', 'old', 'new', 'news', 'kept']


def appearance(place='asks', marker='🔶', word='Can wait', **seen):
    return {'place': place, 'marker': marker, 'word': word, 'state': 'open', 'control': True,
            'text': 'The invoice is ready.', **seen}


@pytest.mark.parametrize('member', ['control', 'state', 'text'])
def test_what_nobody_observed_is_unknown_and_does_not_pass(contract, member):
    seen = appearance()
    del seen[member]
    report = assess(contract, item(ask=ask(), shown=[seen]))
    assert not report['accepted'] and rules(report) == {'unobserved'}
    assert (report['cost']['unknown'], report['cost']['searches']) == (1, 0)


@pytest.mark.parametrize('facts, shown, expected', [
    ({'ask': ask()}, [appearance(state='open', control=True)], set()),
    ({'ask': ask()}, [appearance('conversation')], {'place'}),
    ({'ask': ask()}, [appearance(marker='🔴')], {'marker'}),
    ({'ask': ask()}, [appearance(word='Whenever')], {'marker'}),
    ({'ask': ask()}, [appearance(control=False)], {'control-with-statement'}),
    ({'ask': ask()}, [{key: value for key, value in appearance().items() if key != 'place'}], {'unobserved'}),
    ({}, [{'text': 'Nobody noted where.'}], {'unobserved'}),
    ({'ask': ask()}, [appearance(text=' \u200b')], {'unobserved'}),
    # Closed, in its place and without a button, but still wearing the question.
    ({'ask': ask('answered', outcome='Sent.')}, [appearance('record', None, None, state='answered', control=False)], {'stale'}),
    ({'ask': ask('answered', outcome='Sent.')}, [appearance('record', None, None, state='answered', control=False, text='Sent.')], set()),
    ({'ask': ask()}, [appearance(), appearance()], {'one-appearance'}),
    # The same ask again as a list to type a number from, under its own buttons.
    ({'ask': ask()}, [appearance(control=True), appearance('conversation', None, None, text='Which?\n1. Send it\n2. Keep it')],
     {'place', 'marker', 'one-appearance', 'answer-in-text'}),
    # A chat line still announces an ask that was answered in the list.
    ({'ask': ask('answered', outcome='Sent.')}, [appearance('conversation', '🔴', 'Now', state='open')],
     {'place', 'marker', 'stale', 'control-without-ask'}),
    # A list called Important, in which every running task carries the mark.
    ({}, [appearance('record', '🔴', 'Now', control=False)], {'marker'}),
])
def test_what_was_shown_is_compared_with_the_one_look_and_place(contract, facts, shown, expected):
    assert rules(assess(contract, item(**facts, shown=shown))) == expected


SHOWN = [appearance(state='open', control=True)]


@pytest.mark.parametrize('kind, ask_facts, shown, rule', [
    ('buried in a block of text', ask(), [appearance(control=True, text='The draft is done. The invoice is ready. More follows.')], 'answer-in-text'),
    ('a phrase to type', ask(), [appearance(control=True, text='The invoice is ready. Reply yes to send it.')], 'answer-in-text'),
    ('a number to type', ask(), [appearance(control=True, text='1. Send it\n2. Keep the draft')], 'answer-in-text'),
    ('checkboxes', {'state': 'open', 'answer': {**BUTTONS, 'form': 'checkbox'}}, SHOWN, 'answer-form'),
    ('radio buttons', {'state': 'open', 'answer': {**BUTTONS, 'form': 'radio'}}, SHOWN, 'answer-form'),
    ('a text field for a known answer', {'state': 'open', 'answer': {'form': 'words', 'prompt': 'Send it?', 'submit': 'Send'}}, SHOWN, 'answer-form'),
    ('buttons somewhere else', ask(), [appearance(control=False)], 'control-with-statement'),
    ('in the conversation', ask(), [appearance('conversation', control=True)], 'place'),
    ('in both', ask(), [appearance(control=True), appearance('conversation', control=True)], 'one-appearance'),
])
def test_every_other_way_to_put_an_ask_collapses_into_one(contract, kind, ask_facts, shown, rule):
    assert rule in rules(assess(contract, item(ask=ask_facts, shown=shown))), kind
    assert rules(assess(contract, item(ask=ask(), shown=SHOWN))) == set()


@pytest.mark.parametrize('answer, expected', [
    ({'form': 'choose', 'options': [{'label': 'Send it'}]}, set()),
    ({'form': 'words', 'prompt': 'Your note', 'why': 'It is signed by them.', 'submit': 'Use this note'}, set()),
    ({'form': 'act', 'open': 'Open key settings', 'done': 'I made the key'}, set()),
    ({'form': 'radio', 'options': [{'label': 'Send it'}, {'label': 'Keep it'}]}, {'answer-form'}),
    ({}, {'answer-form'}),
    ({'form': 'words', 'prompt': 'Your note', 'submit': 'Use this note'}, {'answer-form'}),
    ({'form': 'act', 'open': 'Open key settings'}, {'answer-form'}),
    ({'form': 'choose', 'options': []}, {'answer-options'}),
    ({'form': 'choose', 'options': [{'label': f'Plan {n}'} for n in range(5)]}, {'answer-options'}),
    ({'form': 'choose', 'options': [{'label': 'Send it'}, {'label': 'Send it'}]}, {'answer-label'}),
    ({'form': 'choose', 'options': [{'label': 'Send it'}, {'label': ' send  \u200bit '}]}, {'answer-label'}),
    ({'form': 'act', 'open': 'Open key settings', 'done': 'Open key settings'}, {'answer-label'}),
    ({'form': 'choose', 'options': [{'label': ['Send it']}, {'label': {}}]}, {'answer-label'}),
    ({'form': 'choose', 'options': [{'label': '\u200b'}]}, {'answer-label'}),
    ({'form': 'choose', 'options': ['Send it']}, {'answer-options'}),
    ({'form': ['choose']}, {'answer-form'}),
    ({'form': 'choose', 'options': [{'label': 'Yes'}, {'label': 'Keep it'}]}, {'answer-label'}),
    ({'form': 'choose', 'options': [{'label': 'x'*33}]}, {'answer-label'}),
])
def test_an_ask_is_answered_with_a_button(contract, answer, expected):
    assert rules(assess(contract, item(ask={'state': 'open', 'answer': answer}))) == expected


@pytest.mark.parametrize('facts, expected', [
    ({'changes': 'x', 'statement': 'The reviewer has it, and nothing needs you.'}, {'disclaimer'}),
    ({'changes': 'x', 'statement': 'The release is waiting for you.'}, {'ask-in-prose'}),
    ({'replies_to': 'q', 'statement': 'It is ready. Reply yes to send it.'}, {'ask-in-prose'}),
    ({'changes': 'x', 'replies_to': 'q'}, {'one-job'}),
    ({'statement': 'x'*161}, {'statement-length'}),
    ({'ask': ask('answered')}, {'outcome'}),
    ({'ask': ask(loss=loss('2027-03-02T10:00:00-06:00', what=''))}, {'loss'}),
])
def test_text_that_makes_a_person_read_to_learn_it_was_optional(contract, facts, expected):
    assert rules(assess(contract, item(**facts))) == expected


def test_one_record_per_ask_and_one_reply_per_question(contract):
    assert rules(assess(contract, item(ask=ask()), item(ask=ask()))) == {'one-record', 'one-decision'}
    assert rules(assess(contract, item('a', replies_to='q'), item('b', replies_to='q'))) == {'one-reply'}


@pytest.mark.parametrize('blank', [' ', '\u200b', '\ufe0f', '\u3164', '\U000e0100', '\u2065', '\ufff0', '\x01', ['the discount'], 7, None])
def test_a_fact_that_says_nothing_earns_no_level(contract, blank):
    urgent = assess(contract, item(ask=ask(loss=loss('2027-03-02T10:00:00-06:00', what=blank))))
    assert (rules(urgent), urgent['items'][0]['level']) == ({'loss'}, 'can-wait')
    news = assess(contract, item(changes=blank))
    assert (rules(news), news['items'][0]['delivery']) == ({'changes'}, 'never')
    assert rules(assess(contract, item(ask=ask('answered', outcome=blank)))) == {'outcome'}


def test_work_waiting_on_a_person_has_something_to_press(contract):
    def work(link):
        return [{'title': 'Backup', 'steps': [{'text': 'Make the key', 'owner': 'person', 'state': 'doing', 'ask': link}]}]
    assert rules(assess(contract, item(ask=ask()), work=work('a'))) == set()
    closed = item(ask=ask('answered', outcome='Made.'))
    assert rules(assess(contract, closed, work=work('a'))) == {'step-without-ask'}


def test_cost_counts_reading_switching_searching_and_hiccups(contract):
    report = assess(contract,
                    item('answered', ask=ask('answered', outcome='Sent.'),
                         shown=[appearance('conversation', '🔴', 'Now', control=False)]),
                    item('progress', shown=[{'place': 'conversation', 'text': 'four five'}]),
                    item('news', changes='x', shown=[appearance('conversation', '🟦', 'News', text='six')]),
                    item('pressed', ask=ask(), presses=3, shown=[appearance(control=True)]),
                    item('kept', shown=[{'place': 'record', 'text': 'never read'}]))
    assert report['cost'] == {'read': 4, 'words': 11, 'read_for_nothing': 2, 'switches': 1, 'searches': 1, 'hiccups': 2,
                              'unknown': 0}


def test_cost_counts_a_repeated_decision_and_a_closed_ask_sent_to_the_conversation(contract):
    repeat = assess(contract, item('a', ask=ask(decision='invoice-7'), shown=[appearance()]),
                    item('b', ask=ask(decision='invoice-7'), shown=[appearance()]))['cost']
    assert (repeat['read'], repeat['read_for_nothing']) == (2, 1)
    closed = assess(contract, item(ask=ask('answered', outcome='Sent.'), shown=[
        appearance('conversation', None, None, state='answered', control=False, text='Sent.')]))['cost']
    assert (closed['read_for_nothing'], closed['searches']) == (1, 0)


def test_cost_numbers_only_the_reads_it_is_sure_of(contract):
    nowhere, seen = {'text': 'x'}, appearance('conversation', '🟦', 'News', text='x')
    for shown, wasted in (([nowhere, seen], 0), ([seen, nowhere], 0), ([seen, seen], 1), ([seen, nowhere, seen], 1)):
        counted = assess(contract, item(changes='x', shown=shown))['cost']
        assert (counted['read'], counted['read_for_nothing'], counted['unknown']) == (shown.count(seen), wasted, shown.count(nowhere))


def test_a_closed_ask_on_the_record_with_nothing_observed_is_unknown_and_not_read(contract):
    blank = appearance('record', None, None, state='answered', control=False, text=' ')
    report = assess(contract, item(ask=ask('answered', outcome='Sent.'), shown=[blank]))
    assert rules(report) == {'unobserved'}
    assert (report['cost']['unknown'], report['cost']['read']) == (1, 0)


def test_an_appearance_with_no_place_is_counted_as_unknown_and_nothing_else(contract):
    nowhere = {**appearance(control=False), 'place': None}
    counted = assess(contract, item(ask=ask(), shown=[nowhere]))['cost']
    assert counted.pop('unknown') == 1 and set(counted.values()) == {0}


def test_shipped_contract_passes_its_own_checks(contract):
    assert attention.validate(contract) == []


@pytest.mark.parametrize('change, rule', [
    # A usual red and amber: clear to most people, one colour to a person with deuteranopia.
    (lambda c: (c['levels'][0]['marker'].update(light='#b3261e'), c['levels'][1]['marker'].update(light='#8a5a00')), 'marker-color-difference'),
    (lambda c: c['levels'][2]['marker'].update(light='#9cc2ff'), 'marker-contrast'),
    (lambda c: c['levels'][1]['marker'].update(shape='circle'), 'marker-distinct'),
    (lambda c: c['levels'][1]['marker'].update(word='now '), 'marker-distinct'),
    (lambda c: c['levels'][1]['marker'].update(plain=c['levels'][0]['marker']['plain'] + '\u200d'), 'marker-distinct'),
    (lambda c: c['levels'][3].update(marker={'plain': '🟩', 'shape': 'bar', 'word': 'Fyi', 'light': '#1b6e3c', 'dark': '#7ddc9a'}), 'marked-levels'),
    (lambda c: c['places']['conversation'].update(controls=True), 'one-asking-place'),
    (lambda c: c['places']['asks'].update(live=False), 'one-asking-place'),
    (lambda c: c['levels'][0].update(place='conversation'), 'ask-place'),
    (lambda c: c['levels'][1].update(place='record'), 'ask-place'),
    (lambda c: c['levels'][2].update(place='asks'), 'ask-place'),
    (lambda c: c['levels'][4].update(place='conversation'), 'record-place'),
    (lambda c: c['levels'][0]['marker'].update(shape='octagon'), 'marker-shape'),
    (lambda c: c['levels'][0]['marker'].update(shape=['circle']), 'marker-shape'),
])
def test_a_contract_that_blurs_the_levels_is_rejected(contract, change, rule):
    change(contract)
    assert rule in {finding['rule'] for finding in attention.validate(contract)}


def still_valid(parents, last, wrong):
    """The few parts that may hold, or may lose, what the sweep below puts there."""
    return (last in ('schema', 'meaning')  # The first is checked when the file is loaded; the second is for people.
            or wrong is None and (last == 'marker' or last == 'options' and parents[-1] != 'choose')
            or wrong == 7 and (parents == ['limits'] or parents[-1:] == ['options'] and last == 1)
            or wrong == ' ' and (last == 'empty' or last == 'word' and parents[0] == 'steps')
            or wrong == ['now'] and parents == ['phrases']
            or wrong == 'absent' and (last == 'fill' or parents == ['answers'] or parents[:1] == ['phrases'] and len(parents) == 2))


@pytest.mark.parametrize('wrong', [['now'], {'is': 'now'}, None, 7, ' ', 'absent'])
def test_a_contract_with_a_wrong_or_missing_part_is_refused_at_that_part(contract, wrong):
    for *parents, last in members(contract):
        if still_valid(parents, last, wrong):
            continue
        spoiled = deepcopy(contract)
        target = spoiled
        for key in parents:
            target = target[key]
        if wrong == 'absent':
            del target[last]
        else:
            target[last] = wrong
        report = attention.assess(spoiled, {'at': AT, 'items': [item(ask=ask())], 'work': []})
        at, found = '/' + '/'.join(map(str, (*parents, last))), {finding['pointer'] for finding in report['findings']}
        if wrong == 'absent' and parents == ['places']:
            at = '/levels'  # The levels that lost their place say so.
        assert not report['accepted'] and any(
            pointer == at or pointer.startswith(at + '/') or at.startswith(pointer + '/') for pointer in found), (at, report['findings'])


@pytest.mark.parametrize('limit', [-1, True, None, '3', float('nan'), float('inf')])
def test_a_limit_that_cannot_be_counted_against_is_refused(contract, limit):
    for name in contract['limits']:
        spoiled = {**contract, 'limits': {**contract['limits'], name: limit}}
        assert [finding['pointer'] for finding in attention.validate(spoiled)] == ['/limits/' + name]


@pytest.mark.parametrize('change', [
    lambda c: c['levels'][0]['marker'].update(light='rgb(143, 15, 20)'),
    lambda c: c['levels'][0]['marker'].update(light='#8f0f14ff'),
    lambda c: c['surfaces']['light'].append('#fafafa'),
    lambda c: c['limits'].update(now_share_of_asks=0),
    lambda c: c['levels'][1]['marker'].update(plain='1') or c['levels'][2]['marker'].update(plain='①'),
    lambda c: c['answers'].pop('act'),
    lambda c: c['answers'].update(dictate={'use': 'Spoken words.'}),
    lambda c: c['phrases'].update(vague_labels=['OK'], disclaimers=[]),
    lambda c: c['places'].update(Log_2={'title': 'Log', 'live': True, 'controls': False, 'empty': ''}),
])
def test_a_contract_may_differ_wherever_nothing_depends_on_it(contract, change):
    from kinbase_design.attention.render import page
    change(contract)
    assert attention.validate(contract) == []
    feed = {'at': AT, 'items': [item(ask=ask())], 'work': []}
    assert attention.assess(contract, feed)['accepted'] and page(contract, feed) and attention.plain_text(contract, feed)


def test_an_answer_form_that_nothing_draws_is_refused_even_if_the_contract_names_it(contract):
    contract['answers']['dictate'] = {'use': 'Spoken words.', 'options': None}
    assert rules(assess(contract, item(ask=ask(answer={'form': 'dictate'})))) == {'answer-form'}


def test_a_phrase_counts_however_the_contract_capitalizes_it(contract):
    contract['phrases'].update(disclaimers=['Just So You Know'], vague_labels=['Carry On'])
    vague = ask(answer={'form': 'choose', 'options': [{'label': 'Carry on'}]})
    assert rules(assess(contract, item(statement='Just so you know, it ran.'), item('b', ask=vague))) == {'disclaimer', 'answer-label'}


@pytest.mark.parametrize('part, name, wrong', [('phrases', 'disclaimers', 7), ('surfaces', 'dark', '#12'), ('surfaces', 'light', '#ffffff80'), ('answers', 'choose', 'four')])
def test_a_wrong_entry_in_a_list_is_named_by_its_position(contract, part, name, wrong):
    holder, at = (contract[part][name]['options'], f'/{part}/{name}/options/1') if part == 'answers' else (contract[part][name], f'/{part}/{name}/1')
    holder[1] = wrong
    finding, = attention.validate(contract)
    assert (finding['pointer'], finding['observed']) == (at, wrong)


@pytest.mark.parametrize('index, delivery', [(2, 'digest'), (2, 'interrupt'), (4, 'kept'), (4, 'list')])
def test_a_level_arrives_the_way_it_is_defined_to(contract, index, delivery):
    contract['levels'][index]['delivery'] = delivery
    finding, = attention.validate(contract)
    assert (finding['rule'], finding['pointer']) == ('contract-shape', f'/levels/{index}/delivery')


def test_a_color_is_drawn_in_one_form_however_the_contract_writes_it(contract):
    from kinbase_design.attention.render import page
    contract['levels'][0]['marker']['light'], contract['surfaces']['light'][0] = 'rgb(143 / 15 / 20)', 'rgb(100%, 100%, 100%)'
    assert attention.validate(contract) == []
    markup = page(contract, {'at': AT, 'items': [], 'work': []})
    assert '--now:#8f0f14;' in markup and '--card:#ffffff;' in markup and 'rgb(' not in markup


@pytest.mark.parametrize('one, other', [
    ('🔴🔷', '🔴\u200d🔷'), ('👩💻', '👩\u200d💻'), ('👩💻', '👩💻\u200d'), ('Send it', 'Se\u200dnd it'), ('⚠', '⚠\ufe0f'), ('é', 'e\u200d\u0301'),
    ('🏴', '🏴' + ''.join(chr(0xe0000 + ord(tag)) for tag in 'gbsct\x7f'))])
def test_what_only_an_invisible_character_separates_does_not_count_as_different(contract, one, other):
    options = [{'label': one}, {'label': other}]
    assert rules(assess(contract, item(ask=ask(answer={'form': 'choose', 'options': options})))) == {'answer-label'}
    contract['levels'][1]['marker']['plain'], contract['levels'][2]['marker']['plain'] = one, other
    finding, = attention.validate(contract)
    assert (finding['rule'], finding['pointer']) == ('marker-distinct', '/levels/2/marker/plain')


def test_a_feed_is_not_judged_under_a_contract_whose_level_has_no_place(contract):
    del contract['places']['conversation']
    report = attention.assess(contract, {'at': AT, 'items': [item(ask=ask())], 'work': []})
    assert not report['accepted'] and report['items'] == [] and rules(report) == {'level-place'}


@pytest.mark.parametrize('into', ['contract', 'feed'])
def test_a_number_too_large_to_write_back_is_a_usage_error(contract, tmp_path, into):
    feed = {'schema': 'kinbase-attention/1', 'at': AT, 'items': [item(changes='x', note='BIG')]}
    contract['limits']['now_within_hours'] = 'BIG' if into == 'contract' else 24
    folder = tmp_path/'attention'/'v1'
    folder.mkdir(parents=True)
    for path, value in ((folder/'attention.json', contract), (tmp_path/'feed.json', feed)):
        path.write_text(json.dumps(value).replace('"BIG"', '1e400' if (value is contract) == (into == 'contract') else '1'), encoding='utf-8')
    for action in (['check'], ['render', '--out', tmp_path/'out']):
        result = run(*action, '--feed', tmp_path/'feed.json', '--library', tmp_path)
        assert result.returncode == 2 and json.loads(result.stdout) == {'error': 'Invalid JSON number 1e400'}
    assert not (tmp_path/'out'/'report.json').exists()


@pytest.mark.parametrize('change', [
    lambda levels: levels.pop(),
    lambda levels: levels.append({'id': 'extra', 'place': 'conversation', 'delivery': 'arbitrary', 'marker': None}),
    lambda levels: levels.append({**levels[4], 'id': 'extra'}),
])
def test_a_contract_has_the_five_levels_and_no_other(contract, tmp_path, change):
    change(contract['levels'])
    folder = tmp_path/'attention'/'v1'
    folder.mkdir(parents=True)
    (folder/'attention.json').write_text(json.dumps(contract), encoding='utf-8')
    for action in (['contract'], ['check', '--feed', 'examples/attention/feed.json'],
                   ['render', '--feed', 'examples/attention/feed.json', '--out', tmp_path/'out']):
        result = run(*action, '--library', tmp_path)
        assert result.returncode == 1, result.stderr
        assert {finding['rule'] for finding in json.loads(result.stdout)['findings']} == {'contract-shape'}
    assert [path.name for path in (tmp_path/'out').iterdir() if not path.name.startswith('.')] == ['report.json']


class Page(HTMLParser):
    """Collect each article's words, controls and place in document order."""
    def __init__(self, text):
        super().__init__()
        self.articles, self.place = [], None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.place = attrs.get('data-attention-place', self.place)
        if tag == 'article':
            self.articles.append({'id': (attrs.get('id') or '').removeprefix('item-'), 'level': attrs.get('data-attention-level'),
                                  'place': self.place, 'words': [], 'controls': []})
        elif tag in {'button', 'input'} and self.articles:
            self.articles[-1]['controls'].append(attrs.get('type'))

    def handle_data(self, data):
        if self.articles and data.strip():
            self.articles[-1]['words'].append(data.strip())


def run(*args):
    return subprocess.run([sys.executable, '-m', 'kinbase_design', 'attention', *map(str, args)],
                          cwd=ROOT, capture_output=True, text=True, timeout=60)


def test_example_renders_the_mark_first_and_the_answer_beside_it(tmp_path):
    result = run('render', '--feed', 'examples/attention/feed.json', '--out', tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    page = Page((tmp_path/'index.html').read_text(encoding='utf-8'))
    articles = {article['id']: article for article in page.articles if article['id']}
    first = {'venue': 'Now', 'key': 'Can wait', 'meals': 'Can wait', 'welcome': 'Can wait', 'price': 'News'}
    assert {id: articles[id]['words'][0] for id in first} == first
    assert articles['count']['words'][0] == articles['reviewer']['words'][0].replace('Nightly backup', 'Spring workshop')
    assert {article['place'] for article in page.articles if article['controls']} == {'asks'}
    assert {id: article['controls'] for id, article in articles.items() if article['controls']} == {
        'venue': ['button']*2, 'key': ['button']*2, 'meals': ['button']*3, 'welcome': ['text', 'button']}
    text = (tmp_path/'feed.txt').read_text(encoding='utf-8')
    assert [line.split(' ·')[0] for line in text.splitlines() if line[:1] in '🔴🔶🟦' and line] == [
        '🔴 Now', '🔶 Can wait', '🔶 Can wait', '🔶 Can wait', '🟦 News']
    assert '◇ You: Make the read-only key' in text and 'Which logo' not in text


def test_untrusted_text_is_escaped(contract):
    from kinbase_design.attention.render import page
    markup = page(contract, {'at': AT, 'work': [], 'items': [item(changes='x', statement='<script>alert(1)</script>')]})
    assert '<script>' not in markup and '&lt;script&gt;' in markup


def test_the_page_and_the_text_say_why_words_are_needed_and_lead_a_due_step_to_its_ask(contract):
    from kinbase_design.attention.render import page
    words = {'form': 'words', 'prompt': 'Your note', 'why': 'It is signed by them.', 'submit': 'Use this note'}
    feed = {'at': AT, 'items': [item('note#1', statement='The card needs a note.', ask={'state': 'open', 'answer': words})],
            'work': [{'title': 'Card', 'steps': [{'text': 'Write the note', 'owner': 'person', 'state': 'doing', 'ask': 'note#1'}]}]}
    markup, text = page(contract, feed), attention.plain_text(contract, feed)
    assert 'It is signed by them.' in markup and 'It is signed by them.' in text
    assert 'id="item-note#1"' in markup and '<a href="#item-note%231">Write the note</a>' in markup
    assert text.count('The card needs a note.') == 1 and 'Answer in Needs you, under Invoice' in text
    assert 'id="why-note#1"' in markup and 'aria-describedby="why-note#1"' in markup


def test_a_step_and_its_ask_share_a_name_that_no_other_ask_has(contract):
    asks = [item(id, work=work, statement=f'Decide {id}.', ask=ask(), at=f'2027-03-01T0{hour}:00:00-06:00')
            for id, work, hour in (('c', 'Invoice (1 of 3)', 9), ('b', 'Invoice', 8), ('a', 'Invoice', 7))]
    for id, name in (('a', 'Invoice (1 of 3)'), ('b', 'Invoice (2 of 3)'), ('c', 'Invoice (1 of 3) (3 of 3)')):
        work = [{'title': 'Bill', 'steps': [{'text': 'Decide', 'owner': 'person', 'state': 'doing', 'ask': id}]}]
        lines = attention.plain_text(contract, {'at': AT, 'items': asks, 'work': work}).splitlines()
        assert f'🔶 Can wait · {name}: Decide {id}.' in lines and f'     Answer in Needs you, under {name}' in lines


def test_a_record_place_with_another_name_is_still_the_record(contract):
    from kinbase_design.attention.render import page
    contract['places']['log'] = contract['places'].pop('record')
    contract['levels'][4]['place'] = 'log'
    work = [{'title': 'Backup', 'steps': [{'text': 'Run it', 'owner': 'agent', 'state': 'doing'}]}]
    closed = item(ask=ask('answered', outcome='Sent.'), shown=[
        appearance('log', None, None, state='answered', control=False, text='Sent.')])
    report = assess(contract, closed, work=work)
    assert report['accepted'] and report['cost']['read'] == 0
    feed = {'at': AT, 'items': [closed], 'work': work}
    assert 'Run it' in page(contract, feed) and 'Run it' in attention.plain_text(contract, feed)


@pytest.mark.parametrize('state', ['next', 'done', 'doing'])
def test_a_step_link_that_is_not_an_id_is_a_finding_in_every_state(contract, state):
    step = {'text': 'Make the key', 'owner': 'agent', 'state': state, 'ask': ['a']}
    assert rules(assess(contract, item(ask=ask()), work=[{'title': 'Backup', 'steps': [step]}])) == {'step-link'}


def test_white_space_that_a_page_collapses_is_not_a_difference(contract):
    closed = item(ask=ask('answered', outcome='Sent  today.\n'), shown=[
        appearance('record', None, None, state='answered', control=False, text='Sent today.')])
    still = item('b', ask=ask(), shown=[appearance(text='The  invoice is\nready.')])
    assert assess(contract, closed, still)['accepted']


def test_a_finding_points_at_the_text_that_is_wrong(contract):
    report = assess(contract, item(ask=ask('answered', outcome=' ')),
                    item('b', ask=ask(loss=loss('2027-03-02T10:00:00-06:00', what=' '))))
    assert {f['rule']: (f['pointer'], f['observed']) for f in report['findings']} == {
        'outcome': ('/items/0/ask/outcome', ' '), 'loss': ('/items/1/ask/loss/what', ' ')}


def test_no_item_id_takes_a_heading_s_id_and_no_control_can_submit(contract):
    from kinbase_design.attention.render import page
    items = [item(name, statement=f'Item {name}.') for name in ('asks', 'conversation', 'record')]
    markup = page(contract, {'at': AT, 'work': [], 'items': [*items, item(ask=ask())]})
    ids = [part.split('"')[0] for part in markup.split(' id="')[1:]]
    assert len(ids) == len(set(ids)) == 7 and '<form' not in markup


def widest(contract):
    """A feed the checker accepts, with the longest unbroken text each field allows."""
    options = [{'label': letter*contract['limits']['label_characters']} for letter in 'WMNH']
    words = {'form': 'words', 'prompt': 'P'*80, 'why': 'W'*80, 'submit': 'W'*32}
    return {'schema': attention.feed.SCHEMA, 'at': AT, 'items': [
        item('choose', work='W'*80, statement='W'*160, ask={'state': 'open', 'loss': loss('2027-03-02T12:00:00-06:00', 'W'*80),
                                                           'answer': {'form': 'choose', 'options': options}}),
        item('words', statement='W'*160, ask={'state': 'open', 'answer': words}),
        item('closed', ask=ask('answered', outcome='W'*160))],
        'work': [{'title': 'W'*80, 'steps': [{'text': 'W'*160, 'owner': 'agent', 'state': 'next'}]}]}


@pytest.mark.browser
@pytest.mark.parametrize('width', [320, 390, 1440])
def test_the_longest_accepted_text_fits_the_screen(contract, page, width):
    from kinbase_design.attention.render import page as markup
    feed = widest(contract)
    assert attention.assess(contract, feed)['accepted']
    page.set_viewport_size({'width': width, 'height': 800})
    page.set_content(markup(contract, feed))
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    outside = page.locator('article *').evaluate_all(
        'nodes => nodes.filter(n => { const r = n.getBoundingClientRect(); return r.left < 0 || r.right > innerWidth; }).length')
    assert outside == 0 and page.get_by_role('button').count() == 5


def test_an_empty_list_says_so_only_where_a_person_looks_for_asks(contract):
    text = attention.plain_text(contract, {'at': AT, 'work': [], 'items': []})
    assert text.count('Nothing needs you.') == 1 and text.startswith('NEEDS YOU\n\nNothing needs you.')


def test_a_rejected_feed_is_reported_and_not_drawn(tmp_path):
    feed = json.loads((ROOT/'examples/attention/feed.json').read_text(encoding='utf-8'))
    feed['items'][0]['ask']['answer']['form'] = 'radio'
    path = tmp_path/'feed.json'
    path.write_text(json.dumps(feed), encoding='utf-8')
    for command in (('check',), ('render', '--out', tmp_path/'out')):
        result = run(*command, '--feed', path)
        assert result.returncode == 1 and json.loads(result.stdout)['accepted'] is False
    assert {path.name for path in (tmp_path/'out').iterdir()} == {'report.json', '.attention-render.json'}


@pytest.mark.parametrize('change, code', [
    (lambda feed: feed.update(at='2027-03-03T09:00:00-06:00'), 1),  # The venue is gone.
    (lambda feed: feed.update(schema='other/1'), 2),
])
def test_a_page_that_is_no_longer_current_does_not_stay_behind(tmp_path, change, code):
    feed = json.loads((ROOT/'examples/attention/feed.json').read_text(encoding='utf-8'))
    path, out = tmp_path/'feed.json', tmp_path/'out'
    path.write_text(json.dumps(feed), encoding='utf-8')
    assert run('render', '--feed', path, '--out', out).returncode == 0
    (out/'notes.md').write_text('mine', encoding='utf-8')
    assert json.loads((out/'report.json').read_text(encoding='utf-8'))['built'] is True
    change(feed)
    path.write_text(json.dumps(feed), encoding='utf-8')
    assert run('render', '--feed', path, '--out', out).returncode == code
    assert {file.name for file in out.iterdir()} == ({'notes.md', 'report.json', '.attention-render.json'} if code == 1 else {'notes.md'})
    if code == 1:
        kept = json.loads((out/'report.json').read_text(encoding='utf-8'))
        assert (kept['accepted'], kept['built']) == (False, False)


def contents(folder):
    return {file.name: file.read_bytes() for file in folder.iterdir()}


@pytest.mark.parametrize('name', ['report.json', 'index.html', 'feed.txt'])
def test_a_feed_kept_in_the_output_folder_is_never_removed(tmp_path, name):
    source = tmp_path/name
    source.write_bytes((ROOT/'examples/attention/feed.json').read_bytes())
    before = contents(tmp_path)
    result = run('render', '--feed', source, '--out', tmp_path/'.')
    assert result.returncode == 2 and name in json.loads(result.stdout)['error'] and contents(tmp_path) == before


def noted(path):
    path.write_text(json.dumps({**json.loads(path.read_text(encoding='utf-8')), 'notes': 'Seen by the operator.'}), encoding='utf-8')


def listed(path, entry):
    text = path.read_text(encoding='utf-8')
    path.write_text(text.replace('\n  }\n', ',\n    ' + entry + '\n  }\n'), encoding='utf-8')


def numbered(path, checksum):
    marker = json.loads(path.read_text(encoding='utf-8'))
    marker['files']['index.html'] = checksum
    path.write_text(json.dumps(marker, indent=2) + '\n', encoding='utf-8')


def unlisted(path, name, back=False):
    marker = json.loads(path.read_text(encoding='utf-8'))
    checksum = marker['files'].pop(name)
    if back:
        marker['files'][name] = checksum
    path.write_text(json.dumps(marker, indent=2) + '\n', encoding='utf-8')


@pytest.mark.parametrize('spoil', [
    lambda out: (out/'index.html').write_text('my own page', encoding='utf-8'),
    lambda out: (out/'feed.txt').write_text('my notes', encoding='utf-8'),
    lambda out: (out/'report.json').write_text('{"mine": true}', encoding='utf-8'),
    lambda out: (out/'report.json').write_text('[]', encoding='utf-8'),
    lambda out: noted(out/'report.json'),
    lambda out: noted(out/'.attention-render.json'),
    lambda out: listed(out/'.attention-render.json', '"mine": 1e400'),
    lambda out: listed(out/'.attention-render.json', '"mine": "a note"'),
    lambda out: (out/'index.html').unlink() or numbered(out/'.attention-render.json', 7),
    lambda out: (out/'index.html').unlink() or numbered(out/'.attention-render.json', 'a note'),
    lambda out: (out/'index.html').unlink() or unlisted(out/'.attention-render.json', 'index.html'),
    lambda out: unlisted(out/'.attention-render.json', 'index.html', back=True),  # The same entries in another order.
    lambda out: (out/'.attention-render.json').write_text((out/'.attention-render.json').read_text(encoding='utf-8') + '\n', encoding='utf-8'),
    lambda out: (out/'.attention-render.json').unlink(),
])
def test_a_file_it_did_not_write_stops_the_run_before_anything_changes(tmp_path, spoil):
    feed, out = ROOT/'examples/attention/feed.json', tmp_path/'out'
    assert run('render', '--feed', feed, '--out', out).returncode == 0
    spoil(out)
    before = contents(out)
    assert run('render', '--feed', feed, '--out', out).returncode == 2 and contents(out) == before


def test_a_link_to_someone_elses_file_is_not_followed(tmp_path):
    feed, out, theirs = ROOT/'examples/attention/feed.json', tmp_path/'out', tmp_path/'theirs.html'
    assert run('render', '--feed', feed, '--out', out).returncode == 0
    (out/'index.html').rename(theirs)
    (out/'index.html').symlink_to(theirs)
    before = theirs.read_bytes()
    assert run('render', '--feed', feed, '--out', out).returncode == 2 and theirs.read_bytes() == before


def test_the_last_report_given_as_the_feed_by_mistake_stays(tmp_path):
    out = tmp_path/'out'
    assert run('render', '--feed', 'examples/attention/feed.json', '--out', out).returncode == 0
    before = contents(out)
    assert run('render', '--feed', out/'report.json', '--out', out).returncode == 2 and contents(out) == before


@pytest.mark.parametrize('failing', ['write', 'place'])
@pytest.mark.parametrize('name', ['index.html', 'feed.txt', 'report.json'])
def test_a_run_that_fails_leaves_no_report_and_can_be_run_again(tmp_path, monkeypatch, failing, name):
    feed, out = ROOT/'examples/attention/feed.json', tmp_path/'out'
    attention.render(ROOT/'library', feed, out)
    before, write, replace = contents(out), Path.write_bytes, os.replace

    def full(target):
        if Path(target).name == name:
            raise OSError('No space left on device')

    with monkeypatch.context() as patch:
        if failing == 'write':
            patch.setattr(Path, 'write_bytes', lambda path, data: full(path) or write(path, data))
        else:
            patch.setattr(os, 'replace', lambda source, target: full(target) or replace(source, target))
        with pytest.raises(OSError):
            attention.render(ROOT/'library', feed, out)
    left = contents(out)
    assert 'report.json' not in left and (failing == 'place' or left == {})
    assert attention.render(ROOT/'library', feed, out)['built'] and contents(out) == before


def test_two_runs_into_one_folder_never_mix_their_files(tmp_path, monkeypatch):
    out, failed, replace = tmp_path/'out', [], os.replace
    monkeypatch.setattr(os, 'replace', lambda source, target: time.sleep(.01) or replace(source, target))
    feed = json.loads((ROOT/'examples/attention/feed.json').read_text(encoding='utf-8'))
    for name in ('one', 'two'):
        feed['items'][-1]['statement'] = f'This is feed {name}.'
        (tmp_path/f'{name}.json').write_text(json.dumps(feed), encoding='utf-8')

    def repeat(name):
        try:
            for _ in range(4):
                attention.render(ROOT/'library', tmp_path/f'{name}.json', out)
        except Exception as error:
            failed.append(error)

    runs = [Thread(target=repeat, args=(name,)) for name in ('one', 'two')]
    for run_ in runs:
        run_.start()
    for run_ in runs:
        run_.join()
    marker = json.loads((out/'.attention-render.json').read_text(encoding='utf-8'))['files']
    left = {name: hashlib.sha256(data).hexdigest() for name, data in contents(out).items() if name != '.attention-render.json'}
    assert failed == [] and left == marker


@pytest.mark.parametrize('change', [
    lambda feed: feed['work'][0]['steps'][0].update(owner=['agent']),
    lambda feed: feed['work'][0]['steps'][0].update(owner={'is': 'agent'}),
    lambda feed: feed['work'][0]['steps'][1].update(ask=['key']),
    lambda feed: feed['work'][0]['steps'][1].update(ask={'id': 'key'}),
    lambda feed: feed.update(schema='other/1'),
    lambda feed: feed.update(at='2027-03-02T09:00:00'),
    lambda feed: feed['items'][0].update(statement=' '),
    lambda feed: feed['items'][0]['ask'].update(state='pending'),
    lambda feed: feed['work'][0]['steps'][0].pop('owner'),
    lambda feed: feed['items'][0].update(ask=['open']),
    lambda feed: feed['items'][0].update(shown=[{'place': 'asks', 'text': 7}]),
    lambda feed: feed['items'][0]['ask'].update(loss={'what': 'the date'}),
    lambda feed: feed.update(items={}),
    lambda feed: feed['items'][0].update(id='venue '),
    lambda feed: feed['items'][5].update(replies_to=' how-many-people'),
])
def test_a_malformed_feed_is_a_usage_error(tmp_path, change):
    feed = json.loads((ROOT/'examples/attention/feed.json').read_text(encoding='utf-8'))
    change(feed)
    path = tmp_path/'feed.json'
    path.write_text(json.dumps(feed), encoding='utf-8')
    result = run('check', '--feed', path)
    assert result.returncode == 2 and 'error' in json.loads(result.stdout)


def members(value, path=()):
    """Every path to a member or an entry, however deep."""
    for key, child in value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ():
        yield (*path, key)
        yield from members(child, (*path, key))


@pytest.mark.parametrize('wrong', [['agent'], {'is': 'agent'}, None, 7])
def test_a_wrong_type_anywhere_in_a_feed_is_refused_at_that_field(contract, tmp_path, wrong):
    feed, path = json.loads((ROOT/'examples/attention/feed.json').read_text(encoding='utf-8')), tmp_path/'feed.json'
    feed['quiet'] = False
    feed['items'][0]['presses'] = 1
    assert attention.assess(contract, feed)['accepted']
    for *parents, last in members(feed):
        if last == 'presses' and wrong == 7:
            continue  # The one field that is a number.
        spoiled = deepcopy(feed)
        target = spoiled
        for key in parents:
            target = target[key]
        target[last] = wrong
        path.write_text(json.dumps(spoiled), encoding='utf-8')
        try:
            report = attention.assess(contract, attention.feed.read(path))
        except ValueError:
            continue
        at = '/' + '/'.join(map(str, (*parents, last)))
        assert not report['accepted'] and any(
            found == at or found.startswith(at + '/') or at.startswith(found + '/')
            for found in (finding['pointer'] for finding in report['findings'])), (at, report['findings'])


def test_contract_and_check_work_where_there_are_no_file_locks():
    code = ("import sys; sys.modules['fcntl'] = None\n"
            'from pathlib import Path\nfrom kinbase_design import attention\n'
            "library, feed = Path('library'), Path('examples/attention/feed.json')\n"
            "assert attention.check(library, feed)['accepted']\n"
            "try: attention.render(library, feed, 'never-made')\n"
            "except OSError as error: assert 'file locks' in str(error) and not Path('never-made').exists()\n"
            "else: raise SystemExit('rendered without a lock')")
    result = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
