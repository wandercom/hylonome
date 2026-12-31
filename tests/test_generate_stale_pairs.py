"""B6/B15/B17: an unanswered comparison can outlive the choices or standards that produced it."""

import fcntl
import os
import subprocess
from urllib.parse import urlencode

import pytest

from kinbase_design import generate
from kinbase_design.generate import sessions
from tests.html_support import Document
from tests.m3_support import choose, log_bytes, log_records, pair, settled, start
from tests.m4_kinbase_support import configure, kinbase_seam
from tests.support import request
from tests.test_m4_kinbase_facts import fixed_hue, raw_settled

BRIEF = "A green reading room"


@pytest.fixture
def library(library):
    # Clear both the CLI default and the explicit timeouts passed by the M3 helpers.
    cli = library.cli

    def run_cli(*args, **kwargs):
        kwargs["timeout"] = None
        return cli(*args, **kwargs)

    library.cli = run_cli
    return library


def reading_room(library, *, round_cap=None):
    configure(library, library.project / "no-such-kinbase", library.project)
    if round_cap is not None:
        with (library.project / "kinbase-design.toml").open("a") as config:
            config.write(f"\n[generate]\nround_cap = {round_cap}\n")
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    assert first["round"] == 1
    return session, root, first


def pending_second_round(library, *, round_cap=None):
    session, root, first = reading_room(library, round_cap=round_cap)
    a = choose(library, session, root, first, "A")
    second = pair(library, session, root)
    assert second["round"] == 2 and second["pair"] != first["pair"]
    return session, root, first, a, second


def assert_rejected(library, session, root, offered, choice):
    before = log_bytes(root)
    result = library.json("generate", "choose", session, offered["pair"], choice, cwd=library.project, code=2)
    assert result["error"]
    assert log_bytes(root) == before


def test_revising_neither_to_a_invalidates_the_wider_retry(library):
    session, root, first = reading_room(library)
    neither = choose(library, session, root, first, "neither")
    retry = pair(library, session, root)
    assert retry["pair"] != first["pair"]
    assert set(retry["dimensions"]) == set(first["dimensions"])
    for dimension in first["dimensions"]:
        assert retry["variation"][dimension]["distance"] > first["variation"][dimension]["distance"]

    a = choose(library, session, root, first, "A", supersedes=neither["id"])
    assert_rejected(library, session, root, retry, "B")
    assert log_records(root) == [neither, a]
    resolved = settled(library, session, root)["settled"]
    for dimension in first["dimensions"]:
        assert resolved[dimension] == {"value": first["a"]["values"][dimension], "choices": [a["id"]]}


def test_revision_invalidates_round_two_even_when_its_dimensions_are_unsettled(library):
    session, root, first, a, second = pending_second_round(library)
    b = choose(library, session, root, first, "B", supersedes=a["id"])
    assert set(second["dimensions"]) <= set(settled(library, session, root)["unsettled"])
    assert_rejected(library, session, root, second, "A")
    replacement = pair(library, session, root)
    assert replacement["pair"] not in {first["pair"], second["pair"]}
    assert replacement["round"] == 2
    for dimension in first["dimensions"]:
        expected = first["b"]["values"][dimension]
        assert replacement["a"]["values"][dimension] == replacement["b"]["values"][dimension] == expected
    assert log_records(root) == [a, b]


def test_abandoned_offer_cannot_exceed_the_two_round_cap(library):
    session, root, first, a, abandoned = pending_second_round(library, round_cap=2)
    b = choose(library, session, root, first, "B", supersedes=a["id"])
    replacement = pair(library, session, root)
    assert replacement["pair"] not in {first["pair"], abandoned["pair"]}
    assert replacement["round"] == 2
    # Neither consumes the last round while leaving the compared dimensions open.
    last = choose(library, session, root, replacement, "neither")
    assert_rejected(library, session, root, abandoned, "B")
    history = log_records(root)
    assert history == [a, b, last]
    assert {entry["pair"] for entry in history} == {first["pair"], replacement["pair"]}
    assert pair(library, session, root)["done"] is True

    revision = choose(library, session, root, first, "A", supersedes=b["id"])
    assert log_records(root) == [a, b, last, revision]
    assert pair(library, session, root)["done"] is True


