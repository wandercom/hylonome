"""Constrained paths and canonical, atomic JSON writes."""
from contextlib import contextmanager, nullcontext
import json
import logging
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
from .config import INGEST_JSON_MAX_BYTES, MAX_JSON_BYTES

ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError(f"Invalid identifier: {value!r}")
    return value


def inside(root, *parts):
    root = Path(root).resolve()
    path = root.joinpath(*parts).resolve()
    if path != root and root not in path.parents:
        raise ValueError("Path escapes configured root")
    return path


def refuse_number(text):
    raise ValueError("Invalid JSON number " + (text if len(text) <= 40 else text[:40] + "..."))


def finite(text):
    """A number that a float can hold: 1e400 would become infinity, which JSON can't carry back out."""
    return value if math.isfinite(value := float(text)) else refuse_number(text)


def whole(text):
    finite(text)  # Python reads a longer one, and the first calculation with it fails.
    return int(text)


class JsonFloat(float):
    """Keep the decimal spelling for exact comparisons while still encoding as a JSON number."""
    def __new__(cls, text):
        value = super().__new__(cls, finite(text))
        value.literal = text
        return value


def parse_json(data, *, keep_float_text=False):
    """JSON that comes from outside, as text or bytes: every number in it can be used and written out again."""
    return json.loads(data, parse_float=JsonFloat if keep_float_text else finite, parse_int=whole, parse_constant=refuse_number)


def read_json(path, max_bytes=MAX_JSON_BYTES, *, keep_float_text=False):
    if path.stat().st_size > max_bytes:
        raise ValueError(f"JSON exceeds size limit: {path.name}")
    return parse_json(path.read_text(encoding="utf-8"), keep_float_text=keep_float_text)


def _remove_after_error(path, error):
    try:
        path.unlink(missing_ok=True)
    except BaseException as cleanup:
        error.add_note(f"Could not remove {path.name}: {cleanup!r}")


