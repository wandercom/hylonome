"""M3: reopening a generated candidate repairs missing files at the original hash."""

import shutil

import pytest

from kinbase_design import generate
from tests.m2_support import confined, read_json
from tests.m3_support import candidate_directory, log_bytes
from tests.support import LibraryCase, request
from tests.test_generate_upload_detection import BRIEF, generate_app
from tests.test_m2_capture import tree_hashes
from tests.test_versions_assets import expected_hash


@pytest.fixture
def library(library):
    # Generate uses the newest available vocabulary. Keep the form sample on v7.
    root = library.project / "v7-library"
    shutil.copytree(library.library / "vocabulary" / "v7", root / "vocabulary" / "v7")
    return LibraryCase(library.project, root, library.workspace)


@pytest.fixture
def reading_room(library, generate_app):
    started = generate.start(library.library, library.workspace, BRIEF)
    root = library.workspace / "sessions" / started["session"]
    assert read_json(root / "session.json")["brief"] == BRIEF
    return root


def interview_shape(library, session):
    questions = generate.interview_samples(library.library, library.workspace, session)
    shape, = [question for question in questions if question["dimension"] == "shape"]
    # The selected baseline is shared by several questions. Use a shape alternative.
    return next(candidate for candidate in shape["candidates"] if not candidate["selected"])


def moodboard_palette(library, session):
    items = generate.moodboard(library.library, library.workspace, session)
    tile, = [item for item in items if item["id"] == "hue-family-1"]
    assert tile["specimen"] == "palette.html"
    return tile


def assert_served(app, url, original):
    response = request(app, url)
    assert response["status"] == 200, response["body"]
    assert response["body"] == original


def check_rebuild(app, library, root, reopen, filename):
    candidate = reopen(library, root.name)
    directory = candidate_directory(library, root.name, candidate)
    target = confined(directory, filename)
    original = target.read_bytes()
    assert original
    values = read_json(directory / "values.json")
    comparisons = {name: (directory / name).read_bytes() for name in ("sample.html", "swatch.html")}
    packaged = tree_hashes(directory / "assets" / "sha256")
    url = f"/generate/{root.name}/candidates/{directory.name}/{filename}"
    assert_served(app, url, original)
    target.unlink()
    assert (directory / "specimen.json").is_file()
    assert all((directory / name).is_file() for name in comparisons)
    assert tree_hashes(directory / "assets" / "sha256") == packaged

    reopened = reopen(library, root.name)
    assert reopened["hash"] == candidate["hash"]
    assert reopened["values"] == candidate["values"]
    assert target.is_file(), target
    assert candidate_directory(library, root.name, reopened) == directory
    assert read_json(directory / "values.json") == values
    for name, data in comparisons.items():
        assert (directory / name).read_bytes() == data
    assert target.read_bytes() == original
    assert_served(app, url, original)
    return directory


def test_interview_restores_stylesheet_at_the_same_url(generate_app, library, reading_room):
    check_rebuild(generate_app, library, reading_room, interview_shape, "language.css")


def test_moodboard_restores_hue_family_palette_at_the_same_hash(generate_app, library, reading_room):
    check_rebuild(generate_app, library, reading_room, moodboard_palette, "palette.html")


def test_interview_restores_shape_working_copy_matching_its_hash(generate_app, library, reading_room):
    directory = check_rebuild(generate_app, library, reading_room, interview_shape, "working.json")
    assert expected_hash(read_json(directory / "working.json")) == directory.name


def test_moodboard_restores_the_v7_form_sample(generate_app, library, reading_room):
    directory = check_rebuild(generate_app, library, reading_room, moodboard_palette, "form.html")
    assert read_json(directory / "working.json")["vocabulary"] == "v7"


def test_interview_restores_preview_logo_without_changing_sources_or_choices(
        generate_app, library, reading_room):
    session = reading_room.name
    offered = generate.pair(library.library, library.workspace, session)
    generate.choose(library.workspace, session, offered["pair"], "B")
    history = log_bytes(reading_room)
    assert history
    assets = tree_hashes(reading_room / "assets")
    originals = tree_hashes(library.workspace / "artifacts")
    logo = "assets/sample-logo-primary.svg"
    directory = check_rebuild(generate_app, library, reading_room, interview_shape, logo)
    document = read_json(directory / "working.json")
    variant = document["assets"]["sample-logo"]["variants"]["primary"]
    packaged = confined(directory / "assets", variant["file"])
    assert packaged.read_bytes() == (directory / logo).read_bytes()
    assert tree_hashes(reading_room / "assets") == assets
    assert tree_hashes(library.workspace / "artifacts") == originals
    assert log_bytes(reading_room) == history
