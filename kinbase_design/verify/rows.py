"""Advisory checks for controls that wrap or extend past their row."""
from ..config import CAPTURE_MAX_TEXT, CHECK_PIXEL_TOLERANCE
from ..findings import Finding, pointer
from .first_view import summarize as summarize_views

ADVICE = 'Fit the important choices on one line while preserving usable target sizes.'


def lines(group):
    """Group whole targets by a shared vertical interval, then follow the row's direction."""
    result, bottom = [], None
    for item in sorted(group['items'], key=lambda entry: entry['box'][1]):
        _, top, _, height = item['box']
        if bottom is None or top >= bottom:
            result.append([])
            bottom = top + height
        else:
            # One tall caption must not join two otherwise separate lines.
            bottom = min(bottom, top + height)
        result[-1].append(item)
    for line in result:
        line.sort(key=lambda entry: entry['box'][0], reverse=group.get('from_right', False))
    if group.get('wrap_reverse'):
        result.reverse()
    return result


def describe(item):
    return f'{item["element"]} ({item["label"]})' if item['label'] else item['element']


def identity(item):
    """Keep the selector and box even when the visible caption is very long."""
    label = item['label']
    if len(label) > CAPTURE_MAX_TEXT:
        label = label[:CAPTURE_MAX_TEXT - 1] + '…'
    target = dict(element=item['element'], role=item['role'], box=item['box'], label=label)
    if 'control' in item:
        target['control'] = item['control']
    return target


def measure(group):
    """Compare uncut item boxes with the inner edges, independently of page reflow."""
    items = group['items']
    rows = lines(group)
    if group['layout'] != 'flex' and not any(len(row) > 1 for row in rows):
        return None  # A stack, with no evidence of horizontal layout.
    left, available = group['inner_left'], group['available_width']
    right = left + available
    before = after = 0
    protruding = None
    for row in rows:
        for item in row:
            x, _, width, _ = item['box']
            before = max(before, left - x)
            after = max(after, x + width - right)
            if protruding is None and max(before, after) > CHECK_PIXEL_TOLERANCE:
                protruding = item

    wrapped = rows[1][0] if len(rows) > 1 and group['layout'] != 'grid' else None
    if not wrapped and not protruding:
        return None
    tops = [min(item['box'][1] for item in row) for row in rows]
    height = max(item['box'][1] + item['box'][3] for item in items) - min(tops)
    # The report repeats each measurement in the summary and occurrences.
    # Keep the full list of labels and switch states local to this observation.
    measured = dict(identity(group), count=len(items),
                    on_count=sum(item['state'] == 'on' for item in items), off_count=sum(item['state'] == 'off' for item in items),
                    row_counts=[len(row) for row in rows], row_tops=tops, height=height, inner_left=left,
                    available_width=available, scroll_width=group['scroll_width'], excess=before + after)
    if wrapped:
        measured['first_wrapped'] = identity(wrapped)
    if protruding:
        measured['first_overflowing'] = identity(protruding)
        measured['required_width'] = available + before + after
        overflow = measured['overflow_x'] = group['overflow_x']
        measured['overflow_mode'] = ('clipped' if overflow in {'clip', 'hidden'} else
                                     'scrolling' if overflow in {'auto', 'scroll'} else 'visible')
    return measured


def summarize(findings, summary):
    """Use the completed views and their screenshots, grouping by page, rule and row."""
    findings = summarize_views(findings, summary)
    groups = {}

    def review(rule, threshold, expected, message):
        element = measured['element']
        occurrence = dict(page=page, width=width, screenshot=view['screenshot'], target=element, measured=measured,
                          threshold=threshold, file='report.json', pointer=path, observed=measured)
        key = page, rule, element
        if key not in groups:
            finding = Finding('needs-review', rule, 'report.json', path, measured, expected, message).to_dict()
            finding.update(occurrence, source='site', criterion=rule, exception=None, advice=ADVICE, occurrences=[])
            groups[key] = finding
        groups[key]['occurrences'].append(occurrence)

    for page, views in summary['first_view'].items():
        for view in views.values():
            width = view['viewport']['width']
            for index, measured in enumerate(view.get('control_rows', [])):
                path = pointer('summary', 'first_view', page, width, 'control_rows', index)
                if 'first_wrapped' in measured:
                    counts = measured['row_counts']
                    review('control-wrap', {'lines': 1}, 'review controls that wrap onto multiple lines',
                           f'{describe(measured)} has {measured["count"]} controls on {len(counts)} lines '
                           f'({" then ".join(map(str, counts))}), spanning {measured["height"]:g} px. '
                           f'{describe(measured["first_wrapped"])} starts the second line.')
                if 'first_overflowing' in measured:
                    review('control-overflow', {'pixel_tolerance': CHECK_PIXEL_TOLERANCE},
                           'review controls extending past the inner edge of their group',
                           f'{describe(measured)} needs {measured["required_width"]:g} px with '
                           f'{measured["available_width"]:g} px available '
                           f'({measured["excess"]:g} px excess, {measured["overflow_mode"]}). '
                           f'{describe(measured["first_overflowing"])} is the first control beyond the edge.')
    return findings + list(groups.values())
