"""The hand-off carries the pinned version, so its check runs where the build is checked.

SPEC §13 and B23/B24, through the CLI, real Git and a fresh clone without the design
library. Expected bytes come from the authored language, the source library and an
independent RFC 8785 hash.

Falsifiers: need the owner's library; commit the working copy, other versions, unused
assets or other vocabularies; rewrite a copied file; write into the design library;
print an absolute, unquoted or differing command; change the command of an old record;
hand over two versions after an edit during Apply; end the check with exit 2.
"""
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest
import rfc8785

from kinbase_design import vocabulary as vocabularies
from kinbase_design.cli import main
from kinbase_design.export import handoff
from kinbase_design.language import validate
from kinbase_design.verify import load_reference
from tests.m4_support import git, inventory_document, site_repository
from tests.support import FIXTURES, ROOT, package_asset
from tests.test_versions_assets import MEMBERS, expected_hash, mint

INVENTORY = "kinbase-design.inventory.json"
CHANGED = "The language changed during Apply; run it again"


@pytest.fixture
def harbor(library):
    shutil.copytree(ROOT / "library" / "languages" / "harbor", library.path("harbor").parent)
    return library.read("harbor")


@pytest.fixture
def site(library, tmp_path):
    library.command_env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0"})
    repo = site_repository(tmp_path)
    (repo / INVENTORY).write_text(json.dumps(inventory_document()))
    git(repo, "add", INVENTORY)
    git(repo, "commit", "-m", "Declare the site's inventory")
    return repo


def without_assets(library, document):
    document["assets"] = {}
    for component in document["components"].values():
        component["assets"] = {}
    library.write(document)


def crowd(library, document):
    """Put beside the pinned version all that must stay at home."""
    language = library.path(document["id"]).parent
    current = document["style"]["color"]
    name = next(key for key, value in current.items() if isinstance(value, dict) and str(value.get("$value", "")).startswith("#"))
    wanted = current[name]["$value"]
    current[name]["$value"] = "#010203"
    library.write(document)
    older = mint(library, document)
    current[name]["$value"] = wanted
    library.write(document)
    stray = language / "assets" / "sha256" / ("0" * 64)
    stray.parent.mkdir(parents=True, exist_ok=True)
    stray.write_bytes(b"an asset of no version")
    for path in (language / "provenance" / (expected_hash(document) + ".json"), language / "revisions.json",
                 library.library / "generated" / document["id"] / "checks" / "report.json"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}")
    shutil.copytree(ROOT / "library" / "languages" / "lantern", library.path("lantern").parent)
    # Valid JSON that no serializer would write again in the same way.
    for path in (library.library / "vocabulary" / document["vocabulary"]).glob("*.json"):
        path.write_bytes(path.read_bytes() + b" \n\t\n")
    return older


def library_files(library, document):
    """The files of one version by their path in a library, from the authored input."""
    version = {key: document.get(key, [] if key in {"overrides", "behaviors"} else {}) for key in MEMBERS}
    names = ["vocabulary/" + document["vocabulary"] + "/" + name for name in ("vocabulary.json", "samples.json")]
    names += ["languages/" + document["id"] + "/assets/" + detail["file"]
              for entry in document["assets"].values() for detail in entry["variants"].values()]
    return {"languages/" + document["id"] + "/versions/" + expected_hash(document) + ".json": rfc8785.dumps(version),
            **{name: (library.library / name).read_bytes() for name in names}}


def tree(root):
    return {path.relative_to(root).as_posix(): path.read_bytes() if path.is_file() else None for path in root.rglob("*")}


def files(root):
    return {name: data for name, data in tree(root).items() if data is not None}


def apply(library, document, repo, target="design", branch=True, page=None):
    args = ["apply", document["id"], "--site", repo, "--adapter", "generic"]
    args += ["--target-dir", target] if target else []
    args += ["--branch"] if branch else []
    args += ["--verify-page", page] if page else []
    result = library.json(*args, cwd=library.project, timeout=90)
    bundle = Path(result["bundle"])
    record = json.loads((bundle / "handoff.json").read_text())
    return SimpleNamespace(bundle=bundle, record=record, target=record["target_dir"], repo=repo,
                           reference=document["id"] + "@" + expected_hash(document),
                           branch=result["branch"] and result["branch"]["branch"])


