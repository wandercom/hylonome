"""Attention deadlines and decision winners across the reports, page and plain text."""
from fractions import Fraction
import json
import random
import pytest
from kinbase_design import attention, cli
from kinbase_design.config import MAX_JSON_BYTES
from kinbase_design.storage import parse_json, read_json
from tests.test_attention import ROOT, Page, ask, contract as contract, item, loss, rules
from tests.test_attention_marker_ownership import write_contract

NOON = '2032-04-05T12:00:00Z'
BEFORE = '2032-04-05T12:00:00.1234561Z'
CEDAR_LOSS = '2032-04-05T12:00:00.1234562Z'
DELIVERY = {'now': 'interrupt', 'can-wait': 'list', 'record': 'never'}
MARK = {'now': '🔴 Now', 'can-wait': '🔶 Can wait'}


def booking(name, by=None, *, at='2032-04-05T09:00:00Z', decision=None):
    question = ask(decision=decision or name)
    if by is not None:
        question['loss'] = loss(by, f'{name} loses the reservation')
    return item(name, work=name, statement=f'Send the booking request for {name}?', at=at, ask=question)


def reports(tmp_path, at, items, *, accepted, library=ROOT/'library'):
    path, out = tmp_path/'feed.json', tmp_path/'out'
    feed = {'schema': 'kinbase-attention/1', 'at': at, 'items': items, 'work': []}
    path.write_text(json.dumps(feed), encoding='utf-8')
    checked = attention.check(library, path)
    rendered = attention.render(library, path, out)
    assert json.loads((out/'report.json').read_text(encoding='utf-8')) == rendered
    assert checked['accepted'] is accepted, checked['findings']
    files = ['index.html', 'feed.txt', 'report.json'] if accepted else ['report.json']
    assert rendered == {**checked, 'built': accepted, 'files': files}
    if not accepted:
        assert not (out/'index.html').exists() and not (out/'feed.txt').exists()
    return checked


def assert_accepted(tmp_path, at, items, expected, library=ROOT/'library'):
    report = reports(tmp_path, at, items, accepted=True, library=library)
    assert rules(report) <= {'now-crowded'}
    assert report['items'] == [
        {'id': name, 'level': level, 'delivery': DELIVERY[level], 'place': 'asks'} for name, level in expected]
    page = Page((tmp_path/'out'/'index.html').read_text(encoding='utf-8'))
    assert [(article['id'], article['level']) for article in page.articles] == expected
    assert [article['words'][1] for article in page.articles] == [name for name, _ in expected]
    statements = {entry['id']: entry['statement'] for entry in items}
    headings = []
    for number, (name, level) in enumerate(expected, 1):
        suffix = f' ({number} of {len(expected)})' if len(expected) > 1 else ''
        headings.append(f'{MARK[level]} · {name}{suffix}: {statements[name]}')
    lines = (tmp_path/'out'/'feed.txt').read_text(encoding='utf-8').splitlines()
    assert [line for line in lines if line.startswith(('🔴', '🔶'))] == headings


def violations(report, rule, expected, file='feed.json'):
    findings = [f for f in report['findings'] if f['type'] != 'needs-review']
    assert sorted((f['pointer'], f['observed']) for f in findings) == sorted(expected.items())
    for finding in findings:
        assert (finding['type'], finding['rule'], finding['file']) == ('violation', rule, file)
    return findings


def assert_repeat(tmp_path, at, items, winner, levels, order=None):
    report = reports(tmp_path, at, items, accepted=False)
    assert sorted((row['id'], row['level'], row['delivery']) for row in report['items']) == sorted(
        (name, level, DELIVERY[level] if name == winner else 'never') for name, level in levels.items())
    if order is not None:
        assert [row['id'] for row in report['items']] == order
    repeats = {f'/items/{i}/ask/decision': entry['ask']['decision']
               for i, entry in enumerate(items) if entry['id'] != winner}
    for finding in violations(report, 'one-decision', repeats):
        assert winner in finding['expected'].split()


@pytest.fixture
def write_window(tmp_path, contract):
    path = tmp_path/'attention'/'v1'/'attention.json'
    path.parent.mkdir(parents=True)
    contract['limits']['now_within_hours'] = 'HOURS'
    template = json.dumps(contract)

    def write(number):
        # Put the token straight in the JSON, without rounding it through a Python float.
        path.write_text(template.replace('"HOURS"', number), encoding='utf-8')
        return path

    return write


