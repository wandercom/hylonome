"""Load an attention contract and check that its markers can be told apart."""
from decimal import Context, Decimal, MAX_PREC, MIN_EMIN
from itertools import combinations
from math import inf
from ..checks.math import color, contrast
from ..findings import Finding, location, pointer
from ..ingest.quantize import delta_e
from ..storage import JsonFloat, identifier, inside, read_json
from .text import as_seen, says, visible

SCHEMA = 'kinbase-attention-contract/1'
MODES = ('light', 'dark')
ASKING = ('now', 'can-wait')
MARKED = (*ASKING, 'news')
# How each level arrives is part of what it means, so a contract can't pick another way.
DELIVERY = {'now': 'interrupt', 'can-wait': 'list', 'news': 'batch', 'reply': 'answer', 'record': 'never'}
LEVELS = tuple(DELIVERY)
FORMS = {'choose', 'words', 'act'}
AMOUNTS = ('marked_levels', 'now_within_hours', 'statement_characters', 'label_characters', 'text_contrast', 'color_difference')
PHRASES = ('disclaimers', 'asks_in_prose', 'typed_answers', 'vague_labels')
SHAPES = {'circle': '<circle cx="8" cy="8" r="7"/>', 'diamond': '<path d="M8 0l8 8-8 8-8-8z"/>',
          'square': '<path d="M1 1h14v14H1z"/>'}

# Machado, Oliveira and Fernandes (2009), severity 1.0, applied to linear sRGB.
COLOR_VISION = {
    'typical': ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    'protanopia': ((.152286, 1.052583, -.204868), (.114503, .786281, .099216), (-.003882, -.048116, 1.051998)),
    'deuteranopia': ((.367322, .860646, -.227968), (.280085, .672501, .047413), (-.011820, .042940, .968881)),
    'tritanopia': ((1.255528, -.076749, -.178779), (-.078411, .930809, .147602), (.004733, .691367, .303900)),
}


def load(library, version='v1'):
    contract = read_json(inside(library, 'attention', identifier(version), 'attention.json'), keep_float_text=True)
    if not isinstance(contract, dict) or contract.get('schema') != SCHEMA:
        raise ValueError('Expected an attention contract with schema ' + SCHEMA)
    return contract


def drawn(value):
    """The one form in which a color is measured and drawn, so a browser can't read it differently."""
    return '#' + ''.join(f'{round(255*channel):02x}' for channel in color(value)[:3])


def seen_as(value, vision):
    """The sRGB hex a person with this colour vision would match to the given colour."""
    linear = [v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in color(drawn(value))[:3]]
    mixed = [max(0, min(1, sum(a*b for a, b in zip(row, linear)))) for row in COLOR_VISION[vision]]
    return '#' + ''.join(f'{round(255*(12.92*v if v <= .0031308 else 1.055*v**(1/2.4)-.055)):02x}' for v in mixed)


def home(contract, id):
    """The place a level always appears in."""
    return next(level['place'] for level in contract['levels'] if level['id'] == id)


def marked(contract):
    return [(index, level) for index, level in enumerate(contract['levels']) if level['marker']]


def one_word(value):
    return says(value) and value.split() == [value]


def opaque(value):
    """A color that the checks can measure: solid, with every channel in range."""
    rgba = color(value)
    return rgba is not None and rgba[3] == 1 and all(0 <= channel <= 1 for channel in rgba[:3])


def decimal_amount(value):
    """Use the written number when available, including exponents too small for a float."""
    if type(value) is JsonFloat:
        return Context(prec=MAX_PREC, Emin=MIN_EMIN).create_decimal(value.literal)
    return Decimal(str(value) if type(value) is float else value)


def amount(value):
    if type(value) is JsonFloat:
        return decimal_amount(value) >= 0
    return type(value) in (int, float) and 0 <= value < inf


