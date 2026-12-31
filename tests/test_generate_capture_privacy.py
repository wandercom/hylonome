"""B6/B16: Generate packages captured originals only when independently supplied."""

from functools import partial
import hashlib
from io import BytesIO
import json
import subprocess

import pytest
from fontTools.ttLib import TTFont
from PIL import Image

from kinbase_design import generate
from kinbase_design.artifacts import import_bytes, import_file
from kinbase_design.artifacts.bundle import metadata
from kinbase_design.artifacts.capture_output import publish_capture
from kinbase_design.generate import resources
from tests import m3_support
from tests.m2_support import captured_artifact, confined, dereference, read_json
from tests.m3_support import candidate_directory, pair, start
from tests.m4_kinbase_support import configure
from tests.support import FIXTURES
from tests.test_figma_adapter import png
from tests.test_m2_capture import tree_hashes
from tests.test_versions_assets import make_font


@pytest.fixture(autouse=True)
def offline_generate(library, monkeypatch):
    configure(library, library.project / "no-such-kinbase", library.project)
    monkeypatch.chdir(library.project)
    # Keep the shared start and pair checks without their CLI deadline.
    monkeypatch.setattr(m3_support, "generate", partial(m3_support.generate, timeout=None))


def saved_capture(library, filename, data, kind="image"):
    """Publish the same private original and saved view as the capture worker, offline."""
    url = "https://pond.test/"
    original = import_bytes(library.workspace, data, filename, "asset")
    asset = {"artifact": original, "kind": kind, "url": url + filename, "filename": filename}
    view = {"width": 320, "dom": "page.html", "data": "page.json", "screenshot": "page.png"}
    page = {"id": "page-1", "url": url, "views": [view]}
    if kind == "font":
        styles = {"nodes": [], "font_faces": [{"family": "Pond Sans", "src": asset["url"]}]}
        markup = '<body style="font-family: Pond Sans">Pond</body>'
    else:
        styles = {"nodes": [], "candidates": [{"kind": kind, "url": asset["url"]}]}
        markup = f'<body><img src="{filename}"></body>'
    screenshot = BytesIO()
    Image.new("RGB", (320, 240), "white").save(screenshot, format="PNG")
    files = {"page.html": markup.encode(), "page.json": json.dumps(styles).encode(),
             "page.png": screenshot.getvalue()}
    output = publish_capture(library.workspace, files, [page], [], [asset])
    capture, _, document = captured_artifact(library, [url], output)
    assert not document["problems"]
    assert asset in metadata(library.workspace, capture)["details"]["assets"]
    return capture, original


def assert_not_packaged(root, manifest, data):
    digest = hashlib.sha256(data).hexdigest()
    files = {variant["file"] for asset in manifest.values() for variant in asset["variants"].values()}
    assert "sha256/" + digest not in files
    # An unreferenced copy also escapes when the entire assets directory is saved.
    assert digest not in tree_hashes(root).values()


def candidates(library, session, root):
    offered = pair(library, session, root)
    for side in ("a", "b"):
        directory = candidate_directory(library, session, offered[side])
        yield directory, read_json(directory / "working.json")


def test_captured_image_stays_out_of_session_manifest_bindings_and_files(library):
    fern = png()
    capture, original = saved_capture(library, "fern.png", fern)
    _, root, _ = start(library, artifacts=[capture])
    state = read_json(root / "session.json")
    assert state["artifacts"] == [capture]
    inputs = state["resources"]
    images = {name for name, asset in inputs["assets"].items() if asset["kind"] == "image"}
    assert images == {"sample-image"}
    assert inputs["bindings"]["image"] == "sample-image:primary"
    assert original not in inputs["origins"].values()
    assert_not_packaged(root, inputs["assets"], fern)
    assert (library.workspace / "artifacts" / original / "original").read_bytes() == fern


def test_captured_logo_leaves_sample_logo_in_both_candidates(library):
    reed = (FIXTURES / "mark.svg").read_bytes()
    capture, original = saved_capture(library, "reed-logo.svg", reed, "logo")
    session, root, _ = start(library, artifacts=[capture])
    inputs = read_json(root / "session.json")["resources"]
    assert inputs["bindings"]["logo"] == "sample-logo:primary"
    assert original not in inputs["origins"].values()
    assert_not_packaged(root, inputs["assets"], reed)
    for directory, document in candidates(library, session, root):
        assert document["components"]["nav"]["assets"]["logo"] == "sample-logo:primary"
        assert document["assets"]["sample-logo"]["kind"] == "logo"
        assert_not_packaged(directory, document["assets"], reed)


def body_fonts(document):
    return {emphasis: dereference(document["style"], role["font-family"])
            for emphasis, role in document["roles"]["body"].items()}


