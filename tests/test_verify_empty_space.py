"""First-screen evidence from local, unmarked pages through the real verify CLI.

The independent v1 language has no composition rules. The tall paragraph keeps
the document taller than the viewport even when the leading bands are short.
"""

import re

import pytest

from tests.support import pointer_value
from tests.test_m6_verify import verify

pytestmark = pytest.mark.browser
WIDTHS = (320, 1280)
NAMES = ("Ash", "Bay", "Elm", "Fig", "Fir", "Ivy", "Oak", "Rye", "Yew")
PARAGRAPH = '<p id="entry">The first leaves opened in the garden today.</p>'
STYLE = """
<style>
  body {margin:0; font:400 16px/24px sans-serif; color:#123456; background:white}
  h1, p {margin:0; font:inherit}
  #entry {min-height:100vh}
  a {display:block; line-height:40px; color:inherit}
  button {box-sizing:border-box; font:inherit; width:100%; height:40px; padding:0;
          border:1px solid #123456; border-radius:0; color:inherit; background:white}
  button[aria-checked=true] {color:white; background:#123456}
  :focus-visible {outline:2px solid #123456}
  .opening {display:grid; align-items:center; text-align:center}
  .opening div {align-self:stretch; min-width:0}
  svg {display:block; width:100%; height:100%}
  [role=toolbar] {display:grid; gap:8px}
  .names {display:flex; height:32px; align-items:center; justify-content:space-around}
</style>
"""


def opening(height=720, middle="", columns="25% 1fr 25%", title="Vemli", tag="header"):
    # The middle wrapper has a full-size box even when it contains no visible ink.
    return (f'<{tag} class="opening" style="height:{height}px;grid-template-columns:{columns}">'
            f'<h1><a href="#entry">{title}</a></h1><div>{middle}</div><button>Tools</button></{tag}>')


def controls(compact=False):
    names = NAMES[:3] if compact else NAMES
    columns = 4 if compact else 5
    buttons = "".join(f'<button role="switch" aria-checked="{str(i < 3).lower()}">{name}</button>'
                      for i, name in enumerate(names))
    labels = "".join(f"<span>{name}</span>" for name in names)
    more = "<button>More</button>" if compact else ""
    strip = "" if compact else f'<div class="names">{labels}</div>'
    return (f'<div role="toolbar" aria-label="Plants" style="grid-template-columns:repeat({columns},1fr)">'
            f'{buttons}{more}</div>{strip}')


def site(tmp_path, body, name="Vemli", extra=""):
    path = tmp_path / (name.lower() + ".html")
    path.write_text(f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{name}</title>'
                    '<meta name="viewport" content="width=device-width, initial-scale=1">'
                    f"{STYLE}{extra}</head><body>{body}</body></html>")
    return path


def vemli(tmp_path, **options):
    return site(tmp_path, opening(**options) + f"<main>{controls()}{PARAGRAPH}</main>")


def observe(page, path, width):
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(path.as_uri())
    assert page.evaluate("[innerWidth, innerHeight, scrollY]") == [width, 900, 0]
    assert page.locator("[data-kd-construct], [data-kd-slot]").count() == 0
    return page.locator("#entry").bounding_box()["y"]


def review(report, rule, name="vemli", widths=WIDTHS):
    matches = [f for f in report["findings"] if f["rule"] == rule and f["page"] == name]
    assert len(matches) == 1, (name, rule, matches)
    finding = matches[0]
    assert finding["type"] == "needs-review", finding
    assert sorted((o["page"], o["width"], o["screenshot"]) for o in finding["occurrences"]) == [
        (name, width, f"{name}@{width}.png") for width in widths]
    assert finding["message"].strip() and finding["advice"].strip()
    assert finding["advice"] not in finding["message"]
    return finding


def by_width(finding):
    rows = finding.get("evidence", finding["occurrences"])
    assert sorted(row["width"] for row in rows) == list(WIDTHS), finding
    return {row["width"]: row for row in rows}


