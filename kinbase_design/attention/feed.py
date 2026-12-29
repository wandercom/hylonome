"""Assign a level from facts, then check what was shown, where, and what it cost."""
from datetime import datetime, timedelta
from pathlib import Path
import re
from ..findings import Finding, location, pointer
from ..storage import read_json
from . import contract as contracts

SCHEMA = 'kinbase-attention/1'
KINDS = ('ask', 'replies_to', 'changes')
ASK_STATES = ('open', 'answered', 'withdrawn', 'replaced')
NUMBERED = re.compile(r'(?m)^\s*\d+[.)]\s')
STEP_STATES = ('done', 'doing', 'next')


def moment(value, name):
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError(f'{name} must be an ISO 8601 time') from None
    if parsed.tzinfo is None:
        raise ValueError(f'{name} must carry a time zone')
    return parsed


def read(path):
    feed = read_json(Path(path))
    if not isinstance(feed, dict) or feed.get('schema') != SCHEMA:
        raise ValueError('Expected an attention feed with schema ' + SCHEMA)
    feed = {'items': [], 'work': [], **feed}
    moment(feed.get('at'), 'at')
    for item in feed['items']:
        for member in ('id', 'work', 'statement'):
            if not isinstance(item.get(member), str) or not item[member].strip():
                raise ValueError(f'Every item needs text in {member}')
        moment(item.get('at'), item['id'] + ' at')
        ask = item.get('ask')
        if ask is not None and ask.get('state') not in ASK_STATES:
            raise ValueError(f"{item['id']} ask state must be one of: " + ', '.join(ASK_STATES))
        if ask and ask.get('loss'):
            moment(ask['loss'].get('by'), item['id'] + ' loss by')
    for work in feed['work']:
        for step in work['steps']:
            if step.get('owner') not in {'person', 'agent'} or step.get('state') not in STEP_STATES:
                raise ValueError(f"{work['title']}: each step needs an owner (person or agent) and a state")
    return feed


def level_of(contract, item, at):
    """The only place a level comes from. Senders state facts; none of them is a level."""
    ask = item.get('ask')
    if ask:
        if ask['state'] != 'open':
            return 'record'
        loss = ask.get('loss')
        window = timedelta(hours=contract['limits']['now_within_hours'])
        return 'now' if loss and loss.get('what') and moment(loss['by'], 'by') <= at + window else 'can-wait'
    if item.get('replies_to'):
        return 'reply'
    return 'news' if item.get('changes') else 'record'


def delivery_of(contract, level, quiet=False):
    """When a level may arrive. A person who has stopped for the day is interrupted only by Now."""
    how = next(entry['delivery'] for entry in contract['levels'] if entry['id'] == level)
    return 'hold' if quiet and how == 'batch' else how


def ordered(contract, feed):
    """Items with their level, in the one order every surface uses.

    Levels keep their contract order. Inside Now the earliest loss leads; everywhere else the
    oldest does, so an item never moves because another one arrived.
    """
    at = moment(feed['at'], 'at')
    ranks = {level['id']: rank for rank, level in enumerate(contract['levels'])}
    placed = [(level_of(contract, item, at), item) for item in feed['items']]
    return sorted(placed, key=lambda pair: (ranks[pair[0]], moment(
        pair[1]['ask']['loss']['by'] if pair[0] == 'now' else pair[1]['at'], 'at')))


