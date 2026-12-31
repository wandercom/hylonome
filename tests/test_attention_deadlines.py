"""Attention deadlines and one ask per decision, from docs/design/ATTENTION.md.

The edited feeds use whole UTC seconds plus the exact written fraction. Neither
report supplies the expected order for the other report or the two views.
"""
from calendar import timegm
from datetime import datetime
from fractions import Fraction
import json
import random
import re
import pytest
from kinbase_design import attention
from tests.test_attention import ROOT, Page, ask, contract, item, loss

NOON = '2032-04-05T12:00:00Z'
BEFORE = '2032-04-05T12:00:00.1234561Z'
CEDAR = '2032-04-05T12:00:00.1234562Z'
SEEDS = [0, 1, 2, 3, 4, 5, 6, 7, 12, 22]
LEVELS = {'now': ('asks', 'interrupt'), 'can-wait': ('asks', 'list'), 'news': ('conversation', 'batch'),
          'reply': ('conversation', 'answer'), 'record': ('record', 'never')}
MARK = {'now': '🔴 Now', 'can-wait': '🔶 Can wait'}


def request(name, at='2032-04-05T09:00:00Z', by=None, **facts):
    if by is not None:
        facts['loss'] = loss(by)
    return item(name, at=at, work=name, statement=f'Decide {name}.', ask=ask(**facts))


def reports(tmp_path, at, items, accepted, library=ROOT/'library'):
    path, out = tmp_path/'feed.json', tmp_path/'out'
    feed = {'schema': 'kinbase-attention/1', 'at': at, 'items': items, 'work': []}
    path.write_text(json.dumps(feed), encoding='utf-8')
    checked = attention.check(library, path)
    rendered = attention.render(library, path, out)
    assert json.loads((out/'report.json').read_text(encoding='utf-8')) == rendered
    for report in (checked, rendered):
        assert report['accepted'] is accepted, report['findings']
    assert rendered['built'] is accepted
    if not accepted:
        assert not (out/'index.html').exists() and not (out/'feed.txt').exists()
    return checked, rendered


def row(name, level, repeated=False):
    place, delivery = LEVELS[level]
    return {'id': name, 'level': level, 'place': place, 'delivery': 'never' if repeated else delivery}


def violations(report):
    # Several genuine interruptions may also earn the advisory now-crowded.
    return [f for f in report['findings'] if (f['type'], f['rule']) != ('needs-review', 'now-crowded')]


def assert_order(tmp_path, at, items, order, *, elapsed=(), library=ROOT/'library'):
    expected = [row(name, level) for name, level in order]
    errors = [('loss-elapsed', f'/items/{i}/ask/loss/by', items[i]['ask']['loss']['by']) for i in elapsed]
    for report in reports(tmp_path, at, items, not errors, library):
        assert report['items'] == expected
        assert report['counts'] == {level: sum(found == level for _, found in order) for level in LEVELS}
        assert [(f['rule'], f['pointer'], f['observed']) for f in violations(report)] == errors
    if errors:
        return
    out = tmp_path/'out'
    page = Page((out/'index.html').read_text(encoding='utf-8'))
    assert [(article['id'], article['level']) for article in page.articles] == order
    assert all(article['id'] in article['words'] for article in page.articles if article['level'] in MARK)
    asks = [(name, level) for name, level in order if level in MARK]
    lines = (out/'feed.txt').read_text(encoding='utf-8').splitlines()
    headings = []
    for number, (name, level) in enumerate(asks, 1):
        suffix = f' ({number} of {len(asks)})' if len(asks) > 1 else ''
        headings.append(f'{MARK[level]} · {name}{suffix}: Decide {name}.')
    assert [line for line in lines if line.startswith(('🔴', '🔶'))] == headings