def malformed(contract):
    """Each part that the other checks and the renderer read, and that isn't there or isn't what they can use."""
    wrong = []

    def need(holds, at, expected):
        if not holds:
            wrong.append((at, expected))
        return holds

    def members(value, at, test, expected, names):
        for name in names:
            need(name in value and test(value[name]), [*at, name], expected)

    def flag(value):
        return isinstance(value, bool)

    parts = {name: contract.get(name) for name in ('levels', 'places', 'answers', 'steps', 'limits', 'surfaces', 'phrases')}
    kinds = {name: list if name == 'levels' else dict for name in parts}
    whole = [need(isinstance(value, kinds[name]), [name], 'a list' if name == 'levels' else 'an object') for name, value in parts.items()]
    members(contract, [], says, 'text', ['version'])
    if not all(whole):
        return wrong
    ids = [level.get('id') for level in parts['levels'] if isinstance(level, dict)]
    need(all(ids.count(id) == 1 for id in LEVELS), ['levels'], 'each of these once: ' + ', '.join(LEVELS))
    # Facts assign every item one of these five, so nothing would ever put an item in another level.
    for index, level in enumerate(parts['levels']):
        at = ['levels', index]
        if not need(isinstance(level, dict), at, 'an object'):
            continue
        members(level, at, lambda value: isinstance(value, str) and value in LEVELS, 'one of: ' + ', '.join(LEVELS), ['id'])
        members(level, at, says, 'text', ['place', 'delivery'])
        if says(level.get('delivery')) and level.get('id') in LEVELS:
            means = DELIVERY[level['id']]
            need(level['delivery'] == means, [*at, 'delivery'], f"{means}, which is how {level['id']} arrives,")
        members(level, at, lambda value: value is None or isinstance(value, dict), 'null or an object', ['marker'])
        if isinstance(level.get('marker'), dict):
            at, marker = [*at, 'marker'], {'fill': False, **level['marker']}
            members(marker, at, says, 'text', ['plain', 'word'])
            members(marker, at, lambda value: True, 'the name of a shape', ['shape'])
            members(marker, at, flag, 'true or false', ['fill'])
            members(marker, at, opaque, 'a solid color', MODES)
    for name, place in parts['places'].items():
        at = ['places', name]
        if need(one_word(name) and isinstance(place, dict), at, 'an object, under a name without spaces'):
            members(place, at, says, 'text', ['title'])
            members(place, at, flag, 'true or false', ['live', 'controls'])
            members(place, at, lambda value: isinstance(value, str), 'text, which may be empty', ['empty'])
    need(FORMS & parts['answers'].keys(), ['answers'], 'at least one of: ' + ', '.join(sorted(FORMS)))
    for form in sorted(FORMS & parts['answers'].keys()):
        at, answer = ['answers', form], parts['answers'][form]
        if need(isinstance(answer, dict), at, 'an object'):
            members(answer, at, says, 'text', ['use'])
            if form == 'choose':
                ends, at = answer.get('options'), [*at, 'options']
                if need(isinstance(ends, list) and len(ends) == 2, at, 'the fewest and the most options'):
                    counts = [need(type(end) is int and end > 0, [*at, i], 'a whole number from 1') for i, end in enumerate(ends)]
                    need(not all(counts) or ends[0] <= ends[1], at, 'the fewest options first')
            else:
                members(answer, at, lambda value: value is None, 'null, because this form draws no options', ['options'])
    for owner in ('person', 'agent'):
        if need(isinstance(parts['steps'].get(owner), dict), ['steps', owner], 'an object'):
            members(parts['steps'][owner], ['steps', owner], says, 'text', ['plain'])
            members(parts['steps'][owner], ['steps', owner], lambda value: isinstance(value, str), 'text, which may be empty', ['word'])
    members(parts['limits'], ['limits'], amount, 'a number, 0 or more', AMOUNTS)
    members(parts['limits'], ['limits'], lambda value: amount(value) and value <= 1, 'a share from 0 to 1', ['now_share_of_asks'])
    for part, names, test, expected in (('surfaces', MODES, opaque, 'a solid color'), ('phrases', PHRASES, says, 'text')):
        for name in names:
            at, entries = [part, name], parts[part].get(name)
            if need(isinstance(entries, list), at, 'a list'):
                members(dict(enumerate(entries)), at, test, expected, range(len(entries)))
                need(part != 'surfaces' or len(entries) > 1, at, 'at least two colors, the page and the card')
    return wrong


