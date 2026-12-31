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


@pytest.mark.parametrize("wrapper,heading,shown", [
    ("visibility:hidden", "visibility:visible", True),
    ("visibility:hidden", "display:contents;visibility:visible", True),
    ("display:contents;opacity:0", "display:block", True),
    ("display:block", "display:contents;opacity:0", True),
    ("visibility:hidden", "display:block", False),
    ("opacity:0", "display:contents;visibility:visible", False),
], ids=["visible-child", "visible-contents", "transparent-contents-parent", "transparent-contents",
        "inherited-hidden", "transparent-box"])
def test_text_visibility_belongs_to_the_run_and_opacity_to_boxes(
        library, language, tmp_path, page, wrapper, heading, shown):
    document = language_for_content(library, language)
    path = site(tmp_path, '<p>Map</p><main style="width:240px;background:#e8e8e8">'
                f'<section style="{wrapper}"><h2 style="margin:0;font-size:14px;{heading}">Hill</h2>'
                '</section></main>')
    page.goto(path.as_uri())
    line = text_range(page.locator("h2"), "h2", 14, contents="display:contents" in heading)
    assert line["left"] == page.locator("main").bounding_box()["x"]
    report = verify(library, document["id"], path, "--no-javascript")
    assert report["summary"]["text_elements"] >= 1 and not findings(report, "render"), report
    if shown:
        scale, = findings(report, "heading-scale")
        assert scale["measured"]["font_size"] == 14 and scale["threshold"]["minimum"] == 16, scale
        inset, = findings(report, "text-inset")
        assert inset["measured"]["left"] == 0, inset
    else:
        assert not findings(report, "heading-scale"), report
        assert not findings(report, "text-inset"), report


def test_visible_heading_run_ignores_its_hidden_wrappers_paint(library, language, tmp_path, page):
    document = language_for_content(library, language)
    path = site(tmp_path, '<h1 style="font-size:24px">Park</h1>'
                '<main style="background:#e8e8e8;padding-inline:8px">'
                '<div role="heading" aria-level="2" style="font-size:32px;visibility:hidden;background:white">'
                '<span style="visibility:visible">Hill</span></div></main>')
    page.goto(path.as_uri())
    line = text_range(page.locator("span"), "span", 32)
    assert line["left"] == page.locator("main").bounding_box()["x"] + 8
    report = verify(library, document["id"], path, "--no-javascript")
    assert not findings(report, "render"), report
    scale, = findings(report, "heading-scale")
    assert scale["measured"]["level"] == 2 and scale["threshold"]["maximum"] == 24, scale
    assert not findings(report, "text-inset"), report


def test_boxed_paragraph_through_contents_keeps_visible_link_text(library, language, tmp_path, page):
    document = language_for_content(library, language)
    path = site(tmp_path, '<main id="trail"><h1>Trail</h1><p>Map</p>'
                '<section style="display:contents;opacity:0"><p style="font-size:20px">'
                '<a href="#trail" style="background:#e8e8e8">Through the grove</a></p></section></main>')
    page.goto(path.as_uri())
    line = text_range(page.locator("a"), "a", 20)
    assert line["left"] == page.locator("a").bounding_box()["x"]
    report = verify(library, document["id"], path, "--no-javascript")
    assert not findings(report, "render"), report
    scale, = findings(report, "heading-scale")
    assert scale["threshold"]["minimum"] == 20, scale
    assert not findings(report, "text-inset"), report