def assert_one_decision(tmp_path, at, items, winner, levels):
    index, = [i for i, entry in enumerate(items) if entry['id'] != winner]
    expected = {name: row(name, level, name != winner) for name, level in levels.items()}
    for report in reports(tmp_path, at, items, False):
        assert len(report['items']) == len(items)
        assert {entry['id']: entry for entry in report['items']} == expected
        assert [entry['level'] for entry in report['items']] == sorted(levels.values(), key=tuple(LEVELS).index)
        finding, = violations(report)
        assert (finding['rule'], finding['pointer'], finding['observed']) == (
            'one-decision', f'/items/{index}/ask/decision', items[index]['ask']['decision'])
        assert winner in finding['expected'].split()


def test_cedar_still_interrupts_one_fraction_before_the_loss(tmp_path):
    assert_order(tmp_path, BEFORE, [request('Cedar', by=CEDAR)], [('Cedar', 'now')])


@pytest.mark.parametrize('at', [CEDAR, '2032-04-05T12:00:00.1234563Z'], ids=['at-loss', 'after-loss'])
def test_cedar_is_rejected_once_the_loss_has_happened(tmp_path, at):
    assert_order(tmp_path, at, [request('Cedar', by=CEDAR)], [('Cedar', 'record')], elapsed=[0])


def test_a_deadline_without_a_named_loss_cannot_interrupt(tmp_path):
    entry = request('Maple', loss=loss(CEDAR, what=' '))
    for report in reports(tmp_path, BEFORE, [entry], False):
        result, = report['items']
        assert result['level'] != 'now' and result['delivery'] != 'interrupt'
        finding, = violations(report)
        assert (finding['rule'], finding['pointer'], finding['observed']) == ('loss', '/items/0/ask/loss/what', ' ')


def test_only_losses_up_to_and_including_the_window_end_interrupt(tmp_path):
    items = [request('Ash', by='2032-04-06T14:00:00.1234560+02:00'),
             request('Elm', by='2032-04-06T14:00:00.1234561+02:00'),
             request('Yew', by='2032-04-06T14:00:00.1234562+02:00')]
    assert_order(tmp_path, BEFORE, items, [('Ash', 'now'), ('Elm', 'now'), ('Yew', 'can-wait')])


def test_the_window_comes_from_the_contract(contract, tmp_path):
    contract['limits']['now_within_hours'] = 1.5
    folder = tmp_path/'attention'/'v1'
    folder.mkdir(parents=True)
    (folder/'attention.json').write_text(json.dumps(contract), encoding='utf-8')
    items = [request('Bay', by='2032-04-05T13:30:00.123456100001Z'),
             request('Ivy', by='2032-04-05T13:30:00.123456100000Z')]
    assert_order(tmp_path, BEFORE, items, [('Ivy', 'now'), ('Bay', 'can-wait')], library=tmp_path)


def test_editing_a_loss_reorders_now_on_every_surface(tmp_path):
    pine = request('Pine', by='2032-04-05T13:00:00.0000002Z')
    reed = request('Reed', by='2032-04-05T13:00:00.0000001Z')
    assert_order(tmp_path, NOON, [pine, reed], [('Reed', 'now'), ('Pine', 'now')])
    reed['ask']['loss']['by'] = '2032-04-05T13:00:00.0000003Z'
    assert_order(tmp_path, NOON, [pine, reed], [('Pine', 'now'), ('Reed', 'now')])
    reed['ask']['loss']['by'] = '2032-04-05T15:00:00.00000020+02:00'
    assert_order(tmp_path, NOON, [pine, reed], [('Pine', 'now'), ('Reed', 'now')])
    assert_order(tmp_path, NOON, [reed, pine], [('Reed', 'now'), ('Pine', 'now')])


def test_can_wait_is_numbered_oldest_first(tmp_path):
    clay = request('Clay', at='2032-04-05T09:00:00.0000002Z')
    fern = request('Fern', at='2032-04-05T09:00:00.0000001Z')
    assert_order(tmp_path, NOON, [clay, fern], [('Fern', 'can-wait'), ('Clay', 'can-wait')])


