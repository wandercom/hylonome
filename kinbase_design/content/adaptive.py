"""One semantic page, explicit local design-language width bands."""
import hashlib
import os
import stat
from pathlib import Path
from tempfile import TemporaryDirectory

from . import bundle_destination, page_files
from ..storage import inside, write_json, load_language
from ..language.versions import archive
from ..builder import builder_label


def render_adaptive(library, compact, wide, wide_from, content, out):
    if type(wide_from) is not int or not 320 <= wide_from <= 2560:
        raise ValueError('Wide breakpoint must be an integer from 320 to 2560 CSS pixels')
    if compact == wide:
        raise ValueError('Choose two distinct design languages')
    return _render_bands(library, [('compact', 0, compact), ('wide', wide_from, wide)], content, out)


def render_adaptive_bands(library, bands, content, out):
    parsed = []
    for index, band in enumerate(bands):
        width, sep, language = band.partition(':')
        if not sep or not width.isascii() or not width.isdigit() or len(width) > 4:
            raise ValueError('Each band must be MIN:LANGUAGE, e.g. 768:lantern')
        parsed.append((f'band-{index}', int(width), language))
    if not 2 <= len(parsed) <= 8 or parsed[0][1] != 0 or any(
        not 320 <= right[1] <= 2560 or left[1] >= right[1]
        for left, right in zip(parsed, parsed[1:])
    ):
        raise ValueError('Choose 2 to 8 bands starting at 0, then strictly increasing widths from 320 to 2560')
    return _render_bands(library, parsed, content, out)


def _render_bands(library, bands, content, out):
    if len({language for _, _, language in bands}) != len(bands):
        raise ValueError('Choose distinct design languages')
    root = bundle_destination(out, library, content)
    # This export does not replace existing content bundles or user files.
    if root.exists() and any(root.iterdir()):
        raise ValueError('Adaptive bundle output must be empty')
    existing = root.stat() if root.exists() else None
    if existing and stat.S_IMODE(existing.st_mode) != 0o700:
        raise ValueError("Existing adaptive output must be a private 0700 directory; choose a new path")
    reports = {}
    maps = {}
    documents = {}
    for slot, _, language in bands:
        documents[slot] = load_language(library, language)
        reports[slot], maps[slot] = page_files(library, language, content, document=documents[slot])
    result = {'out': str(root), 'bands': [{'slot':slot,'min':width,'language':language} for slot,width,language in bands],
              'languages': reports,
              'validated': False, 'rendered_check': 'unchecked'}
    if [slot for slot,_,_ in bands] == ['compact', 'wide']:
        result['wide_from'] = bands[1][1]
    if not all(report['validated'] for report in reports.values()):
        return result
    if len({report['vocabulary'] for report in reports.values()}) != 1:
        raise ValueError('Adaptive languages must use the same content vocabulary')

    # The content renderer already owns markup and resource approval. Only
    # the styles and their language assets may differ between the bundles.
    def shared(files):
        return {name: data for name, data in files.items()
                if name not in {'language.css', 'ATTRIBUTION.txt'} and not name.startswith('assets/')}

    first = bands[0][0]
    files = shared(maps[first])
    if any(files != shared(mapping) for mapping in maps.values()):
        raise ValueError('Adaptive languages must render byte-identical content and hooks')
    for slot, assets in maps.items():
        for name, data in assets.items():
            if name in {'language.css', 'ATTRIBUTION.txt'} or name.startswith('assets/'):
                files[f'{slot}/{name}'] = data
    # Range media features are complementary even at fractional CSS-pixel widths.
    # Imported styles retain their own relative asset base.
    builder = reports[first]['builder']
    label = builder_label(builder)
    rules = []
    for index, (slot, low, language) in enumerate(bands):
        high = bands[index + 1][1] if index + 1 < len(bands) else None
        condition = f'(width >= {low}px)' if high is None else (
            f'(width < {high}px)' if low == 0 else f'({low}px <= width < {high}px)')
        rules.append(f'@import url("{slot}/language.css") {condition};')
    files['language.css'] = ('/* ' + label + ' */\n' + '\n'.join(rules) + '\n').encode()
    files['ATTRIBUTION.txt'] = (label + '\n\n' + '\n'.join(
        f'{language}: {slot}/ATTRIBUTION.txt' for slot, _, language in bands) + '\n').encode()
    for slot, _, language in bands:
        archive(library, language, documents[slot])
    manifest = {
        'schema': 'kinbase-adaptive-bundle/1', 'bands': result['bands'], 'builder': builder,
        'languages': {slot: {'id': report['language'], 'version': report['version'],
                             'rendered_check': report['rendered_check']}
                      for slot, report in reports.items()},
        'vocabulary': reports[first]['vocabulary'],
        'files': {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())},
        'rendered_check': 'unchecked',
    }
    if 'wide_from' in result:
        manifest['wide_from'] = result['wide_from']
    root.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.adaptive-', dir=root.parent) as temporary:
        staging = Path(temporary) / 'bundle'
        staging.mkdir()
        for name, data in sorted(files.items()):
            path = inside(staging, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        write_json(staging / 'adaptive.json', manifest)
        # Do not substitute another owner or group when replacing an empty directory.
        staging.chmod(0o700)
        staged = staging.stat()
        if existing and (staged.st_uid, staged.st_gid) != (existing.st_uid, existing.st_gid):
            raise ValueError("Existing adaptive output ownership cannot be preserved; choose a new path")
        if root.exists():
            now = root.stat()
            if existing is None or (existing.st_dev, existing.st_ino, existing.st_mode, existing.st_uid, existing.st_gid) != (now.st_dev, now.st_ino, now.st_mode, now.st_uid, now.st_gid):
                raise ValueError('Adaptive bundle destination changed during export')
        elif existing is not None:
            raise ValueError('Adaptive bundle destination changed during export')
        os.replace(staging, root)
    return {**result, 'validated': True, 'files': sorted(files) + ['adaptive.json']}
