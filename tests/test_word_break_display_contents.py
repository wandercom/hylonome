"""Direct text in a contents slot can occupy several lines without a slot box."""
import pytest

from tests.composition_support import (language_for_content, content_fixture, open_content,
                                       scope_selector, scope_properties, assert_only_rule)
from tests.content_support import save_content
from tests.m1_support import findings, token
from tests.test_composition_measure_minimum import containing_column
from tests.test_composition_shipped import composition_report
from tests.test_composition_words_labels import word_layout

pytestmark = pytest.mark.browser


@pytest.fixture(autouse=True)
def require_rendered_page(request):
    assert "page" in request.fixturenames


@pytest.mark.parametrize("mobile,desktop", [("block", "contents"), ("contents", "block")])
def test_word_break_cases_use_the_standard_browser_guard(
        request, library, language, tmp_path, page, mobile, desktop):
    """Changing the body box must preserve the mobile reference in either direction."""
    module = request.node.getparent(pytest.Module)
    for marker, expected in (("browser", True), ("browser_timeout", False)):
        assert (module.get_closest_marker(marker) is not None) is expected
    assert_desktop_split(library, language, tmp_path, page, mobile, desktop, widths=(1280, 375))


def contents_fixture(library, language, source, scope, word, width, title="Map"):
    document = language_for_content(library, language)
    document["vocabulary"] = "v7"
    content = content_fixture(source, paragraph="Short note")
    if scope == "card.body":
        content["blocks"].append({"type": "collection", "title": "Notes",
                                  "items": [{"title": "One", "body": word}]})
        scope_properties(document, "collection.items").update({"display": "flex", "flex-direction": "column"})
    else:
        content["blocks"][0].update({"title": title, "body": word})
    save_content(source, content)
    scope_properties(document, scope)["display"] = "contents"
    room = token(document, "probe", "wordroom", "dimension", f"{width}px")
    scope_properties(document, scope.partition(".")[0] + "~content").update({
        "display": "block", "width": room, "max-width": room})
    return document


def observe_word(page, contract, scope, word, width, display="contents"):
    paragraph = page.locator(scope_selector(contract, scope))
    assert paragraph.count() == 1
    wrapper = scope_selector(contract, scope.partition(".")[0] + "~content")
    assert paragraph.evaluate("""(e, [selector, display])=>e.localName==='p' && e.childElementCount===0
      && getComputedStyle(e).display===display && getComputedStyle(e).fontSize==='16px'
      && e.parentElement.matches(selector)""", [wrapper, display])
    observed = word_layout(paragraph)
    assert observed["text"] == word and observed["glyphs"] == len(word), observed
    assert observed["width"] == (width if display == "block" else 0), observed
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


def assert_desktop_split(library, language, tmp_path, page, mobile, desktop, widths):
    source = tmp_path / "content.json"
    word = "Mossbridge234"
    document = contents_fixture(library, language, source, "hero.body", word, 240)
    scope_properties(document, "hero.body")["display"] = mobile
    narrow = token(document, "probe", "wordnarrow", "dimension", "64px")
    document["overrides"] = [{"scope": "hero~content@lg", "reason": "Narrow the wrapper only at desktop",
                              "properties": {"width": narrow, "max-width": narrow}}]
    if mobile != desktop:
        document["overrides"].append({"scope": "hero.body@lg", "reason": "Change the containing block",
                                      "properties": {"display": desktop}})
    contract = open_content(library, document, source, tmp_path / "page", page, width=375)
    small, available = observe_word(page, contract, "hero.body", word, 240, mobile)
    assert small["lines"] == 1 and small["totalWidth"] < 240, small
    page.set_viewport_size({"width": 1280, "height": 900})
    large, column = observe_word(page, contract, "hero.body", word, 64, desktop)
    assert large["lines"] > 1 and column > available, (large, column, available)
    assert 64 < large["totalWidth"] < available, large
    report = composition_report(library, document["id"], tmp_path / "check", source, widths=widths)
    measured = assert_split(report, document, "hero.body", 1280, large, available)
    assert measured["smallest_word_width"] == pytest.approx(small["totalWidth"], rel=0.01), measured


def test_desktop_only_split_keeps_the_smallest_viewport_column(library, language, tmp_path, page):
    assert_desktop_split(library, language, tmp_path, page, "contents", "contents", widths=(375, 1280))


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


@pytest.mark.parametrize("display,separator", [
    ("inline", ""), ("contents", ""), ("contents", " "), ("inline", ".")])