@pytest.mark.parametrize("wrapper,shown", [
    ("position:static;overflow:hidden", True),
    ("position:relative;overflow:hidden", False),
    ("position:relative;overflow:clip;overflow-clip-margin:100px", True),
    ("position:relative;overflow:clip;overflow-clip-margin:0", False),
], ids=["escapes", "contained", "extended-clip", "ordinary-clip"])
def test_absolute_heading_uses_the_actual_overflow_clip(
        library, language, tmp_path, page, wrapper, shown):
    document = language_for_content(library, language)
    path = site(tmp_path, '<main style="position:relative"><p>Map</p>'
                f'<section style="{wrapper};height:8px;background:#e8e8e8">'
                '<h2 style="position:absolute;top:80px;left:0;margin:0;font-size:14px">Hill</h2>'
                '</section></main>')
    page.goto(path.as_uri())
    line = text_range(page.locator("h2"), "h2", 14)
    assert line["top"] > page.locator("section").evaluate("e=>e.getBoundingClientRect().bottom")
    assert page.locator("h2").evaluate("""(e, r)=>document.elementsFromPoint(
      (r.left+r.right)/2,(r.top+r.bottom)/2).includes(e)""", line) is shown
    report = verify(library, document["id"], path, "--no-javascript")
    assert report["summary"]["text_elements"] >= 1 and not findings(report, "render"), report
    # The escaped heading is wholly below the painted strip.
    assert not findings(report, "text-inset"), report
    if shown:
        scale, = findings(report, "heading-scale")
        assert scale["measured"]["level"] == 2 and scale["threshold"]["minimum"] == 16, scale
    else:
        assert not findings(report, "heading-scale"), report


@pytest.mark.parametrize("style,shown", [
    ("content-visibility:hidden", False),
    ("clip-path:inset(50%)", False),
    ("clip-path:inset(0 0 0 95%)", False),
    ("clip-path:circle(0)", False),
    ("clip-path:inset(0)", True),
], ids=["skipped-content", "empty-inset", "outside-inset", "empty-circle", "open-inset"])
def test_suppressed_contents_cannot_supply_a_heading_body_size_or_inset(
        library, language, tmp_path, page, style, shown):
    document = language_for_content(library, language)
    path = site(tmp_path, '<main><h1>Trail</h1><p>Map</p>'
                f'<section style="width:240px;height:64px;background:#e8e8e8;{style}">'
                '<h2 style="display:contents;font-size:14px">Hill</h2><br>'
                '<p style="display:contents;font-size:20px">Through the grove</p></section></main>')
    page.goto(path.as_uri())
    assert page.locator("section").evaluate("""e=>{
      const s=getComputedStyle(e);
      return s.contentVisibility==='hidden'||s.clipPath!=='none';
    }""")
    if style.startswith("clip-path"):
        line = text_range(page.locator("h2"), "h2", 14, contents=True)
        assert page.locator("section").evaluate("""(e, r)=>document.elementsFromPoint(
          (r.left+r.right)/2,(r.top+r.bottom)/2).includes(e)""", line) is shown
    report = verify(library, document["id"], path, "--no-javascript")
    assert report["summary"]["text_elements"] >= 2 and not findings(report, "render"), report
    if shown:
        scale, = findings(report, "heading-scale")
        assert scale["measured"]["body_size"] == 20, scale
        inset, = findings(report, "text-inset")
        assert inset["measured"]["left"] == 0, inset
    else:
        assert not findings(report, "heading-scale"), report
        assert not findings(report, "text-inset"), report


@pytest.mark.parametrize("clip,copy,other,expected", [
    ("height:32px;overflow:hidden", "Oak\nSilver birch", "Pine", 16),
    ("height:32px;overflow:hidden", "Oak\nSilver birch", "Ash", 20),
    ("width:3.5ch;overflow:clip", "Silver birch", "Maple", 16),
    ("width:3.5ch;overflow:clip", "Silver birch", "Pine", 20),
    ("height:16px;overflow:hidden", "Silver birch", "Maple", 20),
    ("height:32px;overflow:visible", "Oak\nSilver birch", "Maple", 20),
], ids=["hidden-line", "visible-line-tie", "hidden-tail", "partial-letter-tie", "partial-height", "unclipped"])
def test_only_visible_paragraph_characters_set_the_heading_minimum(
        library, language, tmp_path, page, clip, copy, other, expected):
    document = language_for_content(library, language)
    path = site(tmp_path, f'<main><h1 style="font-size:14px">Trail</h1><p>{other}</p>'
                f'<section style="font:20px/32px monospace;white-space:pre;{clip}">'
                f'<p style="display:contents">{copy}</p></section></main>')
    page.goto(path.as_uri())
    paragraph = page.locator("section p")
    text_range(paragraph, "p", 20, contents=True)
    visible = paragraph.evaluate("""e=>{
      const range=document.createRange(), box=e.parentElement.getBoundingClientRect();
      const unclipped=getComputedStyle(e.parentElement).overflow==='visible';
      return [...e.textContent].filter((c,i)=>{
        range.setStart(e.firstChild,i);range.setEnd(e.firstChild,i+1);
        const r=range.getBoundingClientRect();
        return r.width>0 && (unclipped || (r.left<box.right && r.top<box.bottom));
      }).length;
    }""")
    assert (20 if visible >= len(other) else 16) == expected, visible
    report = verify(library, document["id"], path, "--no-javascript")
    assert report["summary"]["text_elements"] >= 2 and not findings(report, "render"), report
    scale, = findings(report, "heading-scale")
    assert scale["measured"]["body_size"] == scale["threshold"]["minimum"] == expected, scale