def clone(case, tmp_path):
    copy = tmp_path / "fresh-clone"
    git(tmp_path, "clone", "--no-local", "--branch", case.branch, case.repo, copy)
    return copy


def commands(task, contract):
    """The check as each of the two files names it."""
    named = re.findall(r"^harness/endgame\.sh .* -- (kinbase-design verify .+)$", task, re.M)
    written = re.findall(r"^kinbase-design verify .+$", contract, re.M)
    assert len(named) == len(written) == 1, (named, written)
    return named[0], written[0]


def carried(root):
    assert root.is_dir(), ("The hand-off carries no library", str(root))
    return files(root)


def run_check(command, clone, tmp_path):
    """The command exactly as the contract prints it, from the clone's root."""
    words = shlex.split(command)
    assert words[:2] == ["kinbase-design", "verify"]
    environment = {key: value for key, value in os.environ.items() if not key.startswith("KINBASE_DESIGN_")}
    environment.update(PYTHONPATH=str(ROOT), KINBASE_DESIGN_WORKSPACE=str(tmp_path / "checker-workspace"))
    result = subprocess.run([sys.executable, "-m", "kinbase_design", *words[1:]], cwd=clone, env=environment,
                            capture_output=True, text=True, timeout=280)
    return result.returncode, json.loads(result.stdout), result.stderr


@pytest.mark.parametrize("assets", ["with-assets", "without-assets"])
def test_the_pinned_version_loads_in_a_clone_without_the_design_library(library, language, site, tmp_path, assets):
    if assets == "without-assets":
        without_assets(library, language)
    vocabulary = vocabularies.load(library.library, language["vocabulary"])
    case = apply(library, language, site)
    copy = clone(case, tmp_path)
    library.library.rename(tmp_path / "moved-away")
    pinned = copy / case.target / "kinbase-design" / "library"
    carried(pinned)
    identity, document, version = load_reference(pinned, case.reference)
    assert (identity, version) == (language["id"], expected_hash(language))
    assert expected_hash(document) == version
    report = validate(pinned, identity, document)
    assert report["accepted"] and not report["findings"], report
    assert vocabularies.load(pinned, document["vocabulary"]) == vocabulary


@pytest.mark.parametrize("kind", ["fixture", "fonts-and-images", "no-assets"])
def test_the_committed_library_has_exactly_the_files_of_the_version(library, language, harbor, site, tmp_path, kind):
    document = harbor if kind == "fonts-and-images" else language
    if kind == "fixture":
        # A second variant that no component uses is still named by the version.
        package_asset(library, document, "spare-mark", "logo", (FIXTURES / "viewbox-image.svg").read_bytes(), "dark")
    elif kind == "no-assets":
        without_assets(library, document)
    crowd(library, document)
    wanted = library_files(library, document)
    case = apply(library, document, site)
    committed = carried(clone(case, tmp_path) / case.target / "kinbase-design" / "library")
    assert committed.keys() == wanted.keys()
    assert committed == wanted
    assert carried(case.bundle / "contract" / "library") == wanted
    listed = {name for name in case.record["contract_files"] if name.startswith("kinbase-design/library/")}
    assert listed == {"kinbase-design/library/" + name for name in wanted}


def test_the_version_file_is_what_mint_writes_and_hashes_to_its_name(library, language, site, tmp_path):
    case = apply(library, language, site)
    versions = clone(case, tmp_path) / case.target / "kinbase-design" / "library" / "languages" / language["id"] / "versions"
    assert versions.is_dir(), "The hand-off carries no version"
    [file] = versions.iterdir()
    assert file.stem == case.reference.split("@")[1] == expected_hash(json.loads(file.read_bytes()))
    assert file.read_bytes() == mint(library, language).read_bytes()


