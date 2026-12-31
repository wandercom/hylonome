"""Shared validation/rendered-check result shape."""
from dataclasses import asdict, dataclass
from typing import Literal


@dataclass(frozen=True)
class Finding:
    type: Literal["violation", "missing", "needs-review", "coverage"]
    rule: str
    file: str
    pointer: str
    observed: object
    expected: str
    message: str

    def to_dict(self):
        return asdict(self)


def report(language, findings):
    return {"language": language,
            "accepted": not any(f["type"] in {"missing", "violation"} and not f.get("exception") for f in findings),
            "needs_review": sum(f["type"] == "needs-review" for f in findings),
            "findings": findings}


def pointer(*parts):
    return "".join("/" + str(p).replace("~", "~0").replace("/", "~1") for p in parts)


def array_index(value, key):
    """Return an existing RFC 6901 array index, or None for a noncanonical or missing step."""
    if not isinstance(value, list):
        return None
    size = len(value)
    # Bound integer conversion even for pointers with thousands of digits.
    if len(key) > len(str(size)) or not key.isdecimal():
        return None
    index = int(key)
    return index if str(index) == key and index < size else None


def location(document, requested_pointer):
    """Return the existing value addressed by a pointer, or its nearest ancestor.

    Missing fields are reported at their owning object. Derive observed from the
    source document so diagnostic summaries can never stand in for source values.
    """
    value = document
    walked = []
    for encoded in requested_pointer.split('/')[1:]:
        key = encoded.replace('~1', '/').replace('~0', '~')
        if isinstance(value, dict) and key in value:
            value = value[key]
        elif (index := array_index(value, key)) is not None:
            value = value[index]
        else:
            break
        walked.append(key)
    return pointer(*walked), value
