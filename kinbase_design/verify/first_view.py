"""Advisory layout checks on the initial viewport of a site's own pages."""
from ..findings import Finding, pointer
from .rows import review_rows

EMPTY_SPACE = {'band_percent': 40, 'viewport_percent': 10}
LATE_CONTENT = {'viewport_percent': 50}


def widest_gap(left, right, spans):
    """Walk the union of the occupied spans, including both edges of the band."""
    cursor, start, width = left, left, 0
    for begin, end in sorted(spans):
        if begin - cursor > width:
            start, width = cursor, begin - cursor
        cursor = max(cursor, end)
    return (cursor, right - cursor) if right - cursor > width else (start, width)


def summarize(findings, summary):
    """Keep each width's facts in the report and group reviews by page, rule and element."""
    other = [item for item in findings if '_first_view' not in item]
    # Structure is collected before the screenshot. A failed render may have
    # returned geometry without completing the evidence for that width.
    failed = {(item['page'], item['width']) for finding in other if finding['rule'] == 'render'
              for item in finding.get('occurrences', [finding])}
    groups = {}
    views = summary['first_view'] = {}

    def review(rule, path, measured, threshold, expected, message, advice):
        element = measured['element']
        occurrence = dict(page=page, width=width, screenshot=view['screenshot'], target=element, measured=measured,
                          threshold=threshold, file='report.json', pointer=path, observed=measured)
        key = page, rule, element
        if key not in groups:
            finding = Finding('needs-review', rule, 'report.json', path, measured, expected, message).to_dict()
            finding.update(occurrence, source='site', criterion=rule, exception=None, advice=advice, occurrences=[])
            groups[key] = finding
        groups[key]['occurrences'].append(occurrence)

    for record in findings:
        if '_first_view' not in record:
            continue
        page, raw = record['page'], record['_first_view']
        width, height = raw['viewport']['width'], raw['viewport']['height']
        if (page, width) in failed:
            continue
        view = dict(raw, bands=[band.copy() for band in raw['bands']], screenshot=f'{page}@{width}.png')
        views.setdefault(page, {})[str(width)] = view
        base = pointer('summary', 'first_view', page, width)
        for index, band in enumerate(view['bands']):
            if 'spans' not in band:
                continue
            left, top, right, bottom = band.pop('bounds')
            x, gap = widest_gap(left, right, band.pop('spans'))
            band_percent = 100 * gap / band['box'][2]
            viewport_percent = 100 * gap * (bottom - top) / (width * height)
            band.update(gap_left=x, gap_top=top, gap_width=gap, gap_height=bottom - top, band_percent=round(band_percent, 1),
                        viewport_percent=round(viewport_percent, 1))
            if band_percent >= EMPTY_SPACE['band_percent'] and viewport_percent >= EMPTY_SPACE['viewport_percent']:
                review('empty-space', base + pointer('bands', index), band, EMPTY_SPACE,
                       'review gaps spanning at least 40% of the band width and covering at least 10% of the first screen',
                       f'{band["element"]} has a {gap:g} × {bottom - top:g} px clear gap '
                       f'({band["band_percent"]:g}% of its width, {band["viewport_percent"]:g}% of the first screen).',
                       'Move the tools beside the title.')
        content = view['content']
        if content:
            top = content['box'][1]
            percent = 100 * top / height
            content = view['content'] = dict(content, top=top, viewport_percent=round(percent, 1))
            if percent >= LATE_CONTENT['viewport_percent']:
                review('late-content', base + pointer('content'), content, LATE_CONTENT,
                       'review content starting halfway down the screen or later',
                       f'{content["element"]} starts {top:g} px from the top ({content["viewport_percent"]:g}% of the viewport height).',
                       'Shorten the bands above the first content block.')
        review_rows(view, base, review)
    return other + list(groups.values())