def validate(contract):
    """Pure checks of the contract itself; the same rules hold for any later version."""
    file, findings = 'attention.json', []

    def add(rule, at, observed, expected, message):
        findings.append(Finding('violation', rule, file, at, observed, expected, message).to_dict())

    for parts, expected in malformed(contract):
        add('contract-shape', *location(contract, pointer(*parts)), f'{expected} in {pointer(*parts)}',
            'Nothing else can be checked, or drawn, until the contract has its parts.')
    if findings:
        return findings
    limits, levels = contract['limits'], marked(contract)
    if len(levels) > limits['marked_levels']:
        add('marked-levels', '/levels', contract['levels'], f"at most {limits['marked_levels']} marked levels",
            'Two marks that call for the same response are one level.')
    for index, level in enumerate(contract['levels']):
        needs_marker = level['id'] in MARKED
        if needs_marker != (level['marker'] is not None):
            expected = 'a marker object' if needs_marker else 'null'
            add('contract-shape', pointer('levels', index, 'marker'), level['marker'], f"{expected} for {level['id']}",
                'Only Now, Can wait and News have a mark.')
        if level['place'] not in contract['places']:
            add('level-place', pointer('levels', index, 'place'), level['place'], 'a declared place',
                f"{level['id']} has nowhere to appear.")
        elif contract['places'][level['place']]['controls'] != (level['id'] in ASKING):
            add('ask-place', pointer('levels', index, 'place'), level['place'],
                'the place with controls for ' + ' and '.join(ASKING) + ', and another place for every other level',
                'Buttons belong to open asks alone, and open asks to the one place that has buttons.')
    if sum(level['place'] == home(contract, 'record') for level in contract['levels']) > 1:
        add('record-place', '/levels', contract['levels'], 'a place for the record alone',
            'What is kept without being sent cannot share a place with what the person reads.')
    answering = [name for name, place in contract['places'].items() if place['controls']]
    if len(answering) != 1 or not all(contract['places'][name]['live'] for name in answering):
        add('one-asking-place', '/places', contract['places'], 'exactly one place with controls, and it is live',
            'An ask must have one home that can change when it is answered.')
    for (_, left), (index, right) in combinations(levels, 2):
        for part in ('plain', 'shape', 'word'):
            look = {'plain': visible, 'word': as_seen}.get(part, lambda shape: shape)
            if look(left['marker'][part]) == look(right['marker'][part]):
                add('marker-distinct', pointer('levels', index, 'marker', part), right['marker'][part],
                    f"different from {left['id']}, not counting invisible characters", 'Each cue has to separate the levels without the others.')
        for mode in MODES:
            for vision in COLOR_VISION:
                distance = delta_e(seen_as(left['marker'][mode], vision), seen_as(right['marker'][mode], vision))
                if distance < limits['color_difference']:
                    add('marker-color-difference', pointer('levels', index, 'marker', mode), right['marker'][mode],
                        f"CIEDE2000 of at least {limits['color_difference']} from {left['id']}",
                        f"With {vision} vision in {mode} mode the difference is {distance:.1f}.")
    for index, level in levels:
        if not isinstance(level['marker']['shape'], str) or level['marker']['shape'] not in SHAPES:
            add('marker-shape', pointer('levels', index, 'marker', 'shape'), level['marker']['shape'],
                'one of: ' + ', '.join(SHAPES), 'A shape that nothing can draw leaves the mark with one cue fewer.')
        for mode in MODES:
            for surface in contract['surfaces'][mode]:
                ratio = contrast(color(drawn(level['marker'][mode])), color(drawn(surface)))
                if ratio < limits['text_contrast']:
                    add('marker-contrast', pointer('levels', index, 'marker', mode), level['marker'][mode],
                        f"contrast of at least {limits['text_contrast']}:1 on {surface}",
                        f"The {level['id']} marker has {ratio:.2f}:1.")
    return findings
