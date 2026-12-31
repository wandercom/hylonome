"""B12: Apply needs a before and injected image for each requested page and width."""

from io import BytesIO
import json
from pathlib import Path
import re
import subprocess

import pytest
from PIL import Image

from kinbase_design.artifacts.capture_output import publish_capture
from kinbase_design.export import handoff, screenshots
from tests.m2_support import confined, read_json
from tests.m4_support import inventory_document
from tests.test_inventory_background_bindings import init_repository, library
from tests.test_m5_reapply_withdrawal import command

MAP = "https://grove.test/map"
EAST = "https://grove.test/east"
WEST = "https://grove.test/west"
TRAIL = "https://grove.test/trail"
POND = "https://grove.test/pond"
DEFAULT_WIDTHS = (320, 768, 1280)


def screenshot(width, color):
    data = BytesIO()
    Image.new("RGB", (width, 900), color).save(data, format="PNG")
    return data.getvalue()


def stored_capture(workspace, views_by_url, problems, injected):
    files = {}
    pages = []
    for number, (url, widths) in enumerate(views_by_url.items(), 1):
        name = f"page-{number}"
        views = []
        queries = ["(min-width: 640px)"] if 640 in widths else []
        for width in widths:
            prefix = f"{name}/{width}"
            view = {"width": width, "dom": prefix + ".html", "data": prefix + ".json",
                    "screenshot": prefix + ".png"}
            files[view["dom"]] = b"<main>Grove</main>"
            files[view["data"]] = json.dumps({"media_queries": queries}).encode()
            files[view["screenshot"]] = screenshot(width, (170, 50, number))
            if injected:
                view["injected"] = prefix + "-injected.png"
                files[view["injected"]] = screenshot(width, (30, 120, number))
            views.append(view)
        pages.append({"id": name, "url": url, "views": views})
    return publish_capture(workspace, files, pages, problems, [])


@pytest.fixture
def apply_capture(library, language, tmp_path, monkeypatch):
    site = tmp_path / "site"
    init_repository(site)
    (site / "kinbase-design.inventory.json").write_text(json.dumps(inventory_document()))
    monkeypatch.chdir(library.project)
    # Run the real repository checks without a deadline in this fixture.
    monkeypatch.setattr(handoff, "APPLY_GIT_TIMEOUT_SECONDS", None)

    def run(views_by_url, *, adapter="generic", problems=(), code=2, injected=True, missing_image=None):
        # Replay only the browser boundary. Apply reads the real immutable bundle.
        capture = stored_capture(library.workspace, views_by_url, problems, injected)
        if missing_image:
            width, member = missing_image
            source = library.workspace / "artifacts" / capture["artifact"]
            page, = read_json(source / "capture.json")["pages"]
            view, = (item for item in page["views"] if item["width"] == width)
            confined(source, view[member]).unlink()
        monkeypatch.setattr(screenshots, "run_job", lambda module, job: capture)
        pages = [arg for url in views_by_url for arg in ("--page-url", url)]
        result = command(library, "apply", language["id"], "--site", site, "--adapter", adapter, *pages, code=code)
        if code:
            assert not list((library.workspace / "handoffs").glob("*"))
        if missing_image:
            assert view[member] in result["error"]
        return result

    return run


def assert_missing(error, *expected):
    # Accept grouped widths in either order, but keep each width with its own URL.
    parts = re.split(r"(https://grove\.test/[a-z]+)", error)

    def reported(groups):
        return {(url, int(width)) for url, group in zip(parts[1::2], groups)
                for width in re.findall(r"(?<!\d)\d{3,4}(?!\d)", group)}

    assert set(expected) in (reported(parts[2::2]), reported(parts[:-1:2])), error


@pytest.mark.parametrize("delayed", [False, True], ids=["normal", "delayed"])
def test_apply_setup_without_vocabulary_deadline(request, monkeypatch, delayed):
    run = subprocess.run

    def run_command(command, **kwargs):
        # Model the vocabulary lookup outlasting a deadline without sleeping.
        if delayed and "vocabulary" in command and kwargs.get("timeout") is not None:
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return run(command, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "run", run_command)
        apply_capture = request.getfixturevalue("apply_capture")
    result = apply_capture({MAP: (320, 1280)})
    assert_missing(result["error"], (MAP, 768))


