"""Reapply local colour choices through the CLI and the review form (B20)."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import random
import shutil
from threading import Barrier
from urllib.parse import urlencode

import pytest

from kinbase_design import cli
from kinbase_design.workbench import create_app
from tests.support import ROOT, LibraryCase, request

BRAND, DANGER, EXTRA = "css.text-brand", "css.text-danger", "css.mystery"
BASE = "css.text-neutral"
COLOURS = {BRAND: "#0550ae", DANGER: "#cf222e", BASE: "#171717", EXTRA: "#246810", "css.bg-base": "#ffffff"}
BORDER = ("--property", "border-color", "--role", "control")
GAP = ("--gap", "decorative only")
EDITS = {
    "drop-brand": (BRAND, GAP), "accept-brand": (BRAND, ("--accept",)),
    "move-danger": (DANGER, ("--property", "color", "--emphasis", "primary")),
    "accept-danger": (DANGER, ("--accept",)), "drop-danger": (DANGER, GAP),
    "add-border": (EXTRA, BORDER), "drop-border": (EXTRA, GAP),
}
WEIGHTS = {
    "drop-brand": 12, "accept-brand": 8, "move-danger": 8, "accept-danger": 6,
    "drop-danger": 6, "add-border": 8, "drop-border": 8, "invalid": 6,
    "wrong-corpus": 4, "pair": 4, "interrupt": 5, "apply": 15, "twice": 4, "save": 6,
}


def command(case, *args, code=0):
    output = io.StringIO()
    with redirect_stdout(output):
        status = cli.main([*map(str, args), "--library", str(case.library), "--workspace", str(case.workspace)])
    result = json.loads(output.getvalue())
    assert status == code and ("error" in result) == (code != 0), (args, result)
    return result


def case_at(root):
    return LibraryCase(root, root / "library", root / "workspace")


@pytest.fixture(scope="module")
def prepared(tmp_path_factory):
    case = case_at(tmp_path_factory.mktemp("colours"))
    case.workspace.mkdir()
    shutil.copytree(ROOT / "library" / "vocabulary", case.library / "vocabulary")
    css = case.project / "sample.css"
    css.write_text(":root { " + " ".join(f"--{name[4:]}: {colour};" for name, colour in COLOURS.items()) + " }")
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("KINBASE_DESIGN_LLM_COMMAND", raising=False)
        artifact = command(case, "import-artifact", "--file", css, "--kind", "css")["artifact"]
        command(case, "meaning", "discover", "--corpus", "demo", "--from", artifact)
        assert command(case, "meaning", "draft", "demo", "--language", "trial")["accepted"]
        assert command(case, "save-draft", "trial")["saved"]
    return case.project


@pytest.fixture
def trial(prepared, tmp_path):
    return case_at(shutil.copytree(prepared, tmp_path / "copy"))


def choose(case, action):
    token, options = EDITS[action]
    return command(case, "meaning", "choose", "demo", token, "--author", "local", *options)


def apply_choices(case):
    result = command(case, "meaning", "apply", "demo", "trial")
    assert result["accepted"]
    return result


def interrupt(case, filename):
    target = case.workspace / "drafts" / "trial" / filename
    replace = os.replace

    def cut(source, destination, **kwargs):
        if destination == target:
            raise KeyboardInterrupt("interrupted placement")
        return replace(source, destination, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(os, "replace", cut)
        with pytest.raises(KeyboardInterrupt, match="interrupted placement"):
            apply_choices(case)


def check_withdrawal(case):
    choose(case, "drop-border")
    report = apply_choices(case)
    assert EXTRA not in {item["subject"] for item in report["meaning"]["placed"]}
    draft = case.workspace / "drafts" / "trial"
    private = json.loads((draft / "provenance.json").read_bytes())
    version = command(case, "save-draft", "trial")["hash"]
    shared = case.path("trial").parent
    for path in (draft / "working.json", case.path("trial"), shared / "versions" / (version + ".json")):
        control = json.loads(path.read_bytes())["roles"]["control"]
        for treatment in control.values():
            assert "border-color" not in treatment
    published = json.loads((shared / "provenance" / (version + ".json")).read_bytes())
    for records in (private, published):
        assert not any(key.startswith("/roles/control/") and key.endswith("/border-color") for key in records)
    query = command(case, "resolve", "trial", "search-bar.query")["properties"]
    assert "border-color" not in query
    assert query["color"]["value"] == COLOURS[BASE]
    again = apply_choices(case)
    assert again["version"] == report["version"] == version
    assert again["meaning"] == report["meaning"]
    assert command(case, "save-draft", "trial")["hash"] == version
    assert command(case, "resolve", "trial", "search-bar.query")["properties"] == query


def test_withdrawal_restores_control_and_saved_query(trial):
    choose(trial, "add-border")
    interrupt(trial, "working.json")
    check_withdrawal(trial)

    # Also withdraw a placement that reached the library, with a retry after an interrupted edit.
    choice = choose(trial, "add-border")
    apply_choices(trial)
    private = trial.workspace / "drafts" / "trial" / "provenance.json"
    record = json.loads(private.read_bytes())["/roles/control/neutral/border-color"]
    assert record["mapping"] == EXTRA and choice["decision"] in record["choice"]
    command(trial, "save-draft", "trial")
    query = command(trial, "resolve", "trial", "search-bar.query")["properties"]
    assert query["border-color"]["value"] == COLOURS[EXTRA]
    choose(trial, "add-border")
    interrupt(trial, "state.json")
    check_withdrawal(trial)


def withdraw(app, note):
    data = urlencode(dict(subject=BRAND, decision="gap", gap=GAP[1], author="local", note=note)).encode()
    response = request(app, "/meaning/demo/choose", "POST", data, "application/x-www-form-urlencoded")
    assert response["status"] == 303


def decisions(case):
    path = case.workspace / "meaning" / "demo" / "decisions.jsonl"
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def test_withdrawals_link_in_append_order_before_first_response(trial):
    app = create_app(trial.library, trial.workspace)

    # The first append is visible, but its response is still in flight when the second form arrives.
    def overlapping(environ, start_response):
        def respond(*args):
            withdraw(app, "second")
            return start_response(*args)
        return app(environ, respond)

    withdraw(overlapping, "first")
    first, second = decisions(trial)
    assert [first["note"], second["note"]] == ["first", "second"]
    assert first["id"] != second["id"]
    assert first["supersedes"] is None
    assert second["supersedes"] == first["id"]
    mappings = command(trial, "meaning", "show", "demo")["mappings"]
    assert next(item for item in mappings if item["subject"] == BRAND)["decisions"] == [first, second]


def simultaneous_gaps(case):
    app = create_app(case.library, case.workspace)
    barrier = Barrier(2)
    open_path = Path.open
    log = case.workspace / "meaning" / "demo" / "decisions.jsonl"

    def together(path, mode="r", *args, **kwargs):
        if path == log and mode == "a":
            barrier.wait(timeout=5)
        return open_path(path, mode, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Path, "open", together)
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda note: withdraw(app, note), ("left", "right")))
    left, right = decisions(case)[-2:]
    assert {left["note"], right["note"]} == {"left", "right"}
    assert left["id"] != right["id"]
    assert all(item["subject"] == BRAND and item["meaning"] is None for item in (left, right))


def expected_text(current):
    # A local primary wins over a candidate. Equally ranked choices leave a tie.
    brand = current.get(BRAND)
    danger = current.get(DANGER)
    if danger == "move-danger":
        primary = BASE if brand == "accept-brand" else DANGER
    else:
        primary = BASE if brand == "drop-brand" else BRAND
    attention = DANGER if danger in (None, "accept-danger") else BASE
    return {"neutral": BASE, "muted": BASE, "primary": primary, "attention": attention}


@pytest.mark.parametrize("seed", [0, 1, 2, 3, 4, 5, 19, 23, 53, 98])
def test_repeated_placement_and_resolved_colours(trial, seed):
    current = {}
    applied = saved = expected_text(current)
    steps = random.Random(seed).choices(list(WEIGHTS), list(WEIGHTS.values()), k=20)
    for action in steps:
        if action in EDITS:
            choose(trial, action)
            current[EDITS[action][0]] = action
        elif action == "pair":
            simultaneous_gaps(trial)
            current[BRAND] = "drop-brand"
        elif action == "invalid":
            command(trial, "meaning", "choose", "demo", BRAND, "--author", "local",
                    "--property", "color", "--emphasis", "loud", code=2)
        elif action == "wrong-corpus":
            command(trial, "meaning", "apply", "other", "trial", code=2)
        elif action == "save":
            assert command(trial, "save-draft", "trial")["saved"]
            saved = applied
        else:
            assert action in ("apply", "twice", "interrupt")
            if action == "interrupt":
                interrupt(trial, "state.json")
            first = apply_choices(trial)
            applied = expected_text(current)
            if action == "twice":
                again = apply_choices(trial)
                assert again["version"] == first["version"]
                assert again["meaning"] == first["meaning"]
            placed = {item["pointer"]: item["subject"] for item in first["meaning"]["placed"]}
            assert placed["/components/page-shell/properties/background-color"] == "css.bg-base"
            for role in trial.read("trial")["roles"]:
                for emphasis, token in applied.items():
                    assert placed[f"/roles/{role}/{emphasis}/color"] == token
            assert (EXTRA in placed.values()) == (current.get(EXTRA) == "add-border")

        working = json.loads((trial.workspace / "drafts" / "trial" / "working.json").read_bytes())
        for role in working["roles"].values():
            for emphasis, token in applied.items():
                assert role[emphasis]["color"] == "{" + token + "}"
        price = command(trial, "resolve", "trial", "listing-card.price")["properties"]
        assert price["color"]["value"] == COLOURS[saved["primary"]]