def test_without_a_branch_the_library_is_only_in_the_bundle(library, language, site):
    before = git(site, "for-each-ref"), git(site, "worktree", "list")
    case = apply(library, language, site, branch=False)
    assert carried(case.bundle / "contract" / "library") == library_files(library, language)
    assert (git(site, "for-each-ref"), git(site, "worktree", "list")) == before
    assert git(site, "status", "--porcelain", "--ignored") == ""


@pytest.mark.parametrize("target", [None, "design", "design/theme bundle", "site's $(echo theme)"],
                         ids=["default", "plain", "space", "shell-characters"])
def test_task_and_contract_name_one_portable_command(library, language, site, target):
    case = apply(library, language, site, target=target, page="http://localhost:3000/a?b=1&c=2")
    committed = git(site, "show", f"{case.branch}:{case.target}/kinbase-design/CONTRACT.md")
    named, written = commands((case.bundle / "TASK.md").read_text(), committed)
    assert named == written == handoff.verify_command(case.record)
    words = shlex.split(named)
    assert words == ["kinbase-design", "verify", case.reference, "--page", "http://localhost:3000/a?b=1&c=2",
                     "--inventory", INVENTORY, "--library", case.target + "/kinbase-design/library"]
    assert not PurePosixPath(words[-1]).is_absolute()
    listed = git(site, "ls-tree", "--name-only", "-z", case.branch, words[-1] + "/").split("\0")
    assert {name.rsplit("/", 1)[-1] for name in listed if name} == {"languages", "vocabulary"}


@pytest.mark.parametrize("minted", [False, True], ids=["never-minted", "minted"])
def test_apply_leaves_the_design_library_as_it_was(library, language, site, minted):
    if minted:
        mint(library, language)
    before = tree(library.library)
    case = apply(library, language, site)
    assert tree(library.library) == before
    assert carried(case.bundle / "contract" / "library").keys() == library_files(library, language).keys()


def test_an_old_record_keeps_the_old_command(library, language, site):
    record = apply(library, language, site, target="design/theme bundle", page="dist/checkout.html").record
    old = f"kinbase-design verify {record['language']} --page dist/checkout.html --inventory {INVENTORY}"
    assert handoff.verify_command(record) == old + " --library 'design/theme bundle/kinbase-design/library'"
    names = [name for name in record["contract_files"] if not name.startswith("kinbase-design/library/")]
    for recorded in (names, [*names, "kinbase-design/library.md", "kinbase-design/markup/library/card.html"], []):
        assert handoff.verify_command({**record, "contract_files": recorded}) == old
    del record["contract_files"]
    assert handoff.verify_command(record) == old


def apply_here(library, site, capsys, *extra):
    capsys.readouterr()
    code = main(["apply", "tidal", "--site", str(site), "--adapter", "generic", "--target-dir", "design", *extra,
                 "--library", str(library.library), "--workspace", str(library.workspace)])
    return code, json.loads(capsys.readouterr().out)


def edit_during_export(library, language, monkeypatch, moment):
    """Save another colour while Apply prepares its export, once."""
    edited = json.loads(json.dumps(language))
    edited["style"]["color"]["ink"]["$value"] = "#0a0b0c"
    original, calls = handoff.export_files, []

    def export_files(*args, **kwargs):
        calls.append(moment)
        if len(calls) > 1:
            return original(*args, **kwargs)
        if moment != "after":
            library.write(edited)
        result = original(*args, **kwargs)
        library.write(language if moment == "during" else edited)
        return result

    monkeypatch.setattr(handoff, "export_files", export_files)
    return edited, calls


