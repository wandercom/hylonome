"""B15: start Generate with a multipart upload and inspect the resulting private session."""

from io import BytesIO
import json
from zipfile import ZipFile

import pytest

from kinbase_design.language.tokens import Tokens
from tests.html_support import Document
from tests.m2_support import confined, dereference, read_json
from tests.m3_support import candidate_directory
from tests.m4_kinbase_support import configure
from tests.support import FIXTURES, multipart, request
from tests.test_figma_adapter import png
from tests.test_m2_capture import tree_hashes
from tests.test_versions_assets import make_font

BRIEF = "A small reading room"
LAKE = {"color": {"$type": "color", "cove": {"$value": "#126784"}}}


@pytest.fixture
def generate_app(library, monkeypatch):
    from kinbase_design.workbench import create_app

    # Start with only the public vocabulary and no external standards.
    configure(library, library.project / "no-such-kinbase", library.project)
    monkeypatch.chdir(library.project)
    return create_app(library.library, library.workspace)


def upload(app, filename, data, kind=""):
    fields = {"brief": BRIEF}
    if kind is not None:
        fields["kind"] = kind
    body, content_type = multipart(fields, filename, data, "application/octet-stream")
    return request(app, "/generate/start", "POST", body, content_type)


def start(app, library, filename, data, kind=""):
    before = tree_hashes(library.library)
    response = upload(app, filename, data, kind)
    assert response["status"] == 303, response["body"]
    session_file, = (library.workspace / "sessions").glob("*/session.json")
    state = read_json(session_file)
    assert state["id"] == session_file.parent.name
    assert response["headers"]["Location"] == f"/generate/{state['id']}/interview"
    assert state["brief"] == BRIEF
    assert tree_hashes(library.library) == before
    artifact, = state["artifacts"]
    return state, artifact


def assert_bound_asset(app, state, kind, data):
    resources = state["resources"]
    if kind == "font":
        asset = resources["font"]["asset"]
    else:
        asset, variant = resources["bindings"][kind].split(":")
        assert variant == "primary"
    assert resources["assets"][asset]["kind"] == kind
    response = request(app, f"/generate/{state['id']}/assets/{asset}")
    assert response["status"] == 200
    assert response["body"] == data


@pytest.mark.parametrize("filename, kind", [("lake.json", ""), ("lake.JsOn", None)])
def test_json_imports_as_a_palette_without_a_supplied_image(generate_app, library, filename, kind):
    state, artifact = start(generate_app, library, filename, json.dumps(LAKE).encode(), kind)
    folder = library.workspace / "artifacts" / artifact
    assert read_json(folder / "metadata.json")["kind"] == "dtcg"
    resources = state["resources"]
    assert resources["tokens"] == [{"artifact": artifact, "location": "", "tree": LAKE}]
    assert resources["colors"] == ["#126784"]
    assert artifact not in resources["origins"].values()
    images = {name for name, asset in resources["assets"].items() if asset["kind"] == "image"}
    assert images == {"sample-image"}


def test_omitted_kind_rebases_the_uppercase_json_alias_in_both_directions(generate_app, library):
    palette = {"color": {"$type": "color", "ink": {"$value": "#225544"},
                         "link": {"$value": "{color.ink}"}}}
    state, artifact = start(generate_app, library, "DUSK.TOKENS.JSON", json.dumps(palette).encode(), kind=None)
    assert read_json(library.workspace / "artifacts" / artifact / "metadata.json")["kind"] == "dtcg"
    session = state["id"]
    response = request(generate_app, f"/generate/{session}/pair")
    assert response["status"] == 200, response["body"]
    pair, = read_json(library.workspace / "sessions" / session / "session.json")["pairs"].values()
    for side in ("a", "b"):
        directory = candidate_directory(library, session, pair[side])
        style = read_json(directory / "working.json")["style"]
        assert style["source0"]["color"]["link"]["$value"] == "{source0.color.ink}"
        assert dereference(style, "{source0.color.link}") == "#225544"
        assert Tokens(style).evaluate("source0.color.link") == ("color", "#225544")


