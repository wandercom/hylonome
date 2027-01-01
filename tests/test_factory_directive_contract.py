"""The directive carries the request, the design contract and the check; altered contracts are refused.

Written with the implementation, so this is not the independent Tester's evidence. The recorder
stands in for Factory. Hashes and the check command come from Git and TASK.md, not from the directive.
"""
import hashlib
import json
import shlex
import shutil

import pytest

from kinbase_design.export.factory import ACCEPTANCE, CONSTRAINTS
from tests.factory_task_support import (TARGET, assert_directive, assert_refusal, directive_document,
                                        prepare_handoff, recorder, task_cli)
from tests.m4_support import git
from tests.test_m4_apply import find_handoff

FOLDER = TARGET + "/kinbase-design"
REQUEST = "Build a page with `code` for checkout.\n# Not a heading\n```\n## Acceptance"


@pytest.fixture
def case(library, language, tmp_path):
    return prepare_handoff(library, language, tmp_path)


def directive(case):
    task_cli(case, "run", dry=True)
    return directive_document(case.bundle / "directive.md")


def edit_record(case, **changes):
    path = case.bundle / "handoff.json"
    record = json.loads(path.read_text())
    for key, value in changes.items():
        if value is None:
            record.pop(key, None)
        else:
            record[key] = value
    path.write_text(json.dumps(record))


def recommit(case, change):
    """Record one changed commit, so that the branch is where the record says it is."""
    git(case.repo, "switch", case.branch)
    change(case.repo / TARGET)
    git(case.repo, "add", "--all")
    git(case.repo, "commit", "-m", "Change the hand-off")
    case.commit = git(case.repo, "rev-parse", "HEAD")
    git(case.repo, "switch", "main")
    edit_record(case, local_branch={"branch": case.branch, "commit": case.commit})


def refusal(case, tmp_path):
    """The one-line error of a run that started nothing."""
    spy = recorder(tmp_path / "entrypoint")
    result = task_cli(case, "refused", factory=spy.path, code=1)
    assert_refusal(case, spy, result)
    assert not case.worktree.exists()
    return result.stderr


def test_the_contract_files_carry_the_committed_hashes_and_one_tester_only_file(case):
    text, payload, prose = directive(case)
    recorded = json.loads((case.bundle / "handoff.json").read_text())["contract_files"]
    assert payload["contract_files"] == [
        {"path": f"{TARGET}/{name}", "role": "tester-only" if name.endswith("/expected.json") else "contract",
         "sha256": hashlib.sha256(git(case.repo, "show", f"{case.commit}:{TARGET}/{name}", binary=True)).hexdigest()}
        for name in sorted(recorded)]
    assert payload["contract"] == FOLDER + "/CONTRACT.md" and payload["oracle"] == FOLDER + "/expected.json"
    section = prose.split("## Design contract")[1].split("\n## ")[0]
    assert all(words in section for words in (payload["contract"], payload["oracle"], "Tester only", "Withhold it from the Coder"))
    # No request: the rules are the ones from before.
    assert payload["request"] is None and payload["verify_pages"] == []
    assert payload["constraints"] == CONSTRAINTS and payload["acceptance"] == ACCEPTANCE
    assert "## Requested capability" not in text
    assert_directive(case)