def test_adjacent_inline_slots_share_a_word_until_a_separator(
        library, language, tmp_path, page, display, separator):
    source = tmp_path / "content.json"
    document = contents_fixture(library, language, source, "hero.body", separator + "brook27", 64, title="Meadow")
    scope_properties(document, "hero.title")["display"] = "inline"
    scope_properties(document, "hero.body")["display"] = display
    contract = open_content(library, document, source, tmp_path / "page", page, width=375)
    title = page.locator(scope_selector(contract, "hero.title"))
    body = page.locator(scope_selector(contract, "hero.body"))
    wrapper = page.locator(scope_selector(contract, "hero~content"))
    assert word_layout(title)["lines"] == word_layout(body)["lines"] == 1
    observed = word_layout(wrapper)
    assert observed["text"] == "Meadow" + separator + "brook27", observed
    assert observed["lines"] == 2 and observed["width"] == 64, observed
    observed["block_width"] = observed["width"]
    available = containing_column(title)["width"]
    assert 64 < observed["totalWidth"] < available, observed
    report = composition_report(library, document["id"], tmp_path / "check", source, widths=(375,))
    if separator:
        assert not findings(report, "word-break"), report
    else:
        assert_split(report, document, "hero.title", 375, observed, available)


def test_later_word_with_an_inline_link_keeps_the_body_slot(library, language, tmp_path, page):
    source = tmp_path / "content.json"
    runs = ["Meadow", {"text": "brook", "href": "#reading"}, "27"]
    document = contents_fixture(library, language, source, "hero.body", runs, 64, title="Map.")
    scope_properties(document, "hero.title")["display"] = "inline"
    contract = open_content(library, document, source, tmp_path / "page", page, width=375)
    body = page.locator(scope_selector(contract, "hero.body"))
    assert body.locator("a").evaluate("e=>getComputedStyle(e).display==='inline' && e.textContent==='brook'")
    observed = word_layout(body)
    observed["block_width"] = body.evaluate("e=>e.parentElement.getBoundingClientRect().width")
    assert observed["text"] == "Meadowbrook27" and observed["lines"] > 1, observed
    assert observed["width"] == 0 and observed["block_width"] == 64, observed
    available = containing_column(body)["width"]
    assert 64 < observed["totalWidth"] < available, observed
    report = composition_report(library, document["id"], tmp_path / "check", source, widths=(375,))
    assert_split(report, document, "hero.body", 375, observed, available)


def test_standalone_desktop_title_does_not_inherit_the_joined_word_width(
        library, language, tmp_path, page):
    source = tmp_path / "content.json"
    prefix, suffix = "Meadowbrook27915", "W" * 15
    document = contents_fixture(library, language, source, "hero.body", suffix, 240, title=prefix)
    scope_properties(document, "hero.title")["display"] = "inline"
    scope_properties(document, "hero.body")["display"] = "inline"
    narrow = token(document, "probe", "wordnarrow", "dimension", "64px")
    document["overrides"] = [{"scope": "hero.title@lg", "reason": "Give the title its own block",
                              "properties": {"display": "block", "width": narrow}}]
    contract = open_content(library, document, source, tmp_path / "page", page, width=375)
    title = page.locator(scope_selector(contract, "hero.title"))
    joined = word_layout(page.locator(scope_selector(contract, "hero~content")))
    small = word_layout(title)
    available = containing_column(title)["width"]
    assert joined["text"] == prefix + suffix and joined["lines"] > 1, joined
    assert small["totalWidth"] < 240 < available < joined["totalWidth"], joined
    page.set_viewport_size({"width": 1280, "height": 900})
    large = word_layout(title)
    assert large["width"] == 64 and large["lines"] > 1, large
    assert word_layout(page.locator(scope_selector(contract, "hero.body")))["lines"] == 1
    report = composition_report(library, document["id"], tmp_path / "check", source, widths=(375, 1280))
    assert len(findings(report, "word-break")) == 2, report
    mobile, = findings(report, "word-break", "hero.title", "needs-review")
    desktop, = findings(report, "word-break", "hero.title", "violation")
    assert [item["width"] for item in mobile["occurrences"]] == [375], mobile
    assert [item["width"] for item in desktop["occurrences"]] == [1280], desktop
    assert mobile["measured"]["word"] == prefix + suffix, mobile
    assert mobile["measured"]["line_boxes"] == joined["lines"], mobile
    measured = desktop["measured"]
    assert measured["word"] == prefix and measured["line_boxes"] == large["lines"], desktop
    assert measured["smallest_word_width"] == pytest.approx(small["totalWidth"], rel=0.01), desktop
    assert measured["available_width"] == available and measured["smallest_width"] == 375, desktop


