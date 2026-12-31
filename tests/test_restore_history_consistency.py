"""A restore and its history entry must survive or fail together."""

from contextlib import contextmanager
import copy
import fcntl
import json
import os
from pathlib import Path
import random
import shutil
import subprocess

import pytest

from kinbase_design.language.revisions import history, restore, revise
from tests.support import FIXTURES
from tests.test_attention import contents
from tests.test_versions_assets import expected_hash

INK = "/style/color/ink/$value"


def ink_version(language, color):
    expected = copy.deepcopy(language)
    expected["style"]["color"]["ink"]["$value"] = color
    return expected_hash(expected)


def assert_history(library, versions):
    report = history(library.library, "tidal")
    entries = json.loads(library.path().with_name("revisions.json").read_text())
    assert report["revisions"] == entries
    assert entries[-1]["after"] == versions[-1]
    assert expected_hash(library.read()) == report["current"] == versions[-1]
    assert [entry["sequence"] for entry in entries] == list(range(1, len(versions)))
    assert [(entry["before"], entry["after"]) for entry in entries] == list(zip(versions, versions[1:]))
    return entries


@pytest.fixture
def vocabulary(library):
    # Keep the shared language fixture's pinned CLI input without imposing a deadline on restore setup.
    version = json.loads((FIXTURES / "language.json").read_text())["vocabulary"]
    return library.json("vocabulary", "--vocabulary", version, timeout=None)


@pytest.fixture
def tidal_versions(library, language):
    assert language["style"]["color"]["ink"]["$value"] == "#123456"
    versions = [expected_hash(language)]
    for color in ("#234567", "#345678"):
        receipt = revise(library.library, "tidal", {INK: color}, expected_version=versions[-1])
        versions.append(ink_version(language, color))
        assert receipt["accepted"] is True and receipt["version"] == versions[-1]
    assert_history(library, versions)
    for version in versions:
        snapshot = library.path().parent / "versions" / f"{version}.json"
        assert expected_hash(json.loads(snapshot.read_text())) == version
    return versions