def test_a_request_is_verbatim_and_limits_the_rules_that_preserve_content(library, language, tmp_path):
    case = prepare_handoff(library, language, tmp_path, branch=False)
    previous = set((library.workspace / "handoffs").glob("*/TASK.md"))
    library.cli("apply", language["id"], "--site", case.repo, "--adapter", "generic", "--target-dir", TARGET, "--branch",
                "--request", REQUEST, "--verify-page", "http://localhost:3000/checkout", cwd=library.project, timeout=45)
    case.bundle = find_handoff(library, previous)
    case.handoff = case.bundle.name
    text, payload, prose = directive(case)
    assert payload["request"] == REQUEST and payload["verify_pages"] == ["http://localhost:3000/checkout"]
    assert "## Requested capability\n\n> Build a page with `code` for checkout.\n> # Not a heading\n> ```\n> ## Acceptance\n\n" in prose
    assert CONSTRAINTS[3] not in text and ACCEPTANCE[3] not in text
    constraint, acceptance = payload["constraints"][3], payload["acceptance"][3]
    assert constraint.startswith("Outside what the request asks for, do not change text, links, controls, images or reading order. Do not hide")
    assert acceptance.endswith("no hidden or reordered content, outside what the request asks for.")
    assert "4. " + constraint in prose and "- " + acceptance in prose
    assert [rule for rule in payload["constraints"] if rule not in CONSTRAINTS] == [constraint]
    assert [rule for rule in payload["acceptance"] if rule not in ACCEPTANCE] == [acceptance]


def test_the_check_command_is_the_one_in_the_task(case):
    _, payload, prose = directive(case)
    command = payload["acceptance_command"]
    assert f"--repo CANDIDATE -- {command}\n" in (case.bundle / "TASK.md").read_text()
    section = prose.split("## Design compliance check")[1]
    assert f"\n```sh\n{command}\n```\n" in section
    assert "exit 0 is required and exit 2 is never a pass" in section
    assert shlex.split(command)[:3] == ["kinbase-design", "verify", case.reference]


def test_a_handoff_from_before_the_contract_is_accepted_without_a_check(case):
    edit_record(case, contract_files=None, request=None, verify_pages=None)
    shutil.rmtree(case.bundle / "contract")
    recommit(case, lambda target: shutil.rmtree(target / "kinbase-design"))
    text, payload, _ = directive(case)
    assert payload["contract"] is payload["oracle"] is payload["acceptance_command"] is None
    assert payload["contract_files"] == []
    assert "## Design contract" not in text and "## Design compliance check" not in text


@pytest.mark.parametrize("defect", ["emptied-oracle", "missing-copy", "extra-copy", "repeated-name", "foreign-name",
                                    "escaping-name", "not-a-list", "no-oracle", "no-guide", "no-list", "other-commit-bytes"])
def test_a_changed_contract_starts_nothing(case, tmp_path, defect):
    spy = recorder(tmp_path / "entrypoint")
    task_cli(case, "control", factory=spy.path, dry=True)
    names = json.loads((case.bundle / "handoff.json").read_text())["contract_files"]
    copies, oracle = case.bundle / "contract", "kinbase-design/expected.json"
    if defect == "emptied-oracle":
        (copies / "expected.json").write_text("{}")
    elif defect == "missing-copy":
        (copies / "CONTRACT.md").unlink()
    elif defect == "extra-copy":
        (copies / "markup" / "extra.html").write_text("<p>extra</p>")
    elif defect == "repeated-name":
        edit_record(case, contract_files=[*names, oracle])
    elif defect == "foreign-name":
        edit_record(case, contract_files=[*names, "tokens.css"])
    elif defect == "escaping-name":
        # The file exists in the bundle, so only the name is wrong.
        edit_record(case, contract_files=[*names, "kinbase-design/../export/tokens.css"])
    elif defect == "not-a-list":
        edit_record(case, contract_files={name: True for name in names})
    elif defect in {"no-oracle", "no-guide"}:
        name = oracle if defect == "no-oracle" else "kinbase-design/CONTRACT.md"
        (copies / name.removeprefix("kinbase-design/")).unlink()
        edit_record(case, contract_files=[item for item in names if item != name])
    elif defect == "no-list":
        edit_record(case, contract_files=None)
    elif defect == "other-commit-bytes":
        # The bundle and its record agree with each other; only the commit differs.
        recommit(case, lambda target: (target / "kinbase-design" / "CONTRACT.md").write_text("# Another contract\n"))
    assert_refusal(case, spy, task_cli(case, "refused", factory=spy.path, code=1))
    assert not case.worktree.exists()