def refresh_hue(library, kinbase_seam, session):
    fixed_hue(kinbase_seam, 200)
    # Derive refreshes standards and retains the draft even without Chromium.
    empty_installation = library.project / "empty-playwright-installation"
    empty_installation.mkdir()
    result = library.json("generate", "derive", session, "--language", "reading-room",
                          env={"PLAYWRIGHT_BROWSERS_PATH": str(empty_installation)},
                          cwd=library.project, code=2)
    assert "draft retained" in result["error"]
    refreshed = raw_settled(library, session)
    hue = refreshed["settled"]["hue-family"]
    assert hue["fixed"] is True and hue["value"] == 200 and hue["choices"] == []
    return refreshed


@pytest.mark.parametrize("delayed", [False, True], ids=["normal", "delayed-derive"])
def test_hue_refresh_rejects_a_retry_but_allows_revision(library, kinbase_seam, monkeypatch, delayed):
    run = subprocess.run

    def run_command(command, **kwargs):
        # Model derive outlasting a subprocess deadline without sleeping.
        if delayed and "derive" in command and kwargs.get("timeout") is not None:
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return run(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", run_command)
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    assert "hue-family" in first["dimensions"]
    other, = set(first["dimensions"]) - {"hue-family"}
    neither = choose(library, session, root, first, "neither")
    retry = pair(library, session, root)
    assert retry["pair"] != first["pair"] and retry["round"] == 2
    assert "hue-family" in retry["dimensions"]
    refreshed = refresh_hue(library, kinbase_seam, session)
    assert other in refreshed["unsettled"]
    assert_rejected(library, session, root, retry, "B")

    revision = choose(library, session, root, first, "A", supersedes=neither["id"])
    assert log_records(root) == [neither, revision]
    resolved = raw_settled(library, session)["settled"]
    assert resolved["hue-family"] == refreshed["settled"]["hue-family"]
    assert resolved[other] == {"value": first["a"]["values"][other], "choices": [revision["id"]]}


def test_derive_fixing_hue_invalidates_the_whole_comparison(library, kinbase_seam):
    session, root, _ = start(library, BRIEF)
    offered = pair(library, session, root)
    assert "hue-family" in offered["dimensions"]
    other, = set(offered["dimensions"]) - {"hue-family"}
    refreshed = refresh_hue(library, kinbase_seam, session)
    assert other in refreshed["unsettled"]
    assert_rejected(library, session, root, offered, "A")
    assert log_records(root) == []
    assert raw_settled(library, session) == refreshed


def test_new_standard_invalidates_candidates_even_outside_the_compared_dimensions(library, kinbase_seam):
    session, root, _ = start(library, BRIEF)
    first = pair(library, session, root)
    a = choose(library, session, root, first, "A")
    second = pair(library, session, root)
    assert all(second[side]["values"]["hue-family"] != 200 for side in ("a", "b"))
    refreshed = refresh_hue(library, kinbase_seam, session)
    assert set(second["dimensions"]) <= set(refreshed["unsettled"])
    assert_rejected(library, session, root, second, "neither")
    assert log_records(root) == [a]
    replacement = pair(library, session, root)
    assert replacement["round"] == 2 and replacement["pair"] != second["pair"]
    assert all(replacement[side]["values"]["hue-family"] == 200 for side in ("a", "b"))
    choose(library, session, root, replacement, "B")


def test_workbench_rejects_a_form_left_open_across_a_revision(app, library):
    session, root, first, a, second = pending_second_round(library)
    response = request(app, f"/generate/{session}/pair")
    assert response["status"] == 200, response["body"]
    page = Document(response["body"])
    form, = [form for form in page.all("form") if form.all("input", name="pair", value=second["pair"])]
    assert form.all("button", name="choice", value="B")
    body = urlencode({"pair": second["pair"], "choice": "B"}).encode()

    choose(library, session, root, first, "B", supersedes=a["id"])
    before = log_bytes(root)
    response = request(app, form.attrs["action"], "POST", body, "application/x-www-form-urlencoded")
    assert response["status"] == 400
    assert log_bytes(root) == before


def test_first_answer_rechecks_the_revision_under_the_choice_lock(library, monkeypatch):
    session, root, first, a, second = pending_second_round(library)
    flock = fcntl.flock
    revisions = []

    # Another writer finishes between submission and acquisition of the choice lock.
    def revise_before_lock(stream, operation):
        if stream.name == str(root / "choices.lock") and operation == fcntl.LOCK_EX:
            revisions.append(choose(library, session, root, first, "B", supersedes=a["id"]))
        return flock(stream, operation)

    monkeypatch.setattr(fcntl, "flock", revise_before_lock)
    with pytest.raises(ValueError):
        generate.choose(library.workspace, session, second["pair"], "A")
    revision, = revisions
    assert log_records(root) == [a, revision]


def test_derive_cannot_publish_fixed_hue_during_a_first_answer(library, kinbase_seam, monkeypatch):
    session, root, _ = start(library, BRIEF)
    offered = pair(library, session, root)
    assert "hue-family" in offered["dimensions"]
    fixed_hue(kinbase_seam, 200)
    monkeypatch.chdir(library.project)
    read = sessions.read
    flock = fcntl.flock
    attempts = []

    # Try the competing derive without waiting on our own in-flight choice.
    def nonblocking(stream, operation):
        attempts.append((stream.name, operation))
        return flock(stream, operation | fcntl.LOCK_NB)

    def refresh_after_read(workspace, key):
        state = read(workspace, key)
        monkeypatch.setattr(sessions, "read", read)
        with monkeypatch.context() as patch:
            patch.setattr(fcntl, "flock", nonblocking)
            patch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(library.project / "empty-playwright-installation"))
            with pytest.raises(BlockingIOError):
                generate.derive(library.library, workspace, key, "reading-room")
        assert read(workspace, key) == state
        return state

    monkeypatch.setattr(sessions, "read", refresh_after_read)
    answer = generate.choose(library.workspace, session, offered["pair"], "A")
    assert (str((root / "choices.lock").resolve()), fcntl.LOCK_EX) in attempts
    assert log_records(root) == [answer]
    refresh_hue(library, kinbase_seam, session)
    assert log_records(root) == [answer]


