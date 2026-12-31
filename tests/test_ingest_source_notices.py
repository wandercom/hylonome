"""B5: saved capture limits remain visible when drafting offline."""

from io import BytesIO
import json
import re

import pytest
from PIL import Image

from kinbase_design.artifacts import capture, runtime
from kinbase_design.artifacts.bundle import import_bundle
from kinbase_design.artifacts.capture_output import publish_capture
from kinbase_design.ingest import draft, summary
from kinbase_design.ingest.sources import collect
from tests.m2_support import captured_artifact, read_json
from tests.test_m2_capture import tree_hashes

TEXT_BOUND = "Some captured text exceeds the per-element text bound; the DOM original retains it"
LOAD_ACTIVE = "Initial page load remained active during media preparation"
MISSING_IMAGE = "1 visible images did not load within the capture bound"


def saved_capture(library, page, widths, note, *, visible=2, paragraph="A short walk.", problem=None):
    """Publish the worker's saved DOM, style samples and screenshot without visiting a URL."""
    url = "https://example.invalid/trail"
    styles = {"color": "#222222", "font-family": "system-ui", "font-size": "16px", "margin-top": "8px"}
    nodes = [{"tag": "body", "selector": "body", "parent": None, "styles": styles},
             {"tag": "p", "selector": "body > p:nth-of-type(1)", "parent": "body", "styles": styles,
              "text": paragraph[:4000], "directText": paragraph[:4000]}]
    markup = f"<p>{paragraph}</p>"
    if problem:
        markup += '<img src="/missing.png" width="32" height="32">'
        nodes.append({"tag": "img", "selector": "body > img:nth-of-type(1)", "parent": "body",
                      "styles": {}, "src": "https://example.invalid/missing.png", "box": [0, 32, 32, 32]})
    # Horizontal rules add visible elements without changing the text length.
    rules = visible - len(nodes)
    markup += "<hr>" * rules
    nodes.extend({"tag": "hr", "selector": f"body > hr:nth-of-type({i})", "parent": "body", "styles": {}}
                 for i in range(1, rules + 1))
    sampled = nodes[:600]
    stats = {"elements_visible": len(nodes), "elements_sampled": len(sampled),
             "elements_unsampled": len(nodes) - len(sampled)}
    data = {"nodes": sampled, "stats": stats, "notes": [note], "problems": [problem] if problem else []}
    files, views, problems = {}, [], []
    for width in widths:
        prefix = f"{page}/{width}"
        image = BytesIO()
        Image.new("RGB", (width, 64), "white").save(image, format="PNG")
        files[prefix + ".png"] = image.getvalue()
        files[prefix + ".html"] = f"<body>{markup}</body>".encode()
        files[prefix + ".json"] = json.dumps(data).encode()
        views.append({"width": width, "dom": prefix + ".html", "data": prefix + ".json",
                      "screenshot": prefix + ".png"})
        if problem:
            problems.append({"page": page, "width": width, "message": problem})
    pages = [{"id": page, "url": url, "views": views}]
    output = publish_capture(library.workspace, files, pages, problems, [])
    artifact, source, saved = captured_artifact(library, [url], output)
    notice, = saved["notes"]
    assert notice["message"] == note and notice["pages"] == [page] and notice["widths"] == widths
    assert [item["message"] for item in saved["problems"]] == data["problems"]
    return artifact, source


@pytest.fixture
def draft_captures(library, monkeypatch):
    monkeypatch.delenv("KINBASE_DESIGN_LLM_COMMAND", raising=False)

    def unavailable(module, job):
        assert module == "kinbase_design.ingest.question_preview"
        raise ValueError("Preview verification unavailable")

    # Only question previews may request a browser. A fresh capture would revisit the source.
    monkeypatch.setattr(runtime, "run_job", unavailable)
    monkeypatch.setattr(capture, "run_job", unavailable)

    def create(*captures):
        originals = [(source, tree_hashes(source)) for _, source in captures]
        root = library.workspace / "drafts" / "from-capture"
        report = draft(library.library, library.workspace, [artifact for artifact, _ in captures], root.name)
        assert report == read_json(root / "summary.json")
        for source, immutable in originals:
            assert tree_hashes(source) == immutable
        return root, report

    return create


@pytest.fixture
def draft_capture(library, draft_captures):
    def create(page, widths, note, **options):
        return draft_captures(saved_capture(library, page, widths, note, **options))

    return create


