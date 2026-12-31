"""Deterministic name heuristics that propose meanings; the Vocabulary disposes.

Every result is a candidate. Nothing here certifies a mapping, and every proposed
meaning is grounded against the Vocabulary enums and the closed property set.
"""
import re
from ..language.properties import TOKEN_PROPERTIES, SPACE_PROPERTIES

# Words are evidence about a foreign naming scheme, never Vocabulary ids.
COLOR_FAMILIES = (
    ('color', {'text', 'fg', 'foreground', 'content', 'ink', 'icon'}),
    ('surface', {'bg', 'background', 'surface', 'canvas', 'page', 'paper', 'backdrop'}),
    ('background-color', {'fill', 'container'}),
    ('border-color', {'stroke', 'border', 'outline', 'divider', 'separator', 'ring', 'line'}),
)
CONTROL_WORDS = {'control', 'input', 'field'}
ACTION_WORDS = {'button', 'btn', 'cta'}
EMPHASIS_WORDS = {
    'neutral': {'default', 'base', 'neutral', 'strong', 'body', 'main', 'normal'},
    'primary': {'brand', 'accent', 'link', 'interactive', 'info', 'action'},
    'attention': {'danger', 'error', 'critical', 'destructive', 'warning', 'alert', 'attention', 'negative', 'caution'},
    'muted': {'muted', 'subtle', 'weak', 'dim', 'placeholder', 'disabled', 'faint', 'soft'},
}
ORDINALS = ('primary', 'secondary', 'tertiary', 'quaternary', 'quinary')
# A hue or an absolute colour says what a token looks like, not what it is for.
HUES = {'red', 'orange', 'amber', 'yellow', 'lime', 'green', 'teal', 'cyan', 'blue', 'indigo', 'violet',
        'purple', 'pink', 'rose', 'white', 'black'}
SUB_PROPERTIES = ('line-height', 'letter-spacing', 'font-weight')
STATE_WORDS = {
    'hover': {'hover', 'hovered'}, 'active': {'active', 'pressed', 'press'},
    'focus-visible': {'focus', 'focused'}, 'disabled': {'disabled'},
    'selected': {'selected', 'checked', 'current'}, 'error': {'invalid'},
}
ROLE_WORDS = {
    'title': {'title', 'heading', 'display', 'h1', 'hero'},
    'subtitle': {'subtitle', 'subheading', 'h2', 'h3'},
    'body': {'body', 'paragraph'},
    'subtext': {'subtext'},
    'label': {'label'},
    'caption': {'caption'},
}
TYPE_PROPERTY_WORDS = {
    'font-size': {'text', 'font', 'type', 'size'},
    'font-family': {'text', 'font', 'type', 'family'},
}
DIMENSION_FAMILIES = (
    ('breakpoint', {'breakpoint', 'screen'}),
    ('border-radius', {'radius', 'radii', 'rounded', 'corner'}),
    ('space', {'space', 'spacing', 'gap', 'padding', 'margin', 'inset'}),
    ('letter-spacing', {'tracking', 'letter'}),
    ('line-height', {'leading'}),
    ('font-size', TYPE_PROPERTY_WORDS['font-size'] | set(ROLE_WORDS) | {'heading', 'display'}),
)
# Families with no Vocabulary role or closed-set property. Each is a recorded gap,
# and widening the Vocabulary for one is a Vocabulary version decision.
PRESSURE = {
    'shadow': 'elevation', 'elevation': 'elevation', 'overlay': 'overlay', 'scrim': 'overlay',
    'inverse': 'inverse pairing', 'inverted': 'inverse pairing', 'on': 'on-surface pairing',
    'contrast': 'inverse pairing', 'chart': 'data visualisation', 'graph': 'data visualisation',
    'node': 'workflow or node', 'workflow': 'workflow or node', 'syntax': 'code syntax',
    'success': 'a success status', 'positive': 'a success status',
}
NAMESPACES = {'css', 'color', 'colors', 'colour', 'palette', 'semantic', 'theme', 'token', 'tokens', 'kd'}


def properties_by_type():
    """Meaning properties per token type, derived from the closed property grammar."""
    result = {}
    for name, kinds in TOKEN_PROPERTIES.items():
        for kind in kinds:
            result.setdefault(kind, set()).add('space' if name in SPACE_PROPERTIES else name)
    result['dimension'].add('breakpoint')
    result.pop('gradient', None)
    return result


PROPERTIES = properties_by_type()
MEMBERS = ('property', 'emphasis', 'role', 'state')


def segments(path):
    words = []
    for part in re.split(r'[.\-_]+', path):
        words.extend(w.lower() for w in re.findall(r'[A-Za-z][a-z]*|\d+', part))
    while len(words) > 1 and words[0] in NAMESPACES:
        words.pop(0)
    return words


def ground(meaning, token_type, vocabulary):
    """Return a reason when a meaning leaves the Vocabulary enums, else None."""
    if not isinstance(meaning, dict) or set(meaning) - set(MEMBERS) or 'property' not in meaning:
        return 'A meaning needs a property and may name an emphasis, role and state'
    if any(not isinstance(value, str) for value in meaning.values()):
        return 'Meaning members must be Vocabulary ids'
    if meaning['property'] not in PROPERTIES.get(token_type, ()):
        return f'{meaning["property"]} is not a closed-set property for a {token_type} token'
    for member, allowed in (('emphasis', vocabulary['emphasis']), ('role', vocabulary['roles']), ('state', vocabulary['states'])):
        if member in meaning and meaning[member] not in allowed:
            return f'{meaning[member]} is not a Vocabulary {member}'
    return None