@pytest.mark.parametrize("branch", [True, False], ids=["branch", "bundle-only"])
@pytest.mark.parametrize("moment", ["before", "after"])
def test_an_edit_during_apply_hands_over_nothing(library, language, site, monkeypatch, capsys, moment, branch):
    monkeypatch.chdir(library.project)
    extra = ["--branch"] if branch else []
    refs, worktrees = git(site, "for-each-ref"), git(site, "worktree", "list", "--porcelain")
    with monkeypatch.context() as patch:
        edited, calls = edit_during_export(library, language, patch, moment)
        wanted = tree(library.library)
        code, result = apply_here(library, site, capsys, *extra)
    assert calls, "Apply didn't export through the wrapped function"
    assert (code, result) == (2, {"error": CHANGED})
    assert not list(library.workspace.rglob("handoff.json"))
    assert git(site, "for-each-ref") == refs, "A refused Apply left a branch"
    assert git(site, "worktree", "list", "--porcelain") == worktrees
    assert git(site, "status", "--porcelain") == ""
    # Only the edit itself is new in the design library.
    assert library.read() == edited
    assert tree(library.library).keys() == wanted.keys()
    # "Run it again" works, and hands over the edited version.
    code, result = apply_here(library, site, capsys, *extra)
    assert code == 0, result
    assert carried(Path(result["bundle"]) / "contract" / "library") == library_files(library, edited)


def test_an_edit_that_is_undone_during_apply_never_mixes_two_versions(library, language, site, monkeypatch, capsys):
    monkeypatch.chdir(library.project)
    with monkeypatch.context() as patch:
        edit_during_export(library, language, patch, "during")
        code, result = apply_here(library, site, capsys, "--branch")
    if code:
        assert (code, result) == (2, {"error": CHANGED})
        assert not list(library.workspace.rglob("handoff.json"))
        return
    bundle = Path(result["bundle"])
    exported = files(bundle / "export")
    assert all(b"#0a0b0c" not in data.lower() for data in exported.values()), "The export is of the undone edit"
    assert carried(bundle / "contract" / "library") == library_files(library, language)


def test_the_check_finds_its_language_in_the_clone(library, language, site, tmp_path):
    """Without a browser this still shows that nothing but the browser is missing."""
    case = apply(library, language, site, target="design/theme bundle", page="checkout.html")
    copy = clone(case, tmp_path)
    library.library.rename(tmp_path / "moved-away")
    (copy / "checkout.html").write_text('<!doctype html><html lang="en"><title>Checkout</title><p>Checkout</p></html>')
    command, _ = commands((case.bundle / "TASK.md").read_text(),
                          (copy / case.target / "kinbase-design" / "CONTRACT.md").read_text())
    code, result, _ = run_check(command, copy, tmp_path)
    if code == 2:
        assert result["error"].startswith("Verification unavailable: "), result
    else:
        assert result["language"] == case.reference


@pytest.mark.browser
@pytest.mark.browser_timeout(600)
def test_the_printed_check_decides_a_build_in_the_clone(library, harbor, site, tmp_path):
    case = apply(library, harbor, site, page="checkout.html")
    copy = clone(case, tmp_path)
    library.library.rename(tmp_path / "moved-away")
    command, _ = commands((case.bundle / "TASK.md").read_text(),
                          (copy / "design" / "kinbase-design" / "CONTRACT.md").read_text())

    def part(name):
        html = (copy / "design" / "kinbase-design" / "markup" / (name + ".html")).read_text()
        return html.replace('src="assets/', 'src="design/assets/')

    def build(extra):
        main_part = part("page-shell").replace("</main>", part("card") + part("form") + extra + "</main>")
        (copy / "checkout.html").write_text(
            '<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1"><title>Checkout</title>'
            '<link rel="stylesheet" href="design/tokens.css"><link rel="stylesheet" href="design/roles.css"></head><body>'
            + part("nav") + main_part + part("footer") + "</body></html>")

    build("")
    code, result, errors = run_check(command, copy, tmp_path)
    assert code == 0, (result, errors)
    assert result["accepted"] and result["language"] == case.reference
    build('<div style="background-color:#ffe6f7"><p>Limited offer</p></div>')
    code, result, errors = run_check(command, copy, tmp_path)
    assert code == 1, (result, errors)
    assert [finding["measured"]["value"] for finding in result["findings"]
            if finding["rule"] == "off-language-color" and finding["type"] == "violation"] == ["#ffe6f7"]
