"""B8: value provenance follows the private original, even when its metadata survives."""

from copy import deepcopy
import json
from pathlib import Path
import shutil

import pytest

from kinbase_design.artifacts import import_bytes
from kinbase_design.artifacts.bundle import import_bundle
from kinbase_design.ingest.provenance import inspect_sources, shared, source
from kinbase_design.ingest.quantize import measurements
from tests.html_support import Document
from tests.m2_support import read_json
from tests.m4_kinbase_support import configure
from tests.support import FIXTURES, request
from tests.test_figma_adapter import png
from tests.test_m2_capture import tree_hashes
from tests.test_versions_assets import expected_hash

INK = "/style/ink/$value"
SPACE = "/style/space/small/$value"
TOKENS = {"ink": {"$type": "color", "$value": "#102a43"}}


def assert_erasure(library, pointer, record, artifact, filename):
    root = library.workspace / "artifacts" / artifact
    retained = tree_hashes(root)
    assert "metadata.json" in retained
    provenance = {pointer: deepcopy(record)}
    assert inspect_sources(library.workspace, provenance) == [
        {"pointer": pointer, **record, "status": "source available"}]
    assert provenance == {pointer: record}
    assert tree_hashes(root) == retained

    (root / filename).unlink()
    del retained[filename]
    assert inspect_sources(library.workspace, provenance) == [
        {"pointer": pointer, **record, "status": "source removed"}]
    assert provenance == {pointer: record}
    assert tree_hashes(root) == retained


def panel_status(app, target, pointer):
    response = request(app, target)
    assert response["status"] == 200
    page = Document(response["body"])
    row, = [item for item in page.all("li") if any(code.text() == pointer for code in item.all("code"))]
    status, = row.all("strong")
    return status.text()


def test_erased_token_original_keeps_its_saved_pointer(library, language, app, tmp_path, monkeypatch):
    path = tmp_path / "ink.json"
    path.write_text(json.dumps(TOKENS))
    artifact = library.json("import-artifact", "--file", path, "--kind", "dtcg")["artifact"]
    record = source(artifact, "json:/ink/$value")
    language["style"].update(read_json(path))
    library.write(language)
    root = library.path().parent / "provenance"
    root.mkdir()
    saved = root / (expected_hash(language) + ".json")
    saved.write_text(json.dumps(shared({INK: record})))
    configure(library, library.project / "no-such-kinbase", library.project)
    monkeypatch.chdir(library.project)

    assert panel_status(app, "/languages/tidal", INK) == "source available"
    assert_erasure(library, INK, record, artifact, "original")
    assert panel_status(app, "/languages/tidal", INK) == "source removed"
    assert read_json(saved) == {INK: source(artifact, "/ink/$value")}


def test_erased_figma_member_leaves_the_other_member_intact(library, tmp_path):
    export = tmp_path / "figma-export"
    export.mkdir()
    (export / "colors.json").write_text(json.dumps(TOKENS))
    shutil.copyfile(FIXTURES / "mark.svg", export / "mark.svg")
    artifact = library.json("import-artifact", "--file", export, "--kind", "figma-export")["artifact"]
    record = source(artifact, "member:colors.json#/ink/$value")
    assert_erasure(library, INK, record, artifact, "colors.json")
    root = library.workspace / "artifacts" / artifact
    assert (root / "mark.svg").read_bytes() == (export / "mark.svg").read_bytes()


def test_erased_screenshot_marks_the_whole_capture_removed(library):
    screenshot = "pages/pine/screen.png"
    capture = {"kind": "capture", "pages": [{"name": "pine", "widths": {"320": {"screenshot": screenshot}}}]}
    files = {"capture.json": json.dumps(capture).encode(), screenshot: png()}
    artifact = import_bundle(library.workspace, files, "capture")
    record = source(artifact, "selector:body; color; pine@320")
    assert_erasure(library, INK, record, artifact, screenshot)
    assert read_json(library.workspace / "artifacts" / artifact / "capture.json") == capture


def test_inferred_radius_needs_the_nested_image_even_with_an_intact_brief(library):
    brief = import_bytes(library.workspace, b"Use rounded corners.", "brief.txt", "brief")
    image = import_bytes(library.workspace, png(), "card.png", "image")
    estimate = {"kind": "inferred", "method": "Estimate corners", "inputs": [source(image, "page:original")]}
    record = {"kind": "inferred", "method": "Choose card radius",
              "inputs": [source(brief, "page:original"), estimate]}
    assert_erasure(library, "/style/radius/card/$value", record, image, "original")
    assert (library.workspace / "artifacts" / brief / "original").read_bytes() == b"Use rounded corners."


def test_draft_spacing_keeps_the_bare_id_of_an_erased_brief(library, language, app):
    brief = import_bytes(library.workspace, b"Allow generous spacing.", "brief.txt", "brief")
    record = {"kind": "inferred", "method": "Choose spacing", "inputs": [brief]}
    root = library.workspace / "drafts" / "spacing"
    shutil.copytree(library.path().parent / "assets", root / "assets")
    language["id"] = root.name
    (root / "working.json").write_text(json.dumps(language))
    state = {"mapping": "heuristic", "facts": measurements([]), "assets": [], "notes": [],
             "views": [], "references": [], "artifacts": [brief]}
    (root / "state.json").write_text(json.dumps(state))
    (root / "questions.json").write_text("[]")
    (root / "provenance.json").write_text(json.dumps({SPACE: record}))

    assert panel_status(app, "/ingest/drafts/spacing", SPACE) == "source available"
    assert_erasure(library, SPACE, record, brief, "original")
    assert panel_status(app, "/ingest/drafts/spacing", SPACE) == "source removed"
    assert read_json(root / "provenance.json")[SPACE]["inputs"] == [brief]


def test_kinbase_fact_needs_no_private_artifact(library):
    record = source("kinbase:fact-ink", "/kinbase-design/values/~1style~1ink~1$value")
    assert inspect_sources(library.workspace, {INK: record}) == [
        {"pointer": INK, **record, "status": "source"}]


@pytest.mark.parametrize("erased", [False, True])
def test_direct_and_inferred_references_share_one_availability_check(library, monkeypatch, erased):
    brief = import_bytes(library.workspace, b"Use dark ink.", "brief.txt", "brief")
    root = (library.workspace / "artifacts" / brief).resolve()
    if erased:
        (root / "original").unlink()
    status = "source removed" if erased else "source available"
    record = source(brief, "page:original")
    inferred = {"kind": "inferred", "method": "Choose spacing", "inputs": [brief, record]}
    checks = []
    stat = Path.stat

    def count_stat(path, *args, **kwargs):
        if path.parent == root:
            checks.append(path.name)
        return stat(path, *args, **kwargs)

    # Compare with a single reference so path resolution and validation can do their own checks.
    monkeypatch.setattr(Path, "stat", count_stat)
    inspect_sources(library.workspace, {INK: record})
    single = checks.copy()
    assert single
    checks.clear()
    entries = inspect_sources(library.workspace, {INK: record, SPACE: inferred})
    assert {entry["pointer"]: entry["status"] for entry in entries} == {INK: status, SPACE: status}
    assert checks == single
