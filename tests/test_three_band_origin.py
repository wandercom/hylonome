"""The offline example forks Lantern at its exact presentation version."""

import json
import shlex
import shutil
import stat
import subprocess
import sys

import pytest

from tests.content_support import assert_portable, content_library
from tests.m2_support import assert_provenance, read_json
from tests.support import ROOT, LibraryCase, pointer_value
from tests.test_m2_capture import tree_hashes
from tests.test_versions_assets import expected_hash

INK = "/style/color/ink/$value"
PAPER = "/style/color/paper/$value"


def run_example(out, root=ROOT):
    library = LibraryCase(out, out / "library", out / "workspace")
    # The example clears PYTHONPATH before launching the CLI from its scratch directory.
    launcher = out.parent / "kinbase-design"
    launcher.write_text("#!/bin/sh\n"
                        f"export PYTHONPATH={shlex.quote(str(ROOT))}\n"
                        f'exec {shlex.quote(sys.executable)} -m kinbase_design "$@"\n')
    launcher.chmod(0o700)
    subprocess.run([sys.executable, root / "examples/content/render-three-band.py", "--out", out],
                   check=True, cwd=root, env=library.environment({"PATH": str(launcher.parent)}))
    bands = read_json(out / "page/adaptive.json")["languages"]
    assert bands["band-1"]["id"] == "lantern"
    assert bands["band-2"]["id"] == "editorial"
    return library, bands["band-1"]["version"], bands["band-2"]["version"]


@pytest.fixture
def reef(tmp_path):
    return run_example(tmp_path / "reef")


def assert_history(library, *versions):
    history = library.json("language-history", "editorial", timeout=None)
    entries = history["revisions"]
    assert [entry["sequence"] for entry in entries] == list(range(1, len(versions) + 1))
    assert [entry["before"] for entry in entries] == [None, *versions[:-1]]
    assert [entry["after"] for entry in entries] == list(versions)
    assert entries == read_json(library.path("editorial").with_name("revisions.json"))
    assert history["current"] == versions[-1] == expected_hash(library.read("editorial"))
    assert history["legacy_versions"] == []
    return entries


def assert_origin(library, version):
    method = library.read("editorial")["provenance"]["method"].lower()
    assert "lantern" in method and version in method
    assert "paper" in method and "light" in method


def assert_first_provenance(library, version, ink, evidence):
    root = library.path("editorial").parent
    snapshot = read_json(root / "versions" / f"{version}.json")
    assert expected_hash(snapshot) == version
    assert pointer_value(snapshot, PAPER) == "#fefefe"
    assert pointer_value(snapshot, INK) == ink
    path = root / "provenance" / f"{version}.json"
    assert path.is_file()
    records = read_json(path)
    assert_provenance(snapshot, records, shared=True)
    assert records[INK] == evidence
    paper = records[PAPER]
    assert paper["kind"] == "chosen"
    assert paper["method"].startswith("Visual choice ")
    # The example owns the choice. Its specific choice id is not prescribed.
    choice = paper["method"].removeprefix("Visual choice ").strip()
    assert choice not in {"", "revise-language", "restore", "asset"}


def revise_ink(library, original):
    receipt = library.json("revise-language", "editorial", "--changes", json.dumps({INK: "#203040"}),
                           "--expected-version", original, timeout=None)
    assert pointer_value(library.read("editorial"), INK) == "#203040"
    assert receipt["version"] != original
    return receipt["version"]


def test_reef_starts_with_one_editorial_creation_revision(reef):
    library, lantern, original = reef
    expected = read_json(ROOT / "library/languages/lantern/working.json")
    assert lantern == expected_hash(expected)
    expected["style"]["color"]["paper"]["$value"] = "#fefefe"
    assert original == expected_hash(expected)
    assert_history(library, original)


def test_dune_names_the_lantern_fork_point_and_lighter_paper(tmp_path):
    library, lantern, _ = run_example(tmp_path / "dune")
    assert lantern == expected_hash(library.read("lantern"))
    assert_origin(library, lantern)


def test_reef_chooses_paper_and_reports_missing_ink_evidence(reef):
    library, _, original = reef
    assert_first_provenance(library, original, "#2b2118", {
        "kind": "inferred", "method": "No prior recorded design evidence"})


def test_cove_inherits_only_matching_lantern_evidence_for_unchanged_ink(content_library, tmp_path):
    old = expected_hash(content_library.read("lantern"))
    records = content_library.path("lantern").parent / "provenance"
    records.mkdir(exist_ok=True)
    source = {"kind": "source", "artifact": "artifact-coral", "location": "/tokens/color"}
    stale = {**source, "artifact": "artifact-shell"}
    (records / f"{old}.json").write_text(json.dumps({"/style/color": stale}))
    content_library.json("revise-language", "lantern", "--changes",
                         json.dumps({INK: "#314253"}), timeout=None)
    updated = expected_hash(content_library.read("lantern"))
    assert updated != old
    (records / f"{updated}.json").write_text(json.dumps({"/style/color": source}))

    root = tmp_path / "inputs"
    shutil.copytree(ROOT / "examples/content", root / "examples/content")
    shutil.copytree(content_library.library, root / "library")
    library, lantern, original = run_example(tmp_path / "cove", root)
    assert lantern == updated
    assert_origin(library, updated)
    assert_first_provenance(library, original, "#314253", source)
    assert_history(library, original)
    published = library.path("editorial").parent / "provenance"
    assert {path.stem for path in published.glob("*.json")} == {original}


def test_reef_ink_revision_keeps_the_first_paper_choice(reef):
    library, _, original = reef
    records = library.path("editorial").parent / "provenance"
    first = read_json(records / f"{original}.json")
    edited = revise_ink(library, original)
    assert_history(library, original, edited)
    assert read_json(records / f"{edited}.json")[PAPER] == first[PAPER]


def test_reef_restore_preserves_first_provenance_and_lantern_history(reef):
    library, _, original = reef
    lantern = library.json("language-history", "lantern", timeout=None)
    records = library.path("editorial").parent / "provenance"
    before = tree_hashes(records)
    edited = revise_ink(library, original)
    assert library.json("language-history", "lantern", timeout=None) == lantern
    restored = library.json("restore-language", "editorial", original,
                            "--expected-version", edited, timeout=None)
    assert restored["version"] == original
    entries = assert_history(library, original, edited, original)
    assert entries[-1]["restored_from"] == original
    assert tree_hashes(records)[f"{original}.json"] == before[f"{original}.json"]
    assert library.json("language-history", "lantern", timeout=None) == lantern


def test_reef_keeps_approved_assets_and_a_private_offline_bundle(reef):
    library, _, _ = reef
    assert tree_hashes(library.path("editorial").parent / "assets") == tree_hashes(
        library.path("lantern").parent / "assets")
    page = library.project / "page"
    assert stat.S_IMODE(page.stat().st_mode) == 0o700
    assert_portable(page)
    manifest = read_json(page / "adaptive.json")
    files = tree_hashes(page)
    del files["adaptive.json"]
    assert files == manifest["files"]
    assert len({files[slot + "/language.css"] for slot in manifest["languages"]}) == 3
