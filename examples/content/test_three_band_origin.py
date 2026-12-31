"""The three-band example starts an independent, restorable Editorial history."""

import json
import re
import subprocess
import sys

import pytest

from tests.m2_support import assert_provenance, provenance_at, read_json
from tests.support import LibraryCase, ROOT, pointer_value
from tests.test_versions_assets import expected_hash

PAPER = "/style/color/paper/$value"
INK = "/style/color/ink/$value"


def render_example(root):
    library = LibraryCase(root, root / "library", root / "workspace")
    # The example clears PYTHONPATH. Expose this checkout's real console entry point.
    cli = root.parent / "kinbase-design"
    cli.write_text(f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {str(ROOT)!r})\n"
                   "from kinbase_design.cli import main\nraise SystemExit(main())\n")
    cli.chmod(0o700)
    result = subprocess.run(
        [sys.executable, ROOT / "examples/content/render-three-band.py", "--out", root],
        cwd=ROOT, env=library.environment({"PATH": str(cli.parent)}),
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    manifest = read_json(root / "page/adaptive.json")
    _, parent, child = [manifest["languages"][band["slot"]] for band in manifest["bands"]]
    assert (parent["id"], child["id"]) == ("lantern", "editorial")
    return library, parent, child["version"]


@pytest.fixture
def reef(tmp_path):
    return render_example(tmp_path / "reef")


def transitions(history):
    return [(entry["sequence"], entry["before"], entry["after"]) for entry in history["revisions"]]


def revise_ink(library, version):
    return library.json("revise-language", "editorial", "--changes", json.dumps({INK: "#203040"}),
                        "--reason", "Cool the ink", "--expected-version", version)


def test_editorial_starts_with_one_creation_revision(reef):
    library, _, version = reef
    history = library.json("language-history", "editorial")
    assert history["current"] == version == expected_hash(library.read("editorial"))
    assert transitions(history) == [(1, None, version)]
    assert history["legacy_versions"] == []


def test_summary_identifies_the_middle_band_and_its_version(tmp_path):
    library, parent, _ = render_example(tmp_path / "dune")
    summary = library.read("editorial")["provenance"]["method"]
    assert parent["version"] == expected_hash(library.read(parent["id"]))
    assert parent["id"] in re.findall(r"[a-z0-9-]+", summary.lower())
    assert parent["version"] in re.findall(r"\b[0-9a-f]{64}\b", summary)


def test_versioned_provenance_separates_lighter_paper_from_inherited_ink(reef):
    library, parent, version = reef
    lantern = library.read(parent["id"])
    root = library.path("editorial").parent
    snapshot = read_json(root / "versions" / (version + ".json"))
    assert expected_hash(snapshot) == version
    assert pointer_value(snapshot, PAPER) == "#fefefe" != pointer_value(lantern, PAPER)
    assert pointer_value(snapshot, INK) == pointer_value(lantern, INK) == "#2b2118"
    records = read_json(root / "provenance" / (version + ".json"))
    assert_provenance(snapshot, records, shared=True)
    paper = provenance_at(records, PAPER)
    ink = provenance_at(records, INK)
    assert paper["kind"] == "chosen" and paper["method"].strip()
    assert paper != lantern["provenance"] and paper != ink
    # Shipped Lantern has a summary but no versioned ink record.
    assert ink["kind"] == "inferred" or ink == lantern["provenance"]


def test_ink_edit_follows_the_creation_revision(reef):
    library, _, version = reef
    edit = revise_ink(library, version)
    current = library.read("editorial")
    assert pointer_value(current, INK) == "#203040"
    history = library.json("language-history", "editorial")
    assert edit["revision"] == 2 and edit["previous"] == version
    assert history["current"] == edit["version"] == expected_hash(current) != version
    assert transitions(history) == [(1, None, version), (2, version, edit["version"])]


def test_restore_appends_revision_three_and_preserves_lantern_history(tmp_path):
    shipped = LibraryCase(tmp_path, ROOT / "library", tmp_path / "workspace")
    original = shipped.json("language-history", "lantern")
    library, parent, version = render_example(tmp_path / "reef")
    assert library.json("language-history", parent["id"]) == original
    edit = revise_ink(library, version)
    previous = library.json("language-history", "editorial")["revisions"]
    assert library.json("language-history", parent["id"]) == original
    restored = library.json("restore-language", "editorial", version,
                            "--reason", "Return to the original ink", "--expected-version", edit["version"])
    history = library.json("language-history", "editorial")
    assert restored["revision"] == 3 and restored["previous"] == edit["version"]
    assert history["current"] == restored["version"] == version
    assert pointer_value(library.read("editorial"), INK) == "#2b2118"
    assert history["revisions"][:-1] == previous
    assert transitions(history) == [
        (1, None, version), (2, version, edit["version"]), (3, edit["version"], version)]
    assert history["revisions"][-1]["restored_from"] == version
    assert library.json("language-history", parent["id"]) == original