def test_cedar_can_still_save_the_reservation(tmp_path):
    assert_accepted(tmp_path, BEFORE, [booking('Cedar', CEDAR_LOSS)], [('Cedar', 'now')])


@pytest.mark.parametrize('at', [CEDAR_LOSS, '2032-04-05T12:00:00.1234563Z'], ids=['at-loss', 'after-loss'])
def test_cedar_is_on_the_record_as_soon_as_the_reservation_is_lost(tmp_path, at):
    report = reports(tmp_path, at, [booking('Cedar', CEDAR_LOSS)], accepted=False)
    assert report['items'] == [{'id': 'Cedar', 'level': 'record', 'delivery': 'never', 'place': 'record'}]
    violations(report, 'loss-elapsed', {'/items/0/ask/loss/by': CEDAR_LOSS})


def test_the_window_includes_its_last_instant_in_another_time_zone(tmp_path):
    items = [booking('Elm', '2032-04-06T14:00:00.1234560+02:00'),
             booking('Ash', '2032-04-06T14:00:00.1234561+02:00'),
             booking('Fir', '2032-04-06T14:00:00.1234562+02:00')]
    assert_accepted(tmp_path, BEFORE, items, [('Elm', 'now'), ('Ash', 'now'), ('Fir', 'can-wait')])


def test_moving_reeds_loss_changes_the_order_everywhere(tmp_path):
    pine = booking('Pine', '2032-04-05T13:00:00.0000002Z')
    reed = booking('Reed', '2032-04-05T13:00:00.0000001Z')
    assert_accepted(tmp_path, NOON, [pine, reed], [('Reed', 'now'), ('Pine', 'now')])
    reed['ask']['loss']['by'] = '2032-04-05T13:00:00.0000003Z'
    assert_accepted(tmp_path, NOON, [pine, reed], [('Pine', 'now'), ('Reed', 'now')])


def test_fern_was_created_before_clay(tmp_path):
    clay = booking('Clay', at='2032-04-05T09:00:00.0000002Z')
    fern = booking('Fern', at='2032-04-05T09:00:00.0000001Z')
    assert_accepted(tmp_path, NOON, [clay, fern], [('Fern', 'can-wait'), ('Clay', 'can-wait')])


@pytest.mark.parametrize('first', ['Birch', 'Oak'])
def test_the_older_request_wins_when_losses_are_equal(tmp_path, first):
    by = '2032-04-05T14:00:00Z'
    birch = booking('Birch', by, at='2032-04-05T11:00:00Z', decision='HALL-4')
    oak = booking('Oak', by, at='2032-04-05T09:00:00Z', decision='hall-4')
    items = [birch, oak] if first == 'Birch' else [oak, birch]
    assert_repeat(tmp_path, NOON, items, 'Oak', {'Birch': 'now', 'Oak': 'now'})


def test_mint_alone_is_inside_the_window(tmp_path):
    slate = booking('Slate', '2032-04-06T12:00:00.1234562Z', at='2032-04-05T09:00:00Z', decision='room-8')
    mint = booking('Mint', '2032-04-06T12:00:00.1234561Z', at='2032-04-05T10:00:00Z', decision='room-8')
    assert_repeat(tmp_path, BEFORE, [slate, mint], 'Mint', {'Slate': 'can-wait', 'Mint': 'now'}, ['Mint', 'Slate'])


def test_vale_needs_the_full_hour(tmp_path, write_window):
    items = [booking('Vale', '2032-04-05T13:00:00Z')]
    write_window('0.99999999999999999')
    assert_accepted(tmp_path, NOON, items, [('Vale', 'can-wait')], library=tmp_path)
    write_window('1')
    assert_accepted(tmp_path, NOON, items, [('Vale', 'now')], library=tmp_path)


def test_lake_wins_over_moss_despite_being_created_later(tmp_path):
    moss = booking('Moss', '2032-04-05T13:00:00.000000002Z', at='2032-04-05T08:00:00Z', decision='sail-2')
    lake = booking('Lake', '2032-04-05T12:00:00-01:00:00.000000001', at='2032-04-05T09:00:00Z', decision='sail-2')
    assert_repeat(tmp_path, NOON, [moss, lake], 'Lake', {'Moss': 'now', 'Lake': 'now'}, ['Lake', 'Moss'])