@pytest.mark.parametrize("shift,shown", [(0, True), (4, False)])
def test_only_spaces_between_clipped_words_cannot_paint_a_heading(library, language, tmp_path, page, shift, shown):
    document = language_for_content(library, language)
    path = site(tmp_path, '<p>Map</p><section style="font:14px/24px monospace;white-space:pre;'
                'width:3ch;overflow:hidden;background:#e8e8e8">'
                f'<div style="margin-left:-{shift}ch"><h2 style="display:contents;font:inherit">'
                'Oak     Fir</h2></div></section>')
    page.goto(path.as_uri())
    text_range(page.locator("h2"), "h2", 14, contents=True)
    assert page.locator("h2").evaluate("""e=>{
      const box=e.closest('section').getBoundingClientRect(), range=document.createRange();
      return [0,8].some(start=>{
        range.setStart(e.firstChild,start);range.setEnd(e.firstChild,start+3);
        const r=range.getBoundingClientRect();
        return r.left<box.right && r.right>box.left;
      });
    }""") is shown
    report = verify(library, document["id"], path, "--no-javascript")
    assert not findings(report, "render"), report
    assert bool(findings(report, "heading-scale")) is shown, report
    assert bool(findings(report, "text-inset")) is shown, report


@pytest.mark.parametrize("clip,expected", [
    ("inset(0 0 0 8.5ch)", 16), ("circle(3.5ch at 0 16px)", 16), ("circle(100%)", 20),
    ("polygon(0 0, 3.5ch 0, 3.5ch 100%, 0 100%)", 16),
    ("polygon(0 0, 100% 0, 100% 100%, 10.5ch 100%, 10.5ch 1px, 1.5ch 1px, 1.5ch 100%, 0 100%)", 16),
    ("polygon(0 0, 100% 0, 100% 100%, 0 100%)", 20)])
def test_clip_path_weights_the_visible_part_below_the_viewport(library, language, tmp_path, page, clip, expected):
    document = language_for_content(library, language)
    path = site(tmp_path, '<main><h1 style="font-size:14px">Trail</h1><p>Maple</p>'
                '<section style="margin-top:110vh;width:12ch;font:20px/32px monospace;white-space:nowrap;'
                f'clip-path:{clip}"><p style="display:contents">Silver birch</p></section></main>')
    page.goto(path.as_uri())
    line = text_range(page.locator("section p"), "p", 20, contents=True)
    assert line["top"] >= page.evaluate("innerHeight")
    # Scroll only the independent observation. Verification opens a fresh page.
    visible = page.locator("section").evaluate("""e=>{
      e.scrollIntoView();
      const box=e.getBoundingClientRect(), range=document.createRange(), text=e.firstChild.firstChild;
      return [...text.data].filter((c,i)=>{
        range.setStart(text,i);range.setEnd(text,i+1);
        const r=range.getBoundingClientRect();
        return [r.left+2,r.right-2].some(x=>document.elementsFromPoint(x,box.top+16).includes(e));
      }).length;
    }""")
    assert (20 if visible >= len("Maple") else 16) == expected, visible
    report = verify(library, document["id"], path, "--no-javascript")
    assert not findings(report, "render"), report
    scale, = findings(report, "heading-scale")
    assert scale["threshold"]["minimum"] == expected, scale
