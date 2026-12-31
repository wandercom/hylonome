"""Now, Can wait and News alone carry marks, whatever the order of the levels."""
import json
import pytest
from kinbase_design import attention
from tests.test_attention import AT, ask, contract as contract, item


def write_contract(tmp_path, contract):
    folder = tmp_path/'attention'/'v1'
    folder.mkdir(parents=True)
    (folder/'attention.json').write_text(json.dumps(contract), encoding='utf-8')


def assert_marker_faults(findings, expected):
    assert {f['pointer']: f['observed'] for f in findings} == expected
    for finding in findings:
        assert (finding['type'], finding['rule'], finding['file']) == ('violation', 'contract-shape', 'attention.json')


def test_now_cannot_lose_its_marker(contract, tmp_path):
    contract['levels'][0]['marker'] = None
    write_contract(tmp_path, contract)
    assert_marker_faults(attention.validate(attention.load(tmp_path)), {'/levels/0/marker': None})


def test_a_missing_can_wait_marker_stops_the_feed_before_any_item_gets_a_level(contract):
    answer = {'form': 'choose', 'options': [{'label': 'Elm'}, {'label': 'Pine'}]}
    choice = item('tree', work='Garden', statement='Which tree should we plant?', ask=ask(answer=answer))
    feed = {'schema': 'kinbase-attention/1', 'at': AT, 'items': [choice], 'work': []}
    valid = attention.assess(contract, feed)
    assert valid['accepted'] and valid['items'][0]['level'] == 'can-wait'

    contract['levels'][1]['marker'] = None
    report = attention.assess(contract, feed)
    assert not report['accepted'] and report['items'] == []
    assert report['counts'] == {} and report['cost'] == {}
    assert_marker_faults(report['findings'], {'/levels/1/marker': None})


def test_moving_the_news_marker_to_reply_reports_both_locations(contract):
    news, reply = contract['levels'][2:4]
    reply['marker'], news['marker'] = news['marker'], None
    assert sum(level['marker'] is not None for level in contract['levels']) == 3
    assert_marker_faults(attention.validate(contract), {
        '/levels/2/marker': None, '/levels/3/marker': reply['marker']})


def test_moving_the_now_marker_to_record_names_both_reordered_positions(contract):
    now, can_wait, news, reply, record = contract['levels']
    contract['levels'] = [news, record, can_wait, now, reply]
    assert attention.validate(contract) == []

    record['marker'], now['marker'] = now['marker'], None
    assert_marker_faults(attention.validate(contract), {
        '/levels/1/marker': record['marker'], '/levels/3/marker': None})


@pytest.mark.parametrize('index', [3, 4])
def test_an_extra_copy_of_a_mark_is_still_counted_and_compared(contract, index):
    contract['levels'][index]['marker'] = contract['levels'][2]['marker'].copy()
    found = {(f['rule'], f['pointer']) for f in attention.validate(contract)}
    assert ('marked-levels', '/levels') in found
    assert ('marker-distinct', f'/levels/{index}/marker/plain') in found
    assert ('marker-color-difference', f'/levels/{index}/marker/light') in found
    assert ('contract-shape', f'/levels/{index}/marker') in found


def test_a_missing_news_marker_leaves_only_a_rejected_report_even_for_an_empty_feed(contract, tmp_path):
    feed = {'schema': 'kinbase-attention/1', 'at': '2030-05-01T10:00:00Z', 'items': [], 'work': []}
    assert attention.assess(contract, feed)['accepted']
    path, out = tmp_path/'feed.json', tmp_path/'out'
    path.write_text(json.dumps(feed), encoding='utf-8')
    contract['levels'][2]['marker'] = None
    write_contract(tmp_path, contract)

    report = attention.render(tmp_path, path, out)
    assert json.loads((out/'report.json').read_text(encoding='utf-8')) == report
    assert (report['accepted'], report['built']) == (False, False)
    assert_marker_faults(report['findings'], {'/levels/2/marker': None})
    assert report['files'] == ['report.json']
    assert not (out/'index.html').exists() and not (out/'feed.txt').exists()
