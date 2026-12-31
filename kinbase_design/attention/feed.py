"""Assign a level from facts, then check what was shown, where, and what it cost."""
from datetime import datetime
from decimal import Context, Decimal, MAX_EMAX, MAX_PREC, MIN_EMIN
from pathlib import Path
import re
from ..findings import Finding, location, pointer
from ..storage import read_json
from . import contract as contracts
from .text import as_seen, displayed, says

SCHEMA = 'kinbase-attention/1'
KINDS = ('ask', 'replies_to', 'changes')
ASK_STATES = ('open', 'answered', 'withdrawn', 'replaced', 'expired')
ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/#-]*')
NUMBERED = re.compile(r'(?m)^\s*\d+[.)]\s')
STEP_STATES = ('done', 'doing', 'next')
ID_RULE = 'letters, digits and . _ : / # -, starting with a letter or digit'
# Besides a point or comma, fromisoformat accepts HH:MM:SS:digits and compact HHMMSSdigits.
FRACTION = re.compile(r'(?:\d\d(?::?\d\d){0,2}[.,]|\d\d:\d\d:\d\d:|\d{6}(?=\d\d))(\d+)', re.ASCII)
# Keep all input digits through addition, subtraction and conversion from hours to seconds.
TIME = Context(prec=MAX_PREC, Emin=MIN_EMIN, Emax=MAX_EMAX)


def clock_start(value):
    """Skip the date and its one separator, which can itself be a sign, digit or decimal point."""
    if value[4] == 'W':
        # A basic week date can omit the weekday. A numeric separator precedes pairs of clock digits.
        digits = re.match(r'[0-9]*', value[7:]).end()
        if digits < 2:
            return 8 + digits
        return 8 if digits % 2 else 9
    if value[4:6] == '-W':
        return 11 if value[8] == '-' and value[10] not in '0123456789' else 9
    return 11 if value[4] == '-' else 9


def seconds(whole, clock):
    """Attach the full fraction, even on a clock or offset that omits minutes or seconds."""
    fraction = FRACTION.match(clock)
    return Decimal(f'{whole}.{fraction[1]}') if fraction else Decimal(whole)


def moment(value, name):
    """UTC seconds. fromisoformat validates the spelling but truncates both fractions to microseconds."""
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError(f'{name} must be an ISO 8601 time') from None
    if parsed.tzinfo is None:
        raise ValueError(f'{name} must carry a time zone')
    clock, sign, zone = re.split(r'([Z+-])', value[clock_start(value):], maxsplit=1)
    whole = parsed.toordinal() * 86400 + parsed.hour * 3600 + parsed.minute * 60 + parsed.second
    local = seconds(whole, clock)
    if sign == 'Z':
        return local
    # A subsecond offset alone becomes UTC in datetime, so take its sign from the input too.
    offset = seconds(abs(parsed.utcoffset()).seconds, zone)
    return TIME.add(local, offset) if sign == '-' else TIME.subtract(local, offset)


def is_id(value):
    return isinstance(value, str) and ID.fullmatch(value) is not None


def shaped(value, kind, name):
    if not isinstance(value, kind):
        raise ValueError(f"{name} must be {'an object' if kind is dict else 'a list'}")
    return value


def read(path):
    feed = read_json(Path(path))
    if not isinstance(feed, dict) or feed.get('schema') != SCHEMA:
        raise ValueError('Expected an attention feed with schema ' + SCHEMA)
    feed = {'items': [], 'work': [], **feed}
    moment(feed.get('at'), 'at')
    if not isinstance(feed.get('quiet', False), bool):
        raise ValueError('quiet must be true or false')
    for item in shaped(feed['items'], list, 'items'):
        shaped(item, dict, 'Every item')
        for member in ('id', 'work', 'statement'):
            if not says(item.get(member)):
                raise ValueError(f'Every item needs text in {member}')
        for member in ('id', 'replies_to'):
            if member in item and not is_id(item[member]):
                raise ValueError(f"{item['id']} {member} must be an id: {ID_RULE}")
        moment(item.get('at'), item['id'] + ' at')
        for shown in shaped(item.get('shown', []), list, item['id'] + ' shown'):
            if not isinstance(shaped(shown, dict, item['id'] + ' shown entry').get('text', ''), str):
                raise ValueError(item['id'] + ' shown text must be text')
        if type(item.get('presses', 0)) is not int:
            raise ValueError(item['id'] + ' needs a whole number in presses')
        if 'ask' not in item:
            continue
        ask = shaped(item['ask'], dict, item['id'] + ' ask')
        if ask.get('state') not in ASK_STATES:
            raise ValueError(f"{item['id']} ask state must be one of: " + ', '.join(ASK_STATES))
        if 'loss' in ask:
            moment(shaped(ask['loss'], dict, item['id'] + ' loss').get('by'), item['id'] + ' loss by')
    for work in shaped(feed['work'], list, 'work'):
        if not says(shaped(work, dict, 'Every work').get('title')):
            raise ValueError('Every work needs text in title')
        for step in shaped(work.get('steps'), list, work['title'] + ' steps'):
            if not says(shaped(step, dict, work['title'] + ' step').get('text')):
                raise ValueError(f"{work['title']}: each step needs text")
            if step.get('owner') not in ('person', 'agent') or step.get('state') not in STEP_STATES:
                raise ValueError(f"{work['title']}: each step needs an owner (person or agent) and a state")
            if 'ask' in step and not is_id(step['ask']):
                raise ValueError(f"{work['title']}: a step's ask must be an id: {ID_RULE}")
    return feed


