"""B7: each visual choice must survive competing responsive treatments in its specimen."""

from copy import deepcopy
import json
import shutil

import pytest

from kinbase_design.ingest import render_questions
from kinbase_design.ingest.question_preview import expose
from kinbase_design.ingest.questions import apply_answer
from kinbase_design.language import resolve, validate
from tests.composition_support import language_for_content, scope_properties
from tests.content_browser_support import loaded_images
from tests.m2_support import confined, read_json
from tests.support import pointer_value

RATIO = "/components/card/slots/media/properties/aspect-ratio"
DISPLAY = "/components/form/properties/display"


@pytest.fixture
def document(library, language):
    return language_for_content(library, language)


def choice(document, values, *members):
    targets = [{"construct": construct, "pointer": pointer, "state": "default",
                "reason": "Compare responsive treatments"} for construct, pointer in members]
    current = pointer_value(document, targets[0]["pointer"])
    assert all(pointer_value(document, target["pointer"]) == current for target in targets)
    candidates = [{"id": f"candidate-{i}", "value": value} for i, value in enumerate(values, 1)]
    return {**targets[0], "id": "question-1", "targets": targets, "value": current, "candidates": candidates}


def specimen(library, document, question, value):
    vocabulary = library.json("vocabulary", "--vocabulary", document["vocabulary"])
    report = validate(library.library, document["id"], document, vocabulary)
    assert report["accepted"], report["findings"]
    original = deepcopy(document)
    targets = deepcopy(question["targets"])
    trial = deepcopy(document)
    apply_answer(trial, question, value)
    instances = [{"construct": t["construct"], "state": t["state"]} for t in question["targets"]]
    expose(document, trial, vocabulary, instances, question)
    assert document == original
    assert question["targets"] == targets
    return trial, vocabulary


def card_question(document, wide):
    scope_properties(document, "card.media").update({"aspect-ratio": "3 / 2", "object-fit": "cover"})
    document["overrides"] = [
        {"scope": "card.media@lg", "properties": {"aspect-ratio": wide}, "reason": "Wide image crop"}]
    return choice(document, ["3 / 2", "16 / 9"], ("card", RATIO))


@pytest.mark.parametrize("wide,ratio", [("1 / 1", "3 / 2"), ("2 / 1", "3 / 2"), ("2 / 1", "16 / 9")])
def test_base_card_ratio_survives_at_every_breakpoint(library, document, wide, ratio):
    question = card_question(document, wide)
    trial, vocabulary = specimen(library, document, question, ratio)
    for bp in (None, "md", "lg"):
        props = resolve(trial, vocabulary, "card.media", breakpoint=bp)["properties"]
        assert props["aspect-ratio"]["value"] == ratio, (bp, props)


@pytest.mark.parametrize("current", ["repeat(2, 1fr)", "1fr"], ids=["current", "changed"])
def test_collection_previews_the_addressed_middle_override(library, document, current):
    scope_properties(document, "collection.items").update({"display": "grid", "grid-template-columns": "1fr"})
    # Neither the first nor the last override owns the question.
    document["overrides"] = [
        {"scope": "collection.items", "properties": {"grid-template-columns": "1fr"}, "reason": "Stack"},
        {"scope": "collection.items@md", "properties": {"grid-template-columns": current},
         "reason": "Two columns at medium widths"},
        {"scope": "collection.items@lg", "properties": {"grid-template-columns": "repeat(3, 1fr)"},
         "reason": "Three columns at large widths"},
    ]
    question = choice(document, ["repeat(2, 1fr)", "1fr", "repeat(3, 1fr)"],
                      ("collection", "/overrides/1/properties/grid-template-columns"))
    trial, vocabulary = specimen(library, document, question, "repeat(2, 1fr)")
    for bp in (None, "md", "lg"):
        props = resolve(trial, vocabulary, "collection.items", breakpoint=bp)["properties"]
        assert props["display"]["value"] == "grid"
        assert props["grid-template-columns"]["value"].replace(" ", "") == "repeat(2,1fr)", (bp, props)


def test_base_form_choice_exposes_flex_across_widths(library, document):
    scope_properties(document, "form")["display"] = "grid"
    document["overrides"] = [
        {"scope": "form@lg", "properties": {"display": "block"}, "reason": "Wide form layout"}]
    question = choice(document, ["grid", "flex"], ("form", DISPLAY))
    trial, vocabulary = specimen(library, document, question, "flex")
    for bp in (None, "md", "lg"):
        props = resolve(trial, vocabulary, "form", breakpoint=bp)["properties"]
        assert props["display"]["value"] == "flex", (bp, props)


def test_grouped_current_choice_exposes_each_target_only(library, document):
    for construct in ("form", "search-bar", "gallery"):
        scope_properties(document, construct)["display"] = "grid"
    document["overrides"] = [
        {"scope": construct + "@lg", "properties": {"display": "block", "gap": "{space.small}"},
         "reason": "Wide layout"} for construct in ("form", "search-bar", "gallery")]
    question = choice(document, ["grid", "flex"], ("form", DISPLAY),
                      ("search-bar", "/components/search-bar/properties/display"))
    trial, vocabulary = specimen(library, document, question, "grid")
    for construct, display in (("form", "grid"), ("search-bar", "grid"), ("gallery", "block")):
        props = resolve(trial, vocabulary, construct, breakpoint="lg")["properties"]
        assert props["display"]["value"] == display, (construct, props)
        assert props["gap"]["value"] == "8px"


def render_card(library, document, wide):
    question = card_question(document, wide)
    root = library.workspace / "drafts" / "landscape"
    shutil.copytree(library.path(document["id"]).parent / "assets", root / "assets")
    document["id"] = root.name
    (root / "working.json").write_text(json.dumps(document))
    render_questions(library.library, library.workspace, root.name, [question])
    assert read_json(root / "working.json") == document
    stored, = read_json(root / "questions.json")
    assert stored["pointer"] == RATIO
    return root, stored


def image_ratio(page, root, candidate, width):
    assert candidate["preview_kind"] == "candidate"
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(confined(root, candidate["preview"]).as_uri())
    loaded_images(page)
    image = page.locator('[data-kd-slot="card.media"] img')
    assert image.is_visible()
    box = image.bounding_box()
    return box["width"] / box["height"]


@pytest.mark.browser
def test_current_card_image_is_landscape_at_320_despite_wide_square(library, document, page):
    root, question = render_card(library, document, "1 / 1")
    current, = [c for c in question["candidates"] if c["value"] == "3 / 2"]
    assert image_ratio(page, root, current, 320) == pytest.approx(3 / 2, abs=0.01)


@pytest.mark.browser
def test_distinct_card_proportions_remain_available_after_visual_comparison(library, document, page):
    root, stored = render_card(library, document, "2 / 1")
    assert stored["visual"], stored
    question, = library.json("questions", root.name)
    candidates = question["candidates"]
    assert [(c["id"], c["value"]) for c in candidates] == [
        ("candidate-1", "3 / 2"), ("candidate-2", "16 / 9")]
    assert len({c["preview_pixels"] for c in candidates}) == 2
    for width in (320, 1280):
        ratios = [image_ratio(page, root, candidate, width) for candidate in candidates]
        assert ratios == pytest.approx([3 / 2, 16 / 9], abs=0.01), (width, ratios)