def first(words, table):
    for word in words:
        for name, known in (table.items() if isinstance(table, dict) else table):
            if word in known:
                return name, word
    return None, None


def pressure(path):
    """A gap when the name asks for meaning the Vocabulary does not have."""
    words = segments(path)
    for word in words:
        if word in PRESSURE:
            return {'reason': 'vocabulary', 'message':
                    f'No Vocabulary role or closed-set property expresses {PRESSURE[word]} ("{word}")'}
    return None


def hue(words):
    for word in words:
        if word in HUES:
            return {'reason': 'vocabulary', 'message':
                    f'A hue-named token ("{word}") states an appearance; the Vocabulary has no emphasis for it'}
    return None


def propose(path, token_type, siblings=()):
    """Propose one meaning or one gap for a token. Pure; siblings are other paths."""
    words = segments(path)
    gap = pressure(path)
    if gap:
        return None, gap
    if token_type not in PROPERTIES:
        return None, {'reason': 'vocabulary', 'message': f'{token_type} tokens have no role treatment in the closed property set'}
    basis, flags, meaning = [], [], {}
    # "--name--line-height": the suffix after a double hyphen names the property itself.
    suffix = path.rpartition('--')[2] if '--' in path.split('.')[-1].lstrip('-') else None
    if suffix in SUB_PROPERTIES:
        if suffix not in PROPERTIES[token_type]:
            return None, {'reason': 'unmapped', 'message': f'{suffix} cannot hold a {token_type} value in the closed property set'}
        role, word = first(segments(path.rpartition('--')[0]), ROLE_WORDS)
        meaning = {'property': suffix, **({'role': role} if role else {})}
        return {'meaning': meaning, 'basis': [suffix] + ([word] if word else []), 'flags': []}, None
    if token_type == 'color' and hue(words):
        return None, hue(words)
    if token_type == 'color' and any(word.isdigit() for word in words):
        # "neutral.900" is a step on a ramp. Roles alias it; it is not itself a role.
        return None, {'reason': 'unmapped', 'message': 'A numbered palette step is a primitive value, not a role'}
    state, word = first(words, STATE_WORDS)
    if state:
        meaning['state'] = state
        basis.append(word)
    if token_type == 'color':
        control = next((w for w in words if w in CONTROL_WORDS | ACTION_WORDS), None)
        family, word = first(words, COLOR_FAMILIES)
        if control:
            # A control's or a button's own fill is a box property; its page surface is not.
            meaning.update(role='action' if control in ACTION_WORDS else 'control',
                           property='background-color' if family in {None, 'surface'} else family)
            basis.extend(w for w in (control, word) if w)
        elif family:
            meaning['property'] = family
            basis.append(word)
        emphasis, word = first([w for w in words if w != 'disabled' or not state], EMPHASIS_WORDS)
        ordinal = next((w for w in words if w in ORDINALS), None)
        if emphasis:
            basis.append(word)
        elif ordinal:
            # "primary" beside "secondary" is a rank, not the brand emphasis.
            ranked = any(set(segments(other)) & set(ORDINALS[1:]) for other in siblings)
            # A primary button or control is the primary action, whatever ranks beside it.
            if ordinal == 'primary' and (not ranked or control):
                emphasis = 'primary'
            else:
                emphasis = 'neutral' if ordinal == 'primary' else 'muted'
                flags.append('ordinal-scale')
            basis.append(ordinal)
        if 'property' not in meaning:
            if not emphasis:
                return None, {'reason': 'unmapped', 'message': 'The token name carries no role signal'}
            meaning['property'] = 'color'
            flags.append('no-family')
        if emphasis:
            meaning['emphasis'] = emphasis
        elif meaning['property'] == 'color':
            meaning['emphasis'] = 'neutral'
            flags.append('default-emphasis')
    elif token_type in {'dimension', 'number'}:
        family, word = first(words, DIMENSION_FAMILIES)
        # "lineHeight.display" and "letterSpacing.tight" name their property in two words.
        for prop in ('line-height', 'letter-spacing'):
            if set(prop.split('-')) <= set(words):
                family, word = prop, prop
        if family == 'border-radius' or family is None and {'border', 'stroke'} & set(words) and 'width' in words:
            family = family or 'border-width'
        if family is None or family not in PROPERTIES[token_type]:
            return None, {'reason': 'unmapped', 'message': 'The token name carries no role signal'}
        meaning['property'] = family
        basis.append(word or 'width')
    else:
        meaning['property'] = 'font-family' if token_type == 'fontFamily' else 'font-weight'
        basis.append(token_type)
    if meaning['property'] in {'font-size', 'font-family', 'font-weight', 'line-height', 'letter-spacing'}:
        role, word = first(words, ROLE_WORDS)
        if role:
            meaning['role'] = role
            basis.append(word)
        elif meaning['property'] == 'font-size':
            flags.append('scale-step-without-role')
    unread = []
    property_words = TYPE_PROPERTY_WORDS.get(meaning['property'])
    if token_type == 'color' or property_words:
        known = set(basis)
        if property_words:
            # Count both words in "text-size" or "font-family" and aliases of the matched role and state.
            known.update(property_words, ROLE_WORDS.get(meaning.get('role'), ()))
            if state:
                known.update(STATE_WORDS[state], state.split('-'))
        unread = [word for word in words if word not in known and not word.isdigit()]
    if unread:
        # A qualifier the heuristic did not understand ("sidebar", "tooltip") is a doubt.
        flags.append('unread-words')
    return {'meaning': meaning, 'basis': basis, 'flags': flags, **({'unread': unread} if unread else {})}, None
