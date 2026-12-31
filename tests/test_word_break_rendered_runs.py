"""Measure the original text runs in Chromium before checking the local page with verify."""
from functools import partial
import subprocess

import pytest

from tests.composition_support import language_for_content
from tests.m1_support import findings
from tests.test_composition_measure_minimum import containing_column
from tests.test_composition_shipped import assert_word_break_measurements
from tests.test_composition_words_labels import word_layout
from tests.test_verify_empty_space import site

pytestmark = pytest.mark.browser
GRID = "section {display:grid; width:64px; grid-template-columns:64px}"
FLEX = "section {display:flex; width:64px; flex-direction:column}"
COLUMNS = "section {display:grid; grid-template-columns:1fr 64px} h1 {display:block} div {width:64px}"


@pytest.fixture
def library(library):
    # The standard browser phase guard already bounds language setup and verification.
    library.cli = partial(library.cli, timeout=None)
    return library


def open_hero(tmp_path, page, title, word, css, body_template="{}"):
    body = body_template.format(f'<p data-kd-slot="hero.body">{word}</p>')
    # No incidental whitespace between the two slots. A separator belongs to the fixture.
    markup = ('<main><section data-kd-construct="hero">'
              f'<h1 data-kd-slot="hero.title">{title}</h1>{body}</section></main>')
    style = "main {width:320px; overflow-wrap:anywhere} h1, p {display:contents}"
    path = site(tmp_path, markup, "Hero", f"<style>{style}{css}</style>")
    page.set_viewport_size({"width": 375, "height": 900})
    page.goto(path.as_uri())
    assert page.evaluate("innerWidth") == 375
    assert page.locator("main").bounding_box()["width"] == 320
    assert page.locator("h1, p").evaluate_all("""els=>els.every(e=>{
      const s=getComputedStyle(e);
      return s.fontSize==='16px' && s.fontWeight==='400' && s.fontFamily==='sans-serif'
        && s.overflowWrap==='anywhere';
    })""")
    assert page.locator("p").evaluate("e=>getComputedStyle(e).display==='contents'")
    return path


def verify_hero(library, language, path, widths=(375,)):
    document = language_for_content(library, language)
    document["vocabulary"] = "v7"
    library.write(document)
    report = library.json("verify", document["id"], "--page", path, "--widths", ",".join(map(str, widths)),
                          "--no-javascript", cwd=library.project, code=(0, 1))
    assert report["checked"]["widths"] == list(widths), report
    assert [item["id"] for item in report["checked"]["pages"]] == [path.stem], report
    assert not findings(report, "render"), report
    assert_word_break_measurements(report)
    return report


def test_hero_setup_and_verify_use_no_cli_timeout(library, request, tmp_path, monkeypatch):
    run = subprocess.run
    timeouts = []

    def record_timeout(*args, **kwargs):
        timeouts.append(kwargs.get("timeout"))
        return run(*args, **kwargs)

    # A missing page exercises the real verify command and must still fail before rendering.
    monkeypatch.setattr(subprocess, "run", record_timeout)
    language = request.getfixturevalue("language")
    with pytest.raises(AssertionError, match=r"expected exit \(0, 1\), got 2"):
        verify_hero(library, language, tmp_path / "hero.html")
    assert timeouts and all(timeout is None for timeout in timeouts), timeouts


def split_word(locator, word):
    observed = word_layout(locator)
    assert observed["text"] == word and observed["glyphs"] == len(word), observed
    assert observed["lines"] > 1 and 64 < observed["totalWidth"] < 320, observed
    return observed


def joined_word(page, word):
    assert page.locator("h1").evaluate("e=>getComputedStyle(e).display==='contents'")
    assert word_layout(page.locator("h1"))["lines"] == word_layout(page.locator("p"))["lines"] == 1
    observed = split_word(page.locator("section"), word)
    assert observed["lines"] == 2 and observed["width"] == 64, observed
    return observed


def assert_split(report, scope, observations, available=320, kind="violation"):
    finding, = findings(report, "word-break")
    assert finding["target"] == scope and finding["type"] == kind, finding
    assert [(o["page"], o["width"]) for o in finding["occurrences"]] == [
        ("hero", width) for width in observations], finding
    rows = finding.get("evidence", [finding])
    assert [(row["page"], row["width"]) for row in rows] == [("hero", width) for width in observations], finding
    assert finding["measured"] == rows[0]["measured"], finding
    for row in rows:
        observed = observations[row["width"]]
        measured = row["measured"]
        assert measured["word"] == observed["text"] and measured["line_boxes"] == observed["lines"], row
        assert measured["block_width"] == 64 and measured["available_width"] == available, row
        assert measured["smallest_width"] == 375, row
        assert measured["word_width"] == pytest.approx(observed["totalWidth"], rel=0.01), row
        assert measured["smallest_word_width"] == pytest.approx(observations[375]["totalWidth"], rel=0.01), row