def answer_findings(contract, ask, at, add):
    answer = ask.get('answer') or {}
    form, rule = answer.get('form'), contract['answers'].get(answer.get('form'))
    if rule is None:
        add('answer-form', [*at, 'answer', 'form'], 'one of: ' + ', '.join(contract['answers']),
            'Every answer is a button. Radio buttons, checkboxes and typed replies take two steps for one choice.')
        return
    labels = [option.get('label') for option in answer.get('options', [])]
    if rule['options']:
        low, high = rule['options']
        if not low <= len(labels) <= high:
            add('answer-options', [*at, 'answer', 'options'], f'{low} to {high} options', rule['use'])
    if len(set(labels)) != len(labels):
        add('answer-options', [*at, 'answer', 'options'], 'different labels', 'Two buttons read the same.')
    required = {'choose': (), 'words': ('prompt', 'why', 'submit'), 'act': ('open', 'done')}[form]
    for member in required:
        if not answer.get(member):
            add('answer-form', [*at, 'answer', member], member + ' text', rule['use'], 'missing')
    pressed = [([*at, 'answer', 'options', i, 'label'], label) for i, label in enumerate(labels)]
    pressed += [([*at, 'answer', member], answer[member]) for member in ('submit', 'open', 'done') if answer.get(member)]
    for where, label in pressed:
        if not isinstance(label, str) or not label.strip() or len(label) > contract['limits']['label_characters']:
            add('answer-label', where, f"1 to {contract['limits']['label_characters']} characters", 'A label is read before the press.')
        elif label.strip().lower() in contract['phrases']['vague_labels']:
            add('answer-label', where, 'the act itself, such as "Send the invoice"',
                'A label that only agrees sends the person back to reread the statement.')


def shown_findings(contract, level, item, at, add):
    definition = next(entry for entry in contract['levels'] if entry['id'] == level)
    marker, appearances = definition['marker'], item.get('shown', [])
    state = item['ask']['state'] if item.get('ask') else None
    for index, shown in enumerate(appearances):
        where = [*at, 'shown', index]
        if shown.get('place') != definition['place']:
            add('place', [*where, 'place'], definition['place'],
                f"{level} is always in {definition['place']}; a person looks for it there.")
        if state and shown.get('state', state) != state:
            add('stale', [*where, 'state'], state, 'This copy still says something the ask itself no longer says.')
        expected = (marker['plain'], marker['word']) if marker else (None, None)
        for member, value in zip(('marker', 'word'), expected):
            if shown.get(member) != value:
                add('marker', [*where, member], value or 'no ' + member,
                    f'{level} looks the same on every surface.' if marker else f'{level} never carries a mark.')
        if state == 'open' and shown.get('control') is False:
            add('control-with-statement', [*where, 'control'], 'the answer beside the statement',
                'The person has to search for what to press.')
    if len(appearances) > 1:
        add('one-appearance', [*at, 'shown'], 'one appearance', 'Each copy is read again, and only one can be current.')


def cost(contract, feed, placed):
    """Counts of what a person was put through. Deliberately not converted to minutes."""
    homes = {level['id']: level for level in contract['levels']}
    result = {'read': 0, 'words': 0, 'read_for_nothing': 0, 'switches': 0, 'searches': 0, 'hiccups': 0}
    for level, item in placed:
        ask = item.get('ask')
        result['hiccups'] += max(0, item.get('presses', 0) - 1)
        pushed = [s for s in item.get('shown', []) if s.get('place') != 'record']
        for index, shown in enumerate(pushed):
            result['read'] += 1
            result['words'] += len(shown.get('text', item['statement']).split())
            stale = ask and shown.get('state', ask['state']) != ask['state']
            result['read_for_nothing'] += bool(index or stale or homes[level]['delivery'] == 'never' and not ask)
            result['switches'] += bool(ask and shown['place'] != 'asks')
            result['searches'] += bool(ask and shown.get('control') is False)
    return result


