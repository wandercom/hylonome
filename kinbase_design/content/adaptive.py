"""One semantic page, two local design languages, one explicit breakpoint."""
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from . import bundle_destination, page_files
from ..storage import inside, write_json


def render_adaptive(library, compact, wide, wide_from, content, out):
    if type(wide_from) is not int or not 320 <= wide_from <= 2560:
        raise ValueError('Wide breakpoint must be an integer from 320 to 2560 CSS pixels')
    if compact == wide:
        raise ValueError('Choose two distinct design languages')
    root = bundle_destination(out, library, content)
    # This export does not replace existing content bundles or user files.
    if root.exists() and any(root.iterdir()):
        raise ValueError('Adaptive bundle output must be empty')
    reports = {}
    maps = {}
    for slot, language in (('compact', compact), ('wide', wide)):
        reports[slot], maps[slot] = page_files(library, language, content)
    result = {'out': str(root), 'wide_from': wide_from, 'languages': reports,
              'validated': False, 'rendered_check': 'unchecked'}
    if not all(report['validated'] for report in reports.values()):
        return result
    if reports['compact']['vocabulary'] != reports['wide']['vocabulary']:
        raise ValueError('Adaptive languages must use the same content vocabulary')

    # The content renderer already owns markup and resource approval. Only
    # the styles and their language assets may differ between the bundles.
    def shared(files):
        return {name: data for name, data in files.items()
                if name not in {'language.css', 'ATTRIBUTION.txt'} and not name.startswith('assets/')}

    files = shared(maps['compact'])
    if files != shared(maps['wide']):
        raise ValueError('Adaptive languages must render byte-identical content and hooks')
    for slot, assets in maps.items():
        for name, data in assets.items():
            if name in {'language.css', 'ATTRIBUTION.txt'} or name.startswith('assets/'):
                files[f'{slot}/{name}'] = data
    # Range media features are complementary even at fractional CSS-pixel widths.
    # Imported styles retain their own relative asset base.
    files['language.css'] = (
        f'@import url("compact/language.css") (width < {wide_from}px);\n'
        f'@import url("wide/language.css") (width >= {wide_from}px);\n'
    ).encode()
    files['ATTRIBUTION.txt'] = (
        'Compact language: compact/ATTRIBUTION.txt\n'
        'Wide language: wide/ATTRIBUTION.txt\n'
    ).encode()
    manifest = {
        'schema': 'kinbase-adaptive-bundle/1', 'wide_from': wide_from,
        'languages': {slot: {'id': report['language'], 'version': report['version'],
                             'rendered_check': report['rendered_check']}
                      for slot, report in reports.items()},
        'vocabulary': reports['compact']['vocabulary'],
        'files': {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())},
        'rendered_check': 'unchecked',
    }
    root.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.adaptive-', dir=root.parent) as temporary:
        staging = Path(temporary) / 'bundle'
        staging.mkdir()
        for name, data in sorted(files.items()):
            path = inside(staging, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        write_json(staging / 'adaptive.json', manifest)
        os.replace(staging, root)
    return {**result, 'validated': True, 'files': sorted(files) + ['adaptive.json']}