def capture_messages(report, count=1):
    assert report["accepted"]
    findings = [item for item in report["findings"] if item["rule"] == "ingest-capture"]
    assert len(findings) == count, findings
    assert all(item["type"] == "coverage" for item in findings), findings
    return [item["message"] for item in findings]


def assert_notice(message, page, widths, note):
    assert message.count(note) == 1, message
    assert re.search(rf"\b{page}\b", message), message
    # Capture review can put a single px after a comma-separated list of widths.
    groups = re.findall(r"\b(\d+(?:,\s*\d+)*)\s*px\b", message)
    assert sorted(int(width) for group in groups for width in group.split(",")) == widths, message


def test_sampling_limit_identifies_page_width_and_unsampled_count(draft_capture):
    note = "Element sampling limit reached; 17 elements unsampled"
    _, report = draft_capture("reed", [375], note, visible=617)
    message, = capture_messages(report)
    assert_notice(message, "reed", [375], note)


def test_saved_summary_explains_text_bound_and_retained_dom_original(draft_capture):
    root, _ = draft_capture("meadow", [768], TEXT_BOUND, paragraph="A" * 4001)
    message, = capture_messages(read_json(root / "summary.json"))
    assert_notice(message, "meadow", [768], TEXT_BOUND)


def test_active_load_during_media_preparation_is_coverage(draft_capture):
    _, report = draft_capture("fern", [320], LOAD_ACTIVE)
    message, = capture_messages(report)
    assert_notice(message, "fern", [320], LOAD_ACTIVE)


def test_repeated_sampling_limit_groups_both_widths_in_one_finding(draft_capture):
    note = "Element sampling limit reached; 12 elements unsampled"
    _, report = draft_capture("lake", [320, 1280], note, visible=612)
    message, = capture_messages(report)
    assert_notice(message, "lake", [320, 1280], note)


@pytest.mark.parametrize("page, widths", [("page-1", [375]), ("page-2", [768, 1280])])
def test_identical_notes_keep_each_capture_and_its_page_widths(library, draft_captures, page, widths):
    first = saved_capture(library, "page-1", [375], LOAD_ACTIVE)
    second = saved_capture(library, page, widths, LOAD_ACTIVE, paragraph="A different walk.")
    assert first[0] != second[0]
    root, initial = draft_captures(first, second)
    for report in (initial, summary(library.library, library.workspace, root.name)):
        messages = capture_messages(report, count=2)
        first_message, = [text for text in messages if first[0] in text]
        second_message, = [text for text in messages if second[0] in text]
        assert first_message != second_message
        assert_notice(first_message, "page-1", [375], LOAD_ACTIVE)
        assert_notice(second_message, page, widths, LOAD_ACTIVE)
        if page != "page-1":
            assert page not in first_message and "page-1" not in second_message


def test_repeated_input_artifact_only_reports_its_note_once(library, draft_captures):
    saved = saved_capture(library, "page-1", [375], LOAD_ACTIVE)
    _, report = draft_captures(saved, saved)
    assert len(report["views"]) == 1
    message, = capture_messages(report)
    assert_notice(message, "page-1", [375], LOAD_ACTIVE)


def test_notes_without_urls_group_widths_only_for_their_own_page(tmp_path):
    notes = [{"message": LOAD_ACTIVE, "pages": ["page-1"], "widths": [375]},
             {"message": LOAD_ACTIVE, "page": "page-2", "width": 768},
             {"message": LOAD_ACTIVE, "page": "page-1", "width": 320}]
    artifact = import_bundle(tmp_path, {}, "capture", {"pages": [], "notes": notes})
    problems = collect(tmp_path, [artifact])["problems"]
    assert len(problems) == 2
    for page, widths in [("page-1", [320, 375]), ("page-2", [768])]:
        problem, = [item for item in problems if item["pages"] == [page]]
        assert problem["widths"] == widths
        assert artifact in problem["message"]
        assert_notice(problem["message"], page, widths, LOAD_ACTIVE)


def test_missing_image_and_sampling_limit_survive_reopening(library, draft_capture):
    note = "Element sampling limit reached; 9 elements unsampled"
    root, initial = draft_capture("dune", [375], note, visible=609, problem=MISSING_IMAGE)
    reopened = summary(library.library, library.workspace, root.name)
    assert reopened == read_json(root / "summary.json")
    for report in (initial, reopened):
        messages = capture_messages(report, count=2)
        problem, = [message for message in messages if MISSING_IMAGE in message]
        notice, = [message for message in messages if note in message]
        assert problem != notice
        assert_notice(notice, "dune", [375], note)
