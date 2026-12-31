"""Direct text in a contents slot can occupy several lines without a slot box."""
import pytest

from tests.composition_support import (language_for_content, content_fixture, open_content,
                                       scope_selector, scope_properties, assert_only_rule)
from tests.content_support import save_content
from tests.m1_support import findings, token
from tests.test_composition_measure_minimum import containing_column
from tests.test_composition_shipped import composition_report
from tests.test_composition_words_labels import word_layout

pytestmark = [pytest.mark.browser, pytest.mark.browser_timeout(420)]


def contents_fixture(library, language, source, scope, word, width):
    document = language_for_content(library, language)
    document["vocabulary"] = "v7"
    content = content_fixture(source, paragraph="Short note")
    if scope == "card.body":
        content["blocks"].append({"type": "collection", "title": "Notes",
                                  "items": [{"title": "One", "body": word}]})
        scope_properties(document, "collection.items").update({"display": "flex", "flex-direction": "column"})
    else:
        content["blocks"][0].update({"title": "Map", "body": word})
    save_content(source, content)
    scope_properties(document, scope)["display"] = "contents"
    room = token(document, "probe", "wordroom", "dimension", f"{width}px")
    scope_properties(document, scope.partition(".")[0] + "~content").update({
        "display": "block", "width": room, "max-width": room})
    return document


def observe_word(page, contract, scope, word, width):
    paragraph = page.locator(scope_selector(contract, scope))
    assert paragraph.count() == 1
    wrapper = scope_selector(contract, scope.partition(".")[0] + "~content")
    assert paragraph.evaluate("""(e, selector)=>e.localName==='p' && e.childElementCount===0
      && getComputedStyle(e).display==='contents' && getComputedStyle(e).fontSize==='16px'
      && e.parentElement.matches(selector)""", wrapper)
    observed = word_layout(paragraph)
    assert observed["text"] == word and observed["glyphs"] == len(word), observed
    assert observed["width"] == 0, observed
    observed["block_width"] = paragraph.evaluate("e=>e.parentElement.getBoundingClientRect().width")
    assert observed["block_width"] == width, observed
    column = containing_column(paragraph)
    assert column["kind"] == "main" and column["width"] > 240, column
    return observed, column["width"]


def assert_split(report, document, scope, viewport, observed, available, kind="violation"):
    assert_only_rule(report, "word-break", document, {scope}, (viewport,), kind=kind)
    assert not findings(report, "content-hidden", scope), report
    finding, = findings(report, "word-break")
    measured = finding["measured"]
    assert measured["word"] == observed["text"], finding
    assert measured["line_boxes"] == observed["lines"], finding
    assert measured["block_width"] == observed["block_width"], finding
    assert measured["available_width"] == pytest.approx(available, abs=0.05), finding
    # Individual glyph ranges include subpixel rounding at each character boundary.
    assert measured["word_width"] == pytest.approx(observed["totalWidth"], rel=0.01), finding
    return measured


def test_visible_split_targets_the_boxless_hero_body(library, language, tmp_path, page):
    source = tmp_path / "content.json"
    word = "Meadowbrook27"
    document = contents_fixture(library, language, source, "hero.body", word, 64)
    contract = open_content(library, document, source, tmp_path / "page", page, width=375)
    observed, available = observe_word(page, contract, "hero.body", word, 64)
    assert observed["lines"] > 1 and 64 < observed["totalWidth"] < available, observed
    report = composition_report(library, document["id"], tmp_path / "check", source, widths=(375,))
    assert_split(report, document, "hero.body", 375, observed, available)


def test_desktop_only_split_keeps_the_smallest_viewport_column(library, language, tmp_path, page):
    source = tmp_path / "content.json"
    word = "Mossbridge234"
    document = contents_fixture(library, language, source, "hero.body", word, 240)
    narrow = token(document, "probe", "wordnarrow", "dimension", "64px")
    document["overrides"] = [{"scope": "hero~content@lg", "reason": "Narrow the wrapper only at desktop",
                              "properties": {"width": narrow, "max-width": narrow}}]
    contract = open_content(library, document, source, tmp_path / "page", page, width=375)
    small, available = observe_word(page, contract, "hero.body", word, 240)
    assert small["lines"] == 1 and small["totalWidth"] < 240, small
    page.set_viewport_size({"width": 1280, "height": 900})
    large, desktop = observe_word(page, contract, "hero.body", word, 64)
    assert large["lines"] > 1 and desktop > available, (large, desktop, available)
    report = composition_report(library, document["id"], tmp_path / "check", source, widths=(375, 1280))
    measured = assert_split(report, document, "hero.body", 1280, large, available)
    assert measured["smallest_word_width"] == pytest.approx(small["totalWidth"], rel=0.01), measured


def test_oversized_contents_word_needs_review(library, language, tmp_path, page):
    source = tmp_path / "content.json"
    word = "W" * 300
    document = contents_fixture(library, language, source, "hero.body", word, 240)
    contract = open_content(library, document, source, tmp_path / "page", page, width=375)
    observed, available = observe_word(page, contract, "hero.body", word, 240)
    assert observed["lines"] > 1 and observed["totalWidth"] > available, observed
    report = composition_report(library, document["id"], tmp_path / "check", source, widths=(375,))
    assert_split(report, document, "hero.body", 375, observed, available, kind="needs-review")
    assert report["needs_review"] >= 1, report


def test_stacked_card_split_targets_card_body_and_uses_main_column(library, language, tmp_path, page):
    source = tmp_path / "content.json"
    word = "Riverbend479"
    document = contents_fixture(library, language, source, "card.body", word, 56)
    contract = open_content(library, document, source, tmp_path / "page", page, width=375)
    items = page.locator(scope_selector(contract, "collection.items"))
    assert items.locator(scope_selector(contract, "card")).count() == 1
    assert items.evaluate("e=>getComputedStyle(e).display==='flex' && getComputedStyle(e).flexDirection==='column'")
    observed, available = observe_word(page, contract, "card.body", word, 56)
    assert observed["lines"] > 1 and 56 < observed["totalWidth"] < available, observed
    report = composition_report(library, document["id"], tmp_path / "check", source, widths=(375,))
    assert_split(report, document, "card.body", 375, observed, available)


def test_fully_clipped_contents_word_is_excluded_from_word_break(library, language, tmp_path, page):
    source = tmp_path / "content.json"
    word = "Meadowbrook27"
    document = contents_fixture(library, language, source, "hero.body", word, 64)
    # Keep real multi-line ranges, but place them entirely beyond the hero's clip edge.
    scope_properties(document, "hero").update({
        "display": "block", "width": "{space.eight}", "padding": "{space.zero}", "overflow": "hidden"})
    scope_properties(document, "hero~content")["margin-inline"] = "{space.sixteen}"
    contract = open_content(library, document, source, tmp_path / "page", page, width=375)
    observed, _ = observe_word(page, contract, "hero.body", word, 64)
    assert observed["lines"] > 1, observed
    body = page.locator(scope_selector(contract, "hero.body"))
    assert body.evaluate("""(e, selector)=>{
      const hero=e.closest(selector), range=document.createRange();
      range.selectNodeContents(e);
      return getComputedStyle(hero).overflowX==='hidden'
        && range.getBoundingClientRect().left>=hero.getBoundingClientRect().right;
    }""", scope_selector(contract, "hero"))
    report = composition_report(library, document["id"], tmp_path / "check", source, widths=(375,))
    assert findings(report, "content-hidden", "hero.body", "violation"), report
    assert not findings(report, "word-break"), report
