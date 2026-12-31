"""Stable review identities and lossless grouping of rendered observations."""
import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from .math import effective_background


# Quoted data URLs are one unit even when their payload contains CSS
# whitespace. Escaped characters remain part of the quote; the remaining
# alternative scans ordinary delimiter-separated URL/path runs.
_RESOURCE_RUN = re.compile(
    r"""(?:"data:(?:\\[\s\S]|[^"\\])*+"|'data:(?:\\[\s\S]|[^'\\])*+'|[^\s"'()]+)""",
    re.IGNORECASE,
)


def _resource_run(token: str) -> str:
    """Normalize one URL/path token without retrying at each character."""
    if token[0] in "\"'" or token.lower().startswith("data:"):
        return token
    # Determine the outer path before looking for resource markers.
    # Query and fragment text can itself contain a URL or path.
    end = len(token)
    for delimiter in ("?", "#"):
        index = token.find(delimiter)
        if index >= 0:
            end = min(end, index)
    path, suffix = token[:end], token[end:]
    if path.startswith("file://"):
        # The authority is not a filesystem directory. Search only after
        # its first path separator (also handles an empty local authority).
        path_start = path.find("/", len("file://"))
        if path_start >= 0:
            _, separator, name = path[path_start:].rpartition("/assets/")
            if separator:
                return "assets/" + name + suffix
        return token
    # A worker preview URL may be HTTP or a bare path. Each search is
    # bounded by the token length; input without a preview path is unchanged.
    _, separator, name = path.partition("/preview/assets/")
    if separator:
        return "assets/" + name + suffix
    return token


def resource(value):
    """Keep preview asset names, never a worker's temporary absolute URL."""
    if not isinstance(value, str):
        return value
    # Direct image URLs can contain literal whitespace in their data payload.
    # CSS url(...) wrappers still pass through the separate layer scanner.
    if value[:5].lower() == "data:":
        return value
    # Scan each quoted data URL or delimiter-separated run once. Unlike an unanchored
    # wildcard search, no-match image data cannot trigger repeated rescans.
    return _RESOURCE_RUN.sub(lambda match: _resource_run(match.group()), value)


def observation_context(node):
    if node.get('image'):
        return {'asset': node.get('asset') or resource(node.get('imageURL'))}
    layers = [{**layer, 'image': resource(layer.get('image', 'none'))}
              for layer in node.get('backgrounds', [])]
    background = effective_background(layers)
    if background is not None:
        return {'surface': background}
    # Transparent ancestors add no visual distinction to an unresolved surface.
    layers = [layer for layer in layers if layer.get('image', 'none') != 'none'
              or layer.get('uncertain') or layer.get('color') not in ('transparent', 'rgba(0, 0, 0, 0)')]
    return {'surface': layers, 'over_image': node.get('overImage', False)}


_group_by_scope = ContextVar('group_by_scope', default=False)


@contextmanager
def site_grouping():
    """Keep inventory exception scopes distinct during site inspection."""
    token = _group_by_scope.set(True)
    try:
        yield
    finally:
        _group_by_scope.reset(token)


def group_rendered(findings):
    """One review item per semantic issue, retaining locations and varied evidence.

    Evidence entries may omit observed when their file and pointer match the
    group's and the exact JSON value is identical. In that case readers use
    the group's observed value. Explicit null or different values/references
    remain explicit.
    """
    groups = {}
    evidence_keys = {}
    by_scope = _group_by_scope.get()
    for original in findings:
        finding = deepcopy(original)
        context = finding.pop('_context', None)
        exception = finding.get('exception')
        identity = [finding['type'], finding['rule'], finding.get('target'), context, exception]
        if by_scope and finding['type'] in {'violation', 'missing'} and not exception:
            # verify.excepted checks only the first finding in each group.
            measured = finding.get('measured')
            value = measured.get('value') if isinstance(measured, dict) else None
            identity.extend((finding['page'], value))
        key = json.dumps(identity, sort_keys=True)
        occurrence = {field: finding[field] for field in ('page', 'width', 'screenshot')}
        evidence = {field: value for field, value in finding.items()
                    if field not in {'page', 'width', 'screenshot', 'occurrences'}}
        if finding['rule']=='word-break':
            evidence.update(occurrence)
        if key not in groups:
            finding['occurrences'] = []
            finding['evidence'] = []
            groups[key] = finding
            evidence_keys[key] = set()
        group = groups[key]
        # Reuse the group's observation only for the same source and exact
        # JSON value (Python equality would also equate True and 1).
        if ('observed' in evidence and 'observed' in group
                and evidence.get('file') == group.get('file')
                and evidence.get('pointer') == group.get('pointer')
                and json.dumps(evidence['observed'], sort_keys=True)
                == json.dumps(group['observed'], sort_keys=True)):
            del evidence['observed']
        if occurrence not in group['occurrences']:
            group['occurrences'].append(occurrence)
        # Compare serialized JSON rather than Python's bool/int equality.
        # Keep the first occurrence and preserve insertion order in the list.
        evidence_key = json.dumps(evidence, sort_keys=True)
        if evidence_key not in evidence_keys[key]:
            evidence_keys[key].add(evidence_key)
            group['evidence'].append(evidence)
    for group in groups.values():
        if len(group['evidence']) == 1:
            del group['evidence']
    return list(groups.values())


def screenshots(finding):
    return {item['screenshot'] for item in [finding, *finding.get('occurrences', [])]
            if item.get('screenshot')}
