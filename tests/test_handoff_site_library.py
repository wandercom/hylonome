"""The committed hand-off can be checked with nothing but the site.

Written with the implementation, so this is not the independent Tester's evidence. The design
library is moved away before a clone of the branch is read. No browser runs here: what the check
renders is the `browser` selection's subject.
"""
import hashlib
import json
import re
import shlex
from types import SimpleNamespace

import pytest

from kinbase_design.export import handoff
from kinbase_design.language import validate
from kinbase_design.language.versions import mint
from kinbase_design.render import build_preview
from kinbase_design.verify import load_reference
from kinbase_design.vocabulary import load
from tests.m4_support import git, inventory_check, inventory_document, site_repository
from tests.test_versions_assets import expected_hash

TARGET = "design/theme bundle"
PINNED = TARGET + "/kinbase-design/library"


def snapshot(root):
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*") if path.is_file()}


@pytest.fixture
def site(library, language, tmp_path):
    repo = site_repository(tmp_path)
    inventory_check(library, repo, inventory_document(), accepted=True)
    git(repo, "add", "kinbase-design.inventory.json")
    git(repo, "commit", "-m", "Declare the site's inventory")
    return repo


def apply(library, language, repo, **options):
    options = {"target_dir": TARGET, "branch": True, **options}
    result = handoff.apply(library.library, library.workspace, language["id"], repo, "generic", **options)
    bundle = library.workspace / "handoffs" / result["handoff"]
    return SimpleNamespace(bundle=bundle, record=json.loads((bundle / "handoff.json").read_text()),
                           task=(bundle / "TASK.md").read_text(), branch=result["branch"])


def clone(repo, case, destination):
    git(repo, "clone", "--quiet", "--branch", case.branch["branch"], repo, destination)
    return destination / PINNED


@pytest.mark.parametrize("assets", [True, False], ids=["with-assets", "without-assets"])
def test_a_clone_holds_exactly_what_the_pinned_version_needs(library, language, site, tmp_path, assets):
    if not assets:
        language["assets"] = {}
        for component in language["components"].values():
            component["assets"] = {}
        library.write(language)
    before = snapshot(library.library)
    version = expected_hash(language)
    assert f"languages/{language['id']}/versions/{version}.json" not in before, "the version must never have been minted"
    case = apply(library, language, site)
    assert snapshot(library.library) == before
    pinned = clone(site, case, tmp_path / "clone")
    library.library.rename(tmp_path / "moved-away")
    files = snapshot(pinned)
    held = {variant["file"] for asset in language["assets"].values() for variant in asset["variants"].values()}
    assert bool(held) is assets
    vocabulary = language["vocabulary"]
    assert set(files) == {f"languages/{language['id']}/versions/{version}.json", f"vocabulary/{vocabulary}/vocabulary.json",
                          f"vocabulary/{vocabulary}/samples.json", *(f"languages/{language['id']}/assets/{name}" for name in held)}
    for name, data in files.items():
        if "/versions/" in name:
            assert hashlib.sha256(data).hexdigest() == version
        else:
            assert data == before[name]
    identity, document, found = load_reference(pinned, f"{language['id']}@{version}")
    assert found == version and validate(pinned, identity, document)["accepted"]
    assert load(pinned, vocabulary)["version"] == vocabulary
    # What `verify` renders as its own reference needs the same files and no others.
    build_preview(pinned, identity, tmp_path / "preview", document=document)


def test_the_committed_version_has_the_bytes_that_mint_writes(library, language, site, tmp_path):
    pinned = clone(site, apply(library, language, site), tmp_path / "clone")
    mint(library.library, language["id"])
    name = f"languages/{language['id']}/versions/{expected_hash(language)}.json"
    assert (pinned / name).read_bytes() == (library.library / name).read_bytes()


def test_the_check_command_names_the_library_from_the_sites_root(library, language, site):
    case = apply(library, language, site, verify_pages=["http://localhost:3000/checkout"])
    command = re.search(r"--repo CANDIDATE -- (.+)", case.task)[1]
    contract = git(site, "show", f"{case.branch['commit']}:{TARGET}/kinbase-design/CONTRACT.md")
    assert f"```sh\n{command}\n```" in contract
    assert shlex.split(command) == ["kinbase-design", "verify", case.record["language"], "--page", "http://localhost:3000/checkout",
                                    "--inventory", "kinbase-design.inventory.json", "--library", PINNED]
    old = {**case.record, "contract_files": [name for name in case.record["contract_files"] if "/library/" not in name]}
    assert handoff.verify_command(old) == command.removesuffix(" --library " + shlex.quote(PINNED))
    del old["contract_files"]
    assert "--library" not in handoff.verify_command(old)


def test_without_a_branch_the_library_is_only_in_the_bundle(library, language, site):
    case = apply(library, language, site, branch=False)
    names = [name for name in case.record["contract_files"] if name.startswith("kinbase-design/library/")]
    assert names and all((case.bundle / "contract" / name.removeprefix("kinbase-design/")).is_file() for name in names)
    assert {"contract/" + name.removeprefix("kinbase-design/") for name in names} <= set(case.record["files"])
    assert git(site, "status", "--porcelain") == "" and git(site, "branch", "--list") == "* main"


@pytest.mark.parametrize("edit", ["before-the-export", "after-the-export", "undone-after-the-export"])
def test_an_edit_during_apply_hands_nothing_over(library, language, site, monkeypatch, edit):
    original, real = library.path(language["id"]).read_bytes(), handoff.export_files

    def change():
        language["style"]["color"]["ink"]["$value"] = "#654321"
        library.write(language)

    def interrupted(*args, **kwargs):
        if edit != "after-the-export":
            change()
        files = real(*args, **kwargs)
        if edit == "after-the-export":
            change()
        elif edit == "undone-after-the-export":
            library.path(language["id"]).write_bytes(original)
        return files

    monkeypatch.setattr(handoff, "export_files", interrupted)
    with pytest.raises(ValueError, match="^The language changed during Apply; run it again$"):
        apply(library, language, site)
    assert git(site, "branch", "--list") == "* main"
    assert not list((library.workspace / "handoffs").glob("*"))
