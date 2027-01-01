"""Control rows on local pages, through verify and the worker's first-view boundary."""

from functools import partial
import json
import re
import subprocess
import sys

import pytest

from tests.support import ROOT, pointer_value
from tests.test_verify_empty_space import PARAGRAPH, WIDTHS, by_width, observe, opening, review, site, values

pytestmark = pytest.mark.browser
NAMES = [f"S{i}" for i in range(1, 10)]
STYLE = """
  .choices {display:flex; flex-wrap:wrap; gap:8px; max-width:800px; --size:56px}
  .choices > * {flex:none; width:var(--size); height:40px}
  .choices label {display:flex; align-items:center}
  @media (min-width:800px) {.choices {--size:144px}}
"""
STRIP = '<div class="names">' + "".join(f"<span>{name}</span>" for name in NAMES) + "</div>"


@pytest.fixture
def library(library):
    # The browser phase guard already bounds setup (including vocabulary) and the test.
    library.cli = partial(library.cli, timeout=None)
    return library


def verify(library, reference, page, *extra, widths="320,1280", code=(0, 1)):
    return library.json("verify", reference, "--page", page, "--widths", widths, *extra,
                        cwd=library.project, code=code)


def picks(compact=False, identity="picks"):
    names = NAMES[:3] if compact else NAMES
    buttons = "".join(f'<button role="switch" aria-checked="{str(i < 3).lower()}">{name}</button>'
                      for i, name in enumerate(names))
    more = "<button>More</button>" if compact else ""
    return f'<div id="{identity}" class="choices" role="toolbar" aria-label="Picks">{buttons}{more}</div>'


def vemli(tmp_path, css="", group=None, after=""):
    body = opening() + f"<main>{group or picks()}{STRIP}{after}{PARAGRAPH}</main>"
    return site(tmp_path, body, extra=f"<style>{STYLE}{css}</style>")


