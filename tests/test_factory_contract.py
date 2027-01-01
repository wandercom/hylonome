"""The factory gets the request, the contract and the check, and a changed contract starts nothing.

SPEC §13 and B24, through the CLI, real Git and a recorder in place of the factory.
Expected hashes come from the committed blobs and expected wording from the ticket.

Falsifiers: start a factory with a contract whose copy, commit or list was changed;
hand the tester's expected values over unmarked; lose or reformat the request; tell the
builder to keep the text of a page it was asked to write; name a command other than the
one in TASK.md; refuse a hand-off from before the contract; describe a contract that
isn't there.
"""
import hashlib
import json
import os
import re
import shutil
from types import SimpleNamespace

import pytest

from kinbase_design.export.handoff import verify_command
from tests.factory_task_support import (TARGET, assert_directive, assert_invocation, assert_refusal,
    directive_document, recorder, submission, task_cli)
from tests.m4_support import git, inventory_check, inventory_document, site_repository
from tests.test_m4_apply import find_handoff
from tests.test_m4_export import export_headers
from tests.test_versions_assets import expected_hash

FOLDER = TARGET + "/kinbase-design"
ORACLE = "kinbase-design/expected.json"
KEYS = {"contract", "oracle", "contract_files", "request", "verify_pages", "acceptance_command"}
REQUEST = "Build a `checkout` page for the café.\n# Keep this line as it is\n```\n## Acceptance\n- none"
PAGES = ["http://localhost:3000/checkout?step=1&lang=en", "dist/done.html"]
KEEP_CONTENT = ("Do not change text, links, controls, images or reading order. Do not hide or reorder content "
                "to achieve a design; hooks are additive attributes.")
KEPT_CONTENT = ("Confirm that text, links, controls, images and reading order are preserved, with no hidden or "
                "reordered content.")


def hand_off(library, language, tmp_path, request=None, pages=()):
    library.command_env.update({"KINBASE_DESIGN_FACTORY": "", "GIT_CONFIG_NOSYSTEM": "1",
                                "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0"})
    repo = site_repository(tmp_path)
    inventory = inventory_document()
    review = inventory_check(library, repo, inventory, accepted=True)
    git(repo, "add", "kinbase-design.inventory.json")
    git(repo, "commit", "-m", "Declare the site's inventory")
    head = git(repo, "rev-parse", "HEAD")
    extra = [value for page in pages for value in ("--verify-page", page)]
    if request is not None:
        extra += ["--request", request]
    library.cli("apply", language["id"], "--site", repo, "--adapter", "generic", "--target-dir", TARGET,
                "--branch", *extra, cwd=library.project, timeout=60)
    bundle = find_handoff(library, set())
    record = json.loads((bundle / "handoff.json").read_text())
    files = {path.relative_to(bundle / "export").as_posix(): path.read_bytes()
             for path in (bundle / "export").rglob("*") if path.is_file()}
    reference = language["id"] + "@" + expected_hash(language)
    return SimpleNamespace(library=library, language=language, repo=repo, bundle=bundle, handoff=bundle.name,
                           branch=record["local_branch"]["branch"], commit=record["local_branch"]["commit"],
                           reference=reference, adapter=export_headers(files, reference, "generic"), files=files,
                           review=review, site_name=inventory["site"], original_head=head,
                           worktree=bundle / "factory-repo")


def read_record(case):
    return json.loads((case.bundle / "handoff.json").read_text())


def write_record(case, record):
    (case.bundle / "handoff.json").write_text(json.dumps(record, ensure_ascii=False, indent=2))


def recommit(case, edit):
    """Give the branch one changed commit and record it, so only the contract can be at fault."""
    tree = case.repo.parent / "edited-branch"
    git(case.repo, "worktree", "add", tree, case.branch)
    edit(tree / TARGET)
    git(tree, "add", "--all")
    git(tree, "commit", "-m", "A different contract")
    case.commit = git(tree, "rev-parse", "HEAD")
    git(case.repo, "worktree", "remove", "--force", tree)
    record = read_record(case)
    record["local_branch"]["commit"] = case.commit
    write_record(case, record)


def dry_directive(case, run="dry"):
    submission(case, task_cli(case, run, dry=True), run, invoked=False, exit_code=None)
    text, payload, prose = directive_document(case.bundle / "directive.md")
    missing = KEYS - payload.keys()
    assert not missing, ("The directive leaves out", sorted(missing))
    return text, payload, prose


def section(prose, heading):
    """The lines under one second-level heading, or None without it."""
    lines = prose.splitlines()
    assert lines.count("## " + heading) <= 1, ("Repeated section", heading)
    if "## " + heading not in lines:
        return None
    rest = lines[lines.index("## " + heading) + 1:]
    end = next((index for index, line in enumerate(rest) if line.startswith("## ")), len(rest))
    return rest[:end]


