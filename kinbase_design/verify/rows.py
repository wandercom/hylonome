"""Advisory checks on the controls sharing a horizontal layout container."""
from ..config import CHECK_PIXEL_TOLERANCE
from ..findings import pointer

ADVICE = 'Fit the most important choices on one line while preserving usable target sizes. Move secondary choices into a menu.'


def control_lines(items):
    """Group overlapping vertical spans, retaining flow order even for wrap-reverse."""
    lines = []
    for index, item in sorted(enumerate(items), key=lambda pair: pair[1]['box'][1]):
        x, top, width, height = item['box']
        if not lines or top >= lines[-1]['bottom']:
            lines.append(dict(top=top, bottom=top + height, left=x, right=x + width, start=index, count=0))
        line = lines[-1]
        line['bottom'] = max(line['bottom'], top + height)
        line['left'] = min(line['left'], x)
        line['right'] = max(line['right'], x + width)
        line['start'] = min(line['start'], index)
        line['count'] += 1
    lines.sort(key=lambda line: line['start'])
    for line in lines:
        first = items[line.pop('start')]
        line['first'] = first['name'] or first['element']
    return lines


def measure(row):
    items = row['items']
    lines = control_lines(items)
    required = sum(item['outer_width'] for item in items) + row['gap'] * (len(items) - 1)
    # Spaces between inline controls take up room even with no declared gap.
    if len(lines) > 1 and required <= row['inner_width']:
        required = max(required, sum(line['right'] - line['left'] for line in lines))
    # scrollWidth rounds to whole pixels and can include overflowing captions.
    # Only the controls' own edges can establish a protrusion.
    left = row['inner_left']
    right = left + row['inner_width']
    excess, first = 0, None
    for item in items:
        x, _, width, _ = item['box']
        required = max(required, width)
        beyond = max(left - x, x + width - right)
        excess = max(excess, beyond)
        if beyond > CHECK_PIXEL_TOLERANCE and first is None:
            first = item['name'] or item['element']
    # An offset can push a control past the sum of widths, margins and gaps.
    if excess:
        required = max(required, row['inner_width'] + excess)
    return dict(row, item_count=len(items), on_count=sum(item['checked'] is True for item in items),
                off_count=sum(item['checked'] is False for item in items), lines=lines, line_count=len(lines),
                required_width=required, excess=excess, first_overflow=first)


def review_rows(view, base, review):
    """Keep all measurements, including rows that fit at this width."""
    if not view.get('rows'):
        return
    view['rows'] = [measure(row) for row in view['rows']]
    for index, row in enumerate(view['rows']):
        path = base + pointer('rows', index)
        name, required, available = row['name'], row['required_width'], row['inner_width']
        if row['can_wrap'] and row['line_count'] > 1 and required > available:
            row['first_wrapped'] = row['lines'][1]['first']
            review('control-wrap', path, row, {'max_lines': 1},
                   'review horizontal controls that wrap for lack of space',
                   f'{name} wraps onto {row["line_count"]} lines. {row["first_wrapped"]} starts the second line '
                   f'({required:g} px needed, {available:g} px available).', ADVICE)
        if row['first_overflow'] is not None:
            mode = row['overflow_x']
            row['overflow'] = 'clipped' if mode in {'hidden', 'clip'} else 'scrolling' if mode in {'auto', 'scroll'} else 'visible'
            review('control-overflow', path, row, {'max_excess_px': CHECK_PIXEL_TOLERANCE},
                   'review controls extending beyond the inner edge of their group',
                   f'{name} overflows at {row["first_overflow"]} ({row["overflow"]}). '
                   f'{required:g} px needed, {available:g} px available, {row["excess"]:g} px excess.', ADVICE)