def values(record):
    # The report contract names measured and threshold, but leaves their rule-specific keys open.
    from tests.m2_support import scalar_leaves
    return [value for _, value in scalar_leaves(record)]


def percentages(record):
    result = set()
    for value in values(record):
        if type(value) in (int, float):
            result.add(round(value * 100 if 0 < value < 1 else value, 1))
        elif isinstance(value, str):
            result.update(float(n) for n in re.findall(r"(\d+(?:\.\d+)?)\s*%", value))
    return result


def test_only_vemli_reports_both_rules_at_both_widths(library, language, tmp_path, page):
    tall = vemli(tmp_path)
    tolvi = site(tmp_path, opening(64, title="Tolvi") + f"<main>{controls(True)}{PARAGRAPH}</main>", "Tolvi")
    for width in WIDTHS:
        assert observe(page, tall, width) == 840
        toolbar = page.get_by_role("toolbar")
        assert toolbar.bounding_box()["height"] == 88
        assert {button.bounding_box()["y"] for button in toolbar.get_by_role("switch").all()} == {720, 768}
        assert toolbar.locator('[aria-checked="false"]').count() == 6
        assert toolbar.get_by_role("switch").all_text_contents() == list(NAMES)
        assert page.locator(".names span").all_text_contents() == list(NAMES)
        assert page.locator(".names").bounding_box()["height"] == 32
        assert observe(page, tolvi, width) == 104
        assert page.locator("header").bounding_box()["height"] == 64
        assert toolbar.bounding_box()["height"] == 40
        assert toolbar.get_by_role("switch").count() == 3
        assert toolbar.get_by_role("button", name="More").is_visible()
    report = verify(library, language["id"], tall, "--page", tolvi, code=0)
    assert report["checked"]["widths"] == list(WIDTHS)
    assert [item["id"] for item in report["checked"]["pages"]] == ["vemli", "tolvi"]
    assert report["summary"]["hooked_text_elements"] == 0 < report["summary"]["text_elements"]
    for rule in ("empty-space", "late-content"):
        assert [f for f in report["findings"] if f["rule"] == rule] == [review(report, rule)]


def test_empty_space_measures_the_clear_span_between_controls(library, language, tmp_path, page):
    path = vemli(tmp_path)
    finding = review(verify(library, language["id"], path, "--no-javascript", code=0), "empty-space")
    assert "header" in finding["target"]
    advice = finding["advice"].lower()
    assert "title" in advice and re.search("tool|action|control", advice)
    assert re.search("beside|next to|closer|near|alongside|together|adjacent", advice)
    for width, row in by_width(finding).items():
        observe(page, path, width)
        header = page.locator("header").bounding_box()
        title = page.locator("h1 a").bounding_box()
        tool = page.locator("header button").bounding_box()
        gap = tool["x"] - title["x"] - title["width"]
        assert header == {"x": 0, "y": 0, "width": width, "height": 720}
        assert title["x"] == 0 and title["width"] == tool["width"] == width / 4
        assert tool["x"] + tool["width"] == width
        assert gap == {320: 160, 1280: 640}[width]
        assert {gap, header["height"]} <= set(values(row["measured"])), row
        assert 40 in percentages(row["measured"]), row
        assert {40, 10} <= percentages(row["threshold"]), row


def test_late_content_matches_the_paragraph_after_the_label_strip(library, language, tmp_path, page):
    path = vemli(tmp_path)
    finding = review(verify(library, language["id"], path, "--no-javascript", code=0), "late-content")
    for width, row in by_width(finding).items():
        top = observe(page, path, width)
        assert top == 840 and top in values(row["measured"]), row
        assert round(100 * top / 900, 1) == 93.3
        assert 93.3 in percentages(row["measured"]), row
        assert 50 in percentages(row["threshold"]), row