def assess(contract, feed, file='feed.json'):
    """Pure: the levels, the findings and the cost of one feed under one contract."""
    findings = [{**finding} for finding in contracts.validate(contract)]
    limits, phrases = contract['limits'], contract['phrases']

    def add(rule, parts, expected, message, type='violation'):
        at, observed = location(feed, pointer(*parts))
        findings.append(Finding(type, rule, file, at, observed, expected, message).to_dict())

    placed = ordered(contract, feed)
    levels = {id(item): level for level, item in placed}
    ids, questions = {}, {}
    for index, item in enumerate(feed['items']):
        at, level = ['items', index], levels[id(item)]
        kinds = [kind for kind in KINDS if item.get(kind)]
        if 'level' in item:
            add('level-declared', [*at, 'level'], 'facts, with no level', 'A sender that picks its own level always picks a high one.')
        if len(kinds) > 1:
            add('one-job', at, 'only one of: ' + ', '.join(KINDS), 'Split it: a message asks, answers or tells.')
        if item['id'] in ids:
            add('one-record', [*at, 'id'], 'one record for each id', 'An ask changes in place; it is not asked again beside itself.')
        ids[item['id']] = item
        if item.get('replies_to') in questions:
            add('one-reply', [*at, 'replies_to'], 'one reply for each question', 'The question already has its answer.')
        if item.get('replies_to'):
            questions[item['replies_to']] = item
        if len(item['statement']) > limits['statement_characters']:
            add('statement-length', [*at, 'statement'], f"at most {limits['statement_characters']} characters",
                'The point has to fit one look. The rest belongs on the record.')
        for text_at, text in [([*at, 'statement'], item['statement']),
                              *(([*at, 'shown', i, 'text'], s['text']) for i, s in enumerate(item.get('shown', [])) if s.get('text'))]:
            lowered = text.lower()
            if any(phrase in lowered for phrase in phrases['disclaimers']):
                add('disclaimer', text_at, 'nothing sent, or the point alone',
                    'Saying that it could have been skipped is only learned by reading it.')
            typed = any(phrase in lowered for phrase in phrases['typed_answers'])
            if not item.get('ask') and (typed or any(phrase in lowered for phrase in phrases['asks_in_prose'])):
                add('ask-in-prose', text_at, 'an ask with an answer form, in the asks place',
                    'The person has to act, but there is nothing here to press.')
            if item.get('ask') and (typed or len(NUMBERED.findall(text)) > 1 or text != item['statement']):
                add('answer-in-text', text_at, 'the statement alone, beside its own buttons',
                    'An ask is not buried in a longer text, and it has no second way to answer it.')
        ask = item.get('ask')
        if ask and ask['state'] == 'open':
            if ask.get('loss') and not ask['loss'].get('what'):
                add('loss', [*at, 'ask', 'loss'], 'what is lost, and by when', 'A deadline that costs nothing is not a loss.')
            answer_findings(contract, ask, [*at, 'ask'], add)
        elif ask and not ask.get('outcome'):
            add('outcome', [*at, 'ask'], 'one line saying what was decided', 'A closed ask collapses into its answer.', 'missing')
        shown_findings(contract, level, item, at, add)
    open_asks = {item['id'] for item in feed['items'] if (item.get('ask') or {}).get('state') == 'open'}
    for index, work in enumerate(feed['work']):
        for number, step in enumerate(work['steps']):
            if step['owner'] == 'person' and step['state'] == 'doing' and step.get('ask') not in open_asks:
                add('step-without-ask', ['work', index, 'steps', number], 'the id of an open ask',
                    'The work waits on a person who has nothing to press.')
    counts = {level['id']: sum(found == level['id'] for found, _ in placed) for level in contract['levels']}
    if counts['now'] > max(1, int(limits['now_share_of_asks'] * len(open_asks))):
        add('now-crowded', ['items'], f"at most {limits['now_share_of_asks']:.0%} of open asks at Now, or one",
            'When most asks carry the top mark, the mark says nothing. Recheck each named loss.', 'needs-review')
    return {'contract': contract['version'],
            'accepted': not any(f['type'] in {'missing', 'violation'} for f in findings),
            'needs_review': sum(f['type'] == 'needs-review' for f in findings),
            'counts': counts, 'cost': cost(contract, feed, placed),
            'items': [{'id': item['id'], 'level': level, 'delivery': delivery_of(contract, level, feed.get('quiet') is True),
                       'place': next(e['place'] for e in contract['levels'] if e['id'] == level)} for level, item in placed],
            'findings': findings}


def check(library, path, version='v1'):
    return assess(contracts.load(library, version), read(path), Path(path).name)