def loss_time(ask):
    return moment(ask['loss']['by'], 'by') if ask.get('loss') else None


def level_of(item, at, window):
    """The only place a level comes from. Senders state facts; none of them is a level."""
    ask = item.get('ask')
    if ask:
        if ask['state'] != 'open':
            return 'record'
        by = loss_time(ask)
        if by is None:
            return 'can-wait'
        if by <= at:
            return 'record'  # What would be lost is already lost, so nothing here is worth an interruption.
        return 'now' if says(ask['loss'].get('what')) and TIME.subtract(by, at) <= window else 'can-wait'
    if item.get('replies_to'):
        return 'reply'
    return 'news' if says(item.get('changes')) else 'record'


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
    window = TIME.multiply(contracts.decimal_amount(contract['limits']['now_within_hours']), 3600)
    ranks = {level['id']: rank for rank, level in enumerate(contract['levels'])}
    placed = [(level_of(item, at, window), item) for item in feed['items']]
    return sorted(placed, key=lambda pair: (ranks[pair[0]], moment(
        pair[1]['ask']['loss']['by'] if pair[0] == 'now' else pair[1]['at'], 'at')))


def repeated(placed):
    """Asks that put a decision to the person again, each with the id of the one that stands.

    The answered one stands, then the most urgent, then the oldest, so a repeat never hides a loss.
    """
    def priority(pair):
        level, item = pair
        created = moment(item['at'], 'at')
        if item['ask']['state'] == 'answered':
            return 0, created
        if level == 'now':
            return 1, loss_time(item['ask']), created
        return (2 if level == 'can-wait' else 3), created

    decisions, again = {}, {}
    for level, item in placed:
        ask = item.get('ask')
        if ask and ask['state'] in {'open', 'answered'} and is_id(ask.get('decision')):
            decisions.setdefault(ask['decision'].casefold(), []).append((level, item))
    for asks in decisions.values():
        if len(asks) == 1:
            continue
        _, winner = min(asks, key=priority)
        for _, item in asks:
            if item is not winner:
                again[id(item)] = winner['id']
    return again


def answer_findings(contract, ask, at, add):
    answer = ask['answer'] if isinstance(ask.get('answer'), dict) else {}
    form = answer.get('form')
    forms = {name: rule for name, rule in contract['answers'].items() if name in contracts.FORMS}
    rule = forms.get(form) if isinstance(form, str) else None
    if rule is None:
        add('answer-form', [*at, 'answer', 'form'], 'one of: ' + ', '.join(forms),
            'Every answer is a button. Radio buttons, checkboxes and typed replies take two steps for one choice.')
        return
    options = answer.get('options', [])
    if not isinstance(options, list) or not all(isinstance(option, dict) for option in options):
        add('answer-options', [*at, 'answer', 'options'], 'a list of objects, each with a label', rule['use'])
        return
    labels = [option.get('label') for option in options]
    if rule['options']:
        low, high = rule['options']
        if not low <= len(labels) <= high:
            add('answer-options', [*at, 'answer', 'options'], f'{low} to {high} options', rule['use'])
    required = {'choose': (), 'words': ('prompt', 'why', 'submit'), 'act': ('open', 'done')}[form]
    for member in required:
        if not says(answer.get(member)):
            add('answer-form', [*at, 'answer', member], member + ' text', rule['use'], 'missing')
    pressed = [([*at, 'answer', 'options', i, 'label'], label) for i, label in enumerate(labels)]
    pressed += [([*at, 'answer', member], answer[member]) for member in ('submit', 'open', 'done') if answer.get(member)]
    seen = set()
    for where, label in pressed:
        plain = as_seen(label) if isinstance(label, str) else ''
        if not plain or len(label) > contract['limits']['label_characters']:
            add('answer-label', where, f"1 to {contract['limits']['label_characters']} characters", 'A label is read before the press.')
        elif plain in seen:
            add('answer-label', where, 'a label that reads differently from the others',
                'Two buttons look the same, so the person cannot tell which one they are pressing.')
        elif plain.strip('.!') in map(as_seen, contract['phrases']['vague_labels']):
            add('answer-label', where, 'the act itself, such as "Send the invoice"',
                'A label that only agrees sends the person back to reread the statement.')
        seen.add(plain)