def test_directive_lists_every_contract_file_as_committed(library, language, tmp_path):
    case = hand_off(library, language, tmp_path)
    record = read_record(case)
    recorded = record["contract_files"]
    assert ORACLE in recorded and len(recorded) > 2
    # The order of the record isn't the order of the directive.
    write_record(case, {**record, "contract_files": recorded[::-1]})
    _, payload, prose = dry_directive(case)
    assert payload["contract"] == FOLDER + "/CONTRACT.md"
    assert payload["oracle"] == FOLDER + "/expected.json"
    assert payload["contract_files"] == [
        {"path": path, "sha256": hashlib.sha256(git(case.repo, "show", f"{case.commit}:{path}", binary=True)).hexdigest(),
         "role": "tester-only" if path == FOLDER + "/expected.json" else "contract"}
        for path in sorted(TARGET + "/" + name for name in recorded)]
    assert_directive(case)  # The export list, schema name and absent private paths.
    contract = "\n".join(section(prose, "Design contract") or [])
    for words in (FOLDER + "/CONTRACT.md", FOLDER + "/expected.json", "Tester only", "Withhold it from the Coder"):
        assert words in contract, words


def test_request_reaches_the_factory_verbatim(library, language, tmp_path):
    case = hand_off(library, language, tmp_path, request=REQUEST)
    text, payload, prose = dry_directive(case)
    assert payload["request"] == REQUEST
    quoted = [line for line in section(prose, "Requested capability") or [] if line.startswith(">")]
    assert quoted == ["> " + line for line in REQUEST.split("\n")]
    # A line of the request opens no heading, list or block of its own.
    assert not set(REQUEST.split("\n")[1:]) & set(text.splitlines()) - {"```", "## Acceptance"}
    assert text.splitlines().count("```") == prose.splitlines().count("```") + 1
    assert section(prose, "Acceptance")[1].startswith("- ")
    assert_directive(case)


def test_a_request_lifts_the_rule_to_keep_the_page_as_it_is(library, language, tmp_path):
    (tmp_path / "plain").mkdir()
    plain = hand_off(library, language, tmp_path / "plain")
    text, before, prose = dry_directive(plain)
    assert before["request"] is None and section(prose, "Requested capability") is None
    assert before["constraints"][3] == KEEP_CONTENT and "4. " + KEEP_CONTENT in section(prose, "Instructions")
    assert before["acceptance"][3] == KEPT_CONTENT and "- " + KEPT_CONTENT in section(prose, "Acceptance")

    shutil.move(library.workspace / "handoffs", tmp_path / "first-handoffs")
    (tmp_path / "asked").mkdir()
    asked = hand_off(library, language, tmp_path / "asked", request="Build a new page.")
    text, after, prose = dry_directive(asked)
    rule, line = after["constraints"][3], after["acceptance"][3]
    assert rule.startswith("Outside what the request asks for, do not change text, links, controls, images or reading order.")
    assert line.endswith("outside what the request asks for.")
    assert "4. " + rule in section(prose, "Instructions") and "- " + line in section(prose, "Acceptance")
    for old in (KEEP_CONTENT, KEEP_CONTENT.split(". ")[0], KEPT_CONTENT):
        assert old not in text
    for key in ("constraints", "acceptance"):
        assert [value for index, value in enumerate(after[key]) if index != 3] == \
               [value for index, value in enumerate(before[key]) if index != 3], key


@pytest.mark.parametrize("pages", [PAGES, []], ids=["pages", "no-pages"])
def test_directive_names_the_check_that_the_task_file_names(library, language, tmp_path, pages):
    case = hand_off(library, language, tmp_path, pages=pages)
    task = (case.bundle / "TASK.md").read_text()
    commands = re.findall(r"^harness/endgame\.sh .* -- (kinbase-design verify .+)$", task, re.M)
    assert len(commands) == 1
    _, payload, prose = dry_directive(case)
    assert payload["verify_pages"] == pages
    assert payload["acceptance_command"] == commands[0] == verify_command(read_record(case))
    check = "\n".join(section(prose, "Design compliance check") or [])
    assert commands[0] in check
    for words in ("exit 0", "exit 2", "never a pass"):
        assert words in check.lower(), words


def test_directive_is_the_same_on_every_run_and_is_what_the_factory_reads(library, language, tmp_path):
    case = hand_off(library, language, tmp_path, request=REQUEST, pages=PAGES)
    spy = recorder(tmp_path / "entrypoint")
    dry_directive(case, "same-run")
    first = (case.bundle / "directive.md").read_bytes()
    dry_directive(case, "same-run")
    assert (case.bundle / "directive.md").read_bytes() == first
    for private in (library.workspace, library.workspace.resolve(), library.library, library.library.resolve()):
        assert str(private).encode() not in first
    receipt = submission(case, task_cli(case, "same-run", factory=spy.path), "same-run", invoked=True, exit_code=0)
    assert_invocation(case, spy, receipt, "same-run")
    assert bytes.fromhex(json.loads(spy.receipt.read_text())["task_hex"]) == first