def test_adjacent_grid_slots_split_one_word_on_the_title(library, language, tmp_path, page):
    path = open_hero(tmp_path, page, "Meadow", "brook27", GRID)
    assert page.locator("section").evaluate("e=>getComputedStyle(e).gridTemplateColumns") == "64px"
    observed = joined_word(page, "Meadowbrook27")
    assert_split(verify_hero(library, language, path), "hero.title", {375: observed})


def test_space_separates_words_without_filling_the_empty_grid_track(library, language, tmp_path, page):
    word = "W" * 18
    css = "section {display:grid; width:240px; grid-template-columns:64px 1fr}"
    path = open_hero(tmp_path, page, "Map ", word, css)
    assert page.locator("section").evaluate("""e=>{
      const box=e.getBoundingClientRect(), range=document.createRange();
      range.selectNodeContents(e);
      return getComputedStyle(e).gridTemplateColumns==='64px 176px' && box.width===240
        && getComputedStyle(e.firstElementChild).display==='contents'
        && [...range.getClientRects()].every(r=>r.left>=box.left && r.right<=box.left+64);
    }""")
    assert page.locator("section").text_content() == "Map " + word
    observed = split_word(page.locator("p"), word)
    assert 176 < observed["totalWidth"] < 320, observed
    report = verify_hero(library, language, path)
    assert_split(report, "hero.body", {375: observed})


def test_adjacent_column_flex_slots_split_one_word_on_the_title(library, language, tmp_path, page):
    path = open_hero(tmp_path, page, "WWWW", "WWWW", FLEX)
    assert page.locator("section").evaluate("""e=>{
      const s=getComputedStyle(e); return s.display==='flex' && s.flexDirection==='column';
    }""")
    observed = joined_word(page, "W" * 8)
    assert_split(verify_hero(library, language, path), "hero.title", {375: observed})


def word_beside_title(page, title, word):
    body = page.locator("p")
    assert body.evaluate("e=>e.previousSibling.nodeType===Node.TEXT_NODE && e.previousSibling.data===' '")
    assert page.locator("h1").is_visible() and page.locator("h1").inner_text() == title
    assert containing_column(body) == {"kind": "grid", "width": 64}
    return split_word(body, word)


def test_leading_wrapper_space_keeps_the_body_in_its_own_column(library, language, tmp_path, page):
    word = "Riverbend479"
    path = open_hero(tmp_path, page, "Pine", word, COLUMNS, "<div> {}</div>")
    observed = word_beside_title(page, "Pine", word)
    report = verify_hero(library, language, path)
    assert_split(report, "hero.body", {375: observed}, available=64, kind="needs-review")


def test_contents_slot_restores_visible_text_in_a_hidden_wrapper(library, language, tmp_path, page):
    word = "Meadowbrook27"
    css = "div {visibility:hidden; width:64px} p {visibility:visible}"
    path = open_hero(tmp_path, page, "Map", word, css, "<div>{}</div>")
    body = page.locator("p")
    assert body.evaluate("""e=>getComputedStyle(e.parentElement).visibility==='hidden'
      && e.parentElement.getBoundingClientRect().width===64 && getComputedStyle(e).visibility==='visible'""")
    assert word in page.locator("main").inner_text()
    observed = split_word(body, word)
    assert_split(verify_hero(library, language, path), "hero.body", {375: observed})


def test_desktop_split_keeps_the_mobile_column_after_a_leading_space(library, language, tmp_path, page):
    word = "Mossbridge234"
    css = COLUMNS + "@media (min-width:1280px) {section {display:block} h1 {display:none}}"
    path = open_hero(tmp_path, page, "Elm", word, css, "<div> {}</div>")
    small = word_beside_title(page, "Elm", word)
    page.set_viewport_size({"width": 1280, "height": 900})
    assert page.locator("h1").is_hidden()
    assert page.locator("div").bounding_box()["width"] == 64
    assert containing_column(page.locator("p")) == {"kind": "main", "width": 320}
    large = split_word(page.locator("p"), word)
    report = verify_hero(library, language, path, widths=(375, 1280))
    assert_split(report, "hero.body", {375: small, 1280: large}, available=64, kind="needs-review")
