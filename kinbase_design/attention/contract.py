"""Load an attention contract and check that its markers can be told apart."""
from itertools import combinations
from ..checks.math import color, contrast
from ..findings import Finding, pointer
from ..ingest.quantize import delta_e
from ..storage import identifier, inside, read_json

SCHEMA = 'kinbase-attention-contract/1'
MODES = ('light', 'dark')
ASKING = ('now', 'can-wait')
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
    if contract.get('schema') != SCHEMA:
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


def validate(contract):
    """Pure checks of the contract itself; the same rules hold for any later version."""
    file, limits, levels = 'attention.json', contract['limits'], marked(contract)
    findings = []

    def add(rule, at, observed, expected, message):
        findings.append(Finding('violation', rule, file, at, observed, expected, message).to_dict())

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
            if left['marker'][part] == right['marker'][part]:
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