def test_derive_publishing_first_leaves_round_one_available(library, kinbase_seam, monkeypatch):
    session, root, _ = start(library, BRIEF)
    offered = pair(library, session, root)
    flock = fcntl.flock
    lock = (root / "choices.lock").resolve()

    def refresh_before_lock(stream, operation):
        if stream.name == str(lock) and operation == fcntl.LOCK_EX:
            refresh_hue(library, kinbase_seam, session)
        return flock(stream, operation)

    monkeypatch.setattr(fcntl, "flock", refresh_before_lock)
    before = log_bytes(root)
    with pytest.raises(ValueError, match="Stale pair"):
        generate.choose(library.workspace, session, offered["pair"], "A")
    assert log_bytes(root) == before
    replacement = pair(library, session, root)
    assert replacement["round"] == 1 and "hue-family" not in replacement["dimensions"]
    choose(library, session, root, replacement, "B")


def test_failed_refresh_releases_the_lock_and_preserves_the_offer(library, kinbase_seam, monkeypatch):
    session, root, _ = start(library, BRIEF)
    offered = pair(library, session, root)
    fixed_hue(kinbase_seam, 200)
    monkeypatch.chdir(library.project)
    snapshot = (root / "session.json").resolve()
    before = snapshot.read_bytes(), log_bytes(root)
    replace = os.replace

    def fail_publication(source, destination):
        if destination == snapshot:
            with (root / "choices.lock").open("a") as other:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            raise OSError("Cannot publish refreshed standards")
        return replace(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail_publication)
        with pytest.raises(OSError, match="Cannot publish refreshed standards"):
            generate.derive(library.library, library.workspace, session, "reading-room")
    assert (snapshot.read_bytes(), log_bytes(root)) == before
    with (root / "choices.lock").open("a") as other:
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
    choose(library, session, root, offered, "neither")