def unobserved(item, shown):
    """What an appearance leaves out, and so cannot vouch for: its place, and for an ask what the person saw."""
    known = {'place': says(shown.get('place'))}
    if item.get('ask'):
        known |= {'text': says(shown.get('text')), 'state': shown.get('state') in ASK_STATES,
                  'control': isinstance(shown.get('control'), bool)}
    return [member for member, ok in known.items() if not ok]


def shown_findings(contract, level, item, at, add):
    definition = next(entry for entry in contract['levels'] if entry['id'] == level)
    marker, appearances = definition['marker'], item.get('shown', [])
    state = item['ask']['state'] if item.get('ask') else None
    for index, shown in enumerate(appearances):
        where = [*at, 'shown', index]
        if says(shown.get('place')) and shown['place'] != definition['place']:
            add('place', [*where, 'place'], definition['place'],
                f"{level} is always in {definition['place']}; a person looks for it there.")
        for member in unobserved(item, shown):
            add('unobserved', [*where, member], f'what was shown in {member}',
                'What was shown passes only on evidence of where it was, and of what the person saw.', 'missing')
        if state and shown.get('state', state) != state:
            add('stale', [*where, 'state'], state, 'This copy still says something the ask itself no longer says.')
        elif state and state != 'open' and says(shown.get('text')) and displayed(shown['text']) != displayed(item['ask'].get('outcome')):
            add('stale', [*where, 'text'], 'the outcome', 'The ask is closed, and this copy still puts the old question.')
        expected = (marker['plain'], marker['word']) if marker else (None, None)
        for member, value in zip(('marker', 'word'), expected):
            if shown.get(member) != value:
                add('marker', [*where, member], value or 'no ' + member,
                    f'{level} looks the same on every surface.' if marker else f'{level} never carries a mark.')
        if state == 'open' and shown.get('control') is False:
            add('control-with-statement', [*where, 'control'], 'the answer beside the statement',
                'The person has to search for what to press.')
        if state != 'open' and shown.get('control') is True:
            add('control-without-ask', [*where, 'control'], 'no control',
                'Only an open ask can be answered. A button anywhere else offers a second way, or one that does nothing.')
    if len(appearances) > 1:
        add('one-appearance', [*at, 'shown'], 'one appearance', 'Each copy is read again, and only one can be current.')


def cost(contract, placed, again):
    """Counts of what a person was put through. Deliberately not converted to minutes."""
    homes = {level['id']: level for level in contract['levels']}
    result = {'read': 0, 'words': 0, 'read_for_nothing': 0, 'switches': 0, 'searches': 0, 'hiccups': 0, 'unknown': 0}
    for level, item in placed:
        ask = item.get('ask')
        result['hiccups'] += max(0, item.get('presses', 0) - 1)
        read_before = False
        for shown in item.get('shown', []):
            result['unknown'] += bool(unobserved(item, shown))
            if not says(shown.get('place')) or shown['place'] == contracts.home(contract, 'record'):
                continue  # Kept on the record, or perhaps so: nobody can say that the person was made to read it.
            result['read'] += 1
            result['words'] += len(shown.get('text', item['statement']).split())
            looks = shown.get('state', ask['state']) if ask else None
            result['read_for_nothing'] += bool(read_before or ask and looks != ask['state'] or id(item) in again
                                               or homes[level]['delivery'] == 'never')
            result['switches'] += bool(ask and shown['place'] != contracts.home(contract, 'now'))
            result['searches'] += looks == 'open' and shown.get('control') is False
            read_before = True
    return result