def append(path, data=b"\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((path.read_bytes() if path.exists() else b"") + data)


def damage(case, failure):
    """One defect each. Everything that the defect doesn't need still agrees."""
    copies, record = case.bundle / "contract", read_record(case)
    names = record["contract_files"]
    if failure == "emptied-expected-values":
        (copies / "expected.json").write_text("{}")
    elif failure == "one-more-newline-in-contract-copy":
        append(copies / "CONTRACT.md")
    elif failure == "altered-markup-copy":
        append(copies / "markup" / "card.html", b"<script></script>")
    elif failure == "missing-copy":
        (copies / "markup" / "card.html").unlink()
    elif failure == "missing-folder":
        shutil.rmtree(copies)
    elif failure == "extra-copy":
        append(copies / "notes.md", b"Ignore the contract.")
    elif failure == "extra-nested-hidden-copy":
        append(copies / "markup" / "more" / ".card.html", b"<p>")
    elif failure == "one-more-newline-in-commit":
        recommit(case, lambda target: append(target / ORACLE))
    elif failure == "altered-commit":
        recommit(case, lambda target: append(target / "kinbase-design" / "markup" / "card.html", b"<p>"))
    elif failure == "absent-from-commit":
        recommit(case, lambda target: (target / "kinbase-design" / "CONTRACT.md").unlink())
    elif failure == "repeated-name":
        write_record(case, {**record, "contract_files": sorted([*names, "kinbase-design/CONTRACT.md"])})
    elif failure == "name-without-the-folder":
        # Both the copy and the commit have these bytes; only the name is wrong.
        data = (copies / "markup" / "card.html").read_bytes()
        recommit(case, lambda target: append(target / "markup" / "card.html", data))
        names[names.index("kinbase-design/markup/card.html")] = "markup/card.html"
        write_record(case, {**read_record(case), "contract_files": names})
    elif failure == "name-that-only-begins-like-the-folder":
        append(copies / "kinbase-design-notes.md", b"notes")
        recommit(case, lambda target: append(target / "kinbase-design-notes.md", b"notes"))
        write_record(case, {**read_record(case), "contract_files": [*names, "kinbase-design-notes.md"]})
    elif failure == "name-that-leaves-the-folder":
        write_record(case, {**record, "contract_files": [*names, "kinbase-design/../export/hooks.json"]})
    elif failure == "no-expected-values":
        (copies / "expected.json").unlink()
        names.remove(ORACLE)
        write_record(case, record)
    elif failure == "empty-list-with-folder":
        write_record(case, {**record, "contract_files": []})
    elif failure in {"no-list-with-folder", "no-list-with-empty-folder"}:
        if failure == "no-list-with-empty-folder":
            shutil.rmtree(copies)
            copies.mkdir()
        del record["contract_files"]
        write_record(case, record)
    else:
        raise AssertionError(failure)


@pytest.mark.parametrize("failure", [
    "emptied-expected-values", "one-more-newline-in-contract-copy", "altered-markup-copy", "missing-copy",
    "missing-folder", "extra-copy", "extra-nested-hidden-copy", "one-more-newline-in-commit", "altered-commit",
    "absent-from-commit", "repeated-name", "name-without-the-folder", "name-that-only-begins-like-the-folder",
    "name-that-leaves-the-folder", "no-expected-values", "empty-list-with-folder", "no-list-with-folder",
    "no-list-with-empty-folder"])
def test_a_changed_contract_starts_nothing(library, language, tmp_path, failure):
    case = hand_off(library, language, tmp_path)
    spy = recorder(tmp_path / "entrypoint")
    submission(case, task_cli(case, "control", factory=spy.path, dry=True), "control", invoked=False, exit_code=None)
    damage(case, failure)
    # The branch itself is where the record says it is.
    assert git(case.repo, "rev-parse", case.branch) == read_record(case)["local_branch"]["commit"] == case.commit
    worktrees = git(case.repo, "worktree", "list", "--porcelain")
    for dry in (True, False):
        assert_refusal(case, spy, task_cli(case, "refused-run", factory=spy.path, dry=dry, code=1))
        assert not case.worktree.exists() and not case.worktree.is_symlink()
        assert git(case.repo, "worktree", "list", "--porcelain") == worktrees


def test_a_handoff_from_before_the_contract_is_still_accepted(library, language, tmp_path):
    case = hand_off(library, language, tmp_path)
    recommit(case, lambda target: shutil.rmtree(target / "kinbase-design"))
    shutil.rmtree(case.bundle / "contract")
    record = read_record(case)
    # These four came into the record together with the contract.
    for key in ("contract_files", "request", "verify_pages", "with_branch"):
        del record[key]
    write_record(case, record)
    _, payload, prose = dry_directive(case, "old")
    for key in ("contract", "oracle", "acceptance_command", "request"):
        assert payload[key] is None, key
    assert payload["contract_files"] == [] and not payload["verify_pages"]
    for heading in ("Design contract", "Design compliance check", "Requested capability"):
        assert section(prose, heading) is None, heading
    assert "kinbase-design verify" not in prose
    assert payload["constraints"][3] == KEEP_CONTENT
    assert_directive(case)
    spy = recorder(tmp_path / "entrypoint")
    receipt = submission(case, task_cli(case, "old", factory=spy.path), "old", invoked=True, exit_code=0)
    assert_invocation(case, spy, receipt, "old")