def test_a_decimal_window_can_end_between_two_losses(tmp_path, write_window):
    losses = [('Bay', '0000000000000036'), ('Cove', '0000000000000037')]
    items = [booking(name, f'2032-04-05T12:06:00.{digits}Z') for name, digits in losses]
    for hours in ('0.1000000000000000009', '0.100000000000000001', '1.000000000000000011e-1'):
        write_window(hours)
        window = Fraction(hours)*3600
        expected = [(name, 'now' if Fraction('360.' + digits) <= window else 'can-wait') for name, digits in losses]
        assert_accepted(tmp_path, NOON, items, expected, library=tmp_path)


def test_the_fraction_in_a_negative_offset_can_make_a_loss_later(tmp_path):
    lake = booking('Lake', '2032-04-05T12:00:00-01:00:00.000000003')
    moss = booking('Moss', '2032-04-05T13:00:00.000000002Z')
    assert_accepted(tmp_path, NOON, [lake, moss], [('Moss', 'now'), ('Lake', 'now')])


def test_reaching_one_loss_removes_the_old_page_and_keeps_the_other_interrupt(tmp_path):
    by = '2032-04-05T14:00:00,1234562+02:00'
    items = [booking('Flax', '2032-04-05T13:00:00Z'), booking('Larch', by)]
    assert_accepted(tmp_path, BEFORE, items, [('Larch', 'now'), ('Flax', 'now')])
    report = reports(tmp_path, CEDAR_LOSS, items, accepted=False)
    assert report['items'] == [
        {'id': 'Flax', 'level': 'now', 'delivery': 'interrupt', 'place': 'asks'},
        {'id': 'Larch', 'level': 'record', 'delivery': 'never', 'place': 'record'}]
    violations(report, 'loss-elapsed', {'/items/1/ask/loss/by': by})


@pytest.mark.parametrize('at', ['2032-04-05T13:00:00+01:00:00.000000001', '2032-04-05T12:00:00+00:00:00.000000001'])
def test_the_feed_offset_can_put_the_clock_just_before_noon(tmp_path, at):
    assert_accepted(tmp_path, at, [booking('Hazel', NOON)], [('Hazel', 'now')])


def test_the_creation_offset_breaks_a_tie_between_urgent_requests(tmp_path):
    by = '2032-04-05T14:00:00Z'
    elm = booking('Elm', by, at='2032-04-05T09:00:00.000000002Z', decision='deck-2')
    ash = booking('Ash', by, at='2032-04-05T10:00:00.000000002+01:00:00.000000001', decision='deck-2')
    assert_repeat(tmp_path, NOON, [elm, ash], 'Ash', {'Elm': 'now', 'Ash': 'now'})


@pytest.mark.parametrize('created', ['2032-04-05T09:00:00.000000001Z', '2032-04-05T11:00:00.000000001+02:00'])
def test_a_new_loss_changes_which_request_stands_for_the_same_decision(tmp_path, created):
    plum = booking('Plum', at='2032-04-05T09:00:00.000000002Z', decision='gate-6')
    pear = booking('Pear', at=created, decision='GATE-6')
    items = [plum, pear]
    assert_repeat(tmp_path, NOON, items, 'Pear', {'Plum': 'can-wait', 'Pear': 'can-wait'}, ['Pear', 'Plum'])
    plum['ask']['loss'] = loss('2032-04-05T12:00:00.000000001Z', 'the booking expires')
    assert_repeat(tmp_path, NOON, items, 'Plum', {'Plum': 'now', 'Pear': 'can-wait'}, ['Plum', 'Pear'])


def test_each_repeat_names_the_same_winner_when_it_arrives_last(tmp_path):
    items = [booking('Maple', '2032-04-05T13:00:00.000000003Z', decision='pier-3'),
             booking('Beech', '2032-04-05T13:00:00.000000002Z', decision='PIER-3'),
             booking('Lime', '2032-04-05T13:00:00.000000001Z', decision='Pier-3')]
    levels = {'Maple': 'now', 'Beech': 'now', 'Lime': 'now'}
    assert_repeat(tmp_path, NOON, items, 'Lime', levels, ['Lime', 'Beech', 'Maple'])


@pytest.mark.parametrize('first, second', [('Alder', 'Willow'), ('Willow', 'Alder')])
def test_a_complete_tie_keeps_the_first_request(tmp_path, first, second):
    items = [booking(name, '2032-04-05T13:00:00.000000001Z', decision='boat-7') for name in (first, second)]
    assert_repeat(tmp_path, NOON, items, first, {first: 'now', second: 'now'}, [first, second])


