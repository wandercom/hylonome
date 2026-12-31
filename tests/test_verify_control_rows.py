"""Whole control rows on local pages, through Chromium and the public verify CLI.

Measure the authored boxes independently. A wrapped caption is still one control,
and a row can run out of room without making the document any wider.
"""

import json
import re

import pytest

from tests.support import pointer_value
from tests.test_m6_verify import blocking, verify
from tests.test_verify_empty_space import (NAMES, PARAGRAPH, WIDTHS, by_width, controls, observe,
                                           opening, review, site, values)

pytestmark = pytest.mark.browser
SIZES = {320: (320, 56), 1280: (800, 144)}
STYLE = """
  #plants {display:flex; flex-wrap:wrap; gap:8px; max-width:800px}
  #plants > * {flex:none; width:56px; height:40px}
  #plants label {display:flex; align-items:center}
  #plants input {width:16px; height:16px; margin:0}
  @media (min-width:768px) {#plants > * {width:144px}}
"""


def vemli(tmp_path, css="", *, checkboxes=False, caption="", second=""):
    items = []
    for i, name in enumerate(NAMES):
        if checkboxes:
            checked = " checked" if i < 3 else ""
            items.append(f'<label id="{name.lower()}"><input type="checkbox"{checked}>{name}</label>')
        else:
            items.append(f'<button id="{name.lower()}" role="switch" aria-checked="{str(i < 3).lower()}">'
                         f'{name}{caption if i == 0 else ""}</button>')
    attributes = "" if checkboxes else ' role="toolbar" aria-label="Plants"'
    group = f'<div id="plants"{attributes}>{"".join(items)}</div>'
    strip = "".join(f"<span>{name}</span>" for name in NAMES)
    body = opening() + f'<main>{group}<div class="names">{strip}</div>{second}{PARAGRAPH}</main>'
    return site(tmp_path, body, extra=f"<style>{STYLE}{css}</style>")


def boxes(group):
    return group.evaluate("""group=>[...group.children].map(e=>{
      const r=e.getBoundingClientRect(); return [r.x,r.y,r.width,r.height];
    })""")


def assert_rules(report, *rules):
    assert report["checked"]["widths"] == list(WIDTHS)
    assert not blocking(report, "render")
    assert report["summary"]["text_elements"] > 0
    assert report["needs_review"] == sum(f["type"] == "needs-review" for f in report["findings"])
    found = [f for f in report["findings"] if f["rule"] in {"control-wrap", "control-overflow"}]
    assert sorted(f["rule"] for f in found) == sorted(rules), found


def row_review(page, report, rule, group, first, widths=WIDTHS):
    finding = review(report, rule, widths=widths)
    assert finding["source"] == "site" and finding["file"] == "report.json"
    target = page.locator(finding["target"])
    assert target.get_attribute("id") == group, finding
    names = target.evaluate("e=>[...e.children].map(child=>child.id||child.textContent.toLowerCase())")
    assert finding["width"] in widths
    assert pointer_value(report, finding["pointer"]) == finding["observed"] == finding["measured"]
    assert len({row["pointer"] for row in finding["occurrences"]}) == len(widths)
    for row in finding["occurrences"]:
        assert row["pointer"].startswith("/summary/")
        assert pointer_value(report, row["pointer"]) == row["measured"]
        assert row["measured"]["element"] == finding["target"]
        if row["width"] == finding["width"]:
            for field in ("pointer", "measured", "threshold", "screenshot"):
                assert row[field] == finding[field], finding
        labels = [v for v in values(row["measured"]) if isinstance(v, str)]
        text = " ".join([finding["message"], *labels])
        assert re.search(rf"\b{first}\b", text, re.I), row
        # Merely listing every label does not identify the first displaced item.
        words = re.findall(r"\w+", text.lower())
        assert words.count(first.lower()) > min(words.count(name) for name in names), row
    advice = finding["advice"].lower()
    assert re.search(r"(one|1|single|same)[ -](line|row)|without wrapping", advice), advice
    priority = "important|priorit|primary|essential|core|main|key|frequent|most.used|secondary|less.used"
    assert re.search(priority, advice), advice
    assert re.search("target|tap|touch|hit area|click", advice), advice
    return finding


def assert_wrap(page, report, widths=WIDTHS):
    finding = row_review(page, report, "control-wrap", "plants", "Ivy", widths)
    for row in finding["occurrences"]:
        # As in the first-view tests, the rule-specific measurement keys are open.
        facts = values(row["measured"])
        assert {5, 4, 720, 768, 88} <= set(facts), row
        assert facts.index(5) < facts.index(4), row