@pytest.mark.parametrize("height, columns, expected", [
    (179, "25% 1fr 25%", False),
    (180, "25% 1fr 25%", True),
    (360, "30% 1fr calc(30% + 1px)", False),
    (360, "30% 1fr 30%", True),
], ids=["below-screen-area", "at-screen-area", "below-band-width", "at-band-width"])
def test_empty_space_requires_both_inclusive_thresholds(library, language, tmp_path, page, height, columns, expected):
    path = vemli(tmp_path, height=height, columns=columns)
    for width in WIDTHS:
        observe(page, path, width)
        gap = page.locator("header div").bounding_box()
        assert gap["height"] == height
        assert (gap["width"] >= width * 0.4 and gap["width"] * height >= width * 900 * 0.1) is expected, gap
    report = verify(library, language["id"], path, "--no-javascript", code=0)
    if expected:
        finding = review(report, "empty-space")
        for width, row in by_width(finding).items():
            span = width / 2 if height == 180 else width * 0.4
            assert {span, height} <= set(values(row["measured"])), row
            assert 100 * span * height / (width * 900) in percentages(row["measured"]), row
    else:
        assert not [f for f in report["findings"] if f["rule"] == "empty-space"], report


@pytest.mark.parametrize("visibility", ["visible", "hidden"])
def test_only_a_visible_drawing_fills_the_gap(library, language, tmp_path, page, visibility):
    drawing = (f'<svg style="visibility:{visibility}">'
               '<rect width="100%" height="100%" fill="#123456"/></svg>')
    path = vemli(tmp_path, middle=drawing)
    for width in WIDTHS:
        observe(page, path, width)
        assert page.locator("svg").is_visible() is (visibility == "visible")
        assert page.locator("svg").evaluate("""e=>{
          const r=e.getBoundingClientRect(); return [r.left,r.top,r.width,r.height];
        }""") == [width / 4, 0, width / 2, 720]
    report = verify(library, language["id"], path, "--no-javascript", code=0)
    if visibility == "hidden":
        review(report, "empty-space")
    else:
        assert not [f for f in report["findings"] if f["rule"] == "empty-space"], report


def test_empty_space_uses_the_text_line_inside_a_wide_wrapper(library, language, tmp_path, page):
    # The same middle column spans half the screen at both sizes. A single letter
    # leaves one large gap at the left alignment, two small gaps when centred.
    middle = "<span>X</span>"
    css = "<style>@media (max-width: 320px) {.opening div {text-align:left}}</style>"
    path = site(tmp_path, opening(middle=middle) + f"<main>{controls()}{PARAGRAPH}</main>", extra=css)
    for width in WIDTHS:
        observe(page, path, width)
        left, right = page.locator(".opening span").evaluate("""e=>{
          const range=document.createRange(); range.selectNodeContents(e);
          const r=range.getBoundingClientRect(); return [r.left,r.right];
        }""")
        gap = max(left - width / 4, 3 * width / 4 - right)
        assert (gap >= width * 0.4) is (width == 320)
    report = verify(library, language["id"], path, "--no-javascript", code=0)
    review(report, "empty-space", widths=(320,))


@pytest.mark.parametrize("top", [449, 450])
def test_late_content_uses_first_useful_block_inside_main(library, language, tmp_path, page, top):
    path = site(tmp_path, f"<main>{opening(top - 88 - 32)}{controls()}{PARAGRAPH}</main>")
    for width in WIDTHS:
        assert observe(page, path, width) == top
        assert page.locator("main").bounding_box()["y"] == 0
    report = verify(library, language["id"], path, "--no-javascript", code=0)
    if top == 449:
        assert not [f for f in report["findings"] if f["rule"] == "late-content"], report
    else:
        finding = review(report, "late-content")
        assert all(top in values(row["measured"]) for row in by_width(finding).values())
        advice = finding["advice"].lower()
        assert re.search("shorten|reduce|shrink|compact|trim|collapse|condense", advice)
        assert re.search("band|header|toolbar|row|above|leading", advice)