def check_two_lines(page, path, width):
    assert observe(page, path, width) == 840
    inner, size = (320, 56) if width == 320 else (800, 144)
    group = page.locator("#picks")
    assert group.bounding_box() == {"x": 0, "y": 720, "width": inner, "height": 88}
    assert group.evaluate("e=>[e.clientWidth,e.scrollWidth]") == [inner, inner]
    assert [item.bounding_box() for item in page.locator("#picks > *").all()] == [
        {"x": i % 5 * (size + 8), "y": 720 + i // 5 * 48, "width": size, "height": 40}
        for i in range(9)]


def row_findings(report):
    return [f for f in report["findings"] if f["rule"] in {"control-wrap", "control-overflow"}]


def capture_structure(page):
    before = page.content()
    seen = page.evaluate((ROOT / "kinbase_design" / "verify" / "structure.js").read_text())
    assert page.content() == before
    return seen


def arrays(record):
    if isinstance(record, list):
        yield record
    elif isinstance(record, dict):
        record = record.values()
    else:
        return
    for child in record:
        yield from arrays(child)


def numbers(record):
    # Rule-specific measurement keys are open. A true flag isn't a one-pixel excess.
    return {v for v in values(record) if type(v) in (int, float)}


def check_split(measured):
    # Lines can carry their own counts or the controls themselves.
    names = set(NAMES)
    for pair in arrays(measured):
        if len(pair) != 2:
            continue
        top, bottom = (set(values(line)) for line in pair)
        if top & names and bottom & names and names <= top | bottom:
            assert top & names == set(NAMES[:5])
            assert bottom & names == set(NAMES[5:])
            return
        if {4, 5} <= top | bottom and top & {4, 5} and bottom & {4, 5}:
            assert 5 in top and 4 in bottom, pair
            return
    assert {5, 4} <= numbers(measured), measured


def check_states(measured):
    assert measured["item_count"] == 9
    assert measured["on_count"] == 3 and measured["off_count"] == 6
    assert [item["name"] for item in measured["items"]] == NAMES
    assert all(item["checked"] is (i < 3) for i, item in enumerate(measured["items"]))
    for items in arrays(measured):
        if len(items) != 9 or not all(isinstance(item, dict) for item in items):
            continue
        facts = [values(item) for item in items]
        if all(name in item for name, item in zip(NAMES, facts)):
            for i, item in enumerate(facts):
                states = {str(v).lower() for v in item}
                assert states & ({"true", "on", "checked"} if i < 3 else {"false", "off", "unchecked"}), item
            return
    pytest.fail(f"Expected three switches on and six off in {measured}")


def overflow_description(finding, row):
    from tests.m2_support import scalar_leaves

    # A classification can be text or a flag. A false flag is not evidence of that mode.
    words = [finding["message"]]
    for path, value in scalar_leaves(row["measured"]):
        if isinstance(value, str):
            words.append(value)
        elif value is True:
            words.append(path)
    return " ".join(words).lower()


def row_review(report, rule, group, first, widths=WIDTHS):
    finding = review(report, rule, widths=widths)
    assert group in finding["message"] and first in finding["message"], finding
    assert finding["source"] == "site" and finding["file"] == "report.json"
    assert finding["observed"] == finding["measured"]
    advice = finding["advice"].lower()
    assert re.search("important|key|main|primary|essential|priorit|most|common|frequent", advice), advice
    assert re.search("(one|single)[ -](horizontal )?(line|row)|without wrapping", advice), advice
    assert re.search("target|tap|touch|hit area", advice), advice
    for field in ("width", "screenshot", "measured", "threshold", "pointer", "target"):
        assert finding[field] == finding["occurrences"][0][field], finding
    for row in finding["occurrences"]:
        width = row["width"]
        assert row["pointer"].startswith(f"/summary/first_view/vemli/{width}/")
        assert pointer_value(report, row["pointer"]) == row["measured"] == row["observed"]
        assert row["measured"]["element"] == row["target"] == finding["target"]
        assert row["threshold"] and row["threshold"] == finding["threshold"]
        if rule == "control-overflow":
            assert 0.75 in numbers(row["threshold"]), row
    return finding


def test_only_vemli_wraps_at_both_widths(library, language, tmp_path, page):
    tall = vemli(tmp_path)
    compact = opening(64, title="Tolvi") + f"<main>{picks(True)}{PARAGRAPH}</main>"
    short = site(tmp_path, compact, "Tolvi", extra=f"<style>{STYLE}</style>")
    for width in WIDTHS:
        check_two_lines(page, tall, width)
        toolbar = page.get_by_role("toolbar", name="Picks")
        assert toolbar.get_by_role("switch").all_text_contents() == NAMES
        assert toolbar.locator('[aria-checked="true"]').all_text_contents() == NAMES[:3]
        assert page.locator(".names span").all_text_contents() == NAMES
        assert observe(page, short, width) == 104
        assert toolbar.get_by_role("switch").all_text_contents() == NAMES[:3]
        assert toolbar.get_by_role("button", name="More").is_visible()
        assert toolbar.bounding_box()["height"] == 40
    report = verify(library, language["id"], tall, "--page", short, code=0)
    assert report["checked"]["widths"] == list(WIDTHS)
    assert [p["id"] for p in report["checked"]["pages"]] == ["vemli", "tolvi"]
    assert row_findings(report) == [row_review(report, "control-wrap", "Picks", "S6")]


def test_overlapping_buttons_stay_on_one_line_within_each_group_and_page(library, language, tmp_path, page):
    # Both groups have the same accessible name and the same controls on both pages.
    body = f'<main><section>{picks()}{picks(identity="seeds")}</section>{PARAGRAPH}</main>'
    offset = ".choices button:nth-child(2) {height:32px; align-self:center}"
    paths = [site(tmp_path, body, name, extra=f"<style>{STYLE}{offset}</style>") for name in ("Vemli", "Rilva")]
    report = verify(library, language["id"], paths[0], "--page", paths[1], "--no-javascript", code=0)
    assert len(row_findings(report)) == 4
    for path in paths:
        matches = [f for f in row_findings(report) if f["page"] == path.stem]
        for width in WIDTHS:
            assert observe(page, path, width) == 176
            assert [b.bounding_box()["y"] for b in page.locator("#picks button").all()] == [
                0, 4, 0, 0, 0, 48, 48, 48, 48]
            assert {page.locator(f["target"]).get_attribute("id") for f in matches} == {"picks", "seeds"}
        for finding in matches:
            assert finding["type"] == "needs-review" and finding["rule"] == "control-wrap"
            assert "S6" in finding["message"]
            for row in by_width(finding).values():
                assert row["page"] == path.stem
                check_split(row["measured"])


def test_no_script_wrap_preserves_each_widths_geometry_and_screenshot(library, language, tmp_path, page):
    from PIL import Image

    from tests.m2_support import confined, png, read_json

    path = vemli(tmp_path, after='<script>document.getElementById("picks").remove()</script>')
    out = tmp_path / "verified"
    result = verify(library, language["id"], path, "--out", out, "--no-javascript", code=0)
    report = read_json(confined(out, "report.json"))
    assert report == result and report["checked"]["javascript"] is False
    finding = row_review(report, "control-wrap", "Picks", "S6")
    assert row_findings(report) == [finding]
    assert report["accepted"] and report["needs_review"] == 3
    for width, row in by_width(finding).items():
        check_two_lines(page, path, width)
        assert page.locator(row["target"]).evaluate('e=>e.id==="picks"')
        view = report["summary"]["first_view"]["vemli"][str(width)]
        assert view["viewport"] == {"width": width, "height": 900}
        assert [b["box"] for b in view["bands"] if b["role"] == "labels"] == [[0, 808, width, 32]]
        assert view["content"]["box"][1] == 840
        check_split(row["measured"])
        check_states(row["measured"])
        assert {720, 768, 88, min(width, 800)} <= numbers(row["measured"]), row
        assert "S6" in values(row["measured"]), row
        screenshot = confined(out, row["screenshot"])
        png(screenshot)
        with Image.open(screenshot) as picture:
            assert picture.width == width and picture.height >= 900


def test_declared_five_column_grid_retains_only_the_original_reviews(library, language, tmp_path, page):
    path = vemli(tmp_path, "#picks {display:grid; grid-template-columns:repeat(5,var(--size))}")
    for width in WIDTHS:
        check_two_lines(page, path, width)
    report = verify(library, language["id"], path, "--no-javascript", code=0)
    assert not row_findings(report)
    assert report["needs_review"] == 2
    review(report, "empty-space")
    review(report, "late-content")


@pytest.mark.parametrize("overflow", ["hidden", "clip"])
def test_clipping_counts_even_switches_wholly_outside_the_row(library, language, tmp_path, page, overflow):
    path = vemli(tmp_path, f"#picks {{flex-wrap:nowrap; overflow:{overflow}}}")
    report = verify(library, language["id"], path, "--no-javascript", code=1)
    clipped = [f for f in report["findings"] if f["rule"] == "clipping" and f["type"] == "violation"]
    assert {o["width"] for f in clipped for o in f["occurrences"]} == set(WIDTHS)
    assert not [f for f in report["findings"] if f["rule"] == "reflow"]
    finding = row_review(report, "control-overflow", "Picks", "S6")
    assert row_findings(report) == [finding]
    for width, row in by_width(finding).items():
        inner, required, excess = (320, 568, 248) if width == 320 else (800, 1360, 560)
        assert observe(page, path, width) == 792
        assert page.evaluate("Math.max(document.documentElement.scrollWidth,document.body.scrollWidth)") == width
        assert page.locator("#picks").evaluate("e=>[e.clientWidth,e.scrollWidth]") == [inner, required]
        assert page.locator("#picks button").last.bounding_box()["x"] >= inner
        view = capture_structure(page)["firstView"]
        assert set(NAMES) <= set(values(view))
        boxes = list(arrays(view))
        size = 56 if width == 320 else 144
        assert [0, 720, inner, 40] in boxes
        assert all([i * (size + 8), 720, size, 40] in boxes for i in range(9))
        assert {inner, required, excess} <= numbers(row["measured"]), row
        assert row["measured"]["overflow"] == "clipped", row
        assert re.search("clip|hidden", overflow_description(finding, row)), row


def test_two_lines_of_caption_in_a_fitting_desktop_row_leave_only_phone_wrap(library, language, tmp_path, page):
    group = picks().replace(">S4<", "><span>S</span><span>4</span><")
    path = vemli(tmp_path, """@media (min-width:800px) {
      #picks {--size:80px} #picks span {display:block; line-height:18px}
    }""", group)
    check_two_lines(page, path, 320)
    assert observe(page, path, 1280) == 792
    buttons = page.locator("#picks button")
    assert [b.bounding_box()["y"] for b in buttons.all()] == [720] * 9
    last = buttons.last.bounding_box()
    assert last["x"] + last["width"] == 784
    assert len({span.bounding_box()["y"] for span in buttons.nth(3).locator("span").all()}) == 2
    report = verify(library, language["id"], path, "--no-javascript", code=0)
    assert row_findings(report) == [row_review(report, "control-wrap", "Picks", "S6", (320,))]
    assert set(report["summary"]["first_view"]["vemli"]) == {"320", "1280"}


def checkboxes():
    labels = "".join(f'<label><input type="checkbox">{name}</label>' for name in NAMES)
    return (f'<div id="picks" class="choices">{labels}</div>'
            '<script>document.querySelectorAll("input").forEach((e,i)=>e.checked=i<3)</script>')


def test_unmarked_labels_are_counted_once_with_live_checked_states(library, language, tmp_path, page):
    path = vemli(tmp_path, group=checkboxes())
    for width in WIDTHS:
        check_two_lines(page, path, width)
        assert page.locator("#picks label").all_text_contents() == NAMES
        assert page.locator("[role=toolbar], input[checked]").count() == 0
    report = verify(library, language["id"], path, code=0)
    assert report["checked"]["javascript"] is True
    finding = review(report, "control-wrap")
    assert row_findings(report) == [finding]
    assert "S6" in finding["message"]
    for row in by_width(finding).values():
        check_split(row["measured"])
        check_states(row["measured"])


def test_a_vertical_stack_of_the_same_labels_is_not_a_broken_row(library, language, tmp_path, page):
    path = vemli(tmp_path, "#picks {flex-direction:column; flex-wrap:nowrap}", checkboxes())
    for width in WIDTHS:
        observe(page, path, width)
        boxes = [label.bounding_box() for label in page.locator("#picks label").all()]
        assert {box["x"] for box in boxes} == {0}
        assert [box["y"] for box in boxes] == [720 + 48 * i for i in range(9)]
    report = verify(library, language["id"], path, code=0)
    assert not row_findings(report)


def test_scrolling_links_have_their_own_overflow_review_beside_picks(library, language, tmp_path, page):
    links = "".join(f'<a href="#entry">{name}</a>' for name in ("Dew", "Mist", "Rain"))
    trails = f'<div id="trails" role="toolbar" aria-label="Trails">{links}</div>'
    # Keep link height distinct from the expected 40 px horizontal excess.
    path = vemli(tmp_path, """#trails {display:flex; width:240px; gap:8px; overflow-x:auto}
                             #trails a {flex:none; width:88px; line-height:32px}""", after=trails)
    report = verify(library, language["id"], path, "--no-javascript", code=1)
    assert any(f["rule"] == "reflow" and f["width"] == 320 and not f["exception"] for f in report["findings"])
    wrap = row_review(report, "control-wrap", "Picks", "S6")
    overflow = row_review(report, "control-overflow", "Trails", "Rain")
    assert len(row_findings(report)) == 2 and wrap["target"] != overflow["target"]
    for width, row in by_width(overflow).items():
        observe(page, path, width)
        group = page.locator(row["target"])
        assert group.evaluate("e=>[e.id,e.clientWidth,e.scrollWidth]") == ["trails", 240, 280]
        assert {240, 280, 40} <= numbers(row["measured"]), row
        assert row["measured"]["overflow"] == "scrolling", row
        assert re.search("scroll|auto", overflow_description(overflow, row)), row


def test_fractional_excess_must_exceed_tolerance_at_a_custom_width(library, language, tmp_path, page):
    # Both scrollWidths round to 241. Neither button crosses the outer border.
    css = """<style>
      main [role=toolbar] {display:flex; width:240px; gap:8px; border:2px solid #123456}
      main button {flex:none; width:116px}
    </style>"""
    groups = "".join(f'<div role="toolbar" aria-label="{name}"><button>Lake</button>'
                     f'<button style="width:{size}px">Hill</button></div>'
                     for name, size in (("Aspen", 116.75), ("Cedar", 117)))
    path = site(tmp_path, f"<main>{groups}{PARAGRAPH}</main>", extra=css)
    observe(page, path, 640)
    assert page.get_by_role("toolbar").evaluate_all("""groups=>groups.map(e=>{
      const edge=e.getBoundingClientRect().left+e.clientLeft+e.clientWidth;
      return [e.clientWidth,e.scrollWidth,e.lastElementChild.getBoundingClientRect().right-edge];
    })""") == [[240, 241, 0.75], [240, 241, 1]]
    report = verify(library, language["id"], path, "--no-javascript", widths="640", code=0)
    assert report["checked"]["widths"] == [640]
    finding = row_review(report, "control-overflow", "Cedar", "Hill", (640,))
    assert row_findings(report) == [finding]
    assert page.locator(finding["target"]).get_attribute("aria-label") == "Cedar"
    assert {240, 241, 1} <= numbers(finding["measured"])


def summarize_view(view):
    from kinbase_design.verify.first_view import summarize

    summary = {}
    findings = summarize([{"page": "vemli", "_first_view": view}], summary)
    return {"summary": summary, "findings": findings}


def inspect_groups(page, tmp_path, groups, css):
    path = site(tmp_path, f"<main>{groups}{PARAGRAPH}</main>", extra=f"<style>{css}</style>")
    observe(page, path, 640)
    return summarize_view(capture_structure(page)["firstView"])


@pytest.mark.parametrize("spacing", ["normal", "2px"])
def test_space_between_inline_buttons_is_lost_at_wrap_but_required_to_fit(tmp_path, page, spacing):
    groups = """<div aria-label="Trails"><button>Dew</button> <button>Mist</button></div>
                <div aria-label="Joined"><button>Dew</button><button>Mist</button></div>
                <div aria-label="Wide"><button>Dew</button>   <button>Mist</button></div>
                <div aria-label="Break"><button>Dew</button> <br><button>Mist</button></div>"""
    report = inspect_groups(page, tmp_path, groups, f"""
      div {{width:120px; word-spacing:{spacing}}}
      div[aria-label=Wide] {{width:180px}}
      button {{display:inline-block; width:60px}}
    """)
    rows = {row["name"]: row for row in report["summary"]["first_view"]["vemli"]["640"]["rows"]}
    assert [rows[name]["line_count"] for name in ("Trails", "Joined", "Wide", "Break")] == [2, 1, 1, 2]
    wrap = row_review(report, "control-wrap", "Trails", "Mist", (640,))
    assert row_findings(report) == [wrap]
    wide = rows["Wide"]["lines"][0]
    assert wide["right"] - wide["left"] > 122
    assert wrap["measured"]["required_width"] == pytest.approx(wide["right"] - wide["left"], abs=0.05)


@pytest.mark.parametrize("direction", ["ltr", "rtl"])
def test_reserved_gutters_use_the_scrollport_on_both_sides(tmp_path, page, direction):
    buttons = "<button>Dew</button><button>Mist</button>"
    groups = f'<div id="trails" aria-label="Trails">{buttons}</div><div aria-label="Plain">{buttons}</div>'
    report = inspect_groups(page, tmp_path, groups, f"""
      div {{display:flex; width:120px; overflow:auto; direction:{direction}}}
      #trails {{scrollbar-gutter:stable both-edges}}
      #trails::-webkit-scrollbar {{width:15px; height:15px}}
      button {{flex:none; width:50px}}
    """)
    assert page.locator("#trails").evaluate("e=>[e.offsetWidth,e.clientLeft,e.clientWidth]") == [120, 15, 90]
    overflow = row_review(report, "control-overflow", "Trails", "Mist", (640,))
    assert row_findings(report) == [overflow]
    row = overflow["measured"]
    assert (row["inner_left"], row["inner_width"], row["excess"]) == (15, 90, 10)
    assert row["overflow"] == "scrolling"


def test_full_width_flex_items_are_stacks_but_growing_items_can_wrap(tmp_path, page):
    buttons = "<button>Dew</button><button>Mist</button>"
    groups = "".join(f'<div aria-label="{name}">{buttons}</div>' for name in ("Stack", "Basis", "Trails"))
    report = inspect_groups(page, tmp_path, groups, """
      div {display:flex; flex-wrap:wrap; width:120px}
      button {width:100%}
      div[aria-label=Basis] button {width:auto; flex:0 0 100%}
      div[aria-label=Trails] button {width:auto; flex:1 0 70px}
    """)
    # All three look identical. Only Trails could share a line in a wider container.
    assert page.locator("main div").evaluate_all("""groups=>groups.map(e=>
      [e.offsetHeight, ...[...e.children].map(b=>b.offsetWidth)])""") == [[80, 120, 120]] * 3
    wrap = row_review(report, "control-wrap", "Trails", "Mist", (640,))
    assert row_findings(report) == [wrap]


def test_padding_and_overflowing_second_line_have_distinct_edges(tmp_path, page):
    buttons = "<button>Dew</button><button>Mist</button>"
    groups = (f'<div aria-label="Inset">{buttons}</div>'
              f'<div aria-label="Trails">{buttons}<button>Rain</button></div>')
    report = inspect_groups(page, tmp_path, groups, """
      div {display:flex; flex-wrap:wrap; width:120px; overflow:hidden; padding:0 16px; border:2px solid}
      button {flex:none; width:60px}
      div[aria-label=Inset] {flex-wrap:nowrap; direction:rtl}
      div[aria-label=Inset] button {width:64px}
      div[aria-label=Trails] button:last-child {width:144px}
    """)
    wrap = row_review(report, "control-wrap", "Trails", "Rain", (640,))
    assert "264 px needed" in wrap["message"]
    overflows = {f["measured"]["name"]: f for f in row_findings(report) if f["rule"] == "control-overflow"}
    assert set(overflows) == {"Inset", "Trails"}
    assert overflows["Inset"]["measured"]["overflow"] == "visible"
    assert overflows["Inset"]["measured"]["excess"] == 8
    assert overflows["Trails"]["measured"]["overflow"] == "clipped"
    assert "144 px needed, 120 px available, 24 px excess" in overflows["Trails"]["message"]


def measured_pair(width, top, offset=0, **options):
    items = [{"name": name, "box": [x + offset, y, width, 40], "outer_width": width, "checked": None}
             for name, x, y in (("Dew", 0, 0), ("Mist", 0 if top else width, top))]
    row = dict(name="Trails", element="div#trails", items=items, gap=0, inner_left=0, inner_width=120,
               clip_left=0, clip_right=120, overflow_x="hidden", can_wrap=True)
    row.update(options)
    return summarize_view({"viewport": {"width": 640, "height": 900}, "bands": [], "content": None, "rows": [row]})


def test_measured_space_counts_even_when_neither_line_retains_it():
    assert not row_findings(measured_pair(60, 0, inline_spacing=0))
    report = measured_pair(60, 40, inline_spacing=4)
    wrap = row_review(report, "control-wrap", "Trails", "Mist", (640,))
    assert row_findings(report) == [wrap]
    assert wrap["measured"]["required_width"] == 124


def test_measured_line_spans_keep_spacing_missing_from_the_numeric_gap():
    # A mixed length/percentage gap can remain a CSS calculation. The first
    # line alone establishes that three 40 px buttons need more than 120 px.
    items = [{"name": name, "box": [x, top, 40, 40], "outer_width": 40, "checked": None}
             for name, x, top in (("Dew", 0, 0), ("Mist", 44, 0), ("Rain", 0, 40))]
    row = dict(name="Trails", element="div#trails", items=items, gap=0, inner_left=0, inner_width=120,
               overflow_x="visible", can_wrap=True)
    view = {"viewport": {"width": 640, "height": 900}, "bands": [], "content": None, "rows": [row]}
    report = summarize_view(view)
    wrap = row_review(report, "control-wrap", "Trails", "Rain", (640,))
    assert wrap["measured"]["required_width"] >= 124
    assert not row_findings(summarize_view(dict(view, rows=[dict(row, can_wrap=False)])))


@pytest.mark.parametrize("mode, outside", [("hidden", "clipped"), ("clip", "clipped"),
                                          ("auto", "scrolling"), ("scroll", "scrolling"), ("visible", "visible")])
def test_measured_padding_protrusion_is_visible_until_the_clip_edge(mode, outside):
    for width, expected in ((64, "visible"), (68, "visible"), (72, outside)):
        report = measured_pair(width, 0, clip_right=136, overflow_x=mode)
        finding = row_review(report, "control-overflow", "Trails", "Mist", (640,))
        assert row_findings(report) == [finding]
        assert finding["measured"]["excess"] == 2 * width - 120
        assert finding["measured"]["overflow"] == expected
        assert f"({expected})" in finding["message"]


def test_measured_overflow_uses_the_rendered_line_not_the_unwrapped_sum():
    report = measured_pair(144, 40)
    wrap = row_review(report, "control-wrap", "Trails", "Mist", (640,))
    overflow = row_review(report, "control-overflow", "Trails", "Dew", (640,))
    assert "288 px needed" in wrap["message"]
    assert "144 px needed, 120 px available, 24 px excess" in overflow["message"]
    assert overflow["measured"]["overflow_width"] == 144
    single = measured_pair(144, 0, can_wrap=False)
    only = row_review(single, "control-overflow", "Trails", "Dew", (640,))
    assert row_findings(single) == [only]
    assert "288 px needed, 120 px available, 168 px excess" in only["message"]


def test_measured_overflow_counts_both_ends_of_one_line_but_tests_each_edge_separately():
    assert not row_findings(measured_pair(60.75, 0, offset=-0.75))
    centered = measured_pair(144, 40, offset=-12)
    overflow = row_review(centered, "control-overflow", "Trails", "Dew", (640,))
    assert "144 px needed, 120 px available, 24 px excess" in overflow["message"]
    assert overflow["measured"]["excess"] == 24
    shifted = measured_pair(60, 0, offset=8)
    row = row_review(shifted, "control-overflow", "Trails", "Mist", (640,))["measured"]
    assert row["required_width"] == row["overflow_width"] == 128
    assert row["excess"] == 8


@pytest.mark.parametrize("order", ["summary-first", "structure-first"])
def test_grouped_failure_excludes_only_the_failed_first_view(library, language, vocabulary, tmp_path, page, order):
    from kinbase_design.checks.evaluate import Evaluation
    from kinbase_design.checks.grouping import group_rendered

    path = vemli(tmp_path)
    observations = []
    for width in WIDTHS:
        check_two_lines(page, path, width)
        observations.append(capture_structure(page))

    # Vemli's failure is not the group's representative occurrence.
    evaluation = Evaluation(language, vocabulary)
    evaluation.add("render", "tolvi", 320, measured="Screenshot failed")
    evaluation.add("render", "vemli", 1280, measured="Screenshot failed")
    failure, = group_rendered(evaluation.findings)
    assert len(failure["occurrences"]) == 2
    report = summarize_in_process(library, vocabulary, observations, failure, order)
    assert [f for f in report["findings"] if f["rule"] == "render"] == [failure]
    assert list(report["summary"]["first_view"]["vemli"]) == ["320"]
    assert row_findings(report) == [row_review(report, "control-wrap", "Picks", "S6", (320,))]
    for finding in report["findings"]:
        if finding["rule"] != "render":
            assert [row["width"] for row in finding["occurrences"]] == [320]


def summarize_in_process(library, vocabulary, observations, failure, order):
    code = """
import json
import sys

if sys.argv[1] == "summary-first":
    from kinbase_design.verify.first_view import summarize
    from kinbase_design.verify.structure import check
else:
    from kinbase_design.verify.structure import check
    from kinbase_design.verify.first_view import summarize

vocabulary, observations, failure = json.load(sys.stdin)
records = [item for seen in observations for item in check(vocabulary, "vemli", seen)]
summary = {}
findings = summarize([*records, failure], summary)
print(json.dumps({"findings": findings, "summary": summary}))
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", code, order], cwd=ROOT, env=library.environment(),
        input=json.dumps([vocabulary, observations, failure]), capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize("delayed", [None, "vocabulary", "verify", "summary-first", "structure-first"])
def test_row_commands_preserve_results_without_extra_deadlines(library, tmp_path, request, monkeypatch, delayed):
    run = subprocess.run

    def run_command(command, **kwargs):
        # Model a child outlasting its caller's deadline without sleeping.
        if delayed in command and kwargs.get("timeout") is not None:
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return run(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", run_command)
    language = request.getfixturevalue("language")
    vocabulary = request.getfixturevalue("vocabulary")
    # A missing local page exercises the real verify command without launching Chromium.
    path = tmp_path / "absent.html"
    assert str(path) in verify(library, language["id"], path, "--no-javascript", widths="640", code=2)["error"]
    assert str(path) in verify(library, language["id"], path, code=2)["error"]

    observations = [{"constructs": [], "orphans": [], "firstView": {
        "viewport": {"width": width, "height": 900}, "bands": [], "content": None}} for width in WIDTHS]
    failure = {"rule": "render", "page": "vemli", "width": 1280}
    for order in ("summary-first", "structure-first"):
        report = summarize_in_process(library, vocabulary, observations, failure, order)
        assert report["findings"] == [failure]
        assert list(report["summary"]["first_view"]["vemli"]) == ["320"]