def write_json(path, value, max_bytes=MAX_JSON_BYTES, *, created=None):
    data = (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
    if len(data)>max_bytes:raise ValueError(f"JSON exceeds size limit: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".write-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            if created is not None:
                # A signal can interrupt replace after it publishes the file.
                info = os.fstat(fd)
                created[path] = info.st_dev, info.st_ino
        os.replace(name, path)
    except BaseException as error:
        _remove_after_error(Path(name), error)
        raise


def language_path(library, language_id):
    return inside(library, "languages", identifier(language_id), "working.json")


def load_language(library, language_id):
    return read_json(language_path(library, language_id))


def save_language(library, language_id, document, *, reason='', expected_version=None, restored_from=None, provenance_choice='revise-language'):
    """The single mutable language write path used by all authoring operations."""
    import fcntl
    from datetime import datetime, timezone
    from .language.versions import archive, digest
    if document.get('id') != identifier(language_id):raise ValueError('Language id must match its directory')
    path=language_path(library,language_id);path.parent.mkdir(parents=True,exist_ok=True)
    with path.with_name('working.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        recovery = path.with_name(".working-recovery")
        if _file_identity(recovery) is not None:
            raise OSError(f"Recover the interrupted language save at {recovery} before saving again")
        previous=read_json(path) if path.exists() else None
        before=digest(previous) if previous is not None else None
        if expected_version is not None and expected_version!=before:
            raise ValueError('Language changed since this edit began; reload the current language')
        after=digest(document)
        if previous is not None:archive(library,language_id,previous)
        archive(library,language_id,document)
        changed=before!=after
        history_path=path.with_name('revisions.json')
        history=read_json(history_path) if history_path.exists() else []
        entry=None
        if changed:
            entry={'sequence':len(history)+1,'before':before,'after':after,'reason':reason,
                   'created':datetime.now(timezone.utc).isoformat()}
            if restored_from is not None:entry['restored_from']=restored_from
            # Validate serialization/bounds before replacing the current file.
            encoded=json.dumps([*history,entry],ensure_ascii=False,indent=2,allow_nan=False)+'\n'
            if len(encoded.encode())>MAX_JSON_BYTES:raise ValueError('Language revision history exceeds JSON limit')
        backup = _revision_backup(recovery, path, history_path) if entry else nullcontext()
        with backup as created:
            if changed and before is not None:
                prior_provenance = inside(path.parent, 'provenance', before + '.json')
                next_provenance = inside(path.parent, 'provenance', after + '.json')
                # Returning to an already recorded version never rewrites its provenance.
                if not next_provenance.exists():
                    from .ingest.documents import read_document
                    from .ingest.provenance import revised_shared
                    prior = read_document(prior_provenance) if prior_provenance.is_file() else {}
                    provenance = revised_shared(previous, document, prior,
                                                'restore' if restored_from else provenance_choice)
                    write_json(next_provenance, provenance, max_bytes=INGEST_JSON_MAX_BYTES, created=created)
            save_working(path, language_id, document)
            if entry:
                write_json(history_path, [*history, entry])
    return {'language':language_id,'changed':changed,'previous':before,'version':after,
            'ref':language_id+'@'+after,'revision':entry['sequence'] if entry else None}


def _file_identity(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    return info.st_dev, info.st_ino


def _restore_originals(recovery, originals, created, error):
    recovered = True
    for target in (*originals, *created):
        identity = originals.get(target)
        try:
            current = _file_identity(target)
            if current == identity:
                continue
            # A draft can publish its own evidence outside the language lock.
            if target in created and current != created[target]:
                continue
            if identity is None:
                target.unlink(missing_ok=True)
            else:
                os.replace(recovery / target.name, target)
        except BaseException as rollback:
            recovered = False
            if identity is None:
                error.add_note(f"Could not remove newly created {target}: {rollback!r}")
            else:
                error.add_note(f"Could not restore {target.name} from {recovery / target.name}: {rollback!r}")
    return recovered


def _discard_backup(recovery, backups, identity):
    if identity is None:
        return
    # Clear the guard before recursive cleanup. An interrupt can arrive on
    # either side of a rename, so remove only the directory we created.
    try:
        if _file_identity(recovery) == identity:
            recovery.rename(backups)
    except OSError:
        pass  # If the rename failed, remove the directory in place below.
    finally:
        for directory in (backups, recovery):
            if _file_identity(directory) == identity:
                shutil.rmtree(directory, ignore_errors=directory == backups)
                break


@contextmanager
def _revision_backup(recovery, *targets):
    # Keep originals ready to rename back, even if the disk fills up.
    originals = {target: _file_identity(target) for target in targets}
    created = {}
    backups = Path(tempfile.mkdtemp(dir=recovery.parent, prefix=".save-"))
    backup_identity = None
    ready = False
    try:
        backup_identity = _file_identity(backups)
        for target, identity in originals.items():
            if identity is None:
                continue
            backup = backups / target.name
            try:
                os.link(target, backup, follow_symlinks=False)
            except (OSError, NotImplementedError):
                shutil.copy2(target, backup, follow_symlinks=False)
        # Reserve the recovery path before publishing anything. Even if the
        # filesystem becomes read-only, a failed rollback leaves the guard set.
        backups.rename(recovery)
        ready = True
        yield created
    except BaseException as error:
        if not ready or _restore_originals(recovery, originals, created, error):
            try:
                _discard_backup(recovery, backups, backup_identity)
            except BaseException as cleanup:
                error.add_note(f"Could not discard recovery files: {cleanup!r}")
        else:
            message = f"Language saves blocked pending recovery at {recovery}"
            error.add_note(message)
            logging.getLogger(__name__).error(message)
        raise
    else:
        _discard_backup(recovery, backups, backup_identity)


def save_working(path, language_id, document):
    """Canonical working-copy writer for both private drafts and shared languages."""
    if document.get("id") != identifier(language_id):
        raise ValueError("Language id must match its directory")
    write_json(path, document)