@pytest.mark.parametrize("delayed", [False, True], ids=["normal", "delayed"])
def test_tidal_setup_without_vocabulary_deadline(library, request, monkeypatch, delayed):
    run = subprocess.run

    def run_command(command, **kwargs):
        # Model a vocabulary command outlasting its deadline without sleeping.
        if delayed and "vocabulary" in command and kwargs.get("timeout") is not None:
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return run(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", run_command)
    versions = request.getfixturevalue("tidal_versions")
    snapshots = library.path().parent / "versions"
    documents = [json.loads((snapshots / f"{version}.json").read_text()) for version in versions]
    assert [doc["style"]["color"]["ink"]["$value"] for doc in documents] == ["#123456", "#234567", "#345678"]
    assert all(doc["vocabulary"] == "v1" for doc in documents)


def test_tidal_setup_ignores_unrelated_project_config(library, request, monkeypatch):
    (library.project / "kinbase-design.toml").write_text("unfinished = [")
    monkeypatch.chdir(library.project)
    language = request.getfixturevalue("language")
    assert language["vocabulary"] == "v1"
    assert library.read() == language
    a, b, c = request.getfixturevalue("tidal_versions")
    assert restore(library.library, "tidal", a, expected_version=c)["version"] == a
    assert_history(library, [a, b, c, a])


@contextmanager
def failed_replacement(monkeypatch, path):
    path = path.resolve()
    error = OSError(f"Cannot replace {path.name}")
    replace = os.replace
    failed = False

    def fail_once(source, destination, **kwargs):
        nonlocal failed
        if not failed and Path(destination).resolve() == path:
            failed = True
            raise error
        return replace(source, destination, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail_once)
        with pytest.raises(OSError) as raised:
            yield
    assert raised.value is error


@pytest.fixture
def interrupt_restore(library, monkeypatch):
    def interrupt(version, current, filename="revisions.json"):
        with failed_replacement(monkeypatch, library.path().with_name(filename)):
            restore(library.library, "tidal", version, expected_version=current)

    return interrupt


def test_failed_history_replacement_keeps_both_files_byte_for_byte(library, tidal_versions, interrupt_restore):
    a, b, c = tidal_versions
    working = library.path()
    revisions = working.with_name("revisions.json")
    # A valid library can use different whitespace from the writer's defaults.
    for path in (working, revisions):
        path.write_text(json.dumps(json.loads(path.read_text()), separators=(",", ":")))
    before = working.read_bytes(), revisions.read_bytes()
    provenance = contents(working.parent / "provenance")
    interrupt_restore(b, c)
    assert_history(library, [a, b, c])
    assert (working.read_bytes(), revisions.read_bytes()) == before
    assert contents(working.parent / "provenance") == provenance


@pytest.mark.parametrize("filename", ["revisions.json", "working.json"])
def test_failed_restore_removes_only_new_provenance(library, tidal_versions, interrupt_restore, filename):
    a, b, c = tidal_versions
    root = library.path().parent
    original = root / "provenance" / f"{a}.json"
    assert not original.exists()
    snapshots = contents(root / "versions")
    provenance = contents(root / "provenance")
    assert set(snapshots) == {f"{version}.json" for version in tidal_versions}
    assert set(provenance) == {f"{b}.json", f"{c}.json"}
    working = library.path().read_bytes()
    revisions = (root / "revisions.json").read_bytes()
    interrupt_restore(a, c, filename)
    assert not original.exists()
    assert contents(root / "versions") == snapshots
    assert contents(root / "provenance") == provenance
    assert library.path().read_bytes() == working
    assert (root / "revisions.json").read_bytes() == revisions
    assert_history(library, tidal_versions)


def test_restore_recovers_under_the_writer_lock(library, tidal_versions, monkeypatch):
    a, _, c = tidal_versions
    root = library.path().parent.resolve()
    watched = {root / "working.json", root / "revisions.json", root / "provenance" / f"{a}.json"}

    def check_lock(operation):
        def checked(*paths, **kwargs):
            # Probe the destination of a replacement or the file being removed.
            if Path(paths[-1]).resolve() in watched:
                with (root / "working.lock").open("r+") as other:
                    with pytest.raises(BlockingIOError):
                        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return operation(*paths, **kwargs)

        return checked

    with failed_replacement(monkeypatch, root / "revisions.json"):
        with monkeypatch.context() as patch:
            patch.setattr(os, "replace", check_lock(os.replace))
            patch.setattr(os, "unlink", check_lock(os.unlink))
            restore(library.library, "tidal", a, expected_version=c)
    assert_history(library, tidal_versions)
    assert not (root / "provenance" / f"{a}.json").exists()


@pytest.mark.parametrize("fail_rollback", [False, True])
def test_history_failure_keeps_backup_until_recovery(library, tidal_versions, monkeypatch, fail_rollback):
    a, b, c = tidal_versions
    working = library.path().resolve()
    revisions = working.with_name("revisions.json")
    working.write_text(json.dumps(library.read(), separators=(",", ":")))
    before = working.read_bytes()
    recorded = revisions.read_bytes()
    snapshots = contents(working.parent / "versions")
    provenance = contents(working.parent / "provenance")
    error = OSError("Cannot replace revisions.json")
    replace = os.replace
    failed = False
    backup = None

    def fail_history(source, destination, **kwargs):
        nonlocal failed, backup
        if Path(destination) == revisions and not failed:
            failed = True
            raise error
        if failed and Path(destination) == working:
            backup = Path(source)
            if fail_rollback:
                raise OSError("Cannot restore working.json")
        return replace(source, destination, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail_history)
        with pytest.raises(OSError) as raised:
            restore(library.library, "tidal", b, expected_version=c)
    assert raised.value is error
    assert backup is not None
    assert revisions.read_bytes() == recorded
    if fail_rollback:
        assert backup.parent.parent == working.parent
        assert backup.read_bytes() == before
        assert any(str(backup.parent) in note for note in error.__notes__)
        assert any(str(backup) in note and "Cannot restore working.json" in note for note in error.__notes__)
        interrupted = working.read_bytes()
        with pytest.raises(OSError) as blocked:
            revise(library.library, "tidal", {INK: "#456789"})
        assert str(backup.parent) in str(blocked.value)
        with pytest.raises(OSError):
            restore(library.library, "tidal", b, expected_version=b)
        assert working.read_bytes() == interrupted and revisions.read_bytes() == recorded
        assert contents(working.parent / "versions") == snapshots
        assert contents(working.parent / "provenance") == provenance
        assert backup.read_bytes() == before
        # Reconcile the working file with the recorded history before clearing the backup.
        os.replace(backup, working)
        shutil.rmtree(backup.parent)
    else:
        assert not backup.exists()
    assert working.read_bytes() == before
    assert_history(library, [a, b, c])
    receipt = restore(library.library, "tidal", b, expected_version=c)
    assert receipt["revision"] == 3
    assert_history(library, [a, b, c, b])


@pytest.mark.parametrize("stage", ["backup", "provenance", "working"])
def test_interrupt_before_history_removes_only_new_provenance(library, tidal_versions, monkeypatch, stage):
    a, _, c = tidal_versions
    working = library.path().resolve()
    revisions = working.with_name("revisions.json")
    before = working.read_bytes(), revisions.read_bytes()
    provenance = working.parent / "provenance"
    records = contents(provenance)
    assert f"{a}.json" not in records
    target = {"backup": working.with_name(".working-recovery"), "provenance": provenance / f"{a}.json",
              "working": working}[stage]
    operation = "rename" if stage == "backup" else "replace"
    publish = getattr(os, operation)
    interrupted = False

    def interrupt_after_publish(source, destination, **kwargs):
        nonlocal interrupted
        publish(source, destination, **kwargs)
        if Path(destination) == target and not interrupted:
            interrupted = True
            raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(os, operation, interrupt_after_publish)
        with pytest.raises(KeyboardInterrupt):
            restore(library.library, "tidal", a, expected_version=c)
    assert interrupted
    assert contents(provenance) == records
    assert (working.read_bytes(), revisions.read_bytes()) == before
    assert_history(library, tidal_versions)
    assert restore(library.library, "tidal", a, expected_version=c)["revision"] == 3


@pytest.mark.parametrize("stage", ["provenance", "history"])
def test_rollback_keeps_provenance_published_by_a_draft(library, tidal_versions, monkeypatch, stage):
    a, _, c = tidal_versions
    root = library.path().parent.resolve()
    evidence = root / "provenance" / f"{a}.json"
    assert not evidence.exists()
    target = evidence if stage == "provenance" else root / "revisions.json"
    # save_draft publishes its evidence after releasing the language writer lock.
    draft = evidence.with_name("draft.tmp")
    draft.write_text(json.dumps({"": {"kind": "chosen", "method": "Visual choice draft"}}))
    published = draft.read_bytes()
    replace = os.replace
    error = OSError(f"Cannot replace {target.name}")

    def publish_then_fail(source, destination, **kwargs):
        if Path(destination) == target and draft.exists():
            assert evidence.exists() == (stage == "history")
            replace(draft, evidence)
            raise error
        return replace(source, destination, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", publish_then_fail)
        with pytest.raises(OSError) as raised:
            restore(library.library, "tidal", a, expected_version=c)
    assert raised.value is error
    assert evidence.read_bytes() == published
    assert_history(library, tidal_versions)
    assert restore(library.library, "tidal", a, expected_version=c)["revision"] == 3
    assert evidence.read_bytes() == published


@pytest.mark.parametrize("interrupt", [None, "rename", "remove"])
def test_backup_cleanup_keeps_committed_provenance(library, tidal_versions, monkeypatch, interrupt):
    a, b, c = tidal_versions
    root = library.path().parent.resolve()
    provenance = root / "provenance" / f"{a}.json"
    assert not provenance.exists()
    rename = os.rename
    rmtree = shutil.rmtree
    committed = None

    def check_commit(stage):
        nonlocal committed
        assert_history(library, [a, b, c, a])
        if committed is None:
            committed = provenance.read_bytes()
        else:
            assert provenance.read_bytes() == committed
        if interrupt == stage:
            raise KeyboardInterrupt

    def retire(source, destination, **kwargs):
        if Path(source) == root / ".working-recovery":
            check_commit("rename")
        return rename(source, destination, **kwargs)

    def cleanup(directory, *args, **kwargs):
        if Path(directory).parent == root:
            check_commit("remove")
        return rmtree(directory, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "rename", retire)
        patch.setattr(shutil, "rmtree", cleanup)
        if interrupt:
            with pytest.raises(KeyboardInterrupt):
                restore(library.library, "tidal", a, expected_version=c)
        else:
            receipt = restore(library.library, "tidal", a, expected_version=c)
            assert receipt["revision"] == 3
    assert committed is not None
    assert provenance.read_bytes() == committed
    assert_history(library, [a, b, c, a])
    restore(library.library, "tidal", b, expected_version=a)
    assert_history(library, [a, b, c, a, b])


def test_interrupted_cleanup_does_not_hide_history_error(library, tidal_versions, monkeypatch):
    a, _, c = tidal_versions
    root = library.path().parent.resolve()
    interrupted = False

    def interrupt(*args, **kwargs):
        nonlocal interrupted
        interrupted = True
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(shutil, "rmtree", interrupt)
        with failed_replacement(monkeypatch, root / "revisions.json"):
            try:
                restore(library.library, "tidal", a, expected_version=c)
            except KeyboardInterrupt:
                pytest.fail("Cleanup hid the original history error")
    assert interrupted
    assert not (root / "provenance" / f"{a}.json").exists()
    assert_history(library, tidal_versions)
    assert restore(library.library, "tidal", a, expected_version=c)["revision"] == 3


def test_restoring_current_after_interruption_is_a_noop(library, tidal_versions, interrupt_restore):
    a, b, c = tidal_versions
    before = history(library.library, "tidal")
    interrupt_restore(b, c)
    receipt = restore(library.library, "tidal", c, expected_version=c)
    assert receipt["changed"] is False and receipt["revision"] is None
    assert receipt["previous"] == receipt["version"] == c
    assert history(library.library, "tidal") == before
    assert_history(library, [a, b, c])


def test_interrupted_target_is_stale_for_the_next_restore(library, tidal_versions, interrupt_restore):
    a, b, c = tidal_versions
    before = history(library.library, "tidal")
    interrupt_restore(b, c)
    with pytest.raises(ValueError, match="Language changed"):
        restore(library.library, "tidal", a, expected_version=b)
    assert history(library.library, "tidal") == before
    assert_history(library, tidal_versions)


def test_interrupted_restore_releases_lock_and_retry_records_one_entry(library, tidal_versions, interrupt_restore):
    a, b, c = tidal_versions
    before = history(library.library, "tidal")["revisions"]
    interrupt_restore(b, c)
    with library.path().with_name("working.lock").open("r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(lock, fcntl.LOCK_UN)
    receipt = restore(library.library, "tidal", b, expected_version=c, reason="Return to dusk")
    assert receipt["changed"] is True and receipt["revision"] == 3
    assert receipt["previous"] == c and receipt["version"] == b
    entries = assert_history(library, [a, b, c, b])
    assert entries[:-1] == before
    assert entries[-1]["restored_from"] == b
    assert entries[-1]["reason"] == "Return to dusk"


def test_unconditional_edit_after_interruption_starts_at_c(library, language, tidal_versions, interrupt_restore):
    a, b, c = tidal_versions
    interrupt_restore(b, c)
    receipt = revise(library.library, "tidal", {INK: "#456789"})
    d = ink_version(language, "#456789")
    assert receipt["changed"] is True and receipt["revision"] == 3
    assert receipt["previous"] == c and receipt["version"] == d
    assert_history(library, [a, b, c, d])


def test_failed_history_replacement_also_rolls_back_an_edit(library, language, tidal_versions, monkeypatch):
    working = library.path()
    revisions = working.with_name("revisions.json")
    before = working.read_bytes(), revisions.read_bytes()
    provenance = contents(working.parent / "provenance")
    target = ink_version(language, "#456789")
    assert f"{target}.json" not in provenance
    with failed_replacement(monkeypatch, revisions):
        revise(library.library, "tidal", {INK: "#456789"})
    assert (working.read_bytes(), revisions.read_bytes()) == before
    assert contents(working.parent / "provenance") == provenance
    assert_history(library, tidal_versions)


def test_render_failure_keeps_the_saved_restore(library, tidal_versions, tmp_path):
    a, b, c = tidal_versions
    blocked = tmp_path / "occupied-output"
    blocked.write_text("This file cannot be a preview directory.")
    receipt = restore(library.library, "tidal", a, expected_version=c, out=blocked)
    assert receipt["rendered"]["built"] is False and receipt["rendered"]["error"].strip()
    assert receipt["changed"] is True and receipt["revision"] == 3
    assert receipt["version"] == a
    entries = assert_history(library, [a, b, c, a])
    assert entries[-1]["restored_from"] == a
    assert (library.path().parent / "provenance" / f"{a}.json").is_file()


@pytest.mark.parametrize("seed", range(10))
def test_mixed_actions_after_interrupted_restore(library, language, tidal_versions, interrupt_restore, seed):
    rng = random.Random(seed)
    versions = list(tidal_versions)
    root = library.path().parent / "versions"
    snapshots = {version: (root / f"{version}.json").read_bytes() for version in versions}
    actions = ["edit", "restore", "current", "stale", "interrupt"] * 10
    actions.remove("interrupt")
    rng.shuffle(actions)
    actions.insert(0, "interrupt")

    for step, action in enumerate(actions):
        current = versions[-1]
        earlier = [version for version in snapshots if version != current]
        if action == "interrupt":
            target = tidal_versions[1] if step == 0 else rng.choice(earlier)
            interrupt_restore(target, current)
        elif action == "stale":
            target, stale = rng.sample(earlier, 2)
            with pytest.raises(ValueError, match="Language changed"):
                restore(library.library, "tidal", target, expected_version=stale)
        elif action == "current":
            receipt = restore(library.library, "tidal", current, expected_version=current)
            assert receipt["changed"] is False and receipt["revision"] is None
            assert receipt["version"] == current
        elif action == "restore":
            target = rng.choice(earlier)
            receipt = restore(library.library, "tidal", target, expected_version=current)
            assert receipt["changed"] is True and receipt["version"] == target
            versions.append(target)
        else:
            color = f"#{seed:02x}{step:04x}"
            target = ink_version(language, color)
            receipt = revise(library.library, "tidal", {INK: color}, expected_version=current)
            assert receipt["changed"] is True and receipt["version"] == target
            versions.append(target)
            data = (root / f"{target}.json").read_bytes()
            assert expected_hash(json.loads(data)) == target
            snapshots[target] = data

        assert_history(library, versions)
        for version, data in snapshots.items():
            assert (root / f"{version}.json").read_bytes() == data, (step, action, version)
