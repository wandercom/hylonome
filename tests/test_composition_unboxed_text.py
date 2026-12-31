"""Rendered heading scale and horizontal insets for text without a slot box."""
import pytest

from tests.composition_support import (language_for_content, content_fixture, open_content,
                                       scope_selector, scope_properties, assert_only_rule)
from tests.content_support import save_content
from tests.m1_support import findings, token
from tests.test_composition_shipped import composition_report, assert_composition_passes
from tests.test_m6_verify import verify
from tests.test_verify_empty_space import site

pytestmark = pytest.mark.browser


def text_range(locator, tag, size, contents=False):
    """Check the direct text independently of the element's own geometry."""
    observed = locator.evaluate("""e=>{
      const s=getComputedStyle(e), range=document.createRange();
      range.selectNodeContents(e);
      const r=range.getBoundingClientRect();
      return {tag:e.localName,text:e.textContent,direct:e.childElementCount===0,
              size:parseFloat(s.fontSize),display:s.display,boxes:e.getClientRects().length,
              left:r.left,right:r.right,top:r.top,bottom:r.bottom};
    }""")
    assert observed["tag"] == tag and observed["size"] == size, observed
    assert observed["direct"] and observed["text"].strip(), observed
    assert (observed["display"] == "contents") is contents, observed
    assert (observed["boxes"] == 0) is contents, observed
    assert observed["left"] < observed["right"] and observed["top"] < observed["bottom"], observed
    return observed


@pytest.mark.parametrize("size", [14, 32], ids=["below-paragraph", "above-h1"])
def test_contents_h2_has_both_heading_scale_bounds(library, language, tmp_path, page, size):
    document = language_for_content(library, language)
    source = tmp_path / "content.json"
    content = content_fixture(source, paragraph="A walk through the grove.")
    del content["blocks"][0]["body"]
    del content["footer"]
    save_content(source, content)
    scope_properties(document, "hero.title")["font-size"] = token(document, "probe", "top", "dimension", "24px")
    scope_properties(document, "content-section.title").update({
        "display": "contents", "font-size": token(document, "probe", "second", "dimension", f"{size}px")})
    scope_properties(document, "content-section.body")["font-size"] = token(
        document, "probe", "prose", "dimension", "18px")
    contract = open_content(library, document, source, tmp_path / "page", page, width=375)
    first = text_range(page.locator(scope_selector(contract, "hero.title")), "h1", 24)
    second = text_range(page.locator(scope_selector(contract, "content-section.title")), "h2", size, contents=True)
    paragraph = text_range(page.locator(scope_selector(contract, "content-section.body")).locator("p"), "p", 18)
    assert first["bottom"] <= second["top"] and second["bottom"] <= paragraph["top"]

    report = composition_report(library, document["id"], tmp_path / "check", source, widths=(375,))
    assert_only_rule(report, "heading-scale", document, {"content-section.title"}, (375,))
    assert not findings(report, "content-hidden", "content-section.title"), report
    finding, = findings(report, "heading-scale")
    measured = finding["measured"]
    assert measured["level"] == 2 and measured["font_size"] == size, finding
    assert measured["body_size"] == 18 and measured["parent_minimum"] == 24, finding
    assert finding["threshold"] == {"minimum": 18, "maximum": 24}, finding


@pytest.mark.parametrize("footer", ["", "Oak"], ids=["sole-paragraph", "more-text-than-larger-footer"])
def test_contents_paragraph_sets_heading_minimum(library, language, tmp_path, page, footer):
    document = language_for_content(library, language)
    source = tmp_path / "content.json"
    content = content_fixture(source)
    content["blocks"] = content["blocks"][:1]
    content["footer"]["text"] = footer
    save_content(source, content)
    scope_properties(document, "hero.body").update({
        "display": "contents", "font-size": token(document, "probe", "prose", "dimension", "20px")})
    scope_properties(document, "footer.body")["font-size"] = token(
        document, "probe", "footer", "dimension", "22px")
    contract = open_content(library, document, source, tmp_path / "page", page, width=375)
    heading = text_range(page.locator(scope_selector(contract, "hero.title")), "h1", 16)
    paragraph = text_range(page.locator(scope_selector(contract, "hero.body")), "p", 20, contents=True)
    assert heading["bottom"] <= paragraph["top"]
    paragraphs = [text for text in page.locator("p").all_text_contents() if text.strip()]
    if footer:
        note = text_range(page.locator(scope_selector(contract, "footer.body")), "p", 22)
        assert paragraphs == [paragraph["text"], note["text"]] and len(note["text"]) < len(paragraph["text"])
    else:
        assert paragraphs == [paragraph["text"]]

    report = composition_report(library, document["id"], tmp_path / "check", source, widths=(375,))
    assert_only_rule(report, "heading-scale", document, {"hero.title"}, (375,))
    assert not findings(report, "content-hidden", "hero.body"), report
    finding, = findings(report, "heading-scale")
    measured = finding["measured"]
    assert measured["level"] == 1 and measured["font_size"] == 16, finding
    assert measured["body_size"] == finding["threshold"]["minimum"] == 20, finding


@pytest.mark.parametrize("text,edge,padding", [
    ("Cedar", "left", 0), ("Brook", "right", 4), ("Grove", "left", 8)])