def test_main_takes_priority_and_body_is_the_fallback_on_a_second_page(library, language, tmp_path, page):
    bands = opening(320) + '<nav><a href="#entry">Jump to entry</a></nav>' + controls()
    main = site(tmp_path, f"<p>Outside the main region.</p><main>{bands}{PARAGRAPH}</main>")
    bare = site(tmp_path, bands + PARAGRAPH, "Vemli-bare")
    report = verify(library, language["id"], main, "--page", bare, "--no-javascript", code=0)
    for path, top in ((main, 504), (bare, 480)):
        finding = review(report, "late-content", path.stem)
        for width, row in by_width(finding).items():
            assert observe(page, path, width) == top
            assert top in values(row["measured"]), row


@pytest.mark.parametrize("spacing", [0, 8], ids=["adjacent", "separated"])
def test_separate_banner_and_opening_title_block_keep_distinct_evidence(library, language, tmp_path, spacing):
    banner = ('<div role="banner" class="opening" style="height:211px;grid-template-columns:25% 1fr 25%">'
              '<a href="#entry">Garden</a><div></div><button>Menu</button></div>')
    title = opening(257, tag="section")
    extra = f"<style>main {{padding-top:{spacing}px}}</style>" if spacing else ""
    path = site(tmp_path, banner + f"<main>{title}{controls()}{PARAGRAPH}</main>", extra=extra)
    report = verify(library, language["id"], path, "--no-javascript", code=0)
    matches = [f for f in report["findings"] if f["rule"] == "empty-space"]
    assert len(matches) == len({f["target"] for f in matches}) == 2, matches
    assert all(f["type"] == "needs-review" for f in matches)
    for width in WIDTHS:
        # When the bands touch, 211 is both the banner height and the title's top.
        geometry = {}
        for finding in matches:
            row = by_width(finding)[width]
            band = row["measured"]
            assert band["element"] == finding["target"]
            assert pointer_value(report, row["pointer"]) == band
            assert band["box"] == [0, band["gap_top"], width, band["gap_height"]]
            geometry[band["role"]] = (band["gap_top"], band["gap_height"])
        assert geometry == {"banner": (0, 211), "title": (211 + spacing, 257)}


def test_no_script_report_links_measurements_and_screenshots_by_width(library, language, tmp_path, page):
    from PIL import Image

    from tests.m2_support import confined, png, read_json

    script = '<script>document.querySelector("header").style.height="64px"</script>'
    path = site(tmp_path, opening() + f"<main>{controls()}{PARAGRAPH}</main>" + script)
    out = tmp_path / "verified"
    result = verify(library, language["id"], path, "--out", out, "--no-javascript", code=0)
    report = read_json(confined(out, "report.json"))
    assert report == result
    assert report["checked"]["javascript"] is False and report["accepted"] is True
    assert report["needs_review"] == sum(f["type"] == "needs-review" for f in report["findings"]) == 2
    for width in WIDTHS:
        screenshot = confined(out, f"vemli@{width}.png")
        png(screenshot)
        with Image.open(screenshot) as picture:
            assert picture.width == width and picture.height >= 900
    for rule, element in (("empty-space", "header"), ("late-content", "p#entry")):
        finding = review(report, rule)
        assert finding["file"] == "report.json"
        assert finding["pointer"].startswith("/summary/")
        assert pointer_value(report, finding["pointer"]) == finding["observed"] == finding["measured"]
        rows = by_width(finding)
        assert len({row["pointer"] for row in rows.values()}) == 2
        first = rows[finding["width"]]
        for field in ("pointer", "measured", "threshold", "screenshot"):
            assert finding[field] == first[field], finding
        for width, row in rows.items():
            assert observe(page, path, width) == 840
            assert row["pointer"].startswith("/summary/")
            assert pointer_value(report, row["pointer"]) == row["measured"]
            if "observed" in row:
                assert row["observed"] == row["measured"]
            assert row["threshold"] == finding["threshold"]
            # Resolve the reported path in this document without prescribing its spelling.
            paths = [v for v in values(row) if isinstance(v, str)]
            assert page.locator(element).evaluate("""(element, paths)=>paths.some(path=>{
              if(!CSS.supports("selector("+path+")")) return false;
              const matches=document.querySelectorAll(path);
              return matches.length===1 && matches[0]===element;
            })""", paths), row
            assert row["screenshot"] == f"vemli@{width}.png"