def assert_overflow(finding, expected, mode):
    from tests.m2_support import scalar_leaves

    for width, row in by_width(finding).items():
        available, needed, excess = expected[width]
        numbers = {v for v in values(row["measured"]) if type(v) in (int, float)}
        assert {available, needed, excess} <= numbers, row
        # A mode can be described in words or by an enabled flag.
        facts = [path if value is True else value for path, value in scalar_leaves(row["measured"])
                 if value is True or isinstance(value, str)]
        assert re.search(mode, " ".join([finding["message"], *facts]), re.I), row


def test_switches_wrap_five_then_four_at_both_widths(library, language, tmp_path, page):
    path = vemli(tmp_path)
    original = path.read_bytes()
    for width, (available, size) in SIZES.items():
        assert observe(page, path, width) == 840
        assert page.locator("header div").bounding_box()["width"] == width / 2
        group = page.get_by_role("toolbar", name="Plants")
        assert group.get_by_role("switch").all_text_contents() == list(NAMES)
        assert group.get_by_role("switch", checked=False).count() == 6
        assert page.locator(".names span").all_text_contents() == list(NAMES)
        assert group.bounding_box() == {"x": 0, "y": 720, "width": available, "height": 88}
        assert boxes(group) == [[i % 5 * (size + 8), 720 + i // 5 * 48, size, 40] for i in range(9)]
        assert group.evaluate("e=>e.scrollWidth===e.clientWidth")
    report = verify(library, language["id"], path, code=0)
    assert path.read_bytes() == original
    assert_rules(report, "control-wrap")
    assert_wrap(page, report)
    review(report, "empty-space")
    review(report, "late-content")
    assert not blocking(report, "target-size")


def test_tolvi_fits_three_switches_and_more_above_immediate_content(library, language, tmp_path, page):
    path = site(tmp_path, opening(64, title="Tolvi") + f"<main>{controls(True)}{PARAGRAPH}</main>", "Tolvi")
    for width in WIDTHS:
        assert observe(page, path, width) == 104
        group = page.get_by_role("toolbar")
        assert group.get_by_role("switch").all_text_contents() == list(NAMES[:3])
        assert group.get_by_role("button", name="More").is_visible()
        assert {y for _, y, _, _ in boxes(group)} == {64}
        assert page.locator(".names").count() == 0
    assert_rules(verify(library, language["id"], path, code=0))


def test_clipped_switches_overflow_the_group_but_not_the_page(library, language, tmp_path, page):
    path = vemli(tmp_path, "#plants {flex-wrap:nowrap; overflow:hidden}")
    expected = {320: (320, 568, 248), 1280: (800, 1360, 560)}
    for width, (available, needed, excess) in expected.items():
        assert observe(page, path, width) == 792
        assert page.evaluate("document.documentElement.scrollWidth") == width
        group = page.locator("#plants")
        assert group.evaluate("e=>[e.clientWidth,e.scrollWidth,getComputedStyle(e).overflowX]") == [
            available, needed, "hidden"]
        items = boxes(group)
        assert {y for _, y, _, _ in items} == {720}
        assert [i for i, (x, _, w, _) in enumerate(items) if x + w > available] == [5, 6, 7, 8]
        assert items[-1][0] + items[-1][2] - available == excess
    report = verify(library, language["id"], path, "--no-javascript", code=1)
    assert blocking(report, "clipping") and not blocking(report, "reflow")
    assert_rules(report, "control-overflow")
    finding = row_review(page, report, "control-overflow", "plants", "Ivy")
    assert_overflow(finding, expected, "clip|hidden")


@pytest.mark.parametrize("caption", ["", "<span>Tree</span>"], ids=["one-line", "two-lines"])
def test_narrower_desktop_switches_leave_only_the_phone_wrap(library, language, tmp_path, page, caption):
    css = """
      #plants span {display:none}
      @media (min-width:768px) {
        #plants {align-items:center}
        #plants > * {width:80px}
        #plants span {display:block}
        #plants button:has(span) {height:56px}
      }
    """
    path = vemli(tmp_path, css, caption=caption)
    assert observe(page, path, 320) == 840
    group = page.locator("#plants")
    assert [y for _, y, _, _ in boxes(group)] == [720] * 5 + [768] * 4
    assert observe(page, path, 1280) == (808 if caption else 792)
    items = boxes(group)
    assert [w for _, _, w, _ in items] == [80] * 9
    assert page.locator("#ash").inner_text().splitlines() == (["Ash", "Tree"] if caption else ["Ash"])
    # Different top coordinates still describe one line when the boxes overlap.
    assert {y for _, y, _, _ in items} == ({720, 728} if caption else {720})
    assert max(y for _, y, _, _ in items) < min(y + h for _, y, _, h in items)
    report = verify(library, language["id"], path, "--no-javascript", code=0)
    assert_rules(report, "control-wrap")
    assert_wrap(page, report, widths=(320,))


def test_unmarked_wrapped_labels_each_count_as_one_control(library, language, tmp_path, page):
    path = vemli(tmp_path, checkboxes=True)
    for width, (_, size) in SIZES.items():
        assert observe(page, path, width) == 840
        assert page.get_by_role("toolbar").count() == 0
        group = page.locator("#plants")
        assert group.locator("label").all_text_contents() == list(NAMES)
        assert group.get_by_role("checkbox", checked=False).count() == 6
        assert boxes(group) == [[i % 5 * (size + 8), 720 + i // 5 * 48, size, 40] for i in range(9)]
    report = verify(library, language["id"], path, "--no-javascript")
    targets = [f for f in report["findings"] if f["rule"] == "target-size"]
    assert targets and all(f["exception"] == "user-agent" for f in targets), targets
    assert_rules(report, "control-wrap")
    assert_wrap(page, report)


def test_intentionally_stacked_checkbox_labels_are_not_a_wrapped_row(library, language, tmp_path, page):
    path = vemli(tmp_path, "#plants {flex-direction:column; flex-wrap:nowrap}", checkboxes=True)
    for width in WIDTHS:
        observe(page, path, width)
        group = page.locator("#plants")
        assert group.locator("label").all_text_contents() == list(NAMES)
        assert [(x, y) for x, y, _, _ in boxes(group)] == [(0, 720 + i * 48) for i in range(9)]
    assert_rules(verify(library, language["id"], path, "--no-javascript"))


@pytest.mark.parametrize("excepted", [False, True], ids=["undeclared", "inventory-exception"])
def test_scrolling_links_keep_their_own_overflow_and_the_original_wrap(library, language, tmp_path, page, excepted):
    links = "".join(f'<a id="{name.lower()}" href="#entry">{name}</a>'
                    for name in ("Birch", "Cedar", "Pine", "Maple", "Plum"))
    second = f'<nav aria-label="Trails"><div id="trails">{links}</div></nav>'
    css = """
      #trails {display:flex; gap:8px; width:300px; overflow-x:auto}
      #trails a {flex:0 0 80px}
    """
    path = vemli(tmp_path, css, second=second)
    for width in WIDTHS:
        observe(page, path, width)
        group = page.locator("#trails")
        assert group.evaluate("e=>[e.clientWidth,e.scrollWidth,getComputedStyle(e).overflowX]") == [300, 432, "auto"]
        assert boxes(group) == [[i * 88, 840, 80, 40] for i in range(5)]
        assert page.evaluate("document.documentElement.scrollWidth") == width
    extra = []
    if excepted:
        inventory = tmp_path / "inventory.json"
        inventory.write_text(json.dumps({"exceptions": [
            {"scope": "page", "rule": "reflow", "reason": "The trail links scroll within their own strip."}]}))
        extra = ["--inventory", inventory]
    report = verify(library, language["id"], path, "--no-javascript", *extra, code=0 if excepted else 1)
    reflow = [f for f in report["findings"] if f["rule"] == "reflow"]
    assert [(f["width"], f["exception"]) for f in reflow] == [(320, "inventory:/exceptions/0" if excepted else None)]
    assert_rules(report, "control-wrap", "control-overflow")
    assert_wrap(page, report)
    finding = row_review(page, report, "control-overflow", "trails", "Maple")
    assert_overflow(finding, {width: (300, 432, 132) for width in WIDTHS}, "scroll|auto")


@pytest.mark.parametrize("excess", [0.75, 1], ids=["at-tolerance", "above-tolerance"])
def test_overflow_uses_the_inner_edge_and_unrounded_control_boxes(library, language, tmp_path, page, excess):
    # Both cases round to the same scrollWidth and fit inside the outer border.
    buttons = '<div id="colors"><button>Red</button><button>Gold</button><button id="blue">Blue</button></div>'
    css = """
      #colors {display:flex; gap:8px; width:304px; border:2px solid #123456; overflow:hidden}
      #colors button {flex:none; width:96px}
    """
    extra = f"<style>{css}#colors #blue {{width:{96 + excess}px}}</style>"
    path = site(tmp_path, opening() + f"<main>{buttons}{PARAGRAPH}</main>", extra=extra)
    for width in WIDTHS:
        observe(page, path, width)
        group = page.locator("#colors")
        assert group.evaluate("e=>[e.clientWidth,e.scrollWidth,e.offsetWidth]") == [304, 305, 308]
        assert group.evaluate("""e=>e.lastElementChild.getBoundingClientRect().right
          - e.getBoundingClientRect().left - e.clientLeft - e.clientWidth""") == excess
    report = verify(library, language["id"], path, "--no-javascript")
    if excess == 0.75:
        assert_rules(report)
    else:
        assert_rules(report, "control-overflow")
        finding = row_review(page, report, "control-overflow", "colors", "Blue")
        assert_overflow(finding, {width: (304, 305, 1) for width in WIDTHS}, "clip|hidden")