@pytest.mark.parametrize("names", [None, []], ids=["no-list", "empty-list"])
def test_a_handoff_that_lost_its_list_and_its_copies_is_not_an_old_one(case, tmp_path, names):
    recorded = json.loads((case.bundle / "handoff.json").read_text())["contract_files"]
    edit_record(case, contract_files=names)
    shutil.rmtree(case.bundle / "contract")
    error = refusal(case, tmp_path)
    assert all(name in error for name in recorded), "Every lost file is named"


@pytest.mark.parametrize("lost", [["kinbase-design/markup/card.html"], "library"])
def test_a_list_and_copies_that_agree_on_fewer_files_than_the_commit_are_refused(case, tmp_path, lost):
    names = json.loads((case.bundle / "handoff.json").read_text())["contract_files"]
    if lost == "library":
        lost = [name for name in names if name.startswith("kinbase-design/library/")]
    for name in lost:
        (case.bundle / "contract" / name.removeprefix("kinbase-design/")).unlink()
    kept = [name for name in names if name not in lost]
    edit_record(case, contract_files=kept)
    error = refusal(case, tmp_path)
    assert lost and all(name in error for name in lost)
    assert not any(name in error for name in kept)


def test_a_list_alone_with_fewer_files_than_the_commit_is_refused(case, tmp_path):
    names = json.loads((case.bundle / "handoff.json").read_text())["contract_files"]
    edit_record(case, contract_files=[name for name in names if name != "kinbase-design/markup/card.html"])
    assert "kinbase-design/markup/card.html" in refusal(case, tmp_path)


def test_a_committed_contract_file_that_nobody_recorded_is_refused(case, tmp_path):
    recommit(case, lambda target: (target / "kinbase-design" / "markup" / "late é.html").write_text("<p>late</p>"))
    assert r"kinbase-design/markup/late \u00e9.html" in refusal(case, tmp_path)


@pytest.mark.parametrize("lost", ["nothing", "list-and-copies"])
def test_a_commit_whose_contract_cannot_be_read_is_refused(case, tmp_path, lost):
    if lost == "list-and-copies":
        edit_record(case, contract_files=None)
        shutil.rmtree(case.bundle / "contract")
    tree = git(case.repo, "rev-parse", f"{case.commit}:{FOLDER}")
    (case.repo / ".git" / "objects" / tree[:2] / tree[2:]).unlink()
    assert "cannot be read" in refusal(case, tmp_path)


def test_an_export_file_lost_from_the_list_and_the_copies_is_refused(case, tmp_path):
    names = json.loads((case.bundle / "handoff.json").read_text())["export_files"]
    edit_record(case, export_files=[name for name in names if name != "roles.css"])
    (case.bundle / "export" / "roles.css").unlink()
    assert "roles.css" in refusal(case, tmp_path)


def test_a_second_handoff_replaces_the_contract_that_the_site_already_holds(case, language):
    """The site merged the first hand-off; its pinned version is no part of the second one."""
    first = json.loads((case.bundle / "handoff.json").read_text())
    git(case.repo, "merge", "--ff-only", case.branch)
    language["style"]["color"]["ink"]["$value"] = "#654321"
    case.library.write(language)
    previous = set((case.library.workspace / "handoffs").glob("*/TASK.md"))
    case.library.cli("apply", language["id"], "--site", case.repo, "--adapter", "generic", "--target-dir", TARGET,
                     "--branch", cwd=case.library.project, timeout=45)
    case.bundle = find_handoff(case.library, previous)
    case.handoff = case.bundle.name
    record = json.loads((case.bundle / "handoff.json").read_text())
    assert set(first["contract_files"]) - set(record["contract_files"]), "the second pins another version"
    committed = git(case.repo, "ls-tree", "-r", "--name-only", record["local_branch"]["commit"], "--", FOLDER).splitlines()
    assert committed == [f"{TARGET}/{name}" for name in record["contract_files"]]
    _, payload, _ = directive(case)
    assert [file["path"] for file in payload["contract_files"]] == committed