def test_other_levels_also_put_the_oldest_first_within_each_level(tmp_path):
    items = []
    for name, at in (('Later', '2032-04-05T04:00:00.0000002-05:00'), ('Earlier', '2032-04-05T09:00:00.0000001Z')):
        items.extend([item(name, at=at, work=name), item(name + '-reply', at=at, work=name + '-reply', replies_to=name),
                      item(name + '-news', at=at, work=name + '-news', changes='The date moved.')])
    order = [('Earlier-news', 'news'), ('Later-news', 'news'), ('Earlier-reply', 'reply'), ('Later-reply', 'reply'),
             ('Earlier', 'record'), ('Later', 'record')]
    assert_order(tmp_path, NOON, items, order)
    lines = (tmp_path/'out'/'feed.txt').read_text(encoding='utf-8').splitlines()
    assert [line.split(':')[0].split(' · ')[-1] for line in lines if ': ' in line] == [name for name, _ in order]


@pytest.mark.parametrize('reverse', [False, True])
def test_the_older_ask_stands_when_the_same_decision_has_the_same_loss(tmp_path, reverse):
    by = '2032-04-05T14:00:00Z'
    birch = request('Birch', at='2032-04-05T11:00:00Z', by=by, decision='HALL-4')
    oak = request('Oak', at='2032-04-05T09:00:00Z', by=by, decision='hall-4')
    items = [oak, birch] if reverse else [birch, oak]
    assert_one_decision(tmp_path, NOON, items, 'Oak', {'Birch': 'now', 'Oak': 'now'})


def test_a_loss_at_the_window_end_beats_an_older_decision_just_outside_it(tmp_path):
    slate = request('Slate', at='2032-04-05T09:00:00Z', by='2032-04-06T12:00:00.1234562Z', decision='room-8')
    mint = request('Mint', at='2032-04-05T10:00:00Z', by='2032-04-06T12:00:00.1234561Z', decision='room-8')
    assert_one_decision(tmp_path, BEFORE, [slate, mint], 'Mint', {'Slate': 'can-wait', 'Mint': 'now'})


def test_among_now_asks_the_earliest_loss_wins_before_creation_time_breaks_a_tie(tmp_path):
    holly = request('Holly', at='2032-04-05T09:00:00.0000002Z', by='2032-04-05T13:00:00.0000001Z', decision='Bed-2')
    rose = request('Rose', at='2032-04-05T11:00:00.0000001+02:00', by='2032-04-05T08:00:00.0000002-05:00',
                   decision='bed-2')
    levels = {'Holly': 'now', 'Rose': 'now'}
    assert_one_decision(tmp_path, NOON, [holly, rose], 'Holly', levels)
    rose['ask']['loss']['by'] = '2032-04-05T08:00:00.00000010-05:00'
    assert_one_decision(tmp_path, NOON, [holly, rose], 'Rose', levels)


def test_an_answer_beats_even_an_earlier_open_request_due_now(tmp_path):
    urgent = request('Fir', by='2032-04-05T13:00:00Z', decision='Plot-3')
    done = request('Sage', at='2032-04-05T11:00:00Z', state='answered', decision='plot-3', outcome='Sent.')
    assert_one_decision(tmp_path, NOON, [urgent, done], 'Sage', {'Fir': 'now', 'Sage': 'record'})


@pytest.mark.parametrize('reverse', [False, True])
def test_a_complete_tie_keeps_the_first_ask(tmp_path, reverse):
    items = [request(name, by='2032-04-05T13:00:00Z', decision='gate-6') for name in ('Yew', 'Ash')]
    if reverse:
        items.reverse()
    assert_one_decision(tmp_path, NOON, items, items[0]['id'], {'Yew': 'now', 'Ash': 'now'})


def seconds(value):
    """Keep the decimal part out of both datetime and floating point."""
    whole, digits, zone = re.fullmatch(r'(.{19})(?:\.(\d+))?(Z|[+-]\d\d:\d\d)', value).groups()
    utc = datetime.strptime(whole + zone, '%Y-%m-%dT%H:%M:%S%z').utctimetuple()
    return timegm(utc) + Fraction('0.' + (digits or '0'))


