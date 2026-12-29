"""Load an attention contract and check that its markers can be told apart."""
from itertools import combinations
import re
from ..checks.math import color, contrast
from ..findings import Finding, location, pointer
from ..ingest.quantize import delta_e
from ..storage import ID, identifier, inside, read_json
from .text import as_seen, says

SCHEMA = 'kinbase-attention-contract/1'
MODES = ('light', 'dark')
ASKING = ('now', 'can-wait')
LEVELS = (*ASKING, 'news', 'reply', 'record')
DELIVERIES = ('interrupt', 'list', 'batch', 'answer', 'never')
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
    contract = read_json(inside(library, 'attention', identifier(version), 'attention.json'))
    if not isinstance(contract, dict) or contract.get('schema') != SCHEMA:
        raise ValueError('Expected an attention contract with schema ' + SCHEMA)
    return contract


def seen_as(value, vision):
    """The sRGB hex a person with this colour vision would match to the given colour."""
    linear = [v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in color(value)[:3]]
    mixed = [max(0, min(1, sum(a*b for a, b in zip(row, linear)))) for row in COLOR_VISION[vision]]
    return '#' + ''.join(f'{round(255*(12.92*v if v <= .0031308 else 1.055*v**(1/2.4)-.055)):02x}' for v in mixed)


def home(contract, id):
    """The place a level always appears in."""
    return next(level['place'] for level in contract['levels'] if level['id'] == id)


def marked(contract):
    return [(index, level) for index, level in enumerate(contract['levels']) if level['marker']]


def number(value):
    return type(value) in (int, float) and 0 < value <= 1_000_000


def hue(value):
    return isinstance(value, str) and re.fullmatch('#[0-9a-fA-F]{6}', value) is not None


def malformed(contract):
    """Where the contract lacks what every other check and the renderer read, each with what belongs there."""
    wrong = []

    def need(holds, at, expected):
        if not holds:
            wrong.append((at, expected))
        return holds

    def members(value, at, checks):
        for name, (test, expected) in checks.items():
            need(name in value and test(value[name]), [*at, name], expected)

    text, flag = (says, 'text'), (lambda value: isinstance(value, bool), 'true or false')
    string, color_hex = (lambda value: isinstance(value, str), 'text, which may be empty'), (hue, 'a color as #rrggbb')
    parts = {name: contract.get(name) for name in ('places', 'answers', 'steps', 'limits', 'surfaces', 'phrases')}
    whole = [need(isinstance(value, dict), [name], 'an object') for name, value in parts.items()]
    need(says(contract.get('version')), ['version'], 'text')
    levels = contract.get('levels')
    if not need(isinstance(levels, list) and all(isinstance(level, dict) for level in levels), ['levels'], 'a list of objects') or not all(whole):
        return wrong
    need(sorted(str(level.get('id')) for level in levels) == sorted(LEVELS), ['levels'], 'each of these once: ' + ', '.join(LEVELS))
    for index, level in enumerate(levels):
        at = ['levels', index]
        members(level, at, {'id': (lambda value: value in LEVELS, 'one of: ' + ', '.join(LEVELS)), 'meaning': text, 'place': text,
                            'delivery': (lambda value: value in DELIVERIES, 'one of: ' + ', '.join(DELIVERIES)),
                            'marker': (lambda value: value is None or isinstance(value, dict), 'null or an object')})
        if isinstance(level.get('marker'), dict):
            marker = {'fill': False, **level['marker']}
            members(marker, [*at, 'marker'], {'plain': text, 'word': text, 'shape': (lambda value: True, 'a shape'), 'fill': flag,
                                              'light': color_hex, 'dark': color_hex})
    for name, place in parts['places'].items():
        if need(ID.fullmatch(name) and isinstance(place, dict), ['places', name], 'an object, under a name in lower-case letters, digits and -'):
            members(place, ['places', name], {'title': text, 'live': flag, 'controls': flag, 'empty': string})
    need(set(parts['answers']) == {'choose', 'words', 'act'}, ['answers'], 'exactly choose, words and act')
    for name, answer in parts['answers'].items():
        if need(isinstance(answer, dict), ['answers', name], 'an object'):
            pair = (lambda value: isinstance(value, list) and len(value) == 2 and all(type(end) is int for end in value)
                    and 1 <= value[0] <= value[1], 'the fewest and the most options, from 1')
            members(answer, ['answers', name], {'use': text, 'options': pair if name == 'choose' else (lambda value: value is None, 'null')})
    for owner in ('person', 'agent'):
        if need(isinstance(parts['steps'].get(owner), dict), ['steps', owner], 'an object'):
            members(parts['steps'][owner], ['steps', owner], {'plain': text, 'word': string})
    members(parts['limits'], ['limits'], {name: (number, 'a number above 0, up to a million') for name in (
        'marked_levels', 'now_within_hours', 'now_share_of_asks', 'statement_characters', 'label_characters', 'text_contrast', 'color_difference')})
    members(parts['surfaces'], ['surfaces'], {mode: (lambda value: isinstance(value, list) and len(value) == 2 and all(map(hue, value)),
                                                     'two colors as #rrggbb') for mode in MODES})
    members(parts['phrases'], ['phrases'], {name: (lambda value: isinstance(value, list) and all(says(entry) and entry == entry.lower() for entry in value),
                                                   'a list of lower-case text') for name in ('disclaimers', 'asks_in_prose', 'typed_answers', 'vague_labels')})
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
            looks = [as_seen(mark) if isinstance(mark, str) else mark for mark in (left['marker'][part], right['marker'][part])]
            if looks[0] == looks[1]:
                add('marker-distinct', pointer('levels', index, 'marker', part), right['marker'][part],
                    f"different from {left['id']}", 'Each cue has to separate the levels without the others.')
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
                ratio = contrast(color(level['marker'][mode]), color(surface))
                if ratio < limits['text_contrast']:
                    add('marker-contrast', pointer('levels', index, 'marker', mode), level['marker'][mode],
                        f"contrast of at least {limits['text_contrast']}:1 on {surface}",
                        f"The {level['id']} marker has {ratio:.2f}:1.")
    return findings