@pytest.mark.parametrize("filename, kind", [("tone.txt", ""), ("tone.TxT", None)])
def test_uploaded_brief_seeds_the_interview_and_stays_private(generate_app, library, filename, kind):
    state, artifact = start(generate_app, library, filename, b"formal", kind)
    assert state["resources"]["briefs"] == [{"artifact": artifact, "text": "formal"}]
    folder = library.workspace / "artifacts" / artifact
    assert read_json(folder / "metadata.json")["kind"] == "brief"
    assert (folder / "original").read_bytes() == b"formal"
    response = request(generate_app, f"/generate/{state['id']}/interview")
    assert response["status"] == 200, response["body"]
    page = Document(response["body"])
    for dimension, expected in (("formality", 0.85), ("shape", 2)):
        assert state["seeds"][dimension] == expected
        selected, = [field for field in page.all("input", name=dimension) if "checked" in field.attrs]
        assert json.loads(selected.attrs["value"]) == expected


@pytest.mark.parametrize("filename, kind", [("kit.zip", ""), ("kit.ZiP", None)])
def test_figma_zip_supplies_palette_and_image_and_keeps_the_archive(generate_app, library, filename, kind):
    tile = png()
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("frames/tones.json", json.dumps(LAKE))
        archive.writestr("frames/tile.png", tile)
    state, artifact = start(generate_app, library, filename, data.getvalue(), kind)
    resources = state["resources"]
    assert resources["tokens"] == [{"artifact": artifact, "location": "frames/tones.json", "tree": LAKE}]
    assert "#126784" in resources["colors"]
    assert_bound_asset(generate_app, state, "image", tile)
    artifacts = library.workspace / "artifacts"
    bundle = read_json(artifacts / artifact / "metadata.json")
    assert bundle["kind"] == "figma-export"
    original = bundle["details"]["original"]
    assert confined(artifacts, f"{original}/original").read_bytes() == data.getvalue()


def test_explicit_palette_takes_precedence_over_text_filename(generate_app, library):
    state, artifact = start(generate_app, library, "lake.txt", json.dumps(LAKE).encode(), kind="dtcg")
    assert state["resources"]["tokens"] == [{"artifact": artifact, "location": "", "tree": LAKE}]
    assert state["resources"]["briefs"] == []


@pytest.mark.parametrize("filename, kind, expected", [
    ("tile.png", "", "image"), ("tile.json.png", None, "image"), ("logo.png", None, "logo"),
    ("mark.svg", "", "logo"), ("mark.svg", "image", "image"),
])
def test_image_and_logo_uploads_keep_their_bindings_and_bytes(generate_app, library, filename, kind, expected):
    data = (FIXTURES / "mark.svg").read_bytes() if filename == "mark.svg" else png()
    state, _ = start(generate_app, library, filename, data, kind)
    assert_bound_asset(generate_app, state, expected, data)


def test_blank_kind_preserves_the_supplied_font(generate_app, library, tmp_path):
    font = tmp_path / "fixture.ttf"
    make_font(font)
    state, artifact = start(generate_app, library, font.name, font.read_bytes())
    assert state["resources"]["font"]["artifact"] == artifact
    assert_bound_asset(generate_app, state, "font", font.read_bytes())


def test_malformed_palette_reports_the_json_error(generate_app, library):
    response = upload(generate_app, "lake.json", b'{"color":')
    assert response["status"] == 400
    assert b"could not be read as JSON" in response["body"]
    assert not list((library.workspace / "sessions").glob("*/session.json"))


def test_empty_text_upload_reports_the_empty_artifact_error(generate_app, library):
    response = upload(generate_app, "tone.txt", b"")
    assert response["status"] == 400
    assert b"Artifact is empty" in response["body"]
    assert not list((library.workspace / "sessions").glob("*/session.json"))


def test_malformed_export_reports_the_archive_error(generate_app, library):
    response = upload(generate_app, "kit.zip", b"incomplete archive")
    assert response["status"] == 400
    assert b"Figma export upload must be a ZIP archive" in response["body"]
    assert not list((library.workspace / "sessions").glob("*/session.json"))