def test_captured_font_preserves_generated_body_families_and_stays_private(library, tmp_path):
    path = tmp_path / "pond-sans.ttf"
    make_font(path)
    with TTFont(path, recalcTimestamp=False) as font:
        for record in font["name"].names:
            record.string = record.toUnicode().replace("Fixture", "Pond").encode(record.getEncoding())
        font.save(path)
    with TTFont(path) as font:
        assert font["name"].getDebugName(1) == "Pond Sans"
    pond = path.read_bytes()
    capture, original = saved_capture(library, path.name, pond, "font")
    control, control_root, _ = start(library)
    session, root, _ = start(library, artifacts=[capture])
    inputs = read_json(root / "session.json")["resources"]
    assert original not in inputs["origins"].values()
    assert not inputs.get("font")
    assert_not_packaged(root, inputs["assets"], pond)
    expected = candidates(library, control, control_root)
    actual = candidates(library, session, root)
    for (directory, document), (_, baseline) in zip(actual, expected, strict=True):
        assert body_fonts(document) == body_fonts(baseline)
        assert_not_packaged(directory, document["assets"], pond)


@pytest.mark.parametrize("delayed", [False, True], ids=["normal", "delayed-derive"])
def test_direct_image_remains_bound_and_only_supplied_bytes_are_saved(
        library, tmp_path, monkeypatch, delayed):
    run = subprocess.run

    def run_command(command, **kwargs):
        # Model derive outlasting a test deadline without sleeping or timing the CLI.
        if delayed and "derive" in command and kwargs.get("timeout") is not None:
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return run(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", run_command)
    lake = png()
    supplied = import_bytes(library.workspace, lake, "lake.png", "image")
    buffer = BytesIO()
    Image.new("RGB", (4, 4), "#cad4d8").save(buffer, format="PNG")
    fog = buffer.getvalue()
    capture, original = saved_capture(library, "fog.png", fog)
    session, root, _ = start(library, artifacts=[supplied, capture])
    inputs = read_json(root / "session.json")["resources"]
    binding = inputs["bindings"]["image"]
    asset, variant = binding.split(":")
    assert inputs["origins"][asset] == supplied
    image = inputs["assets"][asset]["variants"][variant]
    assert confined(root / "assets", image["file"]).read_bytes() == lake
    assert original not in inputs["origins"].values()
    assert_not_packaged(root, inputs["assets"], fog)

    # Derive retains the real draft when Chromium is unavailable. Save it through the normal CLI.
    empty = tmp_path / "empty-playwright-installation"
    empty.mkdir()
    result = library.json("generate", "derive", session, "--language", "pond", cwd=library.project,
                          env={"PLAYWRIGHT_BROWSERS_PATH": str(empty)}, code=2, timeout=None)
    assert "draft retained" in result["error"]
    assert library.json("save-draft", "pond", cwd=library.project, timeout=None)["saved"]
    saved = library.read("pond")
    directory = library.path("pond").parent
    assert saved["components"]["listing-card"]["assets"]["media"] == binding
    detail = saved["assets"][asset]["variants"][variant]
    assert detail["file"] == "sha256/" + hashlib.sha256(lake).hexdigest()
    assert confined(directory / "assets", detail["file"]).read_bytes() == lake
    assert_not_packaged(directory, saved["assets"], fog)


@pytest.mark.parametrize("source", ["direct", "figma-export"])
def test_independently_supplied_capture_original_is_still_promoted(library, tmp_path, source):
    reed = (FIXTURES / "mark.svg").read_bytes()
    capture, original = saved_capture(library, "reed-logo.svg", reed, "logo")
    supplied = original
    if source == "figma-export":
        export = tmp_path / "design"
        export.mkdir()
        (export / "reed-logo.svg").write_bytes(reed)
        supplied = import_file(library.workspace, export, source)
    _, root, _ = start(library, artifacts=[capture, supplied])
    inputs = read_json(root / "session.json")["resources"]
    asset, variant = inputs["bindings"]["logo"].split(":")
    assert inputs["origins"][asset] == original
    assert inputs["assets"][asset]["kind"] == "logo"
    detail = inputs["assets"][asset]["variants"][variant]
    assert confined(root / "assets", detail["file"]).read_bytes() == reed


def test_captured_animated_gif_starts_session_without_attempting_promotion(library, monkeypatch):
    buffer = BytesIO()
    first = Image.new("RGB", (4, 4), "#126784")
    second = Image.new("RGB", (4, 4), "#77ccdd")
    first.save(buffer, format="GIF", save_all=True, append_images=[second], duration=100, loop=0)
    ripple = buffer.getvalue()
    with Image.open(BytesIO(ripple)) as image:
        assert image.format == "GIF" and image.n_frames == 2
    capture, original = saved_capture(library, "ripple.gif", ripple)

    # Catch an attempted promotion even if Generate suppresses the unsupported-format error.
    attempts = []
    promote = resources.promote

    def observe(library, workspace, language_id, artifact_id, *args, **kwargs):
        attempts.append(artifact_id)
        return promote(library, workspace, language_id, artifact_id, *args, **kwargs)

    monkeypatch.setattr(resources, "promote", observe)
    result = generate.start(library.library, library.workspace, "A quiet pond", [capture])
    root = library.workspace / "sessions" / result["session"]
    state = read_json(root / "session.json")
    assert state["artifacts"] == [capture]
    assert original not in attempts
    assert original not in state["resources"]["origins"].values()
    assert_not_packaged(root, state["resources"]["assets"], ripple)