def expected_order(at, items):
    """Open asks by exact deadline in Now, by age everywhere else."""
    start = seconds(at)
    now, waiting, records, elapsed = [], [], [], []
    for i, entry in enumerate(items):
        deadline = entry['ask'].get('loss')
        by = seconds(deadline['by']) if deadline else None
        if by is None or by > start + 24*3600:
            waiting.append(entry)
        elif by <= start:
            records.append(entry)
            elapsed.append(i)
        else:
            now.append(entry)
    order = [(entry['id'], 'now') for entry in sorted(now, key=lambda e: seconds(e['ask']['loss']['by']))]
    for level, group in (('can-wait', waiting), ('record', records)):
        order.extend((entry['id'], level) for entry in sorted(group, key=lambda e: seconds(e['at'])))
    return order, elapsed


def check_edits(tmp_path, at, items):
    order, elapsed = expected_order(at, items)
    assert_order(tmp_path, at, items, order, elapsed=elapsed)


@pytest.mark.parametrize('seed', SEEDS)
def test_each_edit_and_clock_change_reaches_both_reports_and_views(tmp_path, seed):
    rng = random.Random(seed)
    prefix = rng.choice(('123456', '12345678', '12345678901', '1234567890123456'))
    reed = request('Reed', by=f'2032-04-05T15:00:00.{prefix}2+02:00')
    items = [reed, request('Pine', by=f'2032-04-05T13:00:00.{prefix}4Z'),
             request('Clay', at=f'2032-04-05T09:00:00.{prefix}2Z'),
             request('Fern', at=f'2032-04-05T04:00:00.{prefix}1-05:00'),
             request('Cedar', by=f'2032-04-05T12:00:00.{prefix}7Z'),
             request('Slate', by=f'2032-04-06T12:00:00.{prefix}5Z'),
             request('Mint', by=f'2032-04-06T14:00:00.{prefix}4+02:00')]
    rng.shuffle(items)
    at = f'2032-04-05T17:30:00.{prefix}{rng.randrange(4)}+05:30'
    check_edits(tmp_path, at, items)
    reed['ask']['loss']['by'] = f'2032-04-05T15:00:00.{prefix}{rng.randrange(5, 10)}+02:00'
    check_edits(tmp_path, at, items)
    rng.shuffle(items)
    check_edits(tmp_path, at, items)
    for digit in rng.sample([4, 5, 7, 8], 4):
        check_edits(tmp_path, f'2032-04-05T08:00:00.{prefix}{digit}-04:00', items)


@pytest.mark.parametrize('seed', SEEDS)
def test_edits_change_which_request_stands_for_one_decision(tmp_path, seed):
    rng = random.Random(seed)
    early, late = sorted(rng.sample(range(1, 10), 2))
    slate = request('Slate', at='2032-04-05T09:00:00.0000001Z', decision='ROOM-8',
                    by=f'2032-04-06T12:00:00.12345678{late}Z')
    mint = request('Mint', at='2032-04-05T09:00:00.0000002Z', decision='room-8',
                   by=f'2032-04-06T14:00:00.12345678{early}+02:00')
    items = rng.sample([slate, mint], 2)

    def check(digit, winner):
        at = f'2032-04-05T12:00:00.12345678{digit}Z'
        order, elapsed = expected_order(at, items)
        assert not elapsed
        assert_one_decision(tmp_path, at, items, winner, dict(order))

    check(rng.randrange(early, late), 'Mint')  # Only Mint is in the window.
    check(late, 'Mint')  # Both are in it, but Mint has the earlier loss.
    slate['ask']['loss']['by'] = f'2032-04-06T12:00:00.12345678{early}Z'
    check(late, 'Slate')  # The losses coincide, so age decides.
    check(early - 1, 'Slate')  # The same tie outside the window.