def test_an_answer_stands_even_against_an_earlier_urgent_request(tmp_path):
    iris = booking('Iris', '2032-04-05T12:00:00.0000001Z', decision='path-3')
    rose = item('Rose', at='2032-04-05T11:00:00Z', ask=ask('answered', decision='PATH-3', outcome='Booked.'))
    assert_repeat(tmp_path, NOON, [iris, rose], 'Rose', {'Iris': 'now', 'Rose': 'record'}, ['Iris', 'Rose'])


def test_the_contract_still_decides_the_order_of_levels(tmp_path, contract):
    levels = contract['levels']
    levels[0], levels[1] = levels[1], levels[0]
    write_contract(tmp_path, contract)
    items = [booking('Rye', '2032-04-05T13:00:00Z'), booking('Oat')]
    assert_accepted(tmp_path, NOON, items, [('Oat', 'can-wait'), ('Rye', 'now')], library=tmp_path)


@pytest.mark.parametrize('seed', [*range(8), 12, 22])
def test_edits_and_clock_changes_keep_every_surface_in_order(tmp_path, seed):
    rng = random.Random(seed)
    names = ['Ivy', 'Lily', 'Dill', 'Sage', 'Thyme']
    digits = rng.choice([7, 9, 13, 19, 32])
    scale = 10**digits
    edge = rng.randrange(20, 80)
    created = dict(zip(names, rng.sample(range(1, 100), len(names))))
    deadlines = {name: edge + delta for name, delta in zip(names, [1, -1, 0, 2, -2])}

    def check(clock):
        # Count seconds from noon UTC on the fifth, independently of the ISO strings.
        now = Fraction(clock, scale)
        by = {name: 86400 + Fraction(tick, scale) for name, tick in deadlines.items()}
        born = {name: -10800 + Fraction(tick, scale) for name, tick in created.items()}
        urgent = [name for name in names if 0 < by[name] - now <= 24*3600]
        later = [name for name in names if name not in urgent]
        expected = [(name, 'now') for name in sorted(urgent, key=lambda name: by[name])]
        expected += [(name, 'can-wait') for name in sorted(later, key=lambda name: born[name])]
        at = f'2032-04-05T07:00:00.{clock:0{digits}}-05:00'
        items = [booking(name, f'2032-04-06T14:00:00.{deadlines[name]:0{digits}}+02:00',
                         at=f'2032-04-05T09:00:00.{created[name]:0{digits}}Z') for name in names]
        assert_accepted(tmp_path, at, items, expected)

    check(edge)
    rng.shuffle(names)
    check(edge)
    deadlines[rng.choice(['Ivy', 'Sage'])] = edge - rng.randrange(3, 10)
    check(edge)
    check(edge + rng.choice([1, 2]))


@pytest.mark.parametrize('number', ['0.75', '0.99999999999999999'])
def test_ordinary_json_reads_and_contract_output_keep_json_numbers(tmp_path, write_window, capsys, number):
    path = write_window(number)
    for value in (parse_json(path.read_bytes()), read_json(path)):
        assert type(value['limits']['now_within_hours']) is float
        assert value['limits']['now_within_hours'] == json.loads(number)
        assert type(value['limits']['marked_levels']) is int
        assert json.loads(json.dumps(value, allow_nan=False)) == value
    assert cli.main(['attention', 'contract', '--library', str(tmp_path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert type(result['limits']['now_within_hours']) in (int, float)
    assert result['accepted'] and result['limits']['now_within_hours'] == json.loads(number)


def test_a_negative_decimal_window_rejects_the_contract(tmp_path, write_window):
    write_window('-0.25')
    report = reports(tmp_path, NOON, [booking('Vale', '2032-04-05T13:00:00Z')], accepted=False, library=tmp_path)
    assert report['items'] == []
    violations(report, 'contract-shape', {'/limits/now_within_hours': -0.25}, file='attention.json')


@pytest.mark.parametrize('number', ['1e400', 'NaN', 'Infinity', '-Infinity', pytest.param('9'*310, id='large-integer')])
def test_the_contract_still_refuses_invalid_json_numbers(tmp_path, write_window, number):
    write_window(number)
    with pytest.raises(ValueError, match='Invalid JSON number'):
        attention.load(tmp_path)


def test_the_contract_still_obeys_the_json_size_limit(tmp_path, write_window):
    path = write_window('0.75')
    data = path.read_bytes().ljust(MAX_JSON_BYTES, b' ')
    path.write_bytes(data)
    assert attention.validate(attention.load(tmp_path)) == []
    path.write_bytes(data + b' ')
    with pytest.raises(ValueError, match='JSON exceeds size limit'):
        attention.load(tmp_path)