@pytest.mark.parametrize("delay", [29, 31])
def test_apply_capture_fixture_without_git_deadline(apply_capture, monkeypatch, delay):
    run = subprocess.run

    def run_command(command, **kwargs):
        # Model a suspended rev-parse without waiting on the clock.
        timeout = kwargs.get("timeout")
        if command[0] == "git" and "rev-parse" in command and timeout is not None and delay > timeout:
            raise subprocess.TimeoutExpired(command, timeout)
        return run(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", run_command)
    result = apply_capture({MAP: (320, 1280)})
    assert_missing(result["error"], (MAP, 768))


def test_apply_refuses_map_without_the_middle_width(apply_capture):
    result = apply_capture({MAP: (320, 1280)})
    assert_missing(result["error"], (MAP, 768))


def test_apply_reports_missing_320_only_for_west(apply_capture):
    problem = {"page": "page-2", "width": 320, "message": "Screenshot failed"}
    result = apply_capture({EAST: DEFAULT_WIDTHS, WEST: (768, 1280)}, problems=[problem])
    assert_missing(result["error"], (WEST, 320))


def test_apply_reports_every_missing_page_and_width_together(apply_capture):
    result = apply_capture({EAST: (320,), WEST: (768, 1280)})
    assert_missing(result["error"], (EAST, 768), (EAST, 1280), (WEST, 320))


def test_discovered_trail_width_cannot_replace_a_configured_width(apply_capture):
    result = apply_capture({TRAIL: (320, 640, 1280)})
    assert_missing(result["error"], (TRAIL, 768))


def test_tailwind_apply_requires_the_configured_pond_width(library, apply_capture):
    (library.project / "kinbase-design.toml").write_text("[ingest]\nwidths = [375, 900]\n")
    result = apply_capture({POND: (900,)}, adapter="dtcg-tailwind")
    assert_missing(result["error"], (POND, 375))


def test_apply_reports_all_widths_when_a_requested_page_has_no_views(apply_capture):
    problems = [{"page": "page-2", "width": width, "message": "Navigation failed"} for width in DEFAULT_WIDTHS]
    result = apply_capture({EAST: DEFAULT_WIDTHS, WEST: ()}, problems=problems)
    assert_missing(result["error"], (WEST, 320), (WEST, 768), (WEST, 1280))


def test_apply_lists_failed_discovered_width_only_in_warnings(apply_capture):
    # A media query can add 640 before the injected preview fails at every width.
    problems = [{"page": "page-1", "width": width, "message": "Injected preview failed"}
                for width in (*DEFAULT_WIDTHS, 640)]
    result = apply_capture({TRAIL: ()}, problems=problems)
    missing, _, warnings = result["error"].partition("\n")
    assert_missing(missing, (TRAIL, 320), (TRAIL, 768), (TRAIL, 1280))
    assert "640" not in missing
    assert "640" in warnings


def test_ordinary_capture_without_injected_previews_cannot_be_handed_off(apply_capture):
    result = apply_capture({MAP: DEFAULT_WIDTHS}, injected=False)
    assert result["error"]
    assert_missing(result["error"], (MAP, 320), (MAP, 768), (MAP, 1280))


@pytest.mark.parametrize("member", ["screenshot", "injected"])
def test_apply_refuses_a_stored_pair_with_a_missing_image(apply_capture, member):
    result = apply_capture({MAP: DEFAULT_WIDTHS}, missing_image=(768, member))
    assert result["error"]


def test_apply_keeps_discovered_pairs_and_unrelated_capture_warnings(library, apply_capture):
    views = {EAST: (*DEFAULT_WIDTHS, 640), WEST: DEFAULT_WIDTHS}
    warning = {"page": "page-1", "width": 320, "message": "An image did not load"}
    result = apply_capture(views, problems=[warning], code=0)
    bundle = Path(result["bundle"])
    capture = read_json(bundle / "handoff.json")["screenshots"]
    source = library.workspace / "artifacts" / capture["artifact"]
    original = read_json(source / "capture.json")
    assert capture["problems"] == original["problems"]
    assert [problem["message"] for problem in capture["problems"]] == [warning["message"]]
    expected = {(url, width) for url, widths in views.items() for width in widths}
    assert {(pair["url"], pair["width"]) for pair in capture["pairs"]} == expected
    assert len(capture["pairs"]) == len(expected)
    originals = {(page["url"], view["width"]): view for page in original["pages"] for view in page["views"]}
    for pair in capture["pairs"]:
        view = originals[pair["url"], pair["width"]]
        for stage, member in (("before", "screenshot"), ("after", "injected")):
            assert confined(bundle, pair[stage]).read_bytes() == confined(source, view[member]).read_bytes()


def test_tailwind_apply_accepts_complete_custom_widths_without_defaults(library, apply_capture):
    (library.project / "kinbase-design.toml").write_text("[ingest]\nwidths = [375, 900]\n")
    result = apply_capture({POND: (375, 900)}, adapter="dtcg-tailwind", code=0)
    capture = read_json(Path(result["bundle"]) / "handoff.json")["screenshots"]
    assert {(pair["url"], pair["width"]) for pair in capture["pairs"]} == {(POND, 375), (POND, 900)}