def assess(contract, feed, file='feed.json'):
    """Pure: the levels, the findings and the cost of one feed under one contract."""
    findings = contracts.validate(contract)
    if any(finding['rule'] in {'contract-shape', 'level-place'} for finding in findings):
        return {'contract': contract.get('version'), 'accepted': False, 'needs_review': 0,
                'counts': {}, 'cost': {}, 'items': [], 'findings': findings}
    limits = contract['limits']
    phrases = {name: [phrase.lower() for phrase in contract['phrases'][name]] for name in contracts.PHRASES}

    def add(rule, parts, expected, message, type='violation'):
        at, observed = location(feed, pointer(*parts))
        findings.append(Finding(type, rule, file, at, observed, expected, message).to_dict())

    placed = ordered(contract, feed)
    levels = {id(item): level for level, item in placed}
    again = repeated(placed)
    ids, questions = {}, {}
    for index, item in enumerate(feed['items']):
        at, level = ['items', index], levels[id(item)]
        kinds = [kind for kind in KINDS if item.get(kind)]
        if 'level' in item:
            add('level-declared', [*at, 'level'], 'facts, with no level', 'A sender that picks its own level always picks a high one.')
        if len(kinds) > 1:
            add('one-job', at, 'only one of: ' + ', '.join(KINDS), 'Split it: a message asks, answers or tells.')
        if 'changes' in item and not says(item['changes']):
            add('changes', [*at, 'changes'], 'what it changes for the person', 'News that changes nothing belongs on the record.')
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
                              *(([*at, 'shown', i, 'text'], s['text']) for i, s in enumerate(item.get('shown', [])) if says(s.get('text')))]:
            lowered = text.lower()
            if any(phrase in lowered for phrase in phrases['disclaimers']):
                add('disclaimer', text_at, 'nothing sent, or the point alone',
                    'Saying that it could have been skipped is only learned by reading it.')
            typed = any(phrase in lowered for phrase in phrases['typed_answers'])
            if not item.get('ask') and (typed or any(phrase in lowered for phrase in phrases['asks_in_prose'])):
                add('ask-in-prose', text_at, 'an ask with an answer form, in the asks place',
                    'The person has to act, but there is nothing here to press.')
            if item.get('ask') and (typed or len(NUMBERED.findall(text)) > 1
                                    or item['ask']['state'] == 'open' and displayed(text) != displayed(item['statement'])):
                add('answer-in-text', text_at, 'the statement alone, beside its own buttons',
                    'An ask is not buried in a longer text, and it has no second way to answer it.')
        ask = item.get('ask')
        if ask:
            if not is_id(ask.get('decision')):
                add('decision', [*at, 'ask', 'decision'], 'the id of the decision itself, in ' + ID_RULE,
                    'Everyone who may ask for it uses this one id, so a stray space would make it two decisions.',
                    'violation' if ask.get('decision') else 'missing')
            if id(item) in again:
                add('one-decision', [*at, 'ask', 'decision'], f'no other record beside {again[id(item)]}',
                    'The same decision reaches the person again. Close this one as replaced or withdrawn.')
        if ask and ask['state'] == 'open':
            if ask.get('loss') and not says(ask['loss'].get('what')):
                add('loss', [*at, 'ask', 'loss', 'what'], 'what is lost, and by when', 'A deadline that costs nothing is not a loss.')
            if level == 'record':  # Only an elapsed loss puts an open ask on the record.
                add('loss-elapsed', [*at, 'ask', 'loss', 'by'], 'a time still to come, or the ask closed as expired',
                    'The loss has happened. Close the ask, and open a new one only if something can still be saved.')
            answer_findings(contract, ask, [*at, 'ask'], add)
        elif ask and not says(ask.get('outcome')):
            add('outcome', [*at, 'ask', 'outcome'], 'one line saying what was decided', 'A closed ask collapses into its answer.', 'missing')
        shown_findings(contract, level, item, at, add)
    open_asks = {item['id'] for item in feed['items'] if (item.get('ask') or {}).get('state') == 'open'}
    for index, work in enumerate(feed['work']):
        for number, step in enumerate(work['steps']):
            if 'ask' in step and not is_id(step['ask']):
                add('step-link', ['work', index, 'steps', number, 'ask'], 'the id of an ask, in ' + ID_RULE,
                    'A step leads to one ask, or carries no link.')
            if step['owner'] == 'person' and step['state'] == 'doing' and not (is_id(step.get('ask')) and step['ask'] in open_asks):
                add('step-without-ask', ['work', index, 'steps', number], 'the id of an open ask',
                    'The work waits on a person who has nothing to press.')
    counts = {level['id']: sum(found == level['id'] for found, _ in placed) for level in contract['levels']}
    if counts['now'] > max(1, limits['now_share_of_asks'] * len(open_asks)):
        add('now-crowded', ['items'], f"at most {limits['now_share_of_asks']:.0%} of open asks at Now, or one",
            'When most asks carry the top mark, the mark says nothing. Recheck each named loss.', 'needs-review')
    return {'contract': contract['version'],
            'accepted': not any(f['type'] in {'missing', 'violation'} for f in findings),
            'needs_review': sum(f['type'] == 'needs-review' for f in findings),
            'counts': counts, 'cost': cost(contract, placed, again),
            'items': [{'id': item['id'], 'level': level,
                       'delivery': 'never' if id(item) in again else delivery_of(contract, level, feed.get('quiet') is True),
                       'place': next(e['place'] for e in contract['levels'] if e['id'] == level)} for level, item in placed],
            'findings': findings}


def check(library, path, version='v1'):
    return assess(contracts.load(library, version), read(path), Path(path).name)