@pytest.mark.parametrize("display", ["contents", "block"])
def test_clipped_mobile_word_still_supplies_the_desktop_reference(
        library, language, tmp_path, page, display):
    source = tmp_path / "content.json"
    word = "W" * 30
    document = contents_fixture(library, language, source, "hero.body", word, 64)
    scope_properties(document, "hero.body")["display"] = display
    scope_properties(document, "hero").update({
        "display": "block", "width": "{space.eight}", "padding": "{space.zero}", "overflow": "hidden"})
    scope_properties(document, "hero~content")["margin-inline"] = "{space.sixteen}"
    smaller = token(document, "probe", "desktopbody", "dimension", "14px")
    document["overrides"] = [{"scope": "hero@lg", "reason": "Reveal the clipped text at desktop",
                              "properties": {"width": "{probe.measure}"}},
                             {"scope": "hero.body@lg", "reason": "Distinguish the two natural word widths",
                              "properties": {"font-size": smaller}}]
    contract = open_content(library, document, source, tmp_path / "page", page, width=375)
    body = page.locator(scope_selector(contract, "hero.body"))
    hero = scope_selector(contract, "hero")
    placement = """(e, selector)=>{
      const hero=e.closest(selector), box=hero.getBoundingClientRect(), range=document.createRange();
      range.selectNodeContents(e);
      const text=range.getBoundingClientRect();
      return {clipped:getComputedStyle(hero).overflowX==='hidden' && text.left>=box.right,
              inside:text.left>=box.left && text.right<=box.right};
    }"""
    small = word_layout(body)
    available = containing_column(body)["width"]
    assert small["lines"] > 1 and body.evaluate(placement, hero)["clipped"], small
    page.set_viewport_size({"width": 1280, "height": 900})
    large = word_layout(body)
    assert large["lines"] > 1 and body.evaluate(placement, hero)["inside"], large
    assert available < large["totalWidth"] < small["totalWidth"] < containing_column(body)["width"] == 896, small
    report = composition_report(library, document["id"], tmp_path / "check", source, widths=(375, 1280))
    hidden, = findings(report, "content-hidden", "hero.body", "violation")
    assert [item["width"] for item in hidden["occurrences"]] == [375], hidden
    assert_only_rule(report, "word-break", document, {"hero.body"}, (1280,), kind="needs-review")
    finding, = findings(report, "word-break")
    measured = finding["measured"]
    assert measured["word"] == word and measured["line_boxes"] == large["lines"], finding
    assert measured["word_width"] == pytest.approx(large["totalWidth"], rel=0.01), finding
    assert measured["smallest_width"] == 375 and measured["available_width"] == available, finding
    assert measured["smallest_word_width"] == pytest.approx(small["totalWidth"], rel=0.01), finding


@pytest.mark.parametrize("beside", [True, False], ids=["side-by-side", "stacked"])
def test_anonymous_grid_item_uses_its_track_and_only_a_real_column(
        library, language, tmp_path, page, beside):
    source = tmp_path / "content.json"
    word = "Meadowbrook27"
    document = contents_fixture(library, language, source, "hero.body", word, 240 if beside else 64)
    track = token(document, "probe", "wordtrack", "dimension", "64px")
    scope_properties(document, "hero~content").update({
        "display": "grid", "grid-template-columns": "1fr " + track if beside else track})
    contract = open_content(library, document, source, tmp_path / "page", page, width=375)
    body = page.locator(scope_selector(contract, "hero.body"))
    observed, main = observe_word(page, contract, "hero.body", word, 240 if beside else 64)
    assert observed["lines"] > 1 and 64 < observed["totalWidth"] < main, observed
    assert body.evaluate("""(e, beside)=>{
      const grid=e.parentElement, title=e.previousElementSibling.getBoundingClientRect();
      const box=grid.getBoundingClientRect(), range=document.createRange();
      range.selectNodeContents(e);
      return getComputedStyle(grid).gridTemplateColumns===(beside?'176px 64px':'64px')
        && [...range.getClientRects()].every(r=>r.left>=box.right-64 && r.right<=box.right)
        && (beside?title.right===box.right-64:title.bottom<=range.getBoundingClientRect().top);
    }""", beside)
    observed["block_width"] = 64
    report = composition_report(library, document["id"], tmp_path / "check", source, widths=(375,))
    assert_split(report, document, "hero.body", 375, observed, 64 if beside else main,
                 kind="needs-review" if beside else "violation")