def test_contents_card_body_uses_painted_parent(library, language, tmp_path, page, text, edge, padding):
    document = language_for_content(library, language)
    source = tmp_path / "content.json"
    content = content_fixture(source, paragraph="Short note")
    content["blocks"].append({"type": "collection", "title": "Notes",
                              "items": [{"title": "Trail", "body": text}]})
    save_content(source, content)
    scope_properties(document, "card~content").update({
        "display": "block", "background-color": "{color.panel}", "text-align": edge,
        "width": token(document, "probe", "panelwidth", "dimension", "192px"),
        "padding-inline": token(document, "space", "inset", "dimension", f"{padding}px")})
    scope_properties(document, "card.title")["padding-inline"] = "{space.eight}"
    # A background declaration on the boxless slot cannot create its own painted edge.
    scope_properties(document, "card.body").update({"display": "contents", "background-color": "{color.paper}"})
    contract = open_content(library, document, source, tmp_path / "page", page, width=375)
    body = page.locator(scope_selector(contract, "card.body"))
    line = text_range(body, "p", 16, contents=True)
    assert line["text"] == text, line
    panel = body.evaluate("""(e, selector)=>{
      const parent=e.parentElement, s=getComputedStyle(parent), r=parent.getBoundingClientRect();
      return {matches:parent.matches(selector),background:s.backgroundColor,align:s.textAlign,
              paddingLeft:parseFloat(s.paddingLeft),paddingRight:parseFloat(s.paddingRight),
              left:r.left,right:r.right};
    }""", scope_selector(contract, "card~content"))
    assert panel["matches"] and panel["background"] == "rgb(232, 232, 232)", panel
    assert panel["align"] == edge, panel
    assert panel["paddingLeft"] == panel["paddingRight"] == padding, panel
    insets = {"left": line["left"] - panel["left"], "right": panel["right"] - line["right"]}
    assert insets[edge] == pytest.approx(padding, abs=0.05), insets
    assert max(insets.values()) > 8, insets

    report = composition_report(library, document["id"], tmp_path / "check", source, widths=(375,))
    assert not findings(report, "content-hidden", "card.body"), report
    if padding == 8:
        assert not findings(report, "render"), report
        assert_composition_passes(report)
    else:
        assert_only_rule(report, "text-inset", document, {"card.body"}, (375,))
        finding, = findings(report, "text-inset")
        assert finding["threshold"] == 8 and finding["measured"]["surface"] == "card", finding
        for side, inset in insets.items():
            assert finding["measured"][side] == pytest.approx(inset, abs=0.05), finding


@pytest.mark.parametrize("style", ["visibility:hidden", "opacity:0", "width:8px;overflow:hidden"],
                         ids=["hidden", "transparent-ancestor", "fully-clipped"])
def test_unpainted_contents_do_not_affect_scale_or_inset(library, language, tmp_path, page, style):
    # A local site can use visibility and opacity, which are outside the language grammar.
    document = language_for_content(library, language)
    path = site(tmp_path, '<main><h1>Trail</h1><p>Map</p>'
                f'<section style="{style}"><div style="margin-left:16px;width:240px;background:#e8e8e8">'
                '<h2 style="display:contents;font-size:14px">Hill</h2><br>'
                '<p style="display:contents;font-size:20px">Through the grove</p></div></section></main>')
    page.goto(path.as_uri())
    heading = text_range(page.locator("h2"), "h2", 14, contents=True)
    paragraph = text_range(page.locator("section p"), "p", 20, contents=True)
    assert page.locator("section").evaluate("""(e, left)=>{
      const s=getComputedStyle(e);
      return s.visibility==='hidden' || s.opacity==='0'
        || (s.overflowX==='hidden' && e.getBoundingClientRect().right<=left);
    }""", min(heading["left"], paragraph["left"]))
    report = verify(library, document["id"], path, "--no-javascript")
    assert report["summary"]["text_elements"] >= 2 and not findings(report, "render"), report
    assert not findings(report, "heading-scale"), report
    assert not findings(report, "text-inset"), report


@pytest.mark.parametrize("control", ['<a href="#trail">{}</a>', '<button>{}</button>'], ids=["link", "button"])
def test_contents_control_label_is_exempt_from_text_inset(library, language, tmp_path, page, control):
    document = language_for_content(library, language)
    label = control.format('<span style="display:contents">Explore</span>')
    style = "<style>a,button {background:#e8e8e8;text-align:left;padding:0;height:20px;line-height:18px}</style>"
    path = site(tmp_path, f'<main id="trail"><h1>Trail</h1>{label}</main>', extra=style)
    page.goto(path.as_uri())
    line = text_range(page.locator("span"), "span", 16, contents=True)
    target = page.locator("a[href],button")
    assert target.evaluate("e=>getComputedStyle(e).backgroundColor") == "rgb(232, 232, 232)"
    box = target.bounding_box()
    assert box["height"] == 20 and 0 <= line["left"] - box["x"] < 8, (line, box)
    report = verify(library, document["id"], path, "--no-javascript")
    assert report["summary"]["text_elements"] >= 1 and not findings(report, "render"), report
    assert findings(report, "target-size"), report
    assert not findings(report, "text-inset"), report
